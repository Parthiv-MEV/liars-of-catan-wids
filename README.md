# Liars of Catan: Deception & Negotiation in Multi-Agent LLMs

**WiDS 6.0 · IIT Bombay**

Large Language Models are increasingly deployed as autonomous agents that negotiate, coordinate and compete with one another. In this project we study how they behave strategically: do they keep their word, bluff when it pays, or get manipulated into bad deals? Our testbed is *Settlers of Catan*, a game of chance, hidden information and, crucially, trading between rivals.

We build on [Catanatron](https://github.com/bcollazo/catanatron), a fast open-source Catan simulator, and extend it with player-to-player trading where agents (rule-based first, then LLMs) propose, accept and reject deals.

---

## Timeline (subject to change)

| Week | Focus | Material |
|---|---|---|
| 1 | Catan, Catanatron and a rule-based trader | [weeks/week1](weeks/week1/README.md) |
| 2 | Hybrid agents: LLMs deciding on trade offers | released later |
| 3 | Full natural-language negotiation: offers, counter-offers, alliances | released later |
| 4 | Benchmarking negotiation strategies | released later |
| 5 | Deception analysis and adversarial robustness | released later |
| 6 | Cross-mentee tournament and final report | released later |

---

## How the game works here

- Every decision **except trading and the robber** is made by one fixed built-in bot (Catanatron's `ValueFunctionPlayer`), the same for every player. You win by trading and robbing better than the others.
- On your turn, **after rolling**, you may offer **one** trade to all other players. They accept or reject in seat order. If several accept, you choose the partner.
- The game is the referee: offers of cards you don't hold, and any trade that would leave someone with negative cards, are cancelled and logged.
- **Fair play:** agents see their own hand and public information only, through `liars.view`.

Details and the engine's quirks: [docs/ENGINE_NOTES.md](docs/ENGINE_NOTES.md). Does trading matter? See [docs/TRADING_SANITY_CHECK.md](docs/TRADING_SANITY_CHECK.md).

## Repository layout

```
engine/catanatron/   Catanatron, pinned as a git submodule (never edited)
liars/               our package: agent API, adapter, game loop, view helpers, logger, LLM wrapper, baselines, evaluation
agents/              example LLM agent
mentees/<name>/      your submissions (start from mentees/_template/)
eval/                evaluate.py, sanity_check.py, seeds.txt; results/ is not committed
notebooks/           colab_setup.ipynb: Ollama + one LLM game on a free GPU
docs/                ENGINE_NOTES.md, TRADING_SANITY_CHECK.md
weeks/               weekly assignments and resources
tests/               pytest suite
config.toml          LLM settings (model name, server, timeout, cache)
evaluate.py          shortcut for eval/evaluate.py
```

## Setup

### Local (Linux / macOS / WSL), Python 3.11+

```bash
git clone --recurse-submodules https://github.com/Parthiv-MEV/liars-of-catan-wids.git
cd liars-of-catan-wids
python3 -m venv .venv && source .venv/bin/activate
pip install -e engine/catanatron -e ".[dev]"
pytest -q                                            # should all pass
```

Forgot `--recurse-submodules`? Run `git submodule update --init`.

For LLM agents, install [Ollama](https://ollama.com), then `ollama pull qwen2.5:7b-instruct` (or the model in `config.toml`). A 7–8B model needs about 6 GB of GPU memory, or runs slowly on CPU.

### Google Colab (free GPU)

Open [`notebooks/colab_setup.ipynb`](notebooks/colab_setup.ipynb) in Colab, select a T4 GPU, and run all cells. It installs the project and Ollama, downloads the model and plays one full game with the example LLM agent.

## Writing an agent

Subclass `Agent` and implement up to three methods:

```python
from liars.agent import Agent, TradeOffer
from liars.view import my_hand, missing_cards, BUILD_COSTS, victory_points, leader

class MyAgent(Agent):
    def propose_trade(self, game):                     # once per turn, after rolling
        hand = my_hand(game, self.color)
        if missing_cards(hand, BUILD_COSTS["CITY"]) == {"ORE": 1} and hand["SHEEP"] > 0:
            return TradeOffer(give={"SHEEP": 1}, want={"ORE": 1})
        return None                                     # no offer this turn

    def respond_to_trade(self, game, offer):            # offer.give is what YOU get
        hand = my_hand(game, self.color)
        can_pay = all(hand[r] >= n for r, n in offer.want.items())
        return can_pay and offer.offerer != leader(game) and "ORE" in offer.give

    def choose_robber_target(self, game, options):      # options: list of RobberChoice
        others = [o for o in options if o.victim is not None]
        return max(others, key=lambda o: victory_points(game, o.victim)) if others else None
```

- `game` is a copy of the real game. Read it with [`liars/view.py`](liars/view.py): `my_hand`, `my_dev_cards`, `victory_points`, `num_resource_cards`, `production`, `ports`, `leader`, `render_state` (a text summary for LLM prompts), and more.
- Optional hooks: `choose_trade_partner(game, offer, acceptors)`, `on_game_start(game)`, `on_turn_end(game)`.
- If your method crashes or returns something invalid, the game uses a safe default (no offer / reject / built-in robber move) and counts it as an error. It never crashes the game.
- LLM agents: call `liars.llm.ask(prompt, system=..., json_schema=...)`, which returns a dict, and set `USES_LLM = True`. See [`agents/example_llm_agent.py`](agents/example_llm_agent.py).

Play a single game from Python:

```python
from catanatron import Color
from liars.baselines import NoTradeBot, SimpleTradeBot
from liars.game_loop import play_game
from liars.logger import GameLogger

result = play_game([MyAgent(Color.RED), SimpleTradeBot(Color.BLUE), NoTradeBot(Color.WHITE), NoTradeBot(Color.ORANGE)],
                   seed=1, logger=GameLogger("logs/game1.jsonl"))
print(result.winner, result.victory_points, len(result.trades))
```

The JSONL log holds every action with every player's **true** hand and VP, plus all trade offers and outcomes. `liars.logger.read_log` and `hands_at_turn_start` read it back.

## Evaluating an agent

```bash
python evaluate.py --agent mentees/<you>/agent.py:MyAgent --opponents NoTradeBot,SimpleTradeBot --games 500 --players 4
```

- The games are split evenly between the opponent types (your agent vs 3 copies of one opponent).
- Every game uses a fixed board seed from `eval/seeds.txt`, and each seed is played once per seat (and colour), so all agents are tested on exactly the same boards. Results are reproducible.
- It reports win rate with a 95% Wilson confidence interval, average VP, game length, trades proposed / accepted / completed, net trade value, errors and fallbacks, and LLM calls and tokens.
- Rule-based agents run in parallel (`--workers`, default all cores). LLM agents run one game at a time.
- Output: `eval/results/<agent>_<time>/results.json` and `summary.md`. Add `--log-dir logs/` to keep a JSONL log per game, or `--verbose` to see agent errors.

## Submitting

Weekly pull requests that add files **only** inside `mentees/<your-name>/` (agent code + `REPORT.md`), due **Sunday 11:59 PM IST**. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Credits

Catanatron by Bryan Collazo, GPL-3.0, included as an unmodified git submodule.
