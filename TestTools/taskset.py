# SPDX-License-Identifier: GPL-3.0-or-later
"""Read and write .taskset files. The format is described in SPEC.md."""
from dataclasses import dataclass, field
from fractions import Fraction


@dataclass
class Task:
    C: int  # execution time in ticks
    T: int  # period in ticks


@dataclass
class OneTimeJob:
    release: int
    C: int
    D: int  # due D ticks after its release


@dataclass
class TaskSet:
    tasks: list  # tasks[0] is task 1
    horizon: int
    overruns: dict = field(default_factory=dict)  # (task, job) -> extra ticks
    once: list = field(default_factory=list)  # one-time jobs; IDs continue after tasks


def load(tasks):
    """Total load of periodic tasks as an exact fraction, so that a load of 1 is exactly 1."""
    return sum(Fraction(t.C, t.T) for t in tasks)


def read(path):
    ts = TaskSet([], 0)
    with open(path) as f:
        for line in f:
            words = line.split("#")[0].split()
            if not words:
                continue
            try:
                key, values = words[0], [int(w) for w in words[1:]]
                if key == "horizon":
                    ts.horizon, = values
                elif key == "overrun":
                    task, job, extra = values
                    ts.overruns[task, job] = extra
                else:
                    number, *rest = values
                    if number != len(ts.tasks) + len(ts.once) + 1:
                        raise ValueError("IDs must be 1, 2, 3... in order")
                    {"task": ts.tasks, "once": ts.once}[key].append(
                        Task(*rest) if key == "task" else OneTimeJob(*rest))
            except (KeyError, TypeError, ValueError):
                raise ValueError(f"{path}: not valid: {line.strip()}") from None
    return ts


def write(ts, file):
    print(f"horizon {ts.horizon}", file=file)
    for i, t in enumerate(ts.tasks, 1):
        print(f"task {i} {t.C} {t.T}", file=file)
    for i, j in enumerate(ts.once, len(ts.tasks) + 1):
        print(f"once {i} {j.release} {j.C} {j.D}", file=file)
    for (task, job), extra in ts.overruns.items():
        print(f"overrun {task} {job} {extra}", file=file)
