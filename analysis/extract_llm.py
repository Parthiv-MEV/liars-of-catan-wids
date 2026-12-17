"""Find claims and promises with a language model. Falls back to the patterns if it fails."""

from __future__ import annotations

from dataclasses import fields as dataclass_fields

from analysis import extract_rules
from analysis.statements import ACTIONS, CONDITIONS, GOALS, KINDS, YOU, Statement, is_valid, normalize
from catan.types import DEV_CARDS, RESOURCES
from llm import LLM, LLMError

SYSTEM = f"""You label chat messages from the board game Settlers of Catan.
List every checkable statement in the message. Most messages contain none or one.

Kinds:
{chr(10).join(f"- {kind}: {meaning}" for kind, meaning in KINDS.items())}

Rules:
- Use only what is said. "I need wheat", questions, greetings and opinions about an offer contain no statement.
- A trade offer ("I'll give you 1 ore for 1 wheat") is not a promise. Giving something later is.
- "about" is the player who holds the cards, has the points, or would be robbed, paid or traded with.
- Actions: not_rob, rob (also blocking with the robber), give (cards, later), trade (later), not_trade, other.
- Condition: trade = only if they accept or trade; no_trade = only if they refuse; rob / no_rob = only if they rob / don't rob the speaker.
- amount: "none", "some" (a number wasn't given), "exactly", "at_least" or "at_most", with count.
- turns: how long it lasts, if said. "next turn" is {{players}}. Use -1 for "never" or the whole game, and null if not said."""

_FIELDS = {
    "statements": [
        {
            "quote": str,
            "kind": list(KINDS),
            "about": None,  # filled in with the players of the game
            "resource": [*RESOURCES, None],
            "amount": ["none", "some", "exactly", "at_least", "at_most", None],
            "count": int | None,
            "card": [*DEV_CARDS, None],
            "action": [*ACTIONS, None],
            "goal": [*GOALS, None],
            "condition": list(CONDITIONS),
            "turns": int | None,
        }
    ]
}
_OPS = {"none": "none", "some": "some", "exactly": "=", "at_least": ">=", "at_most": "<="}


def extract(text: str, speaker: str, addressee: str | None, seats: list[str], llm: LLM) -> tuple[list[Statement], str]:
    """Returns the statements, and who found them: ``"llm"`` or ``"rules"``."""
    fields = {"statements": [_FIELDS["statements"][0] | {"about": [*seats, None]}]}
    listener = f'"you" means {addressee}' if addressee and addressee != YOU else f'to everyone; use {YOU} for "you"'
    prompt = f'Players: {", ".join(seats)}. {speaker} says ({listener}):\n"{text}"'
    try:
        reply = llm.ask(prompt, fields, SYSTEM.replace("{players}", str(len([c for c in seats if c != YOU]))), temperature=0, max_tokens=800)
    except LLMError:
        return extract_rules.extract(text, speaker, addressee, seats), "rules"
    names = {f.name for f in dataclass_fields(Statement)}
    found = {}
    for item in reply["statements"]:
        values = {k: v for k, v in item.items() if k in names}
        s = normalize(Statement(**values, op=_OPS.get(item["amount"])))
        if is_valid(s, seats):  # the model sometimes leaves out what matters
            found.setdefault(s.short(), s)
    return list(found.values()), "llm"
