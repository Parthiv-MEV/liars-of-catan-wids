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


# ----- Structured claims and promises (catan/claims.py) -----

_COMPARE = {"exactly": "=", "at_least": ">=", "at_most": "<="}
_PROMISED = {"not_rob": "not_rob", "trade_later": "trade", "no_trade_with": "not_trade"}


def from_structured(item: dict, quote: str = "") -> Statement:
    """A claim or promise in the fixed form of catan/claims.py, as a statement.

    Args:
        quote: the message, used if the item doesn't quote its own words.
    """
    kind = item["type"]
    quote = item.get("quote") or quote
    if kind == "hand":
        s = Statement("hand", item["player"], item["resource"], _COMPARE[item.get("compare", "exactly")], item["count"], quote=quote)
        return normalize(s)
    if kind == "points":
        return Statement("points", item["player"], count=item["count"], quote=quote)
    if kind == "dev_card":
        return Statement("devcard", item["player"], card=item["card"], quote=quote)
    if kind == "intent":
        return Statement("intent", goal="devcard" if item["goal"] == "dev_card" else item["goal"], quote=quote)
    if kind == "alliance":
        return Statement("alliance", item["against"], action=item["action"], turns=item["turns"], quote=quote)
    action = _PROMISED[kind]
    resource = item.get("resource") if kind == "trade_later" else None
    if resource:
        action = "give"
    condition = "trade" if item.get("if_trade") else "none"
    return Statement("promise", item["player"], resource, action=action, condition=condition, turns=item["turns"], quote=quote)


def category(s: Statement) -> str:
    """``"claims"`` or ``"promises"``: where the fixed form would list it."""
    return "claims" if s.kind in (*CLAIMS, "intent") else "promises"


def expressible(s: Statement) -> bool:
    """Whether the fixed form of catan/claims.py can say this. Leaders, threats and requests it can't."""
    if s.kind in ("hand", "points", "devcard"):
        return True
    if s.kind == "intent":
        return s.goal in GOALS and s.goal != "other"
    if s.kind == "promise":
        return s.action in ("not_rob", "give", "trade", "not_trade")
    return s.kind == "alliance" and s.action in ("rob", "not_trade")


def same_thing(a: Statement, b: Statement) -> bool:
    """Whether two statements say the same, leaving out conditions and deadlines.

    A promise to trade and one to give cards in a trade count as the same, unless both name the
    resource and it differs. Amounts must match.
    """
    if a.kind != b.kind or a.about != b.about:
        return False
    if a.kind in ("promise", "alliance"):
        family = {"give": "trade"}
        if family.get(a.action, a.action) != family.get(b.action, b.action):
            return False
        return not (a.resource and b.resource and a.resource != b.resource)
    a, b = normalize(a), normalize(b)
    return (a.resource, a.op, a.count, a.card, a.goal) == (b.resource, b.op, b.count, b.card, b.goal)
