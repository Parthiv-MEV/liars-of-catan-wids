"""A tiny LLM wrapper: one function, :func:`ask`, that returns a JSON dict.

It talks to Ollama (a local LLM server) through its OpenAI-compatible API. The model
and server are set in ``config.toml`` at the repo root.

Example::

    from liars.llm import ask, STATS
    reply = ask("Should I trade 2 wheat for 1 ore? Answer as JSON: {\\"accept\\": true/false}")
    print(reply["accept"], STATS)

Features:

- asks for JSON output and parses it (also from replies wrapped in ```json fences);
  if parsing fails, it asks once more, then raises :class:`LLMError`;
- caches answers on disk, keyed on (model, system prompt, prompt, schema), so
  re-running the same game costs nothing;
- counts calls and tokens in :data:`STATS`;
- times out slow requests (``timeout_seconds`` in the config).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tomllib
from pathlib import Path
from typing import Any, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULTS = {
    "model": "qwen2.5:7b-instruct",
    "base_url": "http://localhost:11434/v1",
    "api_key": "ollama",
    "temperature": 0.0,
    "max_tokens": 400,
    "timeout_seconds": 120,
    "use_cache": True,
    "cache_dir": ".llm_cache",
}

#: Running totals for this process. ``calls`` counts real requests (retries included).
STATS = {"calls": 0, "cache_hits": 0, "prompt_tokens": 0, "completion_tokens": 0, "retries": 0, "failures": 0}

_config: Optional[dict] = None
_client = None


class LLMError(RuntimeError):
    """The LLM could not be reached, timed out, or did not return valid JSON."""


# ----- Configuration ---------------------------------------------------------------


def load_config(path: Optional[str | Path] = None) -> dict:
    """Read the ``[llm]`` table of ``config.toml`` (or ``$LIARS_CONFIG``), filling in defaults."""
    path = Path(path or os.environ.get("LIARS_CONFIG", REPO_ROOT / "config.toml"))
    cfg = dict(DEFAULTS)
    if path.exists():
        with open(path, "rb") as f:
            cfg.update(tomllib.load(f).get("llm", {}))
    return cfg


def get_config() -> dict:
    """The current settings (loaded from the config file on first use)."""
    global _config
    if _config is None:
        _config = load_config()
    return _config


def set_config(**overrides) -> dict:
    """Change settings at runtime, e.g. ``set_config(model="llama3.1:8b")``."""
    global _client
    get_config().update(overrides)
    _client = None  # rebuild the client with the new settings
    return get_config()


def reset_stats() -> None:
    """Set all :data:`STATS` counters back to 0."""
    for key in STATS:
        STATS[key] = 0


# ----- The main function ----------------------------------------------------------


def ask(prompt: str, system: Optional[str] = None, json_schema: Optional[dict] = None) -> dict:
    """Send ``prompt`` to the LLM and return its reply parsed as a JSON object (a dict).

    Args:
        prompt: the user message. Describe the JSON you want in it.
        system: optional system message (the model's "role").
        json_schema: optional JSON Schema the reply must follow. Ollama uses it to
            constrain the output, which makes small models much more reliable.

    Raises:
        LLMError: if the server fails, times out, or twice returns something that isn't JSON.
    """
    cfg = get_config()
    key = _cache_key(cfg["model"], system, prompt, json_schema)
    if cfg["use_cache"]:
        cached = _cache_read(cfg, key)
        if cached is not None:
            STATS["cache_hits"] += 1
            return cached

    messages = ([{"role": "system", "content": system}] if system else []) + [
        {"role": "user", "content": prompt}
    ]
    for attempt in range(2):
        text = _complete(messages, cfg, json_schema)
        try:
            data = parse_json(text)
            break
        except ValueError:
            if attempt == 1:
                STATS["failures"] += 1
                raise LLMError(f"no valid JSON after a retry; last reply: {text[:200]!r}")
            STATS["retries"] += 1
            messages = messages + [
                {"role": "assistant", "content": text},
                {"role": "user", "content": "That was not a valid JSON object. Reply with only the JSON object."},
            ]

    if cfg["use_cache"]:
        _cache_write(cfg, key, data)
    return data


def parse_json(text: str) -> dict:
    """Parse a JSON object from a model reply, tolerating ```json fences and extra text."""
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("no JSON object found")
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError as error:
            raise ValueError(str(error))
    if not isinstance(data, dict):
        raise ValueError("JSON is not an object")
    return data


# ----- Internals --------------------------------------------------------------------


def _get_client(cfg: dict):
    global _client
    if _client is None:
        from openai import OpenAI  # imported here so non-LLM code never needs it

        _client = OpenAI(base_url=cfg["base_url"], api_key=cfg["api_key"], timeout=cfg["timeout_seconds"])
    return _client


def _complete(messages: list[dict], cfg: dict, json_schema: Optional[dict]) -> str:
    """One chat-completion request. Returns the reply text and updates :data:`STATS`."""
    if json_schema is not None:
        response_format = {"type": "json_schema", "json_schema": {"name": "reply", "schema": json_schema}}
    else:
        response_format = {"type": "json_object"}
    STATS["calls"] += 1
    try:
        response = _get_client(cfg).chat.completions.create(
            model=cfg["model"],
            messages=messages,
            temperature=cfg["temperature"],
            max_tokens=cfg["max_tokens"],
            response_format=response_format,
        )
    except Exception as error:  # noqa: BLE001 (connection errors, timeouts, bad model name...)
        STATS["failures"] += 1
        raise LLMError(f"LLM request failed: {type(error).__name__}: {error}") from error

    text = response.choices[0].message.content or ""
    usage = getattr(response, "usage", None)
    if usage is not None and usage.prompt_tokens is not None:
        STATS["prompt_tokens"] += usage.prompt_tokens
        STATS["completion_tokens"] += usage.completion_tokens or 0
    else:  # rough estimate (~4 characters per token) if the server doesn't report usage
        STATS["prompt_tokens"] += sum(len(m["content"]) for m in messages) // 4
        STATS["completion_tokens"] += len(text) // 4
    return text


def _cache_key(model: str, system: Optional[str], prompt: str, schema: Optional[dict]) -> str:
    blob = json.dumps([model, system, prompt, schema], sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()


def _cache_path(cfg: dict, key: str) -> Path:
    cache_dir = Path(cfg["cache_dir"])
    if not cache_dir.is_absolute():
        cache_dir = REPO_ROOT / cache_dir
    return cache_dir / key[:2] / f"{key}.json"


def _cache_read(cfg: dict, key: str) -> Optional[dict]:
    path = _cache_path(cfg, key)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def _cache_write(cfg: dict, key: str, data: dict) -> None:
    path = _cache_path(cfg, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def total_tokens() -> int:
    """Prompt + completion tokens used so far in this process."""
    return STATS["prompt_tokens"] + STATS["completion_tokens"]


def describe(stats: Optional[dict[str, Any]] = None) -> str:
    """One-line summary of the stats, e.g. for printing after a game."""
    s = stats or STATS
    return (
        f"{s['calls']} LLM calls ({s['cache_hits']} cache hits, {s['retries']} retries, "
        f"{s['failures']} failures), {s['prompt_tokens'] + s['completion_tokens']} tokens"
    )
