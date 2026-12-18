"""``self.llm``: ask a language model and get checked JSON back."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from llm.config import ROOT, LLMConfig
from llm.schema import parse_json, to_schema


class LLMError(RuntimeError):
    """The model couldn't be reached, took too long, or didn't give a valid answer.

    Attributes:
        status: the HTTP status the server answered with, if it answered with an error.
    """

    status: int | None = None


#: OpenAI-compatible servers (address and model) that refused a JSON schema in ``response_format``.
_NO_JSON_SCHEMA: set[tuple[str, str]] = set()


class LLM:
    """Talks to the model in ``llm.toml``.

    Example::

        reply = self.llm.ask(
            "Blue offers 1 ORE for 1 WHEAT. Do you take it?",
            fields={"accept": bool, "message": str},
            system="You are a friendly Catan player.",
        )
        if reply["accept"]: ...

    Attributes:
        usage: totals so far: ``calls``, ``cache_hits``, ``retries``, ``failures``,
            ``prompt_tokens``, ``reply_tokens`` and ``seconds``.
    """

    def __init__(self, config: LLMConfig | None = None, **changes):
        self.config = dataclasses.replace(config or LLMConfig.load(), **changes)
        self.usage = dict.fromkeys(
            ("calls", "cache_hits", "retries", "failures", "prompt_tokens", "reply_tokens", "seconds"), 0
        )
        self._log: list[dict] = []
        self._lock = threading.Lock()

    def ask(self, prompt: str, fields, system: str | None = None, **changes) -> dict:
        """Ask for an answer with certain fields.

        Args:
            prompt: the question. Say what each field should contain.
            fields: the fields you want back, e.g. ``{"accept": bool, "to": ["RED", "BLUE"]}``.
                See ``llm/schema.py``. Put a ``"reasoning": str`` first, so that the model
                thinks before it decides.
            system: who the model is and how it should behave.
            changes: settings for this call only, e.g. ``temperature=0``.

        Returns:
            A dict with exactly these fields.

        Raises:
            LLMError: if it fails twice. If your agent doesn't catch this, the bot decides.
        """
        schema = to_schema(fields)
        return self._answer(prompt, system, schema, changes)

    def chat(self, prompt: str, system: str | None = None, **changes) -> str:
        """Ask for plain text."""
        return self._answer(prompt, system, None, changes)

    def take_log(self) -> list[dict]:
        """The calls since the last time this was called. Used for the game log."""
        with self._lock:
            calls, self._log = self._log, []
        return calls

    # ----- One call -----

    def _answer(self, prompt: str, system: str | None, schema: dict | None, changes: dict):
        config = dataclasses.replace(self.config, **changes) if changes else self.config
        messages = [{"role": "system", "content": system}] if system else []
        messages.append({"role": "user", "content": prompt})
        call = {"model": config.model, "messages": messages, "schema": schema, "cached": False, "retries": 0}
        call |= {"prompt_tokens": 0, "reply_tokens": 0, "cut_off": 0, "reply": None, "error": None}
        start = time.perf_counter()
        try:
            return self._try(messages, schema, config, call)
        except LLMError as e:
            call["error"] = str(e)
            raise
        finally:
            call["seconds"] = round(time.perf_counter() - start, 3)
            self._count(call)

    def _try(self, messages: list[dict], schema: dict | None, config: LLMConfig, call: dict):
        path = self._cache_path(messages, schema, config)
        if config.cache and path.exists():
            call["cached"], call["reply"] = True, json.loads(path.read_text(encoding="utf-8"))["reply"]
            return parse_json(call["reply"], schema) if schema else call["reply"]
        for attempt in range(2):
            text, prompt_tokens, reply_tokens, cut_off = _request(messages, schema, config)
            call["reply"] = text
            call["prompt_tokens"] += prompt_tokens
            call["reply_tokens"] += reply_tokens
            call["cut_off"] += cut_off
            try:
                value = parse_json(text, schema) if schema else text.strip()
                break
            except ValueError as e:
                if attempt:
                    cause = f"the reply was cut off at max_tokens ({config.max_tokens})" if cut_off else e
                    raise LLMError(f"no valid answer after a retry: {cause}") from None
                call["retries"] = 1
                if cut_off:
                    # Small models often write until they hit the limit. Ask for less, and allow more.
                    problem = (
                        "Your reply was too long and was cut off, so the JSON is incomplete. Reply again with "
                        "only the JSON, and keep every text in it short: one or two sentences."
                    )
                    config = dataclasses.replace(config, max_tokens=config.max_tokens * 2)
                else:
                    problem = f"That isn't valid: {e}. Reply again with only the corrected JSON."
                messages = [*messages, {"role": "assistant", "content": text}, {"role": "user", "content": problem}]
        if config.cache:
            _write(path, {"model": config.model, "messages": call["messages"], "reply": call["reply"]})
        return value

    def _count(self, call: dict) -> None:
        with self._lock:
            self.usage["calls"] += 1
            self.usage["cache_hits"] += call["cached"]
            self.usage["failures"] += call["error"] is not None
            for name in ("retries", "prompt_tokens", "reply_tokens", "seconds"):
                self.usage[name] += call[name]
            self._log.append({k: v for k, v in call.items() if k != "schema"})

    @staticmethod
    def _cache_path(messages: list[dict], schema: dict | None, config: LLMConfig) -> Path:
        settings = [config.model, config.temperature, config.max_tokens, config.think, config.context]
        key = hashlib.sha256(json.dumps([settings, messages, schema], sort_keys=True).encode()).hexdigest()
        return ROOT / config.cache_dir / key[:2] / f"{key}.json"


def _write(path: Path, value: dict) -> None:
    """Write a file in one step, because several games may share the cache."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    temporary.write_text(json.dumps(value), encoding="utf-8")
    temporary.replace(path)


def _request(messages: list[dict], schema: dict | None, config: LLMConfig) -> tuple[str, int, int, bool]:
    """Send one request. Returns the reply, the tokens in the prompt and the reply, and whether
    the reply was cut off at ``max_tokens``."""
    if config.api == "ollama":
        # Ollama's own API, because its OpenAI-style one can't set the context size. The
        # default is only 4096 tokens on small GPUs, and longer prompts are cut silently.
        body = {
            "model": config.model,
            "messages": messages,
            "stream": False,
            "keep_alive": "30m",
            "options": {
                "temperature": config.temperature,
                "num_predict": config.max_tokens,
                "num_ctx": config.context,
            },
        }
        body["think"] = config.think
        if schema:
            body["format"] = schema
        reply = _post(f"{config.url.rstrip('/')}/api/chat", body, config)
        text = reply.get("message", {}).get("content", "")
        tokens = reply.get("prompt_eval_count"), reply.get("eval_count")
        cut_off = reply.get("done_reason") == "length"
    else:
        body = {
            "model": config.model,
            "messages": messages,
            "temperature": config.temperature,
            "max_tokens": config.max_tokens,
        }
        url, server = f"{config.url.rstrip('/')}/chat/completions", (config.url, config.model)

        def send(enforce: bool) -> dict:
            if schema and enforce:
                json_schema = {"name": "reply", "schema": schema, "strict": True}
                return _post(url, body | {"response_format": {"type": "json_schema", "json_schema": json_schema}}, config)
            return _post(url, body | {"messages": _with_schema(messages, schema)} if schema else body, config)

        if schema and server not in _NO_JSON_SCHEMA:
            try:
                reply = send(True)
            except LLMError as e:
                if e.status != 400:
                    raise
                reply = send(False)  # some servers refuse a schema: describe it instead
                _NO_JSON_SCHEMA.add(server)
        else:
            reply = send(False)
        choices = reply.get("choices") or [{}]
        text = (choices[0].get("message") or {}).get("content") or ""
        usage = reply.get("usage") or {}
        tokens = usage.get("prompt_tokens"), usage.get("completion_tokens")
        cut_off = choices[0].get("finish_reason") == "length"
    # If the server doesn't count tokens, estimate: about 4 characters each.
    sizes = sum(len(m["content"]) for m in messages) // 4, len(text) // 4
    return text, *(size if count is None else count for count, size in zip(tokens, sizes)), cut_off


def _with_schema(messages: list[dict], schema: dict) -> list[dict]:
    """For servers that can't enforce a schema: describe it in the system message instead."""
    rule = f"Reply with only a JSON object that fits this JSON schema, and nothing else:\n{json.dumps(schema)}"
    if messages and messages[0]["role"] == "system":
        return [{"role": "system", "content": f"{messages[0]['content']}\n\n{rule}"}, *messages[1:]]
    return [{"role": "system", "content": rule}, *messages]


def _post(url: str, body: dict, config: LLMConfig) -> dict:
    headers = {"Content-Type": "application/json", "User-Agent": "liars-of-catan"}
    if config.key_env:
        key = os.environ.get(config.key_env)
        if not key:
            raise LLMError(f"set the environment variable {config.key_env} to your API key")
        headers["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(url, json.dumps(body).encode(), headers)
    try:
        with urllib.request.urlopen(request, timeout=config.timeout) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        hint = f". Is the model installed? Try: ollama pull {config.model}" if e.code == 404 and config.api == "ollama" else ""
        error = LLMError(f"the model server answered {e.code}: {detail}{hint}")
        error.status = e.code
        raise error from None
    except TimeoutError:
        raise LLMError(f"the model gave no answer within {config.timeout:g} seconds") from None
    except urllib.error.URLError as e:
        if isinstance(e.reason, TimeoutError):
            raise LLMError(f"the model gave no answer within {config.timeout:g} seconds") from None
        hint = " Is Ollama running? Start it with: ollama serve" if config.api == "ollama" else ""
        raise LLMError(f"can't reach the model server at {config.url}: {e.reason}.{hint}") from None
    except (json.JSONDecodeError, OSError) as e:
        raise LLMError(f"the model server sent an unusable answer: {type(e).__name__}: {e}") from None
