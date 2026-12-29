# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for the trace checker. Run with "make test".

The expected events here are worked out by hand, not by any of our programs.
"""
import unittest

import taskset
from check_trace import TaskSet, correct_schedule, first_difference
from taskset import OneTimeJob, Task


def schedule(policy, tasks, horizon, **more):
    ts = TaskSet(taskset.TaskSet(tasks, horizon, **more))
    return [f"{e.time} {e.kind} {e.task}.{e.job}" for e in correct_schedule(ts, policy)]


class CorrectSchedule(unittest.TestCase):
    # Buttazzo (2005), Figure 1, up to the first deadline of task 2.
    tasks = [Task(2, 5), Task(4, 7)]
    start = ["0 release 1.1", "0 release 2.1", "0 run 1.1", "2 complete 1.1", "2 run 2.1",
             "5 release 1.2"]

    def test_rms_misses(self):
        self.assertEqual(schedule("RMS", self.tasks, 7), self.start + [
            "5 preempt 2.1", "5 run 1.2", "7 complete 1.2", "7 miss 2.1"])

    def test_edf_does_not(self):
        self.assertEqual(schedule("EDF", self.tasks, 7), self.start + [
            "6 complete 2.1", "6 run 1.2"])

    def test_ties(self):
        # At 4, both are due at 8. EDF lets the running task 2 continue; RMS does not.
        tasks = [Task(1, 4), Task(5, 8)]
        self.assertNotIn("4 preempt 2.1", schedule("EDF", tasks, 8))
        self.assertIn("4 preempt 2.1", schedule("RMS", tasks, 8))

    def test_overrun_and_late_job(self):
        self.assertEqual(schedule("RMS", [Task(1, 3)], 6, overruns={(1, 1): 3}), [
            "0 release 1.1", "0 run 1.1", "3 miss 1.1", "3 release 1.2",
            "4 complete 1.1", "4 run 1.2", "5 complete 1.2"])

    def test_domino_effect(self):
        # The job that arrives at 1 makes both earlier jobs late.
        jobs = [OneTimeJob(0, 3, 3), OneTimeJob(0, 2, 5), OneTimeJob(1, 1, 1)]
        self.assertFalse([e for e in schedule("EDF", [], 10, once=jobs[:2]) if "miss" in e])
        self.assertEqual([e for e in schedule("EDF", [], 10, once=jobs) if "miss" in e],
                         ["3 miss 1.1", "5 miss 2.1"])


class Check(unittest.TestCase):
    def test_every_change_is_found(self):
        ts = TaskSet(taskset.TaskSet([Task(2, 5), Task(4, 7)], 35))
        for policy in ("RMS", "EDF"):
            events = correct_schedule(ts, policy)
            self.assertIsNone(first_difference(ts, policy, events))
            for i, e in enumerate(events):
                for changed in ([], [e._replace(job=9)]):  # removed, or with another job
                    wrong = events[:i] + changed + events[i + 1:]
                    self.assertIsNotNone(first_difference(ts, policy, wrong))
            self.assertIsNotNone(first_difference(ts, policy, events + events[-1:]))


if __name__ == "__main__":
    unittest.main()
