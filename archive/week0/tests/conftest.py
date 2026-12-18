"""Shared helpers for the tests."""

from __future__ import annotations

import pytest
from catanatron.models.enums import RESOURCES
from catanatron.models.player import Color
from catanatron.state_functions import player_key

from liars.agent import Agent, TradeOffer
from liars.game_loop import LiarsGame

COLORS = [Color.RED, Color.BLUE, Color.WHITE, Color.ORANGE]


class ScriptedAgent(Agent):
    """An agent whose answers are set by the test. Records every call it gets."""

    def __init__(self, color, offer=None, accept=False, partner_index=0):
        super().__init__(color)
        self.offer = offer
        self.accept = accept
        self.partner_index = partner_index
        self.offers_seen: list[TradeOffer] = []
        self.proposal_states: list[tuple] = []

    def propose_trade(self, game):
        s = game.state
        self.proposal_states.append(
            (s.current_prompt, s.current_turn_index, s.current_player_index, s.is_road_building)
        )
        return self.offer

    def respond_to_trade(self, game, offer):
        self.offers_seen.append(offer)
        return self.accept

    def choose_trade_partner(self, game, offer, acceptors):
        return acceptors[min(self.partner_index, len(acceptors) - 1)]


def set_hand(game, color, hand: dict) -> None:
    """Give ``color`` exactly ``hand``, moving cards to/from the bank so totals stay at 19 each."""
    key = player_key(game.state, color)
    for i, r in enumerate(RESOURCES):
        old = game.state.player_state[f"{key}_{r}_IN_HAND"]
        new = hand.get(r, 0)
        game.state.player_state[f"{key}_{r}_IN_HAND"] = new
        game.state.resource_freqdeck[i] -= new - old


def advance_to_main_phase(lg: LiarsGame, seat: int, max_steps: int = 5000) -> None:
    """Step the game until the player in ``seat`` is in the main phase of their turn."""
    for _ in range(max_steps):
        s = lg.game.state
        if lg.in_main_phase() and s.current_turn_index == seat:
            return
        lg.step()
    raise RuntimeError("never reached the main phase")


@pytest.fixture
def scripted_game():
    """A 4-player game of ScriptedAgents (no offers, reject everything), seed 7."""
    agents = [ScriptedAgent(c) for c in COLORS]
    lg = LiarsGame(agents, seed=7)
    by_color = {a.color: a for a in agents}
    return lg, by_color
