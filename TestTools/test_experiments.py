# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for the experiments. Run with "make test"."""
import os
import unittest

import check_trace
import draw_schedule
import experiments
import generate
import results
from taskset import Task, TaskSet

HERE = os.path.dirname(os.path.abspath(__file__))
TRACES = [os.path.join(HERE, name) for name in ("example_rms.trace", "example_edf.trace")]


class ExperimentTest(unittest.TestCase):
    def test_rounded(self):
        ts = experiments.rounded(TaskSet([Task(2600, 10400), Task(300, 20600)], 1000000))
        self.assertEqual(ts.tasks, [Task(3, 10), Task(1, 21)])
        self.assertEqual(ts.horizon, 1000)

    def test_rounding_versions(self):
        for seed in range(1, 6):
            row = experiments.rounding_run("rounded, load kept", 10, 0.9, seed)
            self.assertLessEqual(abs(row[4] - 0.9), 0.005)

    def test_ready_counts(self):
        # Worked out by hand. At 5, task 1 has two unfinished jobs but counts as one ready task.
        E = check_trace.Event
        events = [E(0, "release", 1, 1), E(0, "release", 2, 1), E(0, "run", 2, 1),
                  E(3, "complete", 2, 1), E(3, "run", 1, 1), E(5, "release", 1, 2),
                  E(6, "complete", 1, 1), E(6, "run", 1, 2), E(9, "complete", 1, 2)]
        self.assertEqual(experiments.ready_counts(events), [2, 1, 1, 1, 0])

    def test_tight_bound_example(self):
        # For two tasks the worst case of Liu & Layland has a load of 2 * (sqrt(2) - 1).
        self.assertEqual(experiments.bound_run("tight", "RMS", 2, "as built", 0)[-1], 0)
        self.assertEqual(experiments.bound_run("tight", "RMS", 2, "1% more", 0)[-1], 1)

    def test_overrun_seeds_are_schedulable(self):
        for (seed,) in experiments.overruns(3):
            ts = generate.generate(seed, 10, 0.90, experiments.UNIFORM, experiments.SHORT)
            for policy in ("RMS", "EDF"):
                self.assertEqual(experiments.simulate(policy, ts)["all"]["missed"], 0)

    def test_verdicts(self):
        self.assertIs(results.positive([1, 2, 3, 2]), True)
        self.assertIs(results.positive([-1, -2, -3, -2]), False)
        self.assertIsNone(results.positive([-5, 5, -4, 5]))  # the interval includes zero
        self.assertIs(results.all_of([True, None, False]), False)
        self.assertIsNone(results.all_of([True, None]))

    def test_drawing_shows_all_execution(self):
        for policy, events in draw_schedule.read(TRACES):
            busy = {i: sum(end - start for task, start, end, _ in draw_schedule.pieces(events)
                           if task == i) for i in (1, 2)}
            late = [p for p in draw_schedule.pieces(events) if p[3]]
            self.assertEqual(busy, {1: 14, 2: 20})  # 7 jobs of 2 ticks and 5 jobs of 4 ticks
            self.assertEqual(late, [(2, 7, 8, True)] if policy == "RMS" else [])

    def test_drawing_shows_a_job_that_is_still_running(self):
        events = [(0, "release", 1, 1), (0, "run", 1, 1), (5, "miss", 1, 1), (5, "release", 1, 2),
                  (9, "release", 2, 1)]
        self.assertEqual(draw_schedule.pieces(events), [(1, 0, 5, False), (1, 5, 9, True)])


if __name__ == "__main__":
    unittest.main()
