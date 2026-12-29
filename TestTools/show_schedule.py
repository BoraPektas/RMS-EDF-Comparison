#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Show schedules in the terminal, two characters per tick. For the live demonstration.

    python3 show_schedule.py TITLE uno.txt
    python3 show_schedule.py TITLE rms.trace edf.trace
"""
import sys

from draw_schedule import pieces, read

CELL = 2  # characters per tick
BLUE, YELLOW, RED, GRAY = "\033[48;5;33m", "\033[48;5;178m", "\033[48;5;160m", "\033[90m"
RESET = "\033[0m"


def picture(schedules):
    lines = []
    for policy, events in schedules:
        end = max(e[0] for e in events)
        lines += [policy]
        for task in range(1, max(e[2] for e in events) + 1):
            row = [GRAY + "·" + " " * (CELL - 1)] * end
            for i, start, stop, late in pieces(events):
                if i == task:
                    color = RED if late else (BLUE, YELLOW)[(task - 1) % 2]
                    row[start:stop] = [color + " " * CELL] * (stop - start)
            lines.append(f"Görev {task}  " + "".join(cell + RESET for cell in row))
        lines.append(" " * 9 + "".join(f"{t:<{5 * CELL}}" for t in range(0, end, 5)).rstrip() + "\n")
    return "\n".join(lines)


def main():
    if len(sys.argv) < 3:
        sys.exit("usage: show_schedule.py TITLE FILE...")
    schedules = dict(read(sys.argv[2:]))  # if the board restarted, only the last run counts
    if not schedules:
        sys.exit("error: no schedule found")
    sys.stdout.reconfigure(encoding="utf-8")  # Windows may use another one
    print(f"\n{sys.argv[1]}\n{picture(schedules.items())}")
    print("Kırmızı: teslim tarihinden sonra çalışma\n")


if __name__ == "__main__":
    main()
