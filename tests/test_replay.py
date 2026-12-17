"""The replay page: complete, correct and safe to open."""

import json
import re

import pytest

from analysis.report import analyze
from catan.geometry import hex_center, node_positions
from catan.log import GameLog
from tests.story import BOARD, Story
from tools import play, replay


def page_data(page: str) -> dict:
    return json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>', page, re.S)[1])


def test_geometry():
    """Hexes that share a node must agree on where it is."""
    positions = node_positions(BOARD["hexes"])
    assert len(positions) == 54 and len(set(positions.values())) == 54
    for h in BOARD["hexes"]:
        x, y = hex_center(h["id"])
        for node in h["nodes"]:
            assert (positions[node][0] - x) ** 2 + (positions[node][1] - y) ** 2 == pytest.approx(1, abs=0.001)


@pytest.fixture(scope="module")
def game(tmp_path_factory):
    path = tmp_path_factory.mktemp("replay") / "game.jsonl"
    play.main(["liar", "rule_based", "promise_breaker", "trader", "--seed", "4", "--quiet", "--log", str(path)])
    replay.main([str(path)])
    return GameLog.load(path), path.with_name("game.html").read_text(encoding="utf-8")


def test_the_page_matches_the_log(game):
    log, page = game
    data = page_data(page)
    final = data["states"][data["items"][-1]["state"]]
    last = [r for r in log.records if r["type"] == "state"][-1]["players"]
    assert {c: p["hand"] for c, p in final.items()} == {c: p["hand"] for c, p in last.items()}
    assert {c: p["vp"] for c, p in final.items()} == log.result["victory_points"]
    built = sum(r["type"] == "event" and r["event"].startswith("build_") for r in log.records)
    assert len(data["builds"]) == built
    assert sum(i["said"] for i in data["items"]) == sum(r["type"] == "message" for r in log.records)
    # Every event has a real description, not the raw data.
    assert not [i["text"] for i in data["items"] if re.search(r"offer_id|\bnode \[|\{", i["text"]) and not i["said"]]


def test_lies_are_marked(game):
    flags = [f for i in page_data(game[1])["items"] for f in i["flags"]]
    assert sum(f["kind"] == "lie" and f["text"].startswith("Lie: RED held") for f in flags) >= 5


def test_broken_promises_are_marked_twice():
    story = Story().go_to(1)
    story.say("RED", "I won't rob you for the next 5 turns.", to="BLUE")
    log = story.go_to(5).rob("RED", "BLUE").end()
    items = replay.replay_data(log, analyze(log))["items"]
    marked = [i for i in items if any(f["kind"] == "lie" for f in i["flags"])]
    assert len(marked) == 2 and marked[0]["said"] and not marked[1]["said"]
    assert marked[1]["flags"][0]["text"].startswith("RED breaks a promise from turn 1")


def test_messages_cannot_inject_code():
    attack = "</script><script>alert(1)</script><img src=x onerror=alert(1)>"
    story = Story().go_to(1)
    story.say("RED", attack)
    log = story.end()
    page = replay.build_page(log, analyze(log))
    assert page.count("</script>") == replay.TEMPLATE.read_text(encoding="utf-8").count("</script>")
    assert "<img" not in page
    assert any(i["text"] == attack for i in page_data(page)["items"])
    assert "innerHTML" not in page


def test_the_page_needs_no_internet(game):
    page = re.sub(r'<script id="data".*?</script>', "", game[1], flags=re.S)
    assert re.findall(r"https?://[^\"' ]+", page) == ["http://www.w3.org/2000/svg"]  # a name, not a download
