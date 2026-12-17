"""The fixed parts of the board, and translation to and from Catanatron's format."""

from __future__ import annotations

from dataclasses import dataclass, field

from catanatron.models.board import STATIC_GRAPH
from catanatron.models.enums import Action, ActionType
from catanatron.models.map import PORT_DIRECTION_TO_NODEREFS

from catan.types import (
    BankTrade,
    BuildCity,
    BuildRoad,
    BuildSettlement,
    BuyDevCard,
    Decision,
    EndTurn,
    FrozenDict,
    MoveRobber,
    PlayKnight,
    PlayMonopoly,
    PlayRoadBuilding,
    PlayYearOfPlenty,
    RollDice,
    freeze,
)


@dataclass(frozen=True)
class Hex:
    """A land hex. ``resource`` and ``number`` are None for the desert."""

    id: int
    resource: str | None
    number: int | None
    nodes: tuple[int, ...]


@dataclass(frozen=True)
class Port:
    """A harbor. ``resource`` is ``"ANY"`` for 3:1 harbors. ``ratio`` is how many cards you give."""

    resource: str
    ratio: int
    nodes: tuple[int, ...]


@dataclass(frozen=True)
class BoardLayout:
    """The parts of the board that never change during a game.

    Nodes (0 to 53) are the corners where settlements go. Edges are pairs of nodes.
    """

    hexes: tuple[Hex, ...]
    ports: tuple[Port, ...]
    _hexes_at: FrozenDict = field(repr=False, compare=False, default_factory=FrozenDict)

    def hexes_at(self, node: int) -> tuple[Hex, ...]:
        """The hexes touching a node."""
        return self._hexes_at[node]

    def neighbors(self, node: int) -> tuple[int, ...]:
        """The nodes one road away."""
        return tuple(sorted(n for n in STATIC_GRAPH.neighbors(node) if n in self._hexes_at))

    def to_dict(self) -> dict:
        return {
            "hexes": [
                {"id": h.id, "resource": h.resource, "number": h.number, "nodes": list(h.nodes)} for h in self.hexes
            ],
            "ports": [{"resource": p.resource, "ratio": p.ratio, "nodes": list(p.nodes)} for p in self.ports],
        }


def read_layout(catan_map) -> BoardLayout:
    """Describe a Catanatron map."""
    hexes = tuple(
        Hex(t.id, t.resource, t.number, tuple(t.nodes.values())) for _, t in sorted(catan_map.tiles_by_id.items())
    )
    ports = tuple(
        Port(p.resource or "ANY", 2 if p.resource else 3, tuple(p.nodes[r] for r in PORT_DIRECTION_TO_NODEREFS[p.direction]))
        for _, p in sorted(catan_map.ports_by_id.items())
    )
    return make_layout(hexes, ports)


def make_layout(hexes: tuple[Hex, ...], ports: tuple[Port, ...]) -> BoardLayout:
    """A layout that also knows which hexes touch each node."""
    at: dict[int, list[Hex]] = {}
    for h in hexes:
        for node in h.nodes:
            at.setdefault(node, []).append(h)
    return BoardLayout(hexes, ports, freeze(at))


class Translator:
    """Converts Catanatron actions to decisions, and hex ids to coordinates."""

    def __init__(self, catan_map):
        self.coordinates = {tile.id: coordinate for coordinate, tile in catan_map.land_tiles.items()}
        self.hex_ids = {coordinate: hex_id for hex_id, coordinate in self.coordinates.items()}

    def decision(self, action: Action) -> Decision:
        """The decision that means the same as a Catanatron action."""
        value = action.value
        match action.action_type:
            case ActionType.ROLL:
                return RollDice()
            case ActionType.END_TURN:
                return EndTurn()
            case ActionType.BUILD_ROAD:
                return BuildRoad(value)
            case ActionType.BUILD_SETTLEMENT:
                return BuildSettlement(value)
            case ActionType.BUILD_CITY:
                return BuildCity(value)
            case ActionType.BUY_DEVELOPMENT_CARD:
                return BuyDevCard()
            case ActionType.PLAY_KNIGHT_CARD:
                return PlayKnight()
            case ActionType.PLAY_ROAD_BUILDING:
                return PlayRoadBuilding()
            case ActionType.PLAY_YEAR_OF_PLENTY:
                return PlayYearOfPlenty(value)
            case ActionType.PLAY_MONOPOLY:
                return PlayMonopoly(value)
            case ActionType.MARITIME_TRADE:
                return BankTrade(value[0], value[-1], rate=sum(r is not None for r in value[:-1]))
            case ActionType.MOVE_ROBBER:
                return MoveRobber(self.hex_ids[value[0]], value[1].value if value[1] else None)
        raise ValueError(f"no decision matches {action}")
