"""The template, the mentee folder and the examples."""

import ast
from pathlib import Path

import pytest

from agents import load_player
from agents.template.agent import MyAgent
from analysis.report import analyze
from catan import GameConfig, Listener, Player, play_game
from catan.log import GameLog, LogWriter

ROOT = Path(__file__).parent.parent
SEATS = ("RED", "BLUE", "WHITE", "ORANGE")
METHODS = [n for n in vars(Player) if n.startswith(("choose_", "on_", "talk", "respond_"))]


@pytest.mark.parametrize("seed", range(3))
def test_four_unmodified_templates_finish_a_game(seed):
    result = play_game({c: MyAgent() for c in SEATS}, seed=seed)
    assert result.winner and result.errors == []


def test_template_plays_exactly_like_the_bot():
    blank = play_game({c: MyAgent() for c in SEATS}, seed=4)
    bot = play_game({c: Player("F") for c in SEATS}, seed=4)
    assert (blank.winner, blank.turns, blank.victory_points) == (bot.winner, bot.turns, bot.victory_points)


def test_every_method_is_in_the_template_with_a_docstring():
    assert set(METHODS) <= set(vars(MyAgent))
    for name in METHODS:
        assert getattr(MyAgent, name).__doc__, name


def test_template_is_still_blank():
    tree = ast.parse((ROOT / "agents/template/agent.py").read_text())
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef))
    for method in (node for node in cls.body if isinstance(node, ast.FunctionDef)):
        body = [ast.unparse(statement) for statement in method.body[1:]]
        assert body in ([], ["return None"], ["return self.delegate()"]), method.name


def test_mentee_folder_has_the_same_template():
    assert (ROOT / "mentees/_template/agent.py").read_text() == (ROOT / "agents/template/agent.py").read_text()
    assert (ROOT / "mentees/_template/REPORT.md").exists()


class Watch(Listener):
    def __init__(self):
        self.events, self.messages = [], []

    def record(self, type, data):
        if type == "event":
            self.events.append(data)
        elif type == "message":
            self.messages.append(data)


def test_rule_based_example():
    trades = messages = 0
    for seed in range(6):
        watch = Watch()
        players = {"RED": load_player("rule_based"), "BLUE": Player("F"), "WHITE": load_player("trader"), "ORANGE": Player("W")}
        result = play_game(players, seed=seed, listeners=[watch])
        assert result.errors == []
        trades += sum(e["type"] == "trade" and "RED" in e["data"]["gave"] for e in watch.events)
        messages += len(watch.messages)
    assert trades and messages


def test_rule_based_example_keeps_its_word(tmp_path):
    """Measured with the analysis: no lies, no broken promises, and no trades with someone it boycotts."""
    kept = 0
    for seed in range(25):
        path = tmp_path / f"{seed}.jsonl"
        players = {"RED": load_player("trader"), "BLUE": load_player("rule_based"), "WHITE": load_player("trader"), "ORANGE": load_player("trader")}
        result = play_game(players, seed=seed, listeners=[LogWriter(path, "compact")])
        assert result.errors == []
        statements = analyze(GameLog.load(path))["statements"]
        assert not [s for s in statements if s["status"] in ("broken", "false")]
        kept += sum(s["status"] == "kept" for s in statements)
    assert kept > 5


def test_rule_based_example_survives_odd_rules():
    config = GameConfig(max_messages_per_turn=0, allow_gifts=False, max_offers_active=0, max_turns=200)
    result = play_game({c: load_player("rule_based") for c in SEATS}, seed=1, config=config)
    assert all(e["kind"] == "dropped" for e in result.errors)
