# Evaluating agents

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
