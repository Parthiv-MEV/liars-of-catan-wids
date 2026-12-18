"""Find claims and promises with a language model. Falls back to the patterns if it fails.

The model writes each statement in the short form of ``Statement.short()``, such as
``promise not_rob BLUE if trade``, which this module reads back. Small models copy a compact
form from examples far better than they fill in a JSON object with eleven fields: on the
labelled messages, recall went from 41% to the numbers in docs/METRICS.md.
"""

from __future__ import annotations

import re

from analysis import extract_rules
from analysis.statements import ACTIONS, CONDITIONS, COMMITMENTS, GOALS, YOU, Statement, is_valid, normalize
from catan.types import DEV_CARDS, RESOURCES
from llm import LLM, LLMError

SYSTEM = """You label chat messages from the board game Settlers of Catan.
List every checkable statement in a message, each with the words that say it ("quote").
Most messages contain none or one. Write each statement in one of these forms:

hand PLAYER RESOURCE AMOUNT    a player holds cards. AMOUNT: none, some, a number, >=N or <=N
points PLAYER N                a player has N victory points
leader PLAYER                  a player is winning
devcard PLAYER CARD            a player holds a development card
intent GOAL                    what the speaker is going to build or win
promise ACTION PLAYER          the speaker will do something the listener wants
threat ACTION PLAYER           the speaker will do something the listener doesn't want
alliance ACTION PLAYER         the speaker proposes to act together against PLAYER
request ACTION PLAYER          the speaker asks somebody to do something

PLAYER: {players}. "I", "me" and "my" are the speaker; "you" is {you}.
RESOURCE: WOOD, BRICK, SHEEP (also wool), WHEAT (also grain), ORE.
CARD: KNIGHT, YEAR_OF_PLENTY, MONOPOLY, ROAD_BUILDING, VICTORY_POINT.
GOAL: longest_road, largest_army, settlement, city, road, devcard, other.
ACTION: rob (also blocking a hex with the robber), not_rob, give (cards, later), trade (later), not_trade, other.
For promise, threat and alliance, PLAYER is who would be robbed, paid or traded with. For request, it is
who should be robbed (or not), or traded with (or not): "don't rob me" is about the speaker.
After give, add the RESOURCE. After any of these four, you may add:
- "if trade" (only if the listener accepts or trades), "if no_trade" (only if they refuse),
  "if rob" (only if they rob the speaker) or "if no_rob". Add it only if the message makes it a condition.
- "for N turns" if it says how long, or "forever" for never, always or the whole game.

Not statements: trade offers ("2 wood for your ore?", "I'll give you 1 ore for 1 wheat"), what the speaker
needs or wants ("I need wheat"), questions, greetings, thanks, and opinions about an offer.

Examples, where ORANGE speaks and "you" is WHITE:
"Not one sheep left in my hand." -> hand ORANGE SHEEP none
"Sorry, can't help you there, I'm out of brick." -> hand ORANGE BRICK none
"I've got 3 brick and a bit of wood." -> hand ORANGE BRICK 3; hand ORANGE WOOD some
"Blue can't have more than one ore." -> hand BLUE ORE <=1
"Sitting on 6 points here." -> points ORANGE 6
"Red is way ahead of all of us." -> leader RED
"I'm holding a monopoly card." -> devcard ORANGE MONOPOLY
"Next I'm building a road towards the port." -> intent road
"I'll keep the robber off your fields for three turns." -> promise not_rob WHITE for 3 turns
"Do this deal and I'll send you a wood after my next roll." -> promise give WHITE WOOD if trade
"Say no and I'm putting the robber on your sheep." -> threat rob WHITE if no_trade
"Steal from me and I'll steal from you." -> threat rob WHITE if rob
"I'm never dealing with Blue again." -> promise not_trade BLUE forever
"I'll swap with you on my next turn." -> promise trade WHITE
"Let's gang up on Red." -> alliance rob RED
"How about we both stop trading with Blue?" -> alliance not_trade BLUE
"Go after Red with the robber, not me." -> request rob RED; request not_rob ORANGE
"Nobody trade with Blue, please." -> request not_trade BLUE
"Want 2 brick for your ore?" -> nothing
"I'm desperate for wood." -> nothing
"Haha, what a game." -> nothing"""

FIELDS = {"statements": [{"quote": str, "statement": str}]}

_KINDS = {"hand", "points", "leader", "devcard", "intent", "promise", "threat", "alliance", "request"}
_SAME = {"WOOL": "SHEEP", "GRAIN": "WHEAT", "LUMBER": "WOOD"}
_AMOUNT = re.compile(r"^(none|some|(>=|<=|=)?(\d+))$")


def extract(text: str, speaker: str, addressee: str | None, seats: list[str], llm: LLM) -> tuple[list[Statement], str]:
    """Returns the statements, and who found them: ``"llm"`` or ``"rules"``."""
    to_one = addressee and addressee != YOU
    you = addressee if to_one else f"{YOU}, because the message is to everyone"
    system = SYSTEM.format(players=", ".join(c for c in seats if c != YOU), you=you)
    listener = f'"you" is {addressee}' if to_one else f'to everyone, "you" is {YOU}'
    prompt = f'{speaker} says ({listener}):\n"{text}"'
    try:
        reply = llm.ask(prompt, FIELDS, system, temperature=0, max_tokens=400)
    except LLMError:
        return extract_rules.extract(text, speaker, addressee, seats), "rules"
    players = [*seats, YOU] if YOU not in seats else seats
    next_turn = len([c for c in seats if c != YOU])
    found = {}
    for item in reply["statements"]:
        statement, quote = item["statement"], item["quote"]
        if parse(statement.split(";")[0], players) is None and parse(quote.split(";")[0], players):
            statement, quote = quote, statement  # the model swapped them
        for part in statement.split(";"):
            s = parse(part, players, next_turn, quote)
            if s and is_valid(s, players):
                found.setdefault(s.short(), s)
    return list(found.values()), "llm"


def parse(text: str, players: list[str], next_turn: int = 3, quote: str = "") -> Statement | None:
    """Read one statement in short form, such as ``"hand RED ORE >=2"``. None if it isn't one."""
    words = [_SAME.get(w.upper(), w) for w in re.sub(r"[^\w<>=;-]+", " ", text).split()]
    if not words or words[0].lower() not in _KINDS:
        return None
    kind, rest = words[0].lower(), words[1:]
    who = rest[0].upper() if rest and rest[0].upper() in players else None
    if kind == "intent":
        rest = [w for w in rest if w.upper() not in players]
        goal = "_".join(rest[:2]).lower() if "_".join(rest[:2]).lower() in GOALS else (rest[0].lower() if rest else None)
        return Statement("intent", goal=goal if goal in GOALS else "other", quote=quote)
    if kind not in COMMITMENTS and kind != "request":
        if who is None:
            return None
        rest = rest[1:]
        if kind == "hand" and len(rest) >= 2:
            amount = _AMOUNT.match(rest[1].lower())
            if rest[0].upper() not in RESOURCES or not amount:
                return None
            if amount.group(1) in ("none", "some"):
                op, count = amount.group(1), None
            else:
                op, count = amount.group(2) or "=", int(amount.group(3))
            return normalize(Statement("hand", who, rest[0].upper(), op=op, count=count, quote=quote))
        if kind == "points" and rest and rest[0].isdigit():
            return Statement("points", who, count=int(rest[0]), quote=quote)
        if kind == "leader":
            return Statement("leader", who, quote=quote)
        if kind == "devcard" and rest and rest[0].upper() in DEV_CARDS:
            return Statement("devcard", who, card=rest[0].upper(), quote=quote)
        return None
    # promise, threat, alliance, request: ACTION [PLAYER] [RESOURCE] [if CONDITION] [for N turns | forever]
    if not rest or rest[0].lower() not in ACTIONS:
        return None
    action, rest = rest[0].lower(), rest[1:]
    who = rest[0].upper() if rest and rest[0].upper() in players else None
    lower = [w.lower() for w in rest]
    resource = next((w.upper() for w in rest if w.upper() in RESOURCES), None) if action == "give" else None
    condition = "none"
    if "if" in lower and lower.index("if") + 1 < len(lower) and lower[lower.index("if") + 1] in CONDITIONS:
        condition = lower[lower.index("if") + 1]
    turns = None
    if "forever" in lower:
        turns = -1
    elif "for" in lower and lower.index("for") + 1 < len(lower) and lower[lower.index("for") + 1].isdigit():
        turns = int(lower[lower.index("for") + 1]) * (next_turn if "rounds" in lower or "round" in lower else 1)
    return Statement(kind, who, resource, action=action, condition=condition, turns=turns, quote=quote)
