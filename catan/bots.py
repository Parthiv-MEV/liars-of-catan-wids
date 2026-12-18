"""Catanatron's built-in bots, made usable for every decision in our game.

Bots are named as on Catanatron's command line: ``"F"``, ``"W"``, ``"AB:2"``...
(see docs/ENGINE_NOTES.md, section 6).
"""

from __future__ import annotations

import random
from collections import Counter

import catanatron.players  # noqa: F401  (registers the bots)
from catanatron.models.actions import generate_playable_actions
from catanatron.models.enums import Action, ActionPrompt
from catanatron.models.player import Color
from catanatron.players.value import base_fn
from catanatron.registry import REGISTRY
from catanatron.state_functions import (
    get_player_freqdeck,
    get_visible_victory_points,
    player_freqdeck_add,
    player_freqdeck_subtract,
)

from catan.engine import LiarsGame
from catan.redeal import copy_for_bot
from catan.types import Offer, Response, cards_from_list, cards_to_list

DEFAULT_BOT = "F"


class Bots:
    """Answers decisions with built-in bots.

    Args:
        seed: makes the bots' choices repeatable.
        fair: hide other players' cards from the bots.
    """

    def __init__(self, seed: int = 0, fair: bool = True):
        self.seed = seed
        self.fair = fair
        self._players: dict = {}
        self._count = Counter()
        self._value = base_fn()

    def choose(self, bot: str, game: LiarsGame, color: Color, actions: list[Action]) -> Action:
        """Pick one of ``actions``."""
        if len(actions) == 1:
            return actions[0]
        view = self._view(game, color)
        view.playable_actions = list(actions)
        return self._decide(view, bot, color)

    def discard(self, bot: str, game: LiarsGame, color: Color, count: int) -> dict:
        """Pick ``count`` cards to throw away."""
        view = self._view(game, color)
        state = view.state
        before = self._hand(view, color)
        for _ in range(count):
            state.current_player_index = state.color_to_index[color]
            state.current_prompt = ActionPrompt.DISCARD
            state.discard_counts[state.current_player_index] = max(
                1, state.discard_counts[state.current_player_index]
            )
            view.playable_actions = generate_playable_actions(state)
            view.execute(self._decide(view, bot, color))
        return cards_from_list(a - b for a, b in zip(before, self._hand(view, color)))

    def accepts(self, game: LiarsGame, color: Color, offer: Offer) -> bool:
        """Whether a bot takes an offer. Catanatron's bots can't judge trades, so all use this rule:

        accept if the trade improves F's value of our position, unless the proposer is
        within two points of winning.
        """
        proposer = Color[offer.proposer]
        if not game.holds(color, cards_to_list(offer.want)) or self._close_to_winning(game, proposer):
            return False
        return self._gain(game, color, offer.want, offer.give) > 0

    def choose_partner(self, game: LiarsGame, color: Color, offer: Offer, responses: dict[str, Response]) -> str | None:
        """Pick whom to trade with after the others have answered, or None."""
        best, best_gain = None, 0.0
        for name, response in responses.items():
            if response.answer == "reject" or self._close_to_winning(game, Color[name]):
                continue
            counter = response.counter
            give, get = (counter.want, counter.give) if counter else (offer.give, offer.want)
            if game.holds(color, cards_to_list(give)) and (gain := self._gain(game, color, give, get)) > best_gain:
                best, best_gain = name, gain
        return best

    # ----- Helpers -----

    def _decide(self, view: LiarsGame, bot: str, color: Color) -> Action:
        """Ask a bot to pick an action in a game it is allowed to see."""
        actions = view.playable_actions
        action = self._player(bot, color).decide(view, list(actions)) if len(actions) > 1 else actions[0]
        return action if action in actions else actions[0]

    def _player(self, bot: str, color: Color):
        if (bot, color) not in self._players:
            self._players[bot, color] = REGISTRY.build(bot, color)
        return self._players[bot, color]

    def _view(self, game: LiarsGame, color: Color) -> LiarsGame:
        # Counted per player, so that players answering at the same time don't affect each other.
        self._count[color] += 1
        return copy_for_bot(game, color, random.Random(f"{self.seed}:{color.value}:{self._count[color]}"), self.fair)

    def _gain(self, game: LiarsGame, color: Color, give, get) -> float:
        """How much swapping these cards improves F's value of our position."""
        after = game.copy()
        player_freqdeck_subtract(after.state, color, cards_to_list(give))
        player_freqdeck_add(after.state, color, cards_to_list(get))
        return self._value(after, color) - self._value(game, color)

    @staticmethod
    def _close_to_winning(game: LiarsGame, color: Color) -> bool:
        return get_visible_victory_points(game.state, color) >= game.vps_to_win - 2

    @staticmethod
    def _hand(game: LiarsGame, color: Color) -> list[int]:
        return get_player_freqdeck(game.state, color)
