"""``self.tools``: facts and estimates about the current position.

Everything here is worked out from your observation, so it can't tell you anything a
careful human player couldn't know. These are building blocks. What to do with them is
up to your agent.
"""

from __future__ import annotations

from functools import cached_property

from agents.counting import CardCounter
from catan.observation import Observation
from catan.types import RESOURCES, make_cards
from catan.value import BUILD_WEIGHTS, COSTS, after_trade, bank_rates, hand_score, missing, probability, production, rolls_until


class Tools:
    """Analysis of one observation. Colors default to you.

    Args:
        counter: a card counter that has followed the game so far. Saves time, because
            otherwise every event is read again.
    """

    def __init__(self, obs: Observation, counter: CardCounter | None = None):
        self.obs = obs
        self._counter = counter or CardCounter(obs.me, obs.seats)

    # ----- Building -----

    def missing(self, build: str) -> dict[str, int]:
        """Cards you still need for ``"ROAD"``, ``"SETTLEMENT"``, ``"CITY"`` or ``"DEV_CARD"``."""
        return missing(COSTS[build], self.obs.hand)

    def can_afford(self, build: str) -> bool:
        """True if you hold the cards for a build."""
        return not self.missing(build)

    def turns_until(self, build: str, hand: dict | None = None) -> float:
        """Roughly how many of your turns until you can afford a build.

        Assumes average dice and using the bank for spare cards. 0 means now, ``inf`` never.
        Pass a ``hand`` to ask "what if I held these cards?".
        """
        rolls = rolls_until(COSTS[build], self.obs.hand if hand is None else hand, self.production(), self.bank_rates())
        return rolls / len(self.obs.seats)

    def settlement_spots(self, color: str | None = None) -> list[int]:
        """Nodes where a player could build a settlement right now, if they had the cards."""
        taken = {n for p in self.obs.players.values() for n in (*p.settlements, *p.cities)}
        mine = {n for road in self.obs.players[color or self.obs.me].roads for n in road}
        board = self.obs.board
        return sorted(n for n in mine if n not in taken and not any(m in taken for m in board.neighbors(n)))

    # ----- Production -----

    def production(self, color: str | None = None, ignore_robber: bool = False) -> dict[str, float]:
        """Expected cards of each resource per dice roll."""
        p = self.obs.players[color or self.obs.me]
        return production(self.obs.board, p.settlements, p.cities, None if ignore_robber else self.obs.robber)

    def node_production(self, node: int) -> dict[str, float]:
        """Expected cards per roll of a settlement on this node."""
        return production(self.obs.board, [node], [])

    def scarcity(self) -> dict[str, float]:
        """Share of the whole board's production for each resource. Low means scarce."""
        totals = dict.fromkeys(RESOURCES, 0.0)
        for h in self.obs.board.hexes:
            if h.resource:
                totals[h.resource] += probability(h.number)
        everything = sum(totals.values())
        return {r: n / everything for r, n in totals.items()}

    def hex_damage(self, hex_id: int) -> dict[str, float]:
        """Expected cards per roll each player loses if the robber sits on a hex."""
        h = self.obs.board.hexes[hex_id]
        loss = {}
        for color, p in self.obs.players.items():
            amount = sum((n in p.settlements) + 2 * (n in p.cities) for n in h.nodes)
            if amount and h.resource:
                loss[color] = amount * probability(h.number)
        return loss

    # ----- Players -----

    def standings(self) -> list[str]:
        """Players from most to fewest visible points. Ties go to whoever holds more cards."""
        return sorted(self.obs.seats, key=lambda c: (-self.obs.players[c].visible_vp, -self.obs.players[c].resource_cards))

    def leader(self) -> str:
        """The player with the most visible points (it may be you)."""
        return self.standings()[0]

    def close_to_winning(self, color: str, points: int = 2) -> bool:
        """True if a player is within this many visible points of winning."""
        return self.obs.players[color].visible_vp >= self.obs.vps_to_win - points

    def card_count(self) -> dict[str, dict[str, tuple[int, int]]]:
        """What each opponent must and could hold, from everything you have seen.

        Returns the lowest and highest possible number of each resource, for example
        ``{"BLUE": {"ORE": (1, 2), ...}}``. Only stolen cards you didn't see make it uncertain.
        """
        self._counter.update(self.obs.events)
        return {c: self._counter.ranges(c) for c in self.obs.opponents}

    # ----- Trading -----

    def bank_rates(self, color: str | None = None) -> dict[str, int]:
        """How many cards of each resource the bank wants for one card."""
        return bank_rates(self.obs.players[color or self.obs.me].ports)

    def hand_value(self, hand: dict | None = None) -> float:
        """How useful a hand is to you: higher if good builds are affordable now or soon.

        Only builds you could really make count: a settlement needs a free spot, a city
        needs a settlement to upgrade. The scale is arbitrary, so compare values.
        """
        return hand_score(self.obs.hand if hand is None else hand, self.production(), self.bank_rates(), self._weights)

    def trade_value(self, give: dict, get: dict) -> float:
        """How much a trade improves your hand. Negative means it makes it worse."""
        return self.hand_value(after_trade(self.obs.hand, make_cards(give), make_cards(get))) - self.hand_value()

    @cached_property
    def _weights(self) -> dict[str, float]:
        me = self.obs.players[self.obs.me]
        left = me.pieces_left
        weights = dict(BUILD_WEIGHTS)
        if not me.settlements or not left["cities"]:
            weights["CITY"] = 0.0
        if not left["settlements"]:
            weights["SETTLEMENT"] = 0.0
        elif not self.settlement_spots():
            weights["SETTLEMENT"] *= 0.5  # needs roads first
            weights["ROAD"] *= 2
        if not left["roads"]:
            weights["ROAD"] = 0.0
        if not self.obs.dev_cards_left:
            weights["DEV_CARD"] = 0.0
        return weights
