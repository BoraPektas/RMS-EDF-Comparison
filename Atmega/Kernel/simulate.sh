#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Run a firmware on a simulated ATmega328P and print what it sends to the serial port.
# simavr colors each line, ends it with a dot, and adds its own messages: remove those.
esc=$(printf '\033')
timeout 300 simavr -m atmega328p -f 16000000 "$1" 2>&1 |
    sed -n "s/^\($esc\[0m\)*$esc\[32m\(.*\)\.\$/\2/p"
