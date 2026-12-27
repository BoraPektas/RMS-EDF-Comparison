#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Did the Uno follow the correct schedule?

    python3 check_uno.py uno.txt

Every event must be at the right tick. The order within one tick can differ, because on
the board a job finishes slightly before the tick at which the next one is released.
"""
import os
import re
import sys

from check_trace import correct_schedule, read_taskset

EXAMPLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "example.taskset")


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: check_uno.py FILE")
    with open(sys.argv[1]) as f:
        text = f.read()
    text = text[max(text.rfind("# policy RMS"), 0):]  # if it restarted, only the last run counts
    parts = dict(re.findall(r"^# policy (RMS|EDF)$(.*?)(?=^#)", text, re.M | re.S))
    if len(parts) != 2 or "# end" not in text:
        sys.exit("WRONG: the output is not complete")
    for policy, part in parts.items():
        found = sorted(line.strip() for line in re.findall(r"^\d+,.*", part, re.M))
        correct = sorted(f"{e.time},{e.kind},{e.task},{e.job}"
                         for e in correct_schedule(read_taskset(EXAMPLE), policy))
        for line in sorted(set(found) ^ set(correct)):
            print(f"{policy}: {'not expected' if line in found else 'missing'}: {line}")
        if found != correct:
            sys.exit(f"WRONG: {policy} does not follow the correct schedule")
        print(f"OK: {policy} follows the correct schedule, all {len(found)} events")
    print("\n".join(re.findall(r"^# (compiler: .*|decision .*|preemption: .*)", text, re.M)))


if __name__ == "__main__":
    main()
