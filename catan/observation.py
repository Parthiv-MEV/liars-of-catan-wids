"""What an agent is allowed to see.

``build_observation`` is the only place where game state turns into something an agent
receives. It copies public facts and the player's own cards, and nothing else.
tests/test_hidden_information.py checks this.
"""

from __future__ import annotations

from dataclasses import dataclass

from catanatron.models.enums import CITY, ROAD, SETTLEMENT
from catanatron.models.player import Color
from catanatron.state_functions import (
    get_dev_cards_in_hand,
    get_player_freqdeck,
    player_can_play_dev,
    player_key,
    player_num_resource_cards,
)

from catan.board import BoardLayout
from catan.engine import LiarsGame
from catan.types import (
    DEV_CARDS,
    RESOURCES,
    Event,
    FrozenDict,
    Message,
    Offer,
    Response,
    cards_from_list,
    plain,
    show_cards,
)


@dataclass(frozen=True)
class PlayerView:
    """What everyone can see about a player.

    Attributes:
        resource_cards: how many resource cards they hold.
        dev_cards: how many unplayed development cards they hold.
        played: development cards they have played.
        visible_vp: victory points everyone can count. Hidden victory point cards aren't included.
        ports: harbors they can use, e.g. ``("ORE", "ANY")``.
        pieces_left: roads, settlements and cities they can still build.
    """

    color: str
    resource_cards: int
    dev_cards: int
    played: FrozenDict
    visible_vp: int
    settlements: tuple[int, ...]
    cities: tuple[int, ...]
    roads: tuple[tuple[int, int], ...]
    road_length: int
    longest_road: bool
    largest_army: bool
    ports: tuple[str, ...]
    pieces_left: FrozenDict


@dataclass(frozen=True)
class Limits:
    """What you can still do this turn.

    Attributes:
        offers_left: trade proposals you can still make.
        messages_left: messages you can still send.
        rounds_left: how many more offers the active player can make in this negotiation.
        can_counter: whether you can answer the current offer with a counter-offer.
    """

    offers_left: int = 0
    messages_left: int = 0
    rounds_left: int = 0
    can_counter: bool = False


@dataclass(frozen=True)
class Observation:
    """Everything you know at one moment. Read-only.

    Attributes:
        me: your color.
        turn: turn number (0 is the setup phase).
        phase: what is happening, e.g. ``"main"``, ``"robber"`` or ``"answer_offer"``.
        active_player: whose turn it is.
        seats: colors in turn order.
        hand: your resource cards.
        dev_cards: your unplayed development cards.
        playable_dev_cards: which of them you could play right now.
        my_vp: your real victory points, including hidden victory point cards.
        players: public information about everyone, including you.
        board: hexes and harbors.
        robber: the hex the robber is on.
        dev_cards_left: cards left in the development card deck.
        events: everything you have seen happen, oldest first.
        messages: every message you could read, oldest first.
        offers: offers and counter-offers in the current negotiation, oldest first.
        responses: answers to the current offer.
        limits: how many offers and messages you have left.
        vps_to_win: victory points needed to win.
    """

    me: str
    turn: int
    phase: str
    active_player: str
    seats: tuple[str, ...]
    hand: FrozenDict
    dev_cards: FrozenDict
    playable_dev_cards: tuple[str, ...]
    my_vp: int
    players: FrozenDict
    board: BoardLayout
    robber: int
    dev_cards_left: int
    events: tuple[Event, ...] = ()
    messages: tuple[Message, ...] = ()
    offers: tuple[Offer, ...] = ()
    responses: tuple[Response, ...] = ()
    limits: Limits = Limits()
    vps_to_win: int = 10

    @property
    def my_turn(self) -> bool:
        """True if it is your turn."""
        return self.me == self.active_player

    @property
    def opponents(self) -> tuple[str, ...]:
        """The other players, in turn order starting after you."""
        i = self.seats.index(self.me)
        return self.seats[i + 1 :] + self.seats[:i]

    def to_dict(self) -> dict:
        """A plain dict, ready for JSON."""
        return plain({name: getattr(self, name) for name in self.__dataclass_fields__})

    def to_text(self, max_events: int = 15, max_messages: int = 15) -> str:
        """A short description in plain English, meant for LLM prompts."""
        hexes = {h.id: h for h in self.board.hexes}

        def spot(node):
            return "/".join(f"{h.resource} {h.number}" for h in self.board.hexes_at(node) if h.resource) or "DESERT"

        def places(nodes):
            return "; ".join(f"node {n} ({spot(n)})" for n in nodes) or "none"

        whose = "your turn" if self.my_turn else f"{self.active_player}'s turn"
        robber = hexes[self.robber]
        lines = [
            f"You are {self.me}. Turn {self.turn}, {whose}. Phase: {self.phase}. First to {self.vps_to_win} points wins.",
            f"Your cards: {show_cards(self.hand)}.",
            f"Your development cards: {show_cards(self.dev_cards)}.",
            f"Your victory points: {self.my_vp}.",
            f"The robber is on hex {robber.id} ({f'{robber.resource} {robber.number}' if robber.resource else 'desert'}).",
            "",
            "Players:",
        ]
        for color in self.seats:
            p = self.players[color]
            extras = [text for flag, text in ((p.longest_road, "Longest Road"), (p.largest_army, "Largest Army")) if flag]
            lines.append(
                f"- {color}{' (you)' if color == self.me else ''}: {p.visible_vp} visible points, "
                f"{p.resource_cards} resource cards, {p.dev_cards} unplayed development cards, "
                f"{p.played.get('KNIGHT', 0)} knights played, longest road {p.road_length}"
                f"{', has ' + ' and '.join(extras) if extras else ''}."
            )
            lines.append(f"  Settlements: {places(p.settlements)}. Cities: {places(p.cities)}.")
            if p.ports:
                lines.append(f"  Harbors: {', '.join(p.ports)}.")
        recent = [e for e in self.events[-3 * max_events :] if e.type not in ("turn_start", "turn_end")]
        if recent and max_events:
            lines += ["", "Recent events:"]
            lines += [f"- [turn {e.turn}] {describe_event(e)}" for e in recent[-max_events:]]
        if self.messages and max_messages:
            lines += ["", "Recent messages:"]
            for m in self.messages[-max_messages:]:
                to = f" to {m.to}" if m.to else ""
                lines.append(f"- [turn {m.turn}] {m.sender}{to}{' (private)' if m.private else ''}: {m.text}")
        if self.offers:
            lines += ["", "Current negotiation:"]
            lines += [f"- Offer {o.id}: {o} (to {', '.join(o.to)})" for o in self.offers]
            lines += [f"- {r.player} answered: {r.answer}" for r in self.responses]
        return "\n".join(lines)


def describe_event(event: Event) -> str:
    """One event in words."""
    who, d = event.player, event.data
    match event.type:
        case "roll":
            return f"{who} rolled {d['total']}."
        case "production":
            return "Production: " + ", ".join(f"{c} got {show_cards(g)}" for c, g in d["gains"].items()) + "."
        case "steal":
            return f"{who} stole a card from {d['victim']}." if d["stolen"] else f"{who} found no card to steal from {d['victim']}."
        case "steal_card":
            return f"The stolen card was {d['resource']}."
        case "trade":
            return "Trade: " + ", ".join(f"{c} gave {show_cards(g)}" for c, g in d["gave"].items()) + "."
        case "gift":
            return f"{d['from']} gave {d['to']} {show_cards(d['cards'])} for nothing."
        case "trade_failed":
            return f"A trade between {who} and {d['partner']} failed: {' and '.join(d['cannot_pay'])} couldn't pay."
        case "offer":
            return f"{who} offered {show_cards(d['give'])} for {show_cards(d['want'])} to {', '.join(d['to'])}."
        case "bank_trade":
            return f"{who} gave the bank {d['rate']} {d['give']} for 1 {d['want']}."
        case "response":
            return f"{who} {({'accept': 'accepted', 'reject': 'rejected', 'counter': 'made a counter-offer to'})[d['answer']]} the offer."
        case "offer_closed":
            return f"{who}'s offer was {d['outcome']}."
        case "build_road":
            return f"{who} built a road from node {d['edge'][0]} to {d['edge'][1]}."
        case "build_settlement":
            return f"{who} built a settlement on node {d['node']}."
        case "build_city":
            return f"{who} built a city on node {d['node']}."
        case "buy_dev_card":
            return f"{who} bought a development card."
        case "dev_card_drawn":
            return f"{who} drew {d['card']}."
        case "play_dev_card":
            text = f"{who} played {d['card']}"
            if d["card"] == "YEAR_OF_PLENTY":
                return f"{text} and took {' and '.join(d['resources'])}."
            if d["card"] == "MONOPOLY":
                taken = ", ".join(f"{n} from {c}" for c, n in d["taken"].items() if n) or "nothing"
                return f"{text} and took all {d['resource']}: {taken}."
            return f"{text}."
        case "discard":
            return f"{who} discarded {show_cards(d['cards']) if 'cards' in d else str(d['count']) + ' cards'}."
        case "robber":
            return f"{who} moved the robber to hex {d['hex']}."
        case "longest_road" | "largest_army":
            award = "Longest Road" if event.type == "longest_road" else "Largest Army"
            if not who:
                return f"Nobody has {award} any more."
            return f"{who} took {award}{' from ' + d['previous'] if d['previous'] else ''}."
        case "game_end":
            points = ", ".join(f"{c} {n}" for c, n in d["victory_points"].items())
            return f"{who or 'Nobody'} won. Points: {points}."
    details = ", ".join(f"{k} {show_cards(v) if isinstance(v, dict) else v}" for k, v in d.items())
    return f"{who or 'Game'}: {event.type.replace('_', ' ')}{' (' + details + ')' if details else ''}."


def build_observation(
    game: LiarsGame,
    layout: BoardLayout,
    hex_ids: dict,
    color: Color,
    turn: int,
    phase: str,
    events: list[Event] = (),
    messages: list[Message] = (),
    offers: tuple[Offer, ...] = (),
    responses: tuple[Response, ...] = (),
    limits: Limits = Limits(),
) -> Observation:
    """Build ``color``'s view of the game.

    ``events`` and ``messages`` must already contain only what this player may see.
    """
    state = game.state
    key = player_key(state, color)
    active = state.colors[state.current_turn_index]
    hand = cards_from_list(get_player_freqdeck(state, color))
    dev_cards = FrozenDict({c: n for c in DEV_CARDS if (n := get_dev_cards_in_hand(state, color, c))})
    playable = ()
    if color == active and not state.is_initial_build_phase:
        playable = tuple(c for c in DEV_CARDS if c != "VICTORY_POINT" and player_can_play_dev(state, color, c))
    return Observation(
        me=color.value,
        turn=turn,
        phase=phase,
        active_player=active.value,
        seats=tuple(c.value for c in state.colors),
        hand=hand,
        dev_cards=dev_cards,
        playable_dev_cards=playable,
        my_vp=state.player_state[f"{key}_ACTUAL_VICTORY_POINTS"],
        players=FrozenDict({c.value: _player_view(game, c) for c in state.colors}),
        board=layout,
        robber=hex_ids[state.board.robber_coordinate],
        dev_cards_left=len(state.development_listdeck),
        events=tuple(events),
        messages=tuple(messages),
        offers=offers,
        responses=responses,
        limits=limits,
        vps_to_win=game.vps_to_win,
    )


def _player_view(game: LiarsGame, color: Color) -> PlayerView:
    """Public information only. Anything added here is shown to every player."""
    state = game.state
    key = player_key(state, color)
    ps = state.player_state
    buildings = state.buildings_by_color[color]
    ports = state.board.get_player_port_resources(color)
    return PlayerView(
        color=color.value,
        resource_cards=player_num_resource_cards(state, color),
        dev_cards=get_dev_cards_in_hand(state, color),
        played=FrozenDict({c: n for c in DEV_CARDS if (n := ps[f"{key}_PLAYED_{c}"])}),
        visible_vp=ps[f"{key}_VICTORY_POINTS"],
        settlements=tuple(buildings[SETTLEMENT]),
        cities=tuple(buildings[CITY]),
        roads=tuple(tuple(sorted(edge)) for edge in buildings[ROAD]),
        road_length=ps[f"{key}_LONGEST_ROAD_LENGTH"],
        longest_road=bool(ps[f"{key}_HAS_ROAD"]),
        largest_army=bool(ps[f"{key}_HAS_ARMY"]),
        ports=tuple(r for r in RESOURCES if r in ports) + (("ANY",) if None in ports else ()),
        pieces_left=FrozenDict(
            roads=ps[f"{key}_ROADS_AVAILABLE"],
            settlements=ps[f"{key}_SETTLEMENTS_AVAILABLE"],
            cities=ps[f"{key}_CITIES_AVAILABLE"],
        ),
    )


def true_state(game: LiarsGame) -> dict:
    """The complete hidden state, for logs and analysis. Never give this to an agent."""
    state = game.state
    ps = state.player_state
    players = {}
    for color in state.colors:
        key = player_key(state, color)
        players[color.value] = {
            "hand": dict(cards_from_list(get_player_freqdeck(state, color))),
            "dev_cards": {c: n for c in DEV_CARDS if (n := ps[f"{key}_{c}_IN_HAND"])},
            "vp": ps[f"{key}_ACTUAL_VICTORY_POINTS"],
            "visible_vp": ps[f"{key}_VICTORY_POINTS"],
        }
    return {"players": players, "bank": dict(cards_from_list(state.resource_freqdeck)), "dev_cards_left": len(state.development_listdeck)}
