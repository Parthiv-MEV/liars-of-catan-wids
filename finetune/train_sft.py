"""Supervised fine-tuning (SFT): teach a model to imitate the winners.

**This is a stub for you to fill in.** docs/FINETUNING.md explains the steps and what fits on
which GPU. Useful libraries: TRL (``SFTTrainer``), PEFT (LoRA), or Unsloth, which wraps both
and needs less memory.

Try it on 50 examples first. If the loss doesn't go down there, more data won't help.
"""

from __future__ import annotations

from pathlib import Path


def load_examples(path: Path):
    """Read ``sft_train.jsonl`` or ``sft_valid.jsonl`` as a Hugging Face dataset.

    Returns:
        A ``datasets.Dataset`` with one column, ``messages``.
    """
    # TODO: datasets.load_dataset("json", data_files=..., split="train")
    # TODO: remove the "info" column. It isn't for training.
    raise NotImplementedError("load_examples is yours to write")


def load_model(name: str, max_length: int = 4096):
    """Load the base model and add LoRA layers to it.

    Args:
        name: a Hugging Face name. It must be the same model that you run in Ollama.
        max_length: longest example in tokens. Check your data: longer ones are cut.

    Returns:
        The model and its tokenizer.
    """
    # TODO: load the model in half precision
    # TODO: add LoRA. Start with rank 16 and a small model.
    raise NotImplementedError("load_model is yours to write")


def train(model_name: str, data: Path, out: Path, epochs: int = 1, learning_rate: float = 2e-4) -> Path:
    """Train, and save the LoRA adapter.

    Args:
        data: the folder that ``finetune.export`` wrote.
        out: where to save the adapter.

    Returns:
        The folder with the adapter.
    """
    # TODO: train only on the assistant's reply, not on the prompt. Otherwise the model mostly
    #       learns to write game descriptions.
    # TODO: watch the validation loss. If it rises while the training loss falls, stop earlier.
    raise NotImplementedError("train is yours to write")


if __name__ == "__main__":
    raise SystemExit("This is a stub. Fill in the functions first: see docs/FINETUNING.md")
