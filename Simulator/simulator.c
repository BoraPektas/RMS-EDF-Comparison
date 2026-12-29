/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Simulator: runs RMS or EDF on a task set.
 *
 *     simulator RMS example.taskset
 *     simulator EDF example.taskset out.trace
 *
 * Prints a CSV summary with one line per task and a line of totals:
 *
 *     task,released,completed,missed,preempted
 *
 * The scheduler core in Atmega/ decides which task runs. This file keeps the time and
 * counts execution. It jumps from event to event, so long runs do not cost more per tick.
 *
 * Rules:
 *   - The first job of each task is released at 0. Job k is released at (k - 1) * T and is
 *     due at k * T. A one-time job is released once and is due D ticks later.
 *   - A late job continues until it is done. Jobs of one task run in release order.
 *   - Miss: a job is unfinished at its deadline. Finishing exactly at the deadline is on time.
 *   - Preemption: a started, unfinished job loses the processor to another job.
 *
 * The trace is a CSV file with the columns time,event,task,job. Within one tick, the events
 * are in this order: complete, miss, release, preempt, run.
 */
#include <stdio.h>
#include <string.h>

#include "../Atmega/scheduler.h"
#include "taskset.h"

typedef struct {
    uint32_t released, completed, missed, preempted;
    uint64_t remaining; /* execution left for the oldest unfinished job */
} state_t;

static taskset_t ts;
static sched_task_t table[MAX_TASKS];
static state_t state[MAX_TASKS];
static FILE *trace;

static void event(uint32_t time, const char *kind, int task, uint32_t job)
{
    if (trace)
        fprintf(trace, "%lu,%s,%d,%lu\n", (unsigned long)time, kind, task + 1, (unsigned long)job);
}

/* 64 bits, because the job after the last one can lie beyond the 32-bit range. */
static uint64_t release_time(int i, uint32_t job)
{
    return ts.tasks[i].first + (uint64_t)(job - 1) * ts.tasks[i].T;
}

static int has_next_release(int i)
{
    return !ts.tasks[i].once || state[i].released == 0;
}

/* Deadline of the newest job. Every older job is due no later than the newest one's release,
 * so its deadline has been handled already. */
static uint64_t newest_deadline(int i)
{
    return release_time(i, state[i].released) + ts.tasks[i].T;
}

static uint64_t earlier(uint64_t a, uint64_t b)
{
    return a < b ? a : b;
}

static uint32_t next_event(uint32_t now, int running)
{
    uint64_t next = ts.horizon;

    if (running != SCHED_NONE)
        next = earlier(next, now + state[running].remaining);
    for (int i = 0; i < ts.count; i++) {
        if (has_next_release(i))
            next = earlier(next, release_time(i, state[i].released + 1));
        if (state[i].released > state[i].completed && newest_deadline(i) > now)
            next = earlier(next, newest_deadline(i));
    }
    return (uint32_t)next;
}

static void complete(uint32_t now, int i)
{
    state_t *s = &state[i];

    s->completed++;
    event(now, "complete", i, s->completed);
    sched_complete(&table[i]);
    s->remaining = taskset_execution_time(&ts, i, s->completed + 1);
}

static void release(uint32_t now, int i)
{
    state[i].released++;
    event(now, "release", i, state[i].released);
    sched_release(&table[i]);
}

static void simulate(sched_policy_t policy)
{
    uint32_t now = 0;
    int8_t running = SCHED_NONE;

    for (int i = 0; i < ts.count; i++) {
        if (ts.tasks[i].once)
            sched_init_once(&table[i], ts.tasks[i].first, ts.tasks[i].T);
        else
            sched_init(&table[i], ts.tasks[i].T);
        state[i].remaining = taskset_execution_time(&ts, i, 1);
    }

    /* Each round handles one tick, with the events in the order given above. */
    for (;;) {
        if (running != SCHED_NONE && state[running].remaining == 0) {
            complete(now, running);
            running = SCHED_NONE;
        }
        for (int i = 0; i < ts.count; i++)
            if (state[i].released > state[i].completed && newest_deadline(i) == now) {
                state[i].missed++;
                event(now, "miss", i, state[i].released);
            }
        if (now == ts.horizon)
            break;
        for (int i = 0; i < ts.count; i++)
            if (has_next_release(i) && release_time(i, state[i].released + 1) == now)
                release(now, i);

        int8_t next = policy(table, (uint8_t)ts.count, running);
        if (next != running) {
            if (running != SCHED_NONE) {
                state[running].preempted++;
                event(now, "preempt", running, state[running].completed + 1);
            }
            event(now, "run", next, state[next].completed + 1);
            running = next;
        }

        uint32_t then = next_event(now, running);
        if (running != SCHED_NONE)
            state[running].remaining -= then - now;
        now = then;
    }
}

static void print_summary(void)
{
    state_t total = {0};

    printf("task,released,completed,missed,preempted\n");
    for (int i = 0; i < ts.count; i++) {
        const state_t *s = &state[i];
        printf("%d,%lu,%lu,%lu,%lu\n", i + 1, (unsigned long)s->released,
               (unsigned long)s->completed, (unsigned long)s->missed,
               (unsigned long)s->preempted);
        total.released += s->released;
        total.completed += s->completed;
        total.missed += s->missed;
        total.preempted += s->preempted;
    }
    printf("all,%lu,%lu,%lu,%lu\n", (unsigned long)total.released,
           (unsigned long)total.completed, (unsigned long)total.missed,
           (unsigned long)total.preempted);
}

int main(int argc, char **argv)
{
    sched_policy_t policy = NULL;

    if (argc == 3 || argc == 4) {
        if (strcmp(argv[1], "RMS") == 0)
            policy = sched_pick_rms;
        else if (strcmp(argv[1], "EDF") == 0)
            policy = sched_pick_edf;
    }
    if (!policy) {
        fprintf(stderr, "usage: simulator RMS|EDF FILE.taskset [OUTPUT.trace]\n");
        return 2;
    }

    taskset_read(&ts, argv[2]);
    if (argc == 4) {
        trace = fopen(argv[3], "w");
        if (!trace) {
            fprintf(stderr, "error: %s: cannot write the file\n", argv[3]);
            return 1;
        }
        fprintf(trace, "# policy %s\ntime,event,task,job\n", argv[1]);
    }

    simulate(policy);

    if (trace)
        fclose(trace);
    print_summary();
    return 0;
}
