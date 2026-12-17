"""Wrap an :class:`~liars.agent.Agent` as a Catanatron ``Player``.

Catanatron asks a player for *every* decision through ``decide(game, playable_actions)``.
:class:`AgentPlayer` sends the trade and robber decisions to the Agent and everything
else to one fixed built-in bot (``ValueFunctionPlayer``). It also makes sure a buggy
agent can never crash a game: exceptions and invalid answers are logged, counted, and
replaced by a safe choice.
"""

from __future__ import annotations

import dataclasses
import logging
from typing import Any, Optional

from catanatron.models.enums import Action, ActionPrompt, ActionType
from catanatron.models.player import Player
from catanatron.players.value import ValueFunctionPlayer

from liars.agent import Agent, RobberChoice, TradeOffer

log = logging.getLogger("liars")

#: Problems kept per player for debugging (the counters keep counting past this).
MAX_KEPT_PROBLEMS = 20


def make_delegate(color) -> Player:
    """The built-in bot that makes every non-trade, non-robber decision (same for all agents)."""
    return ValueFunctionPlayer(color)


def offer_from_state(state) -> TradeOffer:
    """The trade currently being negotiated, as a :class:`TradeOffer`."""
    offerer = state.colors[state.current_trade[10]]
    return TradeOffer.from_tuple(state.current_trade, offerer=offerer)


class AgentPlayer(Player):
    """A Catanatron player whose trade and robber decisions come from an Agent.

    Attributes:
        agent: the wrapped agent.
        delegate: the built-in bot used for all other decisions and as a fallback.
        stats: counters, ``errors`` (agent raised an exception) and ``invalid``
            (agent returned something unusable). Each one caused a fallback.
        problems: the first few error messages, for debugging.
    """

    def __init__(self, agent: Agent, delegate: Optional[Player] = None):
        super().__init__(agent.color)
        self.agent = agent
        self.delegate = delegate if delegate is not None else make_delegate(agent.color)
        self.stats = {"errors": 0, "invalid": 0}
        self.problems: list[str] = []

    # ----- Bookkeeping -------------------------------------------------------------

    def record_problem(self, kind: str, message: str) -> None:
        """Count and log an agent problem. ``kind`` is ``"errors"`` or ``"invalid"``."""
        self.stats[kind] += 1
        if len(self.problems) < MAX_KEPT_PROBLEMS:
            self.problems.append(message)
        log.warning("%s: %s", self.agent, message)

    def call_agent(self, method: str, game, *args) -> tuple[bool, Any]:
        """Call ``agent.<method>(copy_of_game, *args)``. Returns ``(succeeded, return_value)``."""
        try:
            return True, getattr(self.agent, method)(game.copy(), *args)
        except Exception as error:  # noqa: BLE001 (any agent bug must be contained)
            self.record_problem("errors", f"{method} raised {type(error).__name__}: {error}")
            return False, None

    # ----- Called by the game loop -------------------------------------------------

    def ask_for_offer(self, game) -> Optional[TradeOffer]:
        """Ask the agent for a trade offer. Returns ``None`` if it has none (or failed)."""
        ok, offer = self.call_agent("propose_trade", game)
        if not ok or offer is None:
            return None
        if not isinstance(offer, TradeOffer):
            self.record_problem("invalid", f"propose_trade returned {offer!r}, not a TradeOffer")
            return None
        return dataclasses.replace(offer, offerer=self.color)

    def decide(self, game, playable_actions):
        """Catanatron's entry point: route the decision to the agent or the built-in bot."""
        prompt = game.state.current_prompt
        if prompt == ActionPrompt.DECIDE_TRADE:
            return self._respond_to_trade(game, playable_actions)
        if prompt == ActionPrompt.DECIDE_ACCEPTEES:
            return self._choose_partner(game, playable_actions)
        if prompt == ActionPrompt.MOVE_ROBBER:
            return self._move_robber(game, playable_actions)
        return self.delegate.decide(game, playable_actions)

    # ----- The three routed decisions ------------------------------------------------

    def _respond_to_trade(self, game, playable_actions):
        reject = _find(playable_actions, ActionType.REJECT_TRADE)
        accept = _find(playable_actions, ActionType.ACCEPT_TRADE)  # None if we lack the cards
        ok, answer = self.call_agent("respond_to_trade", game, offer_from_state(game.state))
        if not ok:
            return reject
        if not isinstance(answer, bool):
            self.record_problem("invalid", f"respond_to_trade returned {answer!r}, not True/False")
            return reject
        if answer and accept is None:
            self.record_problem("invalid", "accepted a trade without holding the cards asked for")
            return reject
        return accept if answer else reject

    def _choose_partner(self, game, playable_actions):
        cancel = _find(playable_actions, ActionType.CANCEL_TRADE)
        confirms = {a.value[10]: a for a in playable_actions if a.action_type == ActionType.CONFIRM_TRADE}
        ok, choice = self.call_agent(
            "choose_trade_partner", game, offer_from_state(game.state), list(confirms)
        )
        if not ok or choice is None:
            return cancel
        if choice not in confirms:
            self.record_problem("invalid", f"choose_trade_partner returned {choice!r}, not an acceptor")
            return cancel
        return confirms[choice]

    def _move_robber(self, game, playable_actions):
        options = {}
        for action in playable_actions:
            tile, victim = action.value
            resource, number = _tile_info(game, tile)
            options[RobberChoice(tile, victim, resource, number)] = action
        ok, choice = self.call_agent("choose_robber_target", game, list(options))
        if not ok or choice is None:
            return self.delegate.decide(game, playable_actions)
        if not isinstance(choice, RobberChoice) or choice not in options:
            self.record_problem("invalid", f"choose_robber_target returned {choice!r}, not one of the options")
            return self.delegate.decide(game, playable_actions)
        return options[choice]


def _find(actions, action_type) -> Optional[Action]:
    return next((a for a in actions if a.action_type == action_type), None)


def _tile_info(game, coordinate):
    tile = game.state.board.map.land_tiles[coordinate]
    return tile.resource, tile.number
