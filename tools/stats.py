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


#: Two-sided 95% quantiles of Student's t distribution, by degrees of freedom.
_T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
        12: 2.179, 15: 2.131, 20: 2.086, 24: 2.064, 25: 2.060, 30: 2.042, 40: 2.021, 50: 2.009, 60: 2.000, 120: 1.980}  # fmt: skip


def t95(df: int) -> float:
    """The factor for a 95% confidence interval of a mean of ``df + 1`` numbers."""
    if df < 1:
        return float("inf")
    known = [d for d in _T95 if d <= df]
    return _T95[max(known)] if df <= 120 else 1.96  # rounding down the df is slightly cautious


def mean_interval(values: list[float]) -> tuple[float, float, float]:
    """The mean, and a 95% confidence interval for it: ``(mean, low, high)``.

    Assumes the values are independent. With fewer than two, the interval is infinite.
    """
    n = len(values)
    if n == 0:
        return (float("nan"), float("-inf"), float("inf"))
    mean = sum(values) / n
    if n < 2:
        return (mean, float("-inf"), float("inf"))
    spread = sqrt(sum((v - mean) ** 2 for v in values) / (n - 1)) / sqrt(n)
    return (mean, mean - t95(n - 1) * spread, mean + t95(n - 1) * spread)


def median(values: list[float]) -> float | None:
    values = sorted(values)
    if not values:
        return None
    middle = len(values) // 2
    return values[middle] if len(values) % 2 else (values[middle - 1] + values[middle]) / 2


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
