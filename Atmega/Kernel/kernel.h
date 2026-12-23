/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * A small preemptive kernel for the ATmega328P. It runs one task set until its horizon.
 */
#ifndef KERNEL_H
#define KERNEL_H

#include <stdbool.h>
#include <stdint.h>
#include "../scheduler.h"

/* One tick is 4 ms: long enough for the kernel's own work to be small in comparison. */
#define TICK_CYCLES 64000

/* A job of C ticks is busy for a little less, so that C also covers the kernel's work.
 * Liu & Layland (1973) define C the same way. */
#define ALLOWANCE_CYCLES 3000

#define MAX_TASKS 8

typedef struct {
    uint16_t C, T;  /* execution time and period in ticks */
    uint16_t first; /* release of the first job */
} task_t;

enum { COMPLETE, MISS, RELEASE, PREEMPT, RUN };

typedef struct {
    uint8_t event, task;
    uint16_t time;
} log_entry_t;

#define LOG_SIZE 100
extern log_entry_t event_log[LOG_SIZE];
extern uint8_t log_count;
extern bool logging; /* off while the cost of a preemption is measured */

typedef int8_t (*policy_t)(const sched_task_t *tasks, uint8_t count, int8_t running);

void kernel_run(const task_t *tasks, uint8_t count, uint16_t horizon, policy_t policy);

/* Cycles from tick 0 to the last completion in the previous run. */
extern uint32_t last_completion;

#endif
