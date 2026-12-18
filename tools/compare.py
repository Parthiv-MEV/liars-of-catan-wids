"""Is agent A better than agent B? Play both in exactly the same games and compare.

    python -m tools.compare mentees/asha/agent.py mentees/asha/agent_v1.py
    python -m tools.compare mentees/asha/agent.py rule_based --boards 50

Both agents play every board from every seat, against the same opponents. The board, the dice
and the development cards depend only on the board's number, so each game of A has a twin
game of B. Comparing twins removes most of the luck, and a difference shows up in far fewer
games than with two separate evaluations.

Ranges are 95% confidence intervals of A minus B. If a range doesn't include 0, the
difference is unlikely to be luck. Results go to results/.

With an LLM agent the default is 5 boards: 40 games for two LLM agents, about 1 h 45 min with
qwen3.5:4b on an 8 GB laptop GPU. Fewer boards can't show anything: with 2, the range of victory
points is about 22 points wide. docs/EVALUATION.md has the numbers.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from agents.loading import load_player, player_name
from analysis.report import agent_table, combine
from tools.common import add_game_options, read_config, run
from tools.evaluate import OPPONENTS, evaluation_jobs
from tools.runner import default_workers, run_games, show_progress
from tools.stats import mean_interval

#: Boards by default with an LLM agent. Each costs 8 games, and the range needs a few to be useful.
LLM_BOARDS = 5

#: What is compared: name, how to read it from one game, and how to show it.
MEASURES = (
    ("Win rate", lambda me, result, color: float(result["winner"] == color), "{:+.0%}"),
    ("Victory points", lambda me, result, color: me["vp"], "{:+.2f}"),
    ("Trade value", lambda me, result, color: me["trade_value"], "{:+.2f}"),
    # Never reaching 7 points counts as reaching it on the last turn, which flatters slow agents a little.
    ("Turns to 7 points", lambda me, result, color: me["turn_to_7"] or me["last_turn"], "{:+.1f}"),
)


def paired(jobs_a, outcomes_a, jobs_b, outcomes_b) -> dict:
    """Differences between twin games, averaged per board, and the board averages compared.

    Games on one board aren't independent of each other, so the board is the unit: with
    25 boards, the intervals are based on 25 numbers, not 100.
    """
    per_board: dict[int, dict[str, list[float]]] = {}
    failed = 0
    for job_a, a, job_b, b in zip(jobs_a, outcomes_a, jobs_b, outcomes_b):
        assert (job_a.seed, job_a.tags["seat"]) == (job_b.seed, job_b.tags["seat"])
        if "result" not in a or "result" not in b:
            failed += 1  # without its twin, a game says nothing here
            continue
        board = per_board.setdefault(job_a.seed, {name: [] for name, _, _ in MEASURES})
        for name, read, _ in MEASURES:
            values = []
            for outcome, job in ((a, job_a), (b, job_b)):
                color = outcome["result"]["seats"][job.tags["seat"]]
                values.append(read(outcome["measures"][color], outcome["result"], color))
            if None not in values:
                board[name].append(values[0] - values[1])
    differences = {}
    for name, _, _ in MEASURES:
        averages = [sum(v) / len(v) for v in (board[name] for board in per_board.values()) if v]
        mean, low, high = mean_interval(averages)
        differences[name] = {"difference": mean, "low": low, "high": high, "boards": len(averages)}
    return {"differences": differences, "pairs": sum(len(b["Win rate"]) for b in per_board.values()), "failed": failed}


def won_alone(jobs_a, outcomes_a, jobs_b, outcomes_b) -> tuple[int, int]:
    """Twin games that only A won, and those that only B won."""
    only_a = only_b = 0
    for job_a, a, job_b, b in zip(jobs_a, outcomes_a, jobs_b, outcomes_b):
        if "result" in a and "result" in b:
            won_a = a["result"]["winner"] == a["result"]["seats"][job_a.tags["seat"]]
            won_b = b["result"]["winner"] == b["result"]["seats"][job_b.tags["seat"]]
            only_a += won_a and not won_b
            only_b += won_b and not won_a
    return only_a, only_b


def report(a: str, b: str, opponents: list[str], comparison: dict, alone: tuple[int, int], agents: dict) -> str:
    lines = [
        f"# {a} (A) against {b} (B)",
        "",
        f"{comparison['pairs']} pairs of twin games against {', '.join(player_name(o) for o in opponents)}.",
        "",
        "| | A minus B | 95% range | Verdict |",
        "|---|---|---|---|",
    ]
    for name, _, shown in MEASURES:
        d = comparison["differences"][name]
        if not d["boards"]:
            lines.append(f"| {name} | - | - | not measured |")
            continue
        lower_is_better = name == "Turns to 7 points"
        if d["low"] > 0 or d["high"] < 0:
            better = (d["difference"] < 0) == lower_is_better
            verdict = f"**{'A' if better else 'B'} is better**"
        else:
            verdict = "can't tell"
        lines.append(f"| {name} | {shown.format(d['difference'])} | {shown.format(d['low'])} to {shown.format(d['high'])} | {verdict} |")
    lines += [
        "",
        f"Only A won {alone[0]} twin games, only B won {alone[1]}.",
        "",
        "Fewer turns to 7 points is better. *Can't tell* means the range includes 0: play more boards, or accept that the difference is small. "
        "Twin games are identical until the agents first decide differently, then they drift apart.",
    ]
    if comparison["failed"]:
        lines.append(f"\n{comparison['failed']} pairs were left out, because a game couldn't be finished.")
    lines += ["", "## Trading, lies and promises", "", agent_table(agents)]
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("a", help="agent A")
    parser.add_argument("b", help="agent B")
    parser.add_argument("--opponents", nargs="+", default=OPPONENTS, metavar="PLAYER", help="2 or 3 (default: trader trader trader)")
    parser.add_argument("--boards", type=int, help="each is played from every seat (default: 25, or 5 with an LLM)")
    parser.add_argument("--jobs", type=int, help="games at the same time (default: one per CPU core, or 1 with an LLM)")
    parser.add_argument("--game-limit", type=float, help="stop a game after this many seconds (default: 600, or 7200 with an LLM)")
    parser.add_argument("--out", type=Path, help="folder for the results")
    add_game_options(parser)
    args = parser.parse_args(argv)
    if not 2 <= len(args.opponents) <= 3:
        raise ValueError("--opponents needs 2 or 3 players")
    names = [player_name(args.a), player_name(args.b)]
    if names[0] == names[1]:
        names = [f"{names[0]} (A)", f"{names[1]} (B)"]
    uses_llm = any(load_player(p).uses_llm for p in {args.a, args.b, *args.opponents})
    boards = args.boards or (LLM_BOARDS if uses_llm else 25)
    folder = args.out or Path("results") / f"{time.strftime('%Y%m%d-%H%M%S')}-compare"

    config = read_config(args)
    jobs = {
        side: evaluation_jobs(agent, args.opponents, boards, folder / side, config)
        for side, agent in (("a", args.a), ("b", args.b))
    }
    for side, name in zip(("a", "b"), names):
        for job in jobs[side]:
            job.names = [name if n == player_name(args.a if side == "a" else args.b) else n for n in job.names]
    everything = jobs["a"] + jobs["b"]
    print(f"Playing {len(everything)} games")
    outcomes = run_games(everything, args.jobs or default_workers(uses_llm), args.game_limit or (7200 if uses_llm else 600), show_progress(len(everything)))
    half = len(jobs["a"])
    out_a, out_b = outcomes[:half], outcomes[half:]
    comparison = paired(jobs["a"], out_a, jobs["b"], out_b)
    alone = won_alone(jobs["a"], out_a, jobs["b"], out_b)
    # Each agent from its own games only: an opponent may have the same name.
    agents = {}
    for name, side in zip(names, (out_a, out_b)):
        combined = combine([o["analysis"] for o in side if "analysis" in o])
        if name in combined:
            agents[name] = combined[name]
    text = report(names[0], names[1], args.opponents, comparison, alone, agents)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "report.md").write_text(text, encoding="utf-8")
    (folder / "results.json").write_text(json.dumps({"names": names, **comparison, "only_a_won": alone[0], "only_b_won": alone[1]}, indent=1), encoding="utf-8")
    print("\n" + text)
    print(f"Saved in {folder}")


if __name__ == "__main__":
    run(main)
