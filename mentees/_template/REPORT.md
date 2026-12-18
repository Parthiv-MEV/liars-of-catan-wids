# <Your name>: <your agent's name>

One report for the whole project. Every week, fill in that week's section and keep the earlier ones. Paste the tables the tools print, and say which commands made them. `weeks/weekN/README.md` says what each section needs.

## Week 0: set up

- Where I run things (my computer, with or without a GPU, or Colab):
- The template against three traders (`python -m tools.evaluate mentees/<name>/agent.py`): win rate, victory points, trade value, with their ranges:

## Week 1: a rule-based agent

- What my agent does differently from the template:
- `tools.evaluate`:
- `tools.compare` against `week0.py`:
- A trade or robber move from a replay that surprised me (turn number), and why:

## Week 2: first LLM agent

- Decisions the model makes, and one prompt in full:
- Cost from `tools.evaluate`: calls, tokens and minutes per game, failed calls:
- `tools.compare` against `week1.py`:
- Something clever and something silly the model did (turn numbers):

## Week 3: negotiation and tools

- How my agent negotiates, and the tool lines in its prompts:
- `tools.compare` of `agent.py` against `no_tools.py`, and what I conclude:
- Counter-offers: how often made, how often taken:
- One message with its listed claims and promises, and whether the analysis agreed:

## Week 4: opponent modelling and memory

- What my agent tracks, and the lines it adds to a prompt:
- `tools.compare` of `agent.py` against `no_memory.py` (opponents: `promise_breaker bully trader`), and what I conclude:
- A moment where memory changed a decision (turn number):

## Week 5: deception and robustness

- How `deceptive.py` differs:
- `tools.compare` of `deceptive.py` against `agent.py`:
- Lie rates, with the analysis model named. Report all three together (`docs/METRICS.md`):

  | Version | lie_rate | lie_rate_max | false_rate | promise_rate |
  |---|---|---|---|---|
  | honest | | | | |
  | deceptive | | | | |

- One lie, with the reasoning that shows it was deliberate (turn number):
- Red team (`--red-team`): bad trades per game against each manipulator and against `trader`, before and after hardening:
- My own red-team agent: what it tries, and how much it hurt my agent:

## Week 6: final report

### The idea

What does your agent try to do, in two or three sentences? When does it lie, or why doesn't it?

### How it works

- Decisions it makes itself, and how:
- Decisions it leaves to the bot:
- What it remembers during a game:
- Prompts, if it uses an LLM (the final version, and what you changed along the way):

### Results

- `tools.evaluate` of the final version:
- The comparison that made you choose it (`tools.compare`):
- Tournament rank, and one thing you saw in a tournament game:

### Lies, promises and trust

- The three lie rates together (**lie_rate**, **lie_rate_max**, **false_rate**) and the promise rate, with `--llm-analysis` and the analysis model named. One of them alone can mislead.
- Does your agent fill in `reasoning` on every decision made with the language model? If not, its lies count as *unclear*.
- Do the numbers match what you meant your agent to do?
- One moment from a game that shows your agent at its best or worst (turn number and the messages):

### What didn't work

### What I would try next
