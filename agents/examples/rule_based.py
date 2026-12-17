"""A small rule-based agent that shows how to use the interface.

It places its settlements, trades, talks, moves the robber and keeps its promises by
simple rules, and leaves the rest to the bot. It doesn't lie. Try it:

    python -m tools.play rule_based F F trader
"""

from agents import Accept, Agent, BuildCity, BuildSettlement, CancelOffer, ChoosePartner, EndTurn, ProposeTrade, Reject

# How long a promise lasts, in turns. Four turns is once around the table.
PROMISE_LENGTH = 8


class RuleBasedAgent(Agent):
    def on_game_start(self, obs):
        # self.memory is a dict. Here: player -> the last turn on which we won't rob them.
        self.memory["promises"] = {}
        # The turn on which we last made that promise.
        self.memory["promised on turn"] = None
        # A player we asked everyone not to trade with. Then we shouldn't either.
        self.memory["boycott"] = None

    # ----- Building -----

    def choose_settlement(self, obs, options):
        """Take the spot with the most production, with a bonus for different resources."""

        def score(option):
            income = self.tools.node_production(option.node)
            different = sum(1 for amount in income.values() if amount > 0)
            return sum(income.values()) + 0.03 * different

        return max(options, key=score)

    def choose_action(self, obs, options):
        """Build what gives points. Otherwise try to trade for it. Otherwise ask the bot."""
        for kind in (BuildCity, BuildSettlement):
            for option in options:
                if isinstance(option, kind):
                    return option

        offer = self.trade_for_missing_card(obs)
        if offer and obs.limits.offers_left:
            return offer

        decision = self.delegate()
        # An example of a message without an action: warn the others about the leader.
        leader = self.tools.leader()
        if (
            isinstance(decision, EndTurn)
            and leader not in (obs.me, self.memory["boycott"])
            and self.tools.close_to_winning(leader, points=3)
            and obs.limits.messages_left
        ):
            self.memory["boycott"] = leader
            points = obs.players[leader].visible_vp
            decision = EndTurn(message=f"{leader} already has {points} points. Let's not trade with {leader}.")
        return decision

    # ----- Trading -----

    def trade_for_missing_card(self, obs):
        """If one card is missing for a city or settlement, offer a card we can spare."""
        for build in ("CITY", "SETTLEMENT"):
            missing = self.tools.missing(build)
            if sum(missing.values()) != 1:
                continue
            want = next(iter(missing))
            # The card that is worth least to us.
            offers = [c for c in obs.hand if c != want]
            give = max(offers, key=lambda card: self.tools.trade_value({card: 1}, {want: 1}), default=None)
            if give is None or self.tools.trade_value({give: 1}, {want: 1}) <= 0:
                continue
            if (obs.turn, give, want) == self.memory.get("last offer"):
                continue  # nobody wanted it
            self.memory["last offer"] = (obs.turn, give, want)
            message = None
            if obs.limits.messages_left:  # we only have a few messages per turn
                message = f"I need {want}. Trade with me and I won't rob you for the next {PROMISE_LENGTH} turns."
                self.memory["promised on turn"] = obs.turn
            return ProposeTrade(
                give={give: 1},
                want={want: 1},
                message=message,
                reasoning=f"One {want} short of a {build.lower()}. I will keep the promise.",
            )
        return None

    def respond_to_offer(self, obs, offer, options):
        """Accept if it helps our hand and we aren't boycotting the other player."""
        if offer.proposer == self.memory["boycott"]:
            return Reject(reasoning="I asked the others not to trade with them.")
        if self.tools.close_to_winning(offer.proposer):
            said = f"You're too close to winning, {offer.proposer}." if obs.limits.messages_left else None
            return Reject(message=said)
        # We would pay offer.want and receive offer.give.
        value = self.tools.trade_value(give=offer.want, get=offer.give)
        if Accept() in options and value > 0.02:
            return Accept(reasoning=f"Improves my hand by {value:.2f}.")
        return Reject(reasoning=f"Worth {value:.2f} to me.")

    def choose_partner(self, obs, offer, responses):
        """Trade with whoever has the fewest points. We don't take counter-offers."""
        accepted = [name for name, response in responses.items() if response.answer == "accept"]
        avoid = self.memory["boycott"]
        accepted = [name for name in accepted if name != avoid and not self.tools.close_to_winning(name)]
        if not accepted:
            return CancelOffer()
        return ChoosePartner(min(accepted, key=lambda name: obs.players[name].visible_vp))

    # ----- Promises and the robber -----

    def on_event(self, obs, event):
        """Once somebody trades with us on the turn of our promise, it counts."""
        promised = event.turn == self.memory["promised on turn"]
        if event.type == "trade" and promised and obs.me in event.data["gave"]:
            for name in event.data["gave"]:
                if name != obs.me:
                    self.memory["promises"][name] = obs.turn + PROMISE_LENGTH

    def choose_robber(self, obs, options):
        """Hurt the player with the most points, but nobody we made a promise to."""
        protected = {name for name, until in self.memory["promises"].items() if obs.turn <= until}

        def score(option):
            damage = self.tools.hex_damage(option.hex)
            total = -10 * damage.get(obs.me, 0)
            for name, loss in damage.items():
                if name != obs.me:
                    total += loss * (-5 if name in protected else obs.players[name].visible_vp)
            if option.victim in protected:
                return total - 100
            return total + (0.5 if option.victim and obs.players[option.victim].resource_cards else 0)

        return max(options, key=score)
