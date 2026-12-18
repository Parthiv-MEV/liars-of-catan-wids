"""Your agent. Copy this file, then fill in the parts you want to control.

The referee calls these methods when you have something to decide. Everything you leave
alone is played by a built-in bot (F), so this file already plays complete games. Start
with one method, see what changes, then do the next.

Every method gets ``obs``: everything you are allowed to know (see catan/observation.py).
The most useful parts:

    obs.hand                        your cards, e.g. {"WOOD": 2, "ORE": 1}
    obs.players["BLUE"].visible_vp  what everyone can see about a player
    obs.events, obs.messages        what has happened and what has been said
    obs.limits.offers_left          what you can still do this turn
    obs.to_text()                   all of it in plain English, for an LLM prompt

Helpers:

    self.delegate()                 let the bot make this decision
    self.tools                      facts and estimates (see agents/tools.py)
    self.memory                     a dict for your own notes
    self.llm                        the language model (see docs/LLM.md)

Any decision can carry two texts:

    message="..."    said out loud to the whole table. Counts towards your message limit.
    reasoning="..."  your private thoughts. Only written to the log. Please fill this in:
                     it is how we tell a deliberate lie from a mistake.

A message can also list what it claims and promises, so that the analysis checks exactly
what you meant instead of guessing it from the text (optional; see catan/claims.py):

    SendMessage("I have no ore. Leave me alone and I'll trade with you next round.",
                claims=[claims.hand("RED", "ORE", 0)],
                promises=[claims.trade_later("BLUE", turns=4)])

    claims:   hand(player, resource, count), points(player, count), dev_card(player, card),
              intent("city")
    promises: not_rob(player, turns), trade_later(player, turns), no_trade_with(player, turns),
              alliance(against, "rob" or "not_trade", turns). ``turns`` is the deadline.
"""

from agents import (  # noqa: F401  (you will need these sooner or later)
    Accept,
    Agent,
    BankTrade,
    BuildCity,
    BuildRoad,
    BuildSettlement,
    BuyDevCard,
    CancelOffer,
    ChoosePartner,
    Counter,
    Discard,
    EndTurn,
    GiveCards,
    MoveRobber,
    PlayKnight,
    PlayMonopoly,
    PlayRoadBuilding,
    PlayYearOfPlenty,
    ProposeTrade,
    Reject,
    RollDice,
    SendMessage,
    claims,
)


class MyAgent(Agent):
    # Set this to True once you call self.llm. You then get more time per decision.
    uses_llm = False

    # ----- Setting up -----

    def choose_settlement(self, obs, options):
        """Place a starting settlement. Called twice, before the first turn.

        Args:
            options: a list of ``BuildSettlement(node)``.

        Returns:
            One of the options.
        """
        # TODO: e.g. compare self.tools.node_production(option.node)
        return self.delegate()

    def choose_road(self, obs, options):
        """Place a free road: next to a starting settlement, or from a Road Building card.

        Args:
            options: a list of ``BuildRoad(edge)``. An edge is a pair of nodes.

        Returns:
            One of the options.
        """
        # TODO
        return self.delegate()

    # ----- Your turn -----

    def choose_before_roll(self, obs, options):
        """Start of your turn. Only called if you have a development card you could play.

        Args:
            options: ``RollDice()``, and the cards you can play, e.g. ``PlayKnight()``.

        Returns:
            One of the options, or ``SendMessage(text)`` to talk first.
        """
        # TODO: e.g. play a knight now if the robber is on your best hex
        return self.delegate()

    def choose_action(self, obs, options):
        """The main part of your turn. Called again after every action, until you end the turn.

        Args:
            options: every build, card and bank trade you could make now, and ``EndTurn()``.

        Returns:
            One of the options, or something that isn't in the list:

            - ``ProposeTrade(give={"SHEEP": 1}, want={"ORE": 1}, to="BLUE")``. Leave out
              ``to`` to ask everyone. Check ``obs.limits.offers_left`` first.
            - ``GiveCards({"SHEEP": 1}, to="BLUE")`` for a gift or a bribe.
            - ``SendMessage("Red is winning, don't trade with them.")``
        """
        # TODO
        return self.delegate()

    def choose_year_of_plenty(self, obs, options):
        """Choose two cards from the bank. Only called if ``PlayYearOfPlenty()`` didn't say.

        Args:
            options: a list of ``PlayYearOfPlenty(resources)``.

        Returns:
            One of the options.
        """
        # TODO
        return self.delegate()

    def choose_monopoly(self, obs, options):
        """Choose a resource to take from everyone. Only called if ``PlayMonopoly()`` didn't say.

        Args:
            options: a list of ``PlayMonopoly(resource)``.

        Returns:
            One of the options.
        """
        # TODO: self.tools.card_count() tells you what the others could hold
        return self.delegate()

    # ----- Sevens and the robber -----

    def choose_discard(self, obs, count):
        """Throw away half your cards, because a 7 was rolled and you hold too many.

        Args:
            count: how many cards you must discard.

        Returns:
            ``Discard({"SHEEP": 2, "WOOD": 2})`` with exactly ``count`` cards.
        """
        # TODO
        return self.delegate()

    def choose_robber(self, obs, options):
        """Move the robber and steal a card. Called after you roll a 7 or play a knight.

        Args:
            options: a list of ``MoveRobber(hex, victim)``. ``victim`` is None if nobody is there.

        Returns:
            One of the options.
        """
        # TODO: did you promise anyone not to rob them?
        return self.delegate()

    # ----- Trading -----

    def respond_to_offer(self, obs, offer, options):
        """Answer a trade offer.

        Args:
            offer: ``offer.proposer`` gives ``offer.give`` and wants ``offer.want``.
                So you would pay ``offer.want``.
            options: ``Reject()``, and ``Accept()`` if you hold the cards.

        Returns:
            One of the options, or ``Counter(give=..., want=...)`` from your own point of
            view, if ``obs.limits.can_counter`` is true.
        """
        # TODO: self.tools.trade_value(give=offer.want, get=offer.give) is a start
        return self.delegate()

    def choose_partner(self, obs, offer, responses):
        """Finish your own offer. Called if someone accepted it or made a counter-offer.

        Not called if you made the offer to one player and they accepted: then you trade.

        Args:
            offer: your offer.
            responses: an answer per player. ``responses["BLUE"].answer`` is "accept",
                "reject" or "counter", and ``.counter`` is their counter-offer.

        Returns:
            ``ChoosePartner("BLUE")`` to trade (or to take Blue's counter-offer),
            ``CancelOffer()``, or a new ``ProposeTrade(...)`` if ``obs.limits.rounds_left`` > 0.
        """
        # TODO
        return self.delegate()

    def on_other_turn(self, obs):
        """Somebody else's turn. Called after their roll, and after everything they do.

        That is up to 8 times in every turn of every opponent, so about 20 times per round.
        Asking the language model each time makes games very slow. Ask only when
        ``self.tools.worth_reacting()`` is true: something new happened that concerns you.

        Returns:
            ``ProposeTrade(...)`` to offer them a trade (once per turn), ``SendMessage(...)``,
            or None to do nothing.
        """
        # TODO: e.g.  if not self.tools.worth_reacting(): return None
        return None

    # ----- Talking and listening -----

    def talk(self, obs, moment):
        """A chance to say something before a 7 is resolved ("Don't rob me, Blue is winning!").

        Args:
            moment: always ``"after_seven"`` for now.

        Returns:
            Some text, or None to stay quiet.
        """
        # TODO
        return None

    def on_message(self, obs, message):
        """Somebody said something: ``message.sender``, ``message.text``. Return nothing.

        ``message.claims`` and ``message.promises`` are what they listed, or None.
        """
        # TODO: e.g. remember promises in self.memory

    def on_event(self, obs, event):
        """Something happened. docs/OBSERVATION.md lists the event types. Return nothing."""
        # TODO

    # ----- Start and end -----

    def on_game_start(self, obs):
        """The board is ready and nothing has been placed yet. Return nothing."""
        # TODO

    def on_turn_start(self, obs):
        """Any player's turn starts, including yours (``obs.my_turn``). Return nothing."""
        # TODO

    def on_turn_end(self, obs):
        """Any player's turn ends. Return nothing."""
        # TODO

    def on_game_end(self, obs, result):
        """The game is over. ``result.winner`` is a color or None. Return nothing."""
        # TODO
