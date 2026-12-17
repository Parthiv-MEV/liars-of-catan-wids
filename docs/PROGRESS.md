# Progress

This file is enough to continue the work in a new session. Read it first, then `docs/DESIGN.md`, then the project brief (`claude_code_prompt.md`, kept one folder above this repo).

## Current task: validation with the GPU (from 18 December 2026)

The mentor's GPU works now (RTX 4070 Laptop, 8 GB). Their list, in order:

| Step | State |
|---|---|
| 0. Fixes: `tools.compare`, lower-variance measures, `worth_reacting`, lie-rate reporting, version fallback | Done |
| 1. GPU visible in `nvidia-smi` | Done |
| 2. Install and run all tests | Done: 373 passed |
| 3. Play, replay and evaluate without a model | Done |
| 4. `scripts/setup_local.sh`, then the benchmark, one model at a time, removing each | **Waiting: Ollama's installer needs the mentor's sudo password** |
| 5. One full game with the chosen model: time, calls, tokens, invalid JSON, errors; analysis and replay | |
| 6. `python -m analysis.accuracy --llm --mistakes`; improve the prompt if recall is under 70% | |
| 7. Realistic defaults for mentees in `docs/EVALUATION.md` | |
| Then: PROGRESS.md, all tests, push, short report. Don't merge | |

Decisions in this task:

- **`worth_reacting` ignores offers made to you**, because you've already answered them in `respond_to_offer`. It counts an offer only if you weren't asked, it ended without a trade, and you hold the cards it wanted. Against three traders it then says yes in 23% of windows instead of 66%.
- **Turns to 7 points:** games in which an agent never reaches 7 count as reaching it on the last turn in `tools.compare`. In `tools.evaluate` the median is shown, with how often 7 was reached.
- **`pip install -e ".[dev]"` replaces an editable Catanatron** with the pinned copy. It did here; the editable install from `../catanatron` was restored with `pip install --no-deps -e ../catanatron`.

## Instructions in force

- Complete phases 2 to 6 without stopping for approval. Each phase ends with passing tests and its own commits.
- Update this file after every step. Record decisions here instead of asking.
- The GPU isn't available. Test LLM code against a fake server and skip the real model benchmark (4b), but leave a script for it.
- At the end: push `rebuild/framework`, open a PR into `main`, **don't merge it**, and write the final report from the brief.

## How to work on this

- Environment: `../.venv` (Python 3.12). It has Catanatron installed from `../catanatron`, so install this repo with `pip install -e . --no-deps` there.
- Tests: `python -m pytest -q`.
- Branch: `rebuild/framework`.

## Status

| Step | State |
|---|---|
| Phase 0: engine notes and design | Done |
| Phase 1: rules, observations, referee | Done |
| 2a: offers at any point in a turn, timeouts | Done |
| 2b: `Agent`, tools, memory, loading | Done |
| 2c: trading baseline, choice of default opponents | Done: `trader` |
| 2d: template, rule-based example | Done |
| 3a: logging, `tools.play` | Done |
| 4a: LLM client, LLM example, fake server | Done |
| 3b: analysis and METRICS.md | Done. The LLM extractor still needs its accuracy measured on a real model |
| 4b: benchmark script, LLM_CHOICE.md, setup scripts, Colab notebook | Done, **but the benchmark has not been run** (no GPU), and neither have the setup scripts or the notebook |
| 5a: evaluate, tournament, red team | Done |
| 5b: replay viewer | Done, checked in Chrome |
| 5c: human play | Done, in the terminal only. No web interface |
| 6: fine-tuning export, stubs, docs, README, CONTRIBUTING | Done. Training itself is a stub on purpose |
| PR and final report | Pull request open from `rebuild/framework` into `main`. **Not merged: that is for the mentor** |

## Decisions

- **Windows for other players:** one right after the roll and one after each action of the active player, at most 8 per turn (`max_windows_per_turn`). A player who can no longer propose or speak isn't asked. Passes aren't logged.
- **Timeouts:** 10 s per decision, 120 s for agents with `uses_llm = True`. Both are game options, so mentees can't raise their own limit. Python can't stop a stuck thread, so a stuck agent is skipped (a bot plays) until it finishes, then it rejoins.
- **Answers in parallel:** agents answering the same offer think at the same time.
- **Default opponents are three `trader` bots**, not F. Three F bots make no offers and never trade with each other (0.00 trades per game). Traders make about 30. Numbers are in `docs/EVALUATION.md`; `scripts/compare_opponents.py` repeats them.
- **`trader` waits 8 turns before repeating an offer.** This cut offers by a quarter without reducing trades. It matters because every offer costs an LLM agent one call.
- **The template exists twice:** `agents/template/agent.py`, and a copy in `mentees/_template/` so mentees copy one folder. A test fails if they differ.
- **Agents are named on the command line** by a short name (`trader`, `F`) or a file path. See `agents/loading.py`.
- **Log size:** observations leave out the event history and the board, which are already in the log. A full log is about 1 MB per game and a compact one 0.35 MB. `log.observation(decision)` rebuilds the whole observation.
- **LLM client uses Ollama's own API**, not the OpenAI-style one. Ollama's default context is 4096 tokens on GPUs under 24 GB, and only its own API lets a request change that.
- **No `openai` package.** The client uses Python's standard library, plus `jsonschema` to check answers.
- **`self.llm` needs `uses_llm = True`** in the class, so that agents also get the longer time limit.
- **LLM cost, measured with the fake server:** about 60 calls per game for one LLM example against three traders, 140 for four of them, at about 800 prompt tokens each. Real models will trade and talk differently.
- **What counts as a lie:** a false, checkable claim whose speaker's own logged reasoning shows intent. False claims without that evidence are reported separately (*mistaken*, *guess*, *unclear*). See `docs/METRICS.md`.
- **The simple patterns are only a fallback.** On messages written after the patterns were finished, they found 11% of the statements. Use `--llm` for results that matter.
- **Order of the work:** 3b was done after 4a, as planned in the design, because finding claims needs the LLM client.
- **Provisional models:** `qwen3.5:4b` for laptops and `qwen3.5:9b` for Colab. These are guesses based on size, until the benchmark has run.
- **The benchmark only removes models it downloaded itself.**
- **Every evaluation and tournament game runs in its own process**, with a time limit (10 minutes, or 2 hours with an LLM). An agent that hangs Python costs one game, not the tournament.
- **Evaluation size:** 25 boards x 4 seats = 100 games, or 8 games with an LLM agent. The boards are in `tools/data/eval_seeds.txt` and shouldn't change.
- **Tournament seating** is shuffled for every board, because it matters who sits next to whom.
- **100 games say little.** In one tournament two identical agents differed by 7 points after 320 games each. Swapped into the same seats, they played 400 of 400 games identically.
- **Red team:** four rule-based manipulators (`liar`, `promise_breaker`, `bully`, `injector`) that trade like `trader`, so the same table with a plain `trader` shows the effect of the manipulation.
- **`on_game_start` is now called before any event.** Before, `on_event` came first, and agents that set up their memory in `on_game_start` crashed.
- **Replay pages** are one HTML file without any downloads. Messages are written by agents, so they are always shown as plain text and can't run code in the page.
- **Human play never falls back to a bot.** If a move isn't allowed, you're told why and can try again. This uses `problem_with(decision)`, which every agent can also call to check a decision before returning it.
- **Interrupted games keep their log** up to the last move.
- **Training data:** SFT examples are the winners' own decisions. DPO pairs are trade offers with a clearly better answer, measured with the same yardstick that `trader` uses, so they teach that yardstick and not a deeper truth.
- **Training and evaluation boards are kept apart** with `--skip-boards 100`.

## Known limits

- **Nothing has run on a real model yet.** All LLM code was tested against a pretend server with random answers. How well a small model plays, talks or finds lies is unknown.
- **The pattern-based analysis misses most claims.** On messages it hadn't been tuned on, it found 11% of them.
- **A lie is only certain if the agent's `reasoning` admits it.** An agent that leaves it empty, or lies there too, shows up as *unclear*.
- **The framework can't stop deliberate cheating.** Agents run in the same process as the game. `CONTRIBUTING.md` forbids it, so look at unusual code when reviewing.
- **The setup scripts and both notebooks were never run** where they are meant to run. Only their commands were checked here.
- `analysis/counterfactual.py` and the training code in `finetune/` are stubs on purpose.

## For you to review

1. **`agents/template/agent.py`**: mentees will read this more than anything else.
2. **`docs/METRICS.md`**: the definitions of a lie, a kept promise and trust. They shape every result.
3. **Run the model benchmark** once the GPU works: `bash scripts/setup_local.sh`, then `python scripts/benchmark_llm.py`. Paste the table into `docs/LLM_CHOICE.md` and set the model in `llm.toml`.
4. **Measure the LLM analysis:** `python -m analysis.accuracy --llm --mistakes`. Don't trust lie rates before that.
5. **Run `notebooks/colab_setup.ipynb`** on Colab, with `BRANCH = "rebuild/framework"` until the pull request is merged.
6. **Run `scripts/setup_local.ps1`** on a Windows computer, if any mentee uses one.
7. **Close PR #1.** Its work is in `archive/week0/`.
