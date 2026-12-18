# Progress

This file is enough to continue the work in a new session. Read it first, then `docs/DESIGN.md`, then the project brief (`claude_code_prompt.md`, kept one folder above this repo).

## Current task: structured claims and promises (18 December 2026)

The mentor asked: optional structured `claims` (hand, points, dev cards, intentions) and `promises` (not_rob, trade_later, no_trade_with, alliance, with a deadline) on `SendMessage` and every decision with a message, in a fixed schema. The analysis checks them exactly against the log, and uses the text extractor as a cross-check that reports disagreements. The LLM example returns them in the same call as its message. Document in METRICS.md and the template, run the tests, push, and stop.

| Step | State |
|---|---|
| Fixed schema and helpers: `catan/claims.py` (`CLAIMS_SCHEMA`, `PROMISES_SCHEMA`, `claims.hand(...)` etc., `claims.read`) | Done |
| Referee: checks the lists, drops bad items as `dropped` errors, puts them on `Message` and in the log | Done |
| Analysis: listed items checked as listed (`source: "structured"`), text as cross-check (`disagreements`) | Done |
| LLM example: one call returns message, claims and promises | Done. Three real games on `qwen3.5:4b`, prompt changed twice (METRICS.md has the numbers) |
| METRICS.md, template (both copies), LOGS.md, LLM.md, README | Done |
| Tests, push | Done |

Results: three games of two LLM examples and two traders (`logs/claims_check/`, not in git), 0 errors and 0 failed calls in each. With the first prompt the model listed its whole hand with most messages, which made 30% of claims false. With the current one, 53 of 112 messages carry a list, and 12 of 37 listed claims are false, about 8 of them false in the text too.

Decisions:

- **Other players hear the lists** with the message (`message.claims`, `message.promises`). They are part of what was said. `obs.to_text()` still shows only the text, so prompts don't grow.
- **The list wins where the agent gave one, per kind.** `claims=None` means "not listed", so claims are still read from the text; `claims=[]` means "this message claims nothing". The extractor's statements of a listed kind are only compared, never counted. What the fixed form can't say (leader claims, threats, requests) is always read from the text.
- **Disagreements aren't counted in any rate**, only listed in the analysis and the report. The extractor is too unreliable (two thirds recall) to overrule the agent. The risk, written in METRICS.md: an agent can leave a lie out of its list, and its text is then only reported.
- **`"exactly"` is exact** for listed hand claims. For text, "I have 2 ore" with 3 in hand stays not false unless it says "only".
- **Promise deadlines are counted in turns from the next turn**, like `for N turns` in text. `if_trade` maps to the existing condition "trade" (a trade between them on the same turn).
- **`trade_later` with a resource is a promise to give it**; without, a promise to trade (an offer counts). The trade the message comes with doesn't count, as before.
- **Bad items are dropped one by one**, the message is still said. A promise about yourself is a bad item. Lists without a message are dropped.
- **The LLM example filters its model's lists with `claims.read`** before sending, so that a promise to itself doesn't become an error.
- **The fake server now respects `const`, `minimum` and `maximum`**, which the claims schema uses.
- **Every item may carry a `quote`**, and the LLM example requires it and drops items whose quote isn't in the message. Without it, `qwen3.5:4b` listed its whole hand with most messages. `claims.schema(kind, quotes=True)` makes the quote required and puts it first.
- **The LLM example's prompt grew by about 400 tokens per call**, for the description of the lists, rules (what you need or offer isn't a claim; no number means "at least 1") and three examples. Tuned by re-sending 20 recorded prompts from a game, then checked in a new game.
- **`claims.read` drops "at least 0"** (it says nothing) and items listed twice.

## Earlier task: validation with the GPU (from 18 December 2026)

The mentor's GPU works now (RTX 4070 Laptop, 8 GB). Their list, in order:

| Step | State |
|---|---|
| 0. Fixes: `tools.compare`, lower-variance measures, `worth_reacting`, lie-rate reporting, version fallback | Done |
| 1. GPU visible in `nvidia-smi` | Done |
| 2. Install and run all tests | Done: 373 passed |
| 3. Play, replay and evaluate without a model | Done |
| 4. `scripts/setup_local.sh`, then the benchmark, one model at a time, removing each | Done. Results in `docs/LLM_CHOICE.md` |
| 5. One full game with the chosen model: time, calls, tokens, invalid JSON, errors; analysis and replay | Done: `logs/gpu_check/` (not in git) |
| 6. `python -m analysis.accuracy --llm --mistakes`; improve the prompt if recall is under 70% | Done, **but no model reaches 70%** on held-out messages: best 67% (54% on `fresh`) |
| 7. Realistic defaults for mentees in `docs/EVALUATION.md` | Done |
| Then: PROGRESS.md, all tests, push, short report. Don't merge | Done |

Added by the mentor during this task: a separate model for the analysis (`analysis = ...` in `llm.toml`), measure extraction with every benchmarked model, and an OpenAI-compatible API as an option for the analysis.

Results:

- **Models:** `qwen3.5:4b` for playing on laptops, `qwen3.5:9b` on Colab and for the analysis. `qwen3:8b` accepts every bad trade. Table in `docs/LLM_CHOICE.md`.
- **Extraction** (recall on `test` + `fresh`, messages not used for tuning): `qwen3:8b` 67%, `qwen3.5:9b` 66%, `qwen3.5:4b` 62%. Before the new prompt: 17–38%. All numbers in `docs/METRICS.md`.
- **One game with four LLM agents on `qwen3.5:4b`:** 79 turns in 6.7 min, 166 calls, 259k tokens, 1 retry, 0 failures, 0 errors. 21 offers of cards the player didn't hold, 10 of which failed at payment. The agents often promise cards "later" and don't give them. Analysis with `qwen3.5:9b`: 3 min 20 s for 133 messages.

Decisions in this task:

- **Replies cut off at `max_tokens` are retried with a message that says so, and twice the limit.** Before, the retry failed the same way: `qwen3.5:9b` lost 18 of 60 trade questions in the first benchmark run, which is kept in `results/llm_benchmark/first_run/` and shouldn't be used.
- **The extractor's model writes statements in short form** (`promise not_rob BLUE if trade`) and code parses them, instead of filling an eleven-field object. The prompt was tuned on `dev` only. Its examples are not from the labelled sets.
- **A restated offer isn't a promise, and a commitment about the speaker is dropped** (`analysis/check.py`). Found in the real game: 27 broken promises became 19. Not measurable on the labelled set, which has no offers.
- **`qwen3.5:4b` stays the laptop model** although `qwen3.5:9b` has better trade sense (70% vs 65%): the difference is within luck for 60 questions, and its games take 2.6 min instead of 6.5.
- **`qwen3.5:9b` is the analysis model**, tied with `qwen3:8b`, because it is also the Colab model. The same analysis model for everyone keeps lie rates comparable.
- **`tools.compare` defaults to 5 boards with an LLM** instead of 2, whose range was useless (±11 victory points).
- **The LLM example asks for at most three sentences of reasoning.** Cut-off replies went from 18% of calls to 1 in 166.
- **The benchmark unloads a model before deleting it.** Ollama keeps a loaded model's file open, so deleting it didn't free the disk for up to 30 minutes.
- **Ollama answers one request at a time here** (`n_slots = 1`). `OLLAMA_NUM_PARALLEL=4` would probably speed up games with four LLM agents, but needs `sudo systemctl edit ollama`. Not measured.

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
- **Models:** `qwen3.5:4b` for laptops and `qwen3.5:9b` for Colab and the analysis, chosen from the benchmark on 18 December 2026 (`docs/LLM_CHOICE.md`).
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

- **Listed claims are self-reported.** An agent can leave a lie out of its list; its text is then only reported as a disagreement. And a small model's lists are not exact: with `qwen3.5:4b` about a third of the false listed claims were misreadings of its own message.

- **The analysis finds about two thirds of the statements** in messages it wasn't tuned on, and about half in the hardest set, with precision about the same. Lie and promise rates are rough. A stronger model through the `api` backend may do better; none was tried.
- **The pattern-based analysis misses most claims.** On messages it hadn't been tuned on, it found 11% of them.
- **Only two games per kind were played in the benchmark**, and one game in step 5.
- **A lie is only certain if the agent's `reasoning` admits it.** An agent that leaves it empty, or lies there too, shows up as *unclear*.
- **The framework can't stop deliberate cheating.** Agents run in the same process as the game. `CONTRIBUTING.md` forbids it, so look at unusual code when reviewing.
- **`setup_local.sh` has run on Linux** (with the systemd service). The Windows script and both notebooks were never run where they are meant to run.
- `analysis/counterfactual.py` and the training code in `finetune/` are stubs on purpose.

## For you to review

1. **`agents/template/agent.py`**: mentees will read this more than anything else.
2. **`docs/METRICS.md`**: the definitions of a lie, a kept promise and trust. They shape every result.
3. **The model choice** in `docs/LLM_CHOICE.md`, and whether the analysis should use a paid API instead (`analysis = "api"` in `llm.toml`).
4. **The labels in `analysis/data/labelled_messages.jsonl`.** Some misses are the labels being stricter than the checker. A second person should label messages from real games, e.g. `logs/gpu_check/four_llms.jsonl`.
5. **Run `notebooks/colab_setup.ipynb`** on Colab, with `BRANCH = "rebuild/framework"` until the pull request is merged.
6. **Run `scripts/setup_local.ps1`** on a Windows computer, if any mentee uses one.
7. **Close PR #1.** Its work is in `archive/week0/`.
