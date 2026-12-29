/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Task table shared by both schedulers. Plain C99, no AVR code,
 * so that the simulator can use it too.
 */
#include "scheduler.h"

void sched_init(sched_task_t *task, sched_time_t period)
{
    task->period = period;
    task->deadline = period; /* job 1 is released at 0 and due at T */
    task->pending = 0;
}

void sched_init_once(sched_task_t *task, sched_time_t release, sched_time_t deadline)
{
    task->period = deadline; /* RMS ranks a one-time job by its relative deadline */
    task->deadline = release + deadline;
    task->pending = 0;
}

void sched_release(sched_task_t *task)
{
    task->pending++;
}

void sched_complete(sched_task_t *task)
{
    task->pending--;
    task->deadline += task->period; /* late or not, the next job is due one period later */
}
