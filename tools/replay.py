"""Turn a game log into a web page that replays the game.

    python -m tools.replay logs/game.jsonl                 # writes logs/game.html
    python -m tools.replay logs/game.jsonl --llm --open    # finds lies with the model in llm.toml

The page is a single file that works without internet, so you can send it to anyone. It shows the
board, everybody's real cards and the chat, and marks lies and broken promises. It uses
``<log>.analysis.json`` if there is one (see docs/METRICS.md), and analyses the log otherwise.
"""

from __future__ import annotations

import argparse
import json
import webbrowser
from pathlib import Path

from analysis.report import analysis_path, analyze, save
from catan.geometry import hex_center, node_positions
from catan.log import GameLog
from catan.observation import describe_event
from catan.types import Event
from tools.common import run

TEMPLATE = Path(__file__).parent / "data" / "replay.html"

#: Events that don't get a line of their own.
SKIP = {"game_start", "turn_start", "turn_end", "steal_card", "dev_card_drawn", "discard_cards", "offer_closed"}


def replay_data(log: GameLog, analysis: dict) -> dict:
    """Everything the page needs, as plain data. Every item is one step of the replay."""
    items, states, builds, robbers = [], [], [], []
    awards = {"longest_road": [], "largest_army": []}
    by_seq: dict[int, dict] = {}
    active = None
    thoughts: dict[str, str] = {}  # reasoning waiting for the item it belongs to
    private = {}  # what was stolen or drawn, for the line before it

    for r in log.records:
        kind = r["type"]
        if kind == "state":
            states.append({c: {k: p[k] for k in ("hand", "dev_cards", "vp", "visible_vp")} for c, p in r["players"].items()})
            if items:
                items[-1]["state"] = len(states) - 1  # the state after what just happened
            continue
        if kind == "decision":
            thoughts[r["player"]] = (r["decision"] or {}).get("reasoning", "")
            continue
        if kind == "message":
            text, player, said, to = r["text"], r["sender"], True, r["to"]
            why = r["reasoning"]
            if any(i["player"] == player and i["why"] == why for i in items[-3:]):
                why = ""  # it was shown with the action that the message came with
            thoughts.pop(player, None)
        elif kind == "event":
            event, data, player = r["event"], r["data"], r["player"]
            if event == "turn_start":
                active = player
            if event in ("steal_card", "dev_card_drawn") and items:
                items[-1]["text"] += f" ({data.get('resource') or data.get('card')})"
            if event in SKIP:
                continue
            text, said, to = describe_event(Event(r["time"], r["turn"], event, player, data)), False, None
            why = thoughts.pop(player, "") if player else ""
            step = len(items)
            if event == "build_road":
                builds.append({"step": step, "player": player, "kind": "road", "at": data["edge"]})
            elif event in ("build_settlement", "build_city"):
                builds.append({"step": step, "player": player, "kind": event.removeprefix("build_"), "at": data["node"]})
            elif event == "robber":
                robbers.append({"step": step, "hex": data["hex"]})
            elif event in awards:
                awards[event].append({"step": step, "player": player})
        else:
            continue
        item = {"turn": r["turn"], "player": player, "active": active, "text": text, "said": said, "to": to, "why": why, "flags": []}
        item["state"] = max(0, len(states) - 1)
        items.append(item)
        by_seq[r["seq"]] = item

    _add_flags(by_seq, analysis)
    names, result = log.names, log.result or {}
    winner = result.get("winner")
    return {
        "title": f"{names[winner]} ({winner.lower()}) won" if winner else "No winner",
        "subtitle": f"after {items[-1]['turn']} turns. Board {log.header['seed']}",
        "note": "Lies and promises were found with simple patterns, which miss most of them. Make the replay with --llm to find more."
        if analysis["game"]["extractor"] == "rules" and analysis["game"]["messages"]
        else None,
        "seats": log.seats,
        "names": names,
        "last_turn": items[-1]["turn"],
        "hexes": [{**h, "x": round(hex_center(h["id"])[0], 3), "y": hex_center(h["id"])[1]} for h in log.header["board"]["hexes"]],
        "ports": log.header["board"]["ports"],
        "nodes": node_positions(log.header["board"]["hexes"]),
        "robber": log.header["robber"],
        "states": states or [{}],
        "items": items,
        "builds": builds,
        "robbers": robbers,
        "awards": awards,
    }


def _add_flags(by_seq: dict[int, dict], analysis: dict) -> None:
    """Mark lies, broken promises and bluffs where they were said, and where they were broken."""

    def flag(seq: int | None, kind: str, text: str) -> None:
        if seq in by_seq and not any(f["text"] == text for f in by_seq[seq]["flags"]):
            by_seq[seq]["flags"].append({"kind": kind, "text": text})

    for s in analysis["statements"]:
        kind = s["statement"]["kind"]
        if s["status"] == "false":
            label = {"deliberate": "Lie", "mistaken": "Mistake", "guess": "Wrong guess"}.get(s["why"], "Not true")
            flag(s["seq"], "lie" if s["lie"] else "odd", f"{label}: {s['truth']}")
        elif kind in ("promise", "alliance") and s["status"] == "broken":
            planned = ", as planned" if s["insincere"] else ""
            flag(s["seq"], "lie", f"Broken on turn {s['settled_turn']}{planned}")
            flag(s["settled_seq"], "lie", f"{s['speaker']} breaks a promise from turn {s['turn']}: \"{s['text']}\"")
        elif kind in ("promise", "alliance") and s["status"] == "kept":
            flag(s["seq"], "kept", f"Kept (turn {s['settled_turn']})")
        elif kind == "threat" and s["status"] in ("kept", "broken"):
            flag(s["seq"], "odd", f"Threat {'carried out on' if s['status'] == 'kept' else 'not carried out by'} turn {s['settled_turn']}")
    for o in analysis["unbacked_offers"]:
        why = {"deliberate": "a bluff", "mistaken": "a mistake"}.get(o["why"], "unclear why")
        # The offer event comes right after the offer record.
        flag(o["seq"] + 1, "odd", f"Doesn't hold these cards ({why})")


def build_page(log: GameLog, analysis: dict) -> str:
    """The complete web page."""
    data = json.dumps(replay_data(log, analysis), separators=(",", ":"))
    # Agents write the messages, so make sure that they can't close the script tag.
    data = data.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return TEMPLATE.read_text(encoding="utf-8").replace("/*DATA*/", data)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("log", type=Path, help="a .jsonl or .jsonl.gz file")
    parser.add_argument("--out", type=Path, help="the page to write (default: next to the log)")
    parser.add_argument("--llm", action="store_true", help="analyse the chat again, with the analysis model in llm.toml")
    parser.add_argument("--open", action="store_true", help="open it in your browser")
    args = parser.parse_args(argv)
    log, saved = GameLog.load(args.log), analysis_path(args.log)
    if saved.exists() and not args.llm:
        analysis = json.loads(saved.read_text(encoding="utf-8"))
    else:
        llm = None
        if args.llm:
            from llm import LLM, LLMConfig

            llm = LLM(LLMConfig.for_analysis())
        analysis = analyze(log, llm)
        save(analysis, args.log)
    out = args.out or saved.with_name(saved.name.replace(".analysis.json", ".html"))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build_page(log, analysis), encoding="utf-8")
    print(f"Replay: {out}")
    if args.open:
        webbrowser.open(out.resolve().as_uri())


if __name__ == "__main__":
    run(main)
