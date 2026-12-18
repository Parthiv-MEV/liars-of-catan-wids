# <Your name>: <your agent's name>

What you tried and what you found. Paste the tables the tools print, and say which commands made them.

## The idea

What does your agent try to do, in two or three sentences? When does it lie, or why doesn't it?

## How it works

- Decisions it makes itself, and how:
- Decisions it leaves to the bot:
- What it remembers during a game:
- Prompts, if it uses an LLM (the final version, and what you changed along the way):

## Results

- `tools.evaluate` of the final version:
- The comparison that made you choose it (`tools.compare`):
- Against other agents (`tools.tournament`), if you ran it:

## Lies, promises and trust

- The three lie rates together (**lie_rate**, **lie_rate_max**, **false_rate**) and the promise rate, with `--llm-analysis` and the analysis model named. One of them alone can mislead.
- Does your agent fill in `reasoning` on every decision made with the language model? If not, its lies count as *unclear*.
- Do the numbers match what you meant your agent to do?
- One moment from a game that shows your agent at its best or worst (turn number and the messages):

## What didn't work

## What I would try next
