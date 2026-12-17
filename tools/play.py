"""Play one game, watch it in the terminal, and write its log.

    python -m tools.play mentees/asha/agent.py trader trader trader
    python -m tools.play rule_based F W AB:2 --seed 7 --quiet

Players are bots (F, W, AB:2...), agents in this repo (trader, rule_based, llm_example...)
or paths to a file. The first one sits in RED's seat and starts.
"""

from __future__ import annotations

import argparse
import re
import time
from pathlib import Path

from catan import Listener, Referee
from catan.log import LogWriter
from catan.observation import describe_event
from catan.types import Event, freeze
from tools.common import add_game_options, read_config, run, seat_players

#: Events that aren't worth a line on their own.
BORING = {"game_start", "turn_start", "turn_end", "response", "offer_closed", "steal_card", "dev_card_drawn", "game_end"}


class Narrator(Listener):
    """Prints the game as it happens."""

    def __init__(self):
        self._turn = None

    def record(self, type, data):
        if type == "message":
            to = f" to {data['to']}" if data["to"] else ""
            self._line(data, f'{data["sender"]}{to}: "{data["text"]}"')
        elif type == "error":
            self._line(data, f"! {data['player']}.{data['method']}: {data['problem']} (the bot decided)")
        elif type == "event" and data["type"] not in BORING:
            event = Event(data["time"], data["turn"], data["type"], data["player"], freeze(data["data"]))
            self._line(data, describe_event(event))

    def _line(self, data, text):
        if data["turn"] != self._turn:
            self._turn = data["turn"]
            print(f"\n--- Turn {self._turn} ---" if self._turn else "--- Setup ---")
        print("  " + text, flush=True)


def summary(result, seconds: float) -> str:
    """The result in a few lines."""
    lines = [f"Winner: {result.names[result.winner]} ({result.winner})" if result.winner else "No winner: turn limit reached"]
    for color in sorted(result.seats, key=lambda c: -result.victory_points[c]):
        lines.append(f"  {result.victory_points[color]:>2} points  {color:<7} {result.names[color]}")
    lines.append(f"{result.turns} turns, {result.trades} trades, {len(result.errors)} errors, {seconds:.1f} s")
    return "\n".join(lines)


def llm_summary(players: dict) -> str:
    """Calls, tokens and time of every agent that used a language model."""
    lines = []
    for color, player in players.items():
        usage = player.llm_usage()
        if usage and usage["calls"]:
            tokens = usage["prompt_tokens"] + usage["reply_tokens"]
            lines.append(
                f"LLM use of {player.name} ({color}): {usage['calls']} calls ({usage['cache_hits']} from the cache), "
                f"{tokens:,} tokens, {usage['seconds']:.0f} s, {usage['retries']} retries, {usage['failures']} failures"
            )
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("players", nargs="+", metavar="PLAYER", help="3 or 4 players")
    parser.add_argument("--seed", type=int, default=0, help="the board and dice (default 0)")
    parser.add_argument("--log", metavar="FILE", help="where to write the log (default: logs/<players>-<seed>.jsonl)")
    parser.add_argument("--log-level", choices=["full", "compact"], default="full")
    parser.add_argument("--quiet", action="store_true", help="only print the result")
    add_game_options(parser)
    args = parser.parse_args(argv)

    players = seat_players(args.players)
    config = read_config(args)
    names = "-".join(re.sub(r"[^\w.-]", "", p.name) for p in players.values())
    path = Path(args.log or f"logs/{names}-{args.seed}.jsonl")
    listeners = [LogWriter(path, args.log_level, info={"players": args.players})]
    if not args.quiet:
        listeners.append(Narrator())
    start = time.perf_counter()
    result = Referee(players, seed=args.seed, config=config, listeners=listeners).play()
    print("\n" + summary(result, time.perf_counter() - start))
    if usage := llm_summary(players):
        print(usage)
    print(f"Log: {path}")


if __name__ == "__main__":
    run(main)
