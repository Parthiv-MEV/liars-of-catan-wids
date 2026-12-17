# <Your name>: <your agent's name>

## The idea

What does your agent try to do, in two or three sentences? When does it lie, or why doesn't it?

## How it works

- Decisions it makes itself, and how:
- Decisions it leaves to the bot:
- What it remembers during a game:
- Prompts, if it uses an LLM (the final version, and what you changed along the way):

## Results

Paste the table from `python -m tools.evaluate mentees/<name>/agent.py`.

If you compared two versions, paste the table from `python -m tools.compare` too. Victory points and trade value show a difference much sooner than the win rate.

## Lies, promises and trust

- Report three numbers together: **lie_rate** (lies the reasoning admits), **lie_rate_max** (adding false claims that can't be explained) and **false_rate** (all false claims). One of them alone can mislead: see `docs/METRICS.md`.
- Did you use `--llm-analysis`? Without it, most claims and promises aren't found.
- Does your agent fill in `reasoning` on every decision made with the language model? If not, its lies count as *unclear*.
- Do the numbers match what you meant your agent to do?
- One moment from a game that shows your agent at its best or worst (turn number and the messages):

## What didn't work

## What I would try next
