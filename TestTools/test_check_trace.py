# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for the trace checker (B6). Run with "make test"."""
import os
import tempfile
import unittest

from check_trace import Event, Task, TaskSet, check, read_taskset, read_trace

HERE = os.path.dirname(os.path.abspath(__file__))


def trace(text):
    """Events from lines such as "0 release 1 1"."""
    events = []
    for number, line in enumerate(text.strip().splitlines(), 1):
        time, kind, task, job = line.split()
        events.append(Event(number, int(time), kind, int(task), int(job)))
    return events


class TaskSetFile(unittest.TestCase):
    def read_text(self, text):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "x.taskset")
            with open(path, "w") as f:
                f.write(text)
            return read_taskset(path)

    def test_every_item(self):
        ts = self.read_text("# note\ntick_us 500\nhorizon 35\ntask 1 2 5  # first\n"
                            "once 2 0 4 7\noverrun 1 2 3\n")
        self.assertEqual(ts, TaskSet(35, [Task(2, 5), Task(4, 7, 0, True)], {(1, 2): 3}))

    def test_bad_files(self):
        for text in ("horizon 10", "task 1 2 5", "horizon 10\ntask 2 2 5",
                     "horizon 10\ntask 1 2", "horizon 10\ntask 1 0 5",
                     "horizon 10\ntask 1 2 5\nfoo 1", "horizon 10\ntask 1 2 x",
                     "horizon 10\ntask 1 2 5\noverrun 2 1 1",
                     "horizon 10\nonce 1 0 2 5\ntask 2 2 5",
                     "horizon 10\nonce 1 -1 2 5", "horizon 10\nonce 1 10 2 5"):
            with self.subTest(text), self.assertRaises(ValueError):
                self.read_text(text)


class Examples(unittest.TestCase):
    def setUp(self):
        self.ts = read_taskset(os.path.join(HERE, "example.taskset"))
        self.traces = [read_trace(os.path.join(HERE, f"example_{p}.trace"))
                       for p in ("rms", "edf")]

    def test_accepted(self):
        for policy, events in self.traces:
            for board in (False, True):
                self.assertEqual(check(self.ts, policy, events, board), [])

    def test_other_policy_rejected(self):
        for policy, events in self.traces:
            other = "EDF" if policy == "RMS" else "RMS"
            for board in (False, True):
                self.assertTrue(check(self.ts, other, events, board))

    def test_every_single_line_change_rejected(self):
        for policy, events in self.traces:
            for i, e in enumerate(events):
                for change in ([], [e, e], [e._replace(time=e.time + 1)],
                               [e._replace(time=e.time - 1)], [e._replace(task=3 - e.task)],
                               [e._replace(job=e.job + 1)]):
                    broken = events[:i] + change + events[i + 1:]
                    with self.subTest(policy=policy, line=e.line, change=change):
                        self.assertTrue(check(self.ts, policy, broken))


class OneTimeJobs(unittest.TestCase):
    # The domino effect: jobs 1 and 2 would finish on time (at 3 and 5), but job 3
    # arrives at tick 1 with an earlier deadline and makes both of them late.
    ts = TaskSet(10, [Task(3, 3, 0, True), Task(2, 5, 0, True), Task(1, 1, 1, True)])
    domino = trace("""
        0 release 1 1
        0 release 2 1
        0 run 1 1
        1 release 3 1
        1 preempt 1 1
        1 run 3 1
        2 complete 3 1
        2 run 1 1
        3 miss 1 1
        4 complete 1 1
        4 run 2 1
        5 miss 2 1
        6 complete 2 1""")

    def test_domino_effect_accepted(self):
        self.assertEqual(check(self.ts, "EDF", self.domino), [])

    def test_every_missing_line_rejected(self):
        for i in range(len(self.domino)):
            with self.subTest(line=i + 1):
                self.assertTrue(check(self.ts, "EDF", self.domino[:i] + self.domino[i + 1:]))

    def test_second_release_rejected(self):
        again = self.domino[:9] + trace("4 release 1 2") + self.domino[9:]
        self.assertTrue(check(self.ts, "EDF", again))

    def test_policies_rank_it_differently(self):
        # Task 1 is due at 50. The one-time job arrives at 30 and is due at 70, but its
        # relative deadline (40) is shorter than the period (50).
        ts = TaskSet(50, [Task(35, 50), Task(5, 40, 30, True)])
        start = "0 release 1 1\n0 run 1 1\n30 release 2 1\n"
        rms = trace(start + "30 preempt 1 1\n30 run 2 1\n35 complete 2 1\n35 run 1 1\n"
                            "40 complete 1 1")
        edf = trace(start + "35 complete 1 1\n35 run 2 1\n40 complete 2 1")
        self.assertEqual(check(ts, "RMS", rms), [])
        self.assertEqual(check(ts, "EDF", edf), [])
        self.assertTrue(check(ts, "EDF", rms))
        self.assertTrue(check(ts, "RMS", edf))


class LateJobs(unittest.TestCase):
    def test_job_finishing_exactly_one_period_late(self):
        # Job 1 completes at tick 10, the deadline of job 2. Its miss was at tick 5, and
        # the miss of job 2 comes after the completion within the same tick.
        ts = TaskSet(10, [Task(10, 5)])
        events = trace("0 release 1 1\n0 run 1 1\n5 miss 1 1\n5 release 1 2\n"
                       "10 complete 1 1\n10 miss 1 2")
        self.assertEqual(check(ts, "RMS", events), [])
        for missing in (2, 5):
            self.assertTrue(check(ts, "RMS", events[:missing] + events[missing + 1:]))


class Board(unittest.TestCase):
    def test_one_tick_allowed(self):
        ts = TaskSet(10, [Task(3, 10)])
        for start, accepted in ((1, True), (2, False)):
            events = trace(f"0 release 1 1\n{start} run 1 1\n4 complete 1 1")
            self.assertEqual(check(ts, "EDF", events, board=True) == [], accepted)
            self.assertTrue(check(ts, "EDF", events))


if __name__ == "__main__":
    unittest.main()
