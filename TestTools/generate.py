#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Random task set generator (A1).

    python3 generate.py --tasks 10 --load 0.9 --periods 10 100 --horizon 1000 --seed 1
    python3 generate.py --tasks 10 --load 0.9 --periods primes --horizon 510510 --seed 1

Periods and the horizon are in time units; the file is in ticks (see --ticks-per-unit).
The same arguments always give the same file.
"""
import argparse
import random
import sys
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


def dhall(cores, period=1000, horizon=None):
    """The task set of Dhall & Liu (1978), which misses a deadline under global RMS and EDF.

    One short task per core delays a long task whose deadline is only slightly later. The
    total load approaches 1 as the period grows, however many cores there are.
    """
    # C = 2 is needed: with C = 1 the long task finishes exactly at its deadline under EDF.
    tasks = [taskset.Task(2, period)] * cores + [taskset.Task(period, period + 1)]
    return taskset.TaskSet(tasks, horizon or period + 1, comments=[
        f"generate.py dhall cores={cores} period={period}"])


MAX_DRAWS = 10_000


def generate(seed, n, load, periods, horizon, ticks_per_unit=1000, tick_us=1000):
    """periods is (low, high) for a uniform distribution, or "primes"."""
    rng = random.Random(seed)
    for _ in range(MAX_DRAWS):
        T = sorted(draw_periods(rng, n, periods, ticks_per_unit))
        # Rounding down keeps the load at or below its target.
        C = [int(u * t) for u, t in zip(uunifast(rng, n, load), T)]
        if min(C) > 0:  # otherwise a task rounded to nothing: draw the whole set again
            break
    else:
        raise ValueError("the load is too low for these periods: a task always rounds down "
                         "to 0 ticks. Use more ticks per unit.")
    tasks = [taskset.Task(c, t) for c, t in zip(C, T)]
    shape = periods if periods == "primes" else f"uniform {periods[0]} {periods[1]}"
    return taskset.TaskSet(tasks, horizon * ticks_per_unit, tick_us, comments=[
        f"generate.py seed={seed} tasks={n} load={load} periods={shape} "
        f"ticks_per_unit={ticks_per_unit}",
        f"actual load {float(taskset.load(tasks)):.6f}"])


def main():
    p = argparse.ArgumentParser(description="Generate a random task set.")
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--tasks", type=int, required=True)
    p.add_argument("--load", type=float, required=True, help="for example 0.9")
    p.add_argument("--periods", nargs="+", required=True, metavar="P",
                   help="LOW HIGH for uniform periods, or 'primes'")
    p.add_argument("--horizon", type=int, required=True, help="in time units")
    p.add_argument("--ticks-per-unit", type=int, default=1000)
    p.add_argument("--tick-us", type=int, default=1000)
    p.add_argument("-o", "--output", help="default: standard output")
    a = p.parse_args()

    if a.periods == ["primes"]:
        periods = "primes"
    else:
        try:
            low, high = map(int, a.periods)
        except ValueError:
            p.error("--periods needs LOW HIGH or 'primes'")
        if not 1 <= low <= high:
            p.error("--periods needs 1 <= LOW <= HIGH")
        periods = (low, high)
    if a.tasks < 1 or a.load <= 0 or a.horizon < 1 or a.ticks_per_unit < 1 or a.tick_us < 1:
        p.error("all numbers must be positive")

    try:
        ts = generate(a.seed, a.tasks, a.load, periods, a.horizon, a.ticks_per_unit, a.tick_us)
    except ValueError as e:
        p.error(str(e))
    if a.output:
        with open(a.output, "w") as f:
            taskset.write(ts, f)
    else:
        taskset.write(ts, sys.stdout)


if __name__ == "__main__":
    main()
