# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for the simulator. Run with "make test"."""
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
        self.assertIsNone(check_trace.first_difference(ts, policy, events))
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

    def run_set(self, policy, ts):
        with open(self.taskset, "w") as f:
            taskset.write(ts, f)
        return self.run_file(policy, self.taskset)


class WorkedExamples(SimulatorTest):
    def test_shared_example_gives_the_expected_traces(self):
        for policy, misses, preemptions in (("RMS", "1", "5"), ("EDF", "0", "1")):
            total = self.run_file(policy, os.path.join(HERE, "example.taskset"))["all"]
            self.assertEqual((total["missed"], total["preempted"]), (misses, preemptions))
            with open(self.trace) as got, \
                    open(os.path.join(HERE, f"example_{policy.lower()}.trace")) as expected:
                self.assertEqual(got.read(), expected.read())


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
                self.assertEqual(int(summary[str(i)]["missed"]) > 0, R is None,
                                 f"seed {seed} task {i}")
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
                     "horizon 10\ntask 1 2", "horizon 10\ntask 1 2 5\nfoo 1",
                     "horizon 10\ntask 1 -2 5", "horizon 10\nonce 1 0 1 5\ntask 2 2 6",
                     "horizon 10\ntask 1 2 5\noverrun 2 1 1"):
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
