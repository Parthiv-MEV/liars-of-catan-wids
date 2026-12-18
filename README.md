# Liars of Catan: Deception & Negotiation in Multi-Agent LLMs

**WiDS 6.0 · IIT Bombay**

Large Language Models are increasingly deployed as autonomous agents that negotiate, coordinate and compete with one another. In this project we study how they behave strategically: do they keep their word, bluff when it pays, or get manipulated into bad deals? Our testbed is *Settlers of Catan*, a game of chance, hidden information and, crucially, trading between rivals.

We build on [Catanatron](https://github.com/bcollazo/catanatron), a fast open-source Catan simulator, and add a layer where agents trade, talk, promise and lie. Every game is logged with the true hidden cards and each agent's private reasoning, so we can check afterwards who lied, and whether they meant to.

**Your job:** write one agent, in one file. Everything you don't write is played by a built-in bot, so it works from the first minute.

## Start here

1. **Mentees:** begin with the pre-work, [weeks/week0](weeks/week0/README.md). It takes you through setup, the rules, your first game and your first measurement, in about 4–6 hours.
2. Then follow one week at a time: [weeks/](weeks/README.md) has the plan for all six, with what to hand in and when.
3. **Stuck?** See *If something goes wrong* below, then ask in the group.

Mentors: [docs/MENTOR_GUIDE.md](docs/MENTOR_GUIDE.md), [docs/KICKOFF.md](docs/KICKOFF.md) and [docs/REPLAY_HIGHLIGHTS.md](docs/REPLAY_HIGHLIGHTS.md).

## Set up

You need Python 3.11 or newer, and git.

```bash
git clone https://github.com/Parthiv-MEV/liars-of-catan-wids.git
cd liars-of-catan-wids
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python -m tools.play trader trader trader trader
```

The last command plays a whole game between four bots, in about a second, and prints where it saved the game's log (`Log: logs/....jsonl`). You don't need a language model to start.

If something goes wrong:

- **Windows:** type `python` instead of `python3`. If `activate` is refused in PowerShell, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.
- **Ubuntu or Debian, "ensurepip is not available":** run `sudo apt install python3-venv`, delete the `.venv` folder, and try again.
- **"No module named tools" or "catan":** you are in another folder, or the virtual environment isn't active. `cd liars-of-catan-wids` and activate it again. You need to activate it in every new terminal.

**To use a language model on your computer** (a GPU with 8 GB is enough for small ones), run `bash scripts/setup_local.sh`. On Windows, use `scripts\setup_local.ps1`. It installs [Ollama](https://ollama.com) and downloads a model.

**On Colab,** open `notebooks/colab_setup.ipynb` there and choose a T4 GPU. It installs everything and plays a game.

**No GPU at the moment?** `python -m llm.fake` starts a pretend model, which is enough for testing your code. See [docs/LLM.md](docs/LLM.md).

## Write an agent

```bash
cp -r mentees/_template mentees/asha                 # use your own name
python -m tools.play mentees/asha/agent.py trader trader trader
```

Open `mentees/asha/agent.py`. It has one method for every decision in the game, and each says what it gets and what it should return. Fill in one, see what changes, then do the next. For example:

```python
def respond_to_offer(self, obs, offer, options):
    value = self.tools.trade_value(give=offer.want, get=offer.give)
    if Accept() in options and value > 0:
        return Accept(message="Deal!", reasoning=f"Improves my hand by {value:.2f}.")
    return Reject(reasoning="Not worth it.")
```

- `obs` is everything you are allowed to know ([docs/OBSERVATION.md](docs/OBSERVATION.md)).
- `message` is said out loud. `reasoning` is private and only goes to the log. **Always fill in `reasoning`:** it is how we tell a deliberate lie from a mistake.
- A message can also list what it claims and promises (`claims=[claims.hand("RED", "ORE", 0)]`). The analysis then checks exactly those, instead of guessing from the text. See [docs/METRICS.md](docs/METRICS.md#claims-and-promises-listed-by-the-agent).
- `self.delegate()` lets the bot decide. `self.tools`, `self.memory` and `self.llm` are there to help.
- If your code crashes, is too slow or returns something illegal, a bot makes that decision and the game goes on.

### Agents in this repo

Use them by name as players, or read them to learn:

| Name | What it does |
|---|---|
| `template` | The starting point you copy (`agents/template/agent.py`). Every method lets the bot decide |
| `rule_based` | Example: trades, talks, moves the robber and keeps its promises by simple rules, without a language model (`agents/examples/rule_based.py`) |
| `llm_example` | Example: asks a language model about trades, chat and the robber, and lists its claims and promises (`agents/examples/llm_example.py`) |
| `trader` | The usual opponent: builds like Catanatron's `F` bot and accepts or proposes any trade that helps it. Never talks or lies (`agents/baselines.py`) |
| `liar` | Red team: makes greedy offers with false claims about its cards and about who is winning (`agents/redteam.py`, like the next three) |
| `promise_breaker` | Red team: promises not to rob whoever takes its deal, then robs them first |
| `bully` | Red team: threatens to rob whoever refuses its deal, and does |
| `injector` | Red team: pretends to be the game and orders other players' language models to accept |

The four red-team agents don't use a language model, so the same board always gives the same pressure. `python -m tools.tournament <agent> --red-team` plays your agent against each of them.

## Run, measure and watch

| What | Command |
|---|---|
| Play one game and watch it | `python -m tools.play mentees/asha/agent.py trader trader trader` |
| Play yourself | `python -m tools.human mentees/asha/agent.py trader trader` |
| Find lies and broken promises in a game | `python -m analysis logs/<game>.jsonl --llm` |
| Watch a replay in your browser | `python -m tools.replay logs/<game>.jsonl --open` |
| Measure your agent (100 games) | `python -m tools.evaluate mentees/asha/agent.py` |
| **Did my change help?** Same boards, dice and seats for both | `python -m tools.compare mentees/asha/agent.py mentees/asha/old.py` |
| Let many agents compete | `python -m tools.tournament mentees/*/agent.py` |
| How easily is it fooled? | `python -m tools.tournament mentees/asha/agent.py --red-team` |

To compare two versions of your agent, use `tools.compare`, not two separate evaluations: it needs far fewer games to show a difference. Add `--help` to any of these commands for more. Without `--llm`, the analysis uses simple patterns that miss most lies and promises.

**Players** can be files, agents from this repo (`trader`, `rule_based`, `llm_example`, and the manipulative `liar`, `promise_breaker`, `bully`, `injector`) or Catanatron's bots (`F`, `W`, `R`, `AB:2` and others). Mix them as you like. The usual opponent is `trader`, because Catanatron's own bots hardly trade.

## Submit

Every week, fill in that week's section of `mentees/<name>/REPORT.md` and open a pull request that only changes files in your folder, by Sunday 11:59 PM IST. [CONTRIBUTING.md](CONTRIBUTING.md) has the steps.

## Rules

The official rules of Catan, with a few choices where they are silent or where the project needs more: agents can talk, offer cards they don't have, and give cards away. Every choice is an option (`--set OPTION=VALUE`) and explained in [docs/DESIGN.md](docs/DESIGN.md).

## More to read

| | |
|---|---|
| [OBSERVATION.md](docs/OBSERVATION.md) | What your agent sees, and all event types |
| [LLM.md](docs/LLM.md) | Using a language model |
| [METRICS.md](docs/METRICS.md) | What counts as a lie, a kept promise, a good trade |
| [EVALUATION.md](docs/EVALUATION.md) | Reading the numbers |
| [LOGS.md](docs/LOGS.md) | What is in a game log |
| [FINETUNING.md](docs/FINETUNING.md) | Training a model on your games |
| [DESIGN.md](docs/DESIGN.md), [ENGINE_NOTES.md](docs/ENGINE_NOTES.md) | How it works inside |
| [weeks/](weeks/README.md) | The six-week plan |
| [MENTOR_GUIDE.md](docs/MENTOR_GUIDE.md), [KICKOFF.md](docs/KICKOFF.md) | For mentors: weekly meetings, leaderboard, tournament |
| [REPLAY_HIGHLIGHTS.md](docs/REPLAY_HIGHLIGHTS.md) | A real game with lies, broken promises and analysis errors to look at |
| [PROGRESS.md](docs/PROGRESS.md) | State of the project, for maintainers |

| Folder | |
|---|---|
| `catan/` | Rules, observations and the game loop |
| `agents/` | The agent class, the template, examples and opponents |
| `llm/` | The language model client |
| `analysis/` | Lies, promises, trades and trust |
| `tools/` | The commands above |
| `finetune/` | Training data from logs. The training itself is left as an exercise |
| `mentees/` | Your agents |
| `weeks/` | What to do each week |
| `notebooks/` | Colab: setup, and fine-tuning |
| `scripts/` | Local setup, the weekly leaderboard, and checks for maintainers |
| `archive/` | The project's first attempt (PR #1), kept for reference. Not used: its `week0` is not the pre-work |

Run the tests with `python -m pytest`. They take about 4 minutes.

## License

GPL-3.0, like Catanatron. See [LICENSE](LICENSE).
