# Does trading matter? (sanity check)

**Question.** In our setup the built-in bot (`ValueFunctionPlayer`) makes all decisions except trades and the robber. Is that enough room for a better trader to win more often? If not, the project's agents would all look the same.

**Method.** 4-player games with `SimpleTradeBot` (ST) and `NoTradeBot` (NT). Every setup was run on the same 250 fixed seeds × 4 seat rotations = 1,000 games, 6,000 games in all (`python eval/sanity_check.py --games 1000`, 5 minutes on 32 cores). Each setup was also run with `SimpleTradeBotNoRob`, which trades like ST but leaves the robber to the built-in bot, so the trading effect can be separated from the robbing effect. Win rates have 95% Wilson confidence intervals. "Chance" is the win rate if both bots were equally good.

## Results

| Setup | Measured | Win rate [95% CI] | Chance | Difference [95% CI] | Completed trades / game |
|---|---|---|---|---|---|
| **With "rob the leader"** | | | | | |
| control: 1 ST vs 3 NT | ST | 26.4% [23.8, 29.2] | 25% | +1.4 pp [−1.2, +4.2] | 0.00 |
| 1 NT vs 3 ST | NT | 20.3% [17.9, 22.9] | 25% | **−4.7 pp [−7.1, −2.1]** | 3.09 |
| 2 ST vs 2 NT | either ST | 58.6% [55.5, 61.6] | 50% | **+8.6 pp [+5.5, +11.6]** | 1.09 |
| **Trading only (robber left to the bot)** | | | | | |
| control: 1 ST-NoRob vs 3 NT | ST-NoRob | 24.9% [22.3, 27.7] | 25% | −0.1 pp [−2.7, +2.7] | 0.00 |
| 1 NT vs 3 ST-NoRob | NT | 23.1% [20.6, 25.8] | 25% | −1.9 pp [−4.4, +0.8] | 2.93 |
| 2 ST-NoRob vs 2 NT | either ST-NoRob | 54.4% [51.3, 57.5] | 50% | **+4.4 pp [+1.3, +7.5]** | 1.10 |
| 2 ST-NoRob vs 2 NT, **3 offers/turn** | either ST-NoRob | 54.5% [51.4, 57.6] | 50% | +4.5 pp [+1.4, +7.6] | 1.23 |

In the 2 vs 2 rows, "Difference" is for the *pair*. Per player it is about half of that: +4.3 pp with robbing, +2.2 pp for trading alone.

## What this tells us

1. **The setup is fair.** In the control rows no trade can happen, because NoTradeBots never accept. With the robber also left to the bot, the two bots behave identically, and the measured difference is −0.1 pp, as it should be. Seat rotation and fixed seeds introduce no bias.
2. **Trading helps, but only a little in this setup.** Trading alone gives two traders +4.4 pp as a pair, about **+2 pp per player**. That is **below the 3 pp mark**. A lone non-trader among traders loses 1.9 pp, which is not significant at 1,000 games.
3. **Robbing the leader matters about as much as trading.** Adding it roughly doubles every effect (+8.6 pp for the pair, −4.7 pp for the lone non-trader). Mentees can gain a lot from the robber alone.
4. **The bottleneck is acceptance, not offers.** SimpleTradeBot makes about 17 offers per game, but only about 1 trade per game completes in the 2 vs 2 setup and about 3 among three traders. Allowing 3 offers per turn raises offers to about 100 per game but completed trades only from 1.10 to 1.23, with no change in win rate. Most offers are 1-for-1 requests the other side has no reason to accept.
5. **Statistical power.** At 1,000 games, a single agent's win rate has a CI of about ±2.7 pp. To tell agents apart by 2–3 pp, evaluations need **2,000+ games per comparison**, or a paired design on the same seeds, which `evaluate.py` already uses.

## Suggestions

The effect of trading is small (≈ 2 pp per player for a naive trader), so:

- **Expect bigger effects from better traders, not from the rules.** SimpleTradeBot completes about 1 trade per game. Agents that offer 2-for-1 deals, target what opponents actually need (visible from their buildings and production), or accept more often will trade much more. Week 1 should measure this, and if completed trades stay near 1 per game, the format needs changing.
- **Let agents pick the build priority** (city / settlement / dev card / road) through an optional hook passed to the built-in bot. Right now the bot spends cards however it likes, so a trade made "for a city" may end up buying a road. This is the change most likely to make trading matter.
- **Score the robber more prominently.** It is already as strong a lever as trading. Report it separately in `evaluate.py` (e.g. cards stolen from the leader, production blocked), so mentees see where their wins come from.
- **Add counter-offers in Week 3** (respond with a modified offer instead of yes/no). The data shows that one-shot offers rarely match, and counter-offers are exactly the negotiation the project is about.
- **Use 2,000 games for final comparisons**, and the same seeds for every agent (already the default).
- Keep `max_offers_per_turn = 1` for now. More offers didn't help naive agents, and with LLM agents every offer costs calls.
