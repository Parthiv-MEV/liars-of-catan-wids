"""The command-line tools, run the way a mentee would."""

import pytest

from catan.log import GameLog
from tools import play
from tools.common import run


def test_play_writes_a_log(tmp_path, capsys):
    path = tmp_path / "game.jsonl"
    play.main(["rule_based", "F", "W", "--seed", "3", "--log", str(path), "--set", "max_turns=30"])
    out = capsys.readouterr().out
    assert "--- Turn 1 ---" in out and str(path) in out
    log = GameLog.load(path)
    assert log.header["level"] == "full" and log.header["config"]["max_turns"] == 30
    assert log.names["RED"] == "rule_based"


def test_equal_agents_get_different_names(tmp_path):
    path = tmp_path / "game.jsonl"
    play.main(["F", "F", "W", "--quiet", "--log", str(path), "--set", "max_turns=2"])
    assert GameLog.load(path).names == {"RED": "F #1", "BLUE": "F #2", "WHITE": "W"}


@pytest.mark.parametrize(
    "args, problem",
    [
        (["nope", "F", "F"], "unknown player"),
        (["F", "F"], "3 or 4 players"),
        (["F", "F", "F", "--set", "allow_gifts=maybe"], "true or false"),
        (["F", "F", "F", "--set", "wrong=1"], "--set needs"),
    ],
)
def test_mistakes_give_short_messages(args, problem, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit, match=problem):
        run(lambda: play.main(args))
