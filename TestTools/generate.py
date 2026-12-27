# SPDX-License-Identifier: GPL-3.0-or-later
"""Random task sets. The same seed always gives the same task set."""
import random
from itertools import combinations

import taskset

# Brun et al. (2015): products of two different primes, kept within 10 to 250.
PRIME_PERIODS = [a * b for a, b in combinations((2, 3, 5, 7, 11, 13, 17), 2)
                 if 10 <= a * b <= 250]


def uunifast(rng, n, total):
    """Split a total load over n tasks, all splits equally likely (Bini & Buttazzo, 2005)."""
    loads = []
    for left in range(n - 1, 0, -1):
        rest = total * rng.random() ** (1 / left)
        loads.append(total - rest)
        total = rest
    return loads + [total]


def draw_periods(rng, n, periods, ticks_per_unit):
    if periods == "primes":
        return [rng.choice(PRIME_PERIODS) * ticks_per_unit for _ in range(n)]
    low, high = periods
    return [rng.randint(low * ticks_per_unit, high * ticks_per_unit) for _ in range(n)]


def generate(seed, n, load, periods, horizon, ticks_per_unit=1000):
    """Periods and the horizon are in time units, and the result is in ticks.

    periods is (low, high) for a uniform distribution, or "primes"."""
    rng = random.Random(seed)
    while True:
        T = sorted(draw_periods(rng, n, periods, ticks_per_unit))
        # Rounding down keeps the load at or below its target.
        C = [int(u * t) for u, t in zip(uunifast(rng, n, load), T)]
        if min(C) > 0:  # otherwise a task rounded to nothing: draw the whole set again
            break
    tasks = [taskset.Task(c, t) for c, t in zip(C, T)]
    return taskset.TaskSet(tasks, horizon * ticks_per_unit)
