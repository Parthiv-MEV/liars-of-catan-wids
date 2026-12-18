# Week 0: get ready

**Time: about 4–6 hours.** Do this before the first meeting, so that we can start with the fun part.

By the end you will have the project running, you will have watched bots play Catan, and you will know the rules well enough to have opinions about strategy.

## 1. Learn Catan (2–3 hours)

You don't need to be good at it. You need to know what the pieces do.

1. Read the official rules: [catan.com/understand-catan/game-rules](https://www.catan.com/understand-catan/game-rules) (the base game, [PDF](https://www.catan.com/sites/default/files/2021-06/catan_base_rules_2020_200707.pdf)).
2. Play two or three games on [colonist.io](https://colonist.io/), free in the browser, against bots or friends. Trade a lot. Notice when someone asks for a trade that only helps them.
3. Make sure you can answer: what does a city cost? What happens when a 7 is rolled? How do you get Longest Road? What is a 3:1 port?

## 2. Set up the project (about 1 hour)

You need Python 3.11 or newer, and git. Follow **Set up** in the [README](../../README.md):

```bash
git clone https://github.com/Parthiv-MEV/liars-of-catan-wids.git
cd liars-of-catan-wids
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python -m tools.play trader trader trader trader
```

The last command plays a whole game between four bots in about a second. The README has fixes for the usual problems on Windows and Ubuntu.

**A language model** is for week 2, but set it up now if you can, so there's time to fix problems:

- **Your own computer with an NVIDIA GPU of 6 GB or more:** `bash scripts/setup_local.sh` (Windows: `scripts\setup_local.ps1`). It installs [Ollama](https://ollama.com) and downloads a model of about 3 GB.
- **No GPU, or a small one:** use Google Colab, which lends you a GPU for free. Open [notebooks/colab_setup.ipynb](../../notebooks/colab_setup.ipynb) in Colab (*File → Upload notebook*, or *File → Open notebook → GitHub* and paste the repository's address), choose a T4 GPU, and run all cells. Its first cell says how long each step takes.

If you're stuck for more than 30 minutes, ask in the group, with the command you ran and the full error.

## 3. Watch a game (30 minutes)

```bash
python -m tools.play trader trader trader trader --log logs/first.jsonl
python -m tools.replay logs/first.jsonl --open
```

The second command makes a web page and opens it. Step through the game with the arrow keys. You see everybody's real cards, every trade and every message. Find a trade and ask yourself who it helped more.

## 4. Read the code you'll work with (1 hour)

1. The [README](../../README.md), all of it.
2. `agents/template/agent.py`. This is where your agent starts. Every method is one kind of decision, and its comment says what it gets and what it returns. Don't change anything yet.
3. Skim [docs/OBSERVATION.md](../../docs/OBSERVATION.md): what your agent can see.

## 5. Your task: measure the template

Make your own folder and measure the template as it is. It leaves every decision to a bot, so this is the number to beat.

```bash
cp -r mentees/_template mentees/asha          # use your own first name, in lower case
python -m tools.evaluate mentees/asha/agent.py
```

It plays 100 games against three `trader` bots, from every seat, and prints a table. Copy the **win rate**, **victory points** and **trade value**, with their ranges, into the *Week 0* section of `mentees/asha/REPORT.md`. An average player wins 25% of the time, so expect a number near that.

## What to hand in

A pull request with your folder, `mentees/<name>/agent.py` (unchanged) and `REPORT.md` with the *Week 0* section filled in. [CONTRIBUTING.md](../../CONTRIBUTING.md) has the steps. This first one is mostly to check that you can open a pull request; ask if you can't.

**Due: before the first meeting.**

## How it's checked

- The pull request only adds files in your folder.
- Your numbers look like an evaluation of the template (win rate roughly 15% to 35%).

## If you have more time

- Play a game against the bots yourself: `python -m tools.human mentees/asha/agent.py trader trader`.
- Read [docs/METRICS.md](../../docs/METRICS.md): how we decide that an agent lied.
- Think about it: when would it pay to lie in Catan? When would nobody believe you?
