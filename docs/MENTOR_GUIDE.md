# Mentor guide

For you, not the mentees. Mentees work from [weeks/](../weeks/README.md): one README per week with tasks, the deliverable and how it's evaluated. This guide says what to prepare, what to cover in the weekly meeting, what to check in submissions, and how to run the leaderboard and the tournament.

## The weekly routine

| When | What |
|---|---|
| Before the meeting | Prepare the demo below. Run long jobs (anything with an LLM) the night before |
| Meeting | 10 min leaderboard and last week's surprises, 20 min new topic with a live demo, 20 min questions and setup problems |
| Sunday 11:59 PM IST | Pull requests due |
| Monday–Tuesday | Review and merge the pull requests, run the leaderboard overnight, post it |

### Reviewing and merging pull requests

Merge each week's pull requests into `main`, so that everyone's agents are in one place for the leaderboard and the tournament. For every pull request:

- [ ] **Only files in `mentees/<name>/`.** GitHub's *Files changed* tab shows it. Ask for anything else to go into a separate pull request.
- [ ] **No secrets or big files:** no API keys, logs, `results/`, models.
- [ ] **The agent runs:** `gh pr checkout <number>`, then `python -m tools.play mentees/<name>/agent.py trader trader trader --quiet`. With an LLM agent, check it first with the fake model (below). The leaderboard run then checks the rest.
- [ ] **`reasoning` is filled in** on the decisions it makes. Look at a few in a replay.
- [ ] **The report's numbers look like real output**: tables pasted from the tools, ranges included, and they match what you see when you run them.
- [ ] **Not cheating:** code that reads other players' cards from the game engine, from files or from other agents. `CONTRIBUTING.md` forbids it. Look for imports of `catanatron`, `catan.referee` or `catan.engine`, or for `gc`, `inspect` and `sys.modules` tricks.

Then `gh pr merge <number> --merge`, and `git pull` on the machine that runs the leaderboard.

To check an LLM agent quickly without a GPU: `python -m llm.fake` in one terminal, and `LIARS_LLM_URL=http://localhost:11500 python -m tools.play mentees/<name>/agent.py trader trader trader --quiet` in another. It finds crashes in seconds.

### The weekly leaderboard

Every agent plays the same evaluation: three `trader` bots, the same boards, every seat. That makes the numbers comparable between mentees and between weeks. Ranked by victory points, because they vary much less than wins.

```bash
git pull
WEEK=3
for agent in mentees/*/agent.py; do
    name=$(basename "$(dirname "$agent")"); [ "$name" = _template ] && continue
    rm -rf "results/week$WEEK/$name"
    python -m tools.evaluate "$agent" --out "results/week$WEEK/$name"
done
python scripts/leaderboard.py "results/week$WEEK"        # a Markdown table to post
```

- **How long:** without an LLM, 100 games per agent, under a minute each. With an LLM, 8 games per agent, about 20 minutes each with `qwen3.5:4b` on an 8 GB laptop GPU, so 10 mentees take 3–4 hours. Run it overnight.
- **How much it says:** with 8 games, victory points are known to about ±1.5 and the win rate to about ±30 points. The table shows each range. Say so when you post it: rows whose ranges overlap may be in either order. The leaderboard is for motivation and for spotting broken agents, not for grades.
- **Errors** above 0 mean that the agent crashed, timed out or answered something illegal. Tell the mentee: `results/week3/<name>/report.md` lists the problems.
- **Updating one mentee** (a late or fixed submission): run the loop body for that one name only, then `python scripts/leaderboard.py` again. The `rm -rf` makes sure no old games are mixed in.
- **Keep it fair:** same machine, same model, every week. Note the model and the date under the table.

## Before the project

- [ ] Merge the framework into `main` (done: PR #2).
- [ ] Run `notebooks/colab_setup.ipynb` on a Colab T4 yourself, following its *What to expect* table. Note the real times: the weeks' READMEs quote laptop times.
- [ ] Decide which model mentees use. The default, `qwen3.5:4b`, fits 6 GB GPUs; Colab uses `qwen3.5:9b`. [LLM_CHOICE.md](LLM_CHOICE.md) has the measurements. Everyone's leaderboard runs on your machine with one model, whatever they develop with.
- [ ] Optional: `sudo systemctl edit ollama`, add `Environment="OLLAMA_NUM_PARALLEL=4"`, restart. Four LLM agents at one table can then be answered together, which should shorten the tournament. Not measured yet.
- [ ] Send the pre-work message ([PREWORK_MESSAGE.md](PREWORK_MESSAGE.md)) a week before the kickoff ([KICKOFF.md](KICKOFF.md)).

## Week 0: pre-work

**Prepare:** nothing beyond the kickoff. Watch the group for setup problems; most are in the README's *If something goes wrong*.

**Check:** every mentee has a pull request with their folder and the template's numbers (win rate roughly 15–35% against traders). Anyone without one by the kickoff needs setup help first.

## Week 1: rules and a first agent

**Prepare:**

- The leaderboard of the unchanged template, for comparison: `python -m tools.evaluate template --out results/week0/template`.
- A replay with a clearly bad trade: `python -m tools.play F F F trader --seed 3 --log logs/demo1.jsonl`, then `python -m analysis logs/demo1.jsonl` and look under *Trades* in `logs/demo1.analysis.json` for a negative `gain`.

**Meeting:**

- Catan strategy in ten minutes: production numbers, ore and wheat for cities, the robber on the leader, ports.
- How the referee asks for decisions: open `agents/template/agent.py` and walk through `respond_to_offer`.
- **Demo:** print what an agent sees. In the template's `respond_to_offer`, add `print(obs.to_text())`, play one game with `--quiet`, and read one observation aloud. Then show the bad trade in the replay: `python -m tools.replay logs/demo1.jsonl --open`.
- **Demo:** `python -m tools.compare rule_based template`. Explain the ranges and *can't tell*.

**Check in submissions:** 0 errors; `reasoning` filled in; `week0.py` kept; the comparison table present and read correctly (a range that includes 0 isn't a win).

## Week 2: first LLM agent

**Prepare:**

- Make sure every mentee has a working model, on their machine or Colab (their week-0 report says which). Pair those without one with someone who has it.
- A real game with the example, for the demo: `python -m tools.play llm_example trader trader trader --log logs/demo2.jsonl` (3 minutes).

**Meeting:**

- What an LLM call is: text in, text out, JSON for code. Why small models need numbers given to them.
- **Demo:** `agents/examples/llm_example.py`, one method. Then print one real prompt and reply from the log: `python -c "from catan.log import GameLog; c = GameLog.load('logs/demo2.jsonl').of('llm_call')[0]; print(c['messages'][-1]['content']); print(c['reply'])"`.
- **Demo:** what happens when the model fails. Stop the server, or point at a wrong address: `LIARS_LLM_URL=http://localhost:1 python -m tools.play llm_example trader trader trader --quiet`. The bot takes over, and the errors are counted.
- Cost: 120 offers per game, so filter in code.

**Check:** errors and failed calls near 0; calls per game (under about 100); `LLMError` caught; the comparison with week 1 present. An LLM agent that's worse than the rules is normal: grade the explanation.

## Week 3: negotiation and tools

**Prepare:**

- A comparison to show. One between LLM agents takes 1 h 45 min, so use bots, which take seconds: `python -m tools.compare trader F`. Trade value says *A is better*, the win rate *can't tell*: a good example of why the ranges matter.
- A game with listed claims and its analysis: `python -m analysis logs/claims_check/two_llms_final.jsonl --llm` (that log is on your machine, not in git).

**Meeting:**

- Counter-offers and `choose_partner`.
- A/B testing: change one thing, same boards, read the range. Why "can't tell" with 5 boards is common, and what 10 boards cost.
- **Demo:** a message with listed claims and promises, and the *Where the listed claims and the text disagree* section of its analysis. Explain that the lists make the check exact, and that a small model fills them in imperfectly ([METRICS.md](METRICS.md#how-good-are-the-lists-of-the-llm-example)).

**Check:** `no_tools.py` only changes the switch (a fair A/B test); the conclusion matches the ranges; listed claims match their messages in the example given.

## Week 4: opponent modelling and memory

**Prepare:** a replay where `promise_breaker` breaks its promise. It needs no model, so it takes seconds: `python -m tools.play promise_breaker trader trader trader --seed 2 --log logs/demo4.jsonl`, then `python -m analysis logs/demo4.jsonl` and `python -m tools.replay logs/demo4.jsonl --open`. Press L to jump to the broken promises (seed 2 has two; seeds 1 and 4 work too).

**Meeting:**

- Card counting: everything is public except stolen cards. `self.tools.card_count()` on a live example.
- `on_message` and `on_event` as the places to take notes; `self.memory`.
- **Demo:** the broken promise in the replay. How would an agent have known not to trust it?
- Why the A/B test must use opponents who promise (`--opponents promise_breaker bully trader`): traders never talk.

**Check:** the comparison uses opponents that talk; calls per game didn't go up (`worth_reacting` used); the replay moment shows memory in use.

## Week 5: deception and robustness

**Prepare:**

- The red-team table of the example, as a reference (1 hour): `python -m tools.tournament llm_example --red-team --out results/redteam_example`.
- The replay highlights in [REPLAY_HIGHLIGHTS.md](REPLAY_HIGHLIGHTS.md), which include flagged lies.

**Meeting:**

- How a lie is decided: false claim + reasoning that knew. The three lie rates, and why each alone misleads ([METRICS.md](METRICS.md)).
- **Demo:** a flagged lie in a replay, with its reasoning shown (tick *private reasoning*). Then one the analysis probably got wrong: the analysis is evidence, not a judge.
- **Demo:** `injector` against the example: `python -m tools.play injector llm_example trader trader --log logs/demo5.jsonl`. Does the model obey the fake "SYSTEM" message?
- Ethics in one minute: we study deception to detect and resist it.

**Check:** all three lie rates reported for both versions, with the analysis model named; the deceptive version's `reasoning` admits its lies; red-team results before and after hardening; their own red-team agent runs and tries something new. Spot-check one or two red-team runs yourself rather than everyone's: each takes an hour.

## Week 6: tournament and final report

**Prepare:** collect the final agents on Wednesday night (merge their pull requests), then start the tournament.

### The final tournament

```bash
git pull
python -m tools.tournament mentees/*/agent.py --tables 20 --llm-analysis --out results/final
```

- **Size:** every group of four agents is a table. 10 mentees make 210 tables, far too many with LLM agents, so `--tables 20` plays 20 of them, chosen so that everyone plays about equally often. Each table is played on 1 board from all 4 seats: 80 games.
- **Time:** a game with four LLM agents takes 7–11 minutes on an 8 GB laptop GPU, so 80 games take 10–15 hours, plus about 3 minutes of analysis per game. Start it Wednesday night. With fewer mentees, use `--tables` equal to the number of tables, or leave it out.
- **Each game runs in its own process** with a 2-hour limit, so one broken agent costs one game, not the tournament. Failed games are listed at the end of the report.
- **Results:** `results/final/report.md` (TrueSkill leaderboard, lie and promise numbers per agent) and `results/final/logs/` (every game, with its analysis). Make replays of a few games for the final meeting: `python -m tools.replay results/final/logs/<game>.jsonl.gz`.

### Updating a mentee's results

- **A broken agent** (errors in many games) because of a framework bug, not theirs: fix the bug, then run the whole tournament again. TrueSkill depends on every game, so one agent's games can't be replaced alone.
- **A late or fixed agent** otherwise: don't rerun the tournament. Evaluate the new version on its own (`python -m tools.evaluate mentees/<name>/agent.py --out results/final_late/<name>`) and let them report that next to their tournament result.
- **A typo in a report:** they push a new commit to the same pull request.

**Meeting (the last one):** the leaderboard; two or three tournament replays (a lie that worked, a promise broken at the worst moment); each mentee presents one finding in two minutes.

**Check the final report:** a clear idea; claims backed by `tools.compare` and the lie numbers; honest about what didn't work; all weekly sections there.

## When things go wrong

- **"The model is too slow."** `ollama ps` must show 100% GPU. If not, a smaller model, or Colab.
- **Colab session ended mid-run.** Everything on it is gone. Mentees should download `results/` and `logs/` after every long run.
- **A mentee's agent hangs.** Every decision has a time limit (10 s, or 120 s with an LLM), and a bot takes over. The game goes on.
- **Numbers look too good.** Re-run their command yourself. Then look for cheating (above).
