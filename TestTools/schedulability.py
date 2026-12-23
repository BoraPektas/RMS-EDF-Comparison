# SPDX-License-Identifier: GPL-3.0-or-later
"""A3: Analytical schedulability tests for RMS and EDF (implicit deadlines, D == T).

Implements:
- Liu & Layland (1973) sufficient utilization bound test for RMS
- Exact Response Time Analysis (RTA; Joseph & Pandya, 1986; Audsley et al., 1993)
- EDF exact necessary & sufficient utilization test (U <= 1)
- Exact search for the highest utilization RMS can schedule (Lehoczky et al., 1989)
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from fractions import Fraction
import json
import math
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from taskset import Task, load_taskset


def _ceil_fraction(value: Fraction) -> int:
    """Exact integer ceiling of a non-negative Fraction."""
    return -(-value.numerator // value.denominator)


def liu_layland_bound(n: int) -> float:
    """Return n * (2^(1/n) - 1) for n >= 1."""
    if n < 1:
        raise ValueError(f"n must be >= 1, got {n}")
    if n == 1:
        return 1.0
    return n * (2.0 ** (1.0 / n) - 1.0)


def rms_priority_order(tasks: Sequence[Task]) -> List[Task]:
    """Order tasks from highest to lowest RMS priority per SPEC.md rule 1.

    Shorter period has higher priority; equal periods break ties by lowest task ID.
    """
    return sorted(tasks, key=lambda t: (t.period, t.task_id))


def exact_utilization(tasks: Sequence[Task]) -> Fraction:
    """Exact total utilization sum(C_i / T_i)."""
    if not tasks:
        raise ValueError("tasks must not be empty")
    return sum((t.utilization_fraction for t in tasks), Fraction(0))


def is_harmonic(tasks: Sequence[Task]) -> bool:
    """Return True if every period divides every larger period (exact chain)."""
    if not tasks:
        raise ValueError("tasks must not be empty")
    ordered = sorted({t.period for t in tasks})
    return all(ordered[i + 1] % ordered[i] == 0 for i in range(len(ordered) - 1))


@dataclass(frozen=True)
class UtilizationTestResult:
    policy: str
    n_tasks: int
    utilization: float
    utilization_exact: str
    bound: float
    schedulable: bool


@dataclass(frozen=True)
class TaskResponseResult:
    task_id: int
    c: int
    period: int
    priority_rank: int
    response_time: Optional[int]
    deadline: int
    schedulable: bool
    iterations: int


@dataclass(frozen=True)
class RTAResult:
    schedulable: bool
    tasks: List[TaskResponseResult]

    @property
    def response_times_by_id(self) -> List[Optional[int]]:
        ordered = sorted(self.tasks, key=lambda r: r.task_id)
        return [r.response_time for r in ordered]


@dataclass(frozen=True)
class MaxRmsLoadResult:
    mode: str
    method: str
    base_utilization: float
    max_scale: float
    max_utilization: float
    max_utilization_exact: str
    limiting_task_id: Optional[int]
    scaled_c_values: Optional[List[int]] = None


def liu_layland_test(tasks: Sequence[Task]) -> UtilizationTestResult:
    """Run the Liu & Layland (1973) sufficient utilization bound test for RMS."""
    u_frac = exact_utilization(tasks)
    u = float(u_frac)
    bound = liu_layland_bound(len(tasks))
    return UtilizationTestResult(
        policy="RMS (Liu & Layland)",
        n_tasks=len(tasks),
        utilization=u,
        utilization_exact=f"{u_frac.numerator}/{u_frac.denominator}",
        bound=bound,
        schedulable=(u <= bound + 1e-12),
    )


def edf_test(tasks: Sequence[Task]) -> UtilizationTestResult:
    """Run the exact EDF utilization test (U <= 1 for D == T, independent tasks)."""
    u_frac = exact_utilization(tasks)
    return UtilizationTestResult(
        policy="EDF",
        n_tasks=len(tasks),
        utilization=float(u_frac),
        utilization_exact=f"{u_frac.numerator}/{u_frac.denominator}",
        bound=1.0,
        schedulable=(u_frac <= 1),
    )


def response_time_analysis(tasks: Sequence[Task]) -> RTAResult:
    """Exact iterative Response Time Analysis (RTA) for RMS (integer ticks).

    For each task i in priority order:
        R_i^(k+1) = C_i + sum_{j in hp(i)} ceil(R_i^(k) / T_j) * C_j
    Uses exact integer ceiling arithmetic so there is no floating-point drift.
    """
    if not tasks:
        raise ValueError("tasks must not be empty")

    ordered = rms_priority_order(tasks)
    results_by_id: Dict[int, TaskResponseResult] = {}
    all_schedulable = True

    for rank, task in enumerate(ordered, start=1):
        hp = ordered[: rank - 1]
        deadline = task.period
        r = task.c
        iterations = 0

        if r > deadline:
            results_by_id[task.task_id] = TaskResponseResult(
                task_id=task.task_id,
                c=task.c,
                period=task.period,
                priority_rank=rank,
                response_time=r,
                deadline=deadline,
                schedulable=False,
                iterations=1,
            )
            all_schedulable = False
            continue

        while True:
            iterations += 1
            interference = 0
            for higher in hp:
                interference += ((r + higher.period - 1) // higher.period) * higher.c
            r_next = task.c + interference

            if r_next > deadline:
                results_by_id[task.task_id] = TaskResponseResult(
                    task_id=task.task_id,
                    c=task.c,
                    period=task.period,
                    priority_rank=rank,
                    response_time=r_next,
                    deadline=deadline,
                    schedulable=False,
                    iterations=iterations,
                )
                all_schedulable = False
                break

            if r_next == r:
                results_by_id[task.task_id] = TaskResponseResult(
                    task_id=task.task_id,
                    c=task.c,
                    period=task.period,
                    priority_rank=rank,
                    response_time=r_next,
                    deadline=deadline,
                    schedulable=True,
                    iterations=iterations,
                )
                break

            r = r_next

    ordered_results = [results_by_id[t.task_id] for t in sorted(tasks, key=lambda t: t.task_id)]
    return RTAResult(schedulable=all_schedulable, tasks=ordered_results)


def _rta_scaled_schedulable(ordered: Sequence[Task], alpha: Fraction) -> bool:
    """Exact Fraction-based RTA check for C_i' = alpha * C_i."""
    for idx, task in enumerate(ordered):
        hp = ordered[:idx]
        deadline = Fraction(task.period)
        c_i = alpha * task.c
        r = c_i
        if r > deadline:
            return False
        while True:
            interference = Fraction(0)
            for higher in hp:
                interference += _ceil_fraction(r / higher.period) * (alpha * higher.c)
            r_next = c_i + interference
            if r_next > deadline:
                return False
            if r_next == r:
                break
            r = r_next
    return True


def _scheduling_points_count(ordered: Sequence[Task]) -> int:
    total = 0
    for idx, task in enumerate(ordered):
        d = task.period
        total += 1  # endpoint D_i
        for j in range(idx + 1):
            total += d // ordered[j].period
    return total


def max_rms_schedulable_load(
    tasks: Sequence[Task],
    mode: str = "continuous",
    tol: float = 1e-9,
    max_exact_points: int = 50000,
) -> MaxRmsLoadResult:
    """Find the highest utilization RMS can schedule by scaling all C_i uniformly.

    Parameters
    ----------
    tasks:
        Input periodic tasks (implicit deadlines, D == T).
    mode:
        - "continuous": exact theoretical RMS breakdown utilization (Lehoczky et al.,
          1989). Uses the exact scheduling-point formula when the total number of
          scheduling points is <= max_exact_points, otherwise exact-Fraction binary
          search to tolerance tol.
        - "integer": largest integer scaling factor (or per-task rounded C_i' =
          floor(alpha * C_i) >= 1) that remains RMS-schedulable under integer RTA.
    tol:
        Tolerance used only when falling back to binary search.
    max_exact_points:
        Safety threshold for enumerating scheduling points directly.
    """
    if not tasks:
        raise ValueError("tasks must not be empty")
    if mode not in ("continuous", "integer"):
        raise ValueError(f"mode must be 'continuous' or 'integer', got {mode!r}")

    ordered = rms_priority_order(tasks)
    base_u = exact_utilization(ordered)

    if mode == "continuous":
        if _scheduling_points_count(ordered) <= max_exact_points:
            # Exact Lehoczky, Sha & Ding (1989) scheduling-point characterization:
            # task i is schedulable with scaled C' = alpha * C iff
            #   alpha <= max_{t in S_i} (t / sum_{j in hp(i) U {i}} ceil(t/T_j) * C_j)
            best_alpha: Optional[Fraction] = None
            limiting_task_id: Optional[int] = None

            for idx, task in enumerate(ordered):
                d = task.period
                points = {d}
                for j in range(idx + 1):
                    tj = ordered[j].period
                    for k in range(1, d // tj + 1):
                        points.add(k * tj)

                task_best: Optional[Fraction] = None
                for t in points:
                    unit_demand = 0
                    for j in range(idx + 1):
                        higher = ordered[j]
                        unit_demand += ((t + higher.period - 1) // higher.period) * higher.c
                    candidate = Fraction(t, unit_demand)
                    if task_best is None or candidate > task_best:
                        task_best = candidate

                assert task_best is not None
                if best_alpha is None or task_best < best_alpha:
                    best_alpha = task_best
                    limiting_task_id = task.task_id

            assert best_alpha is not None
            max_u = best_alpha * base_u
            return MaxRmsLoadResult(
                mode="continuous",
                method="scheduling_points_exact",
                base_utilization=float(base_u),
                max_scale=float(best_alpha),
                max_utilization=float(max_u),
                max_utilization_exact=f"{max_u.numerator}/{max_u.denominator}",
                limiting_task_id=limiting_task_id,
            )

        # Fallback: quantized binary search with exact Fraction RTA verification.
        denom = max(1, int(math.ceil(1.0 / max(tol, 1e-12))))
        lo = 0
        hi = int((Fraction(1) / base_u) * denom) + 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            alpha = Fraction(mid, denom)
            if _rta_scaled_schedulable(ordered, alpha):
                lo = mid
            else:
                hi = mid - 1
        best_alpha = Fraction(lo, denom)
        max_u = best_alpha * base_u
        return MaxRmsLoadResult(
            mode="continuous",
            method="binary_search_exact_rta",
            base_utilization=float(base_u),
            max_scale=float(best_alpha),
            max_utilization=float(max_u),
            max_utilization_exact=f"{max_u.numerator}/{max_u.denominator}",
            limiting_task_id=None,
        )

    # Integer mode: binary search alpha over a fine grid where C_i' = max(1, floor(alpha * C_i)).
    cont = max_rms_schedulable_load(tasks, mode="continuous", tol=tol, max_exact_points=max_exact_points)
    lo_f = 0.0
    hi_f = max(cont.max_scale * 1.1, 1.0)

    def build_scaled(alpha: float) -> List[Task]:
        return [
            Task(task_id=t.task_id, c=max(1, int(math.floor(alpha * t.c))), period=t.period)
            for t in sorted(tasks, key=lambda item: item.task_id)
        ]

    min_scaled = [Task(task_id=t.task_id, c=1, period=t.period) for t in sorted(tasks, key=lambda item: item.task_id)]
    if not response_time_analysis(min_scaled).schedulable:
        return MaxRmsLoadResult(
            mode="integer",
            method="integer_binary_search",
            base_utilization=float(base_u),
            max_scale=0.0,
            max_utilization=0.0,
            max_utilization_exact="0/1",
            limiting_task_id=None,
            scaled_c_values=[1 for _ in tasks],
        )

    best_tasks = min_scaled
    best_u = exact_utilization(best_tasks)
    best_alpha_f = 0.0
    for _ in range(60):
        mid = (lo_f + hi_f) / 2.0
        candidate_tasks = build_scaled(mid)
        if response_time_analysis(candidate_tasks).schedulable:
            lo_f = mid
            cand_u = exact_utilization(candidate_tasks)
            if cand_u >= best_u:
                best_u = cand_u
                best_tasks = candidate_tasks
                best_alpha_f = mid
        else:
            hi_f = mid

    return MaxRmsLoadResult(
        mode="integer",
        method="integer_binary_search",
        base_utilization=float(base_u),
        max_scale=best_alpha_f,
        max_utilization=float(best_u),
        max_utilization_exact=f"{best_u.numerator}/{best_u.denominator}",
        limiting_task_id=None,
        scaled_c_values=[t.c for t in best_tasks],
    )


def analyze_taskset(
    tasks: Sequence[Task],
    include_max_rms: bool = True,
    max_rms_mode: str = "continuous",
) -> dict:
    """Run all A3 analyses on a task list and return a JSON-serializable dict."""
    ll = liu_layland_test(tasks)
    rta = response_time_analysis(tasks)
    edf = edf_test(tasks)
    result = {
        "n_tasks": len(tasks),
        "harmonic": is_harmonic(tasks),
        "utilization": float(exact_utilization(tasks)),
        "liu_layland": asdict(ll),
        "rta": {
            "schedulable": rta.schedulable,
            "response_times": rta.response_times_by_id,
            "tasks": [asdict(t) for t in rta.tasks],
        },
        "edf": asdict(edf),
    }
    if include_max_rms:
        result["max_rms_load"] = asdict(max_rms_schedulable_load(tasks, mode=max_rms_mode))
    return result


def _format_report(analysis: dict) -> str:
    ll = analysis["liu_layland"]
    rta = analysis["rta"]
    edf = analysis["edf"]
    lines = [
        f"Tasks: {analysis['n_tasks']} | Total U: {analysis['utilization']:.6f} "
        f"({ll['utilization_exact']}) | Harmonic: {analysis['harmonic']}",
        f"Liu & Layland (RMS): {'PASS' if ll['schedulable'] else 'INCONCLUSIVE'} "
        f"(bound = {ll['bound']:.6f})",
        f"RTA (RMS exact):     {'SCHEDULABLE' if rta['schedulable'] else 'UNSCHEDULABLE'}",
        f"EDF (U <= 1):        {'SCHEDULABLE' if edf['schedulable'] else 'UNSCHEDULABLE'}",
        "",
        "Task  C      T      Prio  R      D      Status         Iter",
        "----  -----  -----  ----  -----  -----  -------------  ----",
    ]
    for row in rta["tasks"]:
        status = "OK" if row["schedulable"] else "MISS"
        lines.append(
            f"{row['task_id']:<4}  {row['c']:<5}  {row['period']:<5}  "
            f"{row['priority_rank']:<4}  {row['response_time']:<5}  "
            f"{row['deadline']:<5}  {status:<13}  {row['iterations']}"
        )
    if "max_rms_load" in analysis:
        mr = analysis["max_rms_load"]
        lines.append("")
        lines.append(
            f"Max RMS schedulable load ({mr['mode']}, {mr['method']}): "
            f"U* = {mr['max_utilization']:.6f} ({mr['max_utilization_exact']}), "
            f"scale = {mr['max_scale']:.6f}"
        )
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="A3: Analytical RMS and EDF schedulability tests."
    )
    parser.add_argument("taskset", help="Path to a .taskset file.")
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    parser.add_argument(
        "--no-max-rms",
        action="store_true",
        help="Skip the max RMS schedulable load search.",
    )
    parser.add_argument(
        "--max-rms-mode",
        choices=("continuous", "integer"),
        default="continuous",
        help="Scaling mode for max RMS schedulable load search.",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    ts = load_taskset(Path(args.taskset))
    analysis = analyze_taskset(
        ts.tasks,
        include_max_rms=not args.no_max_rms,
        max_rms_mode=args.max_rms_mode,
    )
    if args.json:
        print(json.dumps(analysis, indent=2))
    else:
        print(_format_report(analysis), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
