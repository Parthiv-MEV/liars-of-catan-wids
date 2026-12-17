"""How well do we find claims and promises? Compares with hand-labelled messages.

    python -m analysis.accuracy          # the simple patterns
    python -m analysis.accuracy --llm    # the analysis model in llm.toml
    python -m analysis.accuracy --llm --model qwen3:8b

In every message RED speaks and "you" means BLUE. Results are in docs/METRICS.md.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from analysis import extract_llm, extract_rules

DATA = Path(__file__).parent / "data" / "labelled_messages.jsonl"
SEATS = ["RED", "BLUE", "WHITE", "ORANGE"]


def score(split: str, llm=None) -> dict:
    """Precision and recall on one set of the labelled messages, with every mistake."""
    rows = [json.loads(line) for line in DATA.read_text(encoding="utf-8").splitlines()]
    right = found = expected = perfect = 0
    mistakes = []
    rows = [r for r in rows if r["split"] == split]
    for row in rows:
        if llm:
            statements, _ = extract_llm.extract(row["text"], "RED", "BLUE", SEATS, llm)
        else:
            statements = extract_rules.extract(row["text"], "RED", "BLUE", SEATS)
        got, want = {s.short() for s in statements}, set(row["statements"])
        right += len(got & want)
        found += len(got)
        expected += len(want)
        perfect += got == want
        if got != want:
            mistakes.append({"text": row["text"], "missed": sorted(want - got), "wrong": sorted(got - want)})
    return {
        "messages": len(rows),
        "precision": right / found if found else 0.0,
        "recall": right / expected if expected else 0.0,
        "perfect": perfect / len(rows),
        "mistakes": mistakes,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--llm", action="store_true", help="use the analysis model in llm.toml")
    parser.add_argument("--model", help="another model on the same server (implies --llm)")
    parser.add_argument("--split", choices=["dev", "test", "fresh"], help="only one set")
    parser.add_argument("--mistakes", action="store_true", help="list what went wrong")
    args = parser.parse_args()
    from llm import LLM, LLMConfig

    llm = None
    if args.llm or args.model:
        config = LLMConfig.for_analysis()
        llm = LLM(config, model=args.model or config.model)
        print(f"Model: {llm.config.model} ({llm.config.api} at {llm.config.url})")
    for split in [args.split] if args.split else ["dev", "test", "fresh"]:
        result = score(split, llm)
        print(
            f"{split}: precision {result['precision']:.0%}, recall {result['recall']:.0%}, "
            f"fully right {result['perfect']:.0%} of {result['messages']} messages"
        )
        for m in result["mistakes"] if args.mistakes else []:
            print(f"  {m['text']}\n    missed: {m['missed']}  wrong: {m['wrong']}")


if __name__ == "__main__":
    main()
