"""TEMPLATE: copy this folder to mentees/<your-name>/ and rename the class.

Evaluate it from the repo root:

    python evaluate.py --agent mentees/<your-name>/agent.py:MyAgent --games 500

Rules: read the game only through liars.view (your own hand + public information),
and keep all your files inside mentees/<your-name>/.
"""

from __future__ import annotations

from typing import Optional

from liars.agent import Agent, RobberChoice, TradeOffer
from liars.view import (  # noqa: F401  (handy helpers; delete the ones you don't use)
    BUILD_COSTS,
    leader,
    missing_cards,
    my_hand,
    num_resource_cards,
    opponents,
    players_on_tile,
    production,
    victory_points,
)


class MyAgent(Agent):
    """TODO: one line describing your strategy."""

    def propose_trade(self, game) -> Optional[TradeOffer]:
        """Called once per turn after you roll. Return a TradeOffer or None."""
        hand = my_hand(game, self.color)  # noqa: F841
        # TODO: decide what you need and what you can spare.
        # Example: return TradeOffer(give={"SHEEP": 1}, want={"ORE": 1})
        return None

    def respond_to_trade(self, game, offer: TradeOffer) -> bool:
        """Someone offered a trade. offer.give is what YOU receive, offer.want what you hand over."""
        # TODO: accept good trades. You must hold the cards in offer.want to accept.
        return False

    def choose_robber_target(self, game, options: list[RobberChoice]) -> Optional[RobberChoice]:
        """Pick one of the options, or return None to let the built-in bot decide."""
        # TODO: e.g. block the leader on their best tile.
        return None
