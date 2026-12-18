"""Things the command-line tools share."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from agents.loading import load_player, player_name
from catan import GameConfig

ROOT = Path(__file__).resolve().parent.parent
SEATS = ("RED", "BLUE", "WHITE", "ORANGE")


def add_game_options(parser: argparse.ArgumentParser) -> None:
    """Options that change the rules."""
    parser.add_argument("--config", metavar="FILE", help="TOML file with a [game] table (see docs/DESIGN.md)")
    parser.add_argument("--set", metavar="OPTION=VALUE", action="append", default=[], help="change one rule, e.g. --set private_messages=true")


def read_config(args) -> GameConfig:
    """The game config from ``--config`` and ``--set``."""
    values = GameConfig.from_toml(args.config).to_dict() if args.config else GameConfig().to_dict()
    for item in args.set:
        name, separator, text = item.partition("=")
        if not separator or name not in values:
            raise ValueError(f"--set needs OPTION=VALUE with one of: {', '.join(values)}")
        kind = type(values[name])
        if kind is bool:
            if text.lower() not in ("true", "false"):
                raise ValueError(f"{name} must be true or false")
            values[name] = text.lower() == "true"
        else:
            values[name] = kind(text)
    return GameConfig.from_dict(values)


def seat_players(specs: list[str]) -> dict:
    """Players for the seats, in order, with different names for equal agents."""
    names = [player_name(s) for s in specs]
    players = {}
    for i, (color, spec) in enumerate(zip(SEATS, specs)):
        player = load_player(spec)
        player.name = names[i] if names.count(names[i]) == 1 else f"{names[i]} #{names[: i + 1].count(names[i])}"
        players[color] = player
    return players


def run(main) -> None:
    """Run a tool. Mistakes in the arguments give a short message instead of a traceback."""
    try:
        main()
    except (ValueError, FileNotFoundError) as e:
        sys.exit(f"Error: {e}")
    except KeyboardInterrupt:
        sys.exit("\nStopped.")
