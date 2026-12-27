/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * The one case that the simulator tests never reach: the tick counter starts again at 0.
 */
#include <stdio.h>
#include "../Atmega/scheduler.h"

int main(void)
{
    sched_task_t t[2];

    sched_init(&t[0], 100);
    sched_init(&t[1], 100);
    sched_release(&t[0]);
    sched_release(&t[1]);
    t[0].deadline = 20;              /* after the counter started again */
    t[1].deadline = UINT32_MAX - 20; /* before that, so earlier */
    if (sched_pick_edf(t, 2, SCHED_NONE) != 1) {
        printf("scheduler core: FAILED\n");
        return 1;
    }
    printf("scheduler core: ok\n");
    return 0;
}
