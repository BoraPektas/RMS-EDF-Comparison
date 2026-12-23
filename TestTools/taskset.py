# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared parser and writer for the project's .taskset format (see SPEC.md)."""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
import math
from pathlib import Path
from typing import Iterable, List, Optional, Sequence


@dataclass(frozen=True)
class Task:
    """Periodic task with implicit deadline (D == T) in integer ticks."""

    task_id: int
    c: int
    period: int

    def __post_init__(self) -> None:
        if self.task_id < 1:
            raise ValueError(f"task_id must be >= 1, got {self.task_id}")
        if self.c <= 0:
            raise ValueError(f"Task {self.task_id}: C must be > 0, got {self.c}")
        if self.period <= 0:
            raise ValueError(f"Task {self.task_id}: T must be > 0, got {self.period}")

    @property
    def utilization_fraction(self) -> Fraction:
        return Fraction(self.c, self.period)

    @property
    def utilization(self) -> float:
        return self.c / self.period


@dataclass(frozen=True)
class Overrun:
    """Optional overrun directive: job runs for C + extra ticks."""

    task_id: int
    job: int
    extra: int

    def __post_init__(self) -> None:
        if self.task_id < 1:
            raise ValueError(f"overrun task_id must be >= 1, got {self.task_id}")
        if self.job < 1:
            raise ValueError(f"overrun job must be >= 1, got {self.job}")
        if self.extra < 0:
            raise ValueError(f"overrun extra must be >= 0, got {self.extra}")


@dataclass
class TaskSet:
    """Complete contents of a .taskset file."""

    tick_us: int
    horizon: int
    tasks: List[Task]
    overruns: List[Overrun] = field(default_factory=list)
    comments: List[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.tick_us <= 0:
            raise ValueError(f"tick_us must be > 0, got {self.tick_us}")
        if self.horizon <= 0:
            raise ValueError(f"horizon must be > 0, got {self.horizon}")
        if not self.tasks:
            raise ValueError("TaskSet must contain at least one task")

        expected_ids = list(range(1, len(self.tasks) + 1))
        actual_ids = [t.task_id for t in self.tasks]
        if actual_ids != expected_ids:
            raise ValueError(
                f"Task IDs must be sequential 1..{len(self.tasks)}, got {actual_ids}"
            )

        max_id = len(self.tasks)
        for ov in self.overruns:
            if ov.task_id > max_id:
                raise ValueError(
                    f"Overrun references unknown task {ov.task_id} (max {max_id})"
                )

    @property
    def utilization_fraction(self) -> Fraction:
        return sum((t.utilization_fraction for t in self.tasks), Fraction(0))

    @property
    def utilization(self) -> float:
        return float(self.utilization_fraction)

    @property
    def hyperperiod(self) -> int:
        return math.lcm(*(t.period for t in self.tasks))


def _parse_int(token: str, field_name: str, line_no: int) -> int:
    try:
        return int(token)
    except ValueError as exc:
        raise ValueError(
            f"Line {line_no}: invalid integer for {field_name}: {token!r}"
        ) from exc


def parse_taskset_text(text: str) -> TaskSet:
    """Parse .taskset text according to SPEC.md."""
    tick_us: Optional[int] = None
    horizon: Optional[int] = None
    tasks: List[Task] = []
    overruns: List[Overrun] = []
    comments: List[str] = []

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            comments.append(stripped[1:].lstrip())
            continue

        # Strip inline comments if any appear after directives.
        if "#" in stripped:
            stripped = stripped.split("#", 1)[0].strip()
            if not stripped:
                continue

        parts = stripped.split()
        keyword = parts[0]

        if keyword == "tick_us":
            if len(parts) != 2:
                raise ValueError(f"Line {line_no}: expected 'tick_us <n>'")
            if tick_us is not None:
                raise ValueError(f"Line {line_no}: duplicate 'tick_us'")
            tick_us = _parse_int(parts[1], "tick_us", line_no)
        elif keyword == "horizon":
            if len(parts) != 2:
                raise ValueError(f"Line {line_no}: expected 'horizon <ticks>'")
            if horizon is not None:
                raise ValueError(f"Line {line_no}: duplicate 'horizon'")
            horizon = _parse_int(parts[1], "horizon", line_no)
        elif keyword == "task":
            if len(parts) != 4:
                raise ValueError(f"Line {line_no}: expected 'task <id> <C> <T>'")
            task_id = _parse_int(parts[1], "task id", line_no)
            c = _parse_int(parts[2], "C", line_no)
            period = _parse_int(parts[3], "T", line_no)
            tasks.append(Task(task_id=task_id, c=c, period=period))
        elif keyword == "overrun":
            if len(parts) != 4:
                raise ValueError(
                    f"Line {line_no}: expected 'overrun <task> <job> <extra>'"
                )
            task_id = _parse_int(parts[1], "overrun task", line_no)
            job = _parse_int(parts[2], "overrun job", line_no)
            extra = _parse_int(parts[3], "overrun extra", line_no)
            overruns.append(Overrun(task_id=task_id, job=job, extra=extra))
        else:
            raise ValueError(f"Line {line_no}: unknown directive {keyword!r}")

    if tick_us is None:
        raise ValueError("Missing required directive: tick_us")
    if horizon is None:
        raise ValueError("Missing required directive: horizon")

    return TaskSet(
        tick_us=tick_us,
        horizon=horizon,
        tasks=tasks,
        overruns=overruns,
        comments=comments,
    )


def load_taskset(path: str | Path) -> TaskSet:
    """Read and parse a .taskset file from disk."""
    return parse_taskset_text(Path(path).read_text(encoding="utf-8"))


def format_taskset(taskset: TaskSet) -> str:
    """Serialize a TaskSet into canonical SPEC.md .taskset format."""
    lines: List[str] = []
    for comment in taskset.comments:
        lines.append(f"# {comment}" if comment else "#")
    lines.append(f"tick_us {taskset.tick_us}")
    lines.append(f"horizon {taskset.horizon}")
    for task in taskset.tasks:
        lines.append(f"task {task.task_id} {task.c} {task.period}")
    for ov in taskset.overruns:
        lines.append(f"overrun {ov.task_id} {ov.job} {ov.extra}")
    return "\n".join(lines) + "\n"


def save_taskset(taskset: TaskSet, path: str | Path) -> Path:
    """Write a TaskSet to disk using UTF-8 and LF line endings."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(format_taskset(taskset))
    return out_path


def make_sequential_tasks(pairs: Sequence[tuple[int, int]]) -> List[Task]:
    """Build Task objects with sequential IDs 1..n from (C, T) pairs."""
    return [Task(task_id=i, c=c, period=t) for i, (c, t) in enumerate(pairs, start=1)]


def total_utilization(tasks: Iterable[Task]) -> Fraction:
    """Exact total processor utilization as a Fraction."""
    return sum((t.utilization_fraction for t in tasks), Fraction(0))
