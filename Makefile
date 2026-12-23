# make test         run the PC tests
# make test-board   run the board tests on a simulated ATmega328P (needs avr-gcc and simavr)
# make flash FIRMWARE=example_rms PORT=/dev/ttyUSB0
#                   put one firmware on the Uno (needs avr-gcc and avrdude)
# Firmwares: example_rms, example_edf, test_workload, test_kernel

CFLAGS = -std=c99 -Wall -Wextra -O2
CORE = Atmega/scheduler.c Atmega/RMS/rms.c Atmega/EDF/edf.c

<<<<<<< HEAD
AVR_CFLAGS = $(CFLAGS) -mmcu=atmega328p -DF_CPU=16000000UL
KERNEL = Atmega/Kernel/kernel.c Atmega/Kernel/serial.c $(CORE)
WORKLOAD = Atmega/Kernel/workload.c
HEADERS = Atmega/scheduler.h $(wildcard Atmega/Kernel/*.h)
SIMULATE = Atmega/Kernel/simulate.sh

FIRMWARE = example_rms
PORT = /dev/ttyUSB0
BAUD = 115200

.PHONY: test test-board flash

test: build/test_scheduler
=======
.PHONY: test
test: build/test_scheduler build/simulator
>>>>>>> origin/simulator
	./build/test_scheduler
	python3 TestTools/test_tools.py
	python3 TestTools/test_check_trace.py
	python3 TestTools/test_simulator.py

build/test_scheduler: TestTools/test_scheduler.c $(CORE) Atmega/scheduler.h | build
	$(CC) $(CFLAGS) -o $@ TestTools/test_scheduler.c $(CORE)

<<<<<<< HEAD
test-board: build/test_workload.elf build/test_kernel.elf build/example_rms.elf build/example_edf.elf
	sh $(SIMULATE) build/test_workload.elf | tee build/test_workload.txt
	grep -q 'workload: ok' build/test_workload.txt
	sh $(SIMULATE) build/test_kernel.elf | tee build/test_kernel.txt
	grep -q 'kernel: ok' build/test_kernel.txt
	sh $(SIMULATE) build/example_rms.elf > build/example_rms.trace
	python3 TestTools/check_trace.py --board TestTools/example.taskset build/example_rms.trace
	sh $(SIMULATE) build/example_edf.elf > build/example_edf.trace
	python3 TestTools/check_trace.py --board TestTools/example.taskset build/example_edf.trace

build/example_rms.elf: Atmega/Kernel/example.c $(KERNEL) $(WORKLOAD) $(HEADERS) | build
	avr-gcc $(AVR_CFLAGS) -o $@ $(filter %.c,$^)

build/example_edf.elf: Atmega/Kernel/example.c $(KERNEL) $(WORKLOAD) $(HEADERS) | build
	avr-gcc $(AVR_CFLAGS) -DUSE_EDF -o $@ $(filter %.c,$^)

build/test_workload.elf: Atmega/Kernel/test_workload.c Atmega/Kernel/serial.c $(WORKLOAD) $(HEADERS) | build
	avr-gcc $(AVR_CFLAGS) -o $@ $(filter %.c,$^)

# The register check needs more stack than the normal workload, and replaces it.
build/test_kernel.elf: Atmega/Kernel/test_kernel.c $(KERNEL) $(HEADERS) | build
	avr-gcc $(AVR_CFLAGS) -DKERNEL_STACK_SIZE=96 -o $@ $(filter %.c,$^)

build/%.hex: build/%.elf
	avr-objcopy -O ihex -R .eeprom $< $@

flash: build/$(FIRMWARE).hex
	avrdude -c arduino -p m328p -P $(PORT) -b $(BAUD) -U flash:w:$<:i

build:
	mkdir -p build
=======
build/simulator: Simulator/simulator.c Simulator/taskset.c Simulator/taskset.h $(CORE) Atmega/scheduler.h
	mkdir -p build
	$(CC) $(CFLAGS) -o $@ Simulator/simulator.c Simulator/taskset.c $(CORE)
>>>>>>> origin/simulator
