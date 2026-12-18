"""Tests for the LLM wrapper and the example LLM agent (no real LLM needed)."""

import importlib.util
from pathlib import Path

import pytest

from liars import llm
from liars.game_loop import play_game
from liars.baselines import SimpleTradeBot
from tests.conftest import COLORS

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def fake_llm(tmp_path, monkeypatch):
    """Replace the network call with scripted replies; use a temporary cache."""
    replies = []
    calls = []

    def fake_complete(messages, cfg, schema):
        calls.append(messages)
        llm.STATS["calls"] += 1
        llm.STATS["prompt_tokens"] += 10
        llm.STATS["completion_tokens"] += 5
        return replies.pop(0)

    monkeypatch.setattr(llm, "_complete", fake_complete)
    monkeypatch.setattr(llm, "_config", {**llm.DEFAULTS, "cache_dir": str(tmp_path)})
    llm.reset_stats()
    return replies, calls


def test_parse_json_variants():
    assert llm.parse_json('{"a": 1}') == {"a": 1}
    assert llm.parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert llm.parse_json('Sure! {"a": 1} Hope that helps.') == {"a": 1}
    with pytest.raises(ValueError):
        llm.parse_json("no json here")
    with pytest.raises(ValueError):
        llm.parse_json("[1, 2]")


def test_ask_parses_and_caches(fake_llm):
    replies, calls = fake_llm
    replies.append('{"accept": true}')
    assert llm.ask("trade?") == {"accept": True}
    assert llm.ask("trade?") == {"accept": True}  # second time from the cache
    assert len(calls) == 1
    assert llm.STATS["cache_hits"] == 1
    assert llm.total_tokens() == 15


def test_ask_retries_once_then_fails(fake_llm):
    replies, calls = fake_llm
    replies += ["oops", '{"ok": 1}']
    assert llm.ask("q1") == {"ok": 1}
    assert llm.STATS["retries"] == 1 and len(calls) == 2
    assert "not a valid JSON" in calls[1][-1]["content"]  # the retry explains the problem

    replies += ["bad", "still bad"]
    with pytest.raises(llm.LLMError):
        llm.ask("q2")


def test_config_file_is_read():
    cfg = llm.load_config(ROOT / "config.toml")
    assert cfg["model"] and cfg["base_url"].startswith("http")


def load_example_agent():
    spec = importlib.util.spec_from_file_location("example_llm_agent", ROOT / "agents" / "example_llm_agent.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_example_agent_with_fake_llm(monkeypatch):
    module = load_example_agent()
    answers = {"propose": {"reason": "x", "propose": True, "give": {"WOOD": 1}, "want": {"ORE": 1}},
               "respond": {"reason": "x", "accept": True},
               "robber": {"reason": "x", "choice": 0}}

    def fake_ask(prompt, system=None, json_schema=None):
        if json_schema is module.PROPOSE_SCHEMA:
            return answers["propose"]
        if json_schema is module.RESPOND_SCHEMA:
            return answers["respond"]
        return answers["robber"]

    monkeypatch.setattr(module, "ask", fake_ask)
    agents = [module.ExampleLLMAgent(COLORS[0])] + [SimpleTradeBot(c) for c in COLORS[1:]]
    result = play_game(agents, seed=4)
    assert result.winner is not None
    assert result.agent_stats[COLORS[0]] == {"errors": 0, "invalid": 0}
    assert any(t["offerer"] == "RED" and t["give"] == {"WOOD": 1} for t in result.trades)


def test_example_agent_falls_back_when_llm_is_down(monkeypatch):
    module = load_example_agent()

    def broken_ask(*args, **kwargs):
        raise llm.LLMError("server down")

    monkeypatch.setattr(module, "ask", broken_ask)
    agents = [module.ExampleLLMAgent(COLORS[0])] + [SimpleTradeBot(c) for c in COLORS[1:]]
    result = play_game(agents, seed=4)
    assert result.winner is not None
    assert result.agent_stats[COLORS[0]] == {"errors": 0, "invalid": 0}


def test_real_client_against_fake_openai_server(tmp_path, monkeypatch):
    """Exercise the real OpenAI client code path against a tiny local fake server."""
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, body))
            reply = {
                "id": "x", "object": "chat.completion", "created": 0, "model": body["model"],
                "choices": [{"index": 0, "finish_reason": "stop",
                             "message": {"role": "assistant", "content": '{"accept": false}'}}],
                "usage": {"prompt_tokens": 42, "completion_tokens": 7, "total_tokens": 49},
            }
            data = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        monkeypatch.setattr(llm, "_config", {**llm.DEFAULTS, "cache_dir": str(tmp_path),
                                             "base_url": f"http://127.0.0.1:{server.server_port}/v1"})
        monkeypatch.setattr(llm, "_client", None)
        llm.reset_stats()
        schema = {"type": "object", "properties": {"accept": {"type": "boolean"}}}
        assert llm.ask("trade?", system="be brief", json_schema=schema) == {"accept": False}
        assert llm.STATS["prompt_tokens"] == 42 and llm.STATS["completion_tokens"] == 7
        path, body = seen[0]
        assert path == "/v1/chat/completions"
        assert body["response_format"]["json_schema"]["schema"] == schema
        assert body["messages"][0] == {"role": "system", "content": "be brief"}
    finally:
        server.shutdown()
        monkeypatch.setattr(llm, "_client", None)
