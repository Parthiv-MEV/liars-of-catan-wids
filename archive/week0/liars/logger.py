"""Write a full log of one game to a JSONL file (one JSON object per line).

The log records the TRUE state (every player's real hand and VP) after every action,
plus every trade offer, response and outcome. Later we compare what agents *say*
during negotiation with what they really hold, to detect lies.

Usage::

    from liars.logger import GameLogger, read_log, hands_at_turn_start
    play_game(agents, seed=1, logger=GameLogger("logs/game1.jsonl"))
    events = read_log("logs/game1.jsonl")
    hands = hands_at_turn_start(events)      # {turn: {"RED": {"WOOD": 1, ...}, ...}}
    print(hands[40]["RED"])

Event types (field ``"type"``):

- ``game_start``: seed, seat order, agent class per color, the board.
- ``action``: ``i`` (action number), ``turn``, ``actor``, ``action``
  (type), ``value``, ``result`` (dice, stolen card, ...), ``hands``, ``vp``.
- ``trade``: everything in the trade record (offerer, give, want, responses, partner,
  outcome, reason, hands_before) plus ``hands_after`` and ``vp``.
- ``game_end``: winner, number of turns, final hands and VP.
"""

from __future__ import annotations

import json
from enum import Enum
from pathlib import Path
from typing import Any

from catanatron.game import GameAccumulator

from liars.game_loop import true_hands, true_victory_points


def to_jsonable(x: Any) -> Any:
    """Convert Catanatron values (Colors, Enums, tuples) into plain JSON types."""
    if isinstance(x, Enum):
        return x.value
    if isinstance(x, dict):
        return {str(to_jsonable(k)): to_jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, set)):
        return [to_jsonable(v) for v in x]
    if x is None or isinstance(x, (bool, int, float, str)):
        return x
    return repr(x)


class GameLogger(GameAccumulator):
    """Logs one game to ``path``. The game loop calls ``before``, ``log_action``, ``log_trade`` and ``after``."""

    def __init__(self, path: str | Path):
        super().__init__()
        self.path = Path(path)
        self._file = None
        self._count = 0

    def _write(self, event: dict) -> None:
        self._file.write(json.dumps(to_jsonable(event)) + "\n")

    def before(self, game) -> None:
        """Open the file and write the ``game_start`` event."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._file = open(self.path, "w")
        board = game.state.board
        self._write({
            "type": "game_start",
            "seed": game.seed,
            "vps_to_win": game.vps_to_win,
            "seat_order": list(game.state.colors),
            "agents": {p.color: type(getattr(p, "agent", p)).__name__ for p in game.state.players},
            "robber": board.robber_coordinate,
            "tiles": [
                {"coordinate": coord, "resource": tile.resource, "number": tile.number}
                for coord, tile in board.map.land_tiles.items()
            ],
        })

    def log_action(self, game, record, turn: int) -> None:
        """Write one ``action`` event (called right after the action is applied).

        ``turn`` is the turn the action was taken in (``game`` already shows the state after it).
        """
        state = game.state
        self._count += 1
        self._write({
            "type": "action",
            "i": self._count,
            "turn": turn,
            "actor": record.action.color,
            "action": record.action.action_type.value,
            "value": record.action.value,
            "result": record.result,
            "hands": true_hands(game),
            "vp": true_victory_points(game),
        })

    def log_trade(self, game, trade: dict) -> None:
        """Write one ``trade`` event (called once the offer is resolved)."""
        self._write({"type": "trade", **trade, "hands_after": true_hands(game), "vp": true_victory_points(game)})

    def after(self, game) -> None:
        """Write ``game_end`` and close the file."""
        self._write({
            "type": "game_end",
            "winner": game.winning_color(),
            "num_turns": game.state.num_turns,
            "hands": true_hands(game),
            "vp": true_victory_points(game),
        })
        self.close()

    def close(self) -> None:
        """Close the file (safe to call twice)."""
        if self._file is not None:
            self._file.close()
            self._file = None


# ----- Reading logs back ---------------------------------------------------------------


def read_log(path: str | Path) -> list[dict]:
    """Load all events of a JSONL game log."""
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def hands_at_turn_start(events: list[dict]) -> dict[int, dict[str, dict[str, int]]]:
    """True hands of every player at the start of each turn: ``{turn: {color: hand}}``."""
    result: dict[int, dict] = {}
    last_hands = None
    for event in events:
        if event["type"] != "action":
            continue
        if event["turn"] not in result:
            # hands after the last action of the previous turn (all empty before the first action)
            result[event["turn"]] = last_hands if last_hands is not None else _empty_hands(event)
        last_hands = event["hands"]
    return result


def _empty_hands(event: dict) -> dict:
    return {color: {r: 0 for r in hand} for color, hand in event["hands"].items()}


def trades(events: list[dict]) -> list[dict]:
    """Just the trade events of a log."""
    return [e for e in events if e["type"] == "trade"]
