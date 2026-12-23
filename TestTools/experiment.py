#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Experiment runner (A5): runs a whole experiment from one configuration file.

    python3 experiment.py experiments/preemptions_load.json

Writes results/<name of the file>/ in the repository, or the folder given with -o:

    results.csv  one line per run, or per run and task with "per_task"
    info.json    the configuration, the code version and when it ran

The configuration is a JSON object:

    about     what the experiment is for and where its parameters come from
    measure   "simulate" (default), or "breakdown" for the highest load RMS can schedule
    policies  default ["RMS", "EDF"]
    cores     default [1]
    per_task  true also writes a line for each task (default: totals only)
    sets      the task sets, one of:
      {"type": "random", "tasks": [10], "load": [0.8, 0.9], "periods": [10, 100],
       "horizon": 1000, "repetitions": 1000, "seed": 1, "ticks_per_unit": 1000}
          Every combination of tasks and load gets the same seeds: seed, seed + 1, ...
          periods is [LOW, HIGH] or "primes". ticks_per_unit is optional.
      {"type": "files", "files": ["overload.taskset"]}   paths from the configuration's folder
      {"type": "dhall", "period": 1000, "horizon": 1001}   one set per number of cores

Every policy and number of cores runs the same task sets, so their results can be paired.
"""
import argparse
import csv
import datetime
import io
import itertools
import json
import multiprocessing
import os
import platform
import subprocess
import sys
import tempfile

import generate
import taskset

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIMULATOR = os.path.join(ROOT, "build", "simulator")
MEASURED = ["released", "completed", "missed", "preempted", "response_max", "response_mean"]
SET_COLUMNS = ["set", "tasks", "target_load", "load", "seed"]

DEFAULTS = {"about": "", "measure": "simulate", "policies": ["RMS", "EDF"], "cores": [1],
            "per_task": False}
SET_KEYS = {  # type: (required, optional with default)
    "random": ({"tasks", "load", "periods", "horizon", "repetitions", "seed"},
               {"ticks_per_unit": 1000}),
    "files": ({"files"}, {}),
    "dhall": ({"period", "horizon"}, {}),
}


def positive(value):
    return type(value) is int and value > 0


def read_config(path):
    """Read a configuration, fill in the defaults and refuse anything unknown."""
    with open(path, encoding="utf-8") as f:
        given = json.load(f)
    if not isinstance(given, dict) or not isinstance(given.get("sets"), dict):
        raise ValueError("needs an object with \"sets\"")
    unknown = set(given) - set(DEFAULTS) - {"sets"}
    if unknown:
        raise ValueError(f"unknown item: {', '.join(sorted(unknown))}")
    config = {**DEFAULTS, **given}

    sets = dict(config["sets"])
    if sets.get("type") not in SET_KEYS:
        raise ValueError(f"the type of sets must be one of {', '.join(SET_KEYS)}")
    required, optional = SET_KEYS[sets["type"]]
    if not required <= set(sets) <= required | set(optional) | {"type"}:
        raise ValueError(f"{sets['type']} sets need {', '.join(sorted(required))}")
    config["sets"] = sets = {**optional, **sets}

    lists = {"policies": lambda x: x in ("RMS", "EDF"), "cores": positive}
    if sets["type"] == "random":
        lists.update(tasks=positive, load=lambda x: type(x) in (int, float) and x > 0)
        periods = sets["periods"]
        if periods != "primes" and not (
                isinstance(periods, list) and len(periods) == 2 and
                all(map(positive, periods)) and periods[0] <= periods[1]):
            raise ValueError("periods must be [LOW, HIGH] or \"primes\"")
        if type(sets["seed"]) is not int or sets["seed"] < 0:
            raise ValueError("seed must be a whole number, 0 or more")
    if sets["type"] == "files":
        lists["files"] = lambda x: isinstance(x, str)
    for key, valid in lists.items():
        values = config.get(key, sets.get(key))
        if not isinstance(values, list) or not values or not all(map(valid, values)):
            raise ValueError(f"{key} must be a list of valid values")
    for key in ("horizon", "repetitions", "ticks_per_unit", "period"):
        if key in sets and not positive(sets[key]):
            raise ValueError(f"{key} must be a positive whole number")
    if config["measure"] not in ("simulate", "breakdown"):
        raise ValueError("measure must be \"simulate\" or \"breakdown\"")
    if config["measure"] == "breakdown" and sets["type"] != "random":
        raise ValueError("breakdown needs random sets")
    if type(config["per_task"]) is not bool:
        raise ValueError("per_task must be true or false")
    return config


def plan(config, folder):
    """Every task set of the experiment, as a list of jobs for run_job()."""
    sets = config["sets"]
    if sets["type"] == "random":
        seeds = range(sets["seed"], sets["seed"] + sets["repetitions"])
        points = list(itertools.product(sets["tasks"], sets["load"], seeds))
    elif sets["type"] == "files":
        points = [os.path.join(folder, name) for name in sets["files"]]
    else:
        points = [None]
    if sets["type"] == "dhall":
        return [(config, None, [m]) for m in config["cores"]]
    return [(config, point, config["cores"]) for point in points]


def make_set(config, point, cores):
    """Return (values for SET_COLUMNS, task set)."""
    sets = config["sets"]
    if sets["type"] == "files":
        ts = taskset.read(point)
        name, target, seed = os.path.basename(point), "", ""
    elif sets["type"] == "dhall":
        ts = generate.dhall(cores[0], sets["period"], sets["horizon"])
        name, target, seed = "dhall", "", ""
    else:
        n, target, seed = point
        periods = sets["periods"] if sets["periods"] == "primes" else tuple(sets["periods"])
        ts = generate.generate(seed, n, target, periods, sets["horizon"],
                               sets["ticks_per_unit"])
        name = "random"
    load = f"{float(taskset.load(ts.tasks)):.6f}"
    return [name, len(ts.tasks) + len(ts.once), target, load, seed], ts


def simulate(path, policy, cores):
    done = subprocess.run([SIMULATOR, "-m", str(cores), policy, path], stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, universal_newlines=True)
    if done.returncode != 0:
        raise ValueError(done.stderr.strip() or f"the simulator stopped: {done.returncode}")
    return list(csv.DictReader(io.StringIO(done.stdout)))


def run_job(job):
    """Run one task set in every way, and return its lines of results.csv."""
    config, point, cores = job
    columns, ts = make_set(config, point, cores)
    if config["measure"] == "breakdown":
        import schedulability  # needs NumPy, which the simulations do not
        value = schedulability.breakdown_utilization([t.C for t in ts.tasks],
                                                     [t.T for t in ts.tasks])
        return [columns + [f"{value:.6f}"]]

    lines = []
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "set.taskset")
        with open(path, "w") as f:
            taskset.write(ts, f)
        for m, policy in itertools.product(cores, config["policies"]):
            for row in simulate(path, policy, m):
                if row["task"] == "all" or config["per_task"]:
                    lines.append(columns + [m, policy, row["task"]] + [row[c] for c in MEASURED])
    return lines


def code_version():
    """Return (commit, changed files), or (None, None) without git."""
    def git(*arguments):
        return subprocess.run(["git", "-C", ROOT] + list(arguments), check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              universal_newlines=True).stdout
    try:
        commit = git("rev-parse", "HEAD").strip()
        # Line endings can differ between Windows and Linux without a real change.
        changed = [line.split("\t")[2] for line in git(
            "diff", "HEAD", "--numstat", "--ignore-space-at-eol").splitlines()
            if not line.startswith("0\t0\t")]
        return commit, changed + git("ls-files", "--others", "--exclude-standard").splitlines()
    except (OSError, subprocess.CalledProcessError):
        return None, None


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def run(config_path, output, processes=None, progress=False):
    config = read_config(config_path)
    subprocess.run(["make", "-s", "-C", ROOT, "build/simulator"], check=True)
    commit, changed = code_version()
    info = {"config": config, "commit": commit, "changed_files": changed, "started": now(),
            "python": platform.python_version(), "system": platform.platform()}

    jobs = plan(config, os.path.dirname(os.path.abspath(config_path)))
    header = SET_COLUMNS + (["breakdown"] if config["measure"] == "breakdown" else
                            ["cores", "policy", "task"] + MEASURED)
    os.makedirs(output, exist_ok=True)
    results = os.path.join(output, "results.csv")
    # An interrupted run must not leave a file that looks complete.
    with open(results + ".part", "w", newline="") as f, \
            multiprocessing.Pool(processes) as pool:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(header)
        # imap keeps the order, so the file does not depend on the number of processes.
        for i, lines in enumerate(pool.imap(run_job, jobs, chunksize=8), 1):
            writer.writerows(lines)
            if progress and (i * 20 // len(jobs) > (i - 1) * 20 // len(jobs)):
                print(f"\r{100 * i // len(jobs)}%", end="", file=sys.stderr, flush=True)
    if progress:
        print(file=sys.stderr)
    info["finished"] = now()
    with open(os.path.join(output, "info.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, indent=2)
        f.write("\n")
    os.replace(results + ".part", results)
    return info


def main():
    p = argparse.ArgumentParser(description="Run an experiment from a configuration file.")
    p.add_argument("config")
    p.add_argument("-o", "--output", help="default: results/<name of the configuration>")
    p.add_argument("-j", "--processes", type=int, help="default: one per processor")
    a = p.parse_args()
    if a.processes is not None and a.processes < 1:
        p.error("--processes must be at least 1")
    name = os.path.splitext(os.path.basename(a.config))[0]
    output = a.output or os.path.join(ROOT, "results", name)
    try:
        info = run(a.config, output, a.processes, progress=True)
    except (OSError, ValueError, subprocess.CalledProcessError) as e:
        sys.exit(f"error: {a.config}: {e}")
    print(f"wrote {os.path.join(output, 'results.csv')}")
    if info["commit"] is None:
        print("warning: git is not available, so the code version is not recorded")
    elif info["changed_files"]:
        print("warning: the code has changes that are not committed; info.json lists the files")


if __name__ == "__main__":
    main()
