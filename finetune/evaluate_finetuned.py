"""Is the fine-tuned model better than the one you started with?

**This is a stub for you to fill in.** Most of the work is already done by other tools:
``scripts/benchmark_llm.py`` tests a model on trades and JSON, and ``tools.evaluate`` plays
whole games. What is missing is getting your model into Ollama, and a fair comparison.
See docs/FINETUNING.md.
"""

from __future__ import annotations

from pathlib import Path


def install_in_ollama(base_model: str, adapter: Path, name: str) -> None:
    """Make the fine-tuned model available in Ollama under a new name.

    Args:
        base_model: the Hugging Face name of the model you trained.
        adapter: the folder with your LoRA adapter.
        name: what to call it, e.g. ``"catan-sft"``.
    """
    # TODO: merge the adapter into the base model
    # TODO: convert it to GGUF and quantize it like the model you compare with (e.g. Q4_K_M)
    # TODO: write a Modelfile, and run `ollama create`
    raise NotImplementedError("install_in_ollama is yours to write")


def compare(agent: str, before: str, after: str, boards: int = 10) -> dict:
    """Play the same agent with both models, on the same boards.

    Args:
        agent: path to an agent that uses an LLM.
        before: the original model, as Ollama calls it.
        after: your model.

    Returns:
        The results of both, with confidence intervals.
    """
    # TODO: run tools.evaluate twice, with the environment variable LIARS_LLM_MODEL
    # TODO: compare more than the win rate: bad trades, lies, broken promises, invalid JSON
    # TODO: if the ranges overlap, say that you can't tell. Don't pick the better number.
    raise NotImplementedError("compare is yours to write")


if __name__ == "__main__":
    raise SystemExit("This is a stub. Fill in the functions first: see docs/FINETUNING.md")
