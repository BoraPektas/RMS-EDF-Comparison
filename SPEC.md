# Shared formats and scheduling rules

Every tool in this project follows this file: the simulator, the Uno kernel, the
task set generator and the trace checker. Changing a rule here changes the
results, so agree on a change before making it.

## Folder layout

| Folder | Contents |
| --- | --- |
| `Simulator/` | Single-core and multicore simulators |
| `TestTools/` | Task set generator, schedulability tests, trace checker, board tools, experiment runner, plots, and the example files |
| `Atmega/` | `scheduler.h`, and the task table code that both schedulers share |
| `Atmega/RMS/`, `Atmega/EDF/` | One selection rule each |
| `Atmega/Kernel/` | Timer, context switch, stacks, workload and measurement |

The simulator compiles the scheduler code from `Atmega/`, so that both platforms run the same
code. **Only `Atmega/Kernel/` may use AVR headers, registers or assembly.** Everything else in
`Atmega/` must be plain C99 that also compiles on a PC.

## Board

Uno-compatible board (not an original Arduino) with an Atmel ATmega328P: 2 KB SRAM, 32 KB flash.
The clock is assumed to be 16 MHz, as on the original Uno, until it has been checked on the board.

## Build settings

- PC: `gcc -std=c99 -Wall -Wextra -O2`
- Board: `avr-gcc -std=c99 -Wall -Wextra -O2 -mmcu=atmega328p -DF_CPU=16000000UL`

`make test` builds and runs all tests on the PC. The Python tools need Python 3.7 or later, and
`schedulability.py` also needs NumPy.

`make test-board` builds the board firmware and tests it on a simulated ATmega328P. It needs
`avr-gcc`, `avr-libc` and `simavr`.

Use the same optimization level for every measurement, and report it with the results.

## Running the simulator

    make build/simulator
    build/simulator RMS TestTools/example.taskset rms.trace

This prints a summary per task and writes the trace, which is optional. The simulator shows the ideal
schedule: scheduling and switching take no time. `make test-board` uses `simavr` instead, which runs the
real firmware on a simulated chip, so its traces include the kernel's own work.

The two differ where a job ideally finishes exactly at a release or a deadline. On the Uno it finishes
slightly later, which can add a miss or a preemption, and that delay can carry over to later jobs.

`build/simulator -m 2 RMS FILE` runs the same task set on 2 cores.

## Running an experiment

    python3 TestTools/experiment.py TestTools/experiments/preemptions_load.json

One command builds the simulator, makes the task sets, runs them all and writes `results/<name>/`:
`results.csv` with the raw results, and `info.json` with the configuration, seed and code version. The
same configuration and code always give the same `results.csv`. `experiment.py` describes the
configuration file.

## Running on the Uno

    make flash FIRMWARE=example_rms PORT=/dev/ttyUSB0
    stty -F /dev/ttyUSB0 115200 raw -echo
    timeout 10 cat /dev/ttyUSB0 > uno_rms.trace
    python3 TestTools/check_trace.py --board TestTools/example.taskset uno_rms.trace

Opening the port restarts the board, so the whole trace is captured. If uploading fails, try
`BAUD=57600`, which older bootloaders use. The top of the `Makefile` lists the other firmwares.

Kernel limits: 8 tasks, execution times up to 65,535 ticks, and ticks from 500 to 4,096
microseconds (`KERNEL_TICK_US`).

A job runs for exactly `C` ticks of processor time, and the kernel's own work comes on top. On the
Uno, a job that would finish exactly at its deadline is therefore late.

## Model

- Tasks are independent, periodic and preemptive. The first job of every periodic task is released
  at tick 0.
- `C` is the execution time and `T` is the period. The deadline equals the period.
- Job `k` of a task (counting from 1) is released at `(k-1)*T` and is due at `k*T`.
- A task set can also contain one-time jobs. Each is released once, at a tick of its own, and is due
  `D` ticks later. In traces it counts as a task with a single job.
- Time is a whole number of ticks. Each task set file says how long a tick is.

## Scheduling rules

1. **RMS:** the ready task with the shortest period runs. Equal periods: the lowest
   task ID runs. This order never changes during a run. A one-time job has no period, so its
   relative deadline `D` is used instead.
2. **EDF:** the ready job with the earliest absolute deadline runs. Equal deadlines: the
   running job continues; if none of them is running, the lowest task ID runs.
3. **Late jobs continue.** A job that misses its deadline keeps running until it is done and
   keeps its original deadline. Jobs of the same task run in release order.
4. **A miss** is a job that is unfinished at its deadline. Finishing exactly at the
   deadline is on time. Each late job is reported once, at its deadline.
5. **A preemption** is a started, unfinished job losing the processor to another job.
   Switching after a job completes is not a preemption.

### Several cores

Scheduling is global. On `m` cores the rules above choose the first `m` ready tasks instead of one:

- A task never runs on two cores at once, so its jobs still run one after another.
- EDF, equal deadlines: tasks that are already running go first, then the lowest task ID.
- A task that keeps running stays on its core. The others get the lowest free core, in task ID order.
- Moving to another core takes no time.

### Order of events within one tick

The simulator handles events at the same tick in this order:

`complete`, `miss`, `release`, then the scheduling decision (`preempt`, `run`).

Events of the same kind are ordered by task ID. On the Uno, events can fall between ticks, so
the order of lines in its trace is the order in which they happened.

## Task set file (`.taskset`)

Plain text, one item per line. `#` starts a comment.

| Line | Meaning |
| --- | --- |
| `tick_us <n>` | Length of one tick in microseconds. The simulator ignores it. |
| `horizon <ticks>` | Length of the run |
| `task <id> <C> <T>` | One periodic task. IDs are 1, 2, 3... in order |
| `once <id> <release> <C> <D>` | Optional. A one-time job, due `D` ticks after its release. IDs continue after the last `task` |
| `overrun <task> <job> <extra>` | Optional. That job runs for `C + extra` ticks |

The scheduler is not part of the file. The same file is run once with RMS and once with EDF.
Generated files record the generator's settings and seed in comments.

## Trace file (`.trace`)

CSV with a header line. Comment lines at the top name the task set and the policy.

`time,event,task,job,core`

| Event | Meaning |
| --- | --- |
| `release` | The job becomes ready |
| `run` | The job gets the processor, for the first time or again |
| `preempt` | The job loses the processor before finishing |
| `complete` | The job finishes |
| `miss` | The job is unfinished at its deadline |

- `core` is 0 except in multicore runs. For `release` and `miss` it is always 0.
- On the Uno, `time` is rounded down to a whole tick.
- `check_trace.py --board` therefore allows one tick of difference, and does not check execution
  times or the order of events within a tick.
- A run covers ticks 0 to `horizon`. At the horizon itself, only `complete` and `miss` are recorded.

## Scheduler interface

`Atmega/scheduler.h` declares the only scheduling code the simulator and the Uno share. That code decides
which task runs. It does not keep time, count execution or switch contexts; its caller does.

Both policies scan all tasks and compare values of the same width. The trace checker must not use it.

## Example

`TestTools/example.taskset` has two tasks at 97.1% load. The expected traces are `example_rms.trace` and
`example_edf.trace` in the same folder, covering one full 350-tick cycle.

| | RMS | EDF |
| --- | --- | --- |
| Deadline misses | 1 (task 2, job 1, at tick 70) | 0 |
| Preemptions | 5 | 1 |
