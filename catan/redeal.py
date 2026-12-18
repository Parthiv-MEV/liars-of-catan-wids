"""Hide what a bot shouldn't know, by redealing it.

Catanatron's bots read the whole game state, including other players' cards. Instead of
the real game they get a copy where every hidden card has been dealt again at random.
Everything a real player could know stays the same: hand sizes, the total of each
resource in play, and the bot's own cards.
"""

from __future__ import annotations

import random

from catanatron.models.enums import DEVELOPMENT_CARDS, RESOURCES, VICTORY_POINT
from catanatron.models.player import Color
from catanatron.state_functions import player_key

from catan.engine import LiarsGame

PLAYABLE = [card for card in DEVELOPMENT_CARDS if card != VICTORY_POINT]


def copy_for_bot(game: LiarsGame, color: Color, rng: random.Random, fair: bool = True) -> LiarsGame:
    """Copy the game for a bot playing ``color``.

    Args:
        rng: used for the redeal, and for anything random the bot simulates.
        fair: if False, the bot sees the real hidden cards, as in plain Catanatron.
    """
    copy = game.copy()
    copy.random = copy.state.random = rng
    if fair:
        copy.state.action_records = []  # the history contains stolen and bought cards
        _redeal_resources(copy, color, rng)
        _redeal_dev_cards(copy, color, rng)
    return copy


def _redeal_resources(game: LiarsGame, me: Color, rng: random.Random) -> None:
    ps = game.state.player_state
    others = [player_key(game.state, c) for c in game.state.colors if c != me]
    pool = [r for key in others for r in RESOURCES for _ in range(ps[f"{key}_{r}_IN_HAND"])]
    sizes = [sum(ps[f"{key}_{r}_IN_HAND"] for r in RESOURCES) for key in others]
    pool.sort()  # so the result doesn't depend on who really held what
    rng.shuffle(pool)
    for key, size in zip(others, sizes):
        hand, pool = pool[:size], pool[size:]
        for r in RESOURCES:
            ps[f"{key}_{r}_IN_HAND"] = hand.count(r)


def _redeal_dev_cards(game: LiarsGame, me: Color, rng: random.Random) -> None:
    state, ps = game.state, game.state.player_state
    others = [player_key(state, c) for c in state.colors if c != me]
    sizes = [sum(ps[f"{key}_{c}_IN_HAND"] for c in DEVELOPMENT_CARDS) for key in others]
    pool = list(state.development_listdeck)
    pool += [c for key in others for c in DEVELOPMENT_CARDS for _ in range(ps[f"{key}_{c}_IN_HAND"])]
    pool.sort()
    rng.shuffle(pool)
    for key, size in zip(others, sizes):
        hand, pool = pool[:size], pool[size:]
        for c in DEVELOPMENT_CARDS:
            ps[f"{key}_{c}_IN_HAND"] = hand.count(c)
        for c in PLAYABLE:
            ps[f"{key}_{c}_OWNED_AT_START"] = c in hand
        ps[f"{key}_ACTUAL_VICTORY_POINTS"] = ps[f"{key}_VICTORY_POINTS"] + hand.count(VICTORY_POINT)
    state.development_listdeck = pool
