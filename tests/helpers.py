"""Shared helpers for the tests."""

from catanatron.models.enums import RESOURCES
from catanatron.models.player import Color
from catanatron.state_functions import get_player_freqdeck, player_key

RED, BLUE, WHITE, ORANGE = Color.RED, Color.BLUE, Color.WHITE, Color.ORANGE
COLORS = [RED, BLUE, WHITE, ORANGE]


def skip_setup(game):
    """Place the initial settlements and roads by always taking the first option."""
    while game.state.is_initial_build_phase:
        game.execute(game.playable_actions[0])
    return game


def set_hand(game, color, **cards):
    """Replace a player's hand, exchanging cards with the bank so totals stay right."""
    key = player_key(game.state, color)
    for i, resource in enumerate(RESOURCES):
        name = f"{key}_{resource}_IN_HAND"
        game.state.resource_freqdeck[i] += game.state.player_state[name] - cards.get(resource, 0)
        game.state.player_state[name] = cards.get(resource, 0)


def total_cards(game):
    """Cards of each resource in the bank and all hands together. Must always be 19."""
    hands = [get_player_freqdeck(game.state, c) for c in game.state.colors]
    return [bank + sum(h[i] for h in hands) for i, bank in enumerate(game.state.resource_freqdeck)]
