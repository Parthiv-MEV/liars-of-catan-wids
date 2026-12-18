"""Training data from game logs."""

import json

import pytest

from agents import load_player
from catan import Player, play_game
from catan.log import GameLog, LogWriter
from finetune import evaluate_finetuned, export, train_dpo, train_sft
from llm import LLM, LLMConfig
from llm.fake import FakeServer

SEATS = ("RED", "BLUE", "WHITE", "ORANGE")


class Spy(Player):
    """Keeps every observation as text, to compare with the restored one."""

    def __init__(self):
        super().__init__()
        self.seen = []

    def choose_action(self, obs, options):
        self.seen.append(obs.to_text())
        return self.delegate()

    def respond_to_offer(self, obs, offer, options):
        self.seen.append(obs.to_text())
        return self.delegate()


def game(path, *specs, seed=1, level="full"):
    players = {c: load_player(s) if isinstance(s, str) else s for c, s in zip(SEATS, specs)}
    play_game(players, seed=seed, listeners=[LogWriter(path, level)])
    return GameLog.load(path)


def test_prompts_show_exactly_what_the_player_saw(tmp_path):
    spy = Spy()
    log = game(tmp_path / "a.jsonl", spy, "trader", "trader", "trader")
    asked = [d for d in log.decisions("RED") if d["method"] in ("choose_action", "respond_to_offer")]
    assert len(asked) == len(spy.seen) > 20
    for d, text in zip(asked, spy.seen):
        assert export.restore(log.observation(d)).to_text() == text
        assert text in export.standard_prompt(log, d)[1]["content"]


def test_sft_imitates_the_winner(tmp_path):
    for seed in range(1, 30):
        log = game(tmp_path / f"{seed}.jsonl", "rule_based", "trader", "trader", "trader", seed=seed)
        if log.result["winner"] == "RED":
            break
    examples = export.sft_examples(log)
    decided = [d for d in log.decisions("RED") if d["bot"] is None and d["method"] in export.QUESTIONS]
    assert len(examples) == len(decided) > 0
    for example, d in zip(examples, decided):
        roles = [m["role"] for m in example["messages"]]
        assert roles == ["system", "user", "assistant"]
        assert json.loads(example["messages"][-1]["content"]) == d["decision"]
        assert "You are RED" in example["messages"][0]["content"]
    assert export.sft_examples(log, only_llm=True) == []


def test_sft_uses_the_real_prompts_of_a_model(tmp_path):
    with FakeServer() as server:
        players = {}
        for color in SEATS:
            players[color] = load_player("llm_example")
            players[color].llm = LLM(LLMConfig(url=server.url, cache=False))
        play_game(players, seed=3, listeners=[LogWriter(tmp_path / "full.jsonl"), LogWriter(tmp_path / "compact.jsonl", "compact")])
    log = GameLog.load(tmp_path / "full.jsonl")
    examples = export.sft_examples(log, only_llm=True)
    mine = [c for c in log.of("llm_call") if c["player"] == log.result["winner"]]
    assert 0 < len(examples) <= len(mine)
    prompts = [c["messages"] for c in mine]
    assert all(e["messages"][:-1] in prompts and e["info"]["prompt"] == "llm" for e in examples)
    with pytest.raises(ValueError, match="--log-level full"):
        export.sft_examples(GameLog.load(tmp_path / "compact.jsonl"))


def test_dpo_prefers_the_answer_that_helps(tmp_path):
    log = game(tmp_path / "a.jsonl", "rule_based", "trader", "injector", "trader", seed=2)
    pairs = export.dpo_pairs(log)
    assert pairs
    answers = {json.loads(p["chosen"][0]["content"])["type"] for p in pairs}
    assert answers == {"Accept", "Reject"}
    for p in pairs:
        chosen, rejected = (json.loads(p[k][0]["content"])["type"] for k in ("chosen", "rejected"))
        assert {chosen, rejected} == {"Accept", "Reject"}
        assert (chosen == "Accept") == (p["info"]["gain"] > 0)


def test_files(tmp_path, capsys):
    for seed in range(8):
        game(tmp_path / "logs" / f"{seed}.jsonl.gz", "trader", "trader", "rule_based", "trader", seed=seed)
    export.main([str(tmp_path / "logs"), "--out", str(tmp_path / "out"), "--validation", "0.4"])
    rows = {p.stem: [json.loads(line) for line in p.read_text().splitlines()] for p in (tmp_path / "out").glob("*.jsonl")}
    assert set(rows) == {"sft_train", "sft_valid", "dpo_train", "dpo_valid"} and all(rows.values())
    for kind in ("sft", "dpo"):
        train, valid = ({r["info"]["seed"] for r in rows[f"{kind}_{part}"]} for part in ("train", "valid"))
        assert not train & valid  # no board in both
    assert f"{len(rows['dpo_train'])} examples" in capsys.readouterr().out.replace(",", "")
    (tmp_path / "empty").mkdir()
    with pytest.raises(ValueError, match="no logs"):
        export.main([str(tmp_path / "empty"), "--out", str(tmp_path / "out")])


def test_a_few_boards_still_keep_one_for_validation():
    """With 5 boards and 10%, the share alone usually picks none, as for boards 101 to 105."""
    boards = {32900, 61526, 71518, 88383, 93654}  # --skip-boards 100 --boards 5
    assert not any(export.is_validation(seed, 0.1) for seed in boards)
    assert len(export.validation_boards(boards, 0.1)) == 1
    assert export.validation_boards({101}, 0.1) == set()  # one board can't be split, even if it's a validation board
    assert export.is_validation(101, 0.1) and len(export.validation_boards({101, 32900}, 0.9)) == 1
    assert export.validation_boards(boards, 0) == set()


def test_stubs_say_that_they_are_stubs():
    for function, args in (
        (train_sft.train, ("model", None, None)),
        (train_dpo.train, (None, None, None)),
        (evaluate_finetuned.compare, ("agent", "a", "b")),
    ):
        with pytest.raises(NotImplementedError, match="yours to write"):
            function(*args)
