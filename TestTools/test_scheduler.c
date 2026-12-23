/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Unit tests for the scheduler core (B1). Run with "make test".
 */
#include <stdio.h>
#include "../Atmega/scheduler.h"

static int failures;

#define CHECK(actual, expected) check((long)(actual), (long)(expected), #actual, __LINE__)

static void check(long actual, long expected, const char *what, int line)
{
    if (actual == expected)
        return;
    printf("line %d: %s is %ld, expected %ld\n", line, what, actual, expected);
    failures++;
}

static void test_task_table(void)
{
    sched_task_t t;

    sched_init(&t, 50);
    CHECK(t.pending, 0);
    CHECK(t.deadline, 50);
    sched_release(&t);
    sched_release(&t); /* job 1 is late, job 2 waits behind it */
    CHECK(t.pending, 2);
    CHECK(t.deadline, 50);
    sched_complete(&t);
    CHECK(t.pending, 1);
    CHECK(t.deadline, 100);
}

static void test_nothing_ready(void)
{
    sched_task_t t[2];

    sched_init(&t[0], 50);
    sched_init(&t[1], 70);
    CHECK(sched_pick_rms(t, 2, SCHED_NONE), SCHED_NONE);
    CHECK(sched_pick_edf(t, 2, SCHED_NONE), SCHED_NONE);
    sched_release(&t[1]);
    CHECK(sched_pick_rms(t, 2, SCHED_NONE), 1);
    CHECK(sched_pick_edf(t, 2, SCHED_NONE), 1);
}

/* Tick 50 of example.taskset: job 2 of task 1 (due 100) arrives while job 1 of
 * task 2 (due 70) runs. This is where the two policies differ. */
static void test_policies_differ(void)
{
    sched_task_t t[2];

    sched_init(&t[0], 50);
    sched_init(&t[1], 70);
    sched_release(&t[0]);
    sched_complete(&t[0]);
    sched_release(&t[0]);
    sched_release(&t[1]);
    CHECK(sched_pick_rms(t, 2, 1), 0);
    CHECK(sched_pick_edf(t, 2, 1), 1);
}

static void test_ties(void)
{
    sched_task_t t[3];

    for (int i = 0; i < 3; i++) {
        sched_init(&t[i], 50);
        sched_release(&t[i]);
    }
    CHECK(sched_pick_rms(t, 3, SCHED_NONE), 0);
    CHECK(sched_pick_rms(t, 3, 2), 0); /* RMS: always the lowest ID */
    CHECK(sched_pick_edf(t, 3, SCHED_NONE), 0);
    CHECK(sched_pick_edf(t, 3, 0), 0);
    CHECK(sched_pick_edf(t, 3, 1), 1); /* EDF: the running job continues */
    CHECK(sched_pick_edf(t, 3, 2), 2);
    t[1].deadline = 49; /* an earlier deadline beats the running job */
    CHECK(sched_pick_edf(t, 3, 2), 1);
}

static void test_clock_wraparound(void)
{
    sched_task_t t[2];

    sched_init(&t[0], 100);
    sched_init(&t[1], 100);
    sched_release(&t[0]);
    sched_release(&t[1]);
    t[0].deadline = 20;              /* after the clock wrapped */
    t[1].deadline = UINT32_MAX - 20; /* before it wrapped, so earlier */
    CHECK(sched_pick_edf(t, 2, SCHED_NONE), 1);
    sched_complete(&t[1]);
    sched_release(&t[1]);
    CHECK(t[1].deadline, 79);
    CHECK(sched_pick_edf(t, 2, SCHED_NONE), 0);
}

/* The two policies rank a one-time job differently: it is due later than the
 * periodic job, but its relative deadline is shorter than the period. */
static void test_one_time_job(void)
{
    sched_task_t t[2];

    sched_init(&t[0], 50);
    sched_init_once(&t[1], 30, 40);
    CHECK(t[1].pending, 0);
    CHECK(t[1].deadline, 70);
    sched_release(&t[0]);
    sched_release(&t[1]);
    CHECK(sched_pick_rms(t, 2, 0), 1);
    CHECK(sched_pick_edf(t, 2, 0), 0);
    sched_complete(&t[1]);
    CHECK(sched_pick_rms(t, 2, SCHED_NONE), 0);
}

int main(void)
{
    test_task_table();
    test_nothing_ready();
    test_policies_differ();
    test_ties();
    test_clock_wraparound();
    test_one_time_job();
    printf("scheduler core: %s\n", failures ? "FAILED" : "ok");
    return failures != 0;
}
