# SPDX-License-Identifier: GPL-3.0-or-later
"""Unit and CLI tests for A1 (taskset generator) and A3 (schedulability tests)."""

from __future__ import annotations

from fractions import Fraction
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TEST_TOOLS_DIR = Path(__file__).resolve().parent.parent
if str(TEST_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TEST_TOOLS_DIR))

from schedulability import (
    analyze_taskset,
    edf_test,
    is_harmonic,
    liu_layland_bound,
    liu_layland_test,
    max_rms_schedulable_load,
    response_time_analysis,
)
from taskset import (
    Overrun,
    Task,
    TaskSet,
    format_taskset,
    load_taskset,
    make_sequential_tasks,
    parse_taskset_text,
)
from taskset_generator import (
    GeneratorConfig,
    PRESETS,
    generate_batch,
    generate_dhall_liu,
    generate_taskset,
)


class TestTaskSetFormat(unittest.TestCase):
    def test_load_repo_example(self) -> None:
        ts = load_taskset(TEST_TOOLS_DIR / "example.taskset")
        self.assertEqual(ts.tick_us, 1000)
        self.assertEqual(ts.horizon, 350)
        self.assertEqual([(t.task_id, t.c, t.period) for t in ts.tasks], [(1, 20, 50), (2, 40, 70)])
        self.assertEqual(ts.utilization_fraction, Fraction(34, 35))
        self.assertEqual(ts.hyperperiod, 350)

    def test_round_trip_with_overrun_and_comments(self) -> None:
        ts = TaskSet(
            tick_us=500,
            horizon=200,
            tasks=make_sequential_tasks([(5, 20), (10, 50)]),
            overruns=[Overrun(task_id=1, job=2, extra=4)],
            comments=["seed=42 test case"],
        )
        reparsed = parse_taskset_text(format_taskset(ts))
        self.assertEqual(reparsed, ts)

    def test_rejects_non_sequential_ids(self) -> None:
        text = "tick_us 1000\nhorizon 100\ntask 2 5 20\n"
        with self.assertRaises(ValueError):
            parse_taskset_text(text)

    def test_rejects_unknown_overrun_task(self) -> None:
        text = "tick_us 1000\nhorizon 100\ntask 1 5 20\noverrun 2 1 3\n"
        with self.assertRaises(ValueError):
            parse_taskset_text(text)


class TestA1Generator(unittest.TestCase):
    def test_same_seed_gives_identical_file(self) -> None:
        cfg = GeneratorConfig(
            n_tasks=6,
            target_u=0.80,
            seed=12345,
            period_dist="log_uniform",
            period_min=10,
            period_max=500,
            horizon=1000,
        )
        ts1 = generate_taskset(cfg)
        ts2 = generate_taskset(cfg)
        self.assertEqual(format_taskset(ts1), format_taskset(ts2))
        self.assertTrue(any("seed=12345" in c for c in ts1.comments))

    def test_different_seeds_differ(self) -> None:
        cfg1 = GeneratorConfig(n_tasks=6, target_u=0.80, seed=1, period_min=10, period_max=500)
        cfg2 = GeneratorConfig(n_tasks=6, target_u=0.80, seed=2, period_min=10, period_max=500)
        self.assertNotEqual(format_taskset(generate_taskset(cfg1)), format_taskset(generate_taskset(cfg2)))

    def test_target_utilization_across_distributions_and_loads(self) -> None:
        cases = [
            ("uniform", {"period_min": 20, "period_max": 200, "period_step": 10}, 0.50, 4),
            ("uniform", {"period_min": 20, "period_max": 200, "period_step": 1}, 0.90, 6),
            ("log_uniform", {"period_min": 10, "period_max": 1000}, 0.70, 5),
            ("log_uniform", {"period_min": 10, "period_max": 1000}, 0.95, 8),
            ("discrete", {"periods": [10, 20, 40, 50, 100, 200]}, 0.85, 6),
            ("uniform", {"period_min": 20, "period_max": 100}, 1.20, 4),
        ]
        for dist, extra, target_u, n in cases:
            with self.subTest(dist=dist, target_u=target_u, n=n):
                cfg = GeneratorConfig(
                    n_tasks=n,
                    target_u=target_u,
                    seed=99,
                    period_dist=dist,
                    tol=0.005,
                    **extra,
                )
                ts = generate_taskset(cfg)
                self.assertEqual(len(ts.tasks), n)
                self.assertEqual([t.task_id for t in ts.tasks], list(range(1, n + 1)))
                self.assertAlmostEqual(ts.utilization, target_u, delta=0.005)
                for task in ts.tasks:
                    self.assertGreaterEqual(task.c, 1)
                    if target_u <= 1.0:
                        self.assertLessEqual(task.c, task.period)
                # Ensure output round-trips through SPEC.md parser cleanly.
                self.assertEqual(parse_taskset_text(format_taskset(ts)).tasks, ts.tasks)

    def test_all_presets_generate_valid_tasksets(self) -> None:
        for name, spec in PRESETS.items():
            with self.subTest(preset=name):
                params = {k: v for k, v in spec.items() if k != "description"}
                cfg = GeneratorConfig(seed=7, preset=name, **params)
                ts = generate_taskset(cfg)
                self.assertAlmostEqual(ts.utilization, params["target_u"], delta=cfg.tol)
                self.assertTrue(any(f"preset={name}" in c for c in ts.comments))

    def test_hyperperiod_horizon_and_batch(self) -> None:
        cfg = GeneratorConfig(
            n_tasks=3,
            target_u=0.75,
            seed=10,
            period_dist="discrete",
            periods=[10, 20, 50],
            horizon="hyperperiod",
        )
        batch = generate_batch(cfg, count=3)
        self.assertEqual(len(batch), 3)
        for ts in batch:
            self.assertEqual(ts.horizon, ts.hyperperiod)

    def test_dhall_liu_construction(self) -> None:
        ts = generate_dhall_liu(m_cores=4, short_period=100, short_c=1, long_c=100, long_period=101)
        self.assertEqual(len(ts.tasks), 5)
        self.assertGreater(ts.utilization, 1.0)
        self.assertLess(ts.utilization, 1.05)

    def test_generator_cli_reproducibility(self) -> None:
        script = TEST_TOOLS_DIR / "taskset_generator.py"
        with tempfile.TemporaryDirectory() as tmp:
            out1 = Path(tmp) / "a.taskset"
            out2 = Path(tmp) / "b.taskset"
            cmd = [sys.executable, str(script), "--preset", "liu_layland", "--seed", "42"]
            subprocess.run(cmd + ["-o", str(out1)], check=True)
            subprocess.run(cmd + ["-o", str(out2)], check=True)
            self.assertEqual(out1.read_text(encoding="utf-8"), out2.read_text(encoding="utf-8"))


class TestA3Schedulability(unittest.TestCase):
    def test_liu_layland_bounds(self) -> None:
        self.assertAlmostEqual(liu_layland_bound(1), 1.0, places=6)
        self.assertAlmostEqual(liu_layland_bound(2), 0.828427, places=5)
        self.assertAlmostEqual(liu_layland_bound(3), 0.779763, places=5)
        self.assertAlmostEqual(liu_layland_bound(4), 0.756828, places=5)
        self.assertAlmostEqual(liu_layland_bound(10000), 0.693171, places=4)

    def test_robot_example_exact_response_times(self) -> None:
        # First paper Section 3.3.1 assembly robot example:
        # tau1(20,50), tau2(21,70), tau3(10,200), tau4(12,240), U = 0.80
        tasks = make_sequential_tasks([(20, 50), (21, 70), (10, 200), (12, 240)])
        ll = liu_layland_test(tasks)
        rta = response_time_analysis(tasks)
        edf = edf_test(tasks)

        self.assertAlmostEqual(ll.utilization, 0.80, places=9)
        self.assertFalse(ll.schedulable)
        self.assertTrue(rta.schedulable)
        self.assertEqual(rta.response_times_by_id, [20, 41, 92, 124])
        self.assertTrue(edf.schedulable)

    def test_shared_example_rms_misses_edf_passes(self) -> None:
        ts = load_taskset(TEST_TOOLS_DIR / "example.taskset")
        ll = liu_layland_test(ts.tasks)
        rta = response_time_analysis(ts.tasks)
        edf = edf_test(ts.tasks)

        self.assertFalse(ll.schedulable)
        self.assertFalse(rta.schedulable)
        self.assertEqual(rta.response_times_by_id, [20, 80])
        self.assertTrue(edf.schedulable)

    def test_max_rms_schedulable_load_exact_values(self) -> None:
        # (20,50), (40,70): exact breakdown scale = 7/8, U* = (7/8)*(34/35) = 17/20 = 0.85
        ts = load_taskset(TEST_TOOLS_DIR / "example.taskset")
        mr = max_rms_schedulable_load(ts.tasks, mode="continuous")
        self.assertEqual(mr.method, "scheduling_points_exact")
        self.assertEqual(mr.max_utilization_exact, "17/20")
        self.assertAlmostEqual(mr.max_utilization, 0.85, places=12)
        self.assertEqual(mr.limiting_task_id, 2)

        # Harmonic task set reaches 100% under RMS.
        harmonic = make_sequential_tasks([(1, 10), (2, 20), (4, 40)])
        self.assertTrue(is_harmonic(harmonic))
        mr_h = max_rms_schedulable_load(harmonic, mode="continuous")
        self.assertEqual(mr_h.max_utilization_exact, "1/1")

    def test_max_rms_integer_mode_is_schedulable(self) -> None:
        tasks = make_sequential_tasks([(20, 50), (40, 70)])
        mr = max_rms_schedulable_load(tasks, mode="integer")
        self.assertIsNotNone(mr.scaled_c_values)
        scaled = [
            Task(task_id=t.task_id, c=c, period=t.period)
            for t, c in zip(tasks, mr.scaled_c_values or [])
        ]
        self.assertTrue(response_time_analysis(scaled).schedulable)
        self.assertLessEqual(mr.max_utilization, 0.85 + 1e-12)

    def test_equal_period_tie_breaking_follows_spec(self) -> None:
        # Equal periods: lowest task ID has higher priority (SPEC.md rule 1).
        tasks = make_sequential_tasks([(2, 5), (2, 5)])
        rta = response_time_analysis(tasks)
        self.assertTrue(rta.schedulable)
        self.assertEqual(rta.response_times_by_id, [2, 4])

    def test_edf_exact_boundary_one(self) -> None:
        tasks = make_sequential_tasks([(5, 10), (10, 20)])
        self.assertTrue(edf_test(tasks).schedulable)
        over = make_sequential_tasks([(5, 10), (11, 20)])
        self.assertFalse(edf_test(over).schedulable)

    def test_analyze_taskset_json_cli(self) -> None:
        script = TEST_TOOLS_DIR / "schedulability.py"
        proc = subprocess.run(
            [sys.executable, str(script), str(TEST_TOOLS_DIR / "example.taskset"), "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(proc.stdout)
        self.assertFalse(data["rta"]["schedulable"])
        self.assertTrue(data["edf"]["schedulable"])
        self.assertEqual(data["rta"]["response_times"], [20, 80])
        self.assertEqual(data["max_rms_load"]["max_utilization_exact"], "17/20")


if __name__ == "__main__":
    unittest.main()
