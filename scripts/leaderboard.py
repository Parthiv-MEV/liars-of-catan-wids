"""The weekly leaderboard: one row per evaluation in a folder, best victory points first.

    for agent in mentees/*/agent.py; do
        name=$(basename "$(dirname "$agent")"); [ "$name" = _template ] && continue
        python -m tools.evaluate "$agent" --out "results/week3/$name"
    done
    python scripts/leaderboard.py results/week3

Ranked by victory points, because they vary less than wins. docs/MENTOR_GUIDE.md explains it.
"""

from __future__ import annotations

import argparse
import glob
import json
from pathlib import Path


def rows(folder: str) -> list[dict]:
    found = []
    for path in glob.glob(f"{folder}/*/results.json"):
        r = json.loads(Path(path).read_text(encoding="utf-8"))
        me = r["agents"][r["agent"]]
        low, high = r["points_interval"]
        found.append({
            "agent": r["agent"], "games": r["games"], "points": r["points"], "range": (high - low) / 2,
            "win_rate": me["win_rate"], "trade_value": r["trade_value"][0], "errors": r["errors"],
            "calls": (me.get("llm_calls") or 0) / r["games"] if r["games"] else 0,
        })  # fmt: skip
    return sorted(found, key=lambda row: row["points"], reverse=True)


def table(found: list[dict]) -> str:
    lines = [
        "| Rank | Agent | Games | Victory points | Win rate | Trade value | Errors | LLM calls per game |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for rank, r in enumerate(found, 1):
        lines.append(
            f"| {rank} | {r['agent']} | {r['games']} | {r['points']:.2f} ± {r['range']:.2f} | {r['win_rate']:.0%} "
            f"| {r['trade_value']:+.2f} | {r['errors']} | {r['calls']:.0f} |"
        )
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", help="a folder with one evaluation per agent, e.g. results/week3")
    args = parser.parse_args(argv)
    found = rows(args.folder)
    if not found:
        parser.error(f"no results.json in the folders inside {args.folder}")
    print(table(found))
    print("\nVictory points are an average with its 95% range. Rows whose ranges overlap may be in either order.")


if __name__ == "__main__":
    main()
