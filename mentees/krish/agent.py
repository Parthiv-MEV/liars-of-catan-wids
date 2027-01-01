"""PipTrader: a rule-based trading agent. No language model, and it never lies.

The idea in one line: a trade is good if it helps me MORE than it helps the other player,
and helping a player who is ahead costs extra.

Decisions made here (everything else is played by the built-in bot F):

    choose_settlement   pips, with a bonus for resources I don't have yet
    choose_action       the bot builds; before it ends the turn or pays the bank, offer a trade
    on_other_turn       offer the active player a trade
    respond_to_offer    accept if my gain beats the cost of helping the proposer
    choose_partner      the same rule, to pick between players who accepted
    choose_robber       hurt the leader, never myself

Measure it with:

    python -m tools.evaluate mentees/krish/agent.py
    python -m tools.compare mentees/krish/agent.py agents/template/agent.py
"""

from itertools import combinations_with_replacement

from agents import (
    Accept,
    Agent,
    BankTrade,
    BuildSettlement,
    CancelOffer,
    ChoosePartner,
    EndTurn,
    MoveRobber,
    ProposeTrade,
    Reject,
)
from catan.types import RESOURCES, make_cards
from catan.value import after_trade, bank_rates, hand_score

# ----- Numbers to tune -----

#: Smallest net gain worth trading for, on the scale of self.tools.trade_value().
MIN_GAIN = 0.02
#: How much a point of the other player's gain counts against a trade.
RIVAL_WEIGHT = 0.3
#: Extra weight for every visible point the other player is ahead of me.
LEAD_WEIGHT = 0.1
#: The traders accept anything that improves their hand by more than 0.02. Aim a bit higher.
THEIR_MIN_GAIN = 0.03
#: Turns before making the same offer again (four turns is once around the table).
PATIENCE = 4
#: What a card per roll of each resource is worth when placing a settlement.
RESOURCE_WEIGHT = {"WOOD": 1.0, "BRICK": 1.0, "SHEEP": 0.8, "WHEAT": 1.15, "ORE": 1.1}
#: Bonus for every resource a starting settlement adds that I don't produce yet.
VARIETY_BONUS = 0.03

#: Every set of one or two cards, as a dict: {"WOOD": 1}, {"WOOD": 2}, {"WOOD": 1, "ORE": 1}...
BUNDLES = [make_cards({r: c.count(r) for r in c}) for n in (1, 2) for c in combinations_with_replacement(RESOURCES, n)]


def holds(hand, cards):
    return all(hand.get(r, 0) >= n for r, n in cards.items())


class PipTrader(Agent):
    # Hands already scored for the current observation (see my_gain).
    _scored_for, _scores = None, None

    # ----- Setting up -----

    def choose_settlement(self, obs, options):
        """Most pips, weighted by resource, plus a bonus for each new resource."""
        have = self.tools.production(ignore_robber=True)

        def score(option):
            income = self.tools.node_production(option.node)
            pips = sum(RESOURCE_WEIGHT[r] * n for r, n in income.items())
            new = sum(1 for r, n in income.items() if n > 0 and not have[r])
            return pips + VARIETY_BONUS * new

        best = max(options, key=score)
        return BuildSettlement(best.node, reasoning=f"Best mix of pips and new resources ({score(best):.2f}).")

    # ----- My turn -----

    def choose_action(self, obs, options):
        """The bot builds. When it has nothing left to build, try to trade with the table."""
        plan = self.delegate()
        # Ask the players before paying the bank 4:1 or ending the turn.
        if isinstance(plan, (EndTurn, BankTrade)) and obs.limits.offers_left:
            return self.best_offer(obs, obs.opponents) or plan
        return plan

    # ----- The robber -----

    def choose_robber(self, obs, options):
        """Block the best hex of whoever is winning. Avoid my own hexes."""

        def score(option):
            damage = self.tools.hex_damage(option.hex)
            total = -20 * damage.get(obs.me, 0)
            total += sum(loss * self.threat(name) for name, loss in damage.items() if name != obs.me)
            if option.victim and obs.players[option.victim].resource_cards:
                total += 0.05 * self.threat(option.victim)
            return total

        best = max(options, key=score)
        victim = best.victim and f"{best.victim} has {obs.players[best.victim].visible_vp} points"
        return MoveRobber(best.hex, best.victim, reasoning=f"Hurts the strongest player most: {victim or 'nobody to rob'}.")

    def threat(self, name):
        """How dangerous a player is: visible points, counting the last few double."""
        points = self.obs.players[name].visible_vp
        return points + 2 * max(0, points - 6)

    # ----- Trading -----

    def respond_to_offer(self, obs, offer, options):
        """Accept trades that help me build. Reject the ones that help the leader more."""
        if Accept() not in options:
            return Reject(reasoning="I don't have the cards.")
        # The proposer gives offer.give, so that is what I get.
        net, mine, theirs = self.judge(offer.proposer, give=offer.want, get=offer.give)
        why = f"Worth {mine:+.2f} to me and {theirs:+.2f} to {offer.proposer}: net {net:+.2f}."
        return Accept(reasoning=why) if net > MIN_GAIN else Reject(reasoning=why)

    def choose_partner(self, obs, offer, responses):
        """Of the players who said yes, trade with the one it is best for me to trade with."""
        best, best_net = None, 0.0
        for name, response in responses.items():
            if response.answer == "reject":
                continue
            terms = response.counter  # from their point of view
            give, get = (terms.want, terms.give) if terms else (offer.give, offer.want)
            if not holds(obs.hand, give):
                continue
            net, _, _ = self.judge(name, give, get)
            if net > best_net:
                best, best_net = name, net
        if best is None:
            return CancelOffer(reasoning="Every deal on the table helps them more than me.")
        return ChoosePartner(best, reasoning=f"Best net gain ({best_net:+.2f}).")

    def on_other_turn(self, obs):
        """One offer per turn to the active player."""
        if not obs.limits.offers_left:
            return None
        return self.best_offer(obs, [obs.active_player])

    # ----- How good is a trade? -----

    def judge(self, name, give, get):
        """(net, my gain, their gain) of a trade where I pay ``give`` and receive ``get``."""
        mine = self.my_gain(give, get)
        theirs = self.their_gain(name, give, get)
        if self.tools.close_to_winning(name) and not self.wins_now(give, get):
            return -1.0, mine, theirs  # never help someone who is about to win
        ahead = max(0, self.obs.players[name].visible_vp - self.obs.players[self.obs.me].visible_vp)
        return mine - (RIVAL_WEIGHT + LEAD_WEIGHT * ahead) * max(0.0, theirs), mine, theirs

    def my_gain(self, give, get):
        """self.tools.trade_value(), but it remembers hands it has already scored."""
        if self._scored_for is not self.obs:
            self._scored_for, self._scores = self.obs, {}
        values = []
        for hand in (self.obs.hand, after_trade(self.obs.hand, make_cards(give), make_cards(get))):
            key = tuple(hand.get(r, 0) for r in RESOURCES)
            if key not in self._scores:
                self._scores[key] = self.tools.hand_value(hand)
            values.append(self._scores[key])
        return values[1] - values[0]

    def wins_now(self, give, get):
        """True if this trade lets me build the last point on my own turn."""
        obs = self.obs
        if not obs.my_turn or obs.my_vp < obs.vps_to_win - 1:
            return False
        hand = after_trade(obs.hand, make_cards(give), make_cards(get))
        me = obs.players[obs.me]
        city = me.settlements and me.pieces_left["cities"] and self.tools.turns_until("CITY", hand) == 0
        house = me.pieces_left["settlements"] and self.tools.settlement_spots() and self.tools.turns_until("SETTLEMENT", hand) == 0
        return bool(city or house)

    def their_hand(self, name):
        """Best guess of a player's cards: the middle of what card counting allows."""
        return {r: (low + high) / 2 for r, (low, high) in self.tools.card_count()[name].items()}

    def their_gain(self, name, give, get):
        """What the trade does for the other player's hand, measured like my own."""
        hand = self.their_hand(name)
        income = self.tools.production(name)
        rates = bank_rates(self.obs.players[name].ports)
        after = {r: max(0, n) for r, n in after_trade(hand, get, give).items()}
        return hand_score(after, income, rates) - hand_score(hand, income, rates)

    def best_offer(self, obs, partners):
        """The offer with the best net gain for me that somebody should still say yes to."""
        partners = [p for p in partners if obs.players[p].resource_cards]
        counts = self.tools.card_count()
        tried = [
            (e.data["give"], e.data["want"])
            for e in obs.events[-400:]
            if e.type == "offer" and e.player == obs.me and e.turn > obs.turn - PATIENCE
        ]
        best, best_net, why = None, MIN_GAIN, ""
        for want in BUNDLES:
            # Only ask players who must hold the cards.
            could = [p for p in partners if all(counts[p][r][0] >= n for r, n in want.items())]
            if not could:
                continue
            for give in BUNDLES:
                if not holds(obs.hand, give) or set(give) & set(want) or (give, want) in tried:
                    continue
                if self.my_gain(give, want) <= best_net:
                    continue
                for name in could:
                    net, mine, theirs = self.judge(name, give, want)
                    if net > best_net and theirs > THEIR_MIN_GAIN:
                        best, best_net = ProposeTrade(give, want), net
                        why = f"Worth {mine:+.2f} to me and about {theirs:+.2f} to {name}, who should accept."
        return best and ProposeTrade(best.give, best.want, reasoning=why)
