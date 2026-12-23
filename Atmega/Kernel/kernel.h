/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Preemptive kernel for the ATmega328P (B2). It runs one task set under one policy,
 * following the rules in SPEC.md. Every task has its own stack.
 */
#ifndef KERNEL_H
#define KERNEL_H

#include <stdbool.h>
#include <stdint.h>
#include "../scheduler.h"

#ifndef KERNEL_TICK_US
#define KERNEL_TICK_US 1000
#endif
#define KERNEL_TICK_CYCLES (F_CPU / 1000000UL * KERNEL_TICK_US)

#ifndef KERNEL_MAX_TASKS
#define KERNEL_MAX_TASKS 8
#endif

/* Bytes per task. A saved context takes 35 of them. */
#ifndef KERNEL_STACK_SIZE
#define KERNEL_STACK_SIZE 64
#endif

typedef struct {
    uint16_t C;           /* execution time in ticks */
    sched_time_t T;       /* period; for a one-time job, its relative deadline D */
    sched_time_t release; /* one-time jobs only: when it is released */
    bool once;
} kernel_task_t;

typedef struct {
    uint8_t task; /* index, so 0 is task 1 */
    uint16_t job; /* counting from 1 */
    uint16_t extra;
} kernel_overrun_t;

typedef struct {
    const kernel_task_t *tasks;
    uint8_t task_count; /* at most KERNEL_MAX_TASKS */
    const kernel_overrun_t *overruns;
    uint8_t overrun_count;
    sched_time_t horizon;
} kernel_taskset_t;

typedef int8_t (*kernel_policy_t)(const sched_task_t *tasks, uint8_t count, int8_t running);

/* Run the task set from tick 0 to its horizon, then return. Interrupts are off afterwards. */
void kernel_run(const kernel_taskset_t *set, kernel_policy_t policy);

/* Ticks since the run started, rounded down. */
sched_time_t kernel_time(void);

/* Bytes of a task's stack that the last run never used. 0 means it may have overflowed. */
uint8_t kernel_unused_stack(uint8_t task);

enum { KERNEL_COMPLETE, KERNEL_MISS, KERNEL_RELEASE, KERNEL_PREEMPT, KERNEL_RUN };

/* The firmware provides this. The kernel calls it for every trace event, with
 * interrupts off, so it must be short. task is an index. */
void kernel_event(uint8_t event, uint8_t task);

#endif
