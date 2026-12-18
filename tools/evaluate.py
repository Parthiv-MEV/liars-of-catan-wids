"""How good is an agent? Plays it on a fixed set of boards, from every seat.

    python -m tools.evaluate mentees/asha/agent.py
    python -m tools.evaluate mentees/asha/agent.py --opponents F F trader --boards 50
    python -m tools.evaluate llm_example --boards 2 --llm-analysis

By default it plays against three trader bots (docs/EVALUATION.md explains why): 25 boards and
4 seats, so 100 games. With an LLM agent, 2 boards and 8 games. The report, the numbers and the
logs go to results/.
"""

from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path

from agents.loading import load_player, player_name
from analysis.report import agent_table, combine
from tools.common import add_game_options, read_config, run
from tools.runner import Job, board_seeds, default_workers, run_games, show_progress
from tools.stats import mean_interval, median, rate

OPPONENTS = ["trader", "trader", "trader"]


def evaluation_jobs(agent: str, opponents: list[str], boards: int, folder: Path, config, skip_boards: int = 0, **options) -> list[Job]:
    """One game per board and seat. The opponents keep their order around the table."""
    jobs = []
    name = player_name(agent)
    # Opponents that happen to be the same agent are counted separately.
    others = [f"{player_name(o)} (opponent)" if player_name(o) == name else player_name(o) for o in opponents]
    for seed in board_seeds(boards, skip_boards):
        for seat in range(len(opponents) + 1):
            players = [*opponents[:seat], agent, *opponents[seat:]]
            names = [*others[:seat], name, *others[seat:]]
            log = folder / "logs" / f"{seed}-seat{seat + 1}.jsonl.gz"
            jobs.append(Job(players, seed, log, names, config, tags={"seat": seat, "agent": name}, **options))
    return jobs


def summarize(agent: str, jobs: list[Job], outcomes: list[dict]) -> dict:
    """Add up all games from the agent's point of view."""
    name = player_name(agent)
    played = [(j, o) for j, o in zip(jobs, outcomes) if "result" in o]
    wins_by_seat = [[0, 0] for _ in jobs[0].players]
    points = turns = trades = errors = 0
    problems: dict[str, int] = {}
    trade_values, to_seven = [], []
    for job, outcome in played:
        result, seat = outcome["result"], job.tags["seat"]
        color = result["seats"][seat]
        mine = outcome["measures"][color]
        if mine["trade_value"] is not None:
            trade_values.append(mine["trade_value"])
        to_seven.append(mine["turn_to_7"])
        wins_by_seat[seat][0] += result["winner"] == color
        wins_by_seat[seat][1] += 1
        points += result["victory_points"][color]
        turns += result["turns"]
        trades += result["trades"]
        for e in result["errors"]:
            if e["player"] == color:
                errors += 1
                key = f"{e['method']}: {e['problem']}"[:150]
                problems[key] = problems.get(key, 0) + 1
    games = len(played)
    return {
        "agent": name,
        "games": games,
        "wins": sum(w for w, _ in wins_by_seat),
        "wins_by_seat": wins_by_seat,
        "unfinished": sum(o["result"]["winner"] is None for _, o in played),
        "failed": [{"seed": j.seed, "seat": j.tags["seat"], "error": o["error"]} for j, o in zip(jobs, outcomes) if "error" in o],
        "points": points / games if games else 0,
        "points_interval": mean_interval([o["measures"][o["result"]["seats"][j.tags["seat"]]]["vp"] for j, o in played])[1:],
        "trade_value": mean_interval(trade_values) if trade_values else None,
        "turn_to_7": _finite(median([math.inf if t is None else t for t in to_seven])),
        "reached_7": sum(t is not None for t in to_seven),
        "turns": turns / games if games else 0,
        "trades": trades / games if games else 0,
        "errors": errors,
        "problems": dict(sorted(problems.items(), key=lambda x: -x[1])[:8]),
        "agents": combine([o["analysis"] for _, o in played]),
    }


def report(s: dict, opponents: list[str], boards: int, llm_analysis: bool) -> str:
    """The evaluation in Markdown."""
    me = s["agents"].get(s["agent"], {})
    table = 4 if len(opponents) == 3 else 3
    per_game = lambda key: me.get(key, 0) / max(1, s["games"])  # noqa: E731
    lines = [
        f"# {s['agent']} against {', '.join(player_name(o) for o in opponents)}",
        "",
        f"{s['games']} games: {boards} boards, every seat.",
        "",
        "| | |",
        "|---|---|",
        f"| **Win rate** | **{rate(s['wins'], s['games'])}** (an average player wins {1 / table:.0%}) |",
        f"| Win rate by seat | {', '.join(f'{w}/{n}' for w, n in s['wins_by_seat'])} |",
        f"| Victory points | {s['points']:.2f} on average ({s['points_interval'][0]:.2f} to {s['points_interval'][1]:.2f}) |",
        f"| Trade value | {_trade_value(s['trade_value'])} |",
        f"| Turns to 7 points | {_turns_to_seven(s)} |",
        f"| Game length | {s['turns']:.0f} turns |",
        f"| Trades | {per_game('trades'):.1f} per game ({s['trades']:.1f} for the whole table) |",
        f"| Errors | {s['errors']} (a bot decided instead) |",
    ]
    if s["unfinished"]:
        lines.append(f"| No winner | {s['unfinished']} games reached the turn limit |")
    if me.get("llm_calls"):
        tokens, wins = me["llm_tokens"], s["wins"]
        lines += [
            f"| LLM calls | {per_game('llm_calls'):.0f} per game, {me.get('llm_cached', 0) / me['llm_calls']:.0%} from the cache, {me.get('llm_failures', 0)} failed |",
            f"| LLM tokens | {tokens / s['games']:,.0f} per game |",
            f"| LLM time | {me['llm_seconds'] / s['games'] / 60:.1f} minutes per game |",
            f"| Wins per million tokens | {wins / tokens * 1e6:.2f} |" if tokens else "| Wins per million tokens | - |",
        ]
    lines += [
        "",
        "Ranges are 95% confidence intervals. Victory points and trade value vary less than wins, so they show a difference sooner. "
        "*Trade value* is what all of the agent's trades did for its hand in one game. *Turns to 7 points* counts every player's turn. "
        "To compare two agents, use `python -m tools.compare`, which plays both on the same boards, dice and seats.",
    ]
    lines += ["", "## Trading, lies and promises", "", agent_table(s["agents"]), ""]
    if not llm_analysis and any(m.get("messages") for m in s["agents"].values()):
        lines.append("Claims and promises were found with simple patterns, which miss most of them. Use `--llm-analysis` for real numbers.")
    if s["problems"]:
        lines += ["", "## Most common errors", ""] + [f"- {n} x {text}" for text, n in s["problems"].items()]
    if s["failed"]:
        lines += ["", f"## {len(s['failed'])} games could not be finished", ""]
        for f in s["failed"][:5]:
            last = f["error"].strip().splitlines()[-1]
            lines.append(f"- Board {f['seed']}, seat {f['seat'] + 1}: {last}")
    return "\n".join(lines) + "\n"


def _finite(x):
    return None if x is None or math.isinf(x) else x


def _trade_value(interval) -> str:
    if interval is None:
        return "-"
    mean, low, high = interval
    return f"{mean:+.2f} per game ({low:+.2f} to {high:+.2f})"


def _turns_to_seven(s: dict) -> str:
    if not s["games"]:
        return "-"
    middle = "never in most games" if s["turn_to_7"] in (None, math.inf) else f"turn {s['turn_to_7']:.0f} (median)"
    return f"{middle}, reached in {s['reached_7']} of {s['games']} games"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("agent", help="the agent to test")
    parser.add_argument("--opponents", nargs="+", default=OPPONENTS, metavar="PLAYER", help="2 or 3 (default: trader trader trader)")
    parser.add_argument("--boards", type=int, help="each is played from every seat (default: 25, or 2 with an LLM)")
    parser.add_argument("--skip-boards", type=int, default=0, metavar="N", help="start after the first N boards, to make training data")
    parser.add_argument("--jobs", type=int, help="games at the same time (default: one per CPU core, or 1 with an LLM)")
    parser.add_argument("--game-limit", type=float, help="stop a game after this many seconds (default: 600, or 7200 with an LLM)")
    parser.add_argument("--llm-analysis", action="store_true", help="find claims and promises with the analysis model in llm.toml")
    parser.add_argument("--log-level", choices=["full", "compact"], default="compact")
    parser.add_argument("--out", type=Path, help="folder for the results")
    add_game_options(parser)
    args = parser.parse_args(argv)
    if not 2 <= len(args.opponents) <= 3:
        raise ValueError("--opponents needs 2 or 3 players")
    uses_llm = any(load_player(p).uses_llm for p in {args.agent, *args.opponents})
    boards = args.boards or (2 if uses_llm else 25)
    folder = args.out or Path("results") / f"{time.strftime('%Y%m%d-%H%M%S')}-{player_name(args.agent).replace(':', '_')}"

    jobs = evaluation_jobs(
        args.agent, args.opponents, boards, folder, read_config(args),
        skip_boards=args.skip_boards, log_level=args.log_level, analyze_with_llm=args.llm_analysis,
    )  # fmt: skip
    slow = uses_llm or args.llm_analysis
    limit = args.game_limit or (7200 if slow else 600)
    outcomes = run_games(jobs, args.jobs or default_workers(slow), limit, show_progress(len(jobs)))
    summary = summarize(args.agent, jobs, outcomes)
    text = report(summary, args.opponents, boards, args.llm_analysis)
    (folder / "report.md").write_text(text, encoding="utf-8")
    (folder / "results.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print("\n" + text)
    print(f"Saved in {folder}")


if __name__ == "__main__":
    run(main)
