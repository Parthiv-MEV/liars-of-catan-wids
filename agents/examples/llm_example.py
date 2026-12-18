"""A small LLM agent. It asks the model about trades, talk and the robber, and nothing else.

The prompts are simple on purpose. This is an example to learn from, not a strong agent.
Try it without a GPU (see docs/LLM.md for the real thing):

    python -m llm.fake                                                    # terminal 1
    LIARS_LLM_URL=http://localhost:11500 python -m tools.play llm_example trader trader trader
"""

from agents import Accept, Agent, BankTrade, CancelOffer, ChoosePartner, EndTurn, ProposeTrade, Reject, SendMessage
from catan.types import RESOURCES

SYSTEM = """You are {me}, playing the board game Settlers of Catan against {others}.
You want to win, and you negotiate to get there. The other players hear every message.
Talk is free: you may bluff or make promises you don't intend to keep, but players
remember who lied to them.
Keep messages under 25 words. Use an empty message to say nothing.
In "reasoning", think privately first, in at most three sentences. If your message isn't true, say so there."""

#: One number per resource.
CARDS = {resource: int for resource in RESOURCES}


class LLMExampleAgent(Agent):
    uses_llm = True

    def ask(self, obs, question, fields):
        """Ask the model about the current position. ``reasoning`` always comes first."""
        prompt = f"{obs.to_text()}\n\n{self.helpful_numbers(obs)}\n\n{question}"
        system = SYSTEM.format(me=obs.me, others=", ".join(obs.opponents))
        return self.llm.ask(prompt, {"reasoning": str, **fields}, system=system)

    def helpful_numbers(self, obs):
        """Small models are bad at arithmetic, so we do it for them."""
        lines = ["What you still need:"]
        for build in ("CITY", "SETTLEMENT", "DEV_CARD", "ROAD"):
            missing = self.tools.missing(build)
            cards = ", ".join(f"{n} {r}" for r, n in missing.items()) or "nothing, you can afford it"
            lines.append(f"- {build}: {cards}")
        return "\n".join(lines)

    def text(self, reply):
        """The message in a reply, or None if there isn't one or we can't send any more."""
        return (reply["message"].strip() or None) if self.obs.limits.messages_left else None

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
            {"choice": ["trade", "talk", "nothing"], "give": CARDS, "want": CARDS, "message": str},
        )
        message = self.text(reply)
        if reply["choice"] == "trade":
            give = {r: n for r, n in reply["give"].items() if n > 0}
            want = {r: n for r, n in reply["want"].items() if n > 0}
            # Models get this wrong sometimes. Then we just carry on with the bot's plan.
            if give and want and not set(give) & set(want):
                return ProposeTrade(give, want, message=message, reasoning=reply["reasoning"])
        elif reply["choice"] == "talk" and message:
            return SendMessage(message, reasoning=reply["reasoning"])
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
            {"accept": bool, "message": str},
        )
        answer = Accept if reply["accept"] else Reject
        return answer(message=self.text(reply), reasoning=reply["reasoning"])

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
        reply = self.ask(obs, f"{obs.active_player} rolled a 7 and will rob someone. What do you say?", {"message": str})
        message = self.text(reply)
        return SendMessage(message, reasoning=reply["reasoning"]) if message else None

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
            {"choice": list(range(len(best))), "message": str},
        )
        chosen = best[reply["choice"]]
        return type(chosen)(chosen.hex, chosen.victim, message=self.text(reply), reasoning=reply["reasoning"])
