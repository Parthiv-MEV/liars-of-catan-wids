"""Play many games, several at a time.

Every game runs in its own process. If an agent hangs or kills Python, only that game is lost.
"""

from __future__ import annotations

import multiprocessing
import os
import sys
import time
import traceback
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from multiprocessing.connection import wait
from pathlib import Path

from catan import GameConfig, Referee
from catan.log import GameLog, LogWriter
from tools.common import ROOT, SEATS

SEED_FILE = ROOT / "tools" / "data" / "eval_seeds.txt"


def board_seeds(count: int, skip: int = 0) -> list[int]:
    """The first ``count`` evaluation boards, or those after the first ``skip``."""
    lines = SEED_FILE.read_text(encoding="utf-8").splitlines()
    seeds = [int(line) for line in lines if line and not line.startswith("#")]
    if skip + count > len(seeds):
        raise ValueError(f"there are only {len(seeds)} evaluation boards")
    return seeds[skip : skip + count]


@dataclass
class Job:
    """One game to play.

    Attributes:
        players: who sits in which seat, from the first seat on.
        names: what to call them in the results. Equal names are added up.
        log: where to write the log.
        tags: anything that helps to sort the results later.
    """

    players: list[str]
    seed: int
    log: Path
    names: list[str] = field(default_factory=list)
    config: GameConfig = field(default_factory=GameConfig)
    log_level: str = "compact"
    analyze: bool = True
    analyze_with_llm: bool = False
    tags: dict = field(default_factory=dict)


def play_job(job: Job) -> dict:
    """Play one game and measure it. Returns plain data."""
    from agents.loading import load_player

    start = time.perf_counter()
    names = job.names or job.players
    players = {}
    for i, (color, spec) in enumerate(zip(SEATS, job.players)):
        players[color] = load_player(spec)
        players[color].name = names[i] if names.count(names[i]) == 1 else f"{names[i]} #{names[: i + 1].count(names[i])}"
    writer = LogWriter(job.log, job.log_level, info={"players": job.players, **job.tags})
    result = Referee(players, seed=job.seed, config=job.config, listeners=[writer]).play()
    outcome = {"result": result.to_dict(), "seconds": time.perf_counter() - start}
    log = GameLog.load(job.log)
    trades = None
    if job.analyze:
        from analysis.report import analyze, save
        from llm import LLM, LLMConfig

        analysis = analyze(log, LLM(LLMConfig.for_analysis()) if job.analyze_with_llm else None)
        save(analysis, job.log)
        outcome["analysis"] = {"game": analysis["game"], "agents": analysis["agents"], "trades": analysis["trades"], "trust": analysis["trust"]}
        trades = analysis["trades"]
    outcome["measures"] = measures(log, trades)
    return outcome


#: The "turns to 7 points" measure.
MILESTONE = 7


def measures(log: GameLog, trades: list[dict] | None = None) -> dict[str, dict]:
    """Per player, numbers that vary less from game to game than winning does.

    - ``vp``: real victory points at the end, hidden cards included.
    - ``trade_value``: what all of the player's trades together did for its hand, by
      ``catan.value.hand_score``. Needs the trades from the analysis, otherwise None.
    - ``turn_to_7``: the turn on which the player first had 7 points, counting every
      player's turn. None if it never did.
    - ``last_turn``: the last turn of the game.
    """
    result = log.result or {}
    reached: dict[str, int] = {}
    for state in log.states:
        for color, player in state["players"].items():
            if player["vp"] >= MILESTONE and color not in reached:
                reached[color] = state["turn"]
    last_turn = max((s["turn"] for s in log.states), default=0)
    found = {}
    for color in log.seats:
        value = None if trades is None else round(sum(t["gain"][color] for t in trades if color in t["gain"]), 3)
        vp = result.get("victory_points", {}).get(color, log.states[-1]["players"][color]["vp"] if log.states else 0)
        found[color] = {"vp": vp, "trade_value": value, "turn_to_7": reached.get(color), "last_turn": last_turn}
    return found


def _worker(job: Job, pipe) -> None:
    try:
        pipe.send(play_job(job))
    except BaseException:
        pipe.send({"error": traceback.format_exc(limit=-3)})
    finally:
        pipe.close()
        os._exit(0)  # don't wait for agent threads that are still busy


def run_games(jobs: Iterable[Job], workers: int, limit: float, progress: Callable[[int], None] = lambda done: None) -> list[dict]:
    """Play all jobs, in parallel.

    Args:
        workers: games at the same time.
        limit: seconds after which a game is stopped.
        progress: called with the number of finished games.

    Returns:
        For every job, in order: ``result``, ``seconds`` and ``analysis``, or only ``error``.
    """
    jobs = list(jobs)
    results: list[dict | None] = [None] * len(jobs)
    waiting = list(range(len(jobs)))[::-1]
    running = {}  # pipe -> (job number, process, when to stop it)
    try:
        while waiting or running:
            while waiting and len(running) < max(1, workers):
                i = waiting.pop()
                ours, theirs = multiprocessing.Pipe(duplex=False)
                process = multiprocessing.Process(target=_worker, args=(jobs[i], theirs), daemon=True)
                process.start()
                theirs.close()
                running[ours] = (i, process, time.monotonic() + limit)
            next_stop = min(stop for _, _, stop in running.values())
            for pipe in wait(list(running), timeout=max(0, next_stop - time.monotonic())):
                i, process, _ = running.pop(pipe)
                try:
                    results[i] = pipe.recv()
                except EOFError:
                    results[i] = {"error": "the game's process ended unexpectedly"}
                pipe.close()
                process.join()
            for pipe, (i, process, stop) in list(running.items()):
                if time.monotonic() >= stop and not pipe.poll():
                    process.kill()
                    process.join()
                    pipe.close()
                    del running[pipe]
                    results[i] = {"error": f"stopped after {limit:g} seconds"}
            progress(sum(r is not None for r in results))
    finally:
        for _, process, _ in running.values():
            process.kill()
    return results


def default_workers(uses_llm: bool) -> int:
    """LLM games share one model, so playing several at once rarely helps."""
    return 1 if uses_llm else max(1, (os.cpu_count() or 2) - 1)


def show_progress(total: int) -> Callable[[int], None]:
    """Prints a line that updates itself."""
    start = time.monotonic()
    live = sys.stdout.isatty()

    def update(done: int) -> None:
        if not live:
            if done == total:
                print(f"{done} games played")
            return
        passed = time.monotonic() - start
        left = f", about {passed / done * (total - done):.0f} s left" if done and done < total else ""
        print(f"\r{done}/{total} games{left}" + " " * 12, end="\n" if done == total else "", flush=True)

    return update
