"""Notebooks can't be run here, but they can be checked for mistakes."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
NOTEBOOKS = sorted((ROOT / "notebooks").glob("*.ipynb"))


def cells(path):
    notebook = json.loads(path.read_text(encoding="utf-8"))
    assert notebook["nbformat"] == 4
    return ["".join(c["source"]) for c in notebook["cells"] if c["cell_type"] == "code"]


@pytest.mark.parametrize("path", NOTEBOOKS, ids=lambda p: p.name)
def test_code_compiles(path):
    for source in cells(path):
        # Shell lines (!...) and magics (%...) aren't Python.
        python = re.sub(r"^(\s*)[!%].*$", r"\1pass", source, flags=re.MULTILINE)
        compile(python, path.name, "exec")


@pytest.mark.parametrize("path", NOTEBOOKS, ids=lambda p: p.name)
def test_commands_exist(path):
    """Every `python -m something` and `python file.py` in a notebook is a real command."""
    for source in cells(path):
        for module in re.findall(r"python -m (\S+)", source):
            help_text = subprocess.run([sys.executable, "-m", module, "--help"], cwd=ROOT, capture_output=True, text=True)
            assert help_text.returncode == 0, module
        for file in re.findall(r"python ((?:scripts|finetune)/\S+\.py)", source):
            assert (ROOT / file).exists()
