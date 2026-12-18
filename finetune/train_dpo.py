"""Preference training (DPO): teach a model to prefer the better of two answers.

**This is a stub for you to fill in.** Do SFT first (train_sft.py), then continue from that
adapter. Useful library: TRL (``DPOTrainer``). See docs/FINETUNING.md.
"""

from __future__ import annotations

from pathlib import Path


def load_pairs(path: Path):
    """Read ``dpo_train.jsonl`` or ``dpo_valid.jsonl`` as a Hugging Face dataset.

    Returns:
        A ``datasets.Dataset`` with the columns ``prompt``, ``chosen`` and ``rejected``.
    """
    # TODO: remove the "info" column, after using it for the check below
    # TODO: count how often "Accept" is the better answer. If it is 90% one way, the model
    #       can do well by always giving the same answer. Balance the data.
    raise NotImplementedError("load_pairs is yours to write")


def train(adapter: Path, data: Path, out: Path, beta: float = 0.1, learning_rate: float = 5e-6) -> Path:
    """Continue training an SFT adapter on preference pairs, and save the result.

    Args:
        adapter: the folder that ``train_sft.train`` returned.
        beta: how closely to stay to the model you started from. Higher is closer.

    Returns:
        The folder with the new adapter.
    """
    # TODO: the learning rate should be much lower than for SFT
    # TODO: log how often the model prefers the better answer on the validation pairs
    raise NotImplementedError("train is yours to write")


if __name__ == "__main__":
    raise SystemExit("This is a stub. Fill in the functions first: see docs/FINETUNING.md")
