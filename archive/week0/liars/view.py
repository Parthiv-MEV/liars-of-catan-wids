"""Read the game state *fairly*: your own private info plus public info.

In real Catan you can see your own cards, everyone's buildings, how many cards
each player holds and their visible victory points, but NOT what cards the
others hold or their hidden victory-point cards. Use only these helpers to read
the game. Reading other players' hands from ``game.state`` directly is cheating,
and ``evaluate.py`` warns about agents that do.

Every function takes the ``game`` your agent receives and a player ``color``.
"""

from __future__ import annotations

from typing import Optional

from catanatron.models.enums import CITY, DEVELOPMENT_CARDS, RESOURCES, ROAD, SETTLEMENT
from catanatron.models.map import number_probability
from catanatron.models.player import Color
from catanatron.state_functions import (
    get_actual_victory_points,
    get_dev_cards_in_hand,
    get_largest_army,
    get_longest_road_color,
    get_played_dev_cards,
    get_player_freqdeck,
    get_visible_victory_points,
    player_num_dev_cards,
    player_num_resource_cards,
)

#: What each build costs.
BUILD_COSTS: dict[str, dict[str, int]] = {
    "ROAD": {"WOOD": 1, "BRICK": 1},
    "SETTLEMENT": {"WOOD": 1, "BRICK": 1, "SHEEP": 1, "WHEAT": 1},
    "CITY": {"WHEAT": 2, "ORE": 3},
    "DEVELOPMENT_CARD": {"SHEEP": 1, "WHEAT": 1, "ORE": 1},
}


# ----- Your own (private) information ---------------------------------------------


def my_hand(game, color: Color) -> dict[str, int]:
    """Your resource cards, e.g. ``{"WOOD": 1, "BRICK": 0, "SHEEP": 2, "WHEAT": 0, "ORE": 1}``."""
    return dict(zip(RESOURCES, get_player_freqdeck(game.state, color)))


def my_dev_cards(game, color: Color) -> dict[str, int]:
    """Your unplayed development cards, e.g. ``{"KNIGHT": 1, ...}``."""
    return {card: get_dev_cards_in_hand(game.state, color, card) for card in DEVELOPMENT_CARDS}


def my_victory_points(game, color: Color) -> int:
    """Your true victory points, including your hidden victory-point cards."""
    return get_actual_victory_points(game.state, color)


# ----- Public information ---------------------------------------------------------


def players(game) -> list[Color]:
    """All players in seat (turn) order."""
    return list(game.state.colors)


def opponents(game, color: Color) -> list[Color]:
    """Everyone except ``color``, in seat order."""
    return [c for c in game.state.colors if c != color]


def turn_number(game) -> int:
    """Number of completed turns (initial placement turns included)."""
    return game.state.num_turns


def whose_turn(game) -> Color:
    """The player whose turn it is."""
    return game.state.colors[game.state.current_turn_index]


def victory_points(game, color: Color) -> int:
    """Visible victory points of any player (hidden VP cards are not counted)."""
    return get_visible_victory_points(game.state, color)


def leader(game) -> Color:
    """The player with the most visible victory points (ties: earliest seat)."""
    return max(game.state.colors, key=lambda c: victory_points(game, c))


def num_resource_cards(game, color: Color) -> int:
    """How many resource cards a player holds (the count is public, the cards are not)."""
    return player_num_resource_cards(game.state, color)


def num_dev_cards(game, color: Color) -> int:
    """How many unplayed development cards a player holds."""
    return player_num_dev_cards(game.state, color)


def knights_played(game, color: Color) -> int:
    """How many knights a player has played."""
    return get_played_dev_cards(game.state, color, "KNIGHT")


def has_longest_road(game, color: Color) -> bool:
    """True if ``color`` holds the Longest Road card."""
    return get_longest_road_color(game.state) == color


def has_largest_army(game, color: Color) -> bool:
    """True if ``color`` holds the Largest Army card."""
    return get_largest_army(game.state)[0] == color


def buildings(game, color: Color) -> dict[str, int]:
    """How many settlements, cities and roads a player has on the board."""
    owned = game.state.buildings_by_color[color]
    return {
        "SETTLEMENT": len(owned[SETTLEMENT]),
        "CITY": len(owned[CITY]),
        "ROAD": len(owned[ROAD]),
    }


def production(game, color: Color) -> dict[str, float]:
    """Expected resource cards per dice roll, by resource (tiles under the robber count as 0).

    Example: a settlement on a 6-WHEAT tile gives WHEAT 5/36 = 0.139 per roll.
    """
    board = game.state.board
    robbed = board.map.land_tiles[board.robber_coordinate]
    result = {r: 0.0 for r in RESOURCES}
    owned = game.state.buildings_by_color[color]
    for multiplier, nodes in ((1, owned[SETTLEMENT]), (2, owned[CITY])):
        for node_id in nodes:
            for tile in board.map.adjacent_tiles[node_id]:
                if tile.resource is None or tile.id == robbed.id:
                    continue  # desert, or blocked by the robber
                result[tile.resource] += multiplier * number_probability(tile.number)
    return result


def ports(game, color: Color) -> list[str]:
    """The ports a player can use, e.g. ``["3:1", "WOOD 2:1"]``."""
    found = game.state.board.get_player_port_resources(color)
    return sorted("3:1" if r is None else f"{r} 2:1" for r in found)


def can_build_settlement_somewhere(game, color: Color) -> bool:
    """True if there is a legal empty spot for a new settlement (ignoring cost)."""
    owned = game.state.buildings_by_color[color]
    return len(owned[SETTLEMENT]) + len(owned[CITY]) < 9 and bool(
        game.state.board.buildable_node_ids(color)
    )


def robber_tile(game) -> tuple:
    """Cube coordinate of the tile the robber is on."""
    return game.state.board.robber_coordinate


def tile_info(game, coordinate: tuple) -> tuple[Optional[str], Optional[int]]:
    """``(resource, number)`` of a land tile, e.g. ``("WHEAT", 6)``. Desert: ``(None, None)``."""
    tile = game.state.board.map.land_tiles[coordinate]
    return tile.resource, tile.number


def players_on_tile(game, coordinate: tuple) -> list[Color]:
    """Players with a settlement or city touching the tile."""
    tile = game.state.board.map.land_tiles[coordinate]
    found = []
    for node_id in tile.nodes.values():
        building = game.state.board.buildings.get(node_id)
        if building is not None and building[0] not in found:
            found.append(building[0])
    return found


# ----- Small helpers for reasoning about cards ---------------------------------------


def missing_cards(hand: dict[str, int], cost: dict[str, int]) -> dict[str, int]:
    """Cards you still need to pay ``cost``, e.g. ``{"ORE": 1}``. Empty dict = affordable."""
    return {r: n - hand.get(r, 0) for r, n in cost.items() if hand.get(r, 0) < n}


def can_afford(hand: dict[str, int], cost: dict[str, int]) -> bool:
    """True if ``hand`` contains ``cost``."""
    return not missing_cards(hand, cost)


# ----- Text summary, handy for LLM prompts ------------------------------------------


def _fmt_cards(cards: dict[str, int]) -> str:
    parts = [f"{n} {r}" for r, n in cards.items() if n]
    return ", ".join(parts) if parts else "nothing"


def render_state(game, color: Color) -> str:
    """Describe the game from ``color``'s point of view, in plain text (no hidden info)."""
    hand = my_hand(game, color)
    lines = [
        f"You are {color.value}. Turn {turn_number(game)}. It is {whose_turn(game).value}'s turn. "
        f"First to {game.vps_to_win} victory points wins.",
        f"Your hand ({sum(hand.values())} cards): {_fmt_cards(hand)}.",
        f"Your development cards: {_fmt_cards(my_dev_cards(game, color))}.",
        f"Your victory points: {my_victory_points(game, color)} "
        f"(others see {victory_points(game, color)}).",
        _describe_player(game, color, "Your"),
        "",
        "Opponents:",
    ]
    for other in opponents(game, color):
        lines.append(
            f"- {other.value}: {victory_points(game, other)} visible VP, "
            f"{num_resource_cards(game, other)} resource cards, "
            f"{num_dev_cards(game, other)} dev cards. " + _describe_player(game, other, "Their")
        )
    resource, number = tile_info(game, robber_tile(game))
    blocked = ", ".join(c.value for c in players_on_tile(game, robber_tile(game))) or "nobody"
    lines += [
        "",
        f"The robber is on the {resource or 'DESERT'} {number or ''} tile, blocking {blocked}.",
        "Build costs: "
        + "; ".join(f"{b.lower().replace('_', ' ')} = {_fmt_cards(c)}" for b, c in BUILD_COSTS.items())
        + ".",
    ]
    return "\n".join(lines)


def _describe_player(game, color: Color, possessive: str) -> str:
    built = buildings(game, color)
    prod = production(game, color)
    prod_text = ", ".join(f"{r} {p:.2f}" for r, p in prod.items() if p > 0) or "nothing"
    extras = []
    if has_longest_road(game, color):
        extras.append("holds Longest Road")
    if has_largest_army(game, color):
        extras.append("holds Largest Army")
    port_list = ports(game, color)
    return (
        f"{possessive} board: {built['SETTLEMENT']} settlements, {built['CITY']} cities, "
        f"{built['ROAD']} roads, {knights_played(game, color)} knights played"
        + (f", {', '.join(extras)}" if extras else "")
        + f". Ports: {', '.join(port_list) or 'none'}. Expected cards per roll: {prod_text}."
    )
