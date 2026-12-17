"""The board as text, for playing in a terminal."""

from __future__ import annotations

import os
import sys
from math import sqrt

from catan.geometry import hex_center, node_positions

ANSI = {"RED": "31", "BLUE": "34", "WHITE": "97", "ORANGE": "33"}
#: One letter per player. No two colors start with the same one.
LETTER = {"RED": "R", "BLUE": "B", "WHITE": "W", "ORANGE": "O"}

_WIDTH, _HEIGHT = 6, 4  # characters per half hex, and lines per unit


def colored(text: str, color: str | None) -> str:
    """Text in a player's color, if the terminal can show it."""
    if color not in ANSI or not sys.stdout.isatty() or "NO_COLOR" in os.environ:
        return text
    return f"\033[1;{ANSI[color]}m{text}\033[0m"


def draw_board(obs) -> str:
    """The board with node numbers, buildings, roads and the robber.

    ``Rs`` is a red settlement and ``Rc`` a red city. Roads are drawn with the player's letter.
    """
    grid: dict[tuple[int, int], tuple[str, str | None]] = {}

    def cell(x, y):
        return round((x / (sqrt(3) / 2) + 5) * _WIDTH) + 3, round((y + 4) * _HEIGHT)

    def write(x, y, text, color=None):
        for i, char in enumerate(text):
            grid[x - len(text) // 2 + i, y] = (char, color)

    nodes = {n: cell(x, y) for n, (x, y) in node_positions([{"id": h.id, "nodes": h.nodes} for h in obs.board.hexes]).items()}
    roads = {tuple(sorted(e)): c for c, p in obs.players.items() for e in p.roads}
    edges = {tuple(sorted((a, b))) for h in obs.board.hexes for a, b in zip(h.nodes, h.nodes[1:] + h.nodes[:1])}
    for edge in edges:
        (ax, ay), (bx, by) = nodes[edge[0]], nodes[edge[1]]
        owner = roads.get(edge)
        mark = LETTER[owner] if owner else "."
        if ax == bx:
            for y in range(min(ay, by) + 1, max(ay, by)):
                write(ax, y, mark, owner)
        else:
            write((ax + bx) // 2, (ay + by) // 2, mark * 3, owner)
    for h in obs.board.hexes:
        x, y = cell(*hex_center(h.id))
        write(x, y - 1, h.resource or "DESERT")
        write(x, y, f"{h.number or ''} ROBBER".strip() if obs.robber == h.id else str(h.number or ""))
        write(x, y + 1, f"(hex {h.id})")
    for node, (x, y) in nodes.items():
        write(x, y, f"{node}")
    for color, p in obs.players.items():
        for kind, places in (("s", p.settlements), ("c", p.cities)):
            for node in places:
                write(*nodes[node], LETTER[color] + kind, color)

    lines = []
    for y in range(max(y for _, y in grid) + 1):
        row = {x: v for (x, line), v in grid.items() if line == y}
        lines.append("".join(colored(*row[x]) if x in row else " " for x in range(max(row, default=0) + 1)))
    harbors = [f"{p.ratio}:1 {'any' if p.resource == 'ANY' else p.resource} at nodes {' and '.join(map(str, p.nodes))}" for p in obs.board.ports]
    return "\n".join(lines) + "\n\nHarbors: " + "; ".join(harbors) + "."
