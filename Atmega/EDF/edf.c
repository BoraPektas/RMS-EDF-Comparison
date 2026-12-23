/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Earliest Deadline First: the ready job with the earliest absolute deadline runs.
 */
#include "../scheduler.h"

int8_t sched_pick_edf(const sched_task_t *tasks, uint8_t count, int8_t running)
{
    int8_t best = SCHED_NONE;

    for (uint8_t i = 0; i < count; i++) {
        if (tasks[i].pending == 0)
            continue;
        if (best == SCHED_NONE) {
            best = (int8_t)i;
            continue;
        }
        /* The clock wraps around, so a deadline is earlier when the unsigned
         * difference is "negative", meaning in the upper half of the range. */
        sched_time_t diff = tasks[i].deadline - tasks[best].deadline;
        if (diff > INT32_MAX || (diff == 0 && (int8_t)i == running))
            best = (int8_t)i;
    }
    return best;
}
