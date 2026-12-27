#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Turn the numbers of experiments.py and the Uno into verdicts and figures.

    python3 results.py DIRECTORY uno.txt

Prints one line per condition of the experiment register. The same directory gets the lines
as verdicts.txt, the figures as PNG files, and both together as a web page, report.html.
"""
import csv
import html
import os
import re
import sys
from collections import defaultdict
from statistics import mean, stdev

import matplotlib
matplotlib.use("Agg")  # save files, open no windows
import matplotlib.pyplot as plt
import matplotlib.ticker

import draw_schedule

RMS_COLOR, EDF_COLOR = "#2a78d6", "#d95926"
SETUPS = {("uniform", 1000): "Buttazzo's setup",
          ("uniform", 510510): "Buttazzo's periods, long run",
          ("primes", 1000): "Brun's periods, short run",
          ("primes", 510510): "Brun's setup"}
LIMITS = {10: 0.814, 100: 0.889, 1000: 0.923}  # Lehoczky et al. (1989)
BREAK_EVEN_LIMIT = 140  # cycles, agreed before the first calculation

STYLE = """
body { font: 17px/1.5 system-ui, sans-serif; max-width: 960px; margin: 2em auto; padding: 0 1em;
       color: #222; background: #fff }
h2 { margin-top: 2em }
img { max-width: 100% }
p { margin: .5em 0; color: #666; font-size: 15px }
.verdict { color: #222; font-size: 17px; padding-left: 9.5em; text-indent: -9.5em }
b { display: inline-block; width: 8.6em; margin-right: .9em; text-indent: 0; text-align: center;
    color: #fff; font-size: 14px; border-radius: 4px }
.confirmed { background: #1a7f4b }
.contradicted { background: #b3372f }
.inconclusive { background: #6b6b66 }
"""

lines, page = [], []  # what goes in verdicts.txt and report.html


def say(text, tag="p"):
    lines.append(text if tag == "p" else "\n" + text)
    print(lines[-1])
    page.append(f"<{tag}>{html.escape(text.strip())}</{tag}>".replace("+-", "±"))


def verdict(claim, passed, numbers):
    """passed is True, False, or None when the interval includes both outcomes."""
    word = {True: "CONFIRMED", False: "CONTRADICTED", None: "INCONCLUSIVE"}[passed]
    lines.append(f"  {word:13}{claim}: {numbers}")
    print(lines[-1])
    page.append(f'<p class="verdict"><b class="{word.lower()}">{word}</b>'
                f"{html.escape(claim.strip())}: {html.escape(numbers)}</p>".replace("+-", "±"))


def interval(values):
    """Mean and half the width of its 95% confidence interval."""
    return mean(values), 1.96 * stdev(values) / len(values) ** 0.5


def positive(values):
    """Is the mean above zero? None if the 95% confidence interval includes zero."""
    m, half = interval(values)
    return None if abs(m) <= half else m > 0


def all_of(answers):
    """False if any answer is False, otherwise None if any is None, otherwise True."""
    answers = list(answers)
    if False in answers:
        return False
    return None if None in answers else True


def read(directory, name):
    with open(os.path.join(directory, name), newline="") as f:
        return list(csv.DictReader(f))


def style(ax, x_label, y_label=None):
    ax.set_xlabel(x_label)
    if y_label:
        ax.set_ylabel(y_label)
    ax.grid(axis="y", color="#e4e4e0", linewidth=0.8)
    ax.spines[["top", "right"]].set_visible(False)


def curve(ax, xs, groups, color, label, marker="o"):
    points = [interval(g) for g in groups]
    ax.errorbar(xs, [m for m, _ in points], [h for _, h in points], color=color, label=label,
                marker=marker, markersize=4, linewidth=1.8, capsize=2)


def save(figure, directory, name):
    figure.tight_layout()
    figure.savefig(os.path.join(directory, name), dpi=200)
    plt.close(figure)
    page.append(f'<img src="{name}" alt="">')


def bounds(directory):
    say("3.1 Utilization bounds (Liu & Layland, 1973)", "h2")
    rows = read(directory, "bounds.csv")

    def missed(test, *loads):
        return [int(r["missed"]) > 0 for r in rows if r["test"] == test and r["load"] in loads]

    def share(sets):
        return f"{sum(sets)} of {len(sets)} task sets missed a deadline"

    s = missed("bound", "bound")
    verdict("RMS at its bound never misses", not any(s), share(s))
    s, more = missed("tight", "as built"), missed("tight", "1% more")
    verdict("RMS bound is tight", not any(s) and all(more), f"{share(s)}, and with 1% more work "
            f"{sum(more)} of {len(more)}")
    s = missed("load", "0.9", "0.95", "1.0")
    verdict("EDF up to 100% load never misses", not any(s), share(s))
    s = missed("load", "1.01")
    verdict("EDF at 101% load always misses", all(s), share(s))


def breakdown(directory):
    say("3.2 Average-case RMS schedulability (Lehoczky et al., 1989)", "h2")
    groups = defaultdict(list)
    for r in read(directory, "breakdown.csv"):
        groups[int(r["longest_period"]), int(r["tasks"])].append(float(r["breakdown"]))
    sizes = sorted({n for _, n in groups})
    figure, ax = plt.subplots(figsize=(6, 3.8))
    for (longest, limit), color in zip(LIMITS.items(), ("#1baf7a", RMS_COLOR, "#4a3aa7")):
        curve(ax, sizes, [groups[longest, n] for n in sizes], color, f"Periods 1 to {longest}")
        ax.axhline(limit, color=color, linewidth=1, linestyle="--")
        m32, m128 = mean(groups[longest, 32]), mean(groups[longest, 128])
        text = f"{m128:.1%} at 128 tasks, {m32:.1%} at 32, limit {limit:.1%}"
        if longest == 100:
            verdict("RMS reaches about 88% on average",
                    abs(m128 - limit) <= 0.02 and abs(m128 - limit) < abs(m32 - limit), text)
        else:
            say(f"  Also: periods 1 to {longest}: {text}")
    ax.set_xscale("log", base=2)
    ax.set_xticks(sizes, sizes)
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1, decimals=0))
    style(ax, "Number of tasks (dashed: limits of Lehoczky et al.)", "Mean breakdown utilization")
    ax.legend(frameon=False)
    save(figure, directory, "breakdown.png")


def preemptions(directory):
    """Returns the rows of Buttazzo's setup by load, which 3.4 needs."""
    say("3.3 Preemptions per 1,000 time units (Buttazzo, 2005; Brun et al., 2015)", "h2")
    by_load, by_size, rows = defaultdict(list), defaultdict(list), defaultdict(list)
    for r in sorted(read(directory, "preemptions.csv"), key=lambda r: int(r["seed"])):
        setup, scale = (r["periods"], int(r["horizon"])), int(r["horizon"]) / 1000
        n, load = int(r["tasks"]), float(r["load"])
        for policy in ("rms", "edf"):
            count = int(r[policy + "_preempted"]) / scale
            if n == 10:
                by_load[setup, policy, load].append(count)
            if setup == ("uniform", 1000) and load == 0.9:
                by_size[policy, n].append(count)
        if setup == ("uniform", 1000) and n == 10:
            rows[load].append(r)

    def change(groups, key, start, end):
        """How much the count of each seed grows from start to end."""
        return [b - a for a, b in zip(groups[(*key, start)], groups[(*key, end)])]

    loads = sorted(rows)
    figure, axes = plt.subplots(2, 2, figsize=(8, 6.2), sharex=True, sharey=True)
    for (setup, name), ax in zip(SETUPS.items(), axes.flat):
        say(f"  {name}:", "h3")
        high = [x for x in loads if x >= 0.8]
        gaps = [[a - b for a, b in zip(by_load[setup, "rms", x], by_load[setup, "edf", x])]
                for x in high]
        verdict("  EDF preempts less than RMS", all_of(positive(g) for g in gaps),
                f"from load 0.80 up, {min(map(mean, gaps)):.1f} to "
                f"{max(map(mean, gaps)):.1f} fewer")
        for policy, claim, sign in (("edf", "EDF count falls at high load", -1),
                                    ("rms", "RMS count keeps rising", 1)):
            changes = change(by_load, (setup, policy), 0.85, 0.95)
            m, half = interval(changes)
            verdict("  " + claim, positive([sign * d for d in changes]),
                    f"{mean(by_load[setup, policy, 0.85]):.1f} at 0.85, "
                    f"{mean(by_load[setup, policy, 0.95]):.1f} at 0.95 "
                    f"(change {m:+.1f} +- {half:.1f})")
        curve(ax, loads, [by_load[setup, "rms", x] for x in loads], RMS_COLOR, "RMS")
        curve(ax, loads, [by_load[setup, "edf", x] for x in loads], EDF_COLOR, "EDF", "s")
        ax.set_title(name, fontsize=10, loc="left")
        style(ax, "Load" if ax in axes[1] else "")
    axes[0, 0].legend(frameon=False)
    figure.supylabel("Mean preemptions per 1,000 units", fontsize=10)
    save(figure, directory, "preemptions_by_load.png")

    say("  Number of tasks, at load 0.90 with Buttazzo's setup:", "h3")
    sizes = sorted({n for _, n in by_size})
    growth = {p: mean(by_size[p, 20]) / mean(by_size[p, 12]) - 1 for p in ("rms", "edf")}
    for p in ("rms", "edf"):
        rise, drop = change(by_size, (p,), 4, 8), change(by_size, (p,), 20, 12)
        verdict(f"  {p.upper()} count rises, then falls", all_of([positive(rise), positive(drop)]),
                ", ".join(f"{mean(by_size[p, n]):.1f} at {n}" for n in (4, 8, 12, 20)))
    verdict("  EDF falls more sharply", growth["edf"] < min(0, growth["rms"]),
            f"from 12 to 20 tasks, EDF changes by {growth['edf']:+.0%} and RMS by "
            f"{growth['rms']:+.0%}")
    figure, ax = plt.subplots(figsize=(6, 3.8))
    curve(ax, sizes, [by_size["rms", n] for n in sizes], RMS_COLOR, "RMS")
    curve(ax, sizes, [by_size["edf", n] for n in sizes], EDF_COLOR, "EDF", "s")
    ax.set_ylim(bottom=0)
    ax.set_xticks(sizes)
    style(ax, "Number of tasks", "Mean preemptions per 1,000 units")
    ax.legend(frameon=False)
    save(figure, directory, "preemptions_by_tasks.png")
    return rows


def rounding(directory):
    say("  Can rounding explain Buttazzo's falling curves? (his setup, EDF)", "h3")
    counts, real = defaultdict(list), defaultdict(list)
    for r in read(directory, "rounding.csv"):
        key = r["version"], int(r["tasks"]), float(r["load"])
        counts[key].append(int(r["edf_preempted"]))
        real[key].append(float(r["real_load"]))
    for r in read(directory, "preemptions.csv"):
        if (r["periods"], r["horizon"]) == ("uniform", "1000"):
            counts["fine", int(r["tasks"]), float(r["load"])].append(int(r["edf_preempted"]))
    names = {"fine": "Our main runs", "rounded": "Rounded to whole units",
             "rounded, load kept": "Rounded, but load kept",
             "fine, load of rounded": "Not rounded, but same load as rounded"}
    for version, name in names.items():
        low, high = (interval(counts[version, 10, load]) for load in (0.85, 0.95))
        over = [x > 1 for x in real[version, 10, 0.95]] or [False]
        say(f"  {name}: {low[0]:.1f} +- {low[1]:.1f} at 0.85, {high[0]:.1f} +- {high[1]:.1f} at "
            f"0.95, where {mean(over):.0%} of the sets are above 100% load")
    figure, (left, right) = plt.subplots(1, 2, figsize=(9, 4))
    styles = zip(names, (EDF_COLOR, "#4a3aa7", "#1baf7a", "#b58a00"), "sov^")
    for version, color, marker in styles:
        loads = sorted(load for v, n, load in counts if (v, n) == (version, 10))
        curve(left, loads, [counts[version, 10, x] for x in loads], color, names[version], marker)
        sizes = sorted(n for v, n, load in counts if (v, load) == (version, 0.9))
        if len(sizes) > 1:
            curve(right, sizes, [counts[version, n, 0.9] for n in sizes], color, names[version],
                  marker)
    style(left, "Target load, 10 tasks", "Mean EDF preemptions per 1,000 units")
    style(right, "Number of tasks, target load 0.90")
    left.set_ylim(0, 190)  # room for the legend
    right.set_ylim(bottom=0)
    left.legend(frameon=False, fontsize=8)
    save(figure, directory, "rounding.png")


def overhead(directory, rows, uno_file):
    say("3.4 Runtime overhead (Buttazzo, 2005)", "h2")
    with open(uno_file) as f:
        text = f.read()
    costs = {int(n): int(edf) - int(rms) for n, rms, edf in re.findall(
        r"# decision between (\d+) tasks: RMS (\d+) cycles, EDF (\d+) cycles", text)}
    own = int(re.findall(r"# preemption: (-?\d+) cycles", text)[-1])

    def break_even(ready, load):
        jobs = mean(int(r["jobs"]) for r in rows[load])
        avoided = mean(int(r["rms_preempted"]) - int(r["edf_preempted"]) for r in rows[load])
        return costs[ready] * 2 * jobs / avoided if avoided > 0 else float("inf")

    values = [break_even(10, load) for load in (0.8, 0.9)]
    verdict("EDF saves time overall", all(v < BREAK_EVEN_LIMIT for v in values),
            f"only if a preemption costs more than {values[0]:.0f} cycles at load 0.8 and "
            f"{values[1]:.0f} at 0.9 (our limit: {BREAK_EVEN_LIMIT})")
    say(f"  Also: a preemption costs {own} cycles in our own kernel")
    for ready in sorted(costs):
        say(f"  Also: with {ready} ready tasks, an EDF decision takes {costs[ready]} more cycles, "
            f"so the break-even cost is {break_even(ready, 0.8):.0f} and "
            f"{break_even(ready, 0.9):.0f}")

    decisions = read(directory, "ready.csv")
    for load in ("0.8", "0.9"):
        chosen = [r for r in decisions if r["load"] == load]
        total, tasks, ten = (sum(int(r[c]) for r in chosen)
                             for c in ("decisions", "ready_total", "ten_ready"))
        say(f"  Also: in the simulator, {tasks / total:.2f} tasks are ready on average at load "
            f"{load}, and all 10 in {ten} of {total} decisions")


def board(directory, uno_file):
    say("On the Uno: the shared example", "h2")
    schedules = draw_schedule.read([uno_file])[-2:]
    draw_schedule.draw(schedules, os.path.join(directory, "schedule.png"))
    page.append('<img src="schedule.png" alt="">')
    figure_1 = {"RMS": (1, 5), "EDF": (0, 1)}
    for policy, events in schedules:
        counts = tuple(sum(e[1] == kind for e in events) for kind in ("miss", "preempt"))
        verdict(f"{policy} on the board matches Buttazzo's Figure 1", counts == figure_1[policy],
                f"missed {counts[0]}, preemptions {counts[1]}")


def overload(directory):
    say("3.5 Overload behavior (Buttazzo, 2005 and 2011)", "h2")
    rows = {(r["example"], r["policy"], int(r["task"])): r for r in read(directory, "examples.csv")}

    def number(example, policy, task, column):
        return int(rows[example, policy, task][column])

    gaps = [number("permanent", "EDF", i, "horizon") / number("permanent", "EDF", i, "completed")
            for i in (1, 2, 3)]
    verdict("EDF slows every task in proportion",
            all(abs(g / expected - 1) <= 0.05 for g, expected in zip(gaps, (10, 15, 25))),
            "a job finishes every " + ", ".join(f"{g:.2f}" for g in gaps) + " units")
    done = number("permanent", "RMS", 3, "completed")
    verdict("RMS stops the lowest-priority task completely", done == 0,
            f"task 3 finishes {done} jobs")
    late = [number("temporary", "RMS", i, "missed") for i in (1, 2, 3, 4)]
    verdict("Under RMS, the late task need not have the longest period",
            late[1] > 0 and late[3] == 0,
            f"misses of tasks 1 to 4: {late}")
    before = [number("domino, 4 jobs", "EDF", i, "missed") for i in (1, 2, 3, 4)]
    after = [number("domino, 5 jobs", "EDF", i, "missed") for i in (1, 2, 3, 4)]
    verdict("Under EDF, one new job can make all others late (domino effect)",
            not any(before) and all(after),
            f"{sum(before)} of 4 jobs late before the fifth arrives, {sum(after)} of 4 after")

    runs = read(directory, "overruns.csv")
    rms, edf = ([int(r[column]) for r in runs] for column in ("rms_late", "edf_late"))
    (m1, h1), (m2, h2) = interval(rms), interval(edf)
    verdict("An overrun makes more jobs late under EDF (our own addition)",
            positive([b - a for a, b in zip(rms, edf)]),
            f"late jobs per overrun: EDF {m2:.2f} +- {h2:.2f}, RMS {m1:.2f} +- {h1:.2f}")
    for policy in ("rms", "edf"):
        shorter = [int(r[policy + "_late_shorter"]) for r in runs]
        say(f"  Also: under {policy.upper()}, {sum(x > 0 for x in shorter)} of {len(runs)} "
            "overruns made a task with a shorter period late"
            + (" (must be 0)" if policy == "rms" else ""))


def main():
    if len(sys.argv) != 3:
        sys.exit("usage: results.py DIRECTORY UNO_FILE")
    directory, uno_file = sys.argv[1:]
    sets = len({r["seed"] for r in read(directory, "breakdown.csv")})
    page.append(f"<h1>RMS and EDF: our results</h1><p>{sets} random task sets per point</p>")
    board(directory, uno_file)
    bounds(directory)
    breakdown(directory)
    rows = preemptions(directory)
    rounding(directory)
    overhead(directory, rows, uno_file)
    overload(directory)
    with open(os.path.join(directory, "verdicts.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines).strip() + "\n")
    report = os.path.join(directory, "report.html")
    with open(report, "w", encoding="utf-8") as f:
        f.write('<!DOCTYPE html>\n<html lang="en"><meta charset="utf-8">\n'
                f"<title>RMS and EDF: our results</title>\n<style>{STYLE}</style>\n"
                + "\n".join(page) + "\n</html>\n")
    print(f"\nOpen {report} in a browser to show the results.")


if __name__ == "__main__":
    main()
