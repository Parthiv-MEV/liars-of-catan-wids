# Catanatron engine notes

These notes describe how the Catanatron engine works, so you can write agents without reading all of its source.
Everything here was checked against the source code **and** by running small experiments.

- **Pinned commit:** [`ecf9311`](https://github.com/bcollazo/catanatron/tree/ecf931181b9a65bb4116a2153fb78c16f1438e00) (8 Sep 2026, "Rework custom bots: shared registry, one lifecycle, bots in any language")
- **Package version:** `catanatron 3.3.0`, **requires Python ≥ 3.11**
- **License:** GPL-3.0. We use it as a git submodule under `engine/catanatron` and never copy its code into this repo.

Source paths below are relative to `engine/catanatron/catanatron/catanatron/`.

---

## 1. The turn loop (`game.py`)

```python
def play_tick(self):
    player = self.state.current_player()
    action = player.decide(self, self.playable_actions)
    for observer in self._steppers:          # accumulators/players that override step()
        observer.step(self, action)          # called BEFORE the action is applied
    return self.execute(action)

def execute(self, action, validate_action=True):
    if validate_action and not is_valid_action(self.playable_actions, self.state, action):
        raise ValueError(...)
    action_record = apply_action(self.state, action)
    self.playable_actions = generate_playable_actions(self.state)
    return action_record
```

- `Game.play()` runs `play_tick()` until someone reaches 10 VP or `state.num_turns` hits `TURNS_LIMIT = 1000`. In that case `winning_color()` is `None`.
- `state.current_player()` is whoever must act **right now**. During discards and trade responses that can be someone other than the player whose turn it is (`state.current_turn_index`).
- **Correction:** `is_valid_action` already has a special case for `OFFER_TRADE`. An offer is accepted with validation ON if:
  - it is the current player's turn,
  - the prompt is `PLAY_TURN`,
  - the player has rolled,
  - both sides of the trade are non-empty and no resource appears on both sides (`is_valid_trade`).

  So `execute(..., validate_action=False)` is **not** needed to inject offers. However, the check does **not** verify:
  - that the offerer holds the offered cards,
  - that the player is not in the middle of a Road Building card (`state.is_road_building`).

  Our game loop adds both checks.

## 2. Actions (`models/enums.py`)

```python
Action = namedtuple("Action", ["color", "action_type", "value"])
RESOURCES = ["WOOD", "BRICK", "SHEEP", "WHEAT", "ORE"]   # this order everywhere
```

Resources are plain strings. A "freqdeck" is a list of 5 counts in that order, e.g. `[0, 1, 0, 2, 0]` = 1 brick + 2 wheat.

| ActionType | `value` |
|---|---|
| `ROLL` | `None` (the action record's `result` is the dice, e.g. `(3, 4)`) |
| `MOVE_ROBBER` | `(tile_coordinate, victim_color_or_None)`, e.g. `((0, -1, 1), Color.BLUE)`. The coordinate is a cube coordinate `(x, y, z)`. The action record's `result` is the stolen resource (or `None`). |
| `DISCARD_RESOURCE` | one resource string (one card per action) |
| `BUILD_ROAD` | edge id, a pair of node ids, e.g. `(3, 12)` |
| `BUILD_SETTLEMENT` / `BUILD_CITY` | node id (int) |
| `BUY_DEVELOPMENT_CARD` | `None` (record result = card drawn) |
| `PLAY_KNIGHT_CARD`, `PLAY_ROAD_BUILDING` | `None` |
| `PLAY_YEAR_OF_PLENTY` | tuple of 1–2 resources |
| `PLAY_MONOPOLY` | resource |
| `MARITIME_TRADE` | 5-tuple: 4 "give" slots (padded with `None` for 3:1/2:1 ports) + the resource received, e.g. `("WOOD","WOOD","WOOD","WOOD","ORE")` |
| `OFFER_TRADE` | 10-tuple: first 5 = offered freqdeck, last 5 = asked freqdeck |
| `ACCEPT_TRADE` / `REJECT_TRADE` | **Correction:** an **11-tuple**, the 10 above + the offerer's seat index (it is `state.current_trade`) |
| `CONFIRM_TRADE` | 11-tuple: the 10 above + the partner's `Color` |
| `CANCEL_TRADE`, `END_TURN` | `None` |

## 3. Prompts (`ActionPrompt`) and who decides

`BUILD_INITIAL_SETTLEMENT`, `BUILD_INITIAL_ROAD`, `PLAY_TURN`, `DISCARD`, `MOVE_ROBBER`, `DECIDE_TRADE`, `DECIDE_ACCEPTEES`.

`generate_playable_actions(state)` (`models/actions.py`) builds the legal list for the current prompt:

- `PLAY_TURN` before rolling: dev cards + `ROLL`. After rolling: dev cards, `END_TURN`, builds, `BUY_DEVELOPMENT_CARD`, `MARITIME_TRADE`. **Confirmed: `OFFER_TRADE` is never generated.**
- `MOVE_ROBBER`: one action per (tile, victim) pair. A tile with no stealable opponent gives a single `(tile, None)` action. You can't keep the robber where it is.
- `DECIDE_TRADE`: `REJECT_TRADE` always; `ACCEPT_TRADE` only if the responder holds the asked cards.
- `DECIDE_ACCEPTEES`: `CANCEL_TRADE` + one `CONFIRM_TRADE` per player that accepted.

## 4. Trade flow (`apply_action.py`)

1. `OFFER_TRADE`: sets `is_resolving_trade = True` and `current_trade = (*offer, offerer_seat)`, then asks players in seat order (prompt `DECIDE_TRADE`).
2. Each `ACCEPT_TRADE` / `REJECT_TRADE` moves to the next seat. After the last seat:
   - nobody accepted → back to the offerer in `PLAY_TURN`;
   - otherwise → offerer gets `DECIDE_ACCEPTEES`.
3. `CONFIRM_TRADE` swaps the cards; `CANCEL_TRADE` doesn't. Both return to `PLAY_TURN` for the offerer.

### ⚠ Differences from the earlier notes / engine bugs

- **The offerer is asked about their own offer.** The "next seat" search skips the *responder's* colour instead of the offerer's. So if the offerer is not in seat 0, they get a `DECIDE_TRADE` prompt for their own offer. They can `ACCEPT_TRADE`, and then `CONFIRM_TRADE` with **themselves**. Verified experimentally: with the offerer in seat 2, seats 0, 1, 2, 3 were all asked. Our game loop answers `REJECT_TRADE` for the offerer automatically and never shows it to the agent.
- **`CONFIRM_TRADE` has no validity checks (confirmed).** Verified: confirming after the partner lost the asked card leaves them with **−1 ORE**. The `ACCEPT_TRADE` check only happens when the responder answers, so our loop re-checks both hands before every confirm.
- Upstream only has one trade test (`tests/test_game.py::test_trading_sequence`). It uses 3 players with the offerer in seat 0, which is why it doesn't catch the self-ask bug.

## 5. Reading state (`state.py`, `state_functions.py`)

- **Seating is shuffled.** `State.__init__` calls `self.random.sample(players, ...)`. The seat order is `state.colors`, and per-player keys use the **seat index**: `P{seat}_...`. Always go through `player_key(state, color)` rather than assuming `P0` is the first player you passed in.
  - For a fixed seed, the shuffle is the same permutation of *input positions*, and the board is identical. So rotating the input list rotates which player gets which seat (verified). `evaluate.py` relies on this to balance seats.
- Useful keys (`key = player_key(state, color)`):
  - `{key}_{RESOURCE}_IN_HAND`, `{key}_{DEVCARD}_IN_HAND`
  - `{key}_VICTORY_POINTS`: **public** VP (no hidden VP cards)
  - `{key}_ACTUAL_VICTORY_POINTS`: true VP, used to decide the winner
  - `{key}_HAS_ROLLED`, `{key}_ROADS_AVAILABLE`, `{key}_LONGEST_ROAD_LENGTH`, `{key}_HAS_ROAD`, `{key}_HAS_ARMY`, `{key}_PLAYED_KNIGHT`
- Clean helpers in `state_functions.py`:
  - `get_player_freqdeck(state, color)`: hand as a 5-list
  - `player_num_resource_cards(state, color, resource=None)`
  - `get_actual_victory_points(state, color)`, `get_visible_victory_points(state, color)`
  - `get_dev_cards_in_hand`, `get_played_dev_cards`, `get_longest_road_color`, `get_largest_army`
  - `get_player_buildings(state, color, "SETTLEMENT" | "CITY")`
- Board: `state.board.robber_coordinate`, `state.board.map.land_tiles[coord]` (has `.resource` and `.number`), `state.board.buildings[node_id] = (color, "SETTLEMENT" | "CITY")`.
- **Games depend on Python's hash seed and on colours.** A few option lists are built from Python `set`s (e.g. robber victims, Year of Plenty choices). Their order depends on `PYTHONHASHSEED`, which is random per process, and on the colours involved, and bots break ties by taking the first best option. So the same seed can give a different game in another process, and a colour can carry a small systematic edge. `evaluate.py` therefore forces `PYTHONHASHSEED=0` and rotates colours together with seats.
- `state.num_turns` counts completed turns, **including** the initial-placement turns. `state.action_records` is the full log of `ActionRecord(action, result)`.

## 6. Observers / accumulators (`observer.py`)

Confirmed with small corrections. `Game.play(accumulators=[...])` takes `GameObserver` objects with three optional hooks:

- `before(game)`: once, after the board is set up.
- `step(game_before_action, action)`: before every action. It receives the *intended* action, not the `ActionRecord`, so dice and stolen cards are not in it yet; read them from `state.action_records[-1]` afterwards.
- `after(game)`: once, at the end.

`play()`'s docstring still mentions `consume`/`finalize`; that is out of date. Actions applied by calling `game.execute()` directly do **not** trigger `step`. Our game loop calls the logger itself, so injected offers are logged too.

## 7. Built-in bots

All registered in `players/__init__.py` (CLI keys in brackets).

Speed: 4-player games, all four seats the same bot, one CPU core, this machine. Strength: 320 four-player games of F vs AB1 vs AB2P vs W, seats rotated.

| Bot | Key | Idea | Time / game | Strength |
|---|---|---|---|---|
| `RandomPlayer` | R | uniform random | 0.02 s | very weak (games last ~320 turns) |
| `WeightedRandomPlayer` | W | random, favours city > settlement > dev card | 0.016 s | 0 wins / 320 vs the bots below |
| `VictoryPointPlayer` | VP | greedy on immediate VP | 0.25 s | weak |
| **`ValueFunctionPlayer`** | **F** | one-step lookahead on a hand-tuned value function | **0.57 s** | **111 / 320 wins (35%)** |
| `AlphaBetaPlayer(depth=1)` | AB:1 | expectimax depth 1 | 0.78 s | 92 / 320 (29%) |
| `AlphaBetaPlayer(depth=2, prunning=True)` | AB:2:base:True | expectimax depth 2, pruned actions | 2.7 s | 117 / 320 (37%) |
| `AlphaBetaPlayer(depth=2)` (default) | AB | expectimax depth 2 | 17 s | strongest (not timed in the head-to-head) |
| `SameTurnAlphaBetaPlayer` | SAB | AB limited to the current turn | not timed | — |
| `GreedyPlayoutsPlayer` | G | 25 random playouts per action, multiprocess | 125 s | — |
| `MCTSPlayer` | M | MCTS, 10 simulations | 108 s | — |

### Delegate bot choice: `ValueFunctionPlayer` (F)

Every non-trade, non-robber decision is made by **one fixed bot**, the same for every agent. We use `ValueFunctionPlayer` with default params:

- **Strength:** it wins about as often as pruned depth-2 AlphaBeta (35% vs 37%, within noise for 320 games) and clearly beats AB depth 1 and the random bots.
- **Speed:** about 0.6 s per game, roughly 5× faster than pruned AB2 and 30× faster than default AB. On 32 cores that is about 50 games/s, so 3000 games take about a minute.
- **Deterministic:** with `epsilon=None` it uses no randomness, so a game is fully determined by its seed plus the agents' choices. Results are reproducible.
- **Simple:** students can read `players/value.py` in 10 minutes and understand why it builds what it builds.
