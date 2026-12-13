"""Small statistics helpers."""

from __future__ import annotations

import math


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score confidence interval for a proportion (e.g. a win rate).

    Better than the usual ``p ± 1.96·sqrt(p(1-p)/n)`` when ``p`` is near 0 or 1 or ``n`` is small.

    >>> low, high = wilson_interval(30, 100)   # 30 wins in 100 games
    >>> round(low, 3), round(high, 3)
    (0.219, 0.396)
    """
    if n == 0:
        return (0.0, 1.0)
    p = successes / n
    denominator = 1 + z**2 / n
    centre = (p + z**2 / (2 * n)) / denominator
    half_width = z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / denominator
    return (max(0.0, centre - half_width), min(1.0, centre + half_width))
