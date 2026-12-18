# The weeks

| Week | Topic | You hand in |
|---|---|---|
| [0](week0/README.md) | Set up, play, learn the rules | Your folder, with the template's numbers |
| [1](week1/README.md) | Rules and a first agent, without a language model | A rule-based agent that trades and uses the robber |
| [2](week2/README.md) | Your first LLM agent | An agent that asks a language model about trades, chat and the robber |
| [3](week3/README.md) | Negotiation and tools | Counter-offers, numbers in the prompt, listed claims and promises |
| [4](week4/README.md) | Opponent modelling and memory | An agent that tracks cards and who keeps their word |
| [5](week5/README.md) | Deception and robustness | A deceptive version, your own red-team agent, the lie numbers |
| [6](week6/README.md) | Tournament and final report | Your final agent (by Wednesday) and your final report |

## Every week

- **Hand in a pull request** that only changes files in `mentees/<your name>/`: your `agent.py`, and `REPORT.md` with that week's section filled in. [CONTRIBUTING.md](../CONTRIBUTING.md) has the steps.
- **Deadline: Sunday, 11:59 PM IST** (in week 6, your final agent is due on Wednesday). Plan on roughly 8–10 hours a week; long runs can go overnight. A pull request that is late, or doesn't work yet, is still much better than none. Say in it what's missing.
- **Keep your old versions.** Before you change your agent at the start of a week, copy it: `cp mentees/asha/agent.py mentees/asha/week1.py` (with your name, and last week's number). You compare against these files, so keep them in your folder.
- **Your numbers have to come from commands you ran yourself.** Paste the tables the tools print.

## How long things take

Games without a language model take about a second. With one, everything is slow, so **start long runs early** and let them run while you do something else, or overnight. Measured on an 8 GB laptop GPU with `qwen3.5:4b` ([docs/EVALUATION.md](../docs/EVALUATION.md) has more):

| Run | Without an LLM | With an LLM agent |
|---|---|---|
| One game, `tools.play` | 1 second | 3 minutes |
| `tools.evaluate` | 100 games, under a minute | 8 games, 20 minutes |
| `tools.compare` of two versions | 200 games, 1–2 minutes | 40 games: 1 hour if one version uses the LLM, 1 h 45 min if both do |
| `tools.tournament --red-team` | under a minute | 20 games, 1 hour |

Colab's T4 is probably in the same range, but nobody has measured it yet. Colab sessions stop after a few hours, so **download your `results/` and `logs/` folders** when a run finishes.

## Words you will meet

- **Agent:** your program that plays. One class in one file.
- **LLM (large language model):** a program that continues text, such as ChatGPT. We run small free ones, such as `qwen3.5:4b` (4 billion numbers inside), on your own computer with [Ollama](https://ollama.com).
- **Prompt:** the text you send to the LLM.
- **JSON:** a way to write data as text, such as `{"accept": true}`. We ask the LLM for JSON so that code can read its answer.
- **Observation (`obs`):** everything your agent is allowed to know at a moment of the game.
- **Bot:** a simple built-in player. `trader` is the usual opponent. Every decision you don't make yourself is made by a bot.
- **Board:** one starting layout, with its dice rolls. Comparing on the same boards removes a lot of luck.
- **95% range (confidence interval):** where the true number probably is. If the range for "A minus B" doesn't include 0, the difference is probably real, not luck.
- **A/B test:** play two versions that differ in one thing (A with it, B without), on the same boards, and compare.
