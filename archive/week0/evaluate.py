"""Shortcut so you can run `python evaluate.py ...` from the repo root. The real script is eval/evaluate.py."""

import runpy
from pathlib import Path

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).resolve().parent / "eval" / "evaluate.py"), run_name="__main__")
