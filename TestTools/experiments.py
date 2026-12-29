#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run every simulator experiment and save the raw numbers as CSV files.

    python3 experiments.py SETS DIRECTORY

SETS is the number of random task sets per point: 1000 for the report, 20 for a quick demo.
RMS and EDF always run on the same task sets. Every row has the seed that made its task set,
so the same command gives the same task sets again. results.py turns the files into verdicts.

Claims 1 to 12 are those of the report (Tablo 2). Each group has two functions: one lists the
cases, such as bounds(), and one runs a single case, such as bound_run().
"""
import csv
import io
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import check_trace
import generate
import schedulability
import taskset
from taskset import OneTimeJob, Task, TaskSet

BUILD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "build")
SIMULATOR = shutil.which("simulator", path=BUILD)  # also finds simulator.exe on Windows

UNIT = 1000  # ticks in one time unit of the papers
UNIFORM = (10, 100)  # periods of Buttazzo (2005)
SHORT, LONG = 1000, 510510  # run lengths of Buttazzo (2005) and Brun et al. (2015)
LOADS = [0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90, 0.95]


def simulate(policy, ts, events=None):
    """Return the simulator's summary: {"1": {"missed": 0, ...}, ..., "all": {...}}.

    If events is a list, the events of the trace are added to it."""
    with tempfile.TemporaryDirectory() as directory:
        path, trace = os.path.join(directory, "x.taskset"), os.path.join(directory, "x.trace")
        with open(path, "w") as f:
            taskset.write(ts, f)
        command = [SIMULATOR, policy, path]
        if events is not None:
            command.append(trace)
        done = subprocess.run(command, stdout=subprocess.PIPE, check=True, universal_newlines=True)
        if events is not None:
            events += check_trace.read_trace(trace)[1]
    return {row["task"]: {k: int(row[k]) for k in ("released", "completed", "missed", "preempted")}
            for row in csv.DictReader(io.StringIO(done.stdout))}


def save(directory, name, header, function, cases):
    """Call function(*case) for every case, several at a time, and save one row for each."""
    print(f"{name}: {len(cases)} rows", flush=True)
    with ThreadPoolExecutor(os.cpu_count()) as pool, \
            open(os.path.join(directory, name), "w", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(header.split())
        out.writerows(pool.map(lambda case: function(*case), cases))


# Claims 1 and 2: utilization bounds

def bound_run(test, policy, n, load, seed):
    if test == "tight":  # the worst case of Liu & Layland (1973), then with 1% more work
        T = [round(100 * UNIT * 2 ** (i / n)) for i in range(n)] + [200 * UNIT]
        C = [later - t for t, later in zip(T, T[1:])]
        if load == "1% more":
            C = [math.ceil(c * 1.01) for c in C]
        ts = TaskSet([Task(c, t) for c, t in zip(C, T)], T[n - 1])
    elif test == "bound":
        ts = generate.generate(seed, n, schedulability.liu_layland_bound(n), UNIFORM, 100)
        ts = TaskSet(ts.tasks, max(t.T for t in ts.tasks))
    else:
        ts = generate.generate(seed, n, load, "primes", LONG)
    return test, policy, n, load, seed, simulate(policy, ts)["all"]["missed"]


def bounds(sets):
    sizes, seeds = (2, 3, 4, 8, 10), range(1, sets + 1)
    return ([("bound", "RMS", n, "bound", s) for n in sizes for s in seeds]
            + [("tight", "RMS", n, load, 0) for n in sizes for load in ("as built", "1% more")]
            + [("load", "EDF", 10, load, s) for load in (0.90, 0.95, 1.00, 1.01) for s in seeds])


# Claim 3: average-case RMS schedulability (no simulation: the formula is exact)

def breakdown_run(longest, n, seed):
    rng = random.Random(seed)
    T = [rng.randint(UNIT, longest * UNIT) for _ in range(n)]
    C = [rng.random() for _ in range(n)]
    return longest, n, seed, schedulability.breakdown_utilization(C, T)


def breakdowns(sets):
    return [(longest, n, s) for longest in (10, 100, 1000) for n in (8, 16, 32, 64, 128)
            for s in range(1, sets + 1)]


# Claims 4 to 7: preemption counts (claim 8 also uses the numbers of jobs)

def preemption_run(periods, horizon, n, load, seed):
    ts = generate.generate(seed, n, load, "primes" if periods == "primes" else UNIFORM, horizon)
    rms, edf = simulate("RMS", ts)["all"], simulate("EDF", ts)["all"]
    return (periods, horizon, n, load, seed,
            rms["released"], rms["preempted"], edf["preempted"])


def preemptions(sets):
    seeds = range(1, sets + 1)
    return ([(periods, horizon, 10, load, s) for periods in ("uniform", "primes")
             for horizon in (SHORT, LONG) for load in LOADS for s in seeds]
            + [("uniform", SHORT, n, 0.90, s) for n in range(4, 21, 2) if n != 10 for s in seeds])


def rounded(ts):
    """The same task set with every time rounded to whole units, and at least 1."""
    return TaskSet([Task(max(1, round(t.C / UNIT)), round(t.T / UNIT)) for t in ts.tasks],
                   ts.horizon // UNIT)


def rounding_run(version, n, load, seed):
    """Can rounding explain why Buttazzo's EDF curve falls and ours does not?

    rounded:               the task sets of claim 6 in whole units, which can change their load
    rounded, load kept:    whole units, but only sets whose load stays within 0.005 of the target
    fine, load of rounded: the task sets of claim 6, scaled to the load of the rounded ones
    """
    ts = generate.generate(seed, n, load, UNIFORM, SHORT)
    whole = rounded(ts)
    if version == "rounded, load kept":
        while abs(taskset.load(whole.tasks) - load) > 0.005:
            seed += 1000000  # try another task set
            whole = rounded(generate.generate(seed, n, load, UNIFORM, SHORT))
    fine_load, whole_load = float(taskset.load(ts.tasks)), float(taskset.load(whole.tasks))
    if version == "fine, load of rounded":
        ts.tasks = [Task(int(t.C * whole_load / fine_load), t.T) for t in ts.tasks]
    else:
        ts = whole
    rms, edf = simulate("RMS", ts)["all"], simulate("EDF", ts)["all"]
    return version, n, load, seed, round(whole_load, 6), rms["preempted"], edf["preempted"]


def roundings(sets):
    seeds = range(1, sets + 1)
    return ([(version, 10, load, s) for version in
             ("rounded", "rounded, load kept", "fine, load of rounded") for load in LOADS
             for s in seeds]
            + [("rounded", n, 0.90, s) for n in range(4, 21, 2) if n != 10 for s in seeds])


# Claim 8, runtime overhead: how many tasks does a decision have to choose from?

def ready_counts(events):
    """The number of ready tasks after each moment at which a job was released or finished."""
    unfinished, counts = Counter(), {}
    for e in events:
        if e.kind in ("release", "complete"):
            unfinished[e.task] += 1 if e.kind == "release" else -1
            counts[e.time] = sum(n > 0 for n in unfinished.values())
    return list(counts.values())


def ready_run(policy, load, seed):
    events = []
    simulate(policy, generate.generate(seed, 10, load, UNIFORM, SHORT), events)
    counts = ready_counts(events)
    return policy, load, seed, len(counts), sum(counts), counts.count(10)


def ready(sets):
    return [(policy, load, s) for policy in ("RMS", "EDF") for load in (0.80, 0.90)
            for s in range(1, sets + 1)]


# Claims 9 to 12: overload behavior

def units(tasks, horizon, **more):
    return TaskSet([Task(round(C * UNIT), T * UNIT) for C, T in tasks], horizon * UNIT, **more)


DOMINO = [OneTimeJob(0, C * UNIT, D * UNIT) for C, D in ((3, 3), (2, 5), (2, 7), (2, 9))]
EXAMPLES = {
    "permanent": units([(4, 8), (6, 12), (5, 20)], 12000),
    "temporary": units([(2, 5), (3, 9), (1, 20), (1, 30)], 180,
                       overruns={(1, 1): 1500, (1, 2): 1500}),
    "domino, 4 jobs": units([], 12, once=DOMINO),
    "domino, 5 jobs": units([], 12, once=DOMINO + [OneTimeJob(UNIT, UNIT, UNIT)]),
}


def example_run(name, policy, task):
    ts = EXAMPLES[name]
    row = simulate(policy, ts)[str(task)]
    return name, policy, task, ts.horizon // UNIT, row["released"], row["completed"], row["missed"]


def examples():
    return [(name, policy, task) for name, ts in EXAMPLES.items() for policy in ("RMS", "EDF")
            for task in range(1, len(ts.tasks) + len(ts.once) + 1)]


def overrun_run(seed):
    """One job takes twice its time. Return how many jobs are late because of it."""
    ts = generate.generate(seed, 10, 0.90, UNIFORM, SHORT)
    rng = random.Random(seed)
    task = rng.randint(1, 10)
    job = rng.randint(1, ts.horizon // 2 // ts.tasks[task - 1].T + 1)
    ts.overruns[task, job] = ts.tasks[task - 1].C
    rms, edf = simulate("RMS", ts), simulate("EDF", ts)
    # generate() sorts by period: the tasks before this one have shorter periods, so a higher
    # priority under RMS.
    higher = [sum(run[str(i)]["missed"] for i in range(1, task)) for run in (rms, edf)]
    return (seed, task, job, rms["all"]["missed"], edf["all"]["missed"], *higher)


def overruns(sets):
    """Seeds of task sets that both schedulers can handle without an overrun."""
    seeds, seed = [], 0
    while len(seeds) < sets:
        seed += 1
        ts = generate.generate(seed, 10, 0.90, UNIFORM, SHORT)
        if schedulability.rms_schedulable(ts.tasks):  # EDF handles every load up to 1
            seeds.append((seed,))
    return seeds


def main():
    if len(sys.argv) != 3 or not sys.argv[1].isdigit() or int(sys.argv[1]) < 2:
        sys.exit("usage: experiments.py SETS DIRECTORY")
    if SIMULATOR is None:
        sys.exit("error: build the simulator first, with: make build/simulator")
    sets, directory = int(sys.argv[1]), sys.argv[2]
    os.makedirs(directory, exist_ok=True)
    save(directory, "bounds.csv", "test policy tasks load seed missed", bound_run, bounds(sets))
    save(directory, "breakdown.csv", "longest_period tasks seed breakdown", breakdown_run,
         breakdowns(sets))
    save(directory, "examples.csv", "example policy task horizon released completed missed",
         example_run, examples())
    save(directory, "overruns.csv",
         "seed task job rms_late edf_late rms_late_shorter edf_late_shorter",
         overrun_run, overruns(sets))
    save(directory, "preemptions.csv",
         "periods horizon tasks load seed jobs rms_preempted edf_preempted",
         preemption_run, preemptions(sets))
    save(directory, "rounding.csv",
         "version tasks load seed real_load rms_preempted edf_preempted",
         rounding_run, roundings(sets))
    save(directory, "ready.csv", "policy load seed decisions ready_total ten_ready", ready_run,
         ready(sets))


if __name__ == "__main__":
    main()
