#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Is a trace of the simulator correct?

    python3 check_trace.py example.taskset example_rms.trace

It works out the correct schedule itself, from the rules in Simulator/simulator.c and
Atmega/scheduler.h, and compares the two. It shares no code with the simulator or the
algorithms, so a mistake there shows up here.
"""
import sys
from collections import namedtuple
from dataclasses import dataclass

import taskset

Event = namedtuple("Event", "time kind task job")

COLUMNS = "time,event,task,job"


@dataclass
class Task:
    C: int
    T: int          # period; for a one-time job, its relative deadline
    first: int = 0  # release of the first job
    once: bool = False

    def release(self, job):
        return self.first + (job - 1) * self.T


class TaskSet:
    """A task set in which a one-time job is a task with a single job."""

    def __init__(self, ts):
        self.horizon, self.overruns = ts.horizon, ts.overruns
        self.tasks = ([Task(t.C, t.T) for t in ts.tasks] +
                      [Task(j.C, j.D, j.release, True) for j in ts.once])

    def execution_time(self, task, job):
        return self.tasks[task - 1].C + self.overruns.get((task, job), 0)


def read_taskset(path):
    return TaskSet(taskset.read(path))


def read_trace(path):
    """Return (policy, events)."""
    policy, events = None, []
    with open(path) as f:
        for number, line in enumerate(f, 1):
            if line.startswith("# policy "):
                policy = line.split()[2]
            elif not line.startswith("#") and line.strip() != COLUMNS:
                try:
                    time, kind, task, job = line.split(",")
                    events.append(Event(int(time), kind, int(task), int(job)))
                except ValueError:
                    raise ValueError(f"{path}:{number}: not a trace line: {line.strip()}") from None
    if policy not in ("RMS", "EDF"):
        raise ValueError(f"{path}: needs a '# policy RMS' or '# policy EDF' line")
    return policy, events


def correct_schedule(ts, policy):
    """All events, in the order given in Simulator/simulator.c."""
    # Every job of the run: [release, task, job, deadline, remaining execution time]
    coming = sorted([t.release(job), i, job, t.release(job + 1), ts.execution_time(i, job)]
                    for i, t in enumerate(ts.tasks, 1)
                    for job in range(1, 2 if t.once else -(-ts.horizon // t.T) + 1))
    events, waiting, running, now = [], [], None, 0

    def first(job):
        release, task, number, deadline, _ = job
        if policy == "RMS":
            return ts.tasks[task - 1].T, task, number
        return deadline, job is not running, task, number

    while True:
        if running and running[4] == 0:
            events.append(Event(now, "complete", *running[1:3]))
            waiting.remove(running)
            running = None
        events += [Event(now, "miss", *job[1:3])
                   for job in sorted(waiting, key=lambda job: job[1]) if job[3] == now]
        if now == ts.horizon:
            return events
        while coming and coming[0][0] == now:
            waiting.append(coming.pop(0))
            events.append(Event(now, "release", *waiting[-1][1:3]))

        chosen = min(waiting, key=first, default=None)
        if chosen is not running:
            if running:
                events.append(Event(now, "preempt", *running[1:3]))
            events.append(Event(now, "run", *chosen[1:3]))
            running = chosen

        # Nothing changes before the next release, deadline or completion.
        times = [ts.horizon] + [job[3] for job in waiting if job[3] > now]
        times += [coming[0][0]] if coming else []
        times += [now + running[4]] if running else []
        if running:
            running[4] -= min(times) - now
        now = min(times)


def first_difference(ts, policy, events):
    """Describe the first event that is wrong. None if the trace is correct."""
    correct = correct_schedule(ts, policy)
    for i in range(max(len(correct), len(events))):
        expected = correct[i] if i < len(correct) else "nothing"
        found = events[i] if i < len(events) else "nothing"
        if found != expected:
            return f"event {i + 1}: expected {expected}, found {found}"
    return None


def main():
    if len(sys.argv) != 3:
        sys.exit("usage: check_trace.py FILE.taskset FILE.trace")
    try:
        policy, events = read_trace(sys.argv[2])
        difference = first_difference(read_taskset(sys.argv[1]), policy, events)
    except (OSError, ValueError) as e:
        sys.exit(f"error: {e}")
    if difference:
        sys.exit(f"WRONG: {difference}")
    count = [e.kind for e in events].count
    print(f"OK: {policy}, {count('miss')} misses, {count('preempt')} preemptions")


if __name__ == "__main__":
    main()
