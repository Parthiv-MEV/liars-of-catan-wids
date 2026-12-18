# Week 4: opponent modelling and memory

**This week:** your agent pays attention to the other players. It estimates what cards they hold, remembers who kept their word, and only spends model calls when something worth reacting to has happened.

## What you'll learn

- **Opponent modelling** means guessing what you can't see. Most cards in Catan are public: everyone sees what a roll produces and what is built. Only stolen cards are hidden. `self.tools.card_count()` does the counting: `{"BLUE": {"ORE": (1, 2), ...}}` means Blue holds 1 or 2 ore. So when Blue says "I have no ore", you can often tell that it's a lie.
- **Memory.** `self.memory` is a dict that lasts for the whole game. Methods such as `on_message` and `on_event` are called for everything that is said and happens, so you can take notes there and use them later.
- **Trust** is a note about the past: who promised not to rob you, and then did? `on_message` tells you about promises (`message.promises` if they listed them, otherwise you read `message.text`), and an `on_event` with `event.type == "robber"` tells you who robbed whom (`event.data["victim"]`).
- **Reacting cheaply.** `on_other_turn` is called up to 8 times in every opponent's turn. `self.tools.worth_reacting()` says whether something new concerns you: an offer you could step into, a message to you, a 7, a new city. Only then ask the model.

## Tasks

1. **Keep last week's agent:** `cp mentees/asha/agent.py mentees/asha/week3.py`.
2. **Use the card count.** Don't offer a trade to someone who can't pay. In prompts, say what each opponent holds, e.g. `BLUE holds 1-2 ORE, 0 WHEAT`. Check claims against it: if someone claims something the count rules out, tell the model.
3. **Keep notes on trust.** In `on_game_start`, set up `self.memory["promises"] = []` and `self.memory["broken"] = {}`. In `on_message`, note promises made to you. In `on_event`, mark them broken when someone robs you, or doesn't trade, against their word. Write one line per player for the prompt, e.g. `WHITE broke 2 promises to you`.
4. **Use the notes.** Refuse deals that come with a promise from someone who broke one before. Prefer partners who kept their word.
5. **React in `on_other_turn`**, only when `self.tools.worth_reacting()` is true: step into an offer that failed, answer a message to you, or warn the table about the leader.
6. **Make it switchable:** `USE_MEMORY = True` in your class, and a file `no_memory.py` that sets it to False (like `no_tools.py` last week).
7. **Run the A/B test against opponents who make promises.** `trader` bots never talk, so against them memory changes nothing. Use the red team's `promise_breaker`, which promises not to rob you and then robs you first:

   ```bash
   python -m tools.compare mentees/asha/agent.py mentees/asha/no_memory.py --opponents promise_breaker bully trader
   ```

   About 2 hours. Start it early.

## What to hand in

A pull request with `agent.py`, `no_memory.py`, `week3.py`, and the *Week 4* section of `REPORT.md`:

- what your agent tracks, and an example of the lines it adds to a prompt;
- the `tools.compare` table, memory against no memory, and what you conclude;
- a moment from a replay where the memory changed a decision (turn number).

**Due Sunday, 11:59 PM IST.**

## How it's evaluated

```bash
python -m tools.compare mentees/asha/agent.py mentees/asha/no_memory.py --opponents promise_breaker bully trader
python -m tools.evaluate mentees/asha/agent.py
```

- **The experiment** is fair, and you read it correctly. "Can't tell" is a fine result if you explain it.
- **Errors 0**, and calls per game no higher than last week. `worth_reacting` should keep them down.
- The memory really is used: the replay moment shows it.

## Useful

- `agents/tools.py`: `card_count` and `worth_reacting`, with comments on what they count.
- `agents/counting.py`: how the card counting works, if you're curious.
- [docs/OBSERVATION.md](../../docs/OBSERVATION.md): every event type and what its `data` holds.
- `agents/redteam.py`: the manipulative opponents, short and readable.

## Stretch

- Keep notes between games: add `def __init__(self, name=None): super().__init__(name, memory_file="mentees/asha/memory.json")` to your class. Careful: in an evaluation every game runs in its own process, so notes from games running at the same time can overwrite each other. Use `--jobs 1`.
- Model each opponent's strategy (do they always accept? ask too much?) and tell the model.
- Detect lies: compare each claim with `card_count()`, and count each player's caught lies.
