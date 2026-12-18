"""The model benchmark, against the pretend server."""

import json

import pytest

from llm.fake import FakeServer, random_reply
from scripts import benchmark_llm


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    def go(server, *args):
        monkeypatch.setenv("LIARS_LLM", "local")
        monkeypatch.setenv("LIARS_LLM_URL", server.url)
        monkeypatch.setattr(benchmark_llm.shutil, "disk_usage", lambda path: type("D", (), {"free": 50e9}))
        benchmark_llm.main([*args, "--quick", "--out", str(tmp_path)])
        return capsys.readouterr().out

    return go


def test_models_are_removed_one_at_a_time_but_never_yours(run, tmp_path):
    most = 0

    def reply(messages, schema):
        nonlocal most
        most = max(most, len(server.models))
        return random_reply(messages, schema)

    with FakeServer(reply, models=["mine:1b"]) as server:
        out = run(server, "new:4b", "mine:1b", "other:8b")
    assert server.models == ["mine:1b"] and most == 2
    assert len(list(tmp_path.glob("*.json"))) == 3
    summary = (tmp_path / "summary.md").read_text()
    assert "`new:4b` (quick)" in summary and summary in out
    result = json.loads((tmp_path / "new_4b-quick.json").read_text())
    assert result["trade_sense"]["of"] == 20 and result["four_llms"]["valid_json_first_try"] == 1
    assert result["four_llms"]["calls_per_game"] > 0 and result["gpu_share"] == 1


def test_finished_models_are_skipped(run):
    with FakeServer() as server:
        run(server, "new:4b")
        count = len(server.requests)
        assert "already done" in run(server, "new:4b")
        assert len(server.requests) == count


def test_invalid_json_is_counted(run, tmp_path):
    answers = iter(range(10**6))

    def sometimes_broken(messages, schema):
        return "oops" if next(answers) % 4 == 0 else random_reply(messages, schema)

    with FakeServer(sometimes_broken) as server:
        run(server, "bad:4b")
    game = json.loads((tmp_path / "bad_4b-quick.json").read_text())["four_llms"]
    assert 0 < game["valid_json_first_try"] < game["valid_json_after_retry"]


def test_not_enough_disk_space(run, monkeypatch, tmp_path):
    with FakeServer(models=[]) as server:
        monkeypatch.setitem(benchmark_llm.SHORTLIST, "huge:70b", 900)
        server.url = server.url.replace("127.0.0.1", "localhost")
        assert "skipped: needs about 902 GB" in run(server, "huge:70b")
    assert server.models == []


def test_a_model_that_fails_is_still_removed(run):
    with FakeServer(lambda messages, schema: 500) as server:
        out = run(server, "broken:4b")
    assert "failed" in out and server.models == []


def test_scenarios_are_balanced():
    rows = [json.loads(line) for line in benchmark_llm.SCENARIOS.read_text().splitlines()]
    assert len(rows) == 60 and sum(r["accept"] for r in rows) == 30
