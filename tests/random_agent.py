"""An agent that does anything at all, legal or not. Used to stress the referee."""

import random

from catan import Player
from catan.types import (
    RESOURCES,
    Accept,
    CancelOffer,
    ChoosePartner,
    Counter,
    Discard,
    ProposeTrade,
    Reject,
    SendMessage,
)


class RandomAgent(Player):
    """Random choices, with many trades and messages, and some nonsense.

    Args:
        nonsense: how often it crashes or returns garbage.
    """

    def __init__(self, seed, nonsense=0.02):
        super().__init__("W")
        self.rng = random.Random(seed)
        self.nonsense = nonsense

    def pick(self, options):
        if self.rng.random() < self.nonsense:
            if self.rng.random() < 0.5:
                raise RuntimeError("crash")
            return self.rng.choice([None, 42, "BuildRoad", ChoosePartner("RED"), Discard({"WOOD": 3})])
        return self.rng.choice(options)

    def cards(self, most=2):
        return {r: self.rng.randint(1, most) for r in self.rng.sample(RESOURCES, self.rng.randint(0, 2))}

    def trade(self, kind, obs, **kwargs):
        give = self.cards()
        if obs.hand and self.rng.random() < 0.7:
            give = {self.rng.choice(list(obs.hand)): 1}
        return kind(give, {r: n for r, n in self.cards().items() if r not in give}, message=self.chat(obs), **kwargs)

    def chat(self, obs):
        return self.rng.choice([None, None, "I have no ore.", "x" * 1000, ""])

    def message(self, obs):
        return SendMessage("psst", to=self.rng.choice([None, *obs.opponents]), private=self.rng.random() < 0.3)

    def choose_settlement(self, obs, options):
        return self.pick(options)

    choose_road = choose_before_roll = choose_year_of_plenty = choose_monopoly = choose_robber = choose_settlement

    def choose_action(self, obs, options):
        roll = self.rng.random()
        if roll < 0.15:
            return self.trade(ProposeTrade, obs, to=self.rng.choice([None, *obs.opponents]))
        return self.message(obs) if roll < 0.2 else self.pick(options)

    def choose_discard(self, obs, count):
        held = [r for r, n in obs.hand.items() for _ in range(n)]
        chosen = self.rng.sample(held, count)
        return self.pick([Discard({r: chosen.count(r) for r in chosen})])

    def respond_to_offer(self, obs, offer, options):
        return self.pick([*options, self.trade(Counter, obs)])

    def choose_partner(self, obs, offer, responses):
        return self.pick([ChoosePartner(n) for n in responses] + [CancelOffer(), self.trade(ProposeTrade, obs)])

    def on_other_turn(self, obs):
        return self.rng.choice([None, self.message(obs), self.trade(ProposeTrade, obs), 42, Reject(), Accept()])

    def talk(self, obs, moment):
        return self.rng.choice([None, "Don't rob me!", self.message(obs), 7])
