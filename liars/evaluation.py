"""Run many games and measure how well agents do. Used by ``eval/evaluate.py`` and ``eval/sanity_check.py``.

Fairness rules:

- Every game uses a board seed from ``eval/seeds.txt``, so everyone is tested on the same boards.
- Each seed is played once per seat rotation, so every player sits in every seat, and plays
  every color, equally often. (Catanatron shuffles seats using the seed; rotating the list of
  players then rotates which player gets which seat, see docs/ENGINE_NOTES.md. Colors matter
  because the engine breaks some ties by color.)
"""

from __future__ import annotations

import importlib.util
import math
import multiprocessing
import os
import re
import sys
import time
from pathlib import Path
from statistics import mean
from typing import Optional

from catanatron.models.enums import RESOURCES
from catanatron.models.player import Color

from liars import llm
from liars.agent import Agent
from liars.baselines import NoTradeBot, SimpleTradeBot
from liars.game_loop import GameConfig, play_game
from liars.logger import GameLogger
from liars.stats import wilson_interval

REPO_ROOT = Path(__file__).resolve().parent.parent
SEEDS_FILE = REPO_ROOT / "eval" / "seeds.txt"
COLORS = [Color.RED, Color.BLUE, Color.WHITE, Color.ORANGE]

#: How much each card is worth, used for "net trade value". Brick and ore come from 3 tiles
#: (the others from 4), wheat and ore pay for cities and dev cards, and sheep is the least
#: useful late in the game. Rough on purpose: it is a sanity metric, not a strategy.
RESOURCE_VALUES = {"WOOD": 1.0, "BRICK": 1.1, "SHEEP": 0.8, "WHEAT": 1.2, "ORE": 1.2}


class SimpleTradeBotNoRob(SimpleTradeBot):
    """SimpleTradeBot that leaves the robber to the built-in bot (isolates the effect of trading)."""

    def __init__(self, color):
        super().__init__(color, rob_leader=False)


BUILTIN_AGENTS = {cls.__name__: cls for cls in (NoTradeBot, SimpleTradeBot, SimpleTradeBotNoRob)}
_loaded: dict[str, type] = {}


def ensure_reproducible_hashing() -> None:
    """Restart the current script with ``PYTHONHASHSEED=0`` unless it is already set to 0.

    Catanatron builds some option lists from Python sets, whose order depends on the hash
    seed, which is random for every new process. Without a fixed hash seed the same board
    seed can produce a different game. Call this at the very start of a script's main().
    """
    if os.environ.get("PYTHONHASHSEED") != "0":
        os.environ["PYTHONHASHSEED"] = "0"
        os.execv(sys.executable, [sys.executable] + sys.argv)


# ----- Loading agents ---------------------------------------------------------------


def load_agent_class(spec: str) -> type:
    """Turn ``"NoTradeBot"`` or ``"path/to/file.py:ClassName"`` into an Agent class."""
    if spec in _loaded:
        return _loaded[spec]
    if spec in BUILTIN_AGENTS:
        cls = BUILTIN_AGENTS[spec]
    else:
        if ":" not in spec:
            raise ValueError(f"unknown agent {spec!r}: use a built-in name {list(BUILTIN_AGENTS)} or file.py:ClassName")
        path_text, class_name = spec.rsplit(":", 1)
        path = Path(path_text).resolve()
        if not path.exists():
            raise FileNotFoundError(f"agent file not found: {path}")
        sys.path.insert(0, str(path.parent))  # lets the agent import helper files next to it
        module_name = "agent_" + re.sub(r"\W", "_", str(path))
        module_spec = importlib.util.spec_from_file_location(module_name, path)
        module = importlib.util.module_from_spec(module_spec)
        sys.modules[module_name] = module
        module_spec.loader.exec_module(module)
        cls = getattr(module, class_name, None)
        if cls is None:
            raise ValueError(f"{path} has no class {class_name!r}")
    if not (isinstance(cls, type) and issubclass(cls, Agent)):
        raise TypeError(f"{spec} is not a subclass of liars.agent.Agent")
    _loaded[spec] = cls
    return cls


def label_of(spec: str) -> str:
    """Short display name of an agent spec (its class name)."""
    return spec.rsplit(":", 1)[-1]


HIDDEN_INFO_PATTERNS = [
    "player_state", "_IN_HAND", "get_player_freqdeck", "ACTUAL_VICTORY_POINTS",
    "get_actual_victory_points", "get_dev_cards_in_hand", "player_deck", "true_hands",
    "true_victory_points", "development_listdeck",
]


def hidden_info_warnings(spec: str) -> list[str]:
    """Lines of an agent file that look like they read hidden information (not allowed)."""
    if ":" not in spec or spec in BUILTIN_AGENTS:
        return []
    path = Path(spec.rsplit(":", 1)[0])
    warnings = []
    for number, line in enumerate(path.read_text().splitlines(), start=1):
        if line.strip().startswith("#"):
            continue
        for pattern in HIDDEN_INFO_PATTERNS:
            if pattern in line:
                warnings.append(f"{path}:{number}: uses {pattern!r}: {line.strip()[:80]}")
                break
    return warnings


# ----- Planning and running games ------------------------------------------------------


def load_seeds(path: Path = SEEDS_FILE) -> list[int]:
    """The fixed list of board seeds."""
    return [int(line) for line in path.read_text().split() if line.strip()]


def make_tasks(lineup: list[str], n_games: int, max_offers: int = 1, log_dir: Optional[str] = None,
               tag: str = "", seeds: Optional[list[int]] = None) -> list[dict]:
    """Plan the games for one lineup (list of agent specs, one per player).

    ``n_games`` is rounded up to a multiple of the number of players, so every player gets
    every seat equally often. Seed ``i`` is played ``len(lineup)`` times, once per rotation.
    """
    seeds = seeds if seeds is not None else load_seeds()
    n_players = len(lineup)
    n_seeds = math.ceil(n_games / n_players)
    if n_seeds > len(seeds):
        raise ValueError(f"need {n_seeds} seeds but {SEEDS_FILE} only has {len(seeds)}")
    return [
        {"lineup": lineup, "seed": seed, "rotation": rotation, "max_offers": max_offers,
         "log_dir": log_dir, "tag": tag}
        for seed in seeds[:n_seeds]
        for rotation in range(n_players)
    ]


def run_one_game(task: dict) -> dict:
    """Play one planned game and return a JSON-friendly record of it."""
    lineup = task["lineup"]
    r = task["rotation"]
    n = len(lineup)
    # Rotate colors too: the engine breaks some ties by color, so no agent may keep one color.
    agents = [load_agent_class(spec)(COLORS[(i + r) % n]) for i, spec in enumerate(lineup)]
    seated = agents[r:] + agents[:r]  # rotating the list rotates the seats (see module docstring)
    logger = None
    if task["log_dir"]:
        logger = GameLogger(Path(task["log_dir"]) / f"{task['tag']}seed{task['seed']}_rot{r}.jsonl")

    llm_before = dict(llm.STATS)
    start = time.time()
    result = play_game(seated, seed=task["seed"], config=GameConfig(max_offers_per_turn=task["max_offers"]),
                       logger=logger)
    seconds = time.time() - start

    players = {}
    for i, agent in enumerate(agents):
        color = agent.color
        players[color.value] = {
            "index": i,
            "spec": lineup[i],
            "seat": result.seat_order.index(color),
            "won": result.winner == color,
            "vp": result.victory_points[color],
            "errors": result.agent_stats[color]["errors"],
            "invalid": result.agent_stats[color]["invalid"],
            "problems": result.problems[color][:3],
            **trade_stats(result.trades, color.value),
        }
    return {
        "tag": task["tag"],
        "seed": task["seed"],
        "rotation": r,
        "winner": result.winner.value if result.winner else None,
        "num_turns": result.num_turns,
        "seconds": round(seconds, 3),
        "players": players,
        "llm_calls": llm.STATS["calls"] - llm_before["calls"],
        "llm_tokens": (llm.STATS["prompt_tokens"] + llm.STATS["completion_tokens"])
        - (llm_before["prompt_tokens"] + llm_before["completion_tokens"]),
    }


def trade_stats(trades: list[dict], color: str) -> dict:
    """Trade counters for one player in one game."""
    mine = [t for t in trades if t["offerer"] == color]
    received = [t for t in trades if color in t["responses"]]
    net_value = 0.0
    for t in trades:
        if t["outcome"] != "completed":
            continue
        if t["offerer"] == color:
            net_value += _value(t["want"]) - _value(t["give"])
        elif t["partner"] == color:
            net_value += _value(t["give"]) - _value(t["want"])
    return {
        "offers_made": len(mine),
        "offers_invalid": sum(t["outcome"] == "invalid_offer" for t in mine),
        "offers_accepted": sum(any(v == "accept" for v in t["responses"].values()) for t in mine),
        "offers_completed": sum(t["outcome"] == "completed" for t in mine),
        "offers_received": len(received),
        "offers_received_accepted": sum(t["responses"][color] == "accept" for t in received),
        "trades_as_partner": sum(t["partner"] == color and t["outcome"] == "completed" for t in trades),
        "net_trade_value": round(net_value, 3),
    }


def _value(cards: dict) -> float:
    return sum(RESOURCE_VALUES.get(r, 0) * n for r, n in cards.items()) if isinstance(cards, dict) else 0.0


def uses_llm(specs: list[str]) -> bool:
    """True if any of these agents declares ``USES_LLM = True``."""
    return any(getattr(load_agent_class(s), "USES_LLM", False) for s in specs)


def run_tasks(tasks: list[dict], workers: int = 1, progress: bool = True) -> list[dict]:
    """Run planned games, in parallel if ``workers > 1``. Results come back in task order."""
    results = []
    every = max(1, len(tasks) // 10)
    start = time.time()

    def report(done):
        if progress and (done % every == 0 or done == len(tasks)):
            print(f"  {done}/{len(tasks)} games, {time.time() - start:.0f}s", file=sys.stderr, flush=True)

    if workers <= 1:
        for task in tasks:
            results.append(run_one_game(task))
            report(len(results))
        return results
    with multiprocessing.Pool(workers) as pool:
        for record in pool.imap(run_one_game, tasks, chunksize=2):
            results.append(record)
            report(len(results))
    return results


# ----- Summaries ---------------------------------------------------------------------


def summarize(games: list[dict], indices: list[int]) -> dict:
    """Statistics for the players at ``indices`` of the lineup (e.g. ``[0]`` for the tested agent).

    With several indices (e.g. 3 copies of an opponent), ``win_rate`` is per player and
    ``team_win_rate`` is the share of games won by any of them.
    """
    rows = [p for g in games for p in g["players"].values() if p["index"] in indices]
    n_games = len(games)
    wins = sum(p["won"] for p in rows)
    team_wins = sum(any(p["won"] and p["index"] in indices for p in g["players"].values()) for g in games)
    low, high = wilson_interval(wins, len(rows))
    team_low, team_high = wilson_interval(team_wins, n_games)
    n_players = len(games[0]["players"]) if games else 0

    def avg(key):
        return round(mean(p[key] for p in rows), 3) if rows else 0.0

    def total(key):
        return sum(p[key] for p in rows)

    seat_wins = {}
    for seat in range(n_players):
        in_seat = [p for p in rows if p["seat"] == seat]
        seat_wins[seat] = round(sum(p["won"] for p in in_seat) / len(in_seat), 3) if in_seat else None

    return {
        "games": n_games,
        "player_games": len(rows),
        "wins": wins,
        "win_rate": wins / len(rows) if rows else 0.0,
        "win_rate_ci95": [low, high],
        "team_win_rate": team_wins / n_games if n_games else 0.0,
        "team_win_rate_ci95": [team_low, team_high],
        "chance_level": len(indices) / n_players if n_players else 0.0,
        "win_rate_by_seat": seat_wins,
        "avg_vp": avg("vp"),
        "avg_game_turns": round(mean(g["num_turns"] for g in games), 1) if games else 0.0,
        "truncated_games": sum(g["winner"] is None for g in games),
        "offers_made_per_game": avg("offers_made"),
        "offers_accepted_per_game": avg("offers_accepted"),
        "offers_completed_per_game": avg("offers_completed"),
        "offers_invalid_total": total("offers_invalid"),
        "offers_received_per_game": avg("offers_received"),
        "offers_received_accepted_per_game": avg("offers_received_accepted"),
        "trades_as_partner_per_game": avg("trades_as_partner"),
        "net_trade_value_per_game": avg("net_trade_value"),
        "errors_total": total("errors"),
        "fallbacks_total": total("errors") + total("invalid"),
        "llm_calls_total": sum(g["llm_calls"] for g in games),
        "llm_tokens_total": sum(g["llm_tokens"] for g in games),
        "seconds_per_game": round(mean(g["seconds"] for g in games), 3) if games else 0.0,
    }


def first_problems(games: list[dict], index: int, limit: int = 5) -> list[str]:
    """A few example error messages for the player at ``index``."""
    found = []
    for g in games:
        for p in g["players"].values():
            if p["index"] == index:
                for message in p["problems"]:
                    if message not in found:
                        found.append(message)
    return found[:limit]
