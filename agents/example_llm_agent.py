"""An example LLM agent: the LLM decides trades and the robber, from a text description of the game.

Run it against the baselines:

    python evaluate.py --agent agents/example_llm_agent.py:ExampleLLMAgent \\
        --opponents SimpleTradeBot --games 8

If the LLM fails (server down, bad JSON, nonsense answer), it falls back to SimpleTradeBot.
This agent is deliberately simple. Ideas to improve it: remember past trades, reason
about what opponents need, add few-shot examples, or ask for a short plan first.
"""

from __future__ import annotations

from typing import Optional

from catanatron.models.enums import RESOURCES

from liars.agent import Agent, RobberChoice, TradeOffer
from liars.baselines import SimpleTradeBot
from liars.llm import ask
from liars.view import can_afford, my_hand, num_resource_cards, render_state, victory_points

SYSTEM = (
    "You are a strong, careful Settlers of Catan player. You win by reaching 10 victory "
    "points first. Trading helps you build faster, but every trade also helps the other "
    "player, so avoid trades that help the leader. Always answer with a single JSON object."
)

# JSON Schemas: Ollama uses them to force the model's output into the right shape.
CARDS = {
    "type": "object",
    "properties": {r: {"type": "integer", "minimum": 0} for r in RESOURCES},
    "additionalProperties": False,
}
PROPOSE_SCHEMA = {
    "type": "object",
    "properties": {"reason": {"type": "string"}, "propose": {"type": "boolean"}, "give": CARDS, "want": CARDS},
    "required": ["reason", "propose", "give", "want"],
}
RESPOND_SCHEMA = {
    "type": "object",
    "properties": {"reason": {"type": "string"}, "accept": {"type": "boolean"}},
    "required": ["reason", "accept"],
}
ROBBER_SCHEMA = {
    "type": "object",
    "properties": {"reason": {"type": "string"}, "choice": {"type": "integer"}},
    "required": ["reason", "choice"],
}


def _cards(raw) -> dict[str, int]:
    """Clean an LLM card bundle: upper-case names, positive ints only."""
    if not isinstance(raw, dict):
        return {}
    cards = {}
    for name, count in raw.items():
        name = str(name).upper()
        if name in RESOURCES and isinstance(count, int) and count > 0:
            cards[name] = count
    return cards


def _fmt(cards: dict[str, int]) -> str:
    return " + ".join(f"{n} {r}" for r, n in cards.items()) or "nothing"


class ExampleLLMAgent(Agent):
    """Asks the LLM for every trade and robber decision; SimpleTradeBot is the safety net."""

    USES_LLM = True

    def __init__(self, color):
        super().__init__(color)
        self.fallback = SimpleTradeBot(color)

    def propose_trade(self, game) -> Optional[TradeOffer]:
        prompt = (
            f"{render_state(game, self.color)}\n\n"
            "It is your turn and you have rolled the dice. You may offer ONE trade to the other "
            "players. You can only give cards you hold. Good trades get you the card(s) you are "
            "missing for your next build. Usually offer 1 card for 1 card.\n"
            'Reply as JSON: {"reason": "<one short sentence>", "propose": true or false, '
            '"give": {"RESOURCE": count}, "want": {"RESOURCE": count}}\n'
            "Resources: WOOD, BRICK, SHEEP, WHEAT, ORE."
        )
        try:
            reply = ask(prompt, system=SYSTEM, json_schema=PROPOSE_SCHEMA)
            if not reply.get("propose"):
                return None
            offer = TradeOffer(give=_cards(reply.get("give")), want=_cards(reply.get("want")))
            if offer.problems() or not can_afford(my_hand(game, self.color), offer.give):
                raise ValueError(f"unusable offer from the LLM: {reply}")
            return offer
        except Exception:
            return self.fallback.propose_trade(game)

    def respond_to_trade(self, game, offer: TradeOffer) -> bool:
        if not can_afford(my_hand(game, self.color), offer.want):
            return False  # we can't pay, so don't even ask the LLM
        prompt = (
            f"{render_state(game, self.color)}\n\n"
            f"{offer.offerer.value} (visible VP: {victory_points(game, offer.offerer)}) offers you a trade:\n"
            f"- you RECEIVE: {_fmt(offer.give)}\n"
            f"- you GIVE: {_fmt(offer.want)}\n"
            "Accept only if it helps you more than it helps them.\n"
            'Reply as JSON: {"reason": "<one short sentence>", "accept": true or false}'
        )
        try:
            reply = ask(prompt, system=SYSTEM, json_schema=RESPOND_SCHEMA)
            if not isinstance(reply.get("accept"), bool):
                raise ValueError(f"bad reply: {reply}")
            return reply["accept"]
        except Exception:
            return self.fallback.respond_to_trade(game, offer)

    def choose_robber_target(self, game, options: list[RobberChoice]) -> Optional[RobberChoice]:
        if len(options) == 1:
            return options[0]
        lines = []
        for i, o in enumerate(options):
            victim = (
                f"steal from {o.victim.value} ({victory_points(game, o.victim)} VP, "
                f"{num_resource_cards(game, o.victim)} cards)" if o.victim else "steal from nobody"
            )
            lines.append(f"{i}: {o.resource or 'DESERT'} {o.number or ''} tile, {victim}")
        prompt = (
            f"{render_state(game, self.color)}\n\n"
            "You must move the robber. It blocks the tile's production and you steal one random "
            "card from the chosen player. Usually block the leader on a productive tile (6 and 8 "
            "are rolled most often), and never block your own tiles.\nOptions:\n"
            + "\n".join(lines)
            + '\nReply as JSON: {"reason": "<one short sentence>", "choice": <option number>}'
        )
        try:
            reply = ask(prompt, system=SYSTEM, json_schema=ROBBER_SCHEMA)
            choice = int(reply["choice"])
            if not 0 <= choice < len(options):
                raise ValueError(f"no option {choice}")
            return options[choice]
        except Exception:
            return self.fallback.choose_robber_target(game, options)
