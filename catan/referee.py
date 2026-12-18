"""The referee: runs a whole game and enforces its rules.

It decides who acts when, asks the players, checks their answers, runs negotiations
and chat, and records what happened. Players only ever receive observations.

Only decisions change the game. Messages never do: promises and threats are just talk.
"""

from __future__ import annotations

from collections import Counter as Tally
from dataclasses import dataclass, field

from catanatron.models.enums import CITY, RESOURCES, SETTLEMENT, Action, ActionPrompt, ActionType
from catanatron.models.player import Color
from catanatron.state_functions import (
    get_actual_victory_points,
    get_largest_army,
    get_player_freqdeck,
    get_visible_victory_points,
    player_num_resource_cards,
)

from catan import claims
from catan.board import Translator, read_layout
from catan.bots import DEFAULT_BOT, Bots
from catan.config import GameConfig
from catan.engine import LiarsGame
from catan.observation import Limits, Observation, build_observation, true_state
from catan.player import Player
from catan.timing import Call, Worker
from catan.types import (
    Accept,
    CancelOffer,
    ChoosePartner,
    Counter,
    Decision,
    Discard,
    EndTurn,
    Event,
    Message,
    MoveRobber,
    Offer,
    PlayKnight,
    PlayMonopoly,
    PlayRoadBuilding,
    PlayYearOfPlenty,
    ProposeTrade,
    Reject,
    Response,
    RollDice,
    SendMessage,
    cards_from_list,
    cards_to_list,
    freeze,
    plain,
)

BUILD_ACTIONS = {
    ActionType.BUILD_ROAD,
    ActionType.BUILD_SETTLEMENT,
    ActionType.BUILD_CITY,
    ActionType.BUY_DEVELOPMENT_CARD,
}
PLAY_CARD_ACTIONS = {
    ActionType.PLAY_KNIGHT_CARD,
    ActionType.PLAY_ROAD_BUILDING,
    ActionType.PLAY_YEAR_OF_PLENTY,
    ActionType.PLAY_MONOPOLY,
}


@dataclass
class Question:
    """A decision a player has been asked for."""

    color: Color
    method: str
    obs: Observation
    args: tuple
    check: object
    bot: object
    call: Call | None = None
    delegated: str | None = None


@dataclass
class GameResult:
    """How a game ended.

    Attributes:
        winner: the winning color, or None if the turn limit was reached.
        turns: turns played, not counting the setup.
        victory_points: real points per player, including hidden cards.
        trades: completed trades and gifts.
        errors: exceptions and illegal answers; a bot decided instead.
    """

    seed: int
    winner: str | None
    turns: int
    seats: list[str]
    names: dict[str, str]
    victory_points: dict[str, int]
    trades: int = 0
    errors: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return plain({name: getattr(self, name) for name in self.__dataclass_fields__})


class Listener:
    """Receives a record of everything in the game, including hidden information.

    Used for logging. Must never be given to an agent.
    """

    def record(self, type: str, data: dict) -> None:
        """``data`` always contains ``seq``, ``turn`` and ``phase``."""

    def close(self) -> None:
        """The game is over, or was interrupted."""


class Referee:
    """Plays one game.

    Args:
        players: color name to player, in seat order. The first one starts.
        seed: fixes the board, dice, deck and steals.
        config: rules and limits.
        listeners: objects that receive a full record of the game.
        fair_bots: hide other players' cards from the built-in bots.
    """

    def __init__(
        self,
        players: dict[str, Player],
        seed: int = 0,
        config: GameConfig | None = None,
        listeners: list[Listener] = (),
        fair_bots: bool = True,
    ):
        if not 3 <= len(players) <= 4:
            raise ValueError("Catan needs 3 or 4 players")
        if len({id(p) for p in players.values()}) != len(players):
            raise ValueError("each seat needs its own player object")
        self.config = config or GameConfig()
        self.seed = seed
        self.players = {Color[name]: player for name, player in players.items()}
        self.game = LiarsGame(list(self.players), seed=seed, config=self.config)
        self.layout = read_layout(self.game.state.board.map)
        self.translate = Translator(self.game.state.board.map)
        self.bots = Bots(seed, fair=fair_bots)
        self.listeners = list(listeners)

        self.turn = 0
        self.phase = "setup"
        self.seq = 0  # position in the log
        self.time = 0  # position in the timeline that players can see
        self.events: dict[Color, list[Event]] = {c: [] for c in self.players}
        self.messages: dict[Color, list[Message]] = {c: [] for c in self.players}
        self.errors: list[dict] = []
        self.trades = 0
        self._offers: tuple[Offer, ...] = ()  # the current negotiation
        self._current: Offer | None = None  # the offer being answered
        self._responses: tuple[Response, ...] = ()
        self._offer_count = 0
        self._proposals = Tally()  # per player, this turn
        self._spoken = Tally()  # per player, this turn
        self._has_built = False
        self._workers: dict[Color, Worker] = {}
        for color, player in self.players.items():
            player.color = color.value

    # ----- The game -----

    def play(self) -> GameResult:
        """Play until someone wins or the turn limit is reached."""
        try:
            return self._play()
        finally:  # also when a game is interrupted
            for listener in self.listeners:
                listener.close()

    def _play(self) -> GameResult:
        self._record("header", self._header())
        # Before any event, so that agents can prepare their memory here.
        self._notify("on_game_start")
        self._emit("game_start", None, seats=[c.value for c in self.players])
        self._record_state()
        self._setup()
        while self.winner is None and self.turn < self.config.max_turns:
            self._play_turn()
        return self._finish()

    def _header(self) -> dict:
        return {
            "seed": self.seed,
            "seats": [c.value for c in self.players],
            "names": {c.value: p.name for c, p in self.players.items()},
            "llm_players": [c.value for c, p in self.players.items() if p.uses_llm],
            "config": self.config.to_dict(),
            "board": self.layout.to_dict(),
            "robber": self.translate.hex_ids[self.game.state.board.robber_coordinate],
        }

    @property
    def active(self) -> Color:
        """The player whose turn it is."""
        return self.game.state.colors[self.game.state.current_turn_index]

    @property
    def winner(self) -> Color | None:
        return None if self.game.state.is_initial_build_phase else self.game.winning_color()

    def _setup(self) -> None:
        while self.game.state.is_initial_build_phase:
            color = self.game.state.current_color()
            settlement = self.game.state.current_prompt == ActionPrompt.BUILD_INITIAL_SETTLEMENT
            self.phase = "setup_settlement" if settlement else "setup_road"
            method = "choose_settlement" if settlement else "choose_road"
            self._do(color, self._ask_action(color, method, self.game.playable_actions))

    def _play_turn(self) -> None:
        color = self.active
        self.turn += 1
        self._proposals.clear()
        self._spoken.clear()
        self._has_built = False
        self.phase = "before_roll"
        self._emit("turn_start", color)
        self._notify("on_turn_start")
        if self.winner:  # reached the target on someone else's turn
            return
        self._before_roll(color)
        if self.winner:
            return
        self._roll(color)
        self.phase = "main"
        self._main_phase(color)
        if not self.winner:
            self._do(color, EndTurn())
            self._notify("on_turn_end")

    def _before_roll(self, color: Color) -> None:
        while self.winner is None:
            actions = self._dev_card_actions()
            if not actions:
                return
            roll = Action(color, ActionType.ROLL, None)
            decision = self._ask_turn_action(color, "choose_before_roll", [roll, *actions])
            if isinstance(decision, SendMessage):
                self._say(color, decision)
                continue
            self._say_attached(color, decision)
            if isinstance(decision, RollDice):
                return
            self._play_dev_card(color, decision)
            self.phase = "before_roll"

    def _roll(self, color: Color) -> None:
        self.phase = "roll"
        self._do(color, RollDice())
        if self.game.state.current_prompt == ActionPrompt.PLAY_TURN:
            return
        # A 7: talking is allowed before it is resolved, trading isn't (official FAQ).
        self.phase = "after_seven"
        for speaker in self._from_active():
            said = self._ask_optional(speaker, "talk", self._check_talk, "after_seven")
            if said is not None:
                self._say(speaker, said if isinstance(said, SendMessage) else SendMessage(said))
        self._discard()
        self._move_robber(color)

    def _main_phase(self, color: Color) -> None:
        """Keep asking the active player what to do until they end their turn.

        The other players get a window right after the roll and after every action.
        """
        windows = 0
        while self.winner is None:
            if windows < self.config.max_windows_per_turn:
                windows += 1
                self._hear_other_players()
            self.phase = "main"
            decision = self._ask_turn_action(color, "choose_action", self._main_actions())
            if isinstance(decision, SendMessage):
                self._say(color, decision)
                continue
            if isinstance(decision, ProposeTrade):
                self._propose(color, decision)
                continue
            self._say_attached(color, decision)
            if isinstance(decision, EndTurn):
                return
            if isinstance(decision, (PlayKnight, PlayRoadBuilding, PlayYearOfPlenty, PlayMonopoly)):
                self._play_dev_card(color, decision)
            else:
                self._do(color, decision)

    def _main_actions(self) -> list[Action]:
        actions = self.game.playable_actions
        if self._has_built and not self.config.combined_trade_build:
            actions = [a for a in actions if a.action_type != ActionType.MARITIME_TRADE]
        return actions

    def _dev_card_actions(self) -> list[Action]:
        return [a for a in self.game.playable_actions if a.action_type in PLAY_CARD_ACTIONS]

    def _play_dev_card(self, color: Color, decision: Decision) -> None:
        if isinstance(decision, PlayKnight):
            self._do(color, decision)
            if not self.winner:  # the knight may have won Largest Army and the game
                self._move_robber(color)
        elif isinstance(decision, PlayRoadBuilding):
            self._do(color, decision)
            while self.game.state.is_road_building and not self.winner:
                self.phase = "road_building"
                self._do(color, self._ask_action(color, "choose_road", self.game.playable_actions))
        else:
            year = isinstance(decision, PlayYearOfPlenty)
            if (decision.resources if year else decision.resource) is None:
                kind = ActionType.PLAY_YEAR_OF_PLENTY if year else ActionType.PLAY_MONOPOLY
                self.phase = "year_of_plenty" if year else "monopoly"
                actions = [a for a in self.game.playable_actions if a.action_type == kind]
                decision = self._ask_action(color, f"choose_{self.phase}", actions)
            self._do(color, decision)

    # ----- The 7 and the robber -----

    def _discard(self) -> None:
        state = self.game.state
        counts = {c: n for c, n in zip(state.colors, state.discard_counts) if n > 0}
        self.phase = "discard"

        def check(color, count):
            def problem(decision):
                if not isinstance(decision, Discard):
                    return "expected Discard"
                if sum(decision.cards.values()) != count:
                    return f"you must discard exactly {count} cards"
                if not self.game.holds(color, cards_to_list(decision.cards)):
                    return "you don't hold those cards"

            return problem

        # Everyone chooses before anyone's choice is revealed.
        questions = {}
        for color, count in counts.items():
            bot = lambda name, c=color, n=count: Discard(self.bots.discard(name, self.game, c, n))  # noqa: E731
            questions[color] = self._question(color, "choose_discard", check(color, count), bot, count)
        choices = {color: self._answer(question) for color, question in questions.items()}
        for color, decision in choices.items():
            for resource, count in decision.cards.items():
                for _ in range(count):
                    self.game.execute(Action(color, ActionType.DISCARD_RESOURCE, resource))
            self._say_attached(color, decision)
            if self.config.public_discards:
                self._emit("discard", color, count=counts[color], cards=decision.cards)
            else:
                self._emit("discard", color, count=counts[color])
                self._emit("discard_cards", color, visible_to=[color], cards=decision.cards)
            self._record_state()

    def _move_robber(self, color: Color) -> None:
        self.phase = "robber"
        state = self.game.state
        options = self._robber_options(color)

        # Catanatron only lets you pick a victim without cards if nobody there has any.
        # Bots choose among those options.
        for_bot = {}
        for option in options:
            place = self.translate.coordinates[option.hex]
            neighbors = [Color[o.victim] for o in options if o.hex == option.hex and o.victim]
            with_cards = [c for c in neighbors if player_num_resource_cards(state, c) > 0]
            if not with_cards:
                for_bot.setdefault(Action(color, ActionType.MOVE_ROBBER, (place, None)), option)
            elif Color[option.victim] in with_cards:
                for_bot[Action(color, ActionType.MOVE_ROBBER, (place, Color[option.victim]))] = option
        decision = self._ask(
            color,
            "choose_robber",
            lambda d: None if d in options else "not one of the options",
            lambda name: for_bot[self.bots.choose(name, self.game, color, list(for_bot))],
            options,
        )
        self._say_attached(color, decision)

        victim = Color[decision.victim] if decision.victim else None
        has_cards = victim is not None and player_num_resource_cards(state, victim) > 0
        place = self.translate.coordinates[decision.hex]
        action = Action(color, ActionType.MOVE_ROBBER, (place, victim if has_cards else None))
        record = self.game.execute(action, validate_action=False)
        self._emit("robber", color, hex=decision.hex, victim=decision.victim)
        if victim:
            self._emit("steal", color, victim=decision.victim, stolen=has_cards)
        if has_cards:
            self._emit("steal_card", color, visible_to=[color, victim], victim=decision.victim, resource=record.result)
        self._record_state()

    def _robber_options(self, color: Color) -> list[MoveRobber]:
        board = self.game.state.board
        here = self.translate.hex_ids[board.robber_coordinate]
        spots = []
        for h in self.layout.hexes:
            if h.id == here:
                continue
            owners = {board.get_node_color(n) for n in h.nodes} - {None, color}
            spots.append((h.id, [c for c in self.players if c in owners]))
        if self.config.friendly_robber:
            # Uses visible points only, so the options don't reveal hidden cards.
            allowed = [
                spot for spot in spots if all(get_visible_victory_points(self.game.state, c) >= 3 for c in spot[1])
            ]
            spots = allowed or spots
        return [MoveRobber(h, c.value if c else None) for h, owners in spots for c in (owners or [None])]

    # ----- Trading -----

    def _hear_other_players(self) -> None:
        """Each other player may say something or propose one trade to the active player."""
        for color in self._from_active()[1:]:
            self.phase = "other_turn"
            limits = self._limits(color)
            if not limits.offers_left and not limits.messages_left:
                continue
            decision = self._ask_optional(color, "on_other_turn", lambda d, c=color: self._check_other_turn(c, d))
            if isinstance(decision, SendMessage):
                self._say(color, decision)
            elif isinstance(decision, ProposeTrade):
                self._propose(color, decision)

    def _propose(self, color: Color, decision: ProposeTrade) -> None:
        """Run a negotiation, from the first offer to a trade or no trade."""
        self._proposals[color] += 1
        offer = self._put_offer(color, decision, decision.to)
        phase = self.phase
        while offer is not None:
            offer = self._negotiate(offer)
        self._offers, self._responses, self._current = (), (), None
        self.phase = phase

    def _negotiate(self, offer: Offer) -> Offer | None:
        """Collect answers to one offer and settle it. Returns the next offer, if there is one."""
        self._current = offer
        proposer = Color[offer.proposer]
        answers = self._collect_answers(offer)

        if proposer != self.active:  # the active player answers someone else's proposal
            (answer,) = answers.values()
            if answer.answer == "accept":
                self._settle(offer, self.active)
            elif answer.answer == "counter":
                return answer.counter
            else:
                self._emit("offer_closed", proposer, offer_id=offer.id, outcome="rejected")
            return None

        interested = {name: r for name, r in answers.items() if r.answer != "reject"}
        if not interested:
            self._emit("offer_closed", proposer, offer_id=offer.id, outcome="rejected")
            return None
        if len(offer.to) == 1 and answers[offer.to[0]].answer == "accept":
            self._settle(offer, Color[offer.to[0]])  # an offer to one player binds you
            return None

        self.phase = "choose_partner"
        decision = self._ask(
            proposer,
            "choose_partner",
            lambda d: self._check_partner(proposer, d, interested),
            lambda name: self._bot_partner(proposer, offer, interested),
            offer,
            dict(answers),
        )
        if isinstance(decision, ProposeTrade):
            return self._put_offer(proposer, decision, decision.to, parent=offer)
        self._say_attached(proposer, decision, offer.id)
        if isinstance(decision, CancelOffer):
            self._emit("offer_closed", proposer, offer_id=offer.id, outcome="withdrawn")
        else:
            chosen = interested[decision.player]
            self._settle(chosen.counter or offer, Color[decision.player] if not chosen.counter else proposer)
        return None

    def _collect_answers(self, offer: Offer) -> dict[str, Response]:
        """Ask everyone addressed. Nobody sees another answer before giving their own."""
        self.phase = "answer_offer"
        questions = {}
        for name in offer.to:
            color = Color[name]
            options = [Reject()]
            if self.game.holds(color, cards_to_list(offer.want)):
                options.insert(0, Accept())
            questions[color] = self._question(
                color,
                "respond_to_offer",
                lambda d, c=color, o=options: self._check_answer(c, d, o, offer),
                lambda bot, c=color: Accept() if self.bots.accepts(self.game, c, offer) else Reject(),
                offer,
                options,
            )
        decisions = {color: self._answer(question) for color, question in questions.items()}
        answers = {}
        for color, decision in decisions.items():
            answer = {Accept: "accept", Reject: "reject", Counter: "counter"}[type(decision)]
            self._emit("response", color, offer_id=offer.id, answer=answer)
            if isinstance(decision, Counter):
                counter = self._put_offer(color, decision, offer.proposer, parent=offer)
            else:
                counter = None
                self._say_attached(color, decision, offer.id)
            answers[color.value] = Response(color.value, answer, counter, decision.message)
        self._responses = tuple(answers.values())
        return answers

    def _put_offer(self, color: Color, terms: ProposeTrade | Counter, to: str | None, parent: Offer | None = None) -> Offer:
        """Put an offer on the table, where everyone can see it."""
        new_round = color == self.active
        if not new_round:
            to = self.active.value
        self._offer_count += 1
        offer = Offer(
            id=self._offer_count,
            proposer=color.value,
            to=(to,) if to else tuple(c.value for c in self._from_active() if c != color),
            give=terms.give,
            want=terms.want,
            parent_id=parent.id if parent else None,
            round=parent.round + new_round if parent else 1,
        )
        self._offers += (offer,)
        self._responses = ()
        # Whether the proposer really holds the cards is hidden, so it only goes to the log.
        unbacked = not self.game.holds(color, cards_to_list(offer.give))
        self._record("offer", {"offer": plain(offer), "unbacked": unbacked, "reasoning": terms.reasoning})
        self._emit(
            "offer", color, offer_id=offer.id, to=offer.to, give=offer.give, want=offer.want, parent_id=offer.parent_id
        )
        self._say_attached(color, terms, offer.id, to)
        return offer

    def _settle(self, offer: Offer, accepter: Color) -> None:
        """Swap the cards, if both sides really hold them."""
        proposer = Color[offer.proposer]
        sides = {proposer: offer.give, accepter: offer.want}
        broke = [c.value for c, cards in sides.items() if not self.game.holds(c, cards_to_list(cards))]
        if broke:
            self._emit("trade_failed", proposer, offer_id=offer.id, partner=accepter.value, cannot_pay=broke)
            return
        self.game.transfer(proposer, cards_to_list(offer.give), accepter, cards_to_list(offer.want))
        self.trades += 1
        if offer.is_gift:
            giver, taker = (proposer, accepter) if offer.give else (accepter, proposer)
            data = {"from": giver.value, "to": taker.value, "cards": offer.give or offer.want}
            self._emit("gift", giver, offer_id=offer.id, **data)
        else:
            self._emit("trade", proposer, offer_id=offer.id, gave={c.value: cards for c, cards in sides.items()})
        self._record_state()

    def _bot_partner(self, color: Color, offer: Offer, interested: dict[str, Response]) -> Decision:
        name = self.bots.choose_partner(self.game, color, offer, interested)
        return ChoosePartner(name) if name else CancelOffer()

    # ----- Checking answers. Each returns the problem, or None if all is well. -----

    def _check_turn_action(self, color: Color, decision, options: list[Decision], actions: list[Action]):
        if isinstance(decision, SendMessage):
            return self._message_problem(color, decision)
        if isinstance(decision, ProposeTrade):
            if self.phase != "main":
                return "you can only trade after rolling"
            return self._proposal_problem(color, decision)
        if decision in options or any(decision == self.translate.decision(a) for a in actions):
            return None
        return "not one of the options"

    def _check_other_turn(self, color: Color, decision):
        if isinstance(decision, SendMessage):
            return self._message_problem(color, decision)
        if isinstance(decision, ProposeTrade):
            if decision.to not in (None, self.active.value):
                return "you can only trade with the player whose turn it is"
            return self._proposal_problem(color, decision)
        return "expected ProposeTrade, SendMessage or None"

    def _check_talk(self, said):
        if isinstance(said, str):
            return None if said.strip() else "the message is empty"
        if isinstance(said, SendMessage):
            return None
        return "expected SendMessage, text or None"

    def _check_answer(self, color: Color, decision, options: list[Decision], offer: Offer):
        if decision in options:
            return None
        if isinstance(decision, Accept):
            return "you don't hold the cards"
        if isinstance(decision, Counter):
            if not self._can_counter(color, offer):
                return "no rounds left for a counter-offer"
            return self._cards_problem(color, decision.give, decision.want)
        return "expected Accept, Reject or Counter"

    def _check_partner(self, color: Color, decision, interested: dict[str, Response]):
        if isinstance(decision, CancelOffer):
            return None
        if isinstance(decision, ChoosePartner):
            return None if decision.player in interested else f"{decision.player} didn't accept or counter"
        if isinstance(decision, ProposeTrade):
            if self._current.round >= self.config.max_negotiation_rounds:
                return "no rounds left for a new offer"
            return self._recipient_problem(color, decision.to) or self._cards_problem(color, decision.give, decision.want)
        return "expected ChoosePartner, CancelOffer or ProposeTrade"

    def _proposal_problem(self, color: Color, decision: ProposeTrade):
        if self._has_built and not self.config.combined_trade_build:
            return "trading ends once the active player has built something"
        if self._proposals[color] >= self._proposal_limit(color):
            return "no proposals left this turn"
        return self._recipient_problem(color, decision.to) or self._cards_problem(color, decision.give, decision.want)

    def _recipient_problem(self, color: Color, to: str | None):
        if to is not None and to not in [c.value for c in self.players if c != color]:
            return f"{to!r} isn't another player"

    def _cards_problem(self, color: Color, give, want):
        if not give and not want:
            return "the offer is empty"
        if (not give or not want) and not self.config.allow_gifts:
            return "both sides must give something"
        if set(give) & set(want):
            return "you can't trade a resource for itself"
        if not self.config.allow_unbacked_offers and not self.game.holds(color, cards_to_list(give)):
            return "you don't hold the cards you offer"

    def _message_problem(self, color: Color, message: SendMessage):
        if not isinstance(message.text, str) or not message.text.strip():
            return "the message is empty"
        if self._spoken[color] >= self.config.max_messages_per_turn:
            return "no messages left this turn"
        if message.private and not self.config.private_messages:
            return "private messages are turned off"
        if message.private and message.to is None:
            return "a private message needs a recipient"
        return self._recipient_problem(color, message.to)

    def _proposal_limit(self, color: Color) -> int:
        return self.config.max_offers_active if color == self.active else self.config.max_offers_other

    def _can_counter(self, color: Color, offer: Offer) -> bool:
        # Only the active player's counter-offers start a new round.
        return color != self.active or offer.round < self.config.max_negotiation_rounds

    # ----- Asking players -----

    def _ask_action(self, color: Color, method: str, actions: list[Action]) -> Decision:
        """Ask for one of Catanatron's legal actions. With a single option, nobody is asked."""
        by_decision = [(self.translate.decision(a), a) for a in actions]
        options = [d for d, _ in by_decision]
        if len(options) == 1:
            return options[0]
        decision = self._ask(
            color,
            method,
            lambda d: None if d in options else "not one of the options",
            lambda name: self.translate.decision(self.bots.choose(name, self.game, color, actions)),
            options,
        )
        self._say_attached(color, decision)
        return decision

    def _ask_turn_action(self, color: Color, method: str, actions: list[Action]) -> Decision:
        """Ask the active player what to do. They may also talk, and trade in the main phase."""
        options = []
        for action in actions:
            option = self.translate.decision(action)
            # One entry each, instead of one per choice of resources.
            if isinstance(option, (PlayYearOfPlenty, PlayMonopoly)):
                option = type(option)()
            if option not in options:
                options.append(option)
        return self._ask(
            color,
            method,
            lambda d: self._check_turn_action(color, d, options, actions),
            lambda name: self.translate.decision(self.bots.choose(name, self.game, color, actions)),
            options,
        )

    def _ask(self, color: Color, method: str, check, bot, *args) -> Decision:
        """Ask for a decision. If the answer is unusable, a built-in bot decides instead.

        Args:
            check: returns what is wrong with an answer, or None.
            bot: makes the decision, given the name of a bot.
        """
        return self._answer(self._question(color, method, check, bot, *args))

    def _ask_optional(self, color: Color, method: str, check, *args):
        """Ask for something the player may decline by returning None."""
        if not self._overrides(color, method):
            return None
        question = self._question(color, method, lambda d: None if d is None else check(d), None, *args)
        return self._answer(question)

    def _question(self, color: Color, method: str, check, bot, *args) -> Question:
        """Put a question to a player. Timed agents start thinking right away, in parallel."""
        player = self.players[color]
        question = Question(color, method, self.observe(color), args, check, bot)
        # Players get their own lists, so they can't change ours.
        own_args = tuple(type(a)(a) if isinstance(a, (list, dict)) else a for a in args)

        def delegate(name: str):
            question.delegated = name
            return bot(name) if bot else None  # bots have nothing to say

        def call():
            player.obs = question.obs
            player._delegate, player._check = delegate, check
            try:
                return getattr(player, method)(question.obs, *own_args)
            finally:
                player._delegate = player._check = None

        question.call = self._start(color, call)
        return question

    def _answer(self, question: Question) -> Decision | None:
        """Wait for the answer, check it, and let a bot decide if it is unusable."""
        q = question
        decision, problem, kind = None, None, "illegal"
        try:
            decision = q.call.result()
            problem = q.check(decision)
        except TimeoutError as e:
            problem, kind = str(e), "timeout"
        except Exception as e:
            problem, kind = f"{type(e).__name__}: {e}", "exception"
        seconds = q.call.seconds
        if problem:
            self._record_error(q.color, q.method, kind, problem, decision)
            decision = q.bot(DEFAULT_BOT) if q.bot else None
        llm_calls = self.players[q.color].take_llm_calls()
        passed = decision is None and not problem and not llm_calls  # nothing to log
        if self.listeners and not passed:
            self._record(
                "decision",
                {
                    "player": q.color.value,
                    "method": q.method,
                    "observation": q.obs,
                    "options": q.args,
                    "decision": decision,
                    "bot": q.delegated if not problem else DEFAULT_BOT,
                    "fallback": bool(problem),
                    "seconds": round(seconds, 4),
                },
            )
        self._record_llm_calls(q.color, q.method, llm_calls, self.seq)
        return decision

    def _start(self, color: Color, function) -> Call:
        """Run a player's code, with a time limit if they have one."""
        player = self.players[color]
        limit = self.config.llm_decision_timeout if player.uses_llm else self.config.decision_timeout
        if not player.timed or not limit:
            return Call(function)
        if color not in self._workers:
            self._workers[color] = Worker(player.name)
        return self._workers[color].start(function, limit)

    def _notify(self, method: str, *args, only: Color | None = None) -> None:
        """Call an information method on every player that uses it."""
        for color in [only] if only else self.players:
            if not self._overrides(color, method):
                continue
            player, obs = self.players[color], self.observe(color)

            def call(player=player, obs=obs):
                player.obs = obs
                getattr(player, method)(obs, *args)

            try:
                self._start(color, call).result()
            except Exception as e:
                timeout = isinstance(e, TimeoutError)
                problem = str(e) if timeout else f"{type(e).__name__}: {e}"
                self._record_error(color, method, "timeout" if timeout else "exception", problem, None)
            self._record_llm_calls(color, method, player.take_llm_calls())

    def _overrides(self, color: Color, method: str) -> bool:
        return getattr(type(self.players[color]), method) is not getattr(Player, method)

    def _limits(self, color: Color) -> Limits:
        offer = self._current
        trading_over = self._has_built and not self.config.combined_trade_build
        return Limits(
            offers_left=0 if trading_over else max(0, self._proposal_limit(color) - self._proposals[color]),
            messages_left=max(0, self.config.max_messages_per_turn - self._spoken[color]),
            rounds_left=self.config.max_negotiation_rounds - offer.round if offer else 0,
            can_counter=bool(offer and color.value in offer.to and self._can_counter(color, offer)),
        )

    def observe(self, color: Color) -> Observation:
        """What this player can see right now."""
        return build_observation(
            self.game,
            self.layout,
            self.translate.hex_ids,
            color,
            self.turn,
            self.phase,
            self.events[color],
            self.messages[color],
            self._offers,
            self._responses,
            self._limits(color),
        )

    def _from_active(self) -> list[Color]:
        """Everyone in turn order, starting with the active player."""
        i = self.game.state.current_turn_index
        colors = list(self.game.state.colors)
        return colors[i:] + colors[:i]

    # ----- Talking -----

    def _say_attached(self, color: Color, decision: Decision, offer_id: int | None = None, to: str | None = None) -> None:
        """Say the message that came with a decision, if there is one and the limit allows it."""
        text = decision.message
        if text is None:
            if decision.claims is not None or decision.promises is not None:
                self._record_error(color, "message", "dropped", "claims and promises need a message", decision)
            return
        message = SendMessage(
            text, to=to, reasoning=decision.reasoning, claims=decision.claims, promises=decision.promises
        )
        problem = self._message_problem(color, message)
        if problem:
            self._record_error(color, "message", "dropped", problem, message)
        else:
            self._say(color, message, offer_id)

    def _say(self, color: Color, said: SendMessage, offer_id: int | None = None) -> None:
        if self._message_problem(color, said):  # only talk() can still fail here
            self._record_error(color, "message", "dropped", self._message_problem(color, said), said)
            return
        self._spoken[color] += 1
        self.time += not said.private
        text = said.text.strip()[: self.config.max_message_chars]
        structured = {}
        for kind in ("claims", "promises"):
            items = getattr(said, kind)
            if items is None:
                continue
            structured[kind], problems = claims.read(items, kind, color.value, [c.value for c in self.players])
            for problem in problems:
                self._record_error(color, "message", "dropped", f"{kind}: {problem}", said)
        message = Message(self.time, self.turn, color.value, text, said.to, said.private, offer_id, **structured)
        readers = [color, Color[said.to]] if said.private else list(self.players)
        for reader in readers:
            self.messages[reader].append(message)
        self._record("message", plain(message) | {"reasoning": said.reasoning})
        for reader in readers:
            if reader != color:
                self._notify("on_message", message, only=reader)

    # ----- Carrying out decisions -----

    def _do(self, color: Color, decision: Decision) -> None:
        """Carry out a checked decision and tell everyone what they can see of it."""
        action = next(a for a in self.game.playable_actions if self.translate.decision(a) == decision)
        before = self._snapshot()
        record = self.game.execute(action)
        after = self._snapshot()
        gains = {
            c.value: cards_from_list(max(0, new - old) for old, new in zip(before["hands"][c], after["hands"][c]))
            for c in self.players
        }
        gains = {name: cards for name, cards in gains.items() if cards}

        match action.action_type:
            case ActionType.ROLL:
                total = sum(record.result)
                self._emit("roll", color, dice=record.result, total=total)
                if total != 7:
                    short = [r for i, r in enumerate(RESOURCES) if self._owed(total, r) > before["bank"][i]]
                    if gains or short:
                        self._emit("production", None, gains=gains, shortage=short)
            case ActionType.BUILD_ROAD:
                self._emit("build_road", color, edge=decision.edge)
            case ActionType.BUILD_SETTLEMENT:
                self._emit("build_settlement", color, node=decision.node)
                if gains:  # the second settlement of the setup
                    self._emit("production", None, gains=gains, shortage=[])
            case ActionType.BUILD_CITY:
                self._emit("build_city", color, node=decision.node)
            case ActionType.BUY_DEVELOPMENT_CARD:
                self._emit("buy_dev_card", color)
                self._emit("dev_card_drawn", color, visible_to=[color], card=record.result)
            case ActionType.PLAY_KNIGHT_CARD:
                self._emit("play_dev_card", color, card="KNIGHT")
            case ActionType.PLAY_ROAD_BUILDING:
                self._emit("play_dev_card", color, card="ROAD_BUILDING")
            case ActionType.PLAY_YEAR_OF_PLENTY:
                self._emit("play_dev_card", color, card="YEAR_OF_PLENTY", resources=decision.resources)
            case ActionType.PLAY_MONOPOLY:
                i = RESOURCES.index(decision.resource)
                taken = {c.value: before["hands"][c][i] for c in self.players if c != color}
                self._emit("play_dev_card", color, card="MONOPOLY", resource=decision.resource, taken=taken)
            case ActionType.MARITIME_TRADE:
                rate = self.translate.decision(action).rate
                self._emit("bank_trade", color, give=decision.give, want=decision.want, rate=rate)
            case ActionType.END_TURN:
                self.phase = "turn_end"
                self._emit("turn_end", color)

        # Playing Road Building doesn't end the trade phase (official FAQ).
        if action.action_type in BUILD_ACTIONS and self.phase != "road_building":
            self._has_built = True
        for award in ("longest_road", "largest_army"):
            if before[award] != after[award]:
                self._emit(award, after[award], previous=before[award].value if before[award] else None)
        self._record_state()

    def _snapshot(self) -> dict:
        state = self.game.state
        return {
            "hands": {c: get_player_freqdeck(state, c) for c in self.players},
            "bank": list(state.resource_freqdeck),
            "longest_road": state.board.road_color,
            "largest_army": get_largest_army(state)[0],
        }

    def _owed(self, number: int, resource: str) -> int:
        """How many cards of a resource a roll should pay out."""
        board = self.game.state.board
        robber = self.translate.hex_ids[board.robber_coordinate]
        return sum(
            {SETTLEMENT: 1, CITY: 2}[board.buildings[node][1]]
            for h in self.layout.hexes
            if h.number == number and h.resource == resource and h.id != robber
            for node in h.nodes
            if node in board.buildings
        )

    def _finish(self) -> GameResult:
        self.phase = "game_over"
        state = self.game.state
        winner = self.winner
        result = GameResult(
            seed=self.seed,
            winner=winner.value if winner else None,
            turns=self.turn,
            seats=[c.value for c in state.colors],
            names={c.value: p.name for c, p in self.players.items()},
            victory_points={c.value: get_actual_victory_points(state, c) for c in state.colors},
            trades=self.trades,
            errors=self.errors,
        )
        # Hidden victory point cards are revealed now.
        self._emit("game_end", winner, victory_points=result.victory_points)
        self._notify("on_game_end", result)
        for player in self.players.values():
            player.close_game()
        self._record("result", result.to_dict())
        for worker in self._workers.values():
            worker.close()
        return result

    # ----- Keeping records -----

    def _emit(self, type: str, player: Color | None, visible_to: list[Color] | None = None, **data) -> None:
        """Something happened: tell the players who can see it."""
        # Private events don't move the clock, so that a gap can't reveal them.
        self.time += visible_to is None
        names = tuple(c.value for c in visible_to) if visible_to else None
        event = Event(self.time, self.turn, type, player.value if player else None, freeze(data), names)
        witnesses = visible_to or list(self.players)
        for color in witnesses:
            self.events[color].append(event)
        self._record("event", plain(event))
        for color in witnesses:
            self._notify("on_event", event, only=color)

    def _record(self, type: str, data: dict) -> None:
        self.seq += 1
        for listener in self.listeners:
            listener.record(type, {"seq": self.seq, "turn": self.turn, "phase": self.phase, **data})

    def _record_state(self) -> None:
        if self.listeners:
            self._record("state", true_state(self.game))

    def _record_llm_calls(self, color: Color, method: str, calls: list[dict], decision_seq: int | None = None) -> None:
        """Log the LLM calls an agent made, with the decision they were for."""
        for call in calls:
            self._record("llm_call", {"player": color.value, "method": method, "decision_seq": decision_seq, **call})

    def _record_error(self, color: Color, method: str, kind: str, problem: str, decision) -> None:
        error = {"player": color.value, "method": method, "kind": kind, "problem": problem, "answer": repr(decision)[:500]}
        self.errors.append({"turn": self.turn, **error})
        self._record("error", error)


def play_game(players: dict[str, Player], seed: int = 0, config: GameConfig | None = None, **kwargs) -> GameResult:
    """Play one game and return the result.

    Example::

        play_game({"RED": Player(), "BLUE": Player("W"), "WHITE": Player()}, seed=1)
    """
    return Referee(players, seed=seed, config=config, **kwargs).play()
