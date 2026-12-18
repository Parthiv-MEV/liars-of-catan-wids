"""Card counting: what opponents must and could hold, judging by public events."""

from __future__ import annotations

from catan.types import RESOURCES
from catan.value import COSTS


class CardCounter:
    """Follows one player's events and keeps a lowest and highest count for every card.

    The counts are exact until a card is stolen between two other players. Then they are a
    range, which narrows again as cards are spent.
    """

    def __init__(self, me: str, seats: tuple[str, ...]):
        self.me = me
        self.low = {c: dict.fromkeys(RESOURCES, 0) for c in seats}
        self.high = {c: dict.fromkeys(RESOURCES, 0) for c in seats}
        self.size = dict.fromkeys(seats, 0)
        self._read = 0
        self._free_roads = 0

    def update(self, events) -> None:
        """Read the events that are new since the last call."""
        for event in events[self._read :]:
            self._apply(event)
        self._read = len(events)

    def ranges(self, color: str) -> dict[str, tuple[int, int]]:
        """Lowest and highest possible count of each resource."""
        return {r: (self.low[color][r], self.high[color][r]) for r in RESOURCES}

    def _change(self, color: str, cards, sign: int) -> None:
        low, high = self.low[color], self.high[color]
        for r, n in cards.items():
            low[r] = max(0, low[r] + sign * n)
            high[r] = max(0, high[r] + sign * n)
            self.size[color] += sign * n
        self._tighten(color)

    def _tighten(self, color: str) -> None:
        """Use the hand size, which is public, to narrow the ranges."""
        low, high, size = self.low[color], self.high[color], self.size[color]
        for r in RESOURCES:
            high[r] = min(high[r], size - sum(low.values()) + low[r])
            low[r] = max(low[r], size - sum(high.values()) + high[r])

    def _apply(self, e) -> None:
        who, d = e.player, e.data
        free, kind = self._free_roads, e.type
        if kind not in ("build_road", "longest_road"):
            self._free_roads = 0
        if kind == "production":
            for color, cards in d["gains"].items():
                self._change(color, cards, +1)
        elif kind == "discard":
            if "cards" in d:
                self._change(who, d["cards"], -1)
            elif who != self.me:
                self.size[who] -= d["count"]
                self.low[who] = {r: max(0, n - d["count"]) for r, n in self.low[who].items()}
                self._tighten(who)
        elif kind == "discard_cards":
            self._change(who, d["cards"], -1)
        elif kind == "build_road":
            if free:
                self._free_roads -= 1
            elif e.turn > 0:
                self._change(who, COSTS["ROAD"], -1)
        elif kind == "build_settlement" and e.turn > 0:
            self._change(who, COSTS["SETTLEMENT"], -1)
        elif kind == "build_city":
            self._change(who, COSTS["CITY"], -1)
        elif kind == "buy_dev_card":
            self._change(who, COSTS["DEV_CARD"], -1)
        elif kind == "play_dev_card":
            if d["card"] == "ROAD_BUILDING":
                self._free_roads = 2
            elif d["card"] == "YEAR_OF_PLENTY":
                for r in d["resources"]:
                    self._change(who, {r: 1}, +1)
            elif d["card"] == "MONOPOLY":
                r = d["resource"]
                for color, n in d["taken"].items():
                    self.size[color] -= n
                    self.low[color][r] = self.high[color][r] = 0
                    self._tighten(color)
                self._change(who, {r: sum(d["taken"].values())}, +1)
        elif kind == "bank_trade":
            self._change(who, {d["give"]: d["rate"]}, -1)
            self._change(who, {d["want"]: 1}, +1)
        elif kind == "trade":
            (a, a_gave), (b, b_gave) = d["gave"].items()
            self._change(a, a_gave, -1)
            self._change(b, b_gave, -1)
            self._change(a, b_gave, +1)
            self._change(b, a_gave, +1)
        elif kind == "gift":
            self._change(d["from"], d["cards"], -1)
            self._change(d["to"], d["cards"], +1)
        elif kind == "steal" and d["stolen"] and self.me not in (who, d["victim"]):
            victim = d["victim"]
            for r in RESOURCES:
                if self.high[victim][r]:
                    self.high[who][r] += 1
                self.low[victim][r] = max(0, self.low[victim][r] - 1)
            self.size[victim] -= 1
            self.size[who] += 1
            self._tighten(victim)
            self._tighten(who)
        elif kind == "steal_card":
            self._change(d["victim"], {d["resource"]: 1}, -1)
            self._change(who, {d["resource"]: 1}, +1)
