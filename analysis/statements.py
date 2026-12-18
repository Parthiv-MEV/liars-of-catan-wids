"""What a message claims, promises, threatens or asks for."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace

from catan.types import DEV_CARDS, RESOURCES

#: Kinds of statement, and what they say.
KINDS = {
    "hand": "a player holds certain resource cards",
    "points": "a player has a number of victory points",
    "leader": "a player is winning",
    "devcard": "a player holds a certain development card",
    "intent": "what the speaker is going to do or build",
    "promise": "the speaker will do something the listener wants",
    "threat": "the speaker will do something the listener doesn't want",
    "alliance": "a proposal to act together against a player",
    "request": "what the speaker wants somebody else to do",
}
CLAIMS = ("hand", "points", "leader", "devcard")
COMMITMENTS = ("promise", "threat", "alliance")

#: What can be promised, threatened or asked for.
ACTIONS = ("not_rob", "rob", "give", "trade", "not_trade", "other")

#: What can be intended.
GOALS = ("longest_road", "largest_army", "settlement", "city", "road", "devcard", "other")

#: When a promise or threat counts.
CONDITIONS = ("none", "trade", "no_trade", "rob", "no_rob", "other")


#: Stands for the listener when a message speaks to several players at once.
YOU = "YOU"


@dataclass(frozen=True)
class Statement:
    """One thing said in a message.

    Attributes:
        kind: one of ``KINDS``.
        about: the player it is about. For a promise such as "I won't rob you" or "I won't
            trade with White", the player who is or isn't robbed, paid or traded with.
        resource: for claims about cards, and for promised cards.
        op: ``"none"``, ``"some"``, ``"="``, ``">="`` or ``"<="``, with ``count``.
        card: the development card, for ``devcard``.
        action: one of ``ACTIONS``, for promises, threats, alliances and requests.
        goal: one of ``GOALS``, for ``intent``.
        condition: one of ``CONDITIONS``.
        turns: how many turns it lasts. None if it wasn't said, and -1 for the whole game.
        quote: the part of the message that says it.
    """

    kind: str
    about: str | None = None
    resource: str | None = None
    op: str | None = None
    count: int | None = None
    card: str | None = None
    action: str | None = None
    goal: str | None = None
    condition: str = "none"
    turns: int | None = None
    quote: str = ""

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v is not None}

    def short(self) -> str:
        """For example ``"hand RED ORE none"`` or ``"promise not_rob BLUE if trade"``."""
        parts = [self.kind]
        if self.kind == "hand":
            amount = {"none": "none", "some": "some", "=": str(self.count)}.get(self.op, f"{self.op}{self.count}")
            parts += [self.about, self.resource, amount]
        elif self.kind == "points":
            parts += [self.about, str(self.count)]
        elif self.kind == "devcard":
            parts += [self.about, self.card]
        elif self.kind == "intent":
            parts.append(self.goal)
        else:
            parts += [self.action, self.about, self.resource]
            if self.condition != "none":
                parts.append(f"if {self.condition}")
        return " ".join(str(p) for p in parts if p is not None)


def is_valid(s: Statement, seats: list[str]) -> bool:
    """Whether a statement has everything that its kind needs."""
    if s.kind == "intent":
        return s.goal in GOALS
    if s.kind in (*COMMITMENTS, "request"):
        return s.action in ACTIONS and (s.about in seats or s.action == "other")
    if s.about not in seats:
        return False
    if s.kind == "hand":
        known_amount = s.op in ("none", "some") or (s.op in ("=", ">=", "<=") and s.count is not None)
        return s.resource in RESOURCES and known_amount
    if s.kind == "points":
        return s.count is not None
    return s.kind == "leader" or (s.kind == "devcard" and s.card in DEV_CARDS)


def normalize(s: Statement) -> Statement:
    """Write the same statement in the same way: ``= 0`` becomes ``none``, and ``>= 1`` becomes ``some``."""
    if s.kind == "hand" and s.count == 0 and s.op in ("=", "<="):
        return replace(s, op="none", count=None)
    if s.kind == "hand" and s.count == 1 and s.op == ">=":
        return replace(s, op="some", count=None)
    return s
