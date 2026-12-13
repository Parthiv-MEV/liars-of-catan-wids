"""Tests for the evaluation pipeline."""

import json
import runpy
import sys
from pathlib import Path

from liars.evaluation import hidden_info_warnings, load_agent_class, make_tasks, run_tasks, summarize
from liars.stats import wilson_interval

ROOT = Path(__file__).resolve().parent.parent


def test_wilson_interval():
    low, high = wilson_interval(30, 100)
    assert round(low, 3) == 0.219 and round(high, 3) == 0.396
    assert wilson_interval(0, 0) == (0.0, 1.0)
    low, high = wilson_interval(0, 50)
    assert low == 0.0 and high < 0.08


def test_every_seed_is_played_in_every_seat():
    tasks = make_tasks(["SimpleTradeBot", "NoTradeBot", "NoTradeBot", "NoTradeBot"], n_games=8)
    games = run_tasks(tasks, workers=2, progress=False)
    assert len(games) == 8
    by_seed, colors = {}, {}
    for g in games:
        color, agent = next((c, p) for c, p in g["players"].items() if p["index"] == 0)
        by_seed.setdefault(g["seed"], []).append(agent["seat"])
        colors.setdefault(g["seed"], []).append(color)
    assert len(by_seed) == 2
    assert all(sorted(seats) == [0, 1, 2, 3] for seats in by_seed.values())
    assert all(len(set(c)) == 4 for c in colors.values())  # and every color
    s = summarize(games, [0])
    assert s["games"] == 8 and 0 <= s["win_rate"] <= 1 and s["chance_level"] == 0.25


def test_load_agent_from_file_and_fair_play_scan(tmp_path):
    agent_file = tmp_path / "my_agent.py"
    agent_file.write_text(
        "from liars.agent import Agent\n"
        "class Peeker(Agent):\n"
        "    def propose_trade(self, game):\n"
        "        x = game.state.player_state  # cheating\n"
        "        return None\n"
    )
    spec = f"{agent_file}:Peeker"
    assert load_agent_class(spec).__name__ == "Peeker"
    warnings = hidden_info_warnings(spec)
    assert len(warnings) == 1 and "player_state" in warnings[0]
    assert hidden_info_warnings(str(ROOT / "agents" / "example_llm_agent.py") + ":ExampleLLMAgent") == []


def test_evaluate_cli(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONHASHSEED", "0")  # otherwise the script restarts itself
    out = tmp_path / "out"
    monkeypatch.setattr(sys, "argv", ["evaluate.py", "--agent", "SimpleTradeBot", "--opponents",
                                      "NoTradeBot,SimpleTradeBot", "--games", "8", "--workers", "2",
                                      "--out", str(out), "--log-dir", str(tmp_path / "logs")])
    runpy.run_path(str(ROOT / "evaluate.py"), run_name="__main__")
    report = json.loads((out / "results.json").read_text())
    assert report["games_played"] == 8
    assert set(report["matchups"]) == {"vs 3x NoTradeBot", "vs 3x SimpleTradeBot"}
    assert (out / "summary.md").read_text().startswith("| Matchup")
    assert len(list((tmp_path / "logs").glob("*.jsonl"))) == 8


def test_mentee_template_runs():
    spec = str(ROOT / "mentees" / "_template" / "agent.py") + ":MyAgent"
    assert hidden_info_warnings(spec) == []
    games = run_tasks(make_tasks([spec, "SimpleTradeBot", "SimpleTradeBot", "NoTradeBot"], n_games=4),
                      workers=1, progress=False)
    me = [p for g in games for p in g["players"].values() if p["index"] == 0]
    assert all(p["errors"] == 0 and p["invalid"] == 0 for p in me)
