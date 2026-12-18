"""The simple objects agents work with: cards, decisions, offers, events and messages.

Players are named by color (``"RED"``) and resources by name (``"WOOD"``). Bundles of
cards are dicts such as ``{"WOOD": 2, "ORE": 1}``. Everything here is read-only.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass, field

RESOURCES = ("WOOD", "BRICK", "SHEEP", "WHEAT", "ORE")
DEV_CARDS = ("KNIGHT", "YEAR_OF_PLENTY", "MONOPOLY", "ROAD_BUILDING", "VICTORY_POINT")
COLORS = ("RED", "BLUE", "WHITE", "ORANGE")

# The names printed on the real cards also work.
_ALIASES = {"LUMBER": "WOOD", "WOOL": "SHEEP", "GRAIN": "WHEAT"}


class FrozenDict(dict):
    """A dict that can't be changed. Use ``dict(x)`` to get a copy you can edit."""

    def _blocked(self, *args, **kwargs):
        raise TypeError("this dict is read-only; make your own copy with dict(...)")

    __setitem__ = __delitem__ = __ior__ = _blocked
    update = pop = popitem = clear = setdefault = _blocked

    def __reduce__(self):
        return (FrozenDict, (dict(self),))


def freeze(value):
    """Make nested dicts and lists read-only."""
    if isinstance(value, Mapping):
        return FrozenDict({k: freeze(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(freeze(v) for v in value)
    return value


def resource_name(value) -> str:
    """Check and normalize a resource name. Accepts any case, and lumber/wool/grain."""
    name = value.strip().upper() if isinstance(value, str) else value
    name = _ALIASES.get(name, name) if isinstance(name, str) else name
    if name not in RESOURCES:
        raise ValueError(f"unknown resource {value!r}; use one of {', '.join(RESOURCES)}")
    return name


def make_cards(cards) -> FrozenDict:
    """Check and normalize a bundle of cards. Zero counts are dropped.

    Raises:
        ValueError: for unknown resources, negative counts or counts that aren't whole numbers.
    """
    if not isinstance(cards, Mapping):
        raise ValueError(f"cards must be a dict like {{'WOOD': 1}}, got {cards!r}")
    totals = dict.fromkeys(RESOURCES, 0)
    for resource, count in cards.items():
        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            raise ValueError(f"the count for {resource!r} must be a whole number of 0 or more, got {count!r}")
        totals[resource_name(resource)] += count
    return FrozenDict({r: n for r, n in totals.items() if n})


def cards_to_list(cards: Mapping) -> list[int]:
    """``{"WOOD": 2}`` becomes ``[2, 0, 0, 0, 0]``, Catanatron's format."""
    return [cards.get(r, 0) for r in RESOURCES]


def cards_from_list(counts) -> FrozenDict:
    """``[2, 0, 0, 0, 0]`` becomes ``{"WOOD": 2}``."""
    return FrozenDict({r: n for r, n in zip(RESOURCES, counts) if n})


def _player_name(value):
    return value.strip().upper() if isinstance(value, str) else value


def plain(value):
    """Convert to plain dicts, lists and strings, ready for JSON."""
    if hasattr(value, "to_dict"):
        return value.to_dict()
    if dataclasses.is_dataclass(value):
        return {f.name: plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, Mapping):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    return value


# ----- Decisions -----


@dataclass(frozen=True)
class Decision:
    """Something an agent decides to do.

    Any decision can also carry:

    Attributes:
        message: said out loud to the whole table as you act. Counts towards your message limit.
        reasoning: your private thoughts. Written to the log, never shown to other players.
        claims: optional. What the message claims, in a fixed form, e.g.
            ``[hand("RED", "ORE", 0)]``. See catan/claims.py. Needs a message.
        promises: optional. What the message promises, e.g. ``[not_rob("BLUE", turns=8)]``.
    """

    message: str | None = field(default=None, kw_only=True, compare=False)
    reasoning: str = field(default="", kw_only=True, compare=False)
    claims: list | None = field(default=None, kw_only=True, compare=False)
    promises: list | None = field(default=None, kw_only=True, compare=False)

    def to_dict(self) -> dict:
        """A plain dict such as ``{"type": "BuildCity", "node": 12}``."""
        values = {f.name: plain(getattr(self, f.name)) for f in dataclasses.fields(self)}
        values = {k: v for k, v in values.items() if v is not None and not (k == "reasoning" and not v)}
        return {"type": type(self).__name__, **values}


@dataclass(frozen=True)
class RollDice(Decision):
    """Roll the dice."""


@dataclass(frozen=True)
class EndTurn(Decision):
    """End your turn."""


@dataclass(frozen=True)
class BuildSettlement(Decision):
    """Build a settlement on a node (a corner where hexes meet)."""

    node: int


@dataclass(frozen=True)
class BuildCity(Decision):
    """Upgrade your settlement on this node to a city."""

    node: int


@dataclass(frozen=True)
class BuildRoad(Decision):
    """Build a road on an edge, given as its two nodes, e.g. ``(3, 12)``."""

    edge: tuple[int, int]

    def __post_init__(self):
        object.__setattr__(self, "edge", tuple(sorted(self.edge)))


@dataclass(frozen=True)
class BuyDevCard(Decision):
    """Buy a development card."""


@dataclass(frozen=True)
class PlayKnight(Decision):
    """Play a knight. You are then asked where to move the robber."""


@dataclass(frozen=True)
class PlayRoadBuilding(Decision):
    """Play Road Building. You are then asked where each free road goes."""


@dataclass(frozen=True)
class PlayYearOfPlenty(Decision):
    """Take two resources from the bank, e.g. ``("ORE", "ORE")``. If left empty, you are asked."""

    resources: tuple[str, ...] | None = None

    def __post_init__(self):
        if self.resources is not None:
            names = sorted((resource_name(r) for r in self.resources), key=RESOURCES.index)
            object.__setattr__(self, "resources", tuple(names))


@dataclass(frozen=True)
class PlayMonopoly(Decision):
    """Take every card of one resource from all opponents. If left empty, you are asked."""

    resource: str | None = None

    def __post_init__(self):
        if self.resource is not None:
            object.__setattr__(self, "resource", resource_name(self.resource))


@dataclass(frozen=True)
class BankTrade(Decision):
    """Trade with the bank. ``rate`` (how many you give for 1) is filled in for you."""

    give: str
    want: str
    rate: int | None = field(default=None, compare=False)

    def __post_init__(self):
        object.__setattr__(self, "give", resource_name(self.give))
        object.__setattr__(self, "want", resource_name(self.want))


@dataclass(frozen=True)
class Discard(Decision):
    """The cards to throw away after a 7."""

    cards: dict

    def __post_init__(self):
        object.__setattr__(self, "cards", make_cards(self.cards))


@dataclass(frozen=True)
class MoveRobber(Decision):
    """Move the robber to a hex (0 to 18) and steal from ``victim`` (``None`` if nobody is there)."""

    hex: int
    victim: str | None = None

    def __post_init__(self):
        object.__setattr__(self, "victim", _player_name(self.victim))


@dataclass(frozen=True)
class SendMessage(Decision):
    """Say something, without doing anything.

    Attributes:
        text: what you say.
        to: who you are talking to, or None for the whole table. Everyone still hears it.
        private: only ``to`` can read it. Needs the ``private_messages`` game option.
    """

    text: str
    to: str | None = None
    private: bool = False

    def __post_init__(self):
        object.__setattr__(self, "to", _player_name(self.to))


@dataclass(frozen=True)
class ProposeTrade(Decision):
    """Offer a trade, from your point of view: you give ``give`` and receive ``want``.

    One side may be empty: giving cards away, or asking for them, if gifts are allowed.
    On another player's turn, the offer always goes to that player.

    Attributes:
        to: one player, or None to offer it to everyone.
    """

    give: dict
    want: dict
    to: str | None = None

    def __post_init__(self):
        object.__setattr__(self, "give", make_cards(self.give))
        object.__setattr__(self, "want", make_cards(self.want))
        object.__setattr__(self, "to", _player_name(self.to))


def GiveCards(cards: dict, to: str | None = None, **kwargs) -> ProposeTrade:
    """Give cards away for nothing, e.g. to pay a bribe. They still have to accept."""
    return ProposeTrade(give=cards, want={}, to=to, **kwargs)


@dataclass(frozen=True)
class Accept(Decision):
    """Accept the offer."""


@dataclass(frozen=True)
class Reject(Decision):
    """Reject the offer."""


@dataclass(frozen=True)
class Counter(Decision):
    """Answer an offer with a different one, from **your** point of view."""

    give: dict
    want: dict

    def __post_init__(self):
        object.__setattr__(self, "give", make_cards(self.give))
        object.__setattr__(self, "want", make_cards(self.want))


@dataclass(frozen=True)
class ChoosePartner(Decision):
    """Trade with this player: they accepted your offer, or you take their counter-offer."""

    player: str

    def __post_init__(self):
        object.__setattr__(self, "player", _player_name(self.player))


@dataclass(frozen=True)
class CancelOffer(Decision):
    """Walk away without trading."""


# ----- What agents are told -----


@dataclass(frozen=True)
class Offer:
    """A trade offer on the table, from the proposer's point of view.

    Attributes:
        id: number of this offer in the game.
        proposer: who made it.
        to: who can answer it.
        give: what the proposer gives.
        want: what the proposer receives.
        parent_id: the offer this one answers, if it is a counter-offer or a new version.
        round: 1 for the first offer of a negotiation. It goes up each time the active
            player makes a new offer.
    """

    id: int
    proposer: str
    to: tuple[str, ...]
    give: FrozenDict
    want: FrozenDict
    parent_id: int | None = None
    round: int = 1

    @property
    def is_gift(self) -> bool:
        """True if one side gives nothing."""
        return not self.give or not self.want

    def __str__(self) -> str:
        return f"{self.proposer} gives {show_cards(self.give)} for {show_cards(self.want)}"


@dataclass(frozen=True)
class Response:
    """One player's answer to your offer.

    Attributes:
        answer: ``"accept"``, ``"reject"`` or ``"counter"``.
        counter: their counter-offer (from their point of view), if they made one.
        message: what they said with it.
    """

    player: str
    answer: str
    counter: Offer | None = None
    message: str | None = None


@dataclass(frozen=True)
class Event:
    """Something that happened in the game.

    Attributes:
        time: position in the game's timeline, shared with messages. Something only some
            players can see gets the same number as the last thing everyone saw.
        turn: turn number (0 is the setup phase).
        type: for example ``"roll"``, ``"trade"`` or ``"steal"``. See docs/OBSERVATION.md.
        player: who did it.
        data: the details.
        visible_to: the only players who know about it, or None if everyone does.
    """

    time: int
    turn: int
    type: str
    player: str | None
    data: FrozenDict
    visible_to: tuple[str, ...] | None = None


@dataclass(frozen=True)
class Message:
    """Something a player said.

    Attributes:
        time: position in the game's timeline, as for events.
        to: who it was addressed to, or None for the whole table.
        private: if True, only the sender and ``to`` can see it.
        offer_id: the offer it was said about, if any.
        claims, promises: what the sender said it claims and promises, in the fixed form of
            catan/claims.py. None if they didn't say.
    """

    time: int
    turn: int
    sender: str
    text: str
    to: str | None = None
    private: bool = False
    offer_id: int | None = None
    claims: tuple | None = None
    promises: tuple | None = None


def show_cards(cards: Mapping) -> str:
    """``{"WOOD": 2, "ORE": 1}`` as ``"2 WOOD + 1 ORE"``."""
    return " + ".join(f"{n} {r}" for r, n in cards.items()) or "nothing"
