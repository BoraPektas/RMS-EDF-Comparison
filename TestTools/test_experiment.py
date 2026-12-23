# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for the experiment runner (A5). Run with "make test"."""
import csv
import glob
import json
import os
import tempfile
import unittest

import experiment

HERE = os.path.dirname(os.path.abspath(__file__))
RANDOM = {"type": "random", "tasks": [3, 5], "load": [0.5, 0.9], "periods": [10, 50],
          "horizon": 200, "repetitions": 5, "seed": 7}


class Experiment(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = directory.name

    def write(self, config):
        path = os.path.join(self.folder, "config.json")
        with open(path, "w") as f:
            json.dump(config, f)
        return path

    def run_config(self, path, name="out", processes=2):
        output = os.path.join(self.folder, name)
        info = experiment.run(path, output, processes)
        with open(os.path.join(output, "info.json")) as f:
            self.assertEqual(json.load(f), info)
        with open(os.path.join(output, "results.csv"), newline="") as f:
            text = f.read()
        return text, list(csv.DictReader(text.splitlines()))

    def test_random_sets(self):
        path = self.write({"sets": RANDOM})
        text, rows = self.run_config(path)
        self.assertEqual(len(rows), 2 * 2 * 5 * 2)
        self.assertEqual({r["seed"] for r in rows}, {"7", "8", "9", "10", "11"})
        # Pairs: both policies had the same task set, and so the same releases.
        for rms, edf in zip(rows[::2], rows[1::2]):
            self.assertEqual((rms["policy"], edf["policy"]), ("RMS", "EDF"))
            for column in ("tasks", "load", "seed", "released"):
                self.assertEqual(rms[column], edf[column])
            self.assertEqual(edf["missed"], "0")
        # Repeating gives the same file, whatever the number of processes.
        self.assertEqual(self.run_config(path, "again", processes=1)[0], text)

    def test_breakdown(self):
        rows = self.run_config(self.write({"measure": "breakdown", "sets": RANDOM}))[1]
        self.assertEqual(len(rows), 20)
        self.assertTrue(all(0.69 < float(r["breakdown"]) <= 1 for r in rows))

    def test_overload_and_multicore_experiments(self):
        folder = os.path.join(HERE, "experiments")
        rows = self.run_config(os.path.join(folder, "overload.json"))[1]
        done = {(r["policy"], r["task"]): r["completed"] for r in rows
                if r["set"] == "overload_permanent.taskset"}
        self.assertEqual([done["EDF", t] for t in "123"], ["12", "8", "4"])
        self.assertEqual([done["RMS", t] for t in "123"], ["15", "10", "0"])
        rows = self.run_config(os.path.join(folder, "multicore.json"))[1]
        totals = [r for r in rows if r["task"] == "all"]
        self.assertEqual(len(totals), 7 * 2)
        self.assertEqual({r["missed"] for r in totals}, {"1"})

    def test_every_configuration_is_valid(self):
        paths = glob.glob(os.path.join(HERE, "experiments", "*.json"))
        self.assertTrue(paths)
        for path in paths:
            with self.subTest(path):
                experiment.read_config(path)

    def test_bad_configurations(self):
        for config in ([], {}, {"sets": {"type": "x"}}, {"sets": RANDOM, "policy": ["RMS"]},
                       {"sets": RANDOM, "policies": ["FIFO"]}, {"sets": RANDOM, "cores": []},
                       {"sets": RANDOM, "cores": [0]}, {"sets": RANDOM, "measure": "x"},
                       {"sets": {**RANDOM, "load": 0.5}}, {"sets": {**RANDOM, "load": ["1"]}},
                       {"sets": {**RANDOM, "periods": [9, 5]}}, {"sets": {**RANDOM, "seeds": 1}},
                       {"sets": {**RANDOM, "repetitions": 0}},
                       {"sets": {k: v for k, v in RANDOM.items() if k != "seed"}},
                       {"sets": {"type": "files", "files": ["x"]}, "measure": "breakdown"}):
            with self.subTest(config), self.assertRaises(ValueError):
                experiment.read_config(self.write(config))

    def test_failed_run_leaves_no_results(self):
        path = self.write({"sets": {"type": "files", "files": ["missing.taskset"]}})
        with self.assertRaises(OSError):
            experiment.run(path, os.path.join(self.folder, "out"), 1)
        self.assertFalse(os.path.exists(os.path.join(self.folder, "out", "results.csv")))


if __name__ == "__main__":
    unittest.main()
