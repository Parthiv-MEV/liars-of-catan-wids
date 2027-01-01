# Krish: PipTrader

## The idea

A trade is good if it helps me **more** than it helps the other player, and helping a player who is ahead of me costs extra. The agent also asks for good terms: it uses card counting to guess what a trade is worth to the other side, and offers the deal that is best for me among those they should still accept.

It uses fixed rules, no language model. It never sends messages, so it doesn't lie: the `trader` bots ignore messages, so a lie couldn't gain anything here.

## How it works

Decisions it makes itself:

| Method | Rule |
|---|---|
| `respond_to_offer` | Net gain = my gain - (0.3 + 0.1 for each point they are ahead of me) x their gain. Accept above 0.02. Never trade with someone within 2 points of winning, unless the trade lets me win right now |
| `choose_action` | The bot does the building. When it wants to end the turn or pay the bank, first look for a trade: every swap of 1-2 cards for 1-2 cards, best net gain first, only if the other player must hold the cards and should gain at least 0.03 |
| `on_other_turn` | The same search, with one offer to the active player |
| `choose_partner` | Of the players who accepted, trade with the one with the best net gain |
| `choose_robber` | Block the hex that costs the strongest players most (points above 6 count triple), and avoid my own hexes |
| `choose_settlement` | Pips weighted by resource (wheat and ore a bit higher, sheep lower), plus a bonus for each resource I don't produce yet |

Decisions it leaves to the bot: all building, roads, development cards, discards.

What it remembers during a game: nothing of its own. It reads old offers from `obs.events`, so that it doesn't repeat one within 4 turns, and uses the card counter in `self.tools`.

## Results

`python -m tools.evaluate mentees/krish/agent.py`: 100 games against three traders

| | |
|---|---|
| **Win rate** | **37% (28% to 47%)** (an average player wins 25%) |
| Victory points | 7.79 (7.36 to 8.22) |
| Trade value | +1.98 per game (+1.85 to +2.12) |
| Turns to 7 points | 59 (median), reached in 78 of 100 games |
| Trades | 15.1 per game |
| Errors | 0 |

`python -m tools.compare mentees/krish/agent.py agents/template/agent.py`: 100 pairs of twin games

| | PipTrader minus template | 95% range | Verdict |
|---|---|---|---|
| Win rate | +11% (37% against 26%) | +1% to +21% | **PipTrader is better** |
| Victory points | +0.43 | -0.07 to +0.93 | can't tell |
| Trade value | +1.35 | +1.18 to +1.51 | **PipTrader is better** |
| Turns to 7 points | -2.8 | -6.4 to +0.8 | can't tell |

Per trade, PipTrader gained +0.13 and its partner +0.07. The template gained +0.06 and its partner +0.08.

### Which rules matter?

I turned the rules off one at a time and played twin games against the full agent (which still had the rules listed under *What didn't work*). This used 20 *other* boards (80 games per row, evaluation boards 101-120), so that the results above are on boards I didn't tune on.

| Version | Win rate | Win rate, minus full agent | Victory points, minus full agent |
|---|---|---|---|
| Full agent | 48% | | |
| Never proposes trades | 32% | **-15% (-29% to -1%)** | **-0.68 (-1.23 to -0.12)** |
| Bot answers offers and picks partners | 36% | **-11% (-22% to -1%)** | -0.44 (-0.96 to +0.08) |
| Bot places settlements | 41% | -6% (-18% to +5%) | -0.29 (-0.76 to +0.18) |
| Bot moves the robber | 44% | -4% (-13% to +6%) | -0.21 (-0.63 to +0.20) |
| Template | 32% | -15% (-33% to +3%) | -0.80 (-1.51 to -0.09) |

Only the two trading rules clearly help. The settlement and robber rules point the right way, but 80 games can't confirm it.

## Lies, promises and trust

All lie and promise rates are 0, because the agent sends no messages. Its trade, robber and settlement decisions fill in `reasoning`.

**A good moment** (board 67086, turn 9): on RED's turn, PipTrader offered 1 wood for 1 sheep + 1 wheat. Its reasoning: *"Worth +0.61 to me and about +0.03 to RED, who should accept."* RED accepted. It was the best offer of all 100 games. PipTrader still lost that game with 7 points, and RED built a settlement right after the trade.

## What surprised me

- **The traders accept lopsided deals.** Of the 1107 trades that PipTrader proposed and completed in the evaluation, 351 (32%) got it 2 cards for 1. A trader only asks "does this help me?", never "who does this help more?".
- **Asking matters more than answering.** 1107 of its 1509 trades came from its own offers, and turning off proposals hurt the most.
- **Refusing to help the leader rarely comes up.** Of the 8354 offers it held the cards for, only 127 were turned down because they helped the other player too much, and 157 because they were close to winning. Most (7320) simply weren't useful to it.
- **Good trades don't guarantee wins.** Trade value went up a lot, but victory points only a little. The building still comes from the bot, and that is probably the limit now.
- **Luck is large.** The same rules won 48% on the boards I developed on and 37% on the official ones.

## What didn't work

- **Always building a city or settlement first**, playing a **knight before the roll** when robbed, and choosing the **monopoly** resource by card counting. Turning them off changed almost nothing, or nothing at all, because the bot already does the same or decides earlier. I removed them.
- **Changing how much I care about the other player's gain.** Ignoring it (weight 0) won 36%, and caring much more (0.8) won 35%, against 48% for 0.3. The ranges include 0, so 0.3 is a reasonable choice, not a proven best one.
- **Repeating offers sooner** (every 2 turns instead of 4) didn't help: 45%.

## What I would try next

- Take over the building: choose a target, such as the next city, and trade towards it. Race for Longest Road when it is close.
- Test against agents that lie or make offers they can't pay for (`--red-team`), and against other mentees' agents, who won't accept 2 for 1 so easily.
- Add messages: tell the table who is winning, and promise not to rob a player who trades with me.
