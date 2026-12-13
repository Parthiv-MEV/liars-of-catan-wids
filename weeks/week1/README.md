# Week 1: Catan, Catanatron and a rule-based trader

## Goals
By the end of this week you should:
1. Know the rules of Catan well enough to reason about strategy.
2. Have the project running on your machine (or on Colab).
3. Understand how a turn and a trade flow through the engine.
4. Have written **RuleBot**, a rule-based agent that trades and moves the robber, and measured how good it is.

## 1. Learn the game
- **Official rules:** https://www.catan.com/understand-catan/game-rules
- Play a few games online or with friends. Pay attention to *when* you want to trade and *why* others refuse.
- Read the [strategy primer](#catan-strategy-primer) at the end of this page.
- Things to think about: why are some numbers (6, 8) worth more than others? Why does trading with the leader usually hurt you?

## 2. Set up the project
Follow the [setup section of the main README](../../README.md#setup). Check that everything works:

```bash
pytest -q
python evaluate.py --agent SimpleTradeBot --opponents NoTradeBot --games 40
```

## 3. Read the engine
We use [Catanatron](https://github.com/bcollazo/catanatron) (docs: https://docs.catanatron.com), pinned in `engine/catanatron`. You will never modify it, but you need to know how it works:

- Read [docs/ENGINE_NOTES.md](../../docs/ENGINE_NOTES.md), especially **§1 the turn loop** and **§4 the trade flow**.
- Then read `liars/game_loop.py` and `liars/adapter.py` to see how we add player-to-player trading on top, and which decisions go to your agent.
- Read `liars/baselines.py`: the two bots you have to beat, about 100 lines in total.
- Optional: run `catanatron-play --players=F,F,AB,W --num=20` to watch the built-in bots play.

Our trading rules, in short:
- On your turn, **after rolling**, you may offer **one** trade to everyone (`propose_trade`).
- The others answer in seat order (`respond_to_trade`). If several accept, you pick one (`choose_trade_partner`, default: the first).
- Every other decision (building, dev cards, bank trades, discards) is made by the same built-in bot for everybody. You win by trading and robbing better.

## 4. Assignment: RuleBot
1. Copy `mentees/_template/` to `mentees/<your-name>/` and write **`RuleBot`**, a rule-based agent implementing all three methods:
   - `propose_trade`: e.g. offer cards you have plenty of for the card you're missing, offer 2-for-1 when you really need something, don't trade near the end of the game...
   - `respond_to_trade`: e.g. accept when it completes a build, never help the leader, refuse to give away scarce resources...
   - `choose_robber_target`: e.g. block the leader's best tile, steal from players with many cards, never block yourself...
2. Evaluate it over **at least 500 games** against both baselines:
   ```bash
   python evaluate.py --agent mentees/<your-name>/agent.py:RuleBot --opponents NoTradeBot,SimpleTradeBot --games 500
   ```
3. In `REPORT.md`, report:
   - win rates **with 95% confidence intervals** (from the summary table), compared to chance (25%);
   - **which rules helped**: turn rules off one at a time, re-evaluate, and say which differences are bigger than the confidence intervals;
   - how many trades your agent completes per game, and anything surprising you saw.

Tip: differences of 2–3 percentage points need 2,000+ games to show up (see [docs/TRADING_SANITY_CHECK.md](../../docs/TRADING_SANITY_CHECK.md)). Rule-based agents run in parallel, so 2,000 games take about 3 minutes on an 8-core laptop.

**Submit** a pull request adding `mentees/<your-name>/` (agent + `REPORT.md`) by **Sunday 11:59 PM IST**. See [CONTRIBUTING.md](../../CONTRIBUTING.md).

## 5. Prepare for Week 2: LLM basics (optional this week)
In Week 2 an LLM will make the trading decisions. Getting ready now helps:
- **Run a local model:** install [Ollama](https://ollama.com) and run a small open model (3–8B parameters), or use the Colab notebook [`notebooks/colab_setup.ipynb`](../../notebooks/colab_setup.ipynb).
- Read `liars/llm.py` and `agents/example_llm_agent.py`. Practise getting **structured (JSON) output** from the model and handling invalid replies.
- **Hugging Face Agents Course** (Units 1–2): https://huggingface.co/learn/agents-course
- **Background reading:** Lilian Weng, *LLM Powered Autonomous Agents*: https://lilianweng.github.io/posts/2023-06-23-agent/

## 6. Related research (skim)
- *Agents of Change: Self-Evolving LLM Agents for Strategic Planning*, which uses Catanatron as an LLM-agent benchmark: https://arxiv.org/abs/2506.04651

---

## Catan strategy primer

**Probability is everything.** With two dice, 7 is rolled most often (6/36). Next come 6 and 8 (5/36 each), then 5 and 9 (4/36), 4 and 10 (3/36), 3 and 11 (2/36), and 2 and 12 (1/36). The dots under each number token show this. A settlement on a 6, 8 and 5 produces about 14/36 ≈ 0.39 cards per roll; one on 2, 3 and 12 about 4/36. `liars.view.production()` computes this for you.

**Resources have phases.** Wood and brick build roads and settlements, which matter most early, when you expand. Wheat and ore build cities and dev cards, which matter later (a city doubles a settlement's production and gives +1 VP). Sheep is needed for settlements and dev cards but is usually the most plentiful. Brick and ore come from only 3 tiles each (the others from 4), so they are often scarce.

**Ports change the maths.** Normally you trade 4 identical cards to the bank for 1. A 3:1 port lowers that to 3, and a 2:1 port (e.g. "WOOD 2:1") lets you trade 2 wood for anything. If you produce a lot of one resource, a matching port makes it nearly as good as any other.

**Trading principles.**
- Trade surplus for need: the card you'll never use this turn is worth less to you than the one that completes a build.
- Every trade also helps your partner. Prefer trading with players who are behind; **avoid helping the leader**, especially near 10 VP.
- If you hold more than 7 cards when a 7 is rolled, you lose half. Big hands are a reason to trade or build *now*.
- What others build tells you what they need. A player with lots of ore and wheat tiles but no brick will want brick, and may pay 2-for-1.
- Others' card *counts* are public, their *cards* are not. Watching what they receive and spend lets you guess their hands. This is exactly where bluffing will come in later in the project.

**The robber.** Put it on the tile that hurts the leader most: a 6 or 8 they share with nobody else, ideally one you don't touch. Steal from players with many cards. Knights let you move it on your own turn, and 3 of them give Largest Army (+2 VP).

**Endgame.** Longest Road (+2 VP, at least 5 roads) and Largest Army (+2 VP) can swing a game. Victory-point dev cards are hidden, so a player showing 8 VP may really have 9. Be careful trading with anyone close to winning.
