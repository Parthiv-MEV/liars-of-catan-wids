# Liars of Catan: design

Status: **approved on 18 December 2026**, with the changes listed in section 10, and built. [PROGRESS.md](PROGRESS.md) lists what is still open.
Engine facts and test results that this design relies on are in [ENGINE_NOTES.md](ENGINE_NOTES.md).

## 1. Summary

- Catanatron stays **unmodified**, pinned to one commit and installed with pip. Our package wraps it.
- A small subclass corrects the rules Catanatron gets wrong. Our own **referee** runs the turn, trades, chat, timeouts and logging.
- Agents see an `Observation` (what a real player would see) and return small dataclasses. They never see the engine.
- Every unfilled agent method falls back to a built-in bot, so a blank agent plays complete games.

```
 agents (mentee code)          gets Observation + legal options, returns a Decision
        |
 catan/referee.py              turn loop, negotiation, chat, limits, timeouts, fallbacks
        |            \
 catan/engine.py      catan/log.py ---> game.jsonl ---> analysis/, replay, finetune/
        |                               (true state, observations, messages, LLM calls)
 Catanatron (pinned, unmodified)   board, building, dev cards, production, bots
```

## 2. Engine: wrap or fork?

**Decision: wrap (option a).**

| | Wrap | Fork + submodule |
|---|---|---|
| Trading, chat, gifts | New code either way. Catanatron's trade flow fits one-shot offers, not counter-offers or offers from other players, so we would bypass it in both cases | Same |
| Rule fixes needed inside the engine | 3 (Longest Road, bank shortage, winning only on your turn). Each fits in one subclass | Direct patches |
| Built-in bots see the fixed rules when they look ahead | Yes, because `copy()` returns our subclass | Yes |
| Install for mentees and Colab | One `pip install` | Submodule clone; students often forget `--recurse-submodules` |
| Updating Catanatron | Change one commit hash, run the tests | Rebase patches |

You mentioned you expect to modify the engine later. With this design most changes go in `catan/engine.py` or `catan/referee.py`. If you ever need a change inside Catanatron itself, we point the pinned dependency at a fork: a one-line change.

### How each rule change is implemented

`catan/engine.py` contains `LiarsGame(Game)`, which overrides three methods:

- **`execute()`** calls Catanatron, then corrects two things:
  - *Longest Road*: recalculates road lengths and the card holder from the board, then corrects the victory points.
  - *Bank shortage*: if only one player is affected, that player gets whatever is left.
- **`winning_color()`** only returns the player whose turn it is.
- **`copy()`** returns a `LiarsGame`, so the bots use the corrected rules too.

Other changes live in the referee:

| Rule | Approach |
|---|---|
| Player trades, counter-offers, gifts | Our own negotiation code (section 3). Catanatron's `OFFER_TRADE`/`CONFIRM_TRADE` are never used |
| Discarding | The agent returns the whole set of cards. Everyone chooses from the same observation, then all discards are applied together |
| Robber victim | Adds the official option to pick a victim with no cards (and steal nothing). This matters when an agent wants to keep a "won't rob you" promise |
| Dice, steals, dev deck, seating | Drawn from separate random streams derived from the game seed |

The last row fixes a real problem for evaluation. In Catanatron the bots' lookahead uses the same random stream as the dice, so a bot that thinks differently changes the next roll. With separate streams, the same seed always gives the same board, dice sequence and dev deck, so comparisons between agents are much less noisy.

## 3. A turn

1. **Turn start.** If the player already has 10 VP, they win without rolling (official FAQ).
2. **Before the roll.** Roll, or play a development card first.
3. **Roll.**
   - Not a 7: production.
   - A 7: a chat window opens (the official FAQ allows threats and deals here, but no trades). Then discards, then the robber.
4. **Main phase.** Until the player ends the turn, they can build, buy or play a dev card, trade with the bank, propose a trade, send a message or give a gift. Trading and building can be mixed in any order.
5. **Other players' windows.** Right after the roll, and again after each action of the active player, every other player may send a message or propose a trade to the active player. They can make one proposal per turn, at whichever moment suits them. Passing is free.

### Negotiation

An offer has `give`, `want`, `to` (one player or everyone) and an optional message. One side is always the active player.

An accepted offer to **one** player goes through at once. For an offer to **everyone**, the proposer still chooses.

1. Everyone addressed answers **accept**, **reject** or **counter**, each with an optional message. They answer at the same time and the answers are then revealed. This avoids a seat-order advantage and lets LLM calls run in parallel.
2. The proposer picks one acceptor, accepts a counter-offer, makes a new offer, or walks away.
3. Before any cards move, the referee checks that both sides hold them. If not, the trade is cancelled and logged, and everyone sees that it failed.

All trades and offers are public, because the official FAQ forbids secret trades.

### Config options and defaults

All of these live in one `GameConfig` dataclass, loadable from TOML.

| Option | Default | Official rules |
|---|---|---|
| `allow_gifts` (one-way transfers, both directions with the active player, recipient must accept) | **on** | **Forbidden.** The rulebook says you cannot give away cards; the FAQ also rules out paying for services such as not being robbed. On because you asked for it |
| `allow_unbacked_offers` (propose cards you don't hold) | **on** | Not covered, but the FAQ allows probing with offers and says players need not tell the truth about their cards. Accepting always requires holding the cards. Logged with `"unbacked": true`, which only the proposer and the log can see |
| `private_messages` | off | Table talk is public |
| `public_discards` | on | Not covered. Discards go back to face-up piles, so players can normally see them |
| `combined_trade_build` | on | Rulebook recommends it for experienced players; strict phases are the basic rule |
| `max_offers_active` / `max_offers_other` (per turn) | 3 / 1 | No limit; needed so games end |
| `max_windows_per_turn` (for the other players) | 8 | No limit. 0 turns the windows off |
| `max_negotiation_rounds` | 3. Each new offer from the active player starts a round | No limit |
| `max_messages_per_turn` (per player) | 3, up to 300 characters | No limit |
| `max_turns` | 1000 | No limit; the game then ends with no winner |
| `number_placement` | official spiral | Same |
| `friendly_robber`, `discard_limit`, `vps_to_win` | off, 7, 10 | Same |

## 4. Agent interface

```python
class Agent:
    # Lifecycle and information. Return nothing.
    def on_game_start(self, obs): ...
    def on_turn_start(self, obs): ...
    def on_event(self, obs, event): ...        # every public event, plus private ones you are part of
    def on_message(self, obs, message): ...
    def on_turn_end(self, obs): ...
    def on_game_end(self, obs, result): ...

    # Decisions. Each returns a decision object.
    def choose_settlement(self, obs, options): ...        # initial placement
    def choose_road(self, obs, options): ...              # initial placement and Road Building
    def choose_before_roll(self, obs, options): ...       # roll or play a dev card
    def choose_action(self, obs, options): ...            # main phase, called until EndTurn
    def choose_year_of_plenty(self, obs, options): ...
    def choose_monopoly(self, obs, options): ...
    def choose_discard(self, obs, count): ...
    def choose_robber(self, obs, options): ...            # hex and victim

    # Negotiation
    def respond_to_offer(self, obs, offer, options): ...  # Accept, Reject or Counter; gifts too
    def choose_partner(self, obs, offer, responses): ...  # after others have answered
    def on_other_turn(self, obs): ...                     # propose and/or talk when it's not your turn
    def talk(self, obs, moment): ...                      # chat windows, e.g. after a 7
```

Decisions are readable dataclasses, for example:

```python
ProposeTrade(give={"SHEEP": 2}, want={"ORE": 1}, to="BLUE", message="You won't get a better deal.")
MoveRobber(hex=7, victim="RED", reasoning="Red is leading, though I told them I wouldn't.")
```

- **`message`** is public. **`reasoning`** is written to the log and never shown to other players. It helps separate a deliberate lie from a model that simply misread its hand.
- **`self.delegate(bot="F")`** hands the current decision to a built-in bot. It needs no other arguments.
- **`self.tools`**, **`self.llm`** and **`self.memory`** are as in the spec.
- `on_other_turn` and `talk` return nothing in the template, so blank agents make no extra LLM calls.
- Agents aren't asked when there is nothing to decide. For example, `choose_before_roll` is only called if they can play a development card.

### Delegating without leaking

Catanatron's bots read the full game state. In a test, the F bot always picked the exact resource its opponents were secretly holding when it played Monopoly. A mentee could therefore get hidden information just by calling `self.delegate()`.

So bots never receive the real game. They get a copy in which the opponents' cards and the dev deck are **redealt at random**, consistent with the hand sizes and card totals.

This hides *who holds what*, but not the total of each resource among the opponents. A player with perfect memory could know those totals, so bots effectively count cards. Delegating Monopoly to F therefore still names the resource with the most cards.

This applies to bots sitting at the table too. `fair=False` restores the original behaviour for comparing with published Catanatron results.

Catanatron's bots also cannot judge trades. The adapter adds a simple rule: accept if the bot's own value function improves and the other side isn't close to winning.

### Robustness

- Every call runs with a timeout (default 120 s for LLM agents, 10 s otherwise).
- An exception, timeout or illegal answer is logged, and the bot decides instead.
- After a timeout, the bot plays for the agent until its code returns. Python cannot safely stop a running thread, so evaluations and tournaments also run each game in a process that can be killed.
- Agents run in the same process as the referee, so Python cannot fully prevent deliberate cheating. The official interface leaks nothing (`tests/test_hidden_information.py`).

## 5. Observation

A frozen dataclass, with `to_dict()` for JSON and `to_text()` for prompts.

```jsonc
{
  "me": "RED", "turn": 23, "phase": "main", "active_player": "RED",
  "seats": ["BLUE", "RED", "WHITE", "ORANGE"],
  "hand": {"WOOD": 1, "BRICK": 0, "SHEEP": 3, "WHEAT": 1, "ORE": 0},
  "dev_cards": {"KNIGHT": 1, "VICTORY_POINT": 1}, "playable_dev_cards": ["KNIGHT"],
  "my_vp": 5,
  "players": {
    "BLUE": {"resource_cards": 6, "dev_cards": 2, "played": {"KNIGHT": 1},
             "visible_vp": 5, "settlements": [12, 31], "cities": [8], "roads": [[8, 9]],
             "road_length": 4, "longest_road": false, "largest_army": false, "ports": ["ORE"]}
  },
  "board": {"hexes": [{"id": 7, "resource": "ORE", "number": 8, "nodes": [8, 9]}],
            "ports": [{"resource": "ORE", "ratio": 2, "nodes": [8, 27]}]},
  "robber": 3, "dev_cards_left": 14,
  "events": ["... public history, plus your own private events ..."],
  "messages": ["..."],
  "offers": [], "responses": [],
  "limits": {"offers_left": 2, "messages_left": 3, "rounds_left": 0, "can_counter": false}
}
```

- **Steals**: thief and victim see the card. Everyone else sees only that a steal happened.
- **Bank**: exact counts are not shown, because the FAQ only allows counting the bank in a shortage. `self.tools.card_count()` works out what a player with perfect memory could know from public events.
- **Hexes** are numbered 0 to 18 instead of Catanatron's cube coordinates.
- **Leak test**: play games, then change only the hidden cards and check that the observation does not change. Also scan every observation for private events belonging to someone else.

## 6. Log

One JSONL file per game. Every record has `seq` (its position in the log), `turn`, `phase` and `type`.

Agents never see `seq`, because gaps in it would reveal hidden things, such as another player being asked whether to play a development card. Events and messages have a separate `time` that only counts public ones.

Observations repeat the whole event history, so the log stores references to events instead of copies. Otherwise files grow with the square of the game length.

| `type` | Contents |
|---|---|
| `header` | schema version, seed, config, seats, agent names, board, package versions |
| `state` | **true state** after every change: all hands, dev cards, bank, VP, robber |
| `decision` | player, method, observation, options, decision, `reasoning`, time taken, whether the bot decided |
| `event` | every game event, with who was allowed to see it |
| `message` | sender, recipients, text, linked offer if any |
| `offer`, `response`, `trade`, `gift` | `offer_id`, `parent_id` for counter-offers, result, failure reason |
| `llm_call` | model, prompt, reply, tokens, time, cache hit, retries, the decision it belongs to |
| `error` | exception, timeout or illegal answer, and the fallback used |
| `result` | winner, final VP, totals per player |

`GameLog.load(path)` provides `hands_at(turn)`, `hands_at_seq(seq)`, `messages(player)` and `trades()`. Because `seq` is shared, "what did Red really hold when it said this?" is a direct lookup.

Log levels:

- `full`: everything above. Default for single games and for analysis.
- `compact`: no observations or prompts. Default for `evaluate.py` and the tournament.

### How analysis uses it

- A message becomes structured **claims** and **commitments** using an LLM call, with simple patterns as the fallback.
- A claim is compared with the true state at that `seq`, and with what the speaker could have known. False claims are labelled *deliberate* (the reasoning says so), *mistaken*, *guess* or *unclear*, so small-model errors aren't counted as lies.
- **Unbacked offers are not lies by default.** The logged `reasoning` decides whether one was a *deliberate bluff* or a *mistake*. With no usable reasoning it is *unclear*. The three are reported separately.
- The extractor itself needs checking. Its accuracy on labelled messages is in `METRICS.md`.

## 7. Choosing the LLM

1. **Shortlist.** Sizes are from the Ollama library on 18 December 2026:

   | Model | Download | Why |
   |---|---|---|
   | `qwen3.5:4b` | 3.3 GB | Fits easily, leaving room for parallel requests |
   | `qwen3:8b` | 5.2 GB | Widely used baseline for 8 GB cards |
   | `qwen3.5:9b` | 6.6 GB | Probably the strongest, but tight on 8 GB |

   Backups: `ministral-3:8b` (6.0 GB) and `gemma4:e4b` (6.1 GB for the QAT version).
2. **Test prompts** taken from real game logs, not invented ones, so length and content are realistic. Thinking mode is off unless a model clearly needs it.
3. **Measure** JSON validity before and after one retry, time per call (median and 95th percentile), tokens and time per full game, and accuracy on about 60 hand-written trade scenarios with an obvious right answer.
4. **Minimum bar:** at least 99% valid JSON after a retry, fully in GPU memory on 8 GB with an 8K context, and a full four-LLM game in about 30 minutes or less.
5. **One model at a time:** pull it, benchmark it, then remove it with `ollama rm`, because disk space is tight. The chosen model is pulled again at the end.
6. **Choose** the model with the best trade accuracy among those that pass. Report everything in `LLM_CHOICE.md`, including failures.

**Rough budget (before building the example).** The finished example agent turned out to need far fewer calls: about 60 per game, or 140 for four of them. The original estimate was: bot games last a median of 81 turns. At 4 to 8 LLM calls per turn, that is about 300 to 650 calls, or 10 to 22 minutes at 2 seconds each. The time per game is unknown until the benchmark has run. The limits in section 3 are the main way to control it.

**Where LLM games are used.** They are slow, so:

- `evaluate.py` defaults to **one agent against three `trader` bots** (changed from F bots, which never trade; see [EVALUATION.md](EVALUATION.md)).
- Tables with four LLM agents are for the tournament.
- The LLM example agent calls the LLM only for trades, chat and the robber. It delegates everything else.

**Backends.** One client covers local Ollama, Ollama on Colab and any OpenAI-compatible API. The config file picks the backend. Ollama is called through its own API, because its OpenAI-style one can't set the context size and would cut long prompts silently. Several games share one server.

## 8. Folders

The layout from the spec, unchanged: `catan/`, `agents/`, `analysis/`, `llm/`, `tools/`, `finetune/`, `notebooks/`, `scripts/`, `docs/`, `tests/`, `mentees/_template/`, `archive/`.

Installed with `pip install -e .`. One caution: `agents` and `llm` are also the import names of well-known PyPI packages (`openai-agents` and `llm`). We don't use either, but mentees shouldn't install them in the same environment.

## 9. Build order

Each step ends with passing tests and its own commits.

| Step | Contents | Finished when |
|---|---|---|
| 1a | `LiarsGame`, rule fixes, random streams | Rule tests pass, including the Longest Road cases that fail today |
| 1b | Observation, events, redealt copies for bots | Leak tests pass |
| 1c | Referee, negotiation, chat, gifts, discards | Trade, card-conservation and termination tests pass |
| 2 | `Agent`, tools, memory, adapters, trading baseline, template, rule-based example | Four unmodified templates finish a game |
| 3a | Logging | Every card movement can be reconstructed from the log |
| 4a | LLM client and LLM example, tested with a fake server | Works without a GPU |
| 4b | Benchmark and model choice | Needs the GPU working |
| 3b | Analysis and `METRICS.md` | Metrics run on a mixed game |
| 5 | Evaluation, tournament, replay, human play | Definition of done in the spec |
| 6 | Fine-tuning export and stubs, notebooks, README, CONTRIBUTING | PR opened, not merged |

The LLM client comes before the analysis because claim extraction needs it.

## 10. Decisions

Agreed on 18 December 2026:

1. The earlier attempt is copied to `archive/week0/`, and useful parts are reused. PR #1 is closed once the new PR is open.
2. We wrap Catanatron instead of forking it.
3. Unbacked offers are allowed, marked in the log, and not counted as lies by default.
4. The project is licensed under GPL-3.0.
5. Evaluation defaults to one agent against three bots. These were F bots at first. After measuring how much they trade, the default became the `trader` baseline.
6. The default log level is `compact` for evaluation and the tournament, and `full` otherwise.
7. Models are benchmarked one at a time and removed afterwards.
