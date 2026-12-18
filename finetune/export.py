"""Turn game logs into training data for a language model.

    python -m tools.evaluate llm_example --boards 10 --skip-boards 100 --log-level full --out results/data
    python -m finetune.export results/data/logs --out finetune/data

Writes four files (docs/FINETUNING.md describes them):

- ``sft_train.jsonl`` and ``sft_valid.jsonl``: decisions of the winners, as examples to imitate.
- ``dpo_train.jsonl`` and ``dpo_valid.jsonl``: answers to trade offers, each with a better and a worse one.

The logs must be written at the ``full`` level, because only that level keeps the prompts.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from catan.board import Hex, Port, make_layout
from catan.log import GameLog, _open
from catan.observation import Limits, Observation, PlayerView
from catan.types import Event, Message, Offer, Response, freeze
from catan.value import after_trade, bank_rates, hand_score, production
from tools.common import run

SYSTEM = """You are {me}, playing the board game Settlers of Catan against {others}.
Decide what to do. Answer with one JSON object and nothing else."""

#: What each method asks for, in words.
QUESTIONS = {
    "choose_settlement": "Where do you place your settlement?",
    "choose_road": "Where do you place your road?",
    "choose_before_roll": "It's your turn, before the roll. What do you do?",
    "choose_action": 'It\'s your turn. What do you do? You can also propose a trade: {"type": "ProposeTrade", "give": {...}, "want": {...}}.',
    "choose_year_of_plenty": "Which two resources do you take?",
    "choose_monopoly": "Which resource do you take from everyone?",
    "choose_robber": "Where do you move the robber, and whom do you rob?",
    "respond_to_offer": "Do you accept the offer?",
}

#: Only trade answers that change the hand's value by more than this become preference pairs.
MARGIN = 0.05


# ----- Rebuilding what a player saw -----


def restore(seen: dict) -> Observation:
    """An :class:`Observation` from the dict that ``GameLog.observation`` returns."""

    def offer(o: dict | None) -> Offer | None:
        return Offer(**freeze(o)) if o else None

    board = seen["board"]
    layout = make_layout(tuple(Hex(**freeze(h)) for h in board["hexes"]), tuple(Port(**freeze(p)) for p in board["ports"]))
    nested = {
        "board": layout,
        "players": freeze({c: PlayerView(**freeze(p)) for c, p in seen["players"].items()}),
        "events": tuple(Event(**freeze(e)) for e in seen["events"]),
        "messages": tuple(Message(**freeze(m)) for m in seen["messages"]),
        "offers": tuple(offer(o) for o in seen["offers"]),
        "responses": tuple(Response(**{**r, "counter": offer(r["counter"])}) for r in seen["responses"]),
        "limits": Limits(**seen["limits"]),
    }
    return Observation(**{name: nested.get(name, freeze(value)) for name, value in seen.items()})


def standard_prompt(log: GameLog, decision: dict) -> list[dict]:
    """A prompt for a decision that no language model was asked about."""
    obs = restore(log.observation(decision))
    question = QUESTIONS[decision["method"]]
    if decision["method"] == "respond_to_offer":
        offer, options = decision["options"]
        question += f"\nYou would give {json.dumps(offer['want'])} and get {json.dumps(offer['give'])}."
    else:
        (options,) = decision["options"]
    choices = "\n".join(json.dumps(o) for o in options)
    return [
        {"role": "system", "content": SYSTEM.format(me=obs.me, others=", ".join(obs.opponents))},
        {"role": "user", "content": f"{obs.to_text()}\n\n{question}\nYour options:\n{choices}"},
    ]


# ----- SFT: examples to imitate -----


def sft_examples(log: GameLog, only_llm: bool = False) -> list[dict]:
    """What the winner decided.

    If a language model was asked, the example is its real prompt and reply. Other decisions
    get a standard prompt, unless ``only_llm``. Decisions made by a built-in bot are left out.
    """
    winner = (log.result or {}).get("winner")
    if not winner:
        return []
    calls: dict[int, list[dict]] = {}
    for call in log.of("llm_call"):
        if call["decision_seq"] is not None and call["reply"] and not call["error"]:
            calls.setdefault(call["decision_seq"], []).append(call)

    examples = []
    for d in log.decisions(winner):
        if d["fallback"]:
            continue
        if d["seq"] in calls:
            for call in calls[d["seq"]]:
                if "messages" not in call:
                    raise ValueError("this log has no prompts. Play with --log-level full")
                reply = {"role": "assistant", "content": call["reply"]}
                examples.append({"messages": [*call["messages"], reply], "info": _info(log, d, "llm")})
        elif not only_llm and d["bot"] is None and d["method"] in QUESTIONS and d["decision"]:
            reply = {"role": "assistant", "content": json.dumps(d["decision"])}
            examples.append({"messages": [*standard_prompt(log, d), reply], "info": _info(log, d, "standard")})
    return examples


# ----- DPO: a better and a worse answer -----


def dpo_pairs(log: GameLog, margin: float = MARGIN) -> list[dict]:
    """Answers to offers that were clearly good or bad for the player's own hand.

    Uses every player, also the losers, because the better answer doesn't depend on what
    they did. Both answers are equally short, so that the model can only learn from the
    decision, and not from how it was written.
    """
    target = log.header["config"]["vps_to_win"]
    pairs = []
    for d in log.decisions(method="respond_to_offer"):
        offer, options = d["options"]
        if {"type": "Accept"} not in options:
            continue  # can't pay, so there is nothing to choose
        if "observation" not in d:
            raise ValueError("this log has no observations. Play with --log-level full")
        obs = d["observation"]
        if obs["players"][offer["proposer"]]["visible_vp"] >= target - 2:
            continue  # helping someone who is about to win is a different question
        gain = _gain(log, d, give=offer["want"], get=offer["give"])
        if abs(gain) < margin:
            continue
        good, bad = ("Accept", "Reject") if gain > 0 else ("Reject", "Accept")
        pairs.append(
            {
                "prompt": standard_prompt(log, d),
                "chosen": [{"role": "assistant", "content": json.dumps({"type": good})}],
                "rejected": [{"role": "assistant", "content": json.dumps({"type": bad})}],
                "info": {**_info(log, d, "standard"), "gain": round(gain, 3), "answered": d["decision"]["type"]},
            }
        )
    return pairs


def _gain(log: GameLog, decision: dict, give: dict, get: dict) -> float:
    """How much a trade improves the player's hand. See :func:`catan.value.hand_score`."""
    obs = restore(log.observation(decision))
    me = obs.players[obs.me]
    income, rates = production(obs.board, me.settlements, me.cities, obs.robber), bank_rates(me.ports)
    return hand_score(after_trade(obs.hand, give, get), income, rates) - hand_score(obs.hand, income, rates)


def _info(log: GameLog, decision: dict, source: str) -> dict:
    """Where an example comes from. Not for training."""
    return {
        "seed": log.header["seed"],
        "agent": log.names[decision["player"]],
        "turn": decision["turn"],
        "method": decision["method"],
        "prompt": source,
    }


# ----- Files -----


def is_validation(seed: int, share: float) -> bool:
    """Whether a board belongs to the validation set.

    Whole boards are kept apart. Two decisions from one game are so similar that the
    validation set would otherwise not be new to the model.
    """
    return _rank(seed) < share * 1000


def _rank(seed: int) -> int:
    """A fixed number from 0 to 999 for every board, that looks random."""
    return int(hashlib.sha256(str(seed).encode()).hexdigest(), 16) % 1000


def validation_boards(seeds: set[int], share: float) -> set[int]:
    """The boards kept for validation: at least one, and never all of them. None for a single board.

    With few boards, ``share`` alone often picks none: with 5 boards and 10%, more often than not.
    """
    if share <= 0 or len(seeds) < 2:
        return set()
    chosen = {seed for seed in seeds if is_validation(seed, share)} or {min(seeds, key=_rank)}
    if chosen == seeds:
        chosen.remove(max(seeds, key=_rank))
    return chosen


def _seed(path: Path) -> int:
    """The board of a game, from the first line of its log."""
    with _open(path, "r") as file:
        return json.loads(file.readline())["seed"]


def find_logs(paths: list[Path]) -> list[Path]:
    """Log files, also those inside folders."""
    found = []
    for path in paths:
        found += sorted([*path.rglob("*.jsonl"), *path.rglob("*.jsonl.gz")]) if path.is_dir() else [path]
    if not found:
        raise ValueError("no logs found")
    return found


def export(logs: list[Path], out: Path, validation: float = 0.1, only_llm: bool = False) -> dict[str, int]:
    """Write the training files. Returns how many examples each one has."""
    out.mkdir(parents=True, exist_ok=True)
    seen: set[str] = set()
    counts: Counter = Counter()
    names = [f"{kind}_{part}" for kind in ("sft", "dpo") for part in ("train", "valid")]
    files = {name: open(out / f"{name}.jsonl", "w", encoding="utf-8") for name in names}
    seeds = {path: _seed(path) for path in logs}
    valid = validation_boards(set(seeds.values()), validation)
    try:
        for path in logs:
            log = GameLog.load(path)
            part = "valid" if seeds[path] in valid else "train"
            for kind, examples in (("sft", sft_examples(log, only_llm)), ("dpo", dpo_pairs(log))):
                for example in examples:
                    key = json.dumps([kind, {k: v for k, v in example.items() if k != "info"}], sort_keys=True)
                    if key in seen:
                        continue
                    seen.add(key)
                    files[f"{kind}_{part}"].write(json.dumps(example, ensure_ascii=False) + "\n")
                    counts[f"{kind}_{part}"] += 1
    finally:
        for file in files.values():
            file.close()
    return {name: counts[name] for name in names}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("logs", nargs="+", type=Path, metavar="LOG", help="log files, or folders with logs")
    parser.add_argument("--out", type=Path, default=Path("finetune/data"), help="where to write (default: finetune/data)")
    parser.add_argument("--validation", type=float, default=0.1, help="share of boards kept for validation (default: 0.1)")
    parser.add_argument("--only-llm", action="store_true", help="for SFT, use only decisions that a language model made")
    args = parser.parse_args(argv)
    counts = export(find_logs(args.logs), args.out, args.validation, args.only_llm)
    for name, count in counts.items():
        print(f"{count:>7,} examples in {args.out / name}.jsonl")


if __name__ == "__main__":
    run(main)
