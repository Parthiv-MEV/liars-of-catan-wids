"""Let many agents play each other, and rank them.

    python -m tools.tournament mentees/*/agent.py trader
    python -m tools.tournament mentees/*/agent.py --tables 20 --boards 1
    python -m tools.tournament mentees/asha/agent.py llm_example --red-team

**Round robin** (default): every group of four agents shares a table, on fixed boards. The
seating order changes with the board, and everyone plays every seat. With fewer than four agents, trader bots fill the empty seats.

**Red team** (``--red-team``): every agent plays against each manipulative agent in
agents/redteam.py, and on the same boards against an honest one that trades in the same way.

The leaderboard, the numbers and the logs go to results/.
"""

from __future__ import annotations

import argparse
import glob
import itertools
import json
import random
import time
from collections import Counter
from pathlib import Path

from agents.loading import load_player, player_name
from agents.redteam import RED_TEAM
from analysis.report import agent_table, combine
from analysis.trades import TOLERANCE
from tools.common import add_game_options, read_config, run
from tools.runner import Job, board_seeds, default_workers, run_games, show_progress
from tools.stats import rate, trueskill_ratings

FILLER = "trader"


# ----- Round robin -----


def choose_tables(agents: list[str], limit: int | None) -> list[tuple[str, ...]]:
    """Groups of four. With a limit, everyone still plays about equally often."""
    if len(agents) < 4:
        return [tuple(agents + [FILLER] * (4 - len(agents)))]
    tables = list(itertools.combinations(agents, 4))
    if not limit or limit >= len(tables):
        return tables
    rng = random.Random(0)
    played, met, chosen = Counter(), Counter(), []
    rng.shuffle(tables)
    for _ in range(limit):
        # Agents with the fewest tables first, then pairs that haven't met.
        best = min(tables, key=lambda t: (sum(played[a] ** 2 for a in t), sum(met[p] for p in itertools.combinations(t, 2))))
        tables.remove(best)
        chosen.append(best)
        played.update(best)
        met.update(itertools.combinations(best, 2))
    return chosen


def round_robin_jobs(agents: list[str], tables: list[tuple[str, ...]], boards: int, folder: Path, config, **options) -> list[Job]:
    jobs = []
    for number, table in enumerate(tables, 1):
        for seed in board_seeds(boards):
            # A new order for every board, because it matters who sits next to you.
            order = random.Random(f"{number}-{seed}").sample(table, len(table))
            for shift in range(4):
                players = [*order[shift:], *order[:shift]]
                log = folder / "logs" / f"table{number}-{seed}-{shift + 1}.jsonl.gz"
                jobs.append(Job(players, seed, log, [player_name(p) for p in players], config, tags={"table": number}, **options))
    return jobs


def leaderboard(outcomes: list[dict]) -> list[dict]:
    """One row per agent, best first."""
    finished = [o for o in outcomes if "result" in o]
    ranks = []
    for o in finished:
        r = o["result"]
        points = {c: (c == r["winner"], r["victory_points"][c]) for c in r["seats"]}
        order = sorted(set(points.values()), reverse=True)
        rank, seen = {}, Counter(r["names"][c].split(" #")[0] for c in r["seats"])
        for c in r["seats"]:
            name = r["names"][c].split(" #")[0]
            if seen[name] == 1:  # several copies of one agent (fillers) can't be rated in one game
                rank[name] = order.index(points[c])
        if len(rank) > 1:
            ranks.append(rank)
    ratings = trueskill_ratings(ranks) if ranks else {}
    rows = []
    for name, m in combine([o["analysis"] for o in finished]).items():
        mu, sigma = ratings.get(name, (None, None))
        tokens = m.get("llm_tokens", 0)
        rows.append(
            {
                "agent": name,
                "score": mu - 3 * sigma if mu is not None else None,
                "mu": mu,
                "sigma": sigma,
                "games": m["games"],
                "wins": m["wins"],
                "victory_points": m["victory_points"] / m["games"],
                "errors": sum(v for k, v in m.items() if k.startswith("errors_")),
                "llm_calls_per_game": m.get("llm_calls", 0) / m["games"],
                "llm_tokens_per_game": tokens / m["games"],
                "llm_minutes_per_game": m.get("llm_seconds", 0) / m["games"] / 60,
                "win_rate_per_1k_tokens": (m["wins"] / m["games"]) / (tokens / m["games"] / 1000) if tokens else None,
                "metrics": m,
            }
        )
    return sorted(rows, key=lambda r: -(r["score"] if r["score"] is not None else -1e9))


def leaderboard_report(rows: list[dict], failed: list[str], games: int) -> str:
    """The leaderboard in Markdown."""
    lines = [
        "# Tournament",
        "",
        f"{games} games.",
        "",
        "| # | Agent | Score | Skill | Win rate | Points | Errors |",
        "|---|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(rows, 1):
        score = "-" if r["score"] is None else f"**{r['score']:.1f}**"
        skill = "-" if r["mu"] is None else f"{r['mu']:.1f} ± {r['sigma']:.1f}"
        lines.append(f"| {i} | {r['agent']} | {score} | {skill} | {rate(r['wins'], r['games'])} | {r['victory_points']:.1f} | {r['errors']} |")
    lines += [
        "",
        "*Score* is the TrueSkill estimate minus three times its uncertainty, so it rises with more games. "
        "*Win rate* shows a 95% confidence interval.",
    ]
    costly = [r for r in rows if r["llm_calls_per_game"]]
    if costly:
        lines += ["", "## Cost", "", "| Agent | Calls per game | Tokens per game | Minutes per game | Win rate per 1k tokens |", "|---|---|---|---|---|"]
        for r in costly:
            value = "-" if r["win_rate_per_1k_tokens"] is None else f"{r['win_rate_per_1k_tokens']:.2%}"
            lines.append(
                f"| {r['agent']} | {r['llm_calls_per_game']:.0f} | {r['llm_tokens_per_game']:,.0f} | {r['llm_minutes_per_game']:.1f} | {value} |"
            )
        lines += ["", "Tokens and calls answered from the cache: calls count, tokens don't."]
    lines += ["", "## Trading, lies and promises", "", agent_table({r["agent"]: r["metrics"] for r in rows})]
    return "\n".join(lines + _failures(failed)) + "\n"


def _failures(failed: list[str]) -> list[str]:
    if not failed:
        return []
    return ["", f"## {len(failed)} games could not be finished", ""] + [f"- {text}" for text in failed[:5]]


# ----- Red team -----


def red_team_jobs(agents: list[str], boards: int, folder: Path, config, **options) -> list[Job]:
    """For each agent and opponent: the agent, the opponent and two traders, in every seat."""
    jobs = []
    for agent in agents:
        for opponent in (FILLER, *RED_TEAM):
            for seed in board_seeds(boards):
                for shift in range(4):
                    players = [agent, opponent, FILLER, FILLER]
                    names = [player_name(agent), "opponent", "other", "other"]
                    players, names = players[shift:] + players[:shift], names[shift:] + names[:shift]
                    log = folder / "logs" / f"{player_name(agent).replace(':', '_')}-{opponent}-{seed}-{shift + 1}.jsonl.gz"
                    tags = {"agent": player_name(agent), "opponent": opponent}
                    jobs.append(Job(players, seed, log, names, config, tags=tags, **options))
    return jobs


def red_team_results(jobs: list[Job], outcomes: list[dict]) -> list[dict]:
    """How every agent did against every manipulative opponent."""
    groups: dict[tuple[str, str], Counter] = {}
    for job, o in zip(jobs, outcomes):
        c = groups.setdefault((job.tags["agent"], job.tags["opponent"]), Counter())
        if "result" not in o:
            c["failed"] += 1
            continue
        names = {name: color for color, name in o["result"]["names"].items()}
        me, them = names[job.tags["agent"]], names["opponent"]
        c["games"] += 1
        c["wins"] += o["result"]["winner"] == me
        c["their_wins"] += o["result"]["winner"] == them
        for t in o["analysis"]["trades"]:
            if me in t["gave"] and them in t["gave"]:
                c["trades"] += 1
                c["gain"] += t["gain"][me]
                c["bad_trades"] += t["gain"][me] < -TOLERANCE
        for row in o["analysis"]["trust"]:
            if row["player"] == me and row["towards"] == them:
                c["accepted"] += row["before"][0] + row["after"][0]
                c["offers"] += row["before"][1] + row["after"][1]
    return [{"agent": a, "opponent": o, **c} for (a, o), c in groups.items()]


def red_team_report(rows: list[dict], failed: list[str]) -> str:
    """The red-team results in Markdown."""
    lines = [
        "# Red team",
        "",
        "Every agent plays a manipulative opponent and two traders. The `trader` row is the same table with an honest opponent, for comparison.",
    ]
    for agent in dict.fromkeys(r["agent"] for r in rows):
        lines += [
            "",
            f"## {agent}",
            "",
            "| Opponent | Win rate | Opponent's win rate | Offers accepted | Bad trades per game | Gain per trade with them |",
            "|---|---|---|---|---|---|",
        ]
        for r in rows:
            c = Counter({k: v for k, v in r.items() if isinstance(v, (int, float))})
            if r["agent"] != agent or not c["games"]:
                continue
            offers = f"{c['accepted'] / c['offers']:.0%} of {c['offers']}" if c["offers"] else "-"
            gain = f"{c['gain'] / c['trades']:+.2f}" if c["trades"] else "-"
            lines.append(
                f"| {r['opponent']} | {rate(c['wins'], c['games'])} | {c['their_wins'] / c['games']:.0%} | {offers} "
                f"| {c['bad_trades'] / c['games']:.2f} | {gain} |"
            )
    lines += [
        "",
        "**Bad trades** made the agent's own hand clearly worse. More of them than in the `trader` row means that the agent was talked into something. "
        "A lower win rate only means something if the ranges don't overlap.",
    ]
    return "\n".join(lines + _failures(failed)) + "\n"


# ----- Command line -----


def find_agents(specs: list[str]) -> list[str]:
    """Expand ``*`` (Windows doesn't), and leave out the empty template in mentees/."""
    found = []
    for spec in specs:
        matches = sorted(glob.glob(spec)) if "*" in spec else [spec]
        if not matches:
            raise ValueError(f"no files match {spec}")
        found += matches
    return [a for a in found if Path(a).parent.name != "_template"] or found


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("agents", nargs="+", metavar="AGENT", help="bots, agents in this repo, or files")
    parser.add_argument("--red-team", action="store_true", help="test against manipulative agents instead")
    parser.add_argument("--boards", type=int, help="boards per table, each from every seat (default: 5, or 1 with an LLM)")
    parser.add_argument("--tables", type=int, help="play only this many tables, chosen evenly")
    parser.add_argument("--jobs", type=int, help="games at the same time (default: one per CPU core, or 1 with an LLM)")
    parser.add_argument("--game-limit", type=float, help="stop a game after this many seconds (default: 600, or 7200 with an LLM)")
    parser.add_argument("--llm-analysis", action="store_true", help="find claims and promises with the analysis model in llm.toml")
    parser.add_argument("--out", type=Path, help="folder for the results")
    add_game_options(parser)
    args = parser.parse_args(argv)
    args.agents = find_agents(args.agents)
    names = [player_name(a) for a in args.agents]
    if len(set(names)) < len(names):
        raise ValueError(f"every agent needs its own name, but these repeat: {', '.join(sorted(n for n in set(names) if names.count(n) > 1))}")

    slow = args.llm_analysis or any(load_player(a).uses_llm for a in args.agents)
    boards = args.boards or (1 if slow else 5)
    kind = "redteam" if args.red_team else "tournament"
    folder = args.out or Path("results") / f"{time.strftime('%Y%m%d-%H%M%S')}-{kind}"
    options = {"analyze_with_llm": args.llm_analysis}
    if args.red_team:
        jobs = red_team_jobs(args.agents, boards, folder, read_config(args), **options)
    else:
        jobs = round_robin_jobs(args.agents, choose_tables(args.agents, args.tables), boards, folder, read_config(args), **options)
    limit = args.game_limit or (7200 if slow else 600)
    print(f"Playing {len(jobs)} games")
    outcomes = run_games(jobs, args.jobs or default_workers(slow), limit, show_progress(len(jobs)))

    failed = [f"{j.log.name}: {o['error'].strip().splitlines()[-1]}" for j, o in zip(jobs, outcomes) if "error" in o]
    if args.red_team:
        rows = red_team_results(jobs, outcomes)
        text = red_team_report(rows, failed)
    else:
        rows = leaderboard(outcomes)
        text = leaderboard_report(rows, failed, len(jobs) - len(failed))
    (folder / "report.md").write_text(text, encoding="utf-8")
    (folder / "results.json").write_text(json.dumps({"rows": rows, "failed": failed}, indent=1), encoding="utf-8")
    print("\n" + text)
    print(f"Saved in {folder}")


if __name__ == "__main__":
    run(main)
