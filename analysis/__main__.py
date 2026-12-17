"""Measure lies, promises and trades in game logs.

    python -m analysis logs/game.jsonl              # one game
    python -m analysis logs/*.jsonl --llm           # many games, with the model in llm.toml

Writes ``<log>.analysis.json`` next to every log, and prints a summary.
"""

from __future__ import annotations

import argparse

from analysis.report import analyze, combined_report, game_report, save
from catan.log import GameLog
from tools.common import run


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m analysis", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("logs", nargs="+", metavar="LOG", help=".jsonl or .jsonl.gz files")
    parser.add_argument("--llm", action="store_true", help="find claims and promises with the analysis model in llm.toml. Recommended")
    args = parser.parse_args(argv)
    llm = None
    if args.llm:
        from llm import LLM, LLMConfig

        llm = LLM(LLMConfig.for_analysis())
    analyses = []
    for path in args.logs:
        analyses.append(analyze(GameLog.load(path), llm))
        written = save(analyses[-1], path)
    print(game_report(analyses[0]) if len(analyses) == 1 else combined_report(analyses))
    print(f"Details: {written}" if len(analyses) == 1 else f"Details: {len(analyses)} .analysis.json files next to the logs")
    if llm and llm.usage["failures"]:
        print(f"Warning: the model failed on {llm.usage['failures']} messages; simple patterns were used for those.")


if __name__ == "__main__":
    run(main)
