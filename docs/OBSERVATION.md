# What an agent sees

Agents receive an `Observation`. Every field is described in `catan/observation.py`. This page lists the **events** in `obs.events`.

Each event has `time`, `turn`, `type`, `player` and `data`. Everyone sees an event unless the table says otherwise.

| `type` | `player` | `data` |
|---|---|---|
| `game_start` | none | `seats` |
| `turn_start`, `turn_end` | active player | |
| `roll` | active player | `dice`, `total` |
| `production` | none | `gains` per player, `shortage` (resources the bank couldn't fully pay) |
| `discard` | who discarded | `count`, `cards` |
| `robber` | who moved it | `hex`, `victim` |
| `steal` | thief | `victim`, `stolen` (false if the victim had no cards) |
| `steal_card` | thief | `victim`, `resource`. **Only the thief and the victim see this** |
| `build_road`, `build_settlement`, `build_city` | builder | `edge` or `node` |
| `buy_dev_card` | buyer | |
| `dev_card_drawn` | buyer | `card`. **Only the buyer sees this** |
| `play_dev_card` | who played it | `card`, plus `resources` (Year of Plenty) or `resource` and `taken` per player (Monopoly) |
| `bank_trade` | active player | `give`, `want`, `rate` |
| `offer` | proposer | `offer_id`, `to`, `give`, `want`, `parent_id` for counter-offers and new versions |
| `response` | who answered | `offer_id`, `answer` |
| `offer_closed` | proposer | `offer_id`, `outcome`: `rejected` or `withdrawn` |
| `trade` | proposer | `offer_id`, `gave` per player |
| `gift` | giver | `offer_id`, `from`, `to`, `cards` |
| `trade_failed` | proposer | `offer_id`, `partner`, `cannot_pay` (who didn't hold the cards) |
| `longest_road`, `largest_army` | new holder, or none | `previous` holder |
| `game_end` | winner | `victory_points`, now including hidden cards |

With `public_discards = false`, `discard` has no `cards`, and the owner gets a private `discard_cards` event.

What an agent never sees: other players' cards, the order of the development card deck, the bank's exact contents, another agent's `reasoning`, and whether an offer was unbacked.
