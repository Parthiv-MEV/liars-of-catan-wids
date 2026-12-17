"""Two baseline agents: read them as examples, then beat them.

- ``NoTradeBot`` never trades and lets the built-in bot move the robber. Any agent
  that trades well should beat it.
- ``SimpleTradeBot`` makes small, sensible 1-for-1 trades and robs the leader.
"""

from __future__ import annotations

from typing import Optional

from catanatron.models.map import number_probability

from liars.agent import Agent, RobberChoice, TradeOffer
from liars.view import (
    BUILD_COSTS,
    buildings,
    can_build_settlement_somewhere,
    missing_cards,
    my_hand,
    players_on_tile,
    victory_points,
)


class NoTradeBot(Agent):
    """Never offers, always rejects, and moves the robber like the built-in bot."""

    def propose_trade(self, game):
        return None

    def respond_to_trade(self, game, offer):
        return False

    def choose_robber_target(self, game, options):
        return None  # None = let the built-in bot decide


# Most valuable first: used to break ties when two builds are equally close.
BUILD_ORDER = ["CITY", "SETTLEMENT", "DEVELOPMENT_CARD", "ROAD"]


def next_build(game, color) -> Optional[str]:
    """The build we are closest to (fewest missing cards), skipping ones we can already afford."""
    hand = my_hand(game, color)
    best, best_missing = None, 99
    for build in BUILD_ORDER:
        if build == "CITY" and buildings(game, color)["SETTLEMENT"] == 0:
            continue  # a city upgrades a settlement
        if build == "SETTLEMENT" and not can_build_settlement_somewhere(game, color):
            continue
        missing = sum(missing_cards(hand, BUILD_COSTS[build]).values())
        if 0 < missing < best_missing:
            best, best_missing = build, missing
    return best


def is_leader(game, color) -> bool:
    """True if ``color`` has at least as many visible VP as everyone else."""
    return all(victory_points(game, color) >= victory_points(game, c) for c in game.state.colors)


class SimpleTradeBot(Agent):
    """Trades 1-for-1 when one card short of its next build, never helps the leader, robs the leader.

    Args:
        color: our color.
        rob_leader: if False, the robber is left to the built-in bot (useful to measure
            the effect of trading alone).
    """

    def __init__(self, color, rob_leader: bool = True):
        super().__init__(color)
        self.rob_leader = rob_leader

    def propose_trade(self, game):
        build = next_build(game, self.color)
        if build is None:
            return None
        hand = my_hand(game, self.color)
        cost = BUILD_COSTS[build]
        needed = missing_cards(hand, cost)
        if sum(needed.values()) != 1:
            return None  # only trade when exactly one card short
        # Surplus = cards we hold beyond what this build needs. Offer the one we have most of.
        surplus = {r: n - cost.get(r, 0) for r, n in hand.items() if n - cost.get(r, 0) > 0}
        if not surplus:
            return None
        give = max(surplus, key=surplus.get)
        want = next(iter(needed))
        return TradeOffer(give={give: 1}, want={want: 1})

    def respond_to_trade(self, game, offer):
        if is_leader(game, offer.offerer):
            return False  # never help the leader
        build = next_build(game, self.color)
        if build is None:
            return False
        hand = my_hand(game, self.color)
        needed = missing_cards(hand, BUILD_COSTS[build])
        gets_needed_card = any(r in needed for r in offer.give)
        gives_needed_card = any(r in BUILD_COSTS[build] for r in offer.want)
        can_pay = all(hand[r] >= n for r, n in offer.want.items())
        return gets_needed_card and not gives_needed_card and can_pay

    def choose_robber_target(self, game, options: list[RobberChoice]):
        if not self.rob_leader:
            return None
        robbable = [o for o in options if o.victim is not None]
        if not robbable:
            return None
        # Rob the opponent with the most visible VP...
        target = max((o.victim for o in robbable), key=lambda c: victory_points(game, c))
        choices = [o for o in robbable if o.victim == target]

        # ...on a tile that doesn't hurt us, with the most productive number.
        def score(o: RobberChoice):
            hurts_us = self.color in players_on_tile(game, o.tile)
            return (not hurts_us, number_probability(o.number) if o.number else 0)

        return max(choices, key=score)
