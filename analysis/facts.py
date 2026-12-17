"""What really happened in a game, in a form that is easy to check statements against."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

from agents.counting import CardCounter
from catan.board import BoardLayout, Hex, Port
from catan.log import GameLog
from catan.types import Event, freeze
from catan.value import bank_rates, production


@dataclass(frozen=True)
class Transfer:
    """Cards that changed hands in a trade or gift. ``gave`` has one entry per side."""

    seq: int
    turn: int
    offer_id: int
    gave: dict

    @property
    def is_gift(self) -> bool:
        return len([c for c in self.gave.values() if c]) < 2

    def between(self, a: str, b: str) -> bool:
        return a in self.gave and b in self.gave


@dataclass(frozen=True)
class RobberMove:
    """``victim`` is the player who was chosen to be robbed, or None."""

    seq: int
    turn: int
    player: str
    hex: int
    victim: str | None


class Facts:
    """Looks things up in one game log."""

    def __init__(self, log: GameLog):
        self.log = log
        self.seats = log.seats
        self.last_turn = max((r["turn"] for r in log.records), default=0)
        self.offers = log.offers()

    @cached_property
    def transfers(self) -> list[Transfer]:
        found = []
        for e in self.log.events("trade", "gift"):
            d = e["data"]
            gave = d["gave"] if e["event"] == "trade" else {d["from"]: d["cards"], d["to"]: {}}
            found.append(Transfer(e["seq"], e["turn"], d["offer_id"], gave))
        return found

    @cached_property
    def robber_moves(self) -> list[RobberMove]:
        return [
            RobberMove(e["seq"], e["turn"], e["player"], e["data"]["hex"], e["data"]["victim"])
            for e in self.log.events("robber")
        ]

    def player(self, color: str, seq: int) -> dict:
        """A player's true ``hand``, ``dev_cards``, ``vp`` and ``visible_vp`` at a moment."""
        return self.log.state_at(seq)["players"][color]

    def leaders(self, seq: int) -> list[str]:
        """Everyone with the most visible points at a moment."""
        points = {c: self.player(c, seq)["visible_vp"] for c in self.seats}
        return [c for c, n in points.items() if n == max(points.values())]

    def active_player(self, turn: int) -> str | None:
        return self._active.get(turn)

    @cached_property
    def _active(self) -> dict[int, str]:
        return {e["turn"]: e["player"] for e in self.log.events("turn_start")}

    def possible_hand(self, viewer: str, about: str, seq: int) -> dict[str, tuple[int, int]]:
        """What ``viewer`` could know about a hand: lowest and highest count of each resource."""
        counter = CardCounter(viewer, tuple(self.seats))
        for e in self.log.of("event"):
            if e["seq"] >= seq:
                break
            if e["visible_to"] is None or viewer in e["visible_to"]:
                counter._apply(Event(e["time"], e["turn"], e["event"], e["player"], e["data"]))
        return counter.ranges(about)

    # ----- The board -----

    @cached_property
    def layout(self) -> BoardLayout:
        board = self.log.header["board"]
        hexes = tuple(Hex(h["id"], h["resource"], h["number"], tuple(h["nodes"])) for h in board["hexes"])
        ports = tuple(Port(p["resource"], p["ratio"], tuple(p["nodes"])) for p in board["ports"])
        at = {}
        for h in hexes:
            for node in h.nodes:
                at.setdefault(node, []).append(h)
        return BoardLayout(hexes, ports, freeze(at))

    def buildings(self, color: str, seq: int) -> tuple[set[int], set[int]]:
        """A player's settlements and cities at a moment."""
        settlements, cities = set(), set()
        for e in self.log.events("build_settlement", "build_city", player=color):
            if e["seq"] > seq:
                break
            node = e["data"]["node"]
            if e["event"] == "build_city":
                settlements.discard(node)
                cities.add(node)
            else:
                settlements.add(node)
        return settlements, cities

    def income(self, color: str, seq: int) -> dict[str, float]:
        """Expected cards per roll at a moment, without counting the robber."""
        return production(self.layout, *self.buildings(color, seq))

    def rates(self, color: str, seq: int) -> dict[str, int]:
        """What a player pays the bank at a moment."""
        settlements, cities = self.buildings(color, seq)
        mine = settlements | cities
        return bank_rates({p.resource for p in self.layout.ports if mine & set(p.nodes)})
