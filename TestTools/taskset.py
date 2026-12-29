# SPDX-License-Identifier: GPL-3.0-or-later
"""Read and write .taskset files. The format is described in Simulator/taskset.h."""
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


def read_line(ts, key, values):
    """Add one line of the file to ts. Raises ValueError if the line is not valid."""
    if key == "horizon":
        ts.horizon, = values
    elif key == "overrun":
        task, job, extra = values
        ts.overruns[task, job] = extra
    elif key == "task" and not ts.once:  # one-time jobs come after all tasks
        number, C, T = values
        ts.tasks.append(Task(C, T))
    elif key == "once":
        number, release, C, D = values
        ts.once.append(OneTimeJob(release, C, D))
    else:
        raise ValueError
    if key in ("task", "once") and number != len(ts.tasks) + len(ts.once):
        raise ValueError


def read(path):
    ts = TaskSet([], 0)
    with open(path) as f:
        for line in f:
            words = line.split("#")[0].split()
            if words:
                try:
                    read_line(ts, words[0], [int(word) for word in words[1:]])
                except ValueError:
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
