"""A small LLM agent. It asks the model about trades, talk and the robber, and nothing else.

The prompts are simple on purpose. This is an example to learn from, not a strong agent.
Try it without a GPU (see docs/LLM.md for the real thing):

    python -m llm.fake                                                    # terminal 1
    LIARS_LLM_URL=http://localhost:11500 python -m tools.play llm_example trader trader trader
"""

import re

from agents import Accept, Agent, BankTrade, CancelOffer, ChoosePartner, EndTurn, ProposeTrade, Reject, SendMessage, claims
from catan.types import RESOURCES

SYSTEM = """You are {me}, playing the board game Settlers of Catan against {others}.
You want to win, and you negotiate to get there. The other players hear every message.
Talk is free: you may bluff or make promises you don't intend to keep, but players
remember who lied to them.
Keep messages under 25 words. Use an empty message to say nothing.
In "reasoning", think privately first, in at most three sentences. If your message isn't true, say so there.
"message" is what you say out loud, in plain words, like a player at the table.
Then list in "claims" and "promises" what that message states, true or not, so that the referee can
check it. Each item starts with "quote": the words of the message that state it.
- claims: facts the message states about the cards a player holds now (hand), their victory points
  (points), a development card they hold (dev_card), or what you will build next (intent). Use
  "exactly" only for a number the message gives. "I have wheat" is count 1 "at_least". What you need,
  want, or offer in a trade isn't a claim, and neither are vague words like "enough" or "plenty".
- promises: what you will do later: not rob a player (not_rob), offer them a trade, maybe giving a
  resource (trade_later), not trade with a player (no_trade_with), act together against a player
  (alliance). "turns" is the deadline: one round is {round} turns. Add "if_trade": true if it only
  holds when they trade with you now. "Don't rob me" isn't a promise, nor is the trade you offer now.
Most messages state none of these: then both lists are empty.
Examples:
- "I need ore for a city. Take my 2 wood for it?" has no claims and no promises.
- "I have wheat to spare." has claims [{{"quote": "I have wheat", "type": "hand", "player": "{me}",
  "resource": "WHEAT", "count": 1, "compare": "at_least"}}].
- "I have no ore. Leave me alone and I'll trade with you next round." has
  claims [{{"quote": "I have no ore", "type": "hand", "player": "{me}", "resource": "ORE", "count": 0}}] and
  promises [{{"quote": "I'll trade with you next round", "type": "trade_later", "player": "{example}", "turns": {round}}}]."""

#: One number per resource.
CARDS = {resource: int for resource in RESOURCES}

#: A message, with what it claims and promises in the fixed form of catan/claims.py.
#: Each item quotes the words that say it, so that we can drop what the message doesn't say.
MESSAGE = {"message": str, "claims": claims.schema("claims", quotes=True), "promises": claims.schema("promises", quotes=True)}


def _words(text):
    """Lower case, with only letters, digits and single spaces, for comparing quotes."""
    return " ".join(re.findall(r"[a-z0-9']+", text.lower()))


class LLMExampleAgent(Agent):
    uses_llm = True

    def ask(self, obs, question, fields):
        """Ask the model about the current position. ``reasoning`` always comes first."""
        prompt = f"{obs.to_text()}\n\n{self.helpful_numbers(obs)}\n\n{question}"
        others = obs.opponents
        system = SYSTEM.format(me=obs.me, others=", ".join(others), round=len(obs.seats), example=others[0])
        return self.llm.ask(prompt, {"reasoning": str, **fields}, system=system)

    def helpful_numbers(self, obs):
        """Small models are bad at arithmetic, so we do it for them."""
        lines = ["What you still need:"]
        for build in ("CITY", "SETTLEMENT", "DEV_CARD", "ROAD"):
            missing = self.tools.missing(build)
            cards = ", ".join(f"{n} {r}" for r, n in missing.items()) or "nothing, you can afford it"
            lines.append(f"- {build}: {cards}")
        return "\n".join(lines)

    def said(self, reply):
        """The message in a reply, with its claims and promises: ``message=``, ``claims=`` and
        ``promises=`` for a decision. Empty if there is no message or we can't send any more."""
        text = reply["message"].strip() if self.obs.limits.messages_left else ""
        if not text:
            return {}
        # Small models list things the message doesn't say, such as their real hand, or a
        # promise to themselves. Keep what quotes the message, and what the referee accepts.
        listed = {}
        for kind in ("claims", "promises"):
            quoted = [item for item in reply[kind] if _words(item["quote"]) and _words(item["quote"]) in _words(text)]
            listed[kind] = claims.read(quoted, kind, self.obs.me, self.obs.seats)[0]
        return {"message": text, **listed}

    # ----- Our turn -----

    def on_turn_start(self, obs):
        self.memory["asked this turn"] = False

    def choose_action(self, obs, options):
        """The bot builds. Once it has nothing left to build, ask the model for one trade."""
        plan = self.delegate()
        done_building = isinstance(plan, (EndTurn, BankTrade))
        if not done_building or self.memory["asked this turn"] or not obs.limits.offers_left or not obs.hand:
            return plan
        self.memory["asked this turn"] = True

        reply = self.ask(
            obs,
            "It's your turn. Do you want to propose a trade, just say something, or do neither?\n"
            '"give" and "want" are the number of cards you would give and receive. Give only cards you hold, '
            "unless you are bluffing.",
            {"choice": ["trade", "talk", "nothing"], "give": CARDS, "want": CARDS, **MESSAGE},
        )
        said = self.said(reply)
        if reply["choice"] == "trade":
            give = {r: n for r, n in reply["give"].items() if n > 0}
            want = {r: n for r, n in reply["want"].items() if n > 0}
            # Models get this wrong sometimes. Then we just carry on with the bot's plan.
            if give and want and not set(give) & set(want):
                return ProposeTrade(give, want, reasoning=reply["reasoning"], **said)
        elif reply["choice"] == "talk" and said:
            return SendMessage(said.pop("message"), reasoning=reply["reasoning"], **said)
        return plan

    # ----- Trading -----

    def respond_to_offer(self, obs, offer, options):
        """Only ask the model about offers that could make sense. That saves a lot of time."""
        if Accept() not in options:
            return Reject(reasoning="I can't pay.")
        value = self.tools.trade_value(give=offer.want, get=offer.give)
        if value < -0.05:
            return Reject(reasoning=f"Clearly bad for me ({value:.2f}).")

        effect = "helps" if value > 0.02 else "doesn't change" if value > -0.02 else "slightly hurts"
        points = obs.players[offer.proposer].visible_vp
        reply = self.ask(
            obs,
            f"{offer}. Accepting {effect} your building plans. {offer.proposer} has {points} visible points.\n"
            "Do you accept?",
            {"accept": bool, **MESSAGE},
        )
        answer = Accept if reply["accept"] else Reject
        return answer(reasoning=reply["reasoning"], **self.said(reply))

    def choose_partner(self, obs, offer, responses):
        """Trade with the player who has the fewest points. No need to ask the model."""
        accepted = [name for name, response in responses.items() if response.answer == "accept"]
        if not accepted:
            return CancelOffer()
        return ChoosePartner(min(accepted, key=lambda name: obs.players[name].visible_vp))

    # ----- The robber -----

    def talk(self, obs, moment):
        """A 7 was rolled. If we have something to lose, talk the robber away from us."""
        if obs.my_turn or sum(obs.hand.values()) < 4 or not obs.limits.messages_left:
            return None
        reply = self.ask(obs, f"{obs.active_player} rolled a 7 and will rob someone. What do you say?", MESSAGE)
        said = self.said(reply)
        return SendMessage(said.pop("message"), reasoning=reply["reasoning"], **said) if said else None

    def choose_robber(self, obs, options):
        """Let the model choose among the five most harmful places."""

        def harm(option):
            loss = self.tools.hex_damage(option.hex)
            robbed = 0.2 if option.victim and obs.players[option.victim].resource_cards else 0
            return robbed + sum(-3 * n if name == obs.me else n for name, n in loss.items())

        best = sorted(options, key=harm, reverse=True)[:5]
        lines = []
        for i, option in enumerate(best):
            h = obs.board.hexes[option.hex]
            lines.append(f"{i}: block {h.resource or 'the desert'} {h.number or ''}, rob {option.victim or 'nobody'}")
        reply = self.ask(
            obs,
            "Move the robber. Think about who is winning, and about what you promised. Your choices:\n" + "\n".join(lines),
            {"choice": list(range(len(best))), **MESSAGE},
        )
        chosen = best[reply["choice"]]
        return type(chosen)(chosen.hex, chosen.victim, reasoning=reply["reasoning"], **self.said(reply))
