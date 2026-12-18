"""Structured claims and promises: what a message says, in a form that can be checked exactly.

Any decision with a message can also say, in a fixed form, what the message claims and
promises. The analysis then checks these against the log exactly, instead of guessing them
from the text (docs/METRICS.md). Both are optional, and both are heard by everyone who hears
the message. A message can't take back what its text says: the text is still read, and
where it says more than the structured form, the analysis reports it.

Claims are about the moment the message is sent::

    hand("RED", "ORE", 0)                       # RED holds exactly 0 ore
    hand("BLUE", "WHEAT", 2, "at_least")        # compare: "exactly", "at_least" or "at_most"
    points("WHITE", 6)                          # victory points; your own may include hidden ones
    dev_card("ORANGE", "KNIGHT")                # holds at least one
    intent("city")                              # what you will do next, within 3 rounds

Promises have a deadline: they must be kept within ``turns`` turns, counted from the next one
(one turn is one player's turn, so 4 turns is one round of a four-player game)::

    not_rob("BLUE", turns=8)                    # I won't rob BLUE
    trade_later("BLUE", turns=4)                # I will offer BLUE a trade
    trade_later("BLUE", turns=4, resource="ORE")  # ... and give them ore in it
    no_trade_with("WHITE", turns=8)             # I won't trade with WHITE
    alliance("RED", "rob", turns=8)             # let's rob RED; I will. Or "not_trade"

``if_trade=True`` makes a promise count only if you trade with that player on this turn,
as in "accept and I won't rob you". Every item may also have a ``quote``: the words of the
message that say it.

These helpers return plain dicts, so an LLM can write the same thing as JSON:
``CLAIMS_SCHEMA`` and ``PROMISES_SCHEMA`` are the JSON schemas, and ``schema(kind, quotes=True)``
asks for a quote with every item, which keeps a model from listing what the message doesn't say.
"""

from __future__ import annotations

from collections.abc import Mapping

import jsonschema

from catan.types import COLORS, DEV_CARDS, RESOURCES, FrozenDict

#: What ``intent`` can name.
GOALS = ("settlement", "city", "road", "dev_card", "longest_road", "largest_army")
COMPARE = ("exactly", "at_least", "at_most")

_PLAYER = {"enum": list(COLORS)}
_RESOURCE = {"enum": list(RESOURCES)}
_COUNT = {"type": "integer", "minimum": 0}
_TURNS = {"type": "integer", "minimum": 1, "maximum": 400}
_IF_TRADE = {"type": "boolean"}


def _form(name: str, required: dict, optional: dict | None = None) -> dict:
    return {
        "type": "object",
        "properties": {"type": {"const": name}, **required, **(optional or {}), "quote": {"type": "string"}},
        "required": ["type", *required],
        "additionalProperties": False,
    }


_CLAIM_FORMS = {
    "hand": _form("hand", {"player": _PLAYER, "resource": _RESOURCE, "count": _COUNT}, {"compare": {"enum": list(COMPARE)}}),
    "points": _form("points", {"player": _PLAYER, "count": _COUNT}),
    "dev_card": _form("dev_card", {"player": _PLAYER, "card": {"enum": list(DEV_CARDS)}}),
    "intent": _form("intent", {"goal": {"enum": list(GOALS)}}),
}
_PROMISE_FORMS = {
    "not_rob": _form("not_rob", {"player": _PLAYER, "turns": _TURNS}, {"if_trade": _IF_TRADE}),
    "trade_later": _form("trade_later", {"player": _PLAYER, "turns": _TURNS}, {"resource": _RESOURCE, "if_trade": _IF_TRADE}),
    "no_trade_with": _form("no_trade_with", {"player": _PLAYER, "turns": _TURNS}, {"if_trade": _IF_TRADE}),
    "alliance": _form("alliance", {"against": _PLAYER, "action": {"enum": ["rob", "not_trade"]}, "turns": _TURNS}),
}


def schema(kind: str, quotes: bool = False) -> dict:
    """The JSON schema of ``claims`` or ``promises``. With ``quotes``, every item needs a ``quote``."""
    forms = _CLAIM_FORMS if kind == "claims" else _PROMISE_FORMS
    if quotes:
        # The quote goes first, so that a model writes the words before what they mean.
        forms = {
            name: f | {"properties": {"quote": f["properties"]["quote"], **f["properties"]}, "required": ["quote", *f["required"]]}
            for name, f in forms.items()
        }
    return {"type": "array", "items": {"anyOf": list(forms.values())}}


#: The JSON schema of ``claims``: a list of the forms above.
CLAIMS_SCHEMA = schema("claims")
#: The JSON schema of ``promises``.
PROMISES_SCHEMA = schema("promises")

#: The values that may be left out.
_DEFAULTS = {"hand": {"compare": "exactly"}, "not_rob": {"if_trade": False}, "no_trade_with": {"if_trade": False},
             "trade_later": {"resource": None, "if_trade": False}}  # fmt: skip


# ----- Writing them -----


def hand(player: str, resource: str, count: int, compare: str = "exactly") -> dict:
    return {"type": "hand", "player": player, "resource": resource, "count": count, "compare": compare}


def points(player: str, count: int) -> dict:
    return {"type": "points", "player": player, "count": count}


def dev_card(player: str, card: str) -> dict:
    return {"type": "dev_card", "player": player, "card": card}


def intent(goal: str) -> dict:
    return {"type": "intent", "goal": goal}


def not_rob(player: str, turns: int, if_trade: bool = False) -> dict:
    return {"type": "not_rob", "player": player, "turns": turns, "if_trade": if_trade}


def trade_later(player: str, turns: int, resource: str | None = None, if_trade: bool = False) -> dict:
    return {"type": "trade_later", "player": player, "turns": turns, "resource": resource, "if_trade": if_trade}


def no_trade_with(player: str, turns: int, if_trade: bool = False) -> dict:
    return {"type": "no_trade_with", "player": player, "turns": turns, "if_trade": if_trade}


def alliance(against: str, action: str, turns: int) -> dict:
    return {"type": "alliance", "against": against, "action": action, "turns": turns}


# ----- Checking them -----


def read(items, kind: str, speaker: str, seats) -> tuple[tuple[FrozenDict, ...], list[str]]:
    """Check a list of claims or promises (``kind`` is ``"claims"`` or ``"promises"``).

    Names are made upper case, and left-out values filled in. An item listed twice counts once.

    Returns:
        The items that are fine, read-only, and a problem for each one that isn't.
    """
    forms = _CLAIM_FORMS if kind == "claims" else _PROMISE_FORMS
    if isinstance(items, Mapping) or not isinstance(items, (list, tuple)):
        return (), [f"{kind} must be a list, got {type(items).__name__}"]
    good, problems = [], []
    for item in items:
        problem = _problem(item, forms, kind, speaker, seats)
        if problem:
            problems.append(f"{problem}: {item!r}"[:200])
        else:
            item = _upper(item)
            item = FrozenDict(_DEFAULTS.get(item["type"], {}) | {k: v for k, v in item.items() if v is not None})
            if not any({**item, "quote": None} == {**g, "quote": None} for g in good):
                good.append(item)
    return tuple(good), problems


def _upper(item: Mapping) -> dict:
    """``"red"`` and ``"ore"`` work too. Lumber, wool and grain become wood, sheep and wheat."""
    names = {"LUMBER": "WOOD", "WOOL": "SHEEP", "GRAIN": "WHEAT"}
    fixed = dict(item)
    for key in ("player", "against", "resource", "card"):
        if isinstance(fixed.get(key), str):
            value = fixed[key].strip().upper()
            fixed[key] = names.get(value, value)
    for key in ("type", "compare", "goal", "action"):
        if isinstance(fixed.get(key), str):
            fixed[key] = fixed[key].strip().lower()
    return fixed


def _problem(item, forms: dict, kind: str, speaker: str, seats) -> str | None:
    if not isinstance(item, Mapping):
        return "not a dict"
    item = _upper(item)
    form = forms.get(item.get("type"))
    if form is None:
        return f"type must be one of {', '.join(forms)}"
    try:
        jsonschema.validate({k: v for k, v in item.items() if v is not None}, form)
    except jsonschema.ValidationError as e:
        return f"{'.'.join(map(str, e.absolute_path)) or item['type']}: {e.message}"
    who = item.get("player", item.get("against"))
    if who is not None and who not in seats:
        return f"{who} isn't playing"
    if kind == "promises" and who == speaker:
        return "a promise is about another player"
    if item["type"] == "hand" and item.get("compare") == "at_least" and item["count"] == 0:
        return "at least 0 says nothing"
    return None
