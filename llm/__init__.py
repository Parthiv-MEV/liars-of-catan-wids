"""The language model that agents use. Start with docs/LLM.md."""

from llm.client import LLM, LLMError
from llm.config import LLMConfig

__all__ = ["LLM", "LLMConfig", "LLMError"]
