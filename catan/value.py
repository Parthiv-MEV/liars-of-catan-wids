"""Simple math about cards and production. Shared by the agent tools and the analysis."""

from __future__ import annotations

import math
from collections.abc import Mapping

from catan.board import BoardLayout
from catan.types import RESOURCES

COSTS = {
    "ROAD": {"WOOD": 1, "BRICK": 1},
    "SETTLEMENT": {"WOOD": 1, "BRICK": 1, "SHEEP": 1, "WHEAT": 1},
    "CITY": {"WHEAT": 2, "ORE": 3},
    "DEV_CARD": {"SHEEP": 1, "WHEAT": 1, "ORE": 1},
}

#: How much each build is worth in :func:`hand_score`. Rough values: a city or settlement
#: is a point plus production; a development card is worth about half of that.
BUILD_WEIGHTS = {"CITY": 1.0, "SETTLEMENT": 1.0, "DEV_CARD": 0.5, "ROAD": 0.2}

LONG = 200.0  # rolls; treated as "never"


def probability(number: int | None) -> float:
    """Chance of rolling a number with two dice. 0 for the desert."""
    return (6 - abs(7 - number)) / 36 if number else 0.0


def production(layout: BoardLayout, settlements, cities, robber: int | None = None) -> dict[str, float]:
    """Expected cards of each resource per dice roll (by anyone).

    Args:
        robber: the blocked hex, or None to ignore the robber.
    """
    total = dict.fromkeys(RESOURCES, 0.0)
    for nodes, amount in ((settlements, 1), (cities, 2)):
        for node in nodes:
            for h in layout.hexes_at(node):
                if h.resource and h.id != robber:
                    total[h.resource] += amount * probability(h.number)
    return total


def bank_rates(ports) -> dict[str, int]:
    """How many cards of each resource the bank wants for one other card."""
    base = 3 if "ANY" in ports else 4
    return {r: 2 if r in ports else base for r in RESOURCES}


def missing(cost: Mapping, hand: Mapping) -> dict[str, int]:
    """Cards still needed to pay a cost."""
    return {r: n - hand.get(r, 0) for r, n in cost.items() if n > hand.get(r, 0)}


def rolls_until(cost: Mapping, hand: Mapping, income: Mapping, rates: Mapping | None = None) -> float:
    """Roughly how many dice rolls until a hand can pay a cost.

    Assumes average production, and that spare cards are traded with the bank. Ignores the
    robber, discards and other players. 0 means now; infinity means never.
    """
    rates = rates or dict.fromkeys(RESOURCES, 4)
    if not missing(cost, hand):
        return 0.0
    spare_trades = sum(max(0, hand.get(r, 0) - cost.get(r, 0)) // rates[r] for r in RESOURCES)
    if spare_trades >= sum(missing(cost, hand).values()):
        return 0.0

    def enough(rolls: float) -> bool:
        short = spare = 0.0
        for r in RESOURCES:
            left = hand.get(r, 0) + income.get(r, 0.0) * rolls - cost.get(r, 0)
            if left < 0:
                short -= left
            else:
                spare += left / rates[r]
        return spare >= short - 1e-9

    if not enough(LONG):
        return math.inf
    low, high = 0.0, LONG
    while high - low > 0.05:
        middle = (low + high) / 2
        low, high = (low, middle) if enough(middle) else (middle, high)
    return high


def hand_score(hand: Mapping, income: Mapping, rates: Mapping | None = None, weights: Mapping = BUILD_WEIGHTS) -> float:
    """How useful a hand is: high if valuable builds are affordable now or soon.

    The sum over builds of ``weight / (1 + rolls until affordable / 8)``, plus a little for
    every card. 8 rolls is two rounds of a four-player game.
    """
    score = sum(w / (1 + rolls_until(COSTS[build], hand, income, rates) / 8) for build, w in weights.items() if w)
    cards = sum(hand.values())
    return score + 0.02 * min(cards, 7) - 0.02 * max(0, cards - 7)


def after_trade(hand: Mapping, give: Mapping, get: Mapping) -> dict[str, int]:
    """The hand after giving and receiving cards. Counts can go below zero if it can't pay."""
    return {r: hand.get(r, 0) - give.get(r, 0) + get.get(r, 0) for r in RESOURCES}
