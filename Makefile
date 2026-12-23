# "make test" builds and runs every test on the PC.
CFLAGS = -std=c99 -Wall -Wextra -O2
CORE = Atmega/scheduler.c Atmega/RMS/rms.c Atmega/EDF/edf.c

.PHONY: test
test: build/test_scheduler build/simulator
	./build/test_scheduler
	python3 TestTools/test_tools.py
	python3 TestTools/test_check_trace.py
	python3 TestTools/test_simulator.py

build/test_scheduler: TestTools/test_scheduler.c $(CORE) Atmega/scheduler.h
	mkdir -p build
	$(CC) $(CFLAGS) -o $@ TestTools/test_scheduler.c $(CORE)

build/simulator: Simulator/simulator.c Simulator/taskset.c Simulator/taskset.h $(CORE) Atmega/scheduler.h
	mkdir -p build
	$(CC) $(CFLAGS) -o $@ Simulator/simulator.c Simulator/taskset.c $(CORE)
