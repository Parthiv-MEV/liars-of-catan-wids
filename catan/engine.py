"""Catanatron with its rule errors corrected.

``LiarsGame`` is a thin subclass of Catanatron's ``Game``. It handles the board,
building, development cards and production. Trading between players, chat and turn
order live in ``referee.py``.

The corrections are described in docs/ENGINE_NOTES.md, section 5. Because ``copy()``
returns another ``LiarsGame``, the built-in bots also use them when they look ahead.
"""

from __future__ import annotations

import random
from collections import defaultdict

from catanatron.game import Game
from catanatron.models.actions import generate_playable_actions
from catanatron.models.enums import CITY, RESOURCES, SETTLEMENT, Action, ActionRecord, ActionType
from catanatron.models.player import Color, Player
from catanatron.state_functions import (
    get_actual_victory_points,
    get_player_freqdeck,
    player_freqdeck_add,
    player_freqdeck_subtract,
    player_key,
)

from catan.config import GameConfig

MIN_LONGEST_ROAD = 5
# The most cards of one resource that a single roll can pay out (2 hexes, 3 cities each).
MAX_PAYOUT = 12

# Catanatron builds these options from Python sets of strings, so their order changes
# from one Python process to the next. We sort them to keep games reproducible.
_UNORDERED = (ActionType.MOVE_ROBBER, ActionType.PLAY_YEAR_OF_PLENTY, ActionType.MARITIME_TRADE)


class LiarsGame(Game):
    """A Catanatron game that follows the official rules.

    Args:
        colors: the players in seat order. The first one starts.
        seed: fixes the board, the dice, the dev card deck and the steals.
        config: rules; see :class:`GameConfig`.
    """

    def __init__(self, colors: list[Color], seed: int = 0, config: GameConfig | None = None):
        config = config or GameConfig()
        if len(set(colors)) != len(colors):
            raise ValueError("every player needs a different color")
        super().__init__(
            _players_for_seating(colors, seed),
            seed=seed,
            discard_limit=config.discard_limit,
            friendly_robber=config.friendly_robber,
            vps_to_win=config.vps_to_win,
            number_placement=config.number_placement,
        )
        self.id = f"game-{seed}"
        self.chance: Chance | None = Chance(seed)
        self._sort_actions()

    def copy(self) -> "LiarsGame":
        """Copy the game. Copies don't share the real game's dice."""
        game = super().copy()
        game.__class__ = type(self)
        game.chance = None
        return game

    def execute(self, action: Action, validate_action: bool = True, action_record=None) -> ActionRecord:
        """Apply an action, then correct what Catanatron gets wrong about it."""
        state = self.state
        kind = action.action_type
        if action_record is None and self.chance is not None:
            action_record = self.chance.decide(action, state)

        holder_before = state.board.road_color
        bank_before = list(state.resource_freqdeck) if kind == ActionType.ROLL else None

        record = super().execute(action, validate_action=validate_action, action_record=action_record)

        if kind == ActionType.ROLL and sum(record.result) != 7 and min(bank_before) < MAX_PAYOUT:
            if self._pay_single_player_shortage(bank_before, sum(record.result)):
                self.playable_actions = generate_playable_actions(state)
        elif kind in (ActionType.BUILD_ROAD, ActionType.BUILD_SETTLEMENT):
            self._correct_longest_road(action, holder_before)
        self._sort_actions()
        return record

    def winning_color(self) -> Color | None:
        """The winner, or None. You can only win on your own turn."""
        color = self.state.colors[self.state.current_turn_index]
        return color if get_actual_victory_points(self.state, color) >= self.vps_to_win else None

    def transfer(self, a: Color, a_gives: list[int], b: Color, b_gives: list[int]) -> None:
        """Swap cards between two players.

        ``a_gives`` and ``b_gives`` are card counts in Catanatron's resource order.

        Raises:
            ValueError: if either player doesn't hold the cards. Nothing moves then.
        """
        for color, cards in ((a, a_gives), (b, b_gives)):
            if min(cards) < 0 or not self.holds(color, cards):
                raise ValueError(f"{color.value} can't pay {cards}")
        for giver, taker, cards in ((a, b, a_gives), (b, a, b_gives)):
            player_freqdeck_subtract(self.state, giver, cards)
            player_freqdeck_add(self.state, taker, cards)
        self.playable_actions = generate_playable_actions(self.state)
        self._sort_actions()

    def holds(self, color: Color, cards: list[int]) -> bool:
        """True if the player has at least these cards."""
        return all(have >= need for have, need in zip(get_player_freqdeck(self.state, color), cards))

    # ----- Corrections -----

    def _pay_single_player_shortage(self, bank_before: list[int], number: int) -> bool:
        """If the bank can't pay a resource and only one player is owed it, pay what is left."""
        owed: dict[str, dict[Color, int]] = defaultdict(lambda: defaultdict(int))
        board = self.state.board
        for coordinate, tile in board.map.land_tiles.items():
            if tile.number != number or coordinate == board.robber_coordinate:
                continue
            for node in tile.nodes.values():
                if node in board.buildings:
                    color, building = board.buildings[node]
                    owed[tile.resource][color] += {SETTLEMENT: 1, CITY: 2}[building]

        paid = False
        for resource, players in owed.items():
            index = RESOURCES.index(resource)
            left = bank_before[index]
            if len(players) == 1 and 0 < left < sum(players.values()):
                (color,) = players
                self.state.player_state[f"{player_key(self.state, color)}_{resource}_IN_HAND"] += left
                self.state.resource_freqdeck[index] -= left
                paid = True
        return paid

    def _correct_longest_road(self, action: Action, holder_before: Color | None) -> None:
        """Recalculate road lengths, who holds Longest Road, and the points for it."""
        state, board = self.state, self.state.board
        if action.action_type == ActionType.BUILD_ROAD:
            changed = {action.color}
        else:  # a settlement can cut opponents' roads
            changed = {
                color
                for neighbor in _neighbors(action.value)
                if (color := board.get_edge_color((action.value, neighbor))) is not None
            }
        for color in changed:
            board.road_lengths[color] = road_length(board, color)

        holder = longest_road_holder(board.road_lengths, holder_before)
        board.road_color = holder
        board.road_length = board.road_lengths[holder] if holder else 0
        for color in state.colors:
            key = player_key(state, color)
            state.player_state[f"{key}_LONGEST_ROAD_LENGTH"] = board.road_lengths[color]
            change = 2 * ((color == holder) - bool(state.player_state[f"{key}_HAS_ROAD"]))
            state.player_state[f"{key}_HAS_ROAD"] = color == holder
            state.player_state[f"{key}_VICTORY_POINTS"] += change
            state.player_state[f"{key}_ACTUAL_VICTORY_POINTS"] += change

    def _sort_actions(self) -> None:
        if any(a.action_type in _UNORDERED for a in self.playable_actions):
            fixed = [a for a in self.playable_actions if a.action_type not in _UNORDERED]
            loose = [a for a in self.playable_actions if a.action_type in _UNORDERED]
            self.playable_actions = fixed + sorted(loose, key=lambda a: (a.action_type.value, str(a.value)))


class Chance:
    """Every random outcome of the real game, each kind from its own random stream.

    The n-th dice roll of a seed is therefore always the same, whatever the players
    (or the bots' lookahead) do. That makes agents much easier to compare.
    """

    def __init__(self, seed: int):
        self.dice = random.Random(f"{seed}:dice")
        self.steals = random.Random(f"{seed}:steals")

    def decide(self, action: Action, state) -> ActionRecord | None:
        """The outcome of a chance action, or None if the action isn't random."""
        if action.action_type == ActionType.ROLL:
            return ActionRecord(action, (self.dice.randint(1, 6), self.dice.randint(1, 6)))
        if action.action_type == ActionType.MOVE_ROBBER and action.value[1] is not None:
            hand = get_player_freqdeck(state, action.value[1])
            cards = [r for r, n in zip(RESOURCES, hand) for _ in range(n)]
            return ActionRecord(action, cards[int(self.steals.random() * len(cards))])
        return None  # the dev card deck is shuffled once, when the game is created


def road_length(board, color: Color) -> int:
    """Length of a player's longest continuous road.

    Opponents' settlements and cities end a road, but the piece leading up to one
    still counts.
    """
    edges = {tuple(sorted(edge)) for edge, owner in board.roads.items() if owner == color}
    paths = defaultdict(list)
    for a, b in edges:
        paths[a].append(b)
        paths[b].append(a)

    best = 0
    for start in paths:
        stack = [(start, frozenset())]
        while stack:
            node, used = stack.pop()
            best = max(best, len(used))
            if used and board.is_enemy_node(node, color):
                continue
            for neighbor in paths[node]:
                edge = (node, neighbor) if node < neighbor else (neighbor, node)
                if edge not in used:
                    stack.append((neighbor, used | {edge}))
    return best


def longest_road_holder(lengths: dict[Color, int], current: Color | None) -> Color | None:
    """Who holds Longest Road, given everyone's road lengths and the current holder."""
    best = max(lengths.values(), default=0)
    if best < MIN_LONGEST_ROAD:
        return None
    leaders = [color for color, length in lengths.items() if length == best]
    if current in leaders:
        return current
    return leaders[0] if len(leaders) == 1 else None


def _neighbors(node: int):
    from catanatron.models.board import STATIC_GRAPH

    return STATIC_GRAPH.neighbors(node)


def _players_for_seating(colors: list[Color], seed: int) -> list[Player]:
    """Order the players so that Catanatron's shuffle puts them in the seats we want."""
    order = random.Random(seed).sample(range(len(colors)), len(colors))
    players: list = [None] * len(colors)
    for seat, position in enumerate(order):
        players[position] = Player(colors[seat])
    return players
