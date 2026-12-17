"""Tests for the JSONL game logger."""

from liars.baselines import SimpleTradeBot
from liars.game_loop import play_game
from liars.logger import GameLogger, hands_at_turn_start, read_log, trades
from tests.conftest import COLORS


def test_logger_writes_true_hands_and_trades(tmp_path):
    path = tmp_path / "game.jsonl"
    result = play_game([SimpleTradeBot(c) for c in COLORS], seed=5, logger=GameLogger(path))
    events = read_log(path)

    assert events[0]["type"] == "game_start" and events[0]["seed"] == 5
    assert events[-1]["type"] == "game_end"
    assert events[-1]["winner"] == result.winner.value
    actions = [e for e in events if e["type"] == "action"]
    assert all(set(e["hands"]) == {c.value for c in COLORS} for e in actions)
    assert len(trades(events)) == len(result.trades)

    # the hands at the start of a turn equal the hands after the previous turn's last action
    hands = hands_at_turn_start(events)
    last_of_turn = {}
    for e in actions:
        last_of_turn[e["turn"]] = e["hands"]
    for turn in list(hands)[1:]:
        assert hands[turn] == last_of_turn[turn - 1]

    # trade events contain the true hands before and after
    done = [t for t in trades(events) if t["outcome"] == "completed"]
    assert done and all("hands_before" in t and "hands_after" in t for t in done)
