# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for the single-core simulator (A2). Run with "make test"."""
import csv
import io
import os
import random
import shutil
import subprocess
import tempfile
import unittest

import check_trace
import generate
import schedulability
import taskset
from taskset import OneTimeJob, Task, TaskSet

HERE = os.path.dirname(os.path.abspath(__file__))
SIMULATOR = shutil.which("simulator", path=os.path.join(HERE, "..", "build"))


class SimulatorTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.taskset = os.path.join(directory.name, "x.taskset")
        self.trace = os.path.join(directory.name, "x.trace")

    def run_file(self, policy, path):
        """Return the summary: {task: row}. Checks the trace, and the summary against it."""
        done = subprocess.run([SIMULATOR, policy, path, self.trace], stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        summary = {row["task"]: row for row in csv.DictReader(io.StringIO(done.stdout))}
        ts = check_trace.read_taskset(path)
        traced_policy, events = check_trace.read_trace(self.trace)
        self.assertEqual(traced_policy, policy)
        self.assertEqual(check_trace.check(ts, policy, events), [])
        self.compare(ts, events, summary)
        return summary

    def compare(self, ts, events, summary):
        kinds = {"release": "released", "complete": "completed", "miss": "missed",
                 "preempt": "preempted"}
        for kind, column in kinds.items():
            for i in range(1, len(ts.tasks) + 1):
                count = sum(e.kind == kind and e.task == i for e in events)
                self.assertEqual(int(summary[str(i)][column]), count)
            self.assertEqual(int(summary["all"][column]), sum(e.kind == kind for e in events))
        for i, t in enumerate(ts.tasks, 1):
            times = [e.time - t.release(e.job) for e in events
                     if e.kind == "complete" and e.task == i]
            row = summary[str(i)]
            if times:
                self.assertEqual(int(row["response_max"]), max(times))
                self.assertAlmostEqual(float(row["response_mean"]), sum(times) / len(times), 2)
            else:
                self.assertEqual((row["response_max"], row["response_mean"]), ("", ""))

    def run_set(self, policy, ts):
        with open(self.taskset, "w") as f:
            taskset.write(ts, f)
        return self.run_file(policy, self.taskset)

    def column(self, summary, name):
        return [int(row[name]) for task, row in summary.items() if task != "all"]


class WorkedExamples(SimulatorTest):
    def test_shared_example_gives_the_expected_traces(self):
        for policy, misses, preemptions in (("RMS", "1", "5"), ("EDF", "0", "1")):
            total = self.run_file(policy, os.path.join(HERE, "example.taskset"))["all"]
            self.assertEqual((total["missed"], total["preempted"]), (misses, preemptions))
            with open(self.trace) as got, \
                    open(os.path.join(HERE, f"example_{policy.lower()}.trace")) as expected:
                self.assertEqual(got.read(), expected.read())

    def test_robot_example_from_first_paper(self):
        robot = [Task(20, 50), Task(21, 70), Task(10, 200), Task(12, 240)]
        summary = self.run_set("RMS", TaskSet(robot, 8400))
        self.assertEqual(self.column(summary, "response_max"), [20, 41, 92, 124])
        self.assertEqual(summary["all"]["missed"], "0")
        self.assertEqual(self.run_set("EDF", TaskSet(robot, 8400))["all"]["missed"], "0")

    def test_permanent_overload(self):
        # Buttazzo (2005): load 1.25. EDF slows every task down, RMS starves task 3.
        tasks = [Task(4, 8), Task(6, 12), Task(5, 20)]
        self.assertEqual(self.column(self.run_set("EDF", TaskSet(tasks, 120)), "completed"),
                         [12, 8, 4])
        self.assertEqual(self.column(self.run_set("RMS", TaskSet(tasks, 120)), "completed"),
                         [15, 10, 0])

    def test_transient_overload(self):
        # Buttazzo (2005), times doubled: the first two jobs of task 1 overrun by 1.5.
        # Under RMS task 2 misses its deadline, and not the task with the longest period.
        tasks = [Task(4, 10), Task(6, 18), Task(2, 40), Task(2, 60)]
        self.assertEqual(self.run_set("RMS", TaskSet(tasks, 360))["all"]["missed"], "0")
        summary = self.run_set("RMS", TaskSet(tasks, 360, overruns={(1, 1): 3, (1, 2): 3}))
        missed = self.column(summary, "missed")
        self.assertGreater(missed[1], 0)
        self.assertEqual(missed[3], 0)


class RandomSets(SimulatorTest):
    def test_agrees_with_schedulability_tests(self):
        outcomes = set()
        for seed in range(60):
            load = (0.7, 0.85, 0.95, 1.0)[seed % 4]
            tasks = generate.generate(seed, 5, load, (10, 60), 1, 100).tasks
            # Longer than any period, so the first and worst job of each task is included.
            ts = TaskSet(tasks, 40_000)
            predicted = schedulability.response_times(tasks)
            summary = self.run_set("RMS", ts)
            for i, R in enumerate(predicted, 1):
                row = summary[str(i)]
                self.assertEqual(int(row["missed"]) > 0, R is None, f"seed {seed} task {i}")
                if R is not None:
                    self.assertEqual(int(row["response_max"]), R)
            outcomes.add(None in predicted)
            self.assertEqual(self.run_set("EDF", ts)["all"]["missed"], "0", f"seed {seed}")
        self.assertEqual(outcomes, {True, False})

    def test_traces_follow_the_rules(self):
        # Small numbers give many ties. Loads go beyond 1, with overruns and one-time jobs.
        rng = random.Random(1)
        for _ in range(300):
            tasks = [Task(rng.randint(1, 4), rng.randint(2, 15))
                     for _ in range(rng.randint(0, 5))]
            once = [OneTimeJob(rng.randint(0, 50), rng.randint(1, 6), rng.randint(1, 20))
                    for _ in range(rng.randint(0 if tasks else 1, 3))]
            overruns = {(rng.randint(1, len(tasks) + len(once)), rng.randint(1, 4)):
                        rng.randint(1, 6) for _ in range(rng.randint(0, 3))}
            ts = TaskSet(tasks, rng.randint(51, 150), overruns=overruns, once=once)
            for policy in ("RMS", "EDF"):
                self.run_set(policy, ts)


class BadInput(SimulatorTest):
    def test_refused(self):
        for text in ("", "horizon 10", "task 1 2 5", "horizon 10\ntask 2 2 5",
                     "horizon 10\ntask 1 2", "horizon 10\ntask 1 2 5 6",
                     "horizon 10\ntask 1 0 5", "horizon 10\ntask 1 2 5\nfoo 1",
                     "horizon 10\ntask 1 2 x", "horizon 10\ntask 1 2 5\noverrun 2 1 1",
                     "horizon 10\nonce 1 0 2 5\ntask 2 2 5", "horizon 10\nonce 1 -1 2 5",
                     "horizon 10\nonce 1 10 2 5", "horizon 2147483647\ntask 1 2 5",
                     "horizon 99999999999\ntask 1 2 5"):
            with self.subTest(text):
                with open(self.taskset, "w") as f:
                    f.write(text)
                done = subprocess.run([SIMULATOR, "RMS", self.taskset], stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, universal_newlines=True)
                self.assertEqual(done.returncode, 1)
                self.assertTrue(done.stderr.startswith("error: "))
                self.assertEqual(done.stdout, "")


if __name__ == "__main__":
    unittest.main()
