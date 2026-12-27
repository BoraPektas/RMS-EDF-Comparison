# How the project works

Everything here follows the same rules, so that the results can be compared.

## What is where

| File | What it does |
| --- | --- |
| `Atmega/scheduler.c`, `RMS/rms.c`, `EDF/edf.c` | The two algorithms. The simulator and the Uno both use this code |
| `Atmega/Kernel/kernel.c` | Runs a task set on the Uno |
| `Atmega/Kernel/main.c` | The Uno experiment: two traces and three costs |
| `Simulator/` | Calculates the ideal schedule of a task set |
| `TestTools/taskset.py`, `generate.py` | Read, write and generate task sets |
| `TestTools/schedulability.py` | Predicts deadline misses with formulas |
| `TestTools/check_trace.py`, `check_uno.py` | Check traces of the simulator and of the Uno |
| `TestTools/read_uno.py` | Restarts the Uno and saves what it prints |
| `TestTools/experiments.py` | Runs all simulator experiments and saves the raw numbers |
| `TestTools/results.py` | Turns the raw numbers into verdicts, figures and a web page, `report.html` |
| `TestTools/draw_schedule.py` | Draws the schedules of the Uno or the simulator |
| `results/`, `uno.txt` | The numbers, verdicts and figures of the paper |

Only `Atmega/Kernel/` may contain code for the AVR chip. The rest of `Atmega/` also runs on a PC.

## Commands

| Command | What it does | Time |
| --- | --- | --- |
| `make test` | Tests the programs themselves | seconds |
| `make demo` | All simulator experiments, small: 20 task sets per point. Open `build/demo/report.html` | under a minute |
| `make experiments` | The same with 1,000 task sets per point, saved in `results/` | about 10 minutes |
| `make verdicts` | Verdicts and figures again, from the saved numbers | seconds |
| `make uno PORT=/dev/ttyUSB0` | The Uno experiment, saved in `uno.txt`, checked, and drawn in `build/uno.png` | seconds |

If uploading to the Uno fails, try `BAUD=57600`. One schedule can also be run by hand:

    build/simulator RMS TestTools/example.taskset rms.trace

## Setting up a computer

**Linux:** install `gcc`, `make`, `avr-gcc`, `avr-libc`, `avrdude`, and the Python packages `numpy`,
`matplotlib` and `pyserial`.

**Windows:** install MSYS2 from msys2.org, open its **UCRT64** terminal, and run this once:

    pacman -Syu
    pacman -S git make mingw-w64-ucrt-x86_64-{gcc,avr-gcc,avr-libc,avrdude} \
              mingw-w64-ucrt-x86_64-python{,-numpy,-matplotlib,-pyserial}

If the terminal closes after the first line, open it again and run the second. All commands above then
work in that terminal. The port is called `COM3` or similar; Device Manager shows the number. If no port
appears, the board needs a driver for its USB chip (often CH340).

`make simulated-uno` needs simavr and is for Linux only.

## Tasks

- Tasks are periodic, independent and preemptive. The first job of each is released at tick 0.
- `C` is the execution time and `T` is the period. The deadline equals the period.
- Job `k` (counting from 1) is released at `(k-1)*T` and is due at `k*T`.
- A one-time job is released once, at a tick of its own, and is due `D` ticks later.
- Time is a whole number of ticks.

## Rules

1. **RMS:** the ready task with the shortest period runs. Equal periods: the lowest ID. A one-time job
   has no period, so `D` is used.
2. **EDF:** the ready job with the earliest deadline runs. Equal deadlines: the running job continues;
   if none of them is running, the lowest ID.
3. **Late jobs continue** until they are done. Jobs of the same task run in release order.
4. **A miss** is a job that is unfinished at its deadline. Finishing exactly at the deadline is on time.
5. **A preemption** is a started, unfinished job losing the processor to another job.

Within one tick, events happen in this order: `complete`, `miss`, `release`, then `preempt` and `run`.

## Two side checks

- **Rounding (3.3):** the task sets of Buttazzo's setup again, with all times rounded to whole units.
  Rounding changes their load, so two more versions separate the two effects: whole units with the load
  kept, and fine times with the changed load.
- **Ready tasks (3.4):** how many tasks have unfinished work each time a job is released or finished.

## Files

A `.taskset` file has one item per line, and `#` starts a comment:

| Line | Meaning |
| --- | --- |
| `tick_us <n>` | Length of a tick in microseconds, for information only |
| `horizon <ticks>` | Length of the run |
| `task <id> <C> <T>` | A periodic task. IDs are 1, 2, 3... in order |
| `once <id> <release> <C> <D>` | A one-time job. IDs continue after the last `task` |
| `overrun <task> <job> <extra>` | That job runs for `C + extra` ticks |

A `.trace` file is CSV with the columns `time,event,task,job,core`. The events are `release`, `run`,
`preempt`, `complete` and `miss`. `core` is always 0.

## On the Uno

The board is Uno-compatible (not an original Arduino), with an Atmel ATmega328P at 16 MHz.

**A job is a function call.** When the timer releases a job that goes first, the interrupt calls it on
top of the job it interrupted. That is enough, because a preempted job never continues before the one
that preempted it has finished.

**`C` includes the kernel's own work,** as in Liu & Layland (1973). A tick is 4 ms, and a job is busy for
3,000 cycles (0.19 ms) less than `C` ticks to leave room for it.

**Compilers.** The cycle counts depend on the version of avr-gcc, so the Uno prints it. Compare or quote
only numbers from the same version. The schedules do not depend on it.

**Costs.** `main.c` measures the average cost of one decision with 2 to 10 ready tasks, and the
extra time that a preemption takes. A job needs about two decisions, at its release and its completion.
With the preemption counts of the simulator, this shows how expensive a preemption must be before EDF
saves time:

    extra cost of an EDF decision * 2 * jobs / preemptions that EDF avoids
