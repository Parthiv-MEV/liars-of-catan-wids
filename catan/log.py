"""Writing a game to a file, and reading it back.

A log is a JSONL file: one record per line, in the order things happened. It contains
hidden information, so it must never reach an agent during a game. docs/LOGS.md describes
the records.

    log = GameLog.load("logs/game.jsonl")
    log.hands_at_turn(12)["RED"]        # what Red really held at the end of turn 12
    log.hands_at(message["seq"])        # what everyone held when something was said
"""

from __future__ import annotations

import gzip
import json
from bisect import bisect_right
from datetime import datetime, timezone
from functools import cached_property
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from catan.referee import Listener
from catan.types import plain

SCHEMA_VERSION = 1
LEVELS = ("full", "compact")

#: Parts of an observation that the log already has elsewhere.
_REPEATED = ("events", "messages", "board", "seats", "vps_to_win")


def _open(path: Path, mode: str):
    return gzip.open(path, mode + "t", encoding="utf-8") if path.suffix == ".gz" else open(path, mode, encoding="utf-8")


def _version(package: str) -> str:
    """The installed version of a package, or "unknown" if it isn't installed, e.g. when
    the code runs from a copied folder."""
    try:
        return version(package)
    except PackageNotFoundError:
        return "unknown"


class LogWriter(Listener):
    """Writes every record of a game to a file.

    Args:
        path: ends in ``.jsonl``, or ``.jsonl.gz`` to compress it.
        level: ``"full"`` keeps everything. ``"compact"`` leaves out observations, options
            and LLM prompts, which are most of the file.
        info: anything else worth keeping, stored in the header.
    """

    def __init__(self, path: str | Path, level: str = "full", info: dict | None = None):
        if level not in LEVELS:
            raise ValueError(f"the log level must be one of {', '.join(LEVELS)}")
        self.path = Path(path)
        self.level = level
        self.info = info or {}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._file = _open(self.path, "w")

    def record(self, type: str, data: dict) -> None:
        if type == "decision":
            data = self._shorten(data)
        data = plain(data)
        if type == "header":
            data |= {
                "schema": SCHEMA_VERSION,
                "level": self.level,
                "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "versions": {name: _version(name) for name in ("catanatron", "liars-of-catan")},
                "info": self.info,
            }
        elif type == "event":
            data["event"] = data.pop("type")  # "type" says what kind of record this is
        elif type == "llm_call" and self.level == "compact":
            data.pop("messages", None)
        self._file.write(json.dumps({"type": type, **data}, separators=(",", ":"), default=str) + "\n")
        if data.get("event") == "turn_end":
            self._file.flush()  # so that the log can be read during the game

    def _shorten(self, decision: dict) -> dict:
        """Leave out what the log already has, or what this level doesn't keep."""
        decision = dict(decision)
        obs, options = decision.pop("observation"), decision.pop("options")
        if self.level == "full":
            decision["options"] = options
            decision["observation"] = {f: getattr(obs, f) for f in obs.__dataclass_fields__ if f not in _REPEATED}
            decision["events_seen"], decision["messages_seen"] = len(obs.events), len(obs.messages)
        return decision

    def close(self) -> None:
        self._file.close()


class GameLog:
    """A finished game, read from a log.

    Attributes:
        records: every record, in order. ``records[i]["seq"]`` only ever goes up.
        header: seed, seats, names, config and board.
    """

    def __init__(self, records: list[dict]):
        if not records or records[0]["type"] != "header":
            raise ValueError("this is not a game log: the first record should be a header")
        self.records = records
        self.header = records[0]

    @classmethod
    def load(cls, path: str | Path) -> "GameLog":
        """Read a ``.jsonl`` or ``.jsonl.gz`` file. A half-written last line is ignored."""
        records = []
        with _open(Path(path), "r") as file:
            for number, line in enumerate(file, 1):
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    if line.endswith("\n"):
                        raise ValueError(f"{path}, line {number} is not valid JSON") from None
        return cls(records)

    # ----- Looking things up -----

    def of(self, *types: str) -> list[dict]:
        """All records of some types: ``header``, ``state``, ``decision``, ``event``, ``message``,
        ``offer``, ``llm_call``, ``error`` or ``result``."""
        return [r for r in self.records if r["type"] in types]

    @property
    def seats(self) -> list[str]:
        return self.header["seats"]

    @property
    def names(self) -> dict[str, str]:
        """Color to agent name."""
        return self.header["names"]

    @cached_property
    def result(self) -> dict | None:
        """The final result, or None if the game was interrupted."""
        return next(iter(self.of("result")), None)

    @cached_property
    def states(self) -> list[dict]:
        return self.of("state")

    @cached_property
    def _state_seqs(self) -> list[int]:
        return [s["seq"] for s in self.states]

    def state_at(self, seq: int) -> dict:
        """The true state of the game at a moment: ``players``, ``bank`` and ``dev_cards_left``."""
        return self.states[max(0, bisect_right(self._state_seqs, seq) - 1)]

    def hands_at(self, seq: int) -> dict[str, dict[str, int]]:
        """Everyone's real resource cards at a moment."""
        return {color: p["hand"] for color, p in self.state_at(seq)["players"].items()}

    def hands_at_turn(self, turn: int) -> dict[str, dict[str, int]]:
        """Everyone's real resource cards at the end of a turn. Turn 0 is the setup."""
        last = max((s["seq"] for s in self.states if s["turn"] <= turn), default=0)
        return self.hands_at(last)

    def events(self, *types: str, player: str | None = None) -> list[dict]:
        """Game events, such as ``"trade"`` or ``"robber"``. See docs/OBSERVATION.md."""
        return [
            r
            for r in self.of("event")
            if (not types or r["event"] in types) and (player is None or r["player"] == player)
        ]

    def messages(self, sender: str | None = None) -> list[dict]:
        return [m for m in self.of("message") if sender is None or m["sender"] == sender]

    def decisions(self, player: str | None = None, method: str | None = None) -> list[dict]:
        return [
            d
            for d in self.of("decision")
            if (player is None or d["player"] == player) and (method is None or d["method"] == method)
        ]

    def offers(self) -> dict[int, dict]:
        """Every offer by its id, with ``unbacked``, ``reasoning`` and how it ended (``outcome``).

        ``outcome`` is ``"trade"``, ``"gift"``, ``"trade_failed"``, ``"rejected"``,
        ``"withdrawn"``, or None if another offer took its place.
        """
        offers = {r["offer"]["id"]: {**r, "outcome": None} for r in self.of("offer")}
        for e in self.events("trade", "gift", "trade_failed", "offer_closed"):
            offers[e["data"]["offer_id"]]["outcome"] = e["data"].get("outcome", e["event"])
        return offers

    def observation(self, decision: dict) -> dict:
        """The complete observation behind a decision, as ``Observation.to_dict()`` gave it.

        Only for logs written at the ``full`` level.
        """
        if "observation" not in decision:
            raise ValueError("this log was written at the 'compact' level, without observations")
        me = decision["player"]
        before = [r for r in self.records if r["seq"] < decision["seq"]]
        events = [
            {"type": r["event"], **{name: r[name] for name in ("time", "turn", "player", "data", "visible_to")}}
            for r in before
            if r["type"] == "event" and (r["visible_to"] is None or me in r["visible_to"])
        ][: decision["events_seen"]]
        fields = ("time", "turn", "sender", "text", "to", "private", "offer_id")
        messages = [
            {name: r[name] for name in fields} | {k: r.get(k) for k in ("claims", "promises")}
            for r in before
            if r["type"] == "message" and (not r["private"] or me in (r["sender"], r["to"]))
        ][: decision["messages_seen"]]
        return decision["observation"] | {
            "events": events,
            "messages": messages,
            "board": self.header["board"],
            "seats": self.seats,
            "vps_to_win": self.header["config"]["vps_to_win"],
        }
