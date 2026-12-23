/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Rate-Monotonic Scheduling: the ready task with the shortest period runs.
 */
#include "../scheduler.h"

int8_t sched_pick_rms(const sched_task_t *tasks, uint8_t count, int8_t running)
{
    int8_t best = SCHED_NONE;

    (void)running; /* priorities are fixed, so the running task gets no advantage */

    for (uint8_t i = 0; i < count; i++) {
        if (tasks[i].pending == 0)
            continue;
        /* Strictly shorter, so on equal periods the lower ID found first stays. */
        if (best == SCHED_NONE || tasks[i].period < tasks[best].period)
            best = (int8_t)i;
    }
    return best;
}
