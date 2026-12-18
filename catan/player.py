"""The methods the referee calls on every player.

By default each decision goes to a built-in bot, so this class can already play. The
``Agent`` class that mentees use builds on it.
"""

from __future__ import annotations

from catan.bots import DEFAULT_BOT
from catan.observation import Observation
from catan.types import Decision, Event, Message, Offer, Response


class Player:
    """A seat at the table, played by a built-in bot unless you override the methods.

    Args:
        bot: the bot that makes every decision you don't make yourself.
        name: shown in logs and results.
    """

    #: Agents run with a time limit. Built-in bots and humans don't.
    timed = False
    #: Agents that call an LLM get a longer limit.
    uses_llm = False

    def __init__(self, bot: str = DEFAULT_BOT, name: str | None = None):
        self.bot = bot
        self.name = name or (f"Bot {bot}" if type(self) is Player else type(self).__name__)
        self.color: str | None = None
        self.obs: Observation | None = None  # the latest observation
        self._delegate = None
        self._check = None

    def delegate(self, bot: str | None = None) -> Decision:
        """Let a built-in bot make the decision you are being asked for."""
        if self._delegate is None:
            raise RuntimeError("delegate() only works while the game is asking you for a decision")
        return self._delegate(bot or self.bot)

    def problem_with(self, decision) -> str | None:
        """What is wrong with a decision you are about to make, or None if it is fine."""
        if self._check is None:
            raise RuntimeError("problem_with() only works while the game is asking you for a decision")
        return self._check(decision)

    def close_game(self) -> None:
        """Called by the framework after a game, for cleaning up."""

    def take_llm_calls(self) -> list[dict]:
        """LLM calls since the last time this was called. Used for the log."""
        return []

    def llm_usage(self) -> dict | None:
        """Totals of all LLM calls, or None for players without an LLM."""
        return None

    # ----- Being informed. Nothing to return. -----

    def on_game_start(self, obs: Observation) -> None: ...

    def on_turn_start(self, obs: Observation) -> None: ...

    def on_event(self, obs: Observation, event: Event) -> None: ...

    def on_message(self, obs: Observation, message: Message) -> None: ...

    def on_turn_end(self, obs: Observation) -> None: ...

    def on_game_end(self, obs: Observation, result) -> None: ...

    # ----- Decisions -----

    def choose_settlement(self, obs: Observation, options: list) -> Decision:
        """Setup: where to place a settlement."""
        return self.delegate()

    def choose_road(self, obs: Observation, options: list) -> Decision:
        """Setup and Road Building: where to place a road."""
        return self.delegate()

    def choose_before_roll(self, obs: Observation, options: list) -> Decision:
        """Roll, or play a development card first. Only asked if you have one to play."""
        return self.delegate()

    def choose_action(self, obs: Observation, options: list) -> Decision:
        """Your main phase. Asked again and again until you return ``EndTurn``."""
        return self.delegate()

    def choose_year_of_plenty(self, obs: Observation, options: list) -> Decision:
        """Which resources to take. Only asked if you left them out."""
        return self.delegate()

    def choose_monopoly(self, obs: Observation, options: list) -> Decision:
        """Which resource to take. Only asked if you left it out."""
        return self.delegate()

    def choose_discard(self, obs: Observation, count: int) -> Decision:
        """Which ``count`` cards to throw away after a 7."""
        return self.delegate()

    def choose_robber(self, obs: Observation, options: list) -> Decision:
        """Where to move the robber and whom to steal from."""
        return self.delegate()

    # ----- Negotiation and talk -----

    def respond_to_offer(self, obs: Observation, offer: Offer, options: list) -> Decision:
        """Answer an offer: ``Accept``, ``Reject`` or ``Counter``."""
        return self.delegate()

    def choose_partner(self, obs: Observation, offer: Offer, responses: dict[str, Response]) -> Decision:
        """Finish your own offer: ``ChoosePartner``, ``CancelOffer``, or a new ``ProposeTrade``."""
        return self.delegate()

    def on_other_turn(self, obs: Observation) -> Decision | None:
        """On another player's turn: ``ProposeTrade``, ``SendMessage``, or None to pass.

        Called right after the roll and again after each action of the active player. You
        can make one proposal per turn, at whichever moment you like.
        """
        return None

    def talk(self, obs: Observation, moment: str) -> Decision | str | None:
        """A chance to speak. Return a ``SendMessage``, plain text, or None.

        ``moment`` is ``"after_seven"``: a 7 was rolled and nothing has been resolved yet.
        """
        return None
