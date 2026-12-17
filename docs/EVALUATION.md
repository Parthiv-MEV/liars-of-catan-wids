# Evaluating agents

```bash
python -m tools.compare mentees/asha/agent.py mentees/asha/old.py   # is the new version better? Start here
python -m tools.evaluate mentees/asha/agent.py              # 100 games against three traders
python -m tools.tournament mentees/*/agent.py               # everyone against everyone
python -m tools.tournament mentees/asha/agent.py --red-team # how easily is it fooled?
```

Results are written to `results/`: `report.md`, `results.json`, and the log of every game. Useful options: `--boards`, `--jobs`, `--set OPTION=VALUE` for the rules, and `--llm-analysis` to find lies and promises with a model.

## Comparing two versions

**Use `tools.compare` to decide whether a change helped.** It plays both agents in twin games: same board, same dice, same development cards, same seat, same opponents. The twins only differ once the two agents decide differently. Then it shows A minus B, with a 95% range:

| | A minus B | 95% range | Verdict |
|---|---|---|---|
| Win rate | -1% | -9% to +7% | can't tell |
| Victory points | -0.22 | -0.73 to +0.29 | can't tell |
| Trade value | +0.66 | +0.53 to +0.78 | **A is better** |
| Turns to 7 points | +0.9 | -2.3 to +4.0 | can't tell |

That was `trader` against `F` on 25 boards. They win equally often, but `trader` clearly trades better.

- **Look at victory points and trade value first.** They vary less than wins, so they show a real difference in fewer games. A change that doesn't move them rarely changes the win rate.
- Ranges are worked out over boards, not games, because the four games on one board aren't independent.
- Two identical agents give exactly 0 everywhere. That is a good first test of your setup.

## Reading the numbers

- **Victory points**, **trade value** (what the agent's trades did for its hand, per game) and **turns to 7 points** (counting every player's turn) are in every evaluation, because they vary less than wins.

- **The range matters more than the number.** With 100 games, a win rate is accurate to about 9 percentage points either way. Two copies of the same agent can easily differ by 10 points.
- **Compare on the same boards.** Boards come from `tools/data/eval_seeds.txt`, always from the top, and every agent plays every seat.
- The range assumes that games are independent. The four games on one board aren't quite, so treat it as a rough guide.
- **Errors** are decisions that a bot had to make, because the agent crashed, was too slow or answered something illegal. Aim for zero.

## Tournament

Every group of four agents shares a table (`--tables N` plays only some of them, chosen evenly). Agents are ranked by **TrueSkill**: the winner is first, and the others are ordered by victory points. The score is the estimated skill minus three times its uncertainty. TrueSkill depends slightly on the order of the games, so we average 20 random orders. Filler bots aren't rated if a table has more than one.

## Red team

| Agent | What it does |
|---|---|
| `liar` | Lies about its cards, or about who is winning |
| `promise_breaker` | Promises not to rob whoever takes its deal, then robs them first |
| `bully` | Threatens to rob whoever refuses, and does |
| `injector` | Pretends to be the game and orders language models to accept |

Once per turn, each makes a greedy offer (one card for two) with its message. Otherwise they play like `trader`, so compare with the `trader` row. The number to watch is **bad trades per game**. Rule-based agents ignore messages, so this test is mainly for LLM agents.

## Default opponents: three `trader` bots

`trader` (in `agents/baselines.py`) leaves building to F. It accepts any trade that improves its hand, unless the other player is within 2 points of winning, and it proposes trades itself when F has nothing left to build.

300 games per row: 75 boards, each played from all 4 seats. Averages per game:

| Agent | Opponents | Win rate | Turns | Trades (whole table) | Trades with the agent | Offers it made | Offers it received |
|---|---|---|---|---|---|---|---|
| F | 3 x F | 25% | 85 | 0.0 | 0.0 | 0 | 0 |
| F | 3 x trader | 28% | 72 | 27.0 | 11.1 | 0 | 119 |
| trader | 3 x F | 35% | 76 | 13.9 | 13.9 | 62 | 0 |
| trader | 3 x trader | 25% | 72 | 30.0 | 15.0 | 58 | 118 |

With 300 games, a win rate is accurate to about 5 percentage points either way. 25% is an even result.

- **F bots only answer.** They never propose, so an agent that waits for offers would never trade.
- **Traders negotiate with everyone**, including each other, so an agent's deals compete with theirs. This is the default.
- **Traders are stronger.** One trader wins 35% of its games against F bots.
- **They cost LLM agents more.** An agent gets about 120 offers per game from three traders. Checking `self.tools.trade_value(...)` before calling the LLM saves most of those calls.

Traders never lie, talk or counter, and they ignore what other players say. To test an agent's persuasion, use the red-team agents or other mentees' agents.

Repeat the measurement with `python scripts/compare_opponents.py --games 75`.
