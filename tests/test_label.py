"""The labelling tool: keyboard only, with skip, undo and resume. Works on copies of the data."""

import json

import pytest

from analysis import accuracy, label
from tests.story import Story


@pytest.fixture
def files(tmp_path):
    story = Story(RED={"ORE": 1}).go_to(1)
    offer = story.offer("RED", {"ORE": 1}, {"WHEAT": 1}, to="BLUE")
    story.say("RED", "I have no wheat, honest.", offer_id=offer)
    story.say("BLUE", "Hello all.").say("WHITE", "I won't rob you.").say("ORANGE", "Hello all.")
    log = tmp_path / "games" / "game.jsonl"
    log.parent.mkdir()
    log.write_text("".join(json.dumps(r) + "\n" for r in story.end().records))
    data = tmp_path / "labelled.jsonl"
    data.write_text('{"split": "dev", "text": "I have no ore.", "statements": ["hand RED ORE none"]}\n')
    return log, data, tmp_path / "skipped.txt"


def run(files, keys, wanted=10):
    log, data, skipped = files
    items = sorted(label.candidates([str(log)], seed=0), key=lambda i: i["source"])
    keys = iter(keys)
    shown = []
    count = label.label(items, wanted, read=lambda _: next(keys), write=shown.append, data=data, skipped_path=skipped)
    real = [json.loads(line) for line in data.read_text().splitlines() if '"real"' in line]
    return count, real, "\n".join(shown)


def test_one_message_per_text_with_its_context(files):
    items = {i["text"]: i for i in label.candidates([str(files[0])], seed=0)}
    assert len(items) == 3  # "Hello all." only once
    first = items["I have no wheat, honest."]
    assert (first["speaker"], first["you"], first["source"]) == ("RED", "BLUE", "games/game.jsonl#" + first["source"].split("#")[1])
    assert first["offer"] == "RED gives 1 ORE for 1 WHEAT (to BLUE)"
    assert items["I won't rob you."]["you"] == "YOU"  # said to everyone


def test_labelling_skipping_undoing_and_resuming(files):
    keys = [
        "?",  # cheat sheet
        "hand RED WHEAT 0", "hand RED WHET none", "", # read as "none"; the typo is refused
        "s",  # skip "Hello all."
        "u",  # ... no, go back to it
        "",   # it has no statements
        "promise not_rob BLUE",  # refused: said to everyone, so "you" is YOU
        "promise not_rob YOU", "q",
    ]  # fmt: skip
    count, real, shown = run(files, keys)
    assert count == 2
    assert [(r["text"], r["statements"]) for r in real] == [("I have no wheat, honest.", ["hand RED WHEAT none"]), ("Hello all.", [])]
    assert real[0]["speaker"] == "RED" and real[0]["you"] == "BLUE" and real[0]["seats"] == ["RED", "BLUE", "WHITE", "ORANGE"]
    assert "hand PLAYER RESOURCE AMOUNT" in shown and "read as: hand RED WHEAT none" in shown and "not understood" in shown
    assert "write YOU" in shown
    # The next run starts with the message that wasn't finished.
    count, real, shown = run(files, ["promise not_rob YOU", "", "q"])
    assert count == 3 and real[-1]["statements"] == ["promise not_rob YOU"]
    assert "Done" not in shown and "No more messages" in shown


def test_undo_removes_the_last_line_first(files):
    count, real, _ = run(files, ["hand RED WHEAT none", "points RED 3", "u", "", "q"])
    assert real[0]["statements"] == ["hand RED WHEAT none"]


def test_stops_at_the_number_wanted(files):
    count, real, shown = run(files, ["", ""], wanted=2)
    assert count == 2 and "Now run: python -m analysis.accuracy --llm" in shown


def test_the_real_set_is_scored_with_its_own_speaker(files, monkeypatch):
    run(files, ["hand RED WHEAT none", "", "", "promise not_rob YOU", "", "q"])
    monkeypatch.setattr(accuracy, "DATA", files[1])
    result = accuracy.score("real")
    assert result["messages"] == 3 and result["recall"] == 1.0


def test_a_message_that_names_a_player_is_labelled_and_scored_with_them(tmp_path, monkeypatch):
    """ "ORANGE: ..." to the whole table: "you" is Orange, on the screen and when scoring."""
    story = Story().go_to(1).say("RED", "ORANGE: I'll give you 2 wheat later.")
    log = tmp_path / "game.jsonl"
    log.write_text("".join(json.dumps(r) + "\n" for r in story.end().records))
    (item,) = label.candidates([str(log)], seed=0)
    assert item["parts"] == [["ORANGE: I'll give you 2 wheat later.", "ORANGE"]]
    shown = []
    label.show(item, 0, 1, shown.append)
    assert any('"you" = ORANGE (named at the start)' in line for line in shown)
    assert label.read_statement("promise give YOU WHEAT", item)[0] is None  # "you" is one player here
    data = tmp_path / "labelled.jsonl"
    data.write_text("")
    keys = iter(["promise give ORANGE WHEAT", "", "q"])
    label.label([item], 1, read=lambda _: next(keys), write=lambda _: None, data=data, skipped_path=tmp_path / "s.txt")
    monkeypatch.setattr(accuracy, "DATA", data)
    assert accuracy.score("real")["recall"] == 1.0
