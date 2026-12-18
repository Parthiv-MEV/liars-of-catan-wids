"""The Agent interface: the only thing you need to implement.

An agent makes three kinds of decisions:

1. ``propose_trade``: on your turn, after rolling, offer a trade to the other players (or not).
2. ``respond_to_trade``: when someone else offers a trade, accept or reject it.
3. ``choose_robber_target``: where to put the robber and whom to steal from.

Every other decision (placing settlements, building, buying dev cards, discarding,
bank trades, ending the turn) is made for you by one fixed built-in bot
(Catanatron's ``ValueFunctionPlayer``), the same for every agent. So the only way
to play better than someone else is to trade and rob better.

Rules of fair play: read the game only through :mod:`liars.view` (your own hand
plus public information). Do not look at other players' hands in ``game.state``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from catanatron.models.enums import RESOURCES
from catanatron.models.player import Color

Resources = dict[str, int]
"""A bundle of resource cards, e.g. ``{"WOOD": 1, "ORE": 2}``. Missing keys mean 0."""


def _clean(bundle: Resources) -> Resources:
    """Drop zero entries so bundles print and compare nicely."""
    return {r: n for r, n in bundle.items() if n != 0}


@dataclass(frozen=True)
class TradeOffer:
    """A trade offered by one player to everyone else.

    ``give`` and ``want`` are from the point of view of the player making the offer.

    Example: "I give 2 wheat, I want 1 ore"::

        TradeOffer(give={"WHEAT": 2}, want={"ORE": 1})

    Attributes:
        give: cards the offerer hands over.
        want: cards the offerer receives.
        offerer: who made the offer. Filled in by the game; leave it as ``None``
            when you create an offer.
    """

    give: Resources
    want: Resources
    offerer: Optional[Color] = None

    def problems(self) -> list[str]:
        """Return what is wrong with this offer (an empty list means it is well formed).

        This only checks the shape of the offer; whether the offerer actually holds
        the cards is checked by the game.
        """
        issues = []
        for side, bundle in (("give", self.give), ("want", self.want)):
            if not isinstance(bundle, dict):
                return [f"{side} must be a dict like {{'WOOD': 1}}"]
            for resource, count in bundle.items():
                if resource not in RESOURCES:
                    issues.append(f"unknown resource {resource!r} in {side}")
                elif not isinstance(count, int) or isinstance(count, bool) or count < 0:
                    issues.append(f"{side}[{resource!r}] must be a non-negative int")
        if issues:
            return issues
        if sum(self.give.values()) == 0 or sum(self.want.values()) == 0:
            issues.append("both give and want must contain at least one card")
        overlap = [r for r in RESOURCES if self.give.get(r, 0) and self.want.get(r, 0)]
        if overlap:
            issues.append(f"cannot give and want the same resource: {overlap}")
        return issues

    def to_tuple(self) -> tuple[int, ...]:
        """Convert to Catanatron's 10-tuple (5 counts given, then 5 counts wanted)."""
        return tuple(self.give.get(r, 0) for r in RESOURCES) + tuple(
            self.want.get(r, 0) for r in RESOURCES
        )

    @classmethod
    def from_tuple(cls, value, offerer: Optional[Color] = None) -> "TradeOffer":
        """Build an offer from Catanatron's tuple (only the first 10 entries are used)."""
        give = {r: n for r, n in zip(RESOURCES, value[:5]) if n}
        want = {r: n for r, n in zip(RESOURCES, value[5:10]) if n}
        return cls(give=give, want=want, offerer=offerer)

    def __str__(self) -> str:
        def fmt(bundle):
            return " + ".join(f"{n} {r}" for r, n in _clean(bundle).items()) or "nothing"

        who = self.offerer.value if self.offerer else "?"
        return f"{who} gives {fmt(self.give)} for {fmt(self.want)}"


@dataclass(frozen=True)
class RobberChoice:
    """Where to move the robber, and whom to steal one random card from.

    Attributes:
        tile: the tile's cube coordinate, e.g. ``(0, -1, 1)``.
        victim: the player to steal from, or ``None`` if there is nobody to rob there.
        resource: what the tile produces, e.g. ``"WHEAT"`` (``None`` for the desert).
            For information only.
        number: the tile's dice number (``None`` for the desert). For information only.
    """

    tile: tuple
    victim: Optional[Color]
    resource: Optional[str] = field(default=None, compare=False)
    number: Optional[int] = field(default=None, compare=False)

    def __str__(self) -> str:
        where = f"{self.resource or 'DESERT'} {self.number or ''}".strip()
        who = self.victim.value if self.victim else "nobody"
        return f"robber to {where} {self.tile}, steal from {who}"


class Agent:
    """Base class for all agents. Subclass it and override the methods you care about.

    The ``game`` passed to every method is a *copy* of the real game, so changing it
    has no effect. Read it with the helpers in :mod:`liars.view`.

    If a method raises an exception or returns something invalid, the game does not
    crash: the error is logged and counted, and a safe default is used instead
    (no offer / reject / the built-in bot's robber move).
    """

    #: Set to True if your agent calls an LLM. ``evaluate.py`` then runs games one at
    #: a time instead of in parallel.
    USES_LLM: bool = False

    def __init__(self, color: Color):
        """Create the agent. ``color`` is your identity in the game (e.g. ``Color.RED``)."""
        self.color = color

    # ----- The three required decisions -------------------------------------------

    def propose_trade(self, game) -> Optional[TradeOffer]:
        """Called once per turn, right after you roll. Return a :class:`TradeOffer`, or ``None``.

        The other players then answer in seat order. If several accept, you pick
        the partner in :meth:`choose_trade_partner`.
        """
        return None

    def respond_to_trade(self, game, offer: TradeOffer) -> bool:
        """Another player offered ``offer``. Return True to accept, False to reject.

        Remember that ``offer.give`` is what *you* would receive and ``offer.want``
        is what *you* would hand over.
        """
        return False

    def choose_robber_target(self, game, options: list[RobberChoice]) -> Optional[RobberChoice]:
        """Pick one of ``options`` (after rolling a 7 or playing a knight).

        Return ``None`` to let the built-in bot decide.
        """
        return None

    # ----- Optional hooks -----------------------------------------------------------

    def choose_trade_partner(self, game, offer: TradeOffer, acceptors: list[Color]) -> Optional[Color]:
        """Several players accepted your offer: return the one to trade with, or ``None`` to cancel.

        Default: the first player who accepted.
        """
        return acceptors[0]

    def on_game_start(self, game) -> None:
        """Called once before the first move. Good place to reset any memory."""

    def on_turn_end(self, game) -> None:
        """Called at the end of each of *your* turns."""

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.color.value})"
