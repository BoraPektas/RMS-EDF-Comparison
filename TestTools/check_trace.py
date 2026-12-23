#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Trace checker (B6): does a trace follow the rules in SPEC.md?

    python3 check_trace.py example.taskset example_rms.trace
    python3 check_trace.py --board example.taskset uno.trace

This is the independent check on the scheduler core, so it shares no code with Atmega/ or
with the other tools, and reads task set files itself.
It replays the trace line by line, works out for itself which job should be running,
and reports every difference.

Simulator traces are checked exactly. With --board, times may be off by one tick, and
execution times and the order of events within a tick are not checked, because events on
the Uno fall between ticks.
"""
import argparse
import sys
from collections import namedtuple
from dataclasses import dataclass, field

Event = namedtuple("Event", "line time kind task job")

COLUMNS = "time,event,task,job,core"
ORDER = {"complete": 0, "miss": 1, "release": 2, "preempt": 3, "run": 4}


@dataclass
class Task:
    C: int            # execution time
    T: int            # period; for a one-time job, its relative deadline
    first: int = 0    # release of the first job
    once: bool = False

    def release(self, job):
        return self.first + (job - 1) * self.T

    def due(self, job):
        return self.first + job * self.T

    def jobs_released_before(self, time):
        return 1 if self.once else -(-time // self.T)

    def jobs_due_by(self, time):
        due = max(0, (time - self.first) // self.T)
        return min(due, 1) if self.once else due


@dataclass
class TaskSet:
    horizon: int = 0
    tasks: list = field(default_factory=list)     # tasks[0] is task 1
    overruns: dict = field(default_factory=dict)  # (task, job) -> extra ticks

    def execution_time(self, task, job):
        return self.tasks[task - 1].C + self.overruns.get((task, job), 0)


def read_taskset(path):
    ts = TaskSet()
    arguments = {"tick_us": 1, "horizon": 1, "task": 3, "once": 4, "overrun": 3}
    with open(path) as f:
        for number, line in enumerate(f, 1):
            words = line.partition("#")[0].split()
            if not words:
                continue
            key = words[0]
            try:
                values = [int(w) for w in words[1:]]
                if len(values) != arguments.get(key):
                    raise ValueError("unknown item or wrong number of values")
                if any(v < 1 for i, v in enumerate(values) if (key, i) != ("once", 1)):
                    raise ValueError("values must be at least 1")
                if key in ("task", "once") and values[0] != len(ts.tasks) + 1:
                    raise ValueError("IDs must be 1, 2, 3... in order")
                if key == "horizon":
                    ts.horizon = values[0]
                elif key == "task":
                    if ts.tasks and ts.tasks[-1].once:
                        raise ValueError("periodic tasks come before one-time jobs")
                    ts.tasks.append(Task(values[1], values[2]))
                elif key == "once":
                    if values[1] < 0:
                        raise ValueError("a release cannot be negative")
                    ts.tasks.append(Task(values[2], values[3], values[1], once=True))
                elif key == "overrun":
                    ts.overruns[values[0], values[1]] = values[2]
            except ValueError as e:
                raise ValueError(f"{path}:{number}: {e}") from None
    if not ts.tasks or not ts.horizon:
        raise ValueError(f"{path}: needs a horizon and at least one task")
    if any(t.first >= ts.horizon for t in ts.tasks):
        raise ValueError(f"{path}: a one-time job is released after the horizon")
    if any(task > len(ts.tasks) for task, _ in ts.overruns):
        raise ValueError(f"{path}: overrun for a task that does not exist")
    return ts


def read_trace(path):
    """Return (policy, events)."""
    policy, header, events = None, False, []
    with open(path) as f:
        for number, text in enumerate(f, 1):
            text = text.strip()
            if text.startswith("#"):
                words = text[1:].split()
                if words[:1] == ["policy"]:
                    policy = words[1] if len(words) > 1 else None
            elif text == COLUMNS:
                header = True
            elif text:
                try:
                    time, kind, task, job, core = text.split(",")
                    if not header or kind not in ORDER:
                        raise ValueError
                    event = Event(number, int(time), kind, int(task), int(job))
                    if int(core) != 0:
                        raise ValueError
                except ValueError:
                    raise ValueError(f"{path}:{number}: not a valid single-core trace line: "
                                     f"{text}") from None
                events.append(event)
    if policy not in ("RMS", "EDF"):
        raise ValueError(f"{path}: needs a '# policy RMS' or '# policy EDF' line")
    return policy, events


class Checker:
    def __init__(self, ts, policy, board=False):
        self.ts, self.policy, self.board = ts, policy, board
        n = len(ts.tasks) + 1  # index 0 is unused, so that indices are task IDs
        self.released = [0] * n
        self.completed = [0] * n
        self.missed = set()       # (task, job)
        self.used = {}            # (task, job) -> processor time so far
        self.running = None       # task that has the processor
        self.preempted = None     # task that lost it, until the next run
        self.since = 0            # when the running task got the processor
        self.wrong_since = None   # when the wrong job started to have the processor
        self.now = 0
        self.errors = []

    def error(self, line, text):
        self.errors.append(f"line {line}, tick {self.now}: {text}")

    def expected(self):
        """The task that should have the processor now, or None."""
        ready = [i for i in range(1, len(self.released)) if self.released[i] > self.completed[i]]
        if self.policy == "RMS":
            return min(ready, key=lambda i: (self.ts.tasks[i - 1].T, i), default=None)
        current = self.running or self.preempted
        return min(ready, default=None, key=lambda i: (
            self.ts.tasks[i - 1].due(self.completed[i] + 1), i != current, i))

    def advance(self, time, line):
        """Time moves on: the right job must have had the processor."""
        allowed = 1 if self.board else 0
        if self.wrong_since is not None and time - self.wrong_since > allowed:
            self.error(line, f"{name(self.expected())} should have the processor from tick "
                             f"{self.wrong_since}, but {name(self.running)} has it")
        self.now = time

    def check(self, events):
        previous = None
        for e in events:
            if not 1 <= e.task <= len(self.ts.tasks):
                self.error(e.line, f"task {e.task} does not exist")
                continue
            if e.time < self.now or e.time > self.ts.horizon:
                self.error(e.line, f"tick {e.time} is out of order or after the horizon")
                continue
            if e.time > self.now:
                self.advance(e.time, e.line)
            elif previous and not self.board and (
                    (ORDER[e.kind], e.task) <= (ORDER[previous.kind], previous.task)):
                self.error(e.line, f"{e.kind} comes after {previous.kind} within one tick")
            if e.time == self.ts.horizon and e.kind not in ("complete", "miss"):
                self.error(e.line, f"{e.kind} at the horizon")
            getattr(self, "on_" + e.kind)(e)
            previous = e

            if self.running == self.expected():
                self.wrong_since = None
            elif self.wrong_since is None:
                self.wrong_since = self.now
        self.finish(events[-1].line if events else 0)
        return self.errors

    def on_release(self, e):
        release = self.ts.tasks[e.task - 1].release(e.job)
        if e.job != self.released[e.task] + 1:
            self.error(e.line, f"task {e.task} releases job {e.job}, "
                               f"expected job {self.released[e.task] + 1}")
        if e.time != release:
            self.error(e.line, f"release belongs at tick {release}")
        self.check_misses_reported(e.task, e.line)
        self.released[e.task] = e.job

    def on_run(self, e):
        if self.running is not None:
            self.error(e.line, f"{name(self.running)} still has the processor")
        elif e.task == self.preempted:
            self.error(e.line, f"{name(e.task)} was preempted for nothing")
        self.check_is_oldest(e)
        should = self.expected()
        if e.task != should:
            self.error(e.line, f"{self.policy} should run {name(should)}, not {name(e.task)}")
        self.running, self.preempted, self.since = e.task, None, self.now

    def on_preempt(self, e):
        self.stop(e)
        self.preempted = e.task

    def on_complete(self, e):
        self.stop(e)
        need, used = self.ts.execution_time(e.task, e.job), self.used.get((e.task, e.job), 0)
        if not self.board and used != need:
            self.error(e.line, f"task {e.task} job {e.job} ran for {used} ticks, needs {need}")
        if self.now > self.ts.tasks[e.task - 1].due(e.job):
            self.check_miss_reported(e.task, e.job, e.line)
        self.completed[e.task] = e.job

    def on_miss(self, e):
        due = self.ts.tasks[e.task - 1].due(e.job)
        if e.time != due:
            self.error(e.line, f"task {e.task} job {e.job} is due at tick {due}")
        if not self.completed[e.task] < e.job <= self.released[e.task]:
            self.error(e.line, f"task {e.task} job {e.job} is not an unfinished job")
        if (e.task, e.job) in self.missed:
            self.error(e.line, f"task {e.task} job {e.job} was already reported")
        self.missed.add((e.task, e.job))

    def stop(self, e):
        """The running job leaves the processor."""
        if e.task != self.running:
            self.error(e.line, f"{e.kind} for {name(e.task)}, but {name(self.running)} "
                               f"has the processor")
        else:
            key = e.task, self.completed[e.task] + 1
            self.used[key] = self.used.get(key, 0) + self.now - self.since
        self.check_is_oldest(e)
        self.running = None

    def check_is_oldest(self, e):
        if e.job != self.completed[e.task] + 1 or e.job > self.released[e.task]:
            self.error(e.line, f"task {e.task} job {e.job} is not its oldest unfinished job")

    def check_misses_reported(self, task, line):
        """Every job that is due by now is either completed or reported as a miss."""
        due = self.ts.tasks[task - 1].jobs_due_by(self.now)
        for job in range(self.completed[task] + 1, due + 1):
            self.check_miss_reported(task, job, line)

    def check_miss_reported(self, task, job, line):
        if (task, job) not in self.missed:
            self.missed.add((task, job))
            self.error(line, f"task {task} job {job} missed its deadline, but no miss "
                             f"is reported")

    def finish(self, line):
        """The trace ended: look for events that should have been there."""
        self.advance(self.ts.horizon, line)
        if self.running and not self.board:
            job = self.completed[self.running] + 1
            used = self.used.get((self.running, job), 0) + self.now - self.since
            if used >= self.ts.execution_time(self.running, job):
                self.error(line, f"task {self.running} job {job} never completes")
        for i, t in enumerate(self.ts.tasks, 1):
            jobs = t.jobs_released_before(self.ts.horizon)
            if self.released[i] != jobs:
                self.error(line, f"task {i} releases {self.released[i]} jobs, expected {jobs}")
            self.check_misses_reported(i, line)


def name(task):
    return "no task" if task is None else f"task {task}"


def check(ts, policy, events, board=False):
    """Return a list of error messages. An empty list means the trace is correct."""
    return Checker(ts, policy, board).check(events)


def main():
    p = argparse.ArgumentParser(description="Check a trace against the scheduling rules.")
    p.add_argument("--board", action="store_true", help="the trace was recorded on the Uno")
    p.add_argument("taskset")
    p.add_argument("trace")
    a = p.parse_args()
    try:
        ts = read_taskset(a.taskset)
        policy, events = read_trace(a.trace)
    except (OSError, ValueError) as e:
        sys.exit(f"error: {e}")
    errors = check(ts, policy, events, a.board)
    for message in errors[:20]:
        print(message)
    if len(errors) > 20:
        print(f"... and {len(errors) - 20} more")
    if errors:
        print(f"REJECTED: {len(errors)} problems")
        sys.exit(1)
    count = [e.kind for e in events].count
    print(f"OK: {policy}, {count('miss')} misses, {count('preempt')} preemptions")


if __name__ == "__main__":
    main()
