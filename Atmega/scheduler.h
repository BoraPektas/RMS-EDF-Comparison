/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Scheduler interface shared by the simulator and the Uno kernel.
 * It must stay plain C99, because it also runs on a PC.
 */
#ifndef SCHEDULER_H
#define SCHEDULER_H

#include <stdint.h>

/* Ticks. Wraps around, so compare two times by their signed difference. */
typedef uint32_t sched_time_t;

typedef struct {
    sched_time_t period;   /* for a one-time job: its deadline relative to its release */
    sched_time_t deadline; /* absolute deadline of the oldest unfinished job */
    uint16_t pending;      /* released, unfinished jobs; 0 means not ready */
} sched_task_t;

#define SCHED_NONE (-1)

/* Set up a task whose first job is released at tick 0. No job is pending yet. */
void sched_init(sched_task_t *task, sched_time_t period);

/* Set up a one-time job, due deadline ticks after its release. Not pending yet. */
void sched_init_once(sched_task_t *task, sched_time_t release, sched_time_t deadline);

/* A new job of this task was released. */
void sched_release(sched_task_t *task);

/* The oldest unfinished job completed. Moves the deadline on to the next job. */
void sched_complete(sched_task_t *task);

/* Return the index of the task to run, or SCHED_NONE if none is ready.
 *
 * RMS: the shortest period runs. Equal periods: the lowest ID.
 * EDF: the earliest deadline runs. Equal deadlines: the running job continues; if none of
 *      them is running, the lowest ID.
 *
 * tasks[] is in task ID order, so index 0 is task 1.
 * running is the index of the task whose unfinished job has the processor,
 * or SCHED_NONE. */
int8_t sched_pick_rms(const sched_task_t *tasks, uint8_t count, int8_t running);
int8_t sched_pick_edf(const sched_task_t *tasks, uint8_t count, int8_t running);

/* Either of the two functions above. */
typedef int8_t (*sched_policy_t)(const sched_task_t *tasks, uint8_t count, int8_t running);

#endif
