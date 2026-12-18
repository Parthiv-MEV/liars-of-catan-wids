# Progress

This file is enough to continue the work in a new session. Read it first, then `docs/DESIGN.md`, then the project brief (`claude_code_prompt.md`, kept one folder above this repo).

## Current task: no weekly material (19 December 2026)

The mentor asked to remove all weekly assignments, deadlines and meeting material: `weeks/`, `docs/MENTOR_GUIDE.md`, `docs/KICKOFF.md`, `docs/PREWORK_MESSAGE.md`, and every mention of them. Also gone: the old attempt's `archive/week0/weeks/` and its timeline and deadline. Reworded: the README's *Start here* and *Submit*, `CONTRIBUTING.md`, the report template (one report, no weekly sections), `scripts/leaderboard.py`, and the first line of `docs/REPLAY_HIGHLIGHTS.md`. The README's setup is unchanged. The sections below are the history, and name files that no longer exist.

## Earlier task: two analysis fixes (18 December 2026)

The mentor asked for two bug fixes under the feature freeze, and 8–10 hours a week instead of 6–8 (in the weekly material, since removed).

1. **Deliberate lies are judged by the analysis model** (`analysis/reasoning.py`, `knew_it`): does the reasoning show the speaker knew this claim was false? It must copy the words that show it, and code checks that they are in the reasoning. Words of deceit are only the fallback without a model. Promises' "as planned" (`insincere`) and bluffed offers still use the words: the request was about claims.
2. **A public message that starts with a name** ("ORANGE: ...", or "Blue, ..." at the very start) speaks to that player, until the next name (`analysis.check.addressed`). The analysis, the label tool and `analysis.accuracy` all use it, so labels and scores agree.

Results on the five logs in `logs/` (the four LLM games and one rule-based game), against the code before these fixes:

| | Before | After |
|---|---|---|
| Known lies | 7 (2%) | 2 (1%) |
| Lies at most | 85 | 81 |
| All false claims | 118 | 117 |
| Promises kept | 14/41 | 12/40 |

- The 2 remaining lies are real bluffs by my reading ("I'll bluff that I have more wood", "I can bluff by claiming I have the wood"). Of the 5 dropped, 4 were words of deceit about something else; one is borderline (four_llms turn 41).
- **Prompt wording mattered a lot.** Tried on all 118 false claims: telling the model the truth made it call 54 deliberate; asking for the quote before the answer made it leave the quote empty (0 deliberate); adding "or states the truth about it" lost both real bluffs. The kept wording is the only one that got both, with no false ones. Re-measure before changing it (scratch harness: run `knew_it` over every false claim of these logs).
- **Requests are now checked more often**: a request is only checked when one player was asked, and named messages now say who. In the four-LLM game, kept + broken commitments and requests went from 45 to 64.
- `REPLAY_HIGHLIGHTS.md` moments 4, 6 and 7 rewritten: step 417's error is fixed, step 324 is now a "lie or not?" discussion, step 505 is still an extraction error but no longer counted as a lie.

## Earlier task: ready for mentees (18 December 2026)

The mentor froze features: only bug fixes and preparation for mentees from now on. Their list, in order:

| Step | State |
|---|---|
| 1. Fresh install from the README alone, in a temp folder and a new venv: game, replay, `evaluate --boards 2`, tests | Done. 414 tests passed. Fixed: the README had no troubleshooting and didn't say what the first command prints; `llm.fake` didn't flush its start message |
| 2. `analysis/label.py`: label real messages, saved as the `real` set; `analysis.accuracy --llm` reports it separately | Done. **No messages labelled: that is the mentor's job, so that the check is independent** |
| 3. Colab notebooks: checked cell by cell, ✅/❌ at every step, `BRANCH = "main"` at the top, a what-to-expect table | Done. The setup notebook ran end to end in a local simulation (14 min on the laptop GPU); not yet on a real Colab T4 |
| 4. `weeks/week0` to `week6`, and a report template with one section per week | Done; removed on 19 December |
| 5. `docs/MENTOR_GUIDE.md`, and `scripts/leaderboard.py` for the weekly leaderboard | Done; the guide removed on 19 December |
| 6. `docs/KICKOFF.md` | Done; removed on 19 December |
| 7. README: Start here, every agent with one line; docs checked against the code; tests; push | Done |
| 8. `docs/REPLAY_HIGHLIGHTS.md` with a game in `docs/highlights/`, `docs/PREWORK_MESSAGE.md`, merge PR #2, close PR #1 | Done; the message removed on 19 December |

Bugs found and fixed on the way:

- **"Would be a lie" in the reasoning made a claim deliberate** (`analysis/reasoning.py` now skips would/could/might be a lie).
- **(Replaced by the current task.)** **The analysis model decided which false claims were lies**, even without any word of deceit in the reasoning. In the two real games it called 16 claims deliberate, of which about 1 was ("I have enough wood", reasoning "I have plenty of wood"). It now only helps tell *mistaken* from *unclear*; *deliberate* needs words in the reasoning (`analysis/reasoning.py`). With both fixes, known lies in those two games went from 22 to 5, and *at most* from 22 to 18.
- **The Colab notebook couldn't import the code it had just installed** (an editable install isn't visible to a running kernel). It adds the folder to `sys.path` now. It also checked the bot game for "Winner", which a game that hits the turn limit doesn't print.
- **The fine-tuning export could produce no validation data** with few boards (59% of the time with 5). It now keeps at least one board whenever there are two or more.

Decisions:

- **The leaderboard is `tools.evaluate` against three traders for every agent**, ranked by victory points (less noisy than wins), with each range shown. With an LLM that is 8 games per agent, about 20 minutes each.
- **Comparisons use the sizes in `docs/EVALUATION.md`**: 5 boards with an LLM, 1 h–1 h 45 min. To test memory of promises, use `promise_breaker bully trader` as opponents, because traders never talk.
- **A/B variants are small subclass files** (`no_tools.py` with `from .agent import MyAgent`). Checked: same-folder imports load, and `tools.compare` runs them.
- **The highlight game is in git** (`docs/highlights/`, 500 KB with its analysis and page), so that the demo works from any clone. `.gitignore` has exceptions for it.
- A tournament of LLM agents takes long: 10–15 hours for 20 tables.

Known problems found while choosing highlights: both fixed in the current task (deceit words in another sense; names at the start of public messages).

## Earlier task: structured claims and promises (18 December 2026)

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

- **Feature freeze** (from 18 December 2026): only bug fixes and material for mentees.
- Update this file after every step. Record decisions here instead of asking.
- Don't label messages in `analysis/data/labelled_messages.jsonl`: the mentor does that, so that the check is independent.
- Don't send game chat to a paid API without the mentor's go-ahead.

## How to work on this

- Environment: `../.venv` (Python 3.12). It has Catanatron installed from `../catanatron`, so install this repo with `pip install -e . --no-deps` there.
- Tests: `python -m pytest -q`.
- Branch: `main`. The framework was built on `rebuild/framework` and merged with PR #2.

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
| PR and final report | PR #2 merged into `main` on 18 December 2026, at the mentor's request. PR #1 closed |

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
- **`setup_local.sh` has run on Linux** (with the systemd service). The Windows script hasn't run anywhere. The Colab setup notebook ran in a local simulation only, and the fine-tuning notebook's steps 1–2 only locally.
- `analysis/counterfactual.py` and the training code in `finetune/` are stubs on purpose.

## For you to review

1. **Label about 50 real messages**: `python -m analysis.label`, then `python -m analysis.accuracy --llm`. The `real` set is the honest measure of the analysis.
2. **Run `notebooks/colab_setup.ipynb` on a Colab T4**, following its what-to-expect table, and note the real times (it quotes laptop times).
3. **Go through `docs/REPLAY_HIGHLIGHTS.md`** with the replay open.
4. **Run `scripts/setup_local.ps1`** on a Windows computer, if any mentee uses one.
5. **The definitions in `docs/METRICS.md`**: they shape every result. Note the change in what counts as deliberate.
