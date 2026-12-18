# Catanatron engine notes

How the Catanatron engine works, where it differs from the official Catan rules, and what we do about it.

- **Version studied:** commit [`ecf9311`](https://github.com/bcollazo/catanatron/tree/ecf931181b9a65bb4116a2153fb78c16f1438e00) (8 September 2026), package version 3.3.0. Needs Python 3.11 or newer. License: GPL-3.0.
- **Rule sources:** the [2020 rulebook](https://www.catan.com/sites/default/files/2021-06/catan_base_rules_2020_200707.pdf) and the [official base game FAQ](https://www.catan.com/faq/basegame).
- **Evidence:** points marked **(tested)** were confirmed by running the engine. The rest come from reading the source.
- Paths are relative to `catanatron/catanatron/` in the Catanatron repo.

## 1. Checking the project brief's facts

| Claim | Result |
|---|---|
| `play_tick()` gets `current_player()`, calls `decide(game, playable_actions)`, then `execute(action)` | Correct. It also notifies observers just before `execute` |
| `execute` checks legality unless `validate_action=False` | Correct. `OFFER_TRADE` has a separate check, because it is never in the playable list |
| `Action = (color, action_type, value)`; order WOOD, BRICK, SHEEP, WHEAT, ORE | Correct |
| `OFFER_TRADE` is never generated | Correct **(tested)** |
| `CONFIRM_TRADE` has no validity checks | Correct **(tested)**: a hand went to -1 wood |
| `DISCARD` has value `None`, so cards aren't chosen | **Outdated.** It is now `DISCARD_RESOURCE` and the player picks one card per action |
| `current_turn_index` and `current_player_index` are separate | Correct |
| Built-in bots R, W, VP, F, G, M, AB, SAB | Correct. There is also H (human in the terminal) |

Other differences found:

- `ACCEPT_TRADE` and `REJECT_TRADE` carry 11 values, not 10: the offer plus the proposer's seat number.
- `OFFER_TRADE` passes normal validation after the roll, but nothing checks that the proposer holds the cards **(tested)**.
- **Bug:** the proposer is asked to answer their own offer unless they sit in seat 0 **(tested)**. With the proposer in seat 2, seats 0, 1, 2 and 3 were all asked.

We don't use Catanatron's trade flow at all, so none of the trade problems affect us.

## 2. Useful details

**`MOVE_ROBBER` value:** `(coordinate, victim)`.
- `coordinate` is a cube coordinate such as `(0, -1, 1)`; `victim` is a `Color` or `None`.
- `None` is only offered when nobody at that hex has cards. Staying on the same hex is never offered.
- The stolen card is in the `ActionRecord.result`, not in the action.

**Chance outcomes can be supplied.** `execute(action, action_record=...)` uses the given dice, stolen card or dev card instead of drawing one **(tested with dice)**. Our referee relies on this.

**Seating is shuffled** by the game seed, whatever order you pass the players in **(tested)**. Per-player state keys use the seat number (`P0_WOOD_IN_HAND`), so always go through `player_key(state, color)`.

**The random stream is shared.** `game.copy()` keeps the same random generator as the real game. A bot that simulates a roll changes the next real roll **(tested)**: the same seed gave (4, 3) without a simulation and (5, 3) with one.

**Turn limit:** `TURNS_LIMIT = 1000`, after which there is no winner. `num_turns` includes the initial placement turns, so a 4-player game starts at 6 **(tested)**.

## 3. Development cards as implemented

- One per turn, tracked by `HAS_PLAYED_DEVELOPMENT_CARD_IN_TURN`.
- A card can't be played on the turn it was bought. The engine records which types you held when your last turn ended (`..._OWNED_AT_START`).
- Any playable card can be used before or after the roll. This matches the rules.
- Victory point cards count towards `ACTUAL_VICTORY_POINTS` at once, and stay out of the public `VICTORY_POINTS`.
- The deck has 14 knights, 5 victory points, and 2 each of Monopoly, Year of Plenty and Road Building. This matches the rules.

The one-per-turn, not-this-turn and before-the-roll rules were confirmed **(tested)**. They match the official timing, so nothing needs fixing.

## 4. Hidden information is not enforced

`decide()` receives the full game: every hand, every dev card and the order of the remaining deck. The built-in bots use it:

- **F plays a perfect Monopoly (tested).** It simulates each choice on the real hands. In five tests it always named the resource its opponents were secretly holding. A perfect card counter could work out the same totals from public events, so this is more a free memory aid than a leak of secrets.
- **VP can look at the next dev card**, because simulating a purchase draws the real top card.
- **AB and SAB** simulate from the true hands, so they know exactly who holds what.

Agents therefore never receive the game object, and bots receive a copy with the hidden cards redealt (see [DESIGN.md](DESIGN.md), section 4).

## 5. Differences from the official rules

### Fixed by us

| # | Rule | Catanatron | Official |
|---|---|---|---|
| 1 | **Longest Road after a road is cut** | Gives the card to whoever has the longest road, even below 5, and ignores ties **(tested)** | At least 5 roads. The holder keeps it in a tie; if others tie, nobody holds it |
| 2 | **Road ending at an opponent's building** | The last piece isn't counted: 3 roads measured as 2 **(tested)** | It counts. You just can't continue past the building |
| 3 | **Bank shortage** | Nobody is paid **(tested)** | If only one player is affected, they get what is left |
| 4 | **Winning** | Anyone can win at any moment **(tested)** | Only on your own turn, including at its start, before rolling |
| 5 | **Player trades** | One-shot offers from the active player only, and bots never make any | Other players can also make proposals and counter-offers |
| 6 | **Discarding on a 7** | One card at a time, one player after another, so later players see earlier discards | Each player chooses their own cards. We collect all choices first, then apply them |
| 7 | **Robbing a player with no cards** | Not offered if someone else on the hex has cards | Allowed; you get nothing |

Number 1 is serious. In the test, a player with 3 roads had them cut to 2 and 1, and was then **given** Longest Road and its 2 points.

It also affects ordinary games. I compared the engine with a separate calculation after every road and settlement:

| 4 identical bots | Games | Wrong player held Longest Road at some point | Card held with fewer than 5 roads | Any road length wrong |
|---|---|---|---|---|
| F | 60 | 5 (8%) | 2 | 8 (13%) |
| W | 300 | 58 (19%) | 0 | 198 (66%) |

### Left as they are

| Rule | Catanatron | Official |
|---|---|---|
| Starting corner for number tokens | Always the same corner | Any corner. Makes little difference, since terrain is random |
| `number_placement="random"` | 6 and 8 can be neighbours | Not allowed. We use the official spiral by default |
| Road Building | Must place both roads if possible | "May" place two |
| Year of Plenty with a low bank | Can take one card if a chosen pair isn't available | Not covered |
| Separate trade and build phases | Always combined | Combined is recommended for experienced players. We add a config option for strict phases |

### Where our game deliberately departs from the rules

- **Gifts and bribes** are on by default, as the project brief asks. Officially they are **not allowed**. The rulebook says "you cannot give away cards", and the FAQ rules out trading for nothing or for services, using avoiding the robber as its example. Set `allow_gifts = false` for official rules.
- **Limits on offers, messages and game length** exist so that games finish. The official rules have none.

### Official rulings that shape the project

- Players may talk, threaten and make deals at any time, including between a 7 and the robber move. Cards can't change hands until the robber is resolved.
- Players must say how many resource cards they hold, but don't have to tell the truth about which ones.
- You may make trade offers just to find out what others hold before playing Monopoly.
- Secret trades and trading on credit are not allowed. A promise to pay later is only talk.
- You can't show your hand to talk someone out of robbing you.
- Alliances are not prohibited.

## 6. Built-in bots

Four copies of the same bot per game, on an i9-13900HX.

| Bot | Key | How it chooses | Games timed | Seconds per game | Milliseconds per decision |
|---|---|---|---|---|---|
| Random | R | At random | 16 | 0.03 | 0.06 |
| WeightedRandom | W | At random, favouring cities, settlements and dev cards | 16 | 0.02 | 0.06 |
| VictoryPoint | VP | Most points right now | 16 | 0.29 | 0.9 |
| **ValueFunction** | **F** | Best position one step ahead | 16 | **0.74** | **3.4** |
| AlphaBeta, depth 1 | AB:1 | Search | 16 | 1.1 | 5.4 |
| AlphaBeta, depth 2, pruned | AB:2:base:True | Search | 12 | 4.1 | 23 |
| AlphaBeta, depth 2 (default) | AB | Search | 8 | 24 | 131 |
| SameTurnAlphaBeta | SAB | Search within the current turn | 8 | 22 | 123 |
| MCTS, 10 simulations | M | Random playouts in a tree | 6 | 66 | 140 |
| GreedyPlayouts, 25 playouts | G | Random playouts per option, using all 32 threads | 1 | 206 | 683 |

Bots other than G ran several games at once, one thread per game, so a single game alone may be a little faster.

**F is the default delegate:** it is fast, plays sensibly, and makes the same choice every time once its copy of the game has a fixed random seed.

Things to know about the bots:

- **None of them can judge a trade offer.** The search code behind AB and SAB doesn't support trade actions at all. Our adapter handles trades.
- **AB's handling of dice is broken (tested).** It should consider each roll from 2 to 12, but the engine ignores the requested value and rolls at random. One search simulated 9, 10, 9, 8, 7, 3, 7, 7, 9, 8, 7. AB still plays, but its search is noisier than its description suggests.
- **Results depend on `PYTHONHASHSEED`,** because some option lists are built from Python sets. Our options will be sorted, and evaluation will fix the hash seed.

A typical game between F bots has a median of 81 turns (80% fall between 66 and 109) and about 13 sevens.
