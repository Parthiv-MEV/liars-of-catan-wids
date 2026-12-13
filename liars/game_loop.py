"""The game loop: Catanatron plus player-to-player trading.

Catanatron already knows how to *resolve* a trade (ask everyone, let the offerer
confirm), but its bots never *start* one. This loop drives the game itself and,
once per turn right after the roll, asks the current agent whether it wants to
offer a trade. If it does, the offer is injected with ``game.execute`` and the
rest of the negotiation runs through Catanatron's own trade flow.

The loop also acts as referee, fixing two engine problems (see docs/ENGINE_NOTES.md):

- Catanatron asks the offerer to answer its own offer if the offerer isn't in seat 0.
  We answer "reject" for it automatically.
- Catanatron's CONFIRM_TRADE swaps cards without checking anyone holds them. We check
  both hands first and cancel invalid trades.

Usage::

    from liars.game_loop import play_game
    result = play_game([MyAgent(Color.RED), NoTradeBot(Color.BLUE), ...], seed=42)
    print(result.winner, result.trades)
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from typing import Optional

from catanatron.game import TURNS_LIMIT, Game
from catanatron.models.enums import RESOURCES, Action, ActionPrompt, ActionType
from catanatron.models.player import Color
from catanatron.state_functions import (
    get_actual_victory_points,
    get_player_freqdeck,
    get_visible_victory_points,
    player_has_rolled,
)

from liars.adapter import AgentPlayer
from liars.agent import Agent, TradeOffer


@dataclass
class GameConfig:
    """Rules of our trading variant.

    Attributes:
        max_offers_per_turn: how many trade offers a player may make per turn.
        vps_to_win: victory points needed to win.
        turns_limit: stop the game (no winner) after this many turns.
    """

    max_offers_per_turn: int = 1
    vps_to_win: int = 10
    turns_limit: int = TURNS_LIMIT


@dataclass
class GameResult:
    """What happened in one game.

    Attributes:
        seed: the seed the game was played with (board, dice and seating).
        winner: winning color, or None if the turn limit was hit.
        num_turns: turns played (initial placement included).
        seat_order: colors in seat order.
        victory_points: true final VP per color.
        trades: one dict per trade offer (see :meth:`LiarsGame.resolve_offer`).
        agent_stats: per color, ``{"errors": int, "invalid": int}``.
        problems: per color, the first few agent error messages.
    """

    seed: int
    winner: Optional[Color]
    num_turns: int
    seat_order: list[Color]
    victory_points: dict[Color, int]
    trades: list[dict] = field(default_factory=list)
    agent_stats: dict[Color, dict] = field(default_factory=dict)
    problems: dict[Color, list[str]] = field(default_factory=dict)


def true_hands(game) -> dict[str, dict[str, int]]:
    """Every player's real hand, keyed by color name. For the referee/logs only, NOT for agents."""
    return {
        c.value: dict(zip(RESOURCES, get_player_freqdeck(game.state, c))) for c in game.state.colors
    }


def true_victory_points(game) -> dict[str, dict[str, int]]:
    """Every player's VP, ``{"RED": {"public": 3, "actual": 4}}``. Referee/logs only."""
    return {
        c.value: {
            "public": get_visible_victory_points(game.state, c),
            "actual": get_actual_victory_points(game.state, c),
        }
        for c in game.state.colors
    }


class LiarsGame:
    """One game with trading enabled. Use :meth:`play`, or :meth:`step` to go one decision at a time."""

    def __init__(
        self,
        agents: list[Agent],
        seed: Optional[int] = None,
        config: Optional[GameConfig] = None,
        logger=None,
    ):
        """Set up the game.

        Args:
            agents: 2 to 4 agents with different colors. Seats are shuffled by the seed.
            seed: fixes the board, dice and seating. Random if None.
            config: trading rules; defaults to :class:`GameConfig`.
            logger: optional :class:`liars.logger.GameLogger`.
        """
        self.config = config or GameConfig()
        self.players = [AgentPlayer(agent) for agent in agents]
        self.by_color = {p.color: p for p in self.players}
        self.game = Game(self.players, seed=seed, vps_to_win=self.config.vps_to_win)
        self.trades: list[dict] = []
        self.logger = logger
        self._turn_seen = -1
        self._offers_left = 0
        self._want_offer = False

        if self.logger is not None:
            self.logger.before(self.game)
        for player in self.players:
            player.call_agent("on_game_start", self.game)

    # ----- Running the game ----------------------------------------------------------

    def is_over(self) -> bool:
        """True once someone has won or the turn limit is reached."""
        return (
            self.game.winning_color() is not None
            or self.game.state.num_turns >= self.config.turns_limit
        )

    def play(self) -> GameResult:
        """Play until the game is over and return the result."""
        while not self.is_over():
            self.step()
        if self.logger is not None:
            self.logger.after(self.game)
        return self.result()

    def step(self) -> None:
        """Advance by one decision. A whole trade negotiation counts as one step."""
        state = self.game.state
        if state.num_turns != self._turn_seen:  # a new turn has started
            self._turn_seen = state.num_turns
            self._offers_left = self.config.max_offers_per_turn
            self._want_offer = True

        player = self.by_color[state.current_color()]

        # 1. Right after rolling (and after each finished trade), ask for an offer.
        if self._want_offer and self._offers_left > 0 and self.in_main_phase():
            self._want_offer = False
            offer = player.ask_for_offer(self.game)
            if offer is not None:
                self._offers_left -= 1
                self.resolve_offer(player.color, offer)
                self._want_offer = True  # may offer again if the limit allows
            return

        # 2. Otherwise a normal decision (robber decisions go to the agent, the rest to the bot).
        action = player.decide(self.game, self.game.playable_actions)
        if action not in self.game.playable_actions:
            player.record_problem("invalid", f"illegal action {action}")
            action = player.delegate.decide(self.game, self.game.playable_actions)
        if action.action_type == ActionType.END_TURN:
            player.call_agent("on_turn_end", self.game)
        self._execute(action)

    def in_main_phase(self) -> bool:
        """True if the current player may offer a trade right now.

        That is: their own turn, after rolling, not during initial placement, a discard,
        a robber move, a Road Building card, or another trade.
        """
        s = self.game.state
        return (
            s.current_prompt == ActionPrompt.PLAY_TURN
            and not s.is_initial_build_phase
            and s.current_player_index == s.current_turn_index
            and player_has_rolled(s, s.current_color())
            and not s.is_road_building
            and not s.is_resolving_trade
            and self.game.winning_color() is None
        )

    # ----- Trading ---------------------------------------------------------------------

    def resolve_offer(self, color: Color, offer: TradeOffer) -> dict:
        """Validate ``offer`` from ``color``, run the negotiation and return a trade record.

        The record is a dict::

            {"turn": 31, "offerer": "RED", "give": {"WHEAT": 1}, "want": {"ORE": 1},
             "responses": {"BLUE": "reject", "WHITE": "accept", "ORANGE": "accept"},
             "partner": "WHITE", "outcome": "completed", "reason": None,
             "hands_before": {...true hands of everyone...}}

        ``outcome`` is one of ``completed``, ``no_acceptors``, ``cancelled`` (the offerer
        picked nobody), ``invalid_offer`` or ``invalid_confirm``.
        """
        offer = dataclasses.replace(offer, offerer=color)
        trade = {
            "turn": self.game.state.num_turns,
            "offerer": color.value,
            "give": _bundle(offer.give),
            "want": _bundle(offer.want),
            "responses": {},
            "partner": None,
            "outcome": None,
            "reason": None,
            "hands_before": true_hands(self.game),
        }

        problems = offer.problems()
        if not problems and not (self.in_main_phase() and self.game.state.current_color() == color):
            problems = ["offers are only allowed on your own turn, after rolling"]
        if not problems and not _holds(self.game, color, offer.give):
            problems = [f"{color.value} does not hold the offered cards {trade['give']}"]
        if problems:
            trade.update(outcome="invalid_offer", reason="; ".join(problems))
            self.by_color[color].record_problem("invalid", f"invalid offer: {trade['reason']}")
            return self._finish_trade(trade)

        self._execute(Action(color, ActionType.OFFER_TRADE, offer.to_tuple()))
        while self.game.state.is_resolving_trade:
            state = self.game.state
            current = state.current_color()
            if state.current_prompt == ActionPrompt.DECIDE_TRADE:
                if current == color:
                    # Engine bug: the offerer is asked about its own offer. Always reject.
                    action = Action(current, ActionType.REJECT_TRADE, state.current_trade)
                else:
                    action = self._safe_decide(current, ActionType.REJECT_TRADE)
                    accepted = action.action_type == ActionType.ACCEPT_TRADE
                    trade["responses"][current.value] = "accept" if accepted else "reject"
            else:  # DECIDE_ACCEPTEES: the offerer picks a partner or cancels
                action = self._safe_decide(current, ActionType.CANCEL_TRADE)
                if action.action_type == ActionType.CONFIRM_TRADE:
                    partner = action.value[10]
                    trade["partner"] = partner.value
                    if not _holds(self.game, color, offer.give):
                        problem = f"{color.value} no longer holds {trade['give']}"
                    elif not _holds(self.game, partner, offer.want):
                        problem = f"{partner.value} no longer holds {trade['want']}"
                    else:
                        problem = None
                    if problem:
                        trade.update(outcome="invalid_confirm", reason=problem)
                        action = Action(color, ActionType.CANCEL_TRADE, None)
                    else:
                        trade["outcome"] = "completed"
                else:
                    trade["outcome"] = "cancelled"
            self._execute(action)

        if trade["outcome"] is None:
            trade["outcome"] = "no_acceptors"
        return self._finish_trade(trade)

    # ----- Helpers -------------------------------------------------------------------

    def _safe_decide(self, color: Color, fallback_type: ActionType) -> Action:
        """Ask ``color`` for a decision; use the ``fallback_type`` action if it is illegal."""
        player = self.by_color[color]
        playable = self.game.playable_actions
        action = player.decide(self.game, playable)
        if action not in playable:
            player.record_problem("invalid", f"illegal action during a trade: {action}")
            action = next(a for a in playable if a.action_type == fallback_type)
        return action

    def _execute(self, action: Action) -> None:
        turn = self.game.state.num_turns  # END_TURN changes it, so read it first
        record = self.game.execute(action)
        if self.logger is not None:
            self.logger.log_action(self.game, record, turn)

    def _finish_trade(self, trade: dict) -> dict:
        self.trades.append(trade)
        if self.logger is not None:
            self.logger.log_trade(self.game, trade)
        return trade

    def result(self) -> GameResult:
        """Summarize the game so far."""
        state = self.game.state
        return GameResult(
            seed=self.game.seed,
            winner=self.game.winning_color(),
            num_turns=state.num_turns,
            seat_order=list(state.colors),
            victory_points={c: get_actual_victory_points(state, c) for c in state.colors},
            trades=self.trades,
            agent_stats={p.color: dict(p.stats) for p in self.players},
            problems={p.color: list(p.problems) for p in self.players},
        )


def _bundle(cards) -> dict | str:
    """A clean copy of a resource bundle for the trade record (or its repr if it is garbage)."""
    if isinstance(cards, dict):
        return {r: n for r, n in cards.items() if n}
    return repr(cards)


def _holds(game, color: Color, cards: dict[str, int]) -> bool:
    hand = dict(zip(RESOURCES, get_player_freqdeck(game.state, color)))
    return all(hand.get(r, 0) >= n for r, n in cards.items())


def play_game(
    agents: list[Agent],
    seed: Optional[int] = None,
    config: Optional[GameConfig] = None,
    logger=None,
) -> GameResult:
    """Play one full game with trading enabled and return the :class:`GameResult`."""
    return LiarsGame(agents, seed=seed, config=config, logger=logger).play()
