"""A person at the keyboard, played by a script."""

import random
import re

import pytest

from analysis.report import analyze
from catan.log import GameLog
from tools import human
from tools.human import Mistake, parse_cards, split_message


def test_parse_cards():
    assert parse_cards("1 wood, 2 ore") == {"WOOD": 1, "ORE": 2}
    assert parse_cards("wood and wood + 1 Brick") == {"WOOD": 2, "BRICK": 1}
    assert parse_cards("nothing") == {}
    for wrong in ("1 gold", "wood wood", "", "-1 wood"):
        with pytest.raises(Mistake):
            parse_cards(wrong)
    assert split_message("2 : sorry: really") == ("2", "sorry: really")


class Keyboard:
    """Types sensible and silly things at random, and remembers the screen."""

    LINES = ["", "offer 1 wood for 1 brick", "offer 1 sheep for 1 ore to trader", "counter 1 wood for 1 ore", "say hi all", "board", "cards", "chat", "help", "99", "what?", "offer wood"]

    def __init__(self, seed):
        self.rng, self.screen = random.Random(seed), []

    def show(self, text):
        self.screen.append(str(text))

    def ask(self, prompt):
        self.screen.append(prompt)
        if prompt == "discard> ":
            found = next(re.search(r"You hold (.*), and must discard (\d+)", s) for s in reversed(self.screen) if "and must discard" in s)
            cards = [r for part in found[1].split(" + ") for r in [part.split()[1]] * int(part.split()[0])]
            if self.rng.random() < 0.5:
                return "20 wood"  # not allowed
            return ", ".join(f"1 {r}" for r in self.rng.sample(cards, int(found[2])))
        if self.rng.random() < 0.5 and "Enter" not in prompt:
            return str(self.rng.randint(1, 6))
        return self.rng.choice(self.LINES)


@pytest.mark.parametrize("seed", range(4))
def test_whole_games(tmp_path, seed):
    keys, path = Keyboard(seed), tmp_path / "game.jsonl"
    args = ["rule_based", "trader", "W", "--seed", str(seed), "--log", str(path), "--set", "max_turns=60", "--name", "Asha"]
    human.main(args, keys.ask, keys.show)
    log = GameLog.load(path)
    (me,) = [c for c, name in log.names.items() if name == "Asha"]
    # Whatever was typed, nothing illegal reached the game, and the human made every decision.
    assert log.result["errors"] == []
    mine = log.decisions(me)
    assert mine and all(d["bot"] is None for d in mine)
    assert any(m["text"] == "hi all" for m in log.messages(sender=me))
    screen = "\n".join(keys.screen)
    assert "That doesn't work" in screen and "YOUR TURN" in screen
    analyze(log)


def test_hidden_cards_stay_hidden(tmp_path):
    """The screen names a stolen card only if the human was part of it."""
    keys, path = Keyboard(1), tmp_path / "game.jsonl"
    human.main(["W", "W", "W", "--seat", "BLUE", "--seed", "3", "--log", str(path), "--set", "max_turns=80"], keys.ask, keys.show)
    log = GameLog.load(path)
    for kind, text in (("steal_card", "The stolen card was"), ("dev_card_drawn", " drew ")):
        events = log.events(kind)
        seen = sum(text in line for line in keys.screen)
        assert len(events) > seen
        assert seen == sum("BLUE" in e["visible_to"] for e in events)


def play(tmp_path, lines, *args):
    """Type these lines, then stop the game."""
    screen, lines = [], iter(lines)

    def ask(prompt):
        screen.append(prompt)
        try:
            return next(lines)
        except StopIteration:
            raise EOFError from None

    with pytest.raises(KeyboardInterrupt):
        human.main(["F", "F", "F", "--seat", "RED", "--seed", "4", "--log", str(tmp_path / "g.jsonl"), *args], ask, lambda text: screen.append(str(text)))
    return screen, GameLog.load(tmp_path / "g.jsonl")


def test_choosing_any_node(tmp_path):
    screen, log = play(tmp_path, ["node 999", "node 33"])
    assert any("not one of the options" in s for s in screen)
    assert log.events("build_settlement")[0]["data"]["node"] == 33


def test_talking_and_trading(tmp_path):
    start = ["1", "1", "1", "1"]
    screen, log = play(tmp_path, [*start, "say to blue: I have no ore", "offer 1 wood for 2 ore to blue : please", "offer 1 wood for 1 wood"])
    first, second = log.messages(sender="RED")
    assert (first["text"], first["to"]) == ("I have no ore", "BLUE")
    assert second["text"] == "please" and second["offer_id"] == 1
    (offer,) = log.events("offer")[:1]
    assert offer["data"]["give"] == {"WOOD": 1} and offer["data"]["want"] == {"ORE": 2} and offer["data"]["to"] == ["BLUE"]
    assert any("can't trade a resource for itself" in s for s in screen)


def test_skipping(tmp_path):
    """After "skip" nobody asks again until our next turn, except about offers to us."""
    end = ["1", "1", "1", "1"]
    keys = {"windows": 0}

    def ask(prompt):
        if end:
            return end.pop(0)
        if "skip" in prompt:
            keys["windows"] += 1
            return "skip"
        if "7 was rolled" in prompt:
            return ""
        return str(end_turn[0])

    end_turn = [1]

    def show(text):
        """Remember how to end the turn. For every other menu, take the first option."""
        if found := re.match(r"\s+(\d+)\. (.*)", str(text)):
            if found[1] == "1" or found[2] == "End your turn":
                end_turn[0] = int(found[1])

    config = ["--set", "max_turns=8", "--set", "discard_limit=50"]
    human.main(["F", "F", "F", "--seat", "RED", "--seed", "4", "--log", str(tmp_path / "g.jsonl"), *config], ask, show)
    assert keys["windows"] == 2  # once per round


def test_wrong_arguments():
    with pytest.raises(ValueError, match="2 or 3 opponents"):
        human.main(["F"])
    with pytest.raises(ValueError, match="seats are RED, BLUE, WHITE"):
        human.main(["F", "F", "--seat", "ORANGE"])
