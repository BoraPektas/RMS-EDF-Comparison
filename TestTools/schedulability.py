#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Schedulability tests (A3): predict deadline misses without running a schedule.

    python3 schedulability.py example.taskset

Overruns in the file are ignored: these tests cover normal execution times only.
Files with one-time jobs are refused, because these tests assume periodic tasks.
"""
import sys

import numpy as np

import taskset


def liu_layland_bound(n):
    """RMS never misses a deadline at or below this load (Liu & Layland, 1973)."""
    return n * (2 ** (1 / n) - 1)


def edf_schedulable(tasks):
    """Exact test for deadlines equal to periods (Liu & Layland, 1973)."""
    return taskset.load(tasks) <= 1


def rms_order(tasks):
    """Task indices from highest to lowest priority. Equal periods: lowest ID first."""
    return sorted(range(len(tasks)), key=lambda i: (tasks[i].T, i))


def response_times(tasks):
    """Worst-case RMS response time of each task, or None if it can miss its deadline.

    Repeats R = C + sum(ceil(R / Tj) * Cj) over higher-priority tasks until R stops
    changing (Joseph & Pandya, 1986; Audsley et al., 1993).
    """
    result = [None] * len(tasks)
    order = rms_order(tasks)
    for position, i in enumerate(order):
        higher = [tasks[j] for j in order[:position]]
        R, previous = tasks[i].C, 0
        while R != previous and R <= tasks[i].T:
            previous = R
            R = tasks[i].C + sum(-(-R // h.T) * h.C for h in higher)
        if R <= tasks[i].T:
            result[i] = R
    return result


def rms_schedulable(tasks):
    return None not in response_times(tasks)


def breakdown_utilization(C, T):
    """Load at which RMS first misses a deadline when every C is scaled by one factor.

    Equation 4 of Lehoczky, Sha & Ding (1989). For each task, W(t) is the work that must
    be done by time t. The task meets its deadline if W(t) <= t at some release time t up to
    its deadline, so min(W(t) / t) says how close it is to missing. The task closest to
    missing decides the result. C may be fractional; T must be whole ticks.
    """
    T = np.asarray(T, dtype=np.int64)
    C = np.asarray(C, dtype=float)
    order = np.argsort(T, kind="stable")
    T, C = T[order], C[order]
    tightest = 0.0
    for i in range(len(T)):
        times = np.unique(np.concatenate(
            [np.arange(1, T[i] // t + 1) * t for t in T[:i + 1]]))
        releases = -(-times[:, None] // T[:i + 1])  # ceil(t / Tj) in whole numbers
        tightest = max(tightest, (releases @ C[:i + 1] / times).min())
    return float((C / T).sum() / tightest)


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: schedulability.py FILE.taskset")
    try:
        ts = taskset.read(sys.argv[1])
    except (OSError, ValueError) as e:
        sys.exit(f"error: {e}")
    if ts.once:
        sys.exit("error: these tests cover periodic tasks only, not one-time jobs")
    tasks = ts.tasks
    print(f"load                   {float(taskset.load(tasks)):.4f}")
    print(f"Liu & Layland bound    {liu_layland_bound(len(tasks)):.4f}")
    print(f"RMS breakdown load     "
          f"{breakdown_utilization([t.C for t in tasks], [t.T for t in tasks]):.4f}")
    print(f"RMS meets deadlines    {'yes' if rms_schedulable(tasks) else 'no'}")
    print(f"EDF meets deadlines    {'yes' if edf_schedulable(tasks) else 'no'}")
    print("\ntask  C  T  RMS response time")
    for i, (t, R) in enumerate(zip(tasks, response_times(tasks)), 1):
        print(f"{i}  {t.C}  {t.T}  {'misses' if R is None else R}")


if __name__ == "__main__":
    main()
