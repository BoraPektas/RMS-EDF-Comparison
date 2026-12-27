# make test                      run all tests on the PC
# make uno PORT=/dev/ttyUSB0     run the experiment on the Uno, and check the result
#                                (on Windows: PORT=COM3 or similar)
# make experiments               run all simulator experiments with 1000 task sets per point
# make demo                      the same with 20 task sets, for a live demonstration
# make verdicts                  repeat only the verdicts and figures, from the saved numbers
# make simulated-uno             the same on a simulated chip (needs avr-gcc and simavr)

CC = gcc
CFLAGS = -std=c99 -Wall -Wextra -O2
CORE = Atmega/scheduler.c Atmega/RMS/rms.c Atmega/EDF/edf.c
KERNEL = Atmega/Kernel/main.c Atmega/Kernel/kernel.c

PORT = /dev/ttyUSB0
BAUD = 115200

.PHONY: test uno simulated-uno experiments demo verdicts

test: build/test_scheduler build/simulator
	./build/test_scheduler
	python3 TestTools/test_tools.py
	python3 TestTools/test_check_trace.py
	python3 TestTools/test_simulator.py
	python3 TestTools/test_experiments.py

build/test_scheduler: TestTools/test_scheduler.c $(CORE) Atmega/scheduler.h | build
	$(CC) $(CFLAGS) -o $@ TestTools/test_scheduler.c $(CORE)

build/simulator: Simulator/simulator.c Simulator/taskset.c Simulator/taskset.h $(CORE) Atmega/scheduler.h | build
	$(CC) $(CFLAGS) -o $@ Simulator/simulator.c Simulator/taskset.c $(CORE)

experiments: build/simulator
	python3 TestTools/experiments.py 1000 results
	python3 TestTools/results.py results uno.txt

demo: build/simulator
	python3 TestTools/experiments.py 20 build/demo
	python3 TestTools/results.py build/demo uno.txt

verdicts:
	python3 TestTools/results.py results uno.txt

uno: build/uno.hex
	avrdude -c arduino -p m328p -P $(PORT) -b $(BAUD) -U flash:w:$<:i
	python3 TestTools/read_uno.py $(PORT) uno.txt
	python3 TestTools/check_uno.py uno.txt
	python3 TestTools/draw_schedule.py build/uno.png uno.txt

# simavr colors each line and ends it with a dot. sed removes that and its other messages.
simulated-uno: build/uno.elf
	simavr -m atmega328p -f 16000000 $< 2>&1 | \
		sed -n 's/^\(\x1b\[0m\)*\x1b\[32m\(.*\)\.$$/\2/p' > build/simulated_uno.txt
	python3 TestTools/check_uno.py build/simulated_uno.txt

build/uno.elf: $(KERNEL) $(CORE) Atmega/Kernel/kernel.h Atmega/scheduler.h | build
	avr-gcc $(CFLAGS) -mmcu=atmega328p -DF_CPU=16000000UL -o $@ $(KERNEL) $(CORE)

build/uno.hex: build/uno.elf
	avr-objcopy -O ihex -R .eeprom $< $@

build:
	mkdir -p build
