#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Turn the numbers of experiments.py and the Uno into verdicts and figures.

    python3 results.py DIRECTORY uno.txt

Prints the verdict on each claim, in Turkish and with the numbers of the claims in the report
(Tablo 2). The same directory gets the lines as verdicts.txt, the figures as PNG files, and
both together as a web page, report.html.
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

import draw_schedule

RMS_COLOR, EDF_COLOR = "#2a78d6", "#d95926"
SETUPS = {("uniform", 1000): "Buttazzo'nun düzeni",
          ("uniform", 510510): "Buttazzo'nun periyotları, uzun çalışma",
          ("primes", 1000): "Brun'un periyotları, kısa çalışma",
          ("primes", 510510): "Brun'un düzeni"}
LIMITS = {10: 0.814, 100: 0.889, 1000: 0.923}  # Lehoczky et al. (1989)
BREAK_EVEN_LIMIT = 140  # cycles, agreed before the first calculation

STYLE = """
body { font: 17px/1.5 system-ui, sans-serif; max-width: 960px; margin: 2em auto; padding: 0 1em;
       color: #222; background: #fff }
h2 { margin-top: 2em }
img { max-width: 100% }
p { margin: .5em 0; color: #666; font-size: 15px }
.verdict { color: #222; font-size: 17px; padding-left: 10.3em; text-indent: -10.3em }
b { display: inline-block; width: 9.4em; margin-right: .9em; text-indent: 0; text-align: center;
    color: #fff; font-size: 14px; border-radius: 4px }
.confirmed { background: #1a7f4b }
.contradicted { background: #b3372f }
.inconclusive { background: #6b6b66 }
"""

lines, page = [], []  # what goes in verdicts.txt and report.html


def number(value, digits=1):
    """A number as it is written in Turkish, with a decimal comma."""
    return f"{value:.{digits}f}".replace(".", ",")


def percent(share, digits=1):
    return "%" + number(100 * share, digits)


def plus_minus(values, digits=1):
    m, half = interval(values)
    return f"{number(m, digits)} ± {number(half, digits)}"


def say(text, tag="p"):
    lines.append(text if tag == "p" else "\n" + text)
    print(lines[-1])
    page.append(f"<{tag}>{html.escape(text.strip())}</{tag}>")


def verdict(claim, passed, numbers):
    """passed is True, False, or None when the interval includes both outcomes."""
    word, color = {True: ("DOĞRULANDI", "confirmed"), False: ("DOĞRULANMADI", "contradicted"),
                   None: ("BELİRSİZ", "inconclusive")}[passed]
    lines.append(f"  {word:14}{claim}: {numbers}")
    print(lines[-1])
    page.append(f'<p class="verdict"><b class="{color}">{word}</b>'
                f"{html.escape(claim)}: {html.escape(numbers)}</p>")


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


def save(figure, directory, name, top=1):
    """top below 1 leaves room for a legend above the plots."""
    figure.tight_layout(rect=(0, 0, 1, top))
    figure.savefig(os.path.join(directory, name), dpi=200)
    plt.close(figure)
    page.append(f'<img src="{name}" alt="">')


def bounds(directory):
    say("Kullanım sınırları (Liu & Layland, 1973)", "h2")
    rows = read(directory, "bounds.csv")

    def missed(test, *loads):
        return [int(r["missed"]) > 0 for r in rows if r["test"] == test and r["load"] in loads]

    def share(sets):
        return f"{len(sets)} görev kümesinin {sum(sets)} tanesinde kaçırma var"

    s = missed("bound", "bound")
    verdict("1. RMS kendi sınırına kadar hiç geç kalmaz", not any(s), share(s))
    s, more = missed("tight", "as built"), missed("tight", "1% more")
    verdict("1. RMS sınırı daha yukarı çekilemez", not any(s) and all(more),
            f"{share(s)}, %1 fazla işle {sum(more)} tanesinde")
    s = missed("load", "0.9", "0.95", "1.0")
    verdict("2. EDF %100 yüke kadar hiç geç kalmaz", not any(s), share(s))
    s = missed("load", "1.01")
    verdict("2. EDF %101 yükte her zaman geç kalır", all(s), share(s))


def breakdown(directory):
    say("RMS'in ortalama durumu (Lehoczky vd., 1989)", "h2")
    groups = defaultdict(list)
    for r in read(directory, "breakdown.csv"):
        groups[int(r["longest_period"]), int(r["tasks"])].append(float(r["breakdown"]))
    sizes = sorted({n for _, n in groups})
    figure, ax = plt.subplots(figsize=(6, 3.8))
    for (longest, limit), color in zip(LIMITS.items(), ("#1baf7a", RMS_COLOR, "#4a3aa7")):
        curve(ax, sizes, [groups[longest, n] for n in sizes], color, f"Periyotlar 1-{longest}")
        ax.axhline(limit, color=color, linewidth=1, linestyle="--")
        m32, m128 = mean(groups[longest, 32]), mean(groups[longest, 128])
        text = f"128 görevde {percent(m128)}, 32 görevde {percent(m32)}, sınır {percent(limit)}"
        if longest == 100:
            verdict("3. RMS ortalama %88 civarında yük kaldırır",
                    abs(m128 - limit) <= 0.02 and abs(m128 - limit) < abs(m32 - limit), text)
        else:
            say(f"  Ayrıca: periyotlar 1-{longest}: {text}")
    ax.set_xscale("log", base=2)
    ax.set_xticks(sizes, sizes)
    ax.yaxis.set_major_formatter(lambda y, _: percent(y, 0))
    style(ax, "Görev sayısı (kesikli çizgi: Lehoczky vd. sınırları)",
          "RMS'in kaldırabildiği ortalama yük")
    ax.legend(frameon=False)
    save(figure, directory, "breakdown.png")


def preemptions(directory):
    """Returns the rows of Buttazzo's setup by load, which claim 8 needs."""
    say("1000 zaman birimindeki kesinti sayısı (Buttazzo, 2005; Brun vd., 2015)", "h2")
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
        verdict("4. EDF, RMS'ten az kesinti yapar", all_of(positive(g) for g in gaps),
                f"%80 ve üzeri yüklerde {number(min(map(mean, gaps)))} ile "
                f"{number(max(map(mean, gaps)))} arası daha az")
        for policy, claim, sign in (("rms", "5. RMS kesintileri yükle artmaya devam eder", 1),
                                    ("edf", "6. EDF kesintileri yüksek yükte azalır", -1)):
            changes = change(by_load, (setup, policy), 0.85, 0.95)
            verdict(claim, positive([sign * d for d in changes]),
                    f"%85 yükte {number(mean(by_load[setup, policy, 0.85]))}, "
                    f"%95 yükte {number(mean(by_load[setup, policy, 0.95]))} "
                    f"(fark {plus_minus(changes)})")
        curve(ax, loads, [by_load[setup, "rms", x] for x in loads], RMS_COLOR, "RMS")
        curve(ax, loads, [by_load[setup, "edf", x] for x in loads], EDF_COLOR, "EDF", "s")
        ax.set_title(name, fontsize=10, loc="left")
        style(ax, "Yük" if ax in axes[1] else "")
        ax.xaxis.set_major_formatter(lambda x, _: number(x))
    axes[0, 0].legend(frameon=False)
    figure.supylabel("1000 birimde ortalama kesinti", fontsize=10)
    save(figure, directory, "preemptions_by_load.png")

    say("  Görev sayısı (Buttazzo'nun düzeni, %90 yük):", "h3")
    sizes = sorted({n for _, n in by_size})
    growth = {p: mean(by_size[p, 20]) / mean(by_size[p, 12]) - 1 for p in ("rms", "edf")}
    for p in ("rms", "edf"):
        rise, drop = change(by_size, (p,), 4, 8), change(by_size, (p,), 20, 12)
        verdict(f"7. {p.upper()} kesintileri görev sayısıyla önce artar, sonra azalır",
                all_of([positive(rise), positive(drop)]), "; ".join(
                    f"{n} görevde {number(mean(by_size[p, n]))}" for n in (4, 8, 12, 20)))
    verdict("7. Düşüş EDF'te daha keskindir", growth["edf"] < min(0, growth["rms"]),
            f"12 görevden 20 göreve değişim: EDF {percent(growth['edf'], 0)}, "
            f"RMS {percent(growth['rms'], 0)}")
    figure, ax = plt.subplots(figsize=(6, 3.8))
    curve(ax, sizes, [by_size["rms", n] for n in sizes], RMS_COLOR, "RMS")
    curve(ax, sizes, [by_size["edf", n] for n in sizes], EDF_COLOR, "EDF", "s")
    ax.set_ylim(bottom=0)
    ax.set_xticks(sizes)
    style(ax, "Görev sayısı", "1000 birimde ortalama kesinti")
    ax.legend(frameon=False)
    save(figure, directory, "preemptions_by_tasks.png")
    return rows


def rounding(directory):
    say("  Buttazzo'nun düşen eğrilerini yuvarlama açıklayabilir mi? (onun düzeni, EDF)", "h3")
    counts, real = defaultdict(list), defaultdict(list)
    for r in read(directory, "rounding.csv"):
        key = r["version"], int(r["tasks"]), float(r["load"])
        counts[key].append(int(r["edf_preempted"]))
        real[key].append(float(r["real_load"]))
    for r in read(directory, "preemptions.csv"):
        if (r["periods"], r["horizon"]) == ("uniform", "1000"):
            counts["fine", int(r["tasks"]), float(r["load"])].append(int(r["edf_preempted"]))
    names = {"fine": "Ana deneylerimiz", "rounded": "Tam birime yuvarlanmış",
             "rounded, load kept": "Yuvarlanmış, ama yük korunmuş",
             "fine, load of rounded": "Yuvarlanmamış, ama yuvarlanmışla aynı yükte"}
    for version, name in names.items():
        low, high = (plus_minus(counts[version, 10, load]) for load in (0.85, 0.95))
        over = [x > 1 for x in real[version, 10, 0.95]] or [False]
        say(f"  {name}: %85 yükte {low}, %95 yükte {high} "
            f"(%95 hedefinde yükü %100'ü aşan küme: {percent(mean(over), 0)})")
    figure, (left, right) = plt.subplots(1, 2, figsize=(9, 4))
    styles = zip(names, (EDF_COLOR, "#4a3aa7", "#1baf7a", "#b58a00"), "sov^")
    for version, color, marker in styles:
        loads = sorted(load for v, n, load in counts if (v, n) == (version, 10))
        curve(left, loads, [counts[version, 10, x] for x in loads], color, names[version], marker)
        sizes = sorted(n for v, n, load in counts if (v, load) == (version, 0.9))
        if len(sizes) > 1:
            curve(right, sizes, [counts[version, n, 0.9] for n in sizes], color, names[version],
                  marker)
    style(left, "Hedef yük, 10 görev", "1000 birimde ortalama EDF kesintisi")
    style(right, "Görev sayısı, hedef yük 0,90")
    left.xaxis.set_major_formatter(lambda x, _: number(x))
    left.set_ylim(bottom=0)
    right.set_ylim(bottom=0)
    figure.legend(*left.get_legend_handles_labels(), loc="outside upper center", ncols=2,
                  frameon=False)
    save(figure, directory, "rounding.png", top=0.86)


def overhead(directory, rows, uno_file):
    """Break-even: the cycles that a preemption must cost before EDF saves time. Each job needs
    two decisions, at its release and its completion."""
    say("Çalışma zamanı maliyeti (Buttazzo, 2005)", "h2")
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
    verdict("8. EDF toplamda zaman kazandırır", all(v < BREAK_EVEN_LIMIT for v in values),
            f"başabaş noktası %80 yükte {values[0]:.0f}, %90 yükte {values[1]:.0f} döngü "
            f"(sınır {BREAK_EVEN_LIMIT})")
    say(f"  Ayrıca: kendi çekirdeğimizde bir kesinti {own} döngü sürüyor")
    for ready in sorted(costs):
        say(f"  Ayrıca: {ready} hazır görevle EDF kararı {costs[ready]} döngü daha uzun, başabaş "
            f"noktası {break_even(ready, 0.8):.0f} ve {break_even(ready, 0.9):.0f} döngü")

    decisions = read(directory, "ready.csv")
    for load in ("0.8", "0.9"):
        chosen = [r for r in decisions if r["load"] == load]
        total, tasks, ten = (sum(int(r[c]) for r in chosen)
                             for c in ("decisions", "ready_total", "ten_ready"))
        say(f"  Ayrıca: simülatörde {percent(float(load), 0)} yükte ortalama "
            f"{number(tasks / total, 2)} görev hazır; {total} kararın {ten} tanesinde 10 görevin "
            "hepsi hazır")


def board(directory, uno_file):
    say("Kart üzerinde ortak örnek", "h2")
    schedules = draw_schedule.read([uno_file])[-2:]
    draw_schedule.draw(schedules, os.path.join(directory, "schedule.png"))
    page.append('<img src="schedule.png" alt="">')
    figure_1 = {"RMS": (1, 5), "EDF": (0, 1)}
    for policy, events in schedules:
        counts = tuple(sum(e[1] == kind for e in events) for kind in ("miss", "preempt"))
        verdict(f"Kartta {policy}, Buttazzo'nun Şekil 1'i ile aynı", counts == figure_1[policy],
                f"kaçırma {counts[0]}, kesinti {counts[1]}")


def overload(directory):
    say("Aşırı yük davranışı (Buttazzo, 2005 ve 2011)", "h2")
    rows = {(r["example"], r["policy"], int(r["task"])): r for r in read(directory, "examples.csv")}

    def count(example, policy, task, column):
        return int(rows[example, policy, task][column])

    gaps = [count("permanent", "EDF", i, "horizon") / count("permanent", "EDF", i, "completed")
            for i in (1, 2, 3)]
    verdict("9. Kalıcı aşırı yükte EDF her görevi orantılı yavaşlatır",
            all(abs(g / expected - 1) <= 0.05 for g, expected in zip(gaps, (10, 15, 25))),
            "; ".join(number(g, 2) for g in gaps) + " birimde bir iş bitiyor")
    done = count("permanent", "RMS", 3, "completed")
    verdict("9. RMS en düşük öncelikli görevi durdurur", done == 0, f"3. görev {done} iş bitiriyor")
    late = [count("temporary", "RMS", i, "missed") for i in (1, 2, 3, 4)]
    verdict("10. RMS'te geciken görev en uzun periyotlu olmayabilir",
            late[1] > 0 and late[3] == 0,
            f"1-4 numaralı görevlerin kaçırmaları: {late}")
    before = [count("domino, 4 jobs", "EDF", i, "missed") for i in (1, 2, 3, 4)]
    after = [count("domino, 5 jobs", "EDF", i, "missed") for i in (1, 2, 3, 4)]
    verdict("11. EDF'te tek bir yeni iş öncekilerin hepsini geciktirebilir",
            not any(before) and all(after),
            f"beşinci iş yokken 4 işin {sum(before)} tanesi, gelince {sum(after)} tanesi "
            "geç kalıyor")

    runs = read(directory, "overruns.csv")
    rms, edf = ([int(r[column]) for r in runs] for column in ("rms_late", "edf_late"))
    verdict("12. Uzayan bir iş EDF'te daha çok işi geciktirir (kendi sınamamız)",
            positive([b - a for a, b in zip(rms, edf)]),
            f"uzayan iş başına geciken iş: EDF {plus_minus(edf, 2)}, RMS {plus_minus(rms, 2)}")
    for policy in ("rms", "edf"):
        shorter = [int(r[policy + "_late_shorter"]) for r in runs]
        say(f"  Ayrıca: {policy.upper()}'te uzayan {len(runs)} işin {sum(x > 0 for x in shorter)} "
            "tanesi daha kısa periyotlu bir görevi geciktirdi"
            + (" (0 olmalı)" if policy == "rms" else ""))


def main():
    if len(sys.argv) != 3:
        sys.exit("usage: results.py DIRECTORY UNO_FILE")
    directory, uno_file = sys.argv[1:]
    sys.stdout.reconfigure(encoding="utf-8")  # Windows may expect another one
    sets = len({r["seed"] for r in read(directory, "breakdown.csv")})
    page.append("<h1>RMS ve EDF: sonuçlarımız</h1>"
                f"<p>Nokta başına {sets} rastgele görev kümesi</p>")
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
        f.write('<!DOCTYPE html>\n<html lang="tr"><meta charset="utf-8">\n'
                f"<title>RMS ve EDF: sonuçlarımız</title>\n<style>{STYLE}</style>\n"
                + "\n".join(page) + "\n</html>\n")
    print(f"\nSonuçları görmek için {report} dosyasını tarayıcıda açın.")


if __name__ == "__main__":
    main()
