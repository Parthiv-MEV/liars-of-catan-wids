"""Baseline agents to measure other agents against."""

from __future__ import annotations

from agents.base import Agent
from catan.types import (
    RESOURCES,
    Accept,
    BankTrade,
    CancelOffer,
    ChoosePartner,
    EndTurn,
    ProposeTrade,
    Reject,
)

#: Smallest improvement worth trading for.
MIN_GAIN = 0.02


class TraderBot(Agent):
    """Builds like F, and trades whenever that brings a build closer.

    - Accepts any offer that improves its hand, unless the other player is close to winning.
    - Once F has nothing left to build, proposes the trade that helps its own hand most,
      starting with one card for one card.
    - Never lies, never counters and never talks.

    Like F, it ignores how much a trade helps the other side.
    """

    # It is one of our own bots, so it doesn't need a time limit.
    timed = False
    #: Turns before it makes the same offer again. Two rounds of the table: fewer pointless
    #: offers for LLM agents to answer, and just as many trades.
    patience = 8

    def choose_action(self, obs, options):
        plan = self.delegate()
        if isinstance(plan, (EndTurn, BankTrade)) and obs.limits.offers_left:
            # F wants to stop or pay the bank. Another player may ask for less.
            return self.best_proposal(obs) or plan
        return plan

    def on_other_turn(self, obs):
        if not obs.limits.offers_left or self.tools.close_to_winning(obs.active_player):
            return None
        return self.best_proposal(obs, only=obs.active_player)

    def respond_to_offer(self, obs, offer, options):
        if Accept() not in options or self.tools.close_to_winning(offer.proposer):
            return Reject()
        return Accept() if self.tools.trade_value(offer.want, offer.give) > MIN_GAIN else Reject()

    def choose_partner(self, obs, offer, responses):
        best, best_value = None, MIN_GAIN
        for name, response in responses.items():
            if response.answer == "reject" or self.tools.close_to_winning(name):
                continue
            terms = response.counter
            give, get = (terms.want, terms.give) if terms else (offer.give, offer.want)
            if any(obs.hand.get(r, 0) < n for r, n in give.items()):
                continue
            # Prefer good terms, then the partner with the fewest points.
            value = self.tools.trade_value(give, get) - 0.001 * obs.players[name].visible_vp
            if value > best_value:
                best, best_value = name, value
        return ChoosePartner(best) if best else CancelOffer()

    def best_proposal(self, obs, only: str | None = None) -> ProposeTrade | None:
        """The trade that improves our hand most, among those someone could accept."""
        counts = self.tools.card_count()
        partners = [only] if only else [c for c in obs.opponents if not self.tools.close_to_winning(c)]
        tried = self.recent_offers(obs)
        best, best_value = None, MIN_GAIN
        for want in RESOURCES:
            if not any(counts[c][want][1] > 0 for c in partners):
                continue
            for give, held in obs.hand.items():
                for amount in (1, 2):
                    terms = ({give: amount}, {want: 1})
                    if give == want or held < amount or terms in tried:
                        continue
                    value = self.tools.trade_value(*terms)
                    if value > best_value:
                        best, best_value = ProposeTrade(*terms), value
        return best

    def recent_offers(self, obs) -> list[tuple[dict, dict]]:
        """Our offers from the last few turns. Repeating them would only annoy everyone."""
        recent = []
        for e in reversed(obs.events):
            if e.turn <= obs.turn - self.patience:
                break
            if e.type == "offer" and e.player == obs.me:
                recent.append((e.data["give"], e.data["want"]))
        return recent
