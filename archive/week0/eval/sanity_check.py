"""Does trading matter? Pit SimpleTradeBot against NoTradeBot in several lineups.

    python eval/sanity_check.py --games 1000

Lineups (4 players), each run with SimpleTradeBot robbing the leader and with the robber
left to the built-in bot (SimpleTradeBotNoRob), so trading and robbing can be told apart:

- control: 1 trader vs 3 NoTradeBots. Nobody ever accepts, so no trade can happen.
- lone non-trader: 1 NoTradeBot vs 3 traders, who trade among themselves.
- 2 vs 2: two traders vs two NoTradeBots.

Prints a markdown table (the numbers in docs/TRADING_SANITY_CHECK.md) and saves JSON.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

from liars.evaluation import ensure_reproducible_hashing, make_tasks, run_tasks, summarize

REPO_ROOT = Path(__file__).resolve().parent.parent


def setups(trader: str) -> list[dict]:
    t, n = trader, "NoTradeBot"
    return [
        {"name": f"control: 1 {t} vs 3 {n}", "lineup": [t, n, n, n], "focus": [0], "focus_label": t,
         "null": 0.25},
        {"name": f"1 {n} vs 3 {t}", "lineup": [n, t, t, t], "focus": [0], "focus_label": n, "null": 0.25},
        {"name": f"2 {t} vs 2 {n}", "lineup": [t, t, n, n], "focus": [0, 1], "focus_label": f"{t} (either)",
         "null": 0.5},
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--games", type=int, default=1000, help="games per setup (default 1000)")
    parser.add_argument("--workers", type=int, default=os.cpu_count())
    parser.add_argument("--max-offers", type=int, default=1, help="trade offers allowed per turn (default 1)")
    parser.add_argument("--only-2v2-norob", action="store_true", help="run only the 2 vs 2 trading-only lineup")
    parser.add_argument("--out", default=str(REPO_ROOT / "eval" / "results" / "sanity_check.json"))
    args = parser.parse_args()
    ensure_reproducible_hashing()

    rows, report = [], []
    start = time.time()
    for trader in ["SimpleTradeBot", "SimpleTradeBotNoRob"]:
        for setup in setups(trader):
            if args.only_2v2_norob and not (trader == "SimpleTradeBotNoRob" and setup["focus"] == [0, 1]):
                continue
            print(f"{setup['name']} ...", flush=True)
            games = run_tasks(make_tasks(setup["lineup"], args.games, args.max_offers), workers=args.workers, progress=False)
            focus = summarize(games, setup["focus"])
            traders = [i for i, s in enumerate(setup["lineup"]) if s == trader]
            trade = summarize(games, traders)
            rate_key = "team_win_rate" if len(setup["focus"]) > 1 else "win_rate"
            rate = focus[rate_key]
            low, high = focus[rate_key + "_ci95"]
            completed_per_game = trade["offers_completed_per_game"] * len(traders)
            rows.append(
                f"| {setup['name']} | {focus['games']} | {setup['focus_label']} | "
                f"{100 * rate:.1f}% [{100 * low:.1f}, {100 * high:.1f}] | {100 * setup['null']:.0f}% | "
                f"{100 * (rate - setup['null']):+.1f} pp [{100 * (low - setup['null']):+.1f}, "
                f"{100 * (high - setup['null']):+.1f}] | {completed_per_game:.2f} | {focus['avg_game_turns']:.0f} |"
            )
            report.append({**setup, "focus_summary": focus, "trader_summary": trade})
    elapsed = time.time() - start

    print("\n| Setup | Games | Measured player | Win rate [95% CI] | Chance | Difference [95% CI] | "
          "Completed trades / game | Avg turns |")
    print("|---|---|---|---|---|---|---|---|")
    print("\n".join(rows))
    print(f"\nTotal: {len(report) * args.games} games in {elapsed:.0f}s (max offers per turn: {args.max_offers})")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, indent=1))
    print(f"Saved {args.out}")


if __name__ == "__main__":
    main()
