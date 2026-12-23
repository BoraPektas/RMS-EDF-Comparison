# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for the simulator on several cores (A4). Run with "make test".

check_trace.py covers one core only. Here a second simulator, written separately and as
simply as possible, steps through every tick and must give the same trace.
"""
import os
import random
import subprocess
import tempfile
import unittest

import check_trace
import generate
import taskset
from taskset import OneTimeJob, Task, TaskSet

HERE = os.path.dirname(os.path.abspath(__file__))
SIMULATOR = os.path.join(HERE, "..", "build", "simulator")


def reference(ts, policy, cores):
    """The expected trace lines. ts is a check_trace.TaskSet."""
    lines = []
    jobs = []      # unfinished: [task, job, release, deadline, remaining]
    core_of = {}   # task -> core
    for now in range(ts.horizon + 1):
        for j in sorted(jobs):
            if j[4] == 0:
                lines.append(f"{now},complete,{j[0]},{j[1]},{core_of.pop(j[0])}")
        jobs = [j for j in jobs if j[4] > 0]
        lines += [f"{now},miss,{j[0]},{j[1]},0" for j in sorted(jobs) if j[3] == now]
        if now == ts.horizon:
            return lines
        for i, t in enumerate(ts.tasks, 1):
            since = now - t.first
            if since == 0 or (since > 0 and since % t.T == 0 and not t.once):
                job = since // t.T + 1
                jobs.append([i, job, now, now + t.T, ts.execution_time(i, job)])
                lines.append(f"{now},release,{i},{job},0")
        oldest = {}
        for j in sorted(jobs):
            oldest.setdefault(j[0], j)
        if policy == "RMS":
            order = sorted(oldest, key=lambda i: (ts.tasks[i - 1].T, i))
        else:
            order = sorted(oldest, key=lambda i: (oldest[i][3], i not in core_of, i))
        chosen = order[:cores]
        for i in sorted(core_of):
            if i not in chosen:
                lines.append(f"{now},preempt,{i},{oldest[i][1]},{core_of.pop(i)}")
        for i in sorted(chosen):
            if i not in core_of:
                core_of[i] = min(set(range(cores)) - set(core_of.values()))
                lines.append(f"{now},run,{i},{oldest[i][1]},{core_of[i]}")
            oldest[i][4] -= 1


class Multicore(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.taskset = os.path.join(directory.name, "x.taskset")
        self.trace = os.path.join(directory.name, "x.trace")

    def simulate(self, policy, cores, ts):
        with open(self.taskset, "w") as f:
            taskset.write(ts, f)
        subprocess.run([SIMULATOR, "-m", str(cores), policy, self.taskset, self.trace],
                       check=True, stdout=subprocess.DEVNULL)
        with open(self.trace) as f:
            return [x for x in f.read().splitlines() if x[0].isdigit()]

    def test_agrees_with_the_reference(self):
        rng = random.Random(2)
        for _ in range(400):
            tasks = [Task(rng.randint(1, 6), rng.randint(2, 15))
                     for _ in range(rng.randint(1, 8))]
            once = [OneTimeJob(rng.randint(0, 40), rng.randint(1, 8), rng.randint(1, 20))
                    for _ in range(rng.randint(0, 3))]
            overruns = {(rng.randint(1, len(tasks) + len(once)), rng.randint(1, 4)):
                        rng.randint(1, 6) for _ in range(rng.randint(0, 3))}
            ts = TaskSet(tasks, rng.randint(41, 120), overruns=overruns, once=once)
            for policy in ("RMS", "EDF"):
                cores = rng.randint(1, 5)
                lines = self.simulate(policy, cores, ts)
                expected = reference(check_trace.read_taskset(self.taskset), policy, cores)
                self.assertEqual(lines, expected)

    def test_dhall_and_liu(self):
        # Even with a load near 1 on many cores, the long task misses its deadline.
        for cores in (2, 4, 8):
            ts = generate.dhall(cores)
            self.assertLess(float(taskset.load(ts.tasks)), 1.02)
            for policy in ("RMS", "EDF"):
                missed = [x for x in self.simulate(policy, cores, ts) if ",miss," in x]
                self.assertEqual(missed, [f"1001,miss,{cores + 1},1,0"])
        # One more core is enough.
        self.assertFalse([x for x in self.simulate("EDF", 3, generate.dhall(2)) if ",miss," in x])

    def test_bad_core_count(self):
        for m in ("0", "-1", "x", "", "1000"):
            done = subprocess.run([SIMULATOR, "-m", m, "RMS",
                                   os.path.join(HERE, "example.taskset")],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.assertEqual(done.returncode, 2, m)


if __name__ == "__main__":
    unittest.main()
