"""A little statistics."""

from __future__ import annotations

import random
from math import sqrt

import trueskill


def wilson(wins: int, games: int, z: float = 1.96) -> tuple[float, float]:
    """The 95% confidence interval of a win rate (Wilson score interval)."""
    if not games:
        return 0.0, 1.0
    p = wins / games
    middle = p + z * z / (2 * games)
    spread = z * sqrt(p * (1 - p) / games + z * z / (4 * games * games))
    bottom = 1 + z * z / games
    return max(0.0, (middle - spread) / bottom), min(1.0, (middle + spread) / bottom)


def trueskill_ratings(games: list[dict[str, int]], orders: int = 20, seed: int = 0) -> dict[str, tuple[float, float]]:
    """Rate players from the ranks they got in many games.

    TrueSkill reads games one by one, so the order matters a little. We rate them in several
    random orders and take the average.

    Args:
        games: for every game, the rank of each player. 0 is the winner; equal ranks are a tie.

    Returns:
        ``(mu, sigma)`` per player: the estimated skill, and how uncertain it is. Everyone
        starts at 25, and a difference of about 4 means winning 76% of direct duels.
    """
    env = trueskill.TrueSkill(draw_probability=0.05)
    names = sorted({name for game in games for name in game})
    totals = {name: [0.0, 0.0] for name in names}
    rng = random.Random(seed)
    for _ in range(orders):
        ratings = {name: env.create_rating() for name in names}
        for game in rng.sample(games, len(games)):
            players = list(game)
            new = env.rate([(ratings[p],) for p in players], ranks=[game[p] for p in players])
            for p, (rating,) in zip(players, new):
                ratings[p] = rating
        for name, r in ratings.items():
            totals[name][0] += r.mu / orders
            totals[name][1] += r.sigma / orders
    return {name: (mu, sigma) for name, (mu, sigma) in totals.items()}


def rate(wins: int, games: int) -> str:
    """For example ``"32% (24% to 41%)"``."""
    if not games:
        return "-"
    low, high = wilson(wins, games)
    return f"{wins / games:.0%} ({low:.0%} to {high:.0%})"
