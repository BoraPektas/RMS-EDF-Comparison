# SPDX-License-Identifier: GPL-3.0-or-later
"""A1: Seeded random task set generator for RMS vs EDF experiments.

Produces SPEC.md-compliant .taskset files with reproducible seeds and records
all generation settings and realized utilization in header comments.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from fractions import Fraction
import json
import math
from pathlib import Path
import random
import sys
from typing import Dict, List, Optional, Sequence

from taskset import Overrun, Task, TaskSet, format_taskset, save_taskset


# Default period/load presets grounded in the papers referenced in the build list.
# Confirm and override via CLI or --config JSON if your S2 experiment register sets
# different bounds.
PRESETS: Dict[str, dict] = {
    "liu_layland": {
        "description": "Random periodic sets for utilization bound checks (Liu & Layland, 1973)",
        "n_tasks": 4,
        "target_u": 0.75,
        "period_dist": "uniform",
        "period_min": 10,
        "period_max": 100,
        "period_step": 1,
        "tick_us": 1000,
        "horizon": 1000,
    },
    "lehoczky": {
        "description": "Random periodic sets for average-case RMS breakdown utilization (Lehoczky et al., 1989)",
        "n_tasks": 10,
        "target_u": 0.88,
        "period_dist": "log_uniform",
        "period_min": 10,
        "period_max": 1000,
        "period_step": 1,
        "tick_us": 1000,
        "horizon": 10000,
    },
    "buttazzo_preemption": {
        "description": "Periodic sets for preemption count comparison (Buttazzo, 2005)",
        "n_tasks": 8,
        "target_u": 0.90,
        "period_dist": "uniform",
        "period_min": 10,
        "period_max": 200,
        "period_step": 10,
        "tick_us": 1000,
        "horizon": 2000,
    },
    "buttazzo_overload": {
        "description": "High-load periodic sets for transient overload / domino tests (Buttazzo, 2005)",
        "n_tasks": 4,
        "target_u": 0.95,
        "period_dist": "uniform",
        "period_min": 20,
        "period_max": 100,
        "period_step": 10,
        "tick_us": 1000,
        "horizon": 1000,
    },
    "brun": {
        "description": "Harmonic/discrete-period sets for preemption study (verify S2 params for Brun et al., 2015)",
        "n_tasks": 6,
        "target_u": 0.85,
        "period_dist": "discrete",
        "periods": [10, 20, 40, 50, 100, 200],
        "tick_us": 1000,
        "horizon": 1000,
    },
}


@dataclass(frozen=True)
class GeneratorConfig:
    """Configuration for generating one or more deterministic task sets."""

    n_tasks: int
    target_u: float
    seed: int
    period_dist: str = "log_uniform"
    period_min: int = 10
    period_max: int = 1000
    period_step: int = 1
    periods: Optional[Sequence[int]] = None
    tick_us: int = 1000
    horizon: int | str = 1000
    max_horizon: int = 100000
    tol: float = 0.005
    max_tries: int = 2000
    allow_c_gt_t: Optional[bool] = None
    sort_by_period: bool = True
    overruns: Sequence[Overrun] = ()
    preset: Optional[str] = None
    label: Optional[str] = None

    def __post_init__(self) -> None:
        if self.n_tasks < 1:
            raise ValueError(f"n_tasks must be >= 1, got {self.n_tasks}")
        if self.target_u <= 0:
            raise ValueError(f"target_u must be > 0, got {self.target_u}")
        if self.period_dist not in ("uniform", "log_uniform", "discrete"):
            raise ValueError(
                f"period_dist must be 'uniform', 'log_uniform', or 'discrete', got {self.period_dist!r}"
            )
        if self.period_dist == "discrete":
            if not self.periods:
                raise ValueError("periods must be non-empty when period_dist='discrete'")
            if any(p <= 0 for p in self.periods):
                raise ValueError("all discrete periods must be > 0")
        else:
            if self.period_min <= 0 or self.period_max < self.period_min:
                raise ValueError(
                    f"Invalid period range [{self.period_min}, {self.period_max}]"
                )
            if self.period_step <= 0:
                raise ValueError(f"period_step must be > 0, got {self.period_step}")
        if self.tick_us <= 0:
            raise ValueError(f"tick_us must be > 0, got {self.tick_us}")
        if self.tol < 0:
            raise ValueError(f"tol must be >= 0, got {self.tol}")
        if self.max_tries < 1:
            raise ValueError(f"max_tries must be >= 1, got {self.max_tries}")
        if self.max_horizon < 1:
            raise ValueError(f"max_horizon must be >= 1, got {self.max_horizon}")


def uunifast(n: int, target_u: float, rng: random.Random) -> List[float]:
    """Generate n unbiased utilization values summing to target_u (Bini & Buttazzo, 2005)."""
    if n < 1:
        raise ValueError("n must be >= 1")
    if target_u <= 0:
        raise ValueError("target_u must be > 0")

    utilizations: List[float] = []
    sum_u = target_u
    for i in range(1, n):
        next_sum_u = sum_u * (rng.random() ** (1.0 / (n - i)))
        utilizations.append(sum_u - next_sum_u)
        sum_u = next_sum_u
    utilizations.append(sum_u)
    return utilizations


def _sample_period(cfg: GeneratorConfig, rng: random.Random) -> int:
    if cfg.period_dist == "discrete":
        assert cfg.periods is not None
        return int(rng.choice(cfg.periods))

    if cfg.period_dist == "uniform":
        count = (cfg.period_max - cfg.period_min) // cfg.period_step
        return cfg.period_min + rng.randint(0, count) * cfg.period_step

    # log_uniform snapped to period_step and clamped to [period_min, period_max]
    log_min = math.log(cfg.period_min)
    log_max = math.log(cfg.period_max)
    raw = math.exp(rng.uniform(log_min, log_max))
    snapped = cfg.period_min + round((raw - cfg.period_min) / cfg.period_step) * cfg.period_step
    return max(cfg.period_min, min(cfg.period_max, int(snapped)))


def _quantize_wcets(
    periods: Sequence[int],
    raw_utils: Sequence[float],
    target_u: float,
    allow_c_gt_t: bool,
) -> List[int]:
    """Convert real utilizations into positive integers C_i close to target_u."""
    cs: List[int] = []
    for t, u in zip(periods, raw_utils):
        c = max(1, int(round(u * t)))
        if not allow_c_gt_t:
            c = min(c, t)
        cs.append(c)

    target_frac = Fraction(target_u).limit_denominator(10**9)
    current = sum((Fraction(c, t) for c, t in zip(cs, periods)), Fraction(0))
    best_err = abs(current - target_frac)

    # Greedy single-tick adjustment to reduce discretization error.
    max_steps = max(4 * len(periods), 20)
    for _ in range(max_steps):
        if best_err == 0:
            break
        delta_sign = 1 if current < target_frac else -1
        best_idx: Optional[int] = None
        best_new_err = best_err

        for idx, (c, t) in enumerate(zip(cs, periods)):
            new_c = c + delta_sign
            if new_c < 1:
                continue
            if not allow_c_gt_t and new_c > t:
                continue
            new_err = abs(current + Fraction(delta_sign, t) - target_frac)
            if new_err < best_new_err:
                best_new_err = new_err
                best_idx = idx

        if best_idx is None:
            break
        cs[best_idx] += delta_sign
        current += Fraction(delta_sign, periods[best_idx])
        best_err = best_new_err

    return cs


def _check_feasibility(cfg: GeneratorConfig, allow_c_gt_t: bool) -> None:
    if cfg.period_dist == "discrete":
        assert cfg.periods is not None
        min_t = min(cfg.periods)
        max_t = max(cfg.periods)
    else:
        min_t = cfg.period_min
        max_t = cfg.period_max

    min_possible_u = cfg.n_tasks / max_t
    if cfg.target_u + cfg.tol < min_possible_u:
        raise ValueError(
            f"Infeasible target_u={cfg.target_u}: with n={cfg.n_tasks} and max T={max_t}, "
            f"integer C >= 1 gives minimum possible U={min_possible_u:.4f}."
        )
    if not allow_c_gt_t and cfg.target_u - cfg.tol > cfg.n_tasks:
        raise ValueError(
            f"Infeasible target_u={cfg.target_u}: with n={cfg.n_tasks} and C <= T, "
            f"maximum possible U={cfg.n_tasks:.4f}."
        )
    _ = min_t  # retained for symmetry / future bounds


def _resolve_horizon(cfg: GeneratorConfig, periods: Sequence[int]) -> int:
    if isinstance(cfg.horizon, int):
        if cfg.horizon <= 0:
            raise ValueError(f"horizon must be > 0, got {cfg.horizon}")
        return cfg.horizon
    if cfg.horizon == "hyperperiod":
        hp = math.lcm(*periods)
        if hp > cfg.max_horizon:
            raise ValueError(
                f"Hyperperiod ({hp} ticks) exceeds max_horizon ({cfg.max_horizon}); "
                "pass an explicit --horizon or increase --max-horizon."
            )
        return hp
    raise ValueError(f"Unsupported horizon value: {cfg.horizon!r}")


def _build_comments(cfg: GeneratorConfig, actual_u: Fraction, attempt: int) -> List[str]:
    parts = [f"Generated by TestTools/taskset_generator.py (A1)"]
    if cfg.label:
        parts.append(f"label={cfg.label}")
    if cfg.preset:
        parts.append(f"preset={cfg.preset}")
    if cfg.period_dist == "discrete":
        assert cfg.periods is not None
        period_spec = f"dist=discrete periods={list(cfg.periods)}"
    else:
        period_spec = (
            f"dist={cfg.period_dist} period_min={cfg.period_min} "
            f"period_max={cfg.period_max} period_step={cfg.period_step}"
        )
    return [
        " ".join(parts),
        f"seed={cfg.seed} n_tasks={cfg.n_tasks} target_u={cfg.target_u:.6f} "
        f"actual_u={float(actual_u):.6f} tol={cfg.tol} attempt={attempt}",
        f"{period_spec} tick_us={cfg.tick_us} horizon={cfg.horizon}",
    ]


def generate_taskset(cfg: GeneratorConfig) -> TaskSet:
    """Generate a single reproducible TaskSet matching cfg.target_u within cfg.tol."""
    allow_c_gt_t = (
        cfg.allow_c_gt_t if cfg.allow_c_gt_t is not None else (cfg.target_u > 1.0)
    )
    _check_feasibility(cfg, allow_c_gt_t)

    rng = random.Random(cfg.seed)
    best_candidate: Optional[tuple[float, List[int], List[int], Fraction, int]] = None

    for attempt in range(1, cfg.max_tries + 1):
        # For single-core U <= 1 sets, reject UUniFast vectors with any u_i > 1.
        raw_utils = uunifast(cfg.n_tasks, cfg.target_u, rng)
        if not allow_c_gt_t and any(u > 1.0 for u in raw_utils):
            continue

        periods = [_sample_period(cfg, rng) for _ in range(cfg.n_tasks)]
        cs = _quantize_wcets(periods, raw_utils, cfg.target_u, allow_c_gt_t)
        actual_u = sum((Fraction(c, t) for c, t in zip(cs, periods)), Fraction(0))
        err = abs(float(actual_u) - cfg.target_u)

        if best_candidate is None or err < best_candidate[0]:
            best_candidate = (err, cs, periods, actual_u, attempt)

        if err <= cfg.tol:
            pairs = list(zip(cs, periods))
            if cfg.sort_by_period:
                pairs.sort(key=lambda item: (item[1], item[0]))
            tasks = [Task(task_id=i, c=c, period=t) for i, (c, t) in enumerate(pairs, 1)]
            horizon = _resolve_horizon(cfg, [t.period for t in tasks])
            comments = _build_comments(cfg, actual_u, attempt)
            return TaskSet(
                tick_us=cfg.tick_us,
                horizon=horizon,
                tasks=tasks,
                overruns=list(cfg.overruns),
                comments=comments,
            )

    best_info = (
        f"closest actual_u={float(best_candidate[3]):.6f} (err={best_candidate[0]:.6f})"
        if best_candidate is not None
        else "no valid UUniFast vector sampled"
    )
    raise RuntimeError(
        f"Failed to meet target_u={cfg.target_u} within tol={cfg.tol} after "
        f"{cfg.max_tries} tries ({best_info}). Try widening the period range, "
        "increasing --tol, or adjusting --n-tasks."
    )


def generate_batch(cfg: GeneratorConfig, count: int) -> List[TaskSet]:
    """Generate count task sets with deterministic seeds derived from cfg.seed."""
    if count < 1:
        raise ValueError(f"count must be >= 1, got {count}")
    results: List[TaskSet] = []
    for i in range(count):
        derived_seed = cfg.seed + i
        item_cfg = GeneratorConfig(
            n_tasks=cfg.n_tasks,
            target_u=cfg.target_u,
            seed=derived_seed,
            period_dist=cfg.period_dist,
            period_min=cfg.period_min,
            period_max=cfg.period_max,
            period_step=cfg.period_step,
            periods=cfg.periods,
            tick_us=cfg.tick_us,
            horizon=cfg.horizon,
            max_horizon=cfg.max_horizon,
            tol=cfg.tol,
            max_tries=cfg.max_tries,
            allow_c_gt_t=cfg.allow_c_gt_t,
            sort_by_period=cfg.sort_by_period,
            overruns=cfg.overruns,
            preset=cfg.preset,
            label=cfg.label,
        )
        results.append(generate_taskset(item_cfg))
    return results


def generate_dhall_liu(
    m_cores: int,
    short_period: int = 100,
    short_c: int = 1,
    long_c: int = 100,
    long_period: int = 101,
    tick_us: int = 1000,
    horizon: Optional[int] = None,
) -> TaskSet:
    """Build a Dhall & Liu (1978) global-scheduling counterexample for m cores.

    m short light tasks (C=short_c, T=short_period) plus 1 heavy task
    (C=long_c, T=long_period) have total utilization approaching 1.0 while
    causing a deadline miss under global RMS and global EDF.
    """
    if m_cores < 2:
        raise ValueError(f"m_cores must be >= 2 for Dhall & Liu, got {m_cores}")
    if short_c <= 0 or short_period <= 0 or long_c <= 0 or long_period <= 0:
        raise ValueError("All C and T values must be > 0")
    if long_c > long_period or short_c > short_period:
        raise ValueError("Each task must satisfy C <= T")

    tasks = [Task(task_id=i, c=short_c, period=short_period) for i in range(1, m_cores + 1)]
    tasks.append(Task(task_id=m_cores + 1, c=long_c, period=long_period))
    actual_u = sum((t.utilization_fraction for t in tasks), Fraction(0))
    run_horizon = horizon if horizon is not None else max(short_period, long_period)
    comments = [
        "Generated by TestTools/taskset_generator.py (A1) preset=dhall_liu",
        f"m_cores={m_cores} short=({short_c},{short_period}) long=({long_c},{long_period}) "
        f"actual_u={float(actual_u):.6f}",
        f"tick_us={tick_us} horizon={run_horizon}",
    ]
    return TaskSet(tick_us=tick_us, horizon=run_horizon, tasks=tasks, comments=comments)


def _parse_overrun_arg(spec: str) -> Overrun:
    parts = spec.split(":")
    if len(parts) != 3:
        raise argparse.ArgumentTypeError(
            f"Invalid overrun {spec!r}; expected TASK:JOB:EXTRA"
        )
    try:
        return Overrun(task_id=int(parts[0]), job=int(parts[1]), extra=int(parts[2]))
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Invalid overrun {spec!r}: {exc}") from exc


def _parse_horizon_arg(value: str) -> int | str:
    if value == "hyperperiod":
        return "hyperperiod"
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"Invalid horizon {value!r}; expected positive integer or 'hyperperiod'"
        ) from exc
    if parsed <= 0:
        raise argparse.ArgumentTypeError("horizon must be > 0")
    return parsed


def _build_config_from_args(args: argparse.Namespace) -> GeneratorConfig:
    data: dict = {}
    if args.preset:
        data.update(PRESETS[args.preset])
        data.pop("description", None)
    if args.config:
        cfg_file = json.loads(Path(args.config).read_text(encoding="utf-8"))
        data.update(cfg_file)

    overrides = {
        "n_tasks": args.n_tasks,
        "target_u": args.target_u,
        "seed": args.seed,
        "period_dist": args.period_dist,
        "period_min": args.period_min,
        "period_max": args.period_max,
        "period_step": args.period_step,
        "tick_us": args.tick_us,
        "horizon": args.horizon,
        "max_horizon": args.max_horizon,
        "tol": args.tol,
        "max_tries": args.max_tries,
        "label": args.label,
    }
    for key, val in overrides.items():
        if val is not None:
            data[key] = val

    if args.periods is not None:
        data["periods"] = [int(x.strip()) for x in args.periods.split(",") if x.strip()]
    if args.overrun:
        data["overruns"] = args.overrun
    if args.allow_c_gt_t:
        data["allow_c_gt_t"] = True
    if args.no_sort:
        data["sort_by_period"] = False
    if args.preset:
        data["preset"] = args.preset

    missing = [k for k in ("n_tasks", "target_u", "seed") if k not in data]
    if missing:
        raise ValueError(f"Missing required parameters: {', '.join(missing)}")

    return GeneratorConfig(**data)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="A1: Seeded periodic task set generator (.taskset format per SPEC.md)."
    )
    parser.add_argument(
        "--preset",
        choices=sorted(PRESETS.keys()),
        help="Load default paper parameters (override any field via flags).",
    )
    parser.add_argument(
        "--list-presets",
        action="store_true",
        help="Print available parameter presets and exit.",
    )
    parser.add_argument(
        "--config",
        help="Path to a JSON config file with generator parameters.",
    )
    parser.add_argument("--n-tasks", type=int, help="Number of tasks.")
    parser.add_argument("--target-u", type=float, help="Target total utilization U.")
    parser.add_argument("--seed", type=int, help="Random seed for reproducibility.")
    parser.add_argument(
        "--period-dist",
        choices=("uniform", "log_uniform", "discrete"),
        help="Period sampling distribution.",
    )
    parser.add_argument("--period-min", type=int, help="Minimum period in ticks.")
    parser.add_argument("--period-max", type=int, help="Maximum period in ticks.")
    parser.add_argument("--period-step", type=int, help="Period granularity in ticks.")
    parser.add_argument(
        "--periods",
        help="Comma-separated discrete periods (for --period-dist discrete).",
    )
    parser.add_argument("--tick-us", type=int, help="Length of one tick in microseconds.")
    parser.add_argument(
        "--horizon",
        type=_parse_horizon_arg,
        help="Simulation horizon in ticks, or 'hyperperiod'.",
    )
    parser.add_argument(
        "--max-horizon",
        type=int,
        help="Safety cap when --horizon hyperperiod is used.",
    )
    parser.add_argument(
        "--tol",
        type=float,
        help="Allowed |actual_u - target_u| tolerance.",
    )
    parser.add_argument(
        "--max-tries",
        type=int,
        help="Maximum regeneration attempts to match target_u.",
    )
    parser.add_argument(
        "--allow-c-gt-t",
        action="store_true",
        help="Allow C > T even when target_u <= 1.0.",
    )
    parser.add_argument(
        "--no-sort",
        action="store_true",
        help="Keep sampled task order instead of sorting by period.",
    )
    parser.add_argument(
        "--overrun",
        action="append",
        type=_parse_overrun_arg,
        help="Optional overrun directive TASK:JOB:EXTRA (repeatable).",
    )
    parser.add_argument("--label", help="Optional label stored in header comments.")
    parser.add_argument(
        "--count",
        type=int,
        default=1,
        help="Number of task sets to generate (seeds increment from --seed).",
    )
    parser.add_argument(
        "--output",
        "-o",
        help="Output .taskset path (single) or output prefix/directory (when --count > 1).",
    )
    parser.add_argument(
        "--dhall-liu",
        type=int,
        metavar="M_CORES",
        help="Generate a Dhall & Liu (1978) counterexample for M_CORES processors.",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list_presets:
        for name, spec in sorted(PRESETS.items()):
            print(f"{name}: {spec['description']}")
            params = {k: v for k, v in spec.items() if k != "description"}
            print(f"  {json.dumps(params)}")
        return 0

    if args.dhall_liu is not None:
        ts = generate_dhall_liu(
            m_cores=args.dhall_liu,
            tick_us=args.tick_us or 1000,
            horizon=args.horizon if isinstance(args.horizon, int) else None,
        )
        if args.output:
            save_taskset(ts, args.output)
        else:
            sys.stdout.write(format_taskset(ts))
        return 0

    try:
        cfg = _build_config_from_args(args)
    except ValueError as exc:
        parser.error(str(exc))

    if args.count < 1:
        parser.error("--count must be >= 1")

    if args.count == 1:
        ts = generate_taskset(cfg)
        if args.output:
            save_taskset(ts, args.output)
        else:
            sys.stdout.write(format_taskset(ts))
        return 0

    if not args.output:
        parser.error("--output is required when --count > 1")

    out_target = Path(args.output)
    tasksets = generate_batch(cfg, args.count)
    if out_target.suffix == ".taskset":
        stem_path = out_target.with_suffix("")
    else:
        stem_path = out_target / "taskset" if out_target.is_dir() or str(args.output).endswith(("/", "\\")) else out_target

    for i, ts in enumerate(tasksets, start=1):
        save_taskset(ts, f"{stem_path}_{i:04d}.taskset")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
