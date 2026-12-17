"""How much trading do different opponents allow? Used to choose the default opponents.

Seats one agent against three F bots, then against three traders, on the same boards and
in every seat. Results are in docs/EVALUATION.md.

    python scripts/compare_opponents.py --games 40
"""

from __future__ import annotations

import argparse
import multiprocessing
import time
from statistics import mean

from agents import load_player
from catan import Listener, play_game

SEATS = ("RED", "BLUE", "WHITE", "ORANGE")


class Trades(Listener):
    """Counts one player's offers and trades."""

    def __init__(self, color: str):
        self.color = color
        self.offers_made = self.own_offers_taken = self.trades = self.offers_received = 0
        self._mine = set()

    def record(self, type, data):
        if type != "event":
            return
        d = data["data"]
        if data["type"] == "offer" and data["player"] == self.color:
            self.offers_made += 1
            self._mine.add(d["offer_id"])
        elif data["type"] == "offer" and self.color in d["to"]:
            self.offers_received += 1
        elif data["type"] == "trade" and self.color in d["gave"]:
            self.trades += 1
            self.own_offers_taken += d["offer_id"] in self._mine


def play(job):
    agent, opponent, seed, seat = job
    players = {c: load_player(agent if i == seat else opponent) for i, c in enumerate(SEATS)}
    trades = Trades(SEATS[seat])
    start = time.perf_counter()
    result = play_game(players, seed=seed, listeners=[trades])
    return {
        "won": result.winner == SEATS[seat],
        "turns": result.turns,
        "all trades": result.trades,
        "my trades": trades.trades,
        "offers made": trades.offers_made,
        "offers taken": trades.own_offers_taken,
        "offers received": trades.offers_received,
        "seconds": time.perf_counter() - start,
        "errors": len(result.errors),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--games", type=int, default=40, help="boards per pairing; each is played from all 4 seats")
    parser.add_argument("--agents", nargs="+", default=["F", "trader"])
    parser.add_argument("--opponents", nargs="+", default=["F", "trader"])
    args = parser.parse_args()
    names = ["won", "turns", "all trades", "my trades", "offers made", "offers taken", "offers received", "seconds", "errors"]
    print("| agent | opponents | " + " | ".join(names) + " |")
    print("|---" * (len(names) + 2) + "|")
    with multiprocessing.Pool() as pool:
        for agent in args.agents:
            for opponent in args.opponents:
                jobs = [(agent, opponent, seed, seat) for seed in range(args.games) for seat in range(4)]
                games = pool.map(play, jobs, chunksize=2)
                values = [f"{mean(g[n] for g in games):.2f}" for n in names]
                print(f"| {agent} | 3 x {opponent} | " + " | ".join(values) + " |", flush=True)


if __name__ == "__main__":
    main()
