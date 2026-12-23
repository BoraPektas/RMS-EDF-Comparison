# SPDX-License-Identifier: GPL-3.0-or-later
"""Read and write .taskset files. The format is described in SPEC.md."""
from dataclasses import dataclass, field
from fractions import Fraction


@dataclass
class Task:
    C: int  # execution time in ticks
    T: int  # period in ticks


@dataclass
class TaskSet:
    tasks: list  # tasks[0] is task 1
    horizon: int
    tick_us: int = 1000
    overruns: dict = field(default_factory=dict)  # (task, job) -> extra ticks
    comments: list = field(default_factory=list)

    def execution_time(self, task, job):
        return self.tasks[task - 1].C + self.overruns.get((task, job), 0)


def load(tasks):
    """Total load as an exact fraction, so that a load of 1 is exactly 1."""
    return sum(Fraction(t.C, t.T) for t in tasks)


ARGUMENTS = {"tick_us": 1, "horizon": 1, "task": 3, "overrun": 3}


def read(path):
    ts = TaskSet([], 0)
    with open(path) as f:
        for number, line in enumerate(f, 1):
            text, _, comment = line.partition("#")
            words = text.split()
            if not words:
                if comment.strip():
                    ts.comments.append(comment.strip())
                continue
            try:
                key, values = words[0], [int(w) for w in words[1:]]
                if len(values) != ARGUMENTS[key]:
                    raise ValueError("wrong number of values")
                if min(values) < 1:
                    raise ValueError("values must be at least 1")
                if key == "task":
                    if values[0] != len(ts.tasks) + 1:
                        raise ValueError("task IDs must be 1, 2, 3... in order")
                    ts.tasks.append(Task(*values[1:]))
                elif key == "overrun":
                    ts.overruns[values[0], values[1]] = values[2]
                else:
                    setattr(ts, key, values[0])
            except KeyError:
                raise ValueError(f"{path}:{number}: unknown item '{words[0]}'") from None
            except ValueError as e:
                raise ValueError(f"{path}:{number}: {e}") from None
    if not ts.tasks or not ts.horizon:
        raise ValueError(f"{path}: needs a horizon and at least one task")
    if any(task > len(ts.tasks) for task, _ in ts.overruns):
        raise ValueError(f"{path}: overrun for a task that does not exist")
    return ts


def write(ts, file):
    for c in ts.comments:
        print(f"# {c}", file=file)
    print(f"tick_us {ts.tick_us}", file=file)
    print(f"horizon {ts.horizon}", file=file)
    for i, t in enumerate(ts.tasks, 1):
        print(f"task {i} {t.C} {t.T}", file=file)
    for (task, job), extra in ts.overruns.items():
        print(f"overrun {task} {job} {extra}", file=file)
