#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Restart the Uno and save what it prints. Works the same on Linux and Windows.

    python3 read_uno.py /dev/ttyUSB0 uno.txt
    python3 read_uno.py COM3 uno.txt
"""
import sys
import time

import serial  # the pyserial package


def main():
    if len(sys.argv) != 3:
        sys.exit("usage: read_uno.py PORT FILE")
    try:
        port = serial.Serial(sys.argv[1], 115200, timeout=1)
    except serial.SerialException as e:
        sys.exit(f"error: {e}")
    with port:
        port.dtr = False  # the board restarts when this line changes from off to on
        time.sleep(0.1)
        port.reset_input_buffer()
        port.dtr = True
        data, end = b"", time.monotonic() + 15
        while b"# end" not in data and time.monotonic() < end:
            data += port.readline()
    if b"# end" not in data:
        sys.exit(f"error: the board did not finish, so {sys.argv[2]} was not changed")
    with open(sys.argv[2], "w") as f:
        f.write(data.decode("ascii", "ignore").replace("\r", ""))


if __name__ == "__main__":
    main()
