"""Logs contain the whole game, and can be read back."""

import json

import pytest

from agents.counting import CardCounter
from catan import GameConfig, Listener, Player, play_game
from catan.log import GameLog, LogWriter
from catan.types import Event, SendMessage, plain
from tests.helpers import RED, Scripted, main_phase
from tests.random_agent import RandomAgent

SEATS = ("RED", "BLUE", "WHITE", "ORANGE")


class Observations(Listener):
    """Keeps the original observations, to compare with the log."""

    def __init__(self):
        self.by_seq = {}

    def record(self, type, data):
        if type == "decision":
            self.by_seq[data["seq"]] = plain(data["observation"])


def write_game(path, level="full", seed=1, keep=None, **config):
    players = {c: RandomAgent(seed * 10 + i) for i, c in enumerate(SEATS)}
    listeners = [LogWriter(path, level, info={"note": "test"}), *([keep] if keep else [])]
    config = GameConfig(**{"max_turns": 150, "private_messages": True, **config})
    return play_game(players, seed=seed, config=config, listeners=listeners)


@pytest.fixture(scope="module")
def logged(tmp_path_factory):
    path, keep = tmp_path_factory.mktemp("logs") / "game.jsonl", Observations()
    result = write_game(path, keep=keep)
    return result, GameLog.load(path), keep, path


def test_header_and_result(logged):
    result, log, _, _ = logged
    assert log.header["seed"] == 1 and log.header["level"] == "full" and log.header["info"] == {"note": "test"}
    assert log.header["versions"]["catanatron"] and log.header["config"]["private_messages"] is True
    assert log.result["winner"] == result.winner and log.result["trades"] == result.trades
    assert log.names == {c: "RandomAgent" for c in SEATS}


def test_records_are_in_order(logged):
    seqs = [r["seq"] for r in logged[1].records]
    assert seqs == list(range(1, len(seqs) + 1))


@pytest.mark.parametrize("public_discards", [True, False])
def test_every_card_movement_can_be_reconstructed(tmp_path, public_discards):
    """Follow the events alone, and end up with the true hands every time."""
    for seed in range(4):
        path = tmp_path / f"{seed}.jsonl"
        write_game(path, "compact", seed, public_discards=public_discards)
        log = GameLog.load(path)
        counter, checked = CardCounter("", SEATS), 0
        for r in log.records:
            # The steal itself says nothing about the card; steal_card does. Secret discards likewise.
            if r["type"] == "event" and r["event"] != "steal" and not (r["event"] == "discard" and "cards" not in r["data"]):
                counter._apply(Event(r["time"], r["turn"], r["event"], r["player"], r["data"]))
            elif r["type"] == "state":
                for color, hand in log.hands_at(r["seq"]).items():
                    assert {k: n for k, (n, _) in counter.ranges(color).items() if n} == hand, (seed, r["seq"], color)
                checked += 1
        assert checked > 100


def test_observations_can_be_rebuilt(logged):
    _, log, keep, _ = logged
    decisions = log.decisions()
    assert len(decisions) == len(keep.by_seq) > 100
    for decision in decisions[:: max(1, len(decisions) // 60)]:
        rebuilt = log.observation(decision)
        assert rebuilt == json.loads(json.dumps(keep.by_seq[decision["seq"]]))


def test_hands_by_turn(logged):
    _, log, _, _ = logged
    for turn in (0, 3, 20):
        ends = [s for s in log.states if s["turn"] <= turn]
        assert log.hands_at_turn(turn) == {c: p["hand"] for c, p in ends[-1]["players"].items()}


def test_offers_have_outcomes(logged):
    _, log, _, _ = logged
    offers = log.offers().values()
    outcomes = {o["outcome"] for o in offers}
    assert {"trade", "rejected"} <= outcomes
    assert sum(o["outcome"] in ("trade", "gift") for o in offers) == log.result["trades"]
    assert any(o["unbacked"] for o in offers) and not all(o["unbacked"] for o in offers)


def test_compact_is_smaller_and_still_useful(tmp_path):
    write_game(tmp_path / "full.jsonl")
    write_game(tmp_path / "small.jsonl", "compact")
    write_game(tmp_path / "small.jsonl.gz", "compact")
    full, small, packed = ((tmp_path / n).stat().st_size for n in ("full.jsonl", "small.jsonl", "small.jsonl.gz"))
    assert packed < small / 4 and small < full / 2
    log, big = GameLog.load(tmp_path / "small.jsonl.gz"), GameLog.load(tmp_path / "full.jsonl")
    assert log.messages() == big.messages() and log.offers() == big.offers()
    with pytest.raises(ValueError, match="compact"):
        log.observation(log.decisions()[0])


def test_interrupted_games_can_be_read(tmp_path, logged):
    lines = logged[3].read_text().splitlines(keepends=True)
    path = tmp_path / "cut.jsonl"
    path.write_text("".join(lines[:500]) + lines[500][:20])
    log = GameLog.load(path)
    assert len(log.records) == 500 and log.result is None


def test_not_a_log(tmp_path):
    path = tmp_path / "x.jsonl"
    path.write_text('{"type": "event"}\n')
    with pytest.raises(ValueError, match="not a game log"):
        GameLog.load(path)


def test_reasoning_is_logged_but_not_shown():
    from tests.helpers import Recorder

    log, blue = Recorder(), Scripted()
    red = Scripted(choose_action=[SendMessage("I have no ore.", reasoning="a lie")])
    ref = main_phase(listeners=[log], RED=red, BLUE=blue)
    ref._main_phase(RED)
    assert log.of("message")[0]["reasoning"] == "a lie"
    assert all("a lie" not in str(plain(obs)) for _, obs, _ in blue.calls)


def test_header_without_installed_packages(tmp_path, monkeypatch):
    """Running from a copied folder, without pip install, must still work."""
    from importlib.metadata import PackageNotFoundError

    import catan.log

    def missing(name):
        raise PackageNotFoundError(name)

    monkeypatch.setattr(catan.log, "version", missing)
    play_game({c: Player("W") for c in ("RED", "BLUE", "WHITE")}, seed=1, config=GameConfig(max_turns=2), listeners=[LogWriter(tmp_path / "g.jsonl")])
    assert GameLog.load(tmp_path / "g.jsonl").header["versions"] == {"catanatron": "unknown", "liars-of-catan": "unknown"}
