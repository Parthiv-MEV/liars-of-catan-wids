"""Where things are on a drawing of the board.

One unit is the side of a hex. ``x`` grows to the right and ``y`` downwards. Hexes have a
corner on top. All boards have the same shape; only resources and numbers change.
"""

from __future__ import annotations

from math import sqrt

#: Column and row of every hex, by id: 0 is the center, then two rings around it.
_HEXES = (
    (0, 0), (1, 0), (0, 1), (-1, 1), (-1, 0), (0, -1), (1, -1), (2, 0), (1, 1), (0, 2),
    (-1, 2), (-2, 2), (-2, 1), (-2, 0), (-1, -1), (0, -2), (1, -2), (2, -2), (2, -1),
)  # fmt: skip

#: Corners, in the order in which ``Hex.nodes`` lists them: top first, then clockwise.
_CORNERS = ((0, -1), (sqrt(3) / 2, -0.5), (sqrt(3) / 2, 0.5), (0, 1), (-sqrt(3) / 2, 0.5), (-sqrt(3) / 2, -0.5))


def hex_center(hex_id: int) -> tuple[float, float]:
    column, row = _HEXES[hex_id]
    return sqrt(3) * (column + row / 2), 1.5 * row


def node_positions(hexes: list[dict]) -> dict[int, tuple[float, float]]:
    """The position of every node, from the hexes of a board (``{"id": ..., "nodes": [...]}``)."""
    positions = {}
    for h in hexes:
        x, y = hex_center(h["id"])
        for node, (dx, dy) in zip(h["nodes"], _CORNERS):
            positions[node] = (round(x + dx, 4), round(y + dy, 4))
    return positions
