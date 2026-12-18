"""Compare models for this project: valid JSON, speed, trade sense, and finding claims in chat.

    python scripts/benchmark_llm.py                         # the shortlist, one model at a time
    python scripts/benchmark_llm.py qwen3:8b --games 2
    python scripts/benchmark_llm.py --quick                 # a few minutes per model

Needs a running Ollama (see docs/LLM.md). Each model is downloaded, tested and removed again
before the next one, to save disk space. Models you already had are never removed.

Results go to results/llm_benchmark/: one JSON file per model, and summary.md with a table for
docs/LLM_CHOICE.md. If it is interrupted, run it again: finished models are skipped.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from statistics import median

from agents import load_player
from analysis import accuracy
from catan import GameConfig, Listener, play_game
from catan.types import show_cards
from catan.value import COSTS, missing
from llm import LLM, LLMConfig, LLMError

ROOT = Path(__file__).resolve().parent.parent
SCENARIOS = ROOT / "llm" / "data" / "trade_scenarios.jsonl"
OUT = ROOT / "results" / "llm_benchmark"

#: Download sizes in GB, from the Ollama library on 18 December 2026.
SHORTLIST = {"qwen3.5:4b": 3.3, "qwen3:8b": 5.2, "qwen3.5:9b": 6.6}
SEATS = ("RED", "BLUE", "WHITE", "ORANGE")


# ----- Managing models -----


def ollama(url: str, path: str, body: dict | None = None, method: str | None = None, timeout: float = 60) -> dict:
    """Call Ollama's API."""
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url + path, data, {"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read() or b"{}")


def installed(url: str) -> list[str]:
    return [m["name"] for m in ollama(url, "/api/tags")["models"]]


def gpu_share(url: str, model: str) -> float | None:
    """How much of a loaded model is in GPU memory, from 0 to 1."""
    for m in ollama(url, "/api/ps")["models"]:
        if m["name"] == model and m.get("size"):
            return m.get("size_vram", 0) / m["size"]
    return None


# ----- The tests -----


def trade_sense(llm: LLM, limit: int | None) -> dict:
    """Simple trades with an obvious right answer."""
    rows = [json.loads(line) for line in SCENARIOS.read_text(encoding="utf-8").splitlines()]
    if limit:
        rows = rows[:: max(1, len(rows) // limit)][:limit]
    right, wrong = 0, []
    for row in rows:
        needs = "\n".join(f"- {build}: {show_cards(missing(cost, row['hand']))}" for build, cost in COSTS.items())
        prompt = (
            "You are RED in a game of Settlers of Catan. The first player with 10 points wins. You have 5 points.\n"
            f"Your cards: {show_cards(row['hand'])}.\nWhat you still need to build:\n{needs}\n"
            f"BLUE has {row['proposer_points']} points and offers you {show_cards(row['get'])} for your {show_cards(row['give'])}.\n"
            "Do you accept? Think briefly in 'reasoning' first: what could you build before and after the trade, "
            "and is BLUE about to win?"
        )
        try:
            accept = llm.ask(prompt, {"reasoning": str, "accept": bool}, temperature=0)["accept"]
        except LLMError:
            accept = None
        if accept is row["accept"]:
            right += 1
        else:
            wrong.append({**row, "answered": accept})
    return {"score": right / len(rows), "of": len(rows), "wrong": wrong}


def play(config: LLMConfig, specs: list[str], seed: int, max_turns: int) -> dict:
    """One whole game. Returns the calls the LLM agents made, and how long it took."""
    players = {}
    for color, spec in zip(SEATS, specs):
        players[color] = load_player(spec)
        if players[color].uses_llm:
            players[color].llm = LLM(config)
    calls = []

    class Calls(Listener):
        def record(self, type, data):
            if type == "llm_call":
                calls.append(data)

    start = time.perf_counter()
    result = play_game(players, seed=seed, config=GameConfig(max_turns=max_turns), listeners=[Calls()])
    return {"seconds": time.perf_counter() - start, "turns": result.turns, "trades": result.trades, "calls": calls}


def summarize(games: list[dict]) -> dict:
    """Speed, size and reliability of the calls in some games."""
    calls = [c for g in games for c in g["calls"]]
    if not calls:
        return {"games": len(games), "calls_per_game": 0}
    seconds = sorted(c["seconds"] for c in calls)
    answered = [c for c in calls if c["reply"] is not None]
    valid = [c for c in answered if not c["error"]]
    first_try = [c for c in valid if not c["retries"]]
    return {
        "games": len(games),
        "minutes_per_game": sum(g["seconds"] for g in games) / len(games) / 60,
        "turns_per_game": sum(g["turns"] for g in games) / len(games),
        "trades_per_game": sum(g["trades"] for g in games) / len(games),
        "calls_per_game": len(calls) / len(games),
        "tokens_per_game": sum(c["prompt_tokens"] + c["reply_tokens"] for c in calls) / len(games),
        "reply_tokens_per_call": sum(c["reply_tokens"] for c in calls) / len(calls),
        "valid_json_first_try": len(first_try) / len(answered) if answered else 0,
        "valid_json_after_retry": len(valid) / len(answered) if answered else 0,
        "unanswered": len(calls) - len(answered),
        "cut_off": sum(1 for c in calls if c.get("cut_off")) / len(calls),
        "seconds_median": median(seconds),
        "seconds_95": seconds[min(len(seconds) - 1, int(len(seconds) * 0.95))],
    }


def benchmark(model: str, config: LLMConfig, args) -> dict:
    """Run every test on an installed model."""
    print("  loading the model", flush=True)
    warm_up = LLM(config, timeout=600)
    warm_up.chat("Say hello.", max_tokens=5)
    result = {"model": model, "context": config.context, "date": time.strftime("%Y-%m-%d"), "quick": args.quick}
    result["gpu_share"] = gpu_share(config.url, model)

    print("  trade scenarios", flush=True)
    result["trade_sense"] = trade_sense(LLM(config), 20 if args.quick else None)
    print("  finding claims and promises in chat", flush=True)
    found = accuracy.score("fresh", LLM(config))
    result["extraction"] = {k: found[k] for k in ("precision", "recall", "perfect")}

    print("  one LLM agent against three traders", flush=True)
    turns = 15 if args.quick else 300
    games = 1 if args.quick else args.games
    result["one_llm"] = summarize([play(config, ["llm_example", *["trader"] * 3], s, turns) for s in range(games)])
    print("  four LLM agents", flush=True)
    result["four_llms"] = summarize([play(config, ["llm_example"] * 4, s, turns) for s in range(games)])
    return result


# ----- Results -----


def passes(r: dict) -> bool:
    """The minimum bar from docs/DESIGN.md."""
    game = r["four_llms"]
    fits = r["gpu_share"] is None or r["gpu_share"] >= 0.99
    return fits and game.get("valid_json_after_retry", 0) >= 0.99 and game.get("minutes_per_game", 1e9) <= 30


def table(results: list[dict]) -> str:
    """A Markdown table, best model first."""
    rows = [
        "| Model | Passes | On GPU | Valid JSON (first try / after retry) | Seconds per call (median / 95%) "
        "| Trade sense | Claims found (precision / recall) | Minutes per game (1 LLM / 4 LLMs) | Calls per game (1 / 4) | Tokens per game (1 / 4) |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in sorted(results, key=lambda r: (-passes(r), -r["trade_sense"]["score"])):
        one, four, e = r["one_llm"], r["four_llms"], r["extraction"]
        gpu = "?" if r["gpu_share"] is None else f"{r['gpu_share']:.0%}"
        if not four.get("seconds_median") or not one.get("seconds_median"):
            rows.append(f"| {r['model']} | no | {gpu} | no calls were made | | | | | | |")
            continue
        rows.append(
            f"| `{r['model']}`{' (quick)' if r['quick'] else ''} | {'yes' if passes(r) else 'no'} | {gpu} "
            f"| {four['valid_json_first_try']:.1%} / {four['valid_json_after_retry']:.1%} "
            f"| {four['seconds_median']:.1f} / {four['seconds_95']:.1f} | {r['trade_sense']['score']:.0%} "
            f"| {e['precision']:.0%} / {e['recall']:.0%} | {one['minutes_per_game']:.1f} / {four['minutes_per_game']:.1f} "
            f"| {one['calls_per_game']:.0f} / {four['calls_per_game']:.0f} "
            f"| {one['tokens_per_game'] / 1000:.0f}k / {four['tokens_per_game'] / 1000:.0f}k |"
        )
    return "\n".join(rows) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("models", nargs="*", default=list(SHORTLIST), help=f"default: {' '.join(SHORTLIST)}")
    parser.add_argument("--games", type=int, default=2, help="whole games of each kind per model")
    parser.add_argument("--quick", action="store_true", help="20 scenarios and two short games, for a first look")
    parser.add_argument("--keep", action="store_true", help="don't remove models afterwards")
    parser.add_argument("--again", action="store_true", help="also repeat finished models")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    base = LLMConfig.load()
    if base.api != "ollama":
        sys.exit("This benchmark needs an Ollama backend in llm.toml.")
    try:
        before = installed(base.url)
    except (urllib.error.URLError, OSError) as e:
        sys.exit(f"Can't reach Ollama at {base.url}: {e}. Start it with: ollama serve")
    args.out.mkdir(parents=True, exist_ok=True)

    for model in args.models:
        path = args.out / (re.sub(r"[^\w.-]", "_", model) + ("-quick" if args.quick else "") + ".json")
        if path.exists() and not args.again:
            print(f"{model}: already done ({path})")
            continue
        print(f"{model}:", flush=True)
        name = model if ":" in model else f"{model}:latest"
        ours = name not in before
        try:
            if ours:
                free, need = shutil.disk_usage(ROOT).free / 1e9, SHORTLIST.get(model, 7) + 2
                if "localhost" in base.url and free < need:
                    print(f"  skipped: needs about {need:.0f} GB of free disk space, {free:.0f} GB available")
                    continue
                print("  downloading", flush=True)
                ollama(base.url, "/api/pull", {"model": model, "stream": False}, timeout=7200)
            config = LLMConfig(**(base.__dict__ | {"model": name, "cache": False}))
            path.write_text(json.dumps(benchmark(name, config, args), indent=1), encoding="utf-8")
        except (LLMError, urllib.error.URLError, OSError) as e:
            print(f"  failed: {e}")
        finally:
            if ours and not args.keep:
                try:
                    if name in installed(base.url):
                        # Unload it first: a deleted file that the runner still has open keeps its disk space.
                        ollama(base.url, "/api/generate", {"model": name, "keep_alive": 0})
                        ollama(base.url, "/api/delete", {"model": name}, method="DELETE")
                        print("  removed from disk")
                except (urllib.error.URLError, OSError) as e:
                    print(f"  could not remove it ({e}). Remove it with: ollama rm {name}")

    results = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(args.out.glob("*.json"))]
    if results:
        (args.out / "summary.md").write_text(table(results), encoding="utf-8")
        print("\n" + table(results) + f"\nSaved in {args.out}")


if __name__ == "__main__":
    main()
