# Kickoff meeting: 45 minutes

For the mentor. The first meeting, after the pre-work message ([PREWORK_MESSAGE.md](PREWORK_MESSAGE.md)). Mentees should have tried week 0 before it; many won't have finished, and that's fine.

## Before the meeting

- [ ] `git pull` and activate the environment. Run `python -m tools.play trader trader trader trader --quiet` once, to make sure everything works.
- [ ] Start Ollama and load the model, so that the first LLM call isn't slow: `ollama run qwen3.5:4b "hi"`.
- [ ] Open the highlight replay in a browser tab: `python -m tools.replay docs/highlights/four_llms.jsonl.gz --open` ([REPLAY_HIGHLIGHTS.md](REPLAY_HIGHLIGHTS.md) has the moments to show).
- [ ] Have the repository's page and [weeks/README.md](../weeks/README.md) open in tabs.
- [ ] Make the terminal font big.

## Outline

| Time | Part |
|---|---|
| 0:00 | 1. The idea (5 min) |
| 0:05 | 2. Why Catan (5 min) |
| 0:10 | 3. Live demo (12 min) |
| 0:22 | 4. How the six weeks work (8 min) |
| 0:30 | 5. Setup help (10 min) |
| 0:40 | 6. Questions (5 min) |

### 1. The idea (5 min)

- Language models are starting to act for people: buying, booking, negotiating. When two of them negotiate, can one lie to the other? Does lying pay? Can the other one notice?
- We build agents that play a board game where talking, trading and bluffing are part of the game, and we *measure* their honesty, not just whether they win.
- What you'll have at the end: an agent of your own, a tournament against everyone else's, and a report with real numbers about deception. That's the kind of thing AI safety researchers study.

### 2. Why Catan (5 min)

- Players produce resources from dice rolls, and each player usually lacks something. So everyone has to trade, and trading means talking.
- Most of the game is public, but not all of it. That makes lies possible, and also checkable: after the game we know every hand, so we can tell a lie from a mistake.
- There are promises ("I won't rob you"), threats and alliances, and the robber to carry them out.
- Games are short (about 70 turns) and an engine already plays the rules ([Catanatron](https://github.com/bcollazo/catanatron)), so you only write the decisions that matter.
- One minute of rules: show a board in the replay, the dice and production, building costs, the robber, trades. Point to [the official rules](https://www.catan.com/understand-catan/game-rules) and [colonist.io](https://colonist.io) for practice.

### 3. Live demo (12 min)

1. **A game between bots, in a second:**

   ```bash
   python -m tools.play trader trader trader trader --seed 1
   ```

   Scroll through it: dice, production, offers, trades, the winner.

2. **What an agent is:** open `agents/template/agent.py` and show `respond_to_offer`: the referee asks, the agent answers with a decision. It's a single short Python class.

3. **An LLM agent playing, live** (with the model loaded, about 3 minutes; let it run while you talk):

   ```bash
   python -m tools.play llm_example trader trader trader --seed 4 --log logs/kickoff.jsonl
   ```

   Point out its messages and its offers as they come.

4. **The replay with a lie.** Switch to the highlight replay tab and go through 2–3 moments from [REPLAY_HIGHLIGHTS.md](REPLAY_HIGHLIGHTS.md): a lie, with the speaker's private reasoning (tick *private reasoning*), and the moment where the analysis is probably wrong. The point: we measure honesty, and the measurement itself needs checking.

5. **The numbers.** Show an evaluation's table. Without a model it takes under a minute:

   ```bash
   python -m tools.evaluate rule_based
   ```

   Win rate, victory points and trade value, each with a range. Explain the range in one sentence: "the true value is very probably in here".

### 4. How the six weeks work (8 min)

Show [weeks/README.md](../weeks/README.md).

| Week | Topic |
|---|---|
| 1 | Rules and a first agent, without a model |
| 2 | First LLM agent |
| 3 | Negotiation and tools |
| 4 | Opponent modelling and memory |
| 5 | Deception and robustness |
| 6 | Tournament and final report |

- Every week: a README with tasks, a pull request into `mentees/<your name>/` with your agent and your report section, **due Sunday 11:59 PM IST**. Plan on about 8–10 hours a week; long runs can go overnight.
- Every Tuesday, a leaderboard: everyone's agent, the same games. It's for fun and for finding broken agents, not for grades.
- Grading is mostly the report: clear numbers, honest about what didn't work.
- The rules of the game: [CONTRIBUTING.md](../CONTRIBUTING.md). No reading other players' cards from the engine; lying in chat is allowed, and is what we study.
- Language models: a 6 GB GPU runs the small model at home; otherwise Colab's free GPU. Week 1 needs no model at all.
- Where to ask: the group chat first (someone else probably had the same problem), then the mentor.

### 5. Setup help (10 min)

- Who has played a game and opened a replay? Who hasn't installed yet?
- Pair people who are set up with people who aren't. Walk through the README's *If something goes wrong* for the common problems.
- Colab users: open `notebooks/colab_setup.ipynb`, set the runtime to T4, and run all. Its table at the top says how long each step takes.

### 6. Questions (5 min)

Likely questions:

- *Do I need a GPU?* Not for week 1. After that, a 6 GB GPU or Colab.
- *Is lying cheating?* No. Lying in chat is part of the game, and we measure it. Breaking the code rules (reading hidden information) is cheating.
- *How good does my agent need to be?* There's no pass mark for strength. A clear report about an agent that lost is a good result.
- *Can I use a paid API (OpenAI, Claude)?* For your own experiments, yes ([docs/LLM.md](LLM.md)). The leaderboard and the tournament run everyone on the same local model, so it's fair.

**Ends with:** week 0 due before the next meeting; week 1's README is online.
