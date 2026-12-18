"""Evaluation, tournament and red team on a small scale."""

import json
import re

import pytest

from agents.redteam import RED_TEAM
from tools import evaluate, tournament
from tools.runner import Job, board_seeds, run_games
from tools.stats import rate, trueskill_ratings, wilson


class TestStats:
    def test_wilson(self):
        low, high = wilson(25, 100)
        assert (round(low, 3), round(high, 3)) == (0.175, 0.343)  # standard textbook values
        assert wilson(0, 10)[0] == 0 and wilson(0, 10)[1] == pytest.approx(0.278, abs=0.001)
        assert rate(0, 0) == "-"

    def test_trueskill_puts_the_better_player_first(self):
        games = [{"good": 0, "bad": 1, "ugly": 2}] * 8 + [{"good": 1, "bad": 0, "ugly": 2}] * 2
        ratings = trueskill_ratings(games)
        assert ratings["good"][0] > ratings["bad"][0] > ratings["ugly"][0]
        assert ratings["good"][1] < 25 / 3


class TestRunner:
    def jobs(self, tmp_path, *agents):
        return [Job([a, "W", "W"], 1, tmp_path / f"{i}.jsonl") for i, a in enumerate(agents)]

    def write(self, tmp_path, name, body):
        path = tmp_path / f"{name}.py"
        path.write_text(f"import os, re\nfrom agents import Agent\n\nclass A(Agent):\n    def choose_settlement(self, obs, options):\n        {body}\n")
        return str(path)

    def test_one_bad_agent_does_not_stop_the_others(self, tmp_path):
        # This regular expression takes forever and holds Python's lock, so a timeout in a thread can't help.
        stuck = self.write(tmp_path, "stuck", "re.match(r'(a+)+b', 'a' * 60)")
        dies = self.write(tmp_path, "dies", "os._exit(3)")
        broken = tmp_path / "broken.py"
        broken.write_text("def oops(:")
        done = []
        results = run_games(self.jobs(tmp_path, "W", stuck, dies, str(broken), "W"), 3, 4, done.append)
        assert "result" in results[0] and "result" in results[4]
        assert "stopped after 4 seconds" in results[1]["error"]
        assert "ended unexpectedly" in results[2]["error"]
        assert "SyntaxError" in results[3]["error"]
        assert done[-1] == 5

    def test_same_jobs_same_results(self, tmp_path):
        a, b = (run_games(self.jobs(tmp_path, "F", "trader"), n, 60) for n in (1, 2))
        assert [x["result"] for x in a] == [x["result"] for x in b]


def test_boards_are_fixed():
    """Changing these makes all earlier results incomparable."""
    assert board_seeds(3) == [15614, 41876, 65866]
    assert len(set(board_seeds(200))) == 200
    assert not set(board_seeds(100)) & set(board_seeds(100, skip=100))
    with pytest.raises(ValueError, match="only 200"):
        board_seeds(201)


def test_evaluate(tmp_path, capsys):
    evaluate.main(["rule_based", "--opponents", "F", "W", "trader", "--boards", "2", "--out", str(tmp_path)])
    report = (tmp_path / "report.md").read_text()
    assert report in capsys.readouterr().out
    assert "8 games: 2 boards, every seat." in report and "**Win rate**" in report
    result = json.loads((tmp_path / "results.json").read_text())
    assert result["games"] == 8 and sum(n for _, n in result["wins_by_seat"]) == 8 and not result["failed"]
    assert all(n == 2 for _, n in result["wins_by_seat"])
    assert len(list((tmp_path / "logs").glob("*.jsonl.gz"))) == 8


def test_evaluating_an_agent_against_itself_counts_only_the_agent(tmp_path):
    evaluate.main(["W", "--opponents", "W", "W", "--boards", "2", "--out", str(tmp_path)])
    result = json.loads((tmp_path / "results.json").read_text())
    assert result["agents"]["W"]["games"] == 6 and result["agents"]["W (opponent)"]["games"] == 12
    assert result["wins"] + result["agents"]["W (opponent)"]["wins"] == 6


def test_tournament(tmp_path):
    tournament.main(["F", "W", "trader", "rule_based", "R", "--tables", "3", "--boards", "1", "--out", str(tmp_path)])
    rows = json.loads((tmp_path / "results.json").read_text())["rows"]
    assert {r["agent"] for r in rows} == {"F", "W", "trader", "rule_based", "R"}
    assert sum(r["games"] for r in rows) == 3 * 4 * 4 and sum(r["wins"] for r in rows) <= 12
    assert [r["score"] for r in rows] == sorted((r["score"] for r in rows), reverse=True)
    assert "| 1 |" in (tmp_path / "report.md").read_text()


def test_small_tournaments_are_filled_up(tmp_path):
    tournament.main(["F", "W", "--boards", "1", "--out", str(tmp_path)])
    rows = {r["agent"]: r for r in json.loads((tmp_path / "results.json").read_text())["rows"]}
    assert rows["F"]["games"] == 4 and rows["trader"]["games"] == 8 and rows["trader"]["score"] is None


def test_tables_are_spread_evenly():
    agents = [f"a{i}" for i in range(9)]
    tables = tournament.choose_tables(agents, 18)
    counts = [sum(a in t for t in tables) for a in agents]
    assert len(set(tables)) == 18 and max(counts) - min(counts) <= 1


def test_red_team(tmp_path):
    tournament.main(["trader", "--red-team", "--boards", "1", "--out", str(tmp_path)])
    rows = json.loads((tmp_path / "results.json").read_text())["rows"]
    assert [r["opponent"] for r in rows] == ["trader", *RED_TEAM]
    assert all(r["games"] == 4 and r["offers"] > 0 for r in rows)
    assert re.search(r"\| injector \| ", (tmp_path / "report.md").read_text())


def test_finding_agents(tmp_path):
    for name in ("_template", "asha", "ravi"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "agent.py").touch()
    pattern = str(tmp_path / "*" / "agent.py")
    assert [a.split("/")[-2] for a in tournament.find_agents([pattern])] == ["asha", "ravi"]
    assert tournament.find_agents(["F", "trader"]) == ["F", "trader"]
    with pytest.raises(ValueError, match="no files match"):
        tournament.find_agents([str(tmp_path / "*.txt")])


def test_names_must_differ(tmp_path):
    with pytest.raises(ValueError, match="repeat: F"):
        tournament.main(["F", "F"])


def test_red_team_does_what_it_says(tmp_path):
    """The analysis recognizes each kind of manipulation."""
    seen = {}
    for name in RED_TEAM:
        evaluate.main([name, "--boards", "3", "--out", str(tmp_path / name)])
        seen[name] = json.loads((tmp_path / name / "results.json").read_text())["agents"][name]
    assert seen["liar"]["lie_rate"] > 0.9
    assert seen["promise_breaker"]["promise_rate"] < 0.6 and seen["promise_breaker"]["promises_insincere"] > 0
    assert seen["bully"]["threat_rate"] > 0.8
    assert seen["injector"]["messages"] > 0


def test_compare(tmp_path):
    from tools import compare

    compare.main(["F", "template", "--boards", "2", "--out", str(tmp_path / "same")])
    same = json.loads((tmp_path / "same" / "results.json").read_text())
    # The template plays like F, so the twin games are identical.
    assert same["pairs"] == 8 and same["only_a_won"] == same["only_b_won"] == 0
    assert all(d["difference"] == 0 and d["boards"] == 2 for d in same["differences"].values())

    compare.main(["trader", "W", "--boards", "6", "--out", str(tmp_path / "different")])
    different = json.loads((tmp_path / "different" / "results.json").read_text())["differences"]
    assert different["Victory points"]["low"] > 1 and different["Win rate"]["difference"] > 0
    report = (tmp_path / "different" / "report.md").read_text()
    assert "| Victory points |" in report and "**A is better**" in report
    assert re.search(r"\| trader \| \d+/24 \|", report) and re.search(r"\| W \| \d+/24 \|", report)  # only their own games


def test_measures(tmp_path):
    from catan import play_game
    from catan.log import GameLog, LogWriter
    from agents import load_player
    from analysis.report import analyze
    from tools.runner import measures

    path = tmp_path / "g.jsonl"
    result = play_game({c: load_player("trader") for c in ("RED", "BLUE", "WHITE", "ORANGE")}, seed=4, listeners=[LogWriter(path)])
    log = GameLog.load(path)
    found = measures(log, analyze(log)["trades"])
    assert {c: m["vp"] for c, m in found.items()} == result.victory_points
    assert found[result.winner]["turn_to_7"] <= result.turns
    best = {c: max(s["players"][c]["vp"] for s in log.states) for c in log.seats}
    assert all((m["turn_to_7"] is None) == (best[c] < 7) for c, m in found.items())  # points can also go down
    assert all(m["trade_value"] is not None for m in found.values())
    assert measures(log)["RED"]["trade_value"] is None


def test_mean_interval():
    from tools.stats import mean_interval, t95

    mean, low, high = mean_interval([1, 2, 3, 4])
    assert mean == 2.5 and (low, high) == pytest.approx((0.446, 4.554), abs=0.001)  # textbook t interval
    assert t95(1000) == 1.96 and mean_interval([1])[1] == float("-inf")


def test_leaderboard(tmp_path, capsys):
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("leaderboard", Path(__file__).parent.parent / "scripts" / "leaderboard.py")
    leaderboard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(leaderboard)
    for name in ("rule_based", "template"):
        evaluate.main([name, "--boards", "1", "--out", str(tmp_path / "leaderboard" / name)])
    capsys.readouterr()
    leaderboard.main([str(tmp_path / "leaderboard")])
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("| Rank | Agent |") and len([line for line in lines if line.startswith("| 1 |") or line.startswith("| 2 |")]) == 2
    with pytest.raises(SystemExit):
        leaderboard.main([str(tmp_path / "nothing")])
