#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draw the schedules in uno.txt, or in traces of the simulator.

    python3 draw_schedule.py schedule.png uno.txt
    python3 draw_schedule.py schedule.png rms.trace edf.trace
"""
import re
import sys

COLORS = ("#2a78d6", "#d9a21b", "#1baf7a", "#4a3aa7")
LATE = "#d03b3b"


def read(paths):
    """Return [(policy, [(time, kind, task, job), ...]), ...]."""
    text = ""
    for path in paths:
        with open(path) as f:
            text += f.read()
    result = []
    for part in text.split("# policy ")[1:]:
        events = re.findall(r"^(\d+),([a-z]+),(\d+),(\d+)$", part, re.M)
        result.append((part[:3], [(int(t), kind, int(i), int(j)) for t, kind, i, j in events]))
    return result


def pieces(events):
    """Return [(task, start, end, late)], split where a job becomes late."""
    # On the Uno a job can finish just before a tick, so sort the events of one tick.
    order = ("complete", "miss", "release", "preempt", "run")
    events = sorted(events, key=lambda e: (e[0], order.index(e[1])))
    missed = {(task, job): time for time, kind, task, job in events if kind == "miss"}
    result = []

    def add(job, start, end):
        late_from = min(max(missed.get(job, end), start), end)
        result.extend([(job[0], start, late_from, False), (job[0], late_from, end, True)])

    running = start = None
    for time, kind, task, job in events:
        if kind == "run":
            running, start = (task, job), time
        elif kind in ("complete", "preempt") and running == (task, job):
            add(running, start, time)
            running = None
    if running:  # still running when the trace ends
        add(running, start, events[-1][0])
    return [piece for piece in result if piece[1] < piece[2]]


def draw(schedules, path):
    import matplotlib  # here, because it loads slowly and show_schedule.py does not need it
    matplotlib.use("Agg")  # save files, open no windows
    import matplotlib.pyplot as plt

    figure, axes = plt.subplots(len(schedules), figsize=(9, 0.7 + 1.6 * len(schedules)),
                                sharex=True, squeeze=False)
    for (policy, events), ax in zip(schedules, axes[:, 0]):
        tasks, end = max(e[2] for e in events), max(e[0] for e in events)
        for task, start, stop, late in pieces(events):
            ax.barh(task, stop - start, left=start, height=0.6, edgecolor="white",
                    color=LATE if late else COLORS[(task - 1) % len(COLORS)])
        for time, kind, task, _ in events:
            if kind == "release":
                ax.plot([time, time], [task - 0.45, task + 0.45], color="#6b6b66", linewidth=1)
        missed, preempted = (sum(e[1] == kind for e in events) for kind in ("miss", "preempt"))
        ax.set_title(f"{policy}: kaçırılan teslim tarihi {missed}, kesinti {preempted}",
                     loc="left", fontsize=11)
        ax.set_yticks(range(1, tasks + 1), [f"Görev {i}" for i in range(1, tasks + 1)])
        ax.set_ylim(tasks + 0.6, 0.3)
        ax.set_xlim(0, end)
        ax.spines[["top", "right"]].set_visible(False)
    axes[-1, 0].set_xlabel("Tick (gri çizgi: yeni bir iş gelir; "
                           "kırmızı: teslim tarihinden sonra çalışma)")
    figure.tight_layout()
    figure.savefig(path, dpi=200)
    plt.close(figure)


def main():
    if len(sys.argv) < 3:
        sys.exit("usage: draw_schedule.py OUTPUT.png FILE...")
    schedules = read(sys.argv[2:])
    if not schedules:
        sys.exit("error: no schedule found")
    draw(schedules, sys.argv[1])
    print(f"saved {sys.argv[1]}")


if __name__ == "__main__":
    main()
