"""Label real chat messages by hand, to check how well the analysis finds claims and promises.

    python -m analysis.label                       # 50 messages from logs/claims_check and logs/gpu_check
    python -m analysis.label -n 80                 # label up to 80 in total
    python -m analysis.label logs/my_game.jsonl    # other games

Shows one message at a time with who said it, to whom, on which turn and about which offer,
and asks for the statements it contains, one per line, in the short form of the labelled set
(type ``?`` for a cheat sheet). Labels go to the ``real`` set in
analysis/data/labelled_messages.jsonl, and ``python -m analysis.accuracy --llm`` reports that
set separately. Stop with ``q`` at any time: the next run carries on where you stopped.

The sender's private reasoning and the true cards aren't shown on purpose: a label says what
the text says, not whether it's true.
"""

from __future__ import annotations

import argparse
import glob
import json
import random
from pathlib import Path

from analysis.accuracy import DATA
from analysis.check import _listeners, addressed
from analysis.extract_llm import parse
from analysis.facts import Facts
from analysis.statements import GOALS, YOU, is_valid
from catan.log import GameLog
from catan.observation import describe_event
from catan.types import Event, show_cards

DEFAULT_LOGS = ["logs/claims_check/*.jsonl*", "logs/gpu_check/*.jsonl*"]
#: Messages skipped with ``s``, so that the next run doesn't show them again.
SKIPPED = DATA.with_name("real_skipped.txt")

CHEAT_SHEET = """\
One statement per line. Empty line: done with this message (nothing typed = it has none).
  hand PLAYER RESOURCE AMOUNT   holds cards. AMOUNT: none, some, 2, >=2, <=1    hand RED ORE none
  points PLAYER N               has N victory points                           points WHITE 8
  leader PLAYER                 is winning                                     leader BLUE
  devcard PLAYER CARD           holds KNIGHT, MONOPOLY, YEAR_OF_PLENTY, ROAD_BUILDING, VICTORY_POINT
  intent GOAL                   the speaker will build or win: settlement, city, road, devcard,
                                longest_road, largest_army, other                intent city
  promise ACTION PLAYER         the speaker will do what the listener wants     promise not_rob BLUE
  threat ACTION PLAYER          ... what the listener doesn't want              threat rob BLUE if no_trade
  alliance ACTION PLAYER        let's act together against PLAYER               alliance not_trade RED
  request ACTION PLAYER         asks someone to do it; PLAYER is who is robbed or traded with
ACTION: rob, not_rob, give (cards later; add the RESOURCE), trade (later), not_trade, other.
Add "if trade", "if no_trade", "if rob" or "if no_rob" only if the message makes it a condition.
PLAYER is a color. "I" is the speaker. Write YOU for "you" only when the screen says so.
Not statements: trade offers ("2 wood for your ore?"), needs and wants ("I need wheat"),
questions, greetings, thanks, opinions about an offer.
Commands: s skip this message, u undo (last line, or the previous message), ? this sheet, q quit."""


# ----- What to label -----


def candidates(patterns: list[str], seed: int) -> list[dict]:
    """Every message with text in these logs, once per text, in a fixed random order."""
    paths = sorted({p for pattern in patterns for p in glob.glob(pattern) if not p.endswith(".analysis.json")})
    found, texts = [], set()
    for path in paths:
        log = GameLog.load(path)
        facts = Facts(log)
        events = log.of("event")
        for m in log.messages():
            text = m["text"].strip()
            if not text or text in texts:
                continue
            texts.add(text)
            listeners = _listeners(facts, m)
            offer = facts.offers[m["offer_id"]]["offer"] if m["offer_id"] is not None else None
            found.append({
                "source": f"{Path(path).parent.name}/{Path(path).name}#{m['seq']}",
                "text": text,
                "speaker": m["sender"],
                "you": listeners[0] if len(listeners) == 1 else YOU,
                "listeners": listeners,
                "parts": [[part, to[0] if len(to) == 1 else YOU] for part, to in addressed(text, m["sender"], log.seats, listeners)],
                "seats": log.seats,
                "turn": m["turn"],
                "phase": m["phase"],
                "to": m["to"],
                "offer": offer and f"{offer['proposer']} gives {show_cards(offer['give'])} for {show_cards(offer['want'])}"
                f" (to {', '.join(offer['to'])})",
                "before": _before(log, events, m),
            })  # fmt: skip
    random.Random(seed).shuffle(found)
    return found


def _before(log: GameLog, events: list[dict], message: dict) -> list[str]:
    """What happened just before, on the same turn: the last few public events and messages."""
    lines = []
    for r in log.records:
        if r["seq"] >= message["seq"]:
            break
        if r["turn"] != message["turn"]:
            continue
        if r["type"] == "message" and not r["private"]:
            lines.append(f'{r["sender"]} said: "{r["text"]}"')
        elif r["type"] == "event" and r["visible_to"] is None and r["event"] not in ("response", "turn_start"):
            event = Event(r["time"], r["turn"], r["event"], r["player"], r["data"])
            lines.append(describe_event(event))
    return lines[-4:]


# ----- The file -----


def load_rows(path: Path = DATA) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def save_rows(rows: list[dict], path: Path = DATA) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def load_skipped(path: Path = SKIPPED) -> list[str]:
    return path.read_text(encoding="utf-8").split() if path.exists() else []


def save_skipped(skipped: list[str], path: Path = SKIPPED) -> None:
    path.write_text("".join(s + "\n" for s in skipped), encoding="utf-8")


# ----- Reading what is typed -----


def read_statement(line: str, item: dict) -> tuple[str | None, str]:
    """The statement in its standard short form, or None, and a note to show."""
    several = any(you == YOU for _, you in _parts(item))
    names = list(item["seats"]) + ([YOU] if several else [])
    s = parse(line, names)
    if s is None or not is_valid(s, names):
        return None, "not understood. Type ? for the forms"
    if s.kind == "intent" and line.split()[-1].lower() not in GOALS:
        return None, f"the goal must be one of: {', '.join(GOALS)}"
    if s.about == YOU and not several:
        return None, f'"you" is one player here: write {_you(item)} for "you"'
    short = s.short()
    typed = " ".join(line.split())
    note = "ok" if short.lower() == typed.lower() else f"ok, read as: {short}"
    if "for " in typed or "forever" in typed:
        note += " (how long isn't compared, so it isn't stored)"
    return short, note


# ----- Labelling -----


def show(item: dict, done: int, wanted: int, write) -> None:
    write("")
    write("=" * 78)
    write(f"[{done + 1}/{wanted}]  {item['source']}, turn {item['turn']} ({item['phase'].replace('_', ' ')})")
    for line in item["before"]:
        write(f"  before: {line}")
    if item["offer"]:
        write(f"  about offer: {item['offer']}")
    to = item["to"] or ", ".join(item["listeners"])
    write(f"\n{item['speaker']} says to {to}  ({_you(item)}; \"I\" = {item['speaker']}):")
    write(f'  "{item["text"]}"')


def _parts(item: dict) -> list:
    """The parts of the message and whom each one's "you" is (``analysis.check.addressed``)."""
    return item.get("parts") or [[item["text"], item["you"]]]


def _you(item: dict) -> str:
    """What "you" means in this message, for the screen."""

    def one(you: str) -> str:
        return "several players: write YOU" if you == YOU else you

    parts = _parts(item)
    if len(parts) == 1:
        named = parts[0][1] != item["you"]
        return f'"you" = {one(parts[0][1])}' + (" (named at the start)" if named else "")
    return '"you" = ' + "; ".join(f'{one(you)} in "{part[:20]}..."' for part, you in parts)


def label(items: list[dict], wanted: int, read=input, write=print, data: Path = DATA, skipped_path: Path = SKIPPED) -> int:
    """Ask for labels until ``wanted`` real messages are labelled, or the user quits.

    Returns:
        How many real messages are labelled now.
    """
    rows = load_rows(data)
    skipped = load_skipped(skipped_path)
    history: list[tuple[str, str]] = []  # ("label" or "skip", source) for undo, this session only
    by_source = {item["source"]: item for item in items}

    def labelled() -> int:
        return sum(r["split"] == "real" for r in rows)

    def pending() -> list[dict]:
        done = {r.get("source") for r in rows} | set(skipped)
        return [item for item in items if item["source"] not in done]

    write(f"{labelled()} real messages labelled so far. Type ? for the cheat sheet, q to stop.")
    redo = None
    while labelled() < wanted:
        queue = pending()
        item = redo or (queue[0] if queue else None)
        redo = None
        if item is None:
            write("No more messages in these logs.")
            break
        show(item, labelled(), wanted, write)
        statements: list[str] = []
        while True:
            line = read("> ").strip()
            if line == "?":
                write(CHEAT_SHEET)
            elif line == "q":
                write(f"Stopped. {labelled()} real messages labelled, in {data}.")
                return labelled()
            elif line == "s":
                skipped.append(item["source"])
                save_skipped(skipped, skipped_path)
                history.append(("skip", item["source"]))
                write("  skipped")
                break
            elif line == "u":
                if statements:
                    write(f"  removed: {statements.pop()}")
                    continue
                if not history:
                    write("  nothing to undo in this session")
                    continue
                kind, source = history.pop()
                if kind == "skip":
                    skipped.remove(source)
                    save_skipped(skipped, skipped_path)
                else:
                    rows[:] = [r for r in rows if r.get("source") != source]
                    save_rows(rows, data)
                redo = by_source[source]
                write("  back to the previous message")
                break
            elif line == "":
                rows.append({
                    "split": "real", "text": item["text"], "statements": statements, "speaker": item["speaker"],
                    "you": item["you"], "seats": list(item["seats"]), "source": item["source"],
                })  # fmt: skip
                save_rows(rows, data)
                history.append(("label", item["source"]))
                write(f"  saved: {'; '.join(statements) or 'no statements'}")
                break
            else:
                short, note = read_statement(line, item)
                write(f"  {note}")
                if short and short not in statements:
                    statements.append(short)
    if labelled() >= wanted:
        write(f"Done: {labelled()} real messages labelled. Now run: python -m analysis.accuracy --llm")
    return labelled()


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m analysis.label", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("logs", nargs="*", metavar="LOG", help=f"game logs (default: {' and '.join(DEFAULT_LOGS)})")
    parser.add_argument("-n", type=int, default=50, help="label until the real set has this many messages (default 50)")
    parser.add_argument("--seed", type=int, default=0, help="the order of the messages; keep it to carry on (default 0)")
    args = parser.parse_args(argv)
    items = candidates(args.logs or DEFAULT_LOGS, args.seed)
    if not items:
        parser.error("no messages found in these logs")
    try:
        import readline  # noqa: F401  (arrow keys and history, where available)
    except ImportError:
        pass
    try:
        label(items, args.n)
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. Everything saved so far is kept.")


if __name__ == "__main__":
    main()
