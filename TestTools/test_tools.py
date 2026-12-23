# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for the Python tools (A1, A3, B6). Run with "make test"."""
import io
import os
import tempfile
import unittest

import check_trace
import generate
import schedulability as s
import taskset
from taskset import Task

HERE = os.path.dirname(os.path.abspath(__file__))


def example(name):
    return os.path.join(HERE, name)


class TaskSetFile(unittest.TestCase):
    def read_text(self, text):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "x.taskset")
            with open(path, "w") as f:
                f.write(text)
            return taskset.read(path)

    def test_write_then_read(self):
        ts = taskset.TaskSet([Task(2, 5), Task(4, 7)], 35, 500, {(1, 2): 3}, ["note"])
        out = io.StringIO()
        taskset.write(ts, out)
        self.assertEqual(self.read_text(out.getvalue()), ts)

    def test_bad_files(self):
        for text in ("horizon 10", "task 1 2 5", "horizon 10\ntask 2 2 5",
                     "horizon 10\ntask 1 2", "horizon 10\ntask 1 0 5",
                     "horizon 10\ntask 1 2 5\nfoo 1", "horizon 10\ntask 1 2 x",
                     "horizon 10\ntask 1 2 5\noverrun 2 1 1"):
            with self.subTest(text), self.assertRaises(ValueError):
                self.read_text(text)


class Generator(unittest.TestCase):
    def test_same_seed_same_set(self):
        args = (10, 0.9, (10, 100), 1000)
        self.assertEqual(generate.generate(1, *args), generate.generate(1, *args))
        self.assertNotEqual(generate.generate(1, *args), generate.generate(2, *args))

    def test_load_and_periods(self):
        for periods in ((10, 100), "primes"):
            for seed in range(200):
                ts = generate.generate(seed, 10, 0.9, periods, 1000)
                load = float(taskset.load(ts.tasks))
                self.assertLessEqual(load, 0.9 + 1e-12)
                self.assertGreater(load, 0.899)
                for t in ts.tasks:
                    if periods == "primes":
                        self.assertIn(t.T / 1000, generate.PRIME_PERIODS)
                    else:
                        self.assertTrue(10_000 <= t.T <= 100_000)

    def test_prime_periods_share_one_cycle(self):
        self.assertTrue(all(510510 % p == 0 for p in generate.PRIME_PERIODS))

    def test_load_is_split_evenly_on_average(self):
        import random
        rng = random.Random(1)
        splits = [generate.uunifast(rng, 4, 0.8) for _ in range(20000)]
        for i in range(4):
            self.assertAlmostEqual(sum(x[i] for x in splits) / 20000, 0.2, delta=0.005)


class Schedulability(unittest.TestCase):
    def test_bound(self):
        for n, bound in ((1, 1.0), (2, 0.8284), (3, 0.7798), (4, 0.7568)):
            self.assertAlmostEqual(s.liu_layland_bound(n), bound, places=4)

    def test_robot_example_from_first_paper(self):
        robot = [Task(20, 50), Task(21, 70), Task(10, 200), Task(12, 240)]
        self.assertEqual(s.response_times(robot), [20, 41, 92, 124])

    def test_example_taskset(self):
        tasks = taskset.read(example("example.taskset")).tasks
        self.assertEqual(s.response_times(tasks), [20, None])
        self.assertTrue(s.edf_schedulable(tasks))

    def test_edf_at_exactly_full_load(self):
        self.assertTrue(s.edf_schedulable([Task(1, 3), Task(1, 3), Task(1, 3)]))
        self.assertFalse(s.edf_schedulable([Task(1, 3), Task(1, 3), Task(334, 1000)]))

    def test_lehoczky_example(self):
        # Section 2 of the paper: task 3 finishes exactly at 300.
        self.assertEqual(
            s.response_times([Task(40, 100), Task(40, 150), Task(100, 350)])[2], 300)

    def test_breakdown_formula_for_two_tasks(self):
        # Equation 5 of the paper: equal C, T2 = R * T1 with R from 1 to 2.
        for r in (1000, 1200, 1500, 1750, 2000):
            R = r / 1000
            self.assertAlmostEqual(s.breakdown_utilization([1, 1], [1000, r]),
                                   (R + 1) / min(2 * R, 3))

    def test_breakdown_harmonic_periods(self):
        self.assertAlmostEqual(s.breakdown_utilization([1, 5, 3], [10, 20, 40]), 1.0)

    def test_breakdown_agrees_with_response_times(self):
        for seed in range(100):
            tasks = generate.generate(seed, 6, 0.5, (10, 100), 1000, 10_000).tasks
            C, T = [t.C for t in tasks], [t.T for t in tasks]
            factor = s.breakdown_utilization(C, T) / float(taskset.load(tasks))
            for change, meets in ((0.999, True), (1.001, False)):
                scaled = [Task(int(c * factor * change), t) for c, t in zip(C, T)]
                self.assertEqual(s.rms_schedulable(scaled), meets, f"seed {seed}")


class TraceChecker(unittest.TestCase):
    def setUp(self):
        self.ts = taskset.read(example("example.taskset"))
        self.traces = [check_trace.read_trace(example(f"example_{p}.trace"))
                       for p in ("rms", "edf")]

    def test_accepts_the_examples(self):
        for policy, events in self.traces:
            self.assertEqual(check_trace.check(self.ts, policy, events), [])
            self.assertEqual(check_trace.check(self.ts, policy, events, board=True), [])

    def test_rejects_the_other_policy(self):
        for policy, events in self.traces:
            other = "EDF" if policy == "RMS" else "RMS"
            for board in (False, True):
                self.assertTrue(check_trace.check(self.ts, other, events, board))

    def test_rejects_every_single_line_change(self):
        for policy, events in self.traces:
            for i, e in enumerate(events):
                for change in ([], [e, e], [e._replace(time=e.time + 1)],
                               [e._replace(time=e.time - 1)], [e._replace(task=3 - e.task)],
                               [e._replace(job=e.job + 1)]):
                    broken = events[:i] + change + events[i + 1:]
                    with self.subTest(policy=policy, line=e.line, change=change):
                        self.assertTrue(check_trace.check(self.ts, policy, broken))

    def test_board_allows_one_tick(self):
        ts = taskset.TaskSet([Task(3, 10)], 10)
        E = check_trace.Event
        for start, accepted in ((1, True), (2, False)):
            events = [E(1, 0, "release", 1, 1), E(2, start, "run", 1, 1),
                      E(3, 4, "complete", 1, 1)]
            self.assertEqual(check_trace.check(ts, "EDF", events, board=True) == [], accepted)
            self.assertTrue(check_trace.check(ts, "EDF", events))


if __name__ == "__main__":
    unittest.main()
