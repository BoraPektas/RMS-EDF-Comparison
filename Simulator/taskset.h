/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Reads .taskset files for the simulator. One item per line, and # starts a comment:
 *
 *     horizon <ticks>                   length of the run
 *     task <id> <C> <T>                 a periodic task; IDs are 1, 2, 3... in order
 *     once <id> <release> <C> <D>       a one-time job; IDs continue after the last task
 *     overrun <task> <job> <extra>      that job runs for C + extra ticks; after the tasks
 *
 * Times are whole ticks, and all numbers must be below 2^31.
 */
#ifndef TASKSET_H
#define TASKSET_H

#include <stdint.h>

#define MAX_TASKS 100
#define MAX_OVERRUNS 10

typedef struct {
    uint32_t C;
    uint32_t T;     /* period; for a one-time job, its deadline relative to its release */
    uint32_t first; /* release of the first job */
    int once;
} task_spec_t;

typedef struct {
    uint32_t task, job, extra; /* task and job count from 1 */
} overrun_t;

typedef struct {
    uint32_t horizon;
    int count, overrun_count;
    task_spec_t tasks[MAX_TASKS]; /* tasks[0] is task 1 */
    overrun_t overruns[MAX_OVERRUNS];
} taskset_t;

/* Prints the problem and exits if the file is not valid. */
void taskset_read(taskset_t *ts, const char *path);

/* C plus any overrun. task is an index, job counts from 1. */
uint64_t taskset_execution_time(const taskset_t *ts, int task, uint32_t job);

#endif
