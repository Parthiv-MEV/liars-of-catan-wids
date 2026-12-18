# Game logs

A log is a JSONL file: one JSON record per line, in the order things happened. It holds the **true hidden state** of the game, so it is for you, not for your agent.

```bash
python -m tools.play mentees/asha/agent.py trader trader trader --seed 3   # writes logs/<...>.jsonl
```

```python
from catan.log import GameLog

log = GameLog.load("logs/game.jsonl")
log.hands_at_turn(12)["RED"]                    # what Red really held at the end of turn 12
for m in log.messages(sender="RED"):
    print(m["turn"], m["text"], log.hands_at(m["seq"])["RED"], m["reasoning"])
log.offers()                                    # every offer, by id, with its outcome
log.decisions("RED", "choose_robber")           # what Red decided, and why
```

## Records

Every record has `type`, `seq` (its position in the log), `turn` and `phase`. `seq` is the key to everything: `log.hands_at(record["seq"])` is the truth at that moment.

| `type` | Contents |
|---|---|
| `header` | `seed`, `seats`, `names`, `llm_players`, `config`, `board`, `versions`, `level`, `info` |
| `state` | After every change: `players` (each with `hand`, `dev_cards`, `vp`, `visible_vp`), `bank`, `dev_cards_left` |
| `event` | `event` (the kind, see [OBSERVATION.md](OBSERVATION.md)), `player`, `data`, and `visible_to` (null if everyone saw it) |
| `message` | `sender`, `text`, `to`, `private`, `offer_id` if it was said about an offer, `claims` and `promises` if the sender listed them (else null; see `catan/claims.py`), and the sender's `reasoning` |
| `offer` | `offer` (`id`, `proposer`, `to`, `give`, `want`, `parent_id`, `round`), `unbacked` (the proposer didn't hold the cards), `reasoning` |
| `decision` | `player`, `method`, `options`, `observation`, `decision` (with `message` and `reasoning`), `bot` (which bot decided, or null), `fallback` (true if the agent's own answer was unusable), `seconds` |
| `llm_call` | `player`, `method`, `decision_seq` (the decision it was for), `model`, `messages`, `reply`, tokens, time, cache hit, retries |
| `error` | `player`, `method`, `kind` (`exception`, `timeout`, `illegal`, or `dropped` for a message over the limit, or a listed claim or promise that isn't valid), `problem`, `answer` |
| `result` | `winner`, `turns`, `victory_points`, `trades`, `errors` |

- When an agent has nothing to say or propose on another player's turn, nothing is logged.
- To save space, `observation` leaves out the history and the board. `log.observation(decision)` puts them back.

## Levels

- **`full`** keeps everything. Default for single games. About 1 MB per game without LLM prompts.
- **`compact`** leaves out observations, options and LLM prompts. Default for evaluations and tournaments. About 0.35 MB, or under 0.1 MB when compressed (`.jsonl.gz`).

Lies, promises and trades can be analysed at both levels.
