"""Evaluate an agent against baseline opponents.

Example (from the repo root):

    python evaluate.py --agent mentees/alice/agent.py:RuleBot \\
        --opponents NoTradeBot,SimpleTradeBot --games 500 --players 4

The games are split evenly between the opponent types. In each game your agent plays
against (players - 1) copies of one opponent type. Every game uses a fixed board seed
from eval/seeds.txt, and every seed is played once per seat, so results are comparable
between agents. Results go to eval/results/<agent>_<time>/ as results.json and summary.md.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import os
import sys
import time
from pathlib import Path

from liars.evaluation import (
    BUILTIN_AGENTS,
    RESOURCE_VALUES,
    ensure_reproducible_hashing,
    first_problems,
    hidden_info_warnings,
    label_of,
    load_agent_class,
    make_tasks,
    run_tasks,
    summarize,
    uses_llm,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--agent", required=True,
                        help=f"path/to/agent.py:ClassName, or a built-in name: {', '.join(BUILTIN_AGENTS)}")
    parser.add_argument("--opponents", default="NoTradeBot,SimpleTradeBot",
                        help="comma-separated opponent agents (default: NoTradeBot,SimpleTradeBot)")
    parser.add_argument("--games", type=int, default=500, help="total number of games (default 500)")
    parser.add_argument("--players", type=int, default=4, choices=[2, 3, 4], help="players per game (default 4)")
    parser.add_argument("--workers", type=int, default=os.cpu_count(),
                        help="parallel processes (forced to 1 for LLM agents)")
    parser.add_argument("--max-offers", type=int, default=1, help="trade offers allowed per turn (default 1)")
    parser.add_argument("--out", default=None, help="output folder (default eval/results/<agent>_<time>)")
    parser.add_argument("--log-dir", default=None, help="also write one JSONL log per game to this folder")
    parser.add_argument("--verbose", action="store_true", help="print agent errors as they happen")
    return parser.parse_args(argv)


def pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def summary_table(agent_label: str, matchups: dict, overall: dict, n_players: int) -> str:
    header = ("| Matchup | Games | Win rate (95% CI) | Avg VP | Avg turns | Offers made | Accepted | "
              "Completed | Accepted others' | Net trade value | Errors | Fallbacks |")
    lines = [header, "|" + "---|" * 12]
    for name, s in list(matchups.items()) + [("**Overall**", overall)]:
        low, high = s["win_rate_ci95"]
        lines.append(
            f"| {name} | {s['games']} | {pct(s['win_rate'])} [{pct(low)}, {pct(high)}] | {s['avg_vp']:.2f} | "
            f"{s['avg_game_turns']:.0f} | {s['offers_made_per_game']:.2f} | {s['offers_accepted_per_game']:.2f} | "
            f"{s['offers_completed_per_game']:.2f} | {s['offers_received_accepted_per_game']:.2f} | "
            f"{s['net_trade_value_per_game']:+.2f} | {s['errors_total']} | {s['fallbacks_total']} |"
        )
    notes = [
        "",
        f"Agent: **{agent_label}**. Chance level with {n_players} players: {pct(1 / n_players)}.",
        "Offers/accepted/completed/net value are per game. 'Accepted' = offers at least one opponent accepted. "
        "'Accepted others'' = opponents' offers this agent accepted.",
        "Net trade value = cards received minus cards given, weighted by "
        + ", ".join(f"{r} {v}" for r, v in RESOURCE_VALUES.items()) + ".",
        f"Win rate by seat: {overall['win_rate_by_seat']}. Truncated games (no winner): {overall['truncated_games']}.",
    ]
    if overall["llm_calls_total"]:
        games = overall["games"]
        notes.append(
            f"LLM: {overall['llm_calls_total']} calls, {overall['llm_tokens_total']} tokens "
            f"({overall['llm_calls_total'] / games:.1f} calls and {overall['llm_tokens_total'] / games:.0f} tokens per game)."
        )
    notes.append(f"Time: {overall['seconds_per_game']:.2f} s per game (one process).")
    return "\n".join(lines + notes)


def main(argv=None) -> dict:
    args = parse_args(argv)
    ensure_reproducible_hashing()  # same seed -> same game, every run
    if args.verbose:
        logging.basicConfig(level=logging.WARNING, format="%(message)s")

    opponents = [o.strip() for o in args.opponents.split(",") if o.strip()]
    for spec in [args.agent] + opponents:
        load_agent_class(spec)  # fail early on typos
    for warning in hidden_info_warnings(args.agent):
        print(f"WARNING (fair play): {warning}", file=sys.stderr)

    workers = args.workers
    if uses_llm([args.agent] + opponents):
        workers = 1
        print("LLM agent detected: running games one at a time.", file=sys.stderr)

    per_matchup = math.ceil(args.games / len(opponents))
    tasks_by_matchup = {}
    for opponent in opponents:
        lineup = [args.agent] + [opponent] * (args.players - 1)
        name = f"vs {args.players - 1}x {label_of(opponent)}"
        tasks_by_matchup[name] = make_tasks(lineup, per_matchup, args.max_offers, args.log_dir,
                                            tag=f"{label_of(opponent)}_")
    all_tasks = [t for tasks in tasks_by_matchup.values() for t in tasks]
    print(f"Playing {len(all_tasks)} games ({len(opponents)} opponent type(s) x "
          f"{len(all_tasks) // len(opponents) // args.players} seeds x {args.players} seats) "
          f"with {workers} worker(s)...", file=sys.stderr)

    start = time.time()
    games = run_tasks(all_tasks, workers=workers)
    elapsed = time.time() - start

    matchups, i = {}, 0
    games_by_matchup = {}
    for name, tasks in tasks_by_matchup.items():
        games_by_matchup[name] = games[i : i + len(tasks)]
        i += len(tasks)
        matchups[name] = summarize(games_by_matchup[name], [0])
    overall = summarize(games, [0])
    opponent_summaries = {name: summarize(g, list(range(1, args.players))) for name, g in games_by_matchup.items()}

    agent_label = label_of(args.agent)
    table = summary_table(agent_label, matchups, overall, args.players)
    print()
    print(table)
    print(f"\nTotal wall time: {elapsed:.0f}s")
    problems = first_problems(games, 0)
    if problems:
        print("\nExample agent errors (run with --verbose to see all):")
        for p in problems:
            print(f"  - {p}")

    out = Path(args.out) if args.out else REPO_ROOT / "eval" / "results" / f"{agent_label}_{time.strftime('%Y%m%d-%H%M%S')}"
    out.mkdir(parents=True, exist_ok=True)
    report = {
        "agent": args.agent,
        "opponents": opponents,
        "players": args.players,
        "max_offers_per_turn": args.max_offers,
        "games_requested": args.games,
        "games_played": len(games),
        "wall_seconds": round(elapsed, 1),
        "resource_values": RESOURCE_VALUES,
        "overall": overall,
        "matchups": matchups,
        "opponents_summary": opponent_summaries,
        "example_problems": problems,
        "games": games,
    }
    (out / "results.json").write_text(json.dumps(report, indent=1))
    (out / "summary.md").write_text(table + "\n")
    print(f"\nSaved {out / 'results.json'} and {out / 'summary.md'}")
    return report


if __name__ == "__main__":
    main()
