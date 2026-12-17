"""Settings for the language model, read from ``llm.toml``."""

from __future__ import annotations

import dataclasses
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class LLMConfig:
    """Where the model runs and how it answers.

    Attributes:
        api: ``"ollama"`` or ``"openai"`` (any OpenAI-compatible server).
        url: address of the server.
        model: name of the model there.
        key_env: environment variable that holds the API key, if one is needed.
        temperature: 0 always gives the likeliest answer; higher is more varied.
        max_tokens: longest reply.
        timeout: seconds to wait for a reply.
        think: let a thinking model think first (Ollama only).
        context: how many tokens the model can read at once (Ollama only).
        cache: reuse the answer to an identical prompt.
        cache_dir: where the answers are kept.
    """

    api: str = "ollama"
    url: str = "http://localhost:11434"
    model: str = ""
    key_env: str = ""
    temperature: float = 0.7
    max_tokens: int = 400
    timeout: float = 60
    think: bool = False
    context: int = 8192
    cache: bool = True
    cache_dir: str = ".llm_cache"

    def __post_init__(self):
        if self.api not in ("ollama", "openai"):
            raise ValueError(f"api must be 'ollama' or 'openai', not {self.api!r}")

    @classmethod
    def load(cls, path: str | Path | None = None, backend: str | None = None) -> "LLMConfig":
        """Read the settings of one backend: by default the one agents use while playing.

        These environment variables win over the file: ``LIARS_LLM`` (backend),
        ``LIARS_LLM_URL``, ``LIARS_LLM_MODEL`` and ``LIARS_LLM_CONFIG`` (path of the file).
        """
        path, file = _read(path)
        backend = backend or os.environ.get("LIARS_LLM") or file.get("backend", "local")
        return cls._from(path, file, backend, "LIARS_LLM_URL", "LIARS_LLM_MODEL")

    @classmethod
    def for_analysis(cls, path: str | Path | None = None) -> "LLMConfig":
        """The backend that finds claims and promises in the chat after a game.

        Chosen with ``analysis = "..."`` in the file, or ``LIARS_LLM_ANALYSIS``. ``LIARS_LLM_ANALYSIS_URL``
        and ``LIARS_LLM_ANALYSIS_MODEL`` win over its url and model. If neither names a backend, the
        analysis uses the same model as the agents, from ``load()``.
        """
        path, file = _read(path)
        backend = os.environ.get("LIARS_LLM_ANALYSIS") or file.get("analysis")
        if not backend:
            return cls.load(path)
        return cls._from(path, file, backend, "LIARS_LLM_ANALYSIS_URL", "LIARS_LLM_ANALYSIS_MODEL")

    @classmethod
    def _from(cls, path: Path, file: dict, backend: str, url_variable: str, model_variable: str) -> "LLMConfig":
        if not isinstance(file.get(backend), dict) or backend == "defaults":
            known = ", ".join(k for k, v in file.items() if isinstance(v, dict) and k != "defaults")
            raise ValueError(f"{path} has no backend {backend!r}. It has: {known}")
        values = file.get("defaults", {}) | file[backend]
        for name, variable in (("url", url_variable), ("model", model_variable)):
            if os.environ.get(variable):
                values[name] = os.environ[variable]
        unknown = set(values) - {f.name for f in dataclasses.fields(cls)}
        if unknown:
            raise ValueError(f"unknown LLM option in {path}: {', '.join(sorted(unknown))}")
        config = cls(**values)
        if not config.url or not config.model:
            raise ValueError(f"the {backend!r} backend in {path} needs a url and a model")
        return config


def _read(path: str | Path | None) -> tuple[Path, dict]:
    path = Path(path or os.environ.get("LIARS_LLM_CONFIG") or ROOT / "llm.toml")
    with open(path, "rb") as f:
        return path, tomllib.load(f)
