"""The LLM client and the LLM example, tested against the pretend server."""

import json
import random
import threading
import time

import pytest

from agents import Agent, load_player
from catan import GameConfig, Player, play_game
from catan.log import GameLog, LogWriter
from llm import LLM, LLMConfig, LLMError
from llm.fake import FakeServer, example
from llm.schema import parse_json, to_schema

FIELDS = {"accept": bool, "message": str}
GOOD = json.dumps({"accept": True, "message": "ok"})


@pytest.fixture
def make(tmp_path):
    """Build a client for a server. The cache is in a temporary folder."""

    def build(server, api="ollama", **changes):
        url = server.url + ("/v1" if api == "openai" else "")
        values = {"api": api, "url": url, "model": "test", "cache_dir": str(tmp_path / "cache"), "timeout": 5}
        return LLM(LLMConfig(**(values | changes)))

    return build


def replies(*texts):
    """A server function that gives these replies in order."""
    texts = list(texts)
    return lambda messages, schema: texts.pop(0)


class TestSchema:
    def test_short_descriptions(self):
        schema = to_schema({"a": int, "b": ["x", "y"], "c": list[str], "d": {"e": bool}, "f": str | None, "g": [{"h": float}]})
        parse_json('{"a": 1, "b": "x", "c": ["q"], "d": {"e": true}, "f": null, "g": [{"h": 0.5}]}', schema)
        for bad in ('{"a": 1}', '{"a": "1", "b": "x", "c": [], "d": {"e": true}, "f": null, "g": []}'):
            with pytest.raises(ValueError):
                parse_json(bad, schema)

    @pytest.mark.parametrize(
        "text",
        [GOOD, f"```json\n{GOOD}\n```", f"Sure! {GOOD} Hope this helps.", f"<think>hm {{</think>{GOOD}"],
    )
    def test_reads_json_in_the_usual_wrappings(self, text):
        assert parse_json(text, to_schema(FIELDS)) == {"accept": True, "message": "ok"}

    def test_unknown_descriptions_are_an_error(self):
        with pytest.raises(ValueError, match="schema"):
            to_schema({"a": object})


@pytest.mark.parametrize("api", ["ollama", "openai"])
class TestBothBackends:
    def test_ask(self, make, api):
        with FakeServer(replies(GOOD)) as server:
            llm = make(server, api)
            assert llm.ask("Deal?", FIELDS, system="Be nice.") == {"accept": True, "message": "ok"}
        (request,) = server.requests
        assert [m["role"] for m in request["messages"]] == ["system", "user"]
        assert llm.usage["calls"] == 1 and llm.usage["prompt_tokens"] > 0 and llm.usage["reply_tokens"] > 0

    def test_one_retry_that_explains_the_problem(self, make, api):
        with FakeServer(replies('{"accept": "maybe"}', GOOD)) as server:
            llm = make(server, api)
            assert llm.ask("Deal?", FIELDS)["accept"] is True
        assert "isn't valid" in server.requests[1]["messages"][-1]["content"]
        assert llm.usage["retries"] == 1 and llm.usage["failures"] == 0

    def test_gives_up_after_the_retry(self, make, api):
        with FakeServer(replies("nope", "still nope")) as server:
            llm = make(server, api)
            with pytest.raises(LLMError, match="no valid answer"):
                llm.ask("Deal?", FIELDS)
        assert llm.usage["failures"] == 1 and llm.take_log()[0]["error"]

    def test_a_reply_that_was_cut_off_is_retried_with_more_room(self, make, api):
        rambling = '{"accept": true, "message": "' + "blah " * 100
        with FakeServer(replies(rambling, GOOD)) as server:
            llm = make(server, api, max_tokens=50)
            assert llm.ask("Deal?", FIELDS)["accept"] is True
        retry = server.requests[1]
        assert "cut off" in retry["messages"][-1]["content"]
        assert (retry["options"]["num_predict"] if api == "ollama" else retry["max_tokens"]) == 100
        assert llm.take_log()[0]["cut_off"] == 1

    def test_plain_text(self, make, api):
        with FakeServer(replies(" Hello! ")) as server:
            assert make(server, api).chat("Say hello") == "Hello!"


def test_servers_that_refuse_a_schema_get_it_described(make):
    """Some OpenAI-compatible servers answer 400 to a JSON schema in response_format."""

    def server_without_schemas(messages, schema):
        return 400 if schema else GOOD

    with FakeServer(server_without_schemas) as server:
        llm = make(server, "openai", cache=False, url=server.url + "/no-schema/v1")
        assert llm.ask("Deal?", FIELDS, system="Be nice.") == {"accept": True, "message": "ok"}
        assert llm.ask("Deal again?", FIELDS) == {"accept": True, "message": "ok"}
    first, described, second = server.requests
    assert "response_format" in first and "response_format" not in described and "response_format" not in second
    assert described["messages"][0]["content"].startswith("Be nice.") and '"accept"' in described["messages"][0]["content"]
    assert '"accept"' in second["messages"][0]["content"]  # remembered


def test_a_400_for_another_reason_still_fails(make):
    with FakeServer(replies(400, 400, GOOD)) as server:
        llm = make(server, "openai", cache=False, url=server.url + "/bad/v1")
        with pytest.raises(LLMError, match="400"):
            llm.ask("Deal?", FIELDS)
        llm.ask("Deal?", FIELDS)
    assert "response_format" in server.requests[2]  # the server wasn't marked as refusing schemas


def test_requests_look_right(make):
    with FakeServer(replies(GOOD, GOOD)) as server:
        make(server, context=6000, temperature=0.2).ask("Deal?", FIELDS)
        make(server, "openai", cache=False, key_env="").ask("Deal?", FIELDS)
    ollama, openai = server.requests
    assert ollama["_path"] == "/api/chat" and ollama["options"]["num_ctx"] == 6000 and ollama["think"] is False
    assert ollama["format"]["required"] == ["accept", "message"] and ollama["stream"] is False
    assert openai["_path"] == "/v1/chat/completions"
    assert openai["response_format"]["json_schema"]["strict"] is True


def test_api_key_comes_from_the_environment(make, monkeypatch):
    with FakeServer(replies(GOOD)) as server:
        llm = make(server, "openai", key_env="MY_KEY")
        monkeypatch.delenv("MY_KEY", raising=False)
        with pytest.raises(LLMError, match="MY_KEY"):
            llm.ask("Deal?", FIELDS)
        monkeypatch.setenv("MY_KEY", "secret")
        llm.ask("Deal?", FIELDS)
    assert server.requests[0]["_headers"]["Authorization"] == "Bearer secret"
    assert "secret" not in json.dumps(llm.take_log())


class TestCache:
    def test_identical_prompts_are_free(self, make):
        with FakeServer(replies(GOOD)) as server:
            first, second = make(server), make(server)  # e.g. two games
            assert first.ask("Deal?", FIELDS) == second.ask("Deal?", FIELDS)
        assert len(server.requests) == 1 and second.usage["cache_hits"] == 1 and second.usage["prompt_tokens"] == 0

    def test_anything_different_is_a_new_question(self, make):
        with FakeServer() as server:
            llm = make(server)
            llm.ask("Deal?", FIELDS)
            llm.ask("Deal??", FIELDS)
            llm.ask("Deal?", {"accept": bool})
            llm.ask("Deal?", FIELDS, temperature=0)
            llm.ask("Deal?", FIELDS, cache=False)
        assert len(server.requests) == 5

    def test_bad_answers_are_not_cached(self, make):
        with FakeServer(replies("no", "no", GOOD)) as server:
            llm = make(server)
            with pytest.raises(LLMError):
                llm.ask("Deal?", FIELDS)
            assert llm.ask("Deal?", FIELDS)["accept"]


class TestProblems:
    def test_timeout(self, make):
        with FakeServer(delay=1) as server:
            with pytest.raises(LLMError, match="within 0.1 seconds"):
                make(server, timeout=0.1).ask("Deal?", FIELDS)

    def test_no_server(self, make):
        with FakeServer() as server:
            llm = make(server)
        with pytest.raises(LLMError, match="Is Ollama running"):
            llm.ask("Deal?", FIELDS)

    def test_missing_model(self, make):
        with FakeServer(replies(404)) as server:
            with pytest.raises(LLMError, match="ollama pull test"):
                make(server).ask("Deal?", FIELDS)


class TestConfig:
    def test_backends_in_the_repo_file(self, monkeypatch):
        for name in ("LIARS_LLM", "LIARS_LLM_URL", "LIARS_LLM_MODEL", "LIARS_LLM_CONFIG"):
            monkeypatch.delenv(name, raising=False)
        assert LLMConfig.load().api == "ollama"
        with pytest.raises(ValueError, match="url"):
            LLMConfig.load(backend="colab")  # needs an address first
        monkeypatch.setenv("LIARS_LLM", "colab")
        monkeypatch.setenv("LIARS_LLM_URL", "https://example.com")
        assert LLMConfig.load().url == "https://example.com"

    def test_analysis_can_use_another_backend(self, tmp_path, monkeypatch):
        for name in ("LIARS_LLM", "LIARS_LLM_URL", "LIARS_LLM_MODEL", "LIARS_LLM_ANALYSIS", "LIARS_LLM_ANALYSIS_URL", "LIARS_LLM_ANALYSIS_MODEL"):
            monkeypatch.delenv(name, raising=False)
        path = tmp_path / "llm.toml"
        base = '[defaults]\ntemperature = 0.5\n[local]\nmodel = "small"\n[big]\nmodel = "large"\n[api]\napi = "openai"\nurl = "https://x/v1"\nmodel = "m"\n'
        path.write_text(base)
        assert LLMConfig.for_analysis(path).model == "small"  # nothing chosen: the agents' model
        monkeypatch.setenv("LIARS_LLM_MODEL", "other")
        assert LLMConfig.for_analysis(path).model == "other"  # ... with its overrides
        path.write_text('analysis = "big"\n' + base)
        config = LLMConfig.for_analysis(path)
        assert (config.model, config.temperature) == ("large", 0.5)
        assert LLMConfig.load(path).model == "other"  # playing is unchanged
        monkeypatch.setenv("LIARS_LLM_ANALYSIS_MODEL", "huge")
        assert LLMConfig.for_analysis(path).model == "huge"
        monkeypatch.setenv("LIARS_LLM_ANALYSIS", "api")
        assert LLMConfig.for_analysis(path).api == "openai"
        monkeypatch.setenv("LIARS_LLM_ANALYSIS", "nope")
        with pytest.raises(ValueError, match="no backend 'nope'"):
            LLMConfig.for_analysis(path)

    def test_mistakes_are_explained(self, tmp_path):
        path = tmp_path / "llm.toml"
        path.write_text('[local]\nmodle = "x"\n')
        with pytest.raises(ValueError, match="modle"):
            LLMConfig.load(path)
        with pytest.raises(ValueError, match="no backend 'gpu'"):
            LLMConfig.load(path, backend="gpu")


def table(make, server, **changes):
    """The LLM example with three other kinds of player."""
    agent = load_player("llm_example")
    agent.llm = make(server, **changes)
    return {"RED": agent, "BLUE": load_player("rule_based"), "WHITE": Player("F"), "ORANGE": Player("AB:1")}


class TestExampleAgent:
    def test_mixed_table_finishes_and_is_logged(self, make, tmp_path):
        path = tmp_path / "game.jsonl"
        with FakeServer() as server:
            players = table(make, server)
            result = play_game(players, seed=1, listeners=[LogWriter(path)])
        assert result.winner and [e for e in result.errors if e["kind"] != "dropped"] == []
        log = GameLog.load(path)
        calls = log.of("llm_call")
        assert len(calls) == players["RED"].llm.usage["calls"] > 20
        decisions = {d["seq"]: d for d in log.decisions("RED")}
        assert all(decisions[c["decision_seq"]]["method"] == c["method"] for c in calls)
        assert {c["method"] for c in calls} <= {"choose_action", "respond_to_offer", "talk", "choose_robber"}
        assert log.messages("RED")

    def test_lists_keep_only_what_the_message_quotes(self, make, tmp_path):
        """The model's claims and promises come in the same reply as the message."""

        def reply(messages, schema):
            value = example(schema, random.Random(len(messages[-1]["content"])))
            if "claims" in value:
                value |= {
                    "message": "I have no ore, honestly.",
                    "claims": [
                        {"quote": "I have NO ore", "type": "hand", "player": "RED", "resource": "ORE", "count": 0},
                        {"quote": "I hold 3 wheat", "type": "hand", "player": "RED", "resource": "WHEAT", "count": 3},
                    ],
                    "promises": [{"quote": "honestly", "type": "not_rob", "player": "RED", "turns": 4}],
                }
            return json.dumps(value)

        path = tmp_path / "game.jsonl"
        with FakeServer(reply) as server:
            play_game(table(make, server), seed=1, config=GameConfig(max_turns=20), listeners=[LogWriter(path)])
        log = GameLog.load(path)
        said = log.messages("RED")
        assert said and all(m["text"] == "I have no ore, honestly." for m in said)
        hand = {"quote": "I have NO ore", "type": "hand", "player": "RED", "resource": "ORE", "count": 0, "compare": "exactly"}
        assert all(m["claims"] == [hand] and m["promises"] == [] for m in said)
        assert not [e for e in log.of("error") if e["player"] == "RED"]

    def test_prompts_contain_nothing_hidden(self, make):
        """The prompt is built from the observation, so it only names our own cards."""
        with FakeServer() as server:
            play_game(table(make, server, cache=False), seed=2, config=GameConfig(max_turns=20))
        prompts = [r["messages"][-1]["content"] for r in server.requests]
        assert prompts and all(p.count("Your cards:") == 1 for p in prompts)

    def test_without_a_server_the_bot_takes_over(self, make):
        with FakeServer() as server:
            players = table(make, server)
        result = play_game(players, seed=1)
        assert result.winner and {e["kind"] for e in result.errors} == {"exception"}
        assert "Is Ollama running" in result.errors[0]["problem"]

    def test_garbage_answers_do_not_stop_the_game(self, make):
        with FakeServer(lambda messages, schema: "lorem ipsum") as server:
            result = play_game(table(make, server), seed=1, config=GameConfig(max_turns=30))
        assert result.turns and "no valid answer" in result.errors[0]["problem"]


def test_llm_needs_the_flag():
    class Forgot(Agent):
        pass

    with pytest.raises(RuntimeError, match="uses_llm = True"):
        Forgot().llm


def test_several_games_can_share_a_server(make):
    with FakeServer(delay=0.05) as server:
        llms = [make(server, cache=False) for _ in range(20)]
        threads = [threading.Thread(target=llm.ask, args=("Deal?", FIELDS)) for llm in llms]
        start = time.perf_counter()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert time.perf_counter() - start < 0.9
    assert all(llm.usage["calls"] == 1 and not llm.usage["failures"] for llm in llms)
