# Does trading matter? (sanity check)

**Question.** In our setup the built-in bot (`ValueFunctionPlayer`) makes all decisions except trades and the robber. Is that enough room for a better trader to win more often? If not, the project's agents would all look the same.

**Method.** 4-player games with `SimpleTradeBot` (ST) and `NoTradeBot` (NT). Each setup was played on the same fixed seeds, with every seed played 4 times so that every bot sits in every seat and plays every colour once. Each setup was also run with `SimpleTradeBotNoRob`, which trades like ST but leaves the robber to the built-in bot, so the trading effect can be separated from the robbing effect. Win rates have 95% Wilson confidence intervals. "Chance" is the win rate if both bots were equally good. In total: **14,000 games**, 6 × 1,000 plus 2 × 4,000. Reproduce with:

```bash
python eval/sanity_check.py --games 1000                                   # the 6 setups (~5 min on 32 cores)
python eval/sanity_check.py --games 4000 --only-2v2-norob --max-offers 1   # the larger runs
python eval/sanity_check.py --games 4000 --only-2v2-norob --max-offers 3
```

## Results

| Setup | Games | Measured | Win rate [95% CI] | Chance | Difference [95% CI] | Completed trades / game |
|---|---|---|---|---|---|---|
| **With "rob the leader"** | | | | | | |
| control: 1 ST vs 3 NT | 1000 | ST | 27.4% [24.7, 30.2] | 25% | +2.4 pp [−0.3, +5.2] | 0.00 |
| 1 NT vs 3 ST | 1000 | NT | 19.5% [17.2, 22.1] | 25% | **−5.5 pp [−7.8, −2.9]** | 3.05 |
| 2 ST vs 2 NT | 1000 | either ST | 55.6% [52.5, 58.7] | 50% | **+5.6 pp [+2.5, +8.7]** | 1.07 |
| **Trading only (robber left to the bot)** | | | | | | |
| control: 1 ST-NoRob vs 3 NT | 1000 | ST-NoRob | 24.2% [21.6, 27.0] | 25% | −0.8 pp [−3.4, +2.0] | 0.00 |
| 1 NT vs 3 ST-NoRob | 1000 | NT | 22.0% [19.5, 24.7] | 25% | **−3.0 pp [−5.5, −0.3]** | 2.95 |
| 2 ST-NoRob vs 2 NT | 1000 | either ST-NoRob | 52.8% [49.7, 55.9] | 50% | +2.8 pp [−0.3, +5.9] | 1.11 |
| 2 ST-NoRob vs 2 NT | **4000** | either ST-NoRob | 53.5% [52.0, 55.0] | 50% | **+3.5 pp [+2.0, +5.0]** | 1.11 |
| 2 ST-NoRob vs 2 NT, **3 offers/turn** | **4000** | either ST-NoRob | 53.5% [51.9, 55.0] | 50% | +3.5 pp [+1.9, +5.0] | 1.21 |

In the 2 vs 2 rows, "Difference" is for the *pair*. Per player it is about half of that.

## What this tells us

1. **The setup is fair.** In the trading-only control (row 4) the two bots behave identically, because nobody accepts trades and the robber is left to the bot, and the measured difference is −0.8 pp, within noise. Building this check exposed two sources of bias, both now fixed in `evaluate.py` (see ENGINE_NOTES.md §5):
   - the same seed gave different games in different processes (Python hash randomisation), so the scripts now force `PYTHONHASHSEED=0`;
   - the engine breaks some ties by colour, so colours are now rotated together with seats.
2. **Trading on its own helps, but only a little.** Over 4,000 games two naive traders win **+3.5 pp** more often than chance as a pair, which is **about +1.75 pp per player**. That is clearly real, but **below the 3 pp mark**. A lone non-trader among traders loses 3.0 pp.
3. **Robbing the leader matters about as much as trading.** With it, the pair's edge rises to +5.6 pp and the lone non-trader drops to −5.5 pp. Mentees can gain a lot from robber choices alone.
4. **The bottleneck is acceptance, not offers.** SimpleTradeBot makes about 17 offers per game, but only about 1 trade per game completes in the 2 vs 2 setup and about 3 among three traders. Allowing 3 offers per turn raises offers to about 100 per game but completed trades only from 1.11 to 1.21, with *no* change in win rate. Most offers are 1-for-1 requests the other side has no reason to accept.
5. **Statistical power.** At 1,000 games a single win rate has a CI of about ±2.7 pp, and two runs of the same setup can differ by 3 pp just by chance. To tell agents apart by 2–3 pp, evaluations need **2,000–4,000 games**. Use the same seeds for every agent; `evaluate.py` already does.

## Suggestions

The trading effect is small (≈ 1.75 pp per player for a naive trader), so:

- **Expect bigger effects from better traders, not from the rules.** SimpleTradeBot completes about 1 trade per game. Agents that offer 2-for-1 deals, target what opponents actually need (visible from their buildings and production), or accept more often will trade much more. Week 1 should measure completed trades per game. If good rule-based agents still sit near 1–2, change the format (below).
- **Let agents pick the build priority** (city / settlement / dev card / road) through an optional hook passed to the built-in bot. Right now the bot spends cards however it likes, so a trade made "for a city" may end up buying a road. This is the change most likely to make trading matter.
- **Report the robber separately.** It is already as strong a lever as trading. Showing it in `evaluate.py` (e.g. cards stolen from the leader, production blocked) would let mentees see where their wins come from.
- **Add counter-offers in Week 3** (respond with a modified offer instead of yes/no). The data shows that one-shot offers rarely match, and counter-offers are exactly the negotiation the project is about.
- **Use 2,000+ games for final comparisons** and keep the fixed seeds.
- Keep `max_offers_per_turn = 1` for now. More offers didn't help, and with LLM agents every offer costs calls.
