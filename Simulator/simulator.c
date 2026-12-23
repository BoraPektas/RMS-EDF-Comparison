/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Simulator: runs RMS or EDF on a task set, on one core (A2) or on several (A4).
 *
 *     simulator RMS example.taskset
 *     simulator EDF example.taskset out.trace
 *     simulator -m 2 EDF example.taskset
 *
 * Prints a CSV summary with one line per task and a line of totals:
 *
 *     task,released,completed,missed,preempted,response_max,response_mean
 *
 * Response times are in ticks, from release to completion, over completed jobs only.
 * They are empty when no job completed, and in the line of totals.
 *
 * With -m, scheduling is global: every core takes jobs from one shared set of ready tasks.
 *
 * The scheduler core in Atmega/ decides which task runs. This file keeps the time and
 * counts execution. It jumps from event to event, so long runs do not cost more per tick.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "../Atmega/scheduler.h"
#include "taskset.h"

typedef int8_t (*pick_fn)(const sched_task_t *tasks, uint8_t count, int8_t running);

#define NO_CORE (-1)

typedef struct {
    int core; /* the core that runs the task, or NO_CORE */
    uint32_t released, completed, missed, preempted;
    uint64_t remaining; /* execution left for the oldest unfinished job */
    uint64_t response_max, response_sum;
} state_t;

static taskset_t ts;
static sched_task_t table[MAX_TASKS];
static state_t state[MAX_TASKS];
static int cores = 1;
static FILE *trace;

static void event(uint32_t time, const char *kind, int task, uint32_t job, int core)
{
    if (trace)
        fprintf(trace, "%lu,%s,%d,%lu,%d\n", (unsigned long)time, kind, task + 1,
                (unsigned long)job, core);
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

static uint32_t next_event(uint32_t now)
{
    uint64_t next = ts.horizon;

    for (int i = 0; i < ts.count; i++) {
        if (state[i].core != NO_CORE)
            next = earlier(next, now + state[i].remaining);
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
    uint64_t response;

    s->completed++;
    event(now, "complete", i, s->completed, s->core);
    s->core = NO_CORE;
    response = now - release_time(i, s->completed);
    s->response_sum += response;
    if (response > s->response_max)
        s->response_max = response;
    sched_complete(&table[i]);
    s->remaining = taskset_execution_time(&ts, i, s->completed + 1);
}

static void release(uint32_t now, int i)
{
    if (table[i].pending == UINT16_MAX) {
        fprintf(stderr, "error: task %d has too many unfinished jobs at tick %lu\n", i + 1,
                (unsigned long)now);
        exit(1);
    }
    state[i].released++;
    event(now, "release", i, state[i].released, 0);
    sched_release(&table[i]);
}

/* Mark the tasks that should have a core now: the scheduler core's choice, then its choice
 * among the rest, and so on. */
static void choose(pick_fn pick, char *chosen)
{
    uint16_t pending[MAX_TASKS];

    for (int i = 0; i < ts.count; i++) {
        pending[i] = table[i].pending;
        chosen[i] = 0;
    }
    for (int n = 0; n < cores; n++) {
        int8_t best = SCHED_NONE;
        int asked = 0;

        /* On a tie the scheduler core prefers the running task it is told about. It takes
         * only one, so ask about each running task that has not been chosen yet. */
        for (int i = 0; i < ts.count; i++) {
            if (state[i].core == NO_CORE || chosen[i])
                continue;
            best = pick(table, (uint8_t)ts.count, (int8_t)i);
            asked = 1;
            if (best == i)
                break;
        }
        if (!asked)
            best = pick(table, (uint8_t)ts.count, SCHED_NONE);
        if (best == SCHED_NONE)
            break;
        chosen[best] = 1;
        table[best].pending = 0; /* hide it from the next choice */
    }
    for (int i = 0; i < ts.count; i++)
        table[i].pending = pending[i];
}

static int free_core(void)
{
    char used[MAX_TASKS] = {0};
    int core = 0;

    for (int i = 0; i < ts.count; i++)
        if (state[i].core != NO_CORE)
            used[state[i].core] = 1;
    while (used[core])
        core++;
    return core;
}

/* A task that keeps the processor stays on its core. Others get the lowest free core. */
static void dispatch(uint32_t now, pick_fn pick)
{
    char chosen[MAX_TASKS];

    choose(pick, chosen);
    for (int i = 0; i < ts.count; i++)
        if (state[i].core != NO_CORE && !chosen[i]) {
            state[i].preempted++;
            event(now, "preempt", i, state[i].completed + 1, state[i].core);
            state[i].core = NO_CORE;
        }
    for (int i = 0; i < ts.count; i++)
        if (state[i].core == NO_CORE && chosen[i]) {
            state[i].core = free_core();
            event(now, "run", i, state[i].completed + 1, state[i].core);
        }
}

static void simulate(pick_fn pick)
{
    uint32_t now = 0;

    for (int i = 0; i < ts.count; i++) {
        if (ts.tasks[i].once)
            sched_init_once(&table[i], ts.tasks[i].first, ts.tasks[i].T);
        else
            sched_init(&table[i], ts.tasks[i].T);
        state[i].remaining = taskset_execution_time(&ts, i, 1);
        state[i].core = NO_CORE;
    }

    /* The order of events within a tick is fixed in SPEC.md. */
    for (;;) {
        for (int i = 0; i < ts.count; i++)
            if (state[i].core != NO_CORE && state[i].remaining == 0)
                complete(now, i);
        for (int i = 0; i < ts.count; i++)
            if (state[i].released > state[i].completed && newest_deadline(i) == now) {
                state[i].missed++;
                event(now, "miss", i, state[i].released, 0);
            }
        if (now == ts.horizon)
            break;
        for (int i = 0; i < ts.count; i++)
            if (has_next_release(i) && release_time(i, state[i].released + 1) == now)
                release(now, i);

        dispatch(now, pick);

        uint32_t then = next_event(now);
        for (int i = 0; i < ts.count; i++)
            if (state[i].core != NO_CORE)
                state[i].remaining -= then - now;
        now = then;
    }
}

static void print_summary(void)
{
    state_t total = {0};

    printf("task,released,completed,missed,preempted,response_max,response_mean\n");
    for (int i = 0; i < ts.count; i++) {
        const state_t *s = &state[i];
        printf("%d,%lu,%lu,%lu,%lu,", i + 1, (unsigned long)s->released,
               (unsigned long)s->completed, (unsigned long)s->missed,
               (unsigned long)s->preempted);
        if (s->completed > 0)
            printf("%lu,%.3f\n", (unsigned long)s->response_max,
                   (double)s->response_sum / s->completed);
        else
            printf(",\n");
        total.released += s->released;
        total.completed += s->completed;
        total.missed += s->missed;
        total.preempted += s->preempted;
    }
    printf("all,%lu,%lu,%lu,%lu,,\n", (unsigned long)total.released,
           (unsigned long)total.completed, (unsigned long)total.missed,
           (unsigned long)total.preempted);
}

static const char *file_name(const char *path)
{
    const char *name = path;

    for (; *path; path++)
        if (*path == '/' || *path == '\\')
            name = path + 1;
    return name;
}

int main(int argc, char **argv)
{
    pick_fn pick = NULL;

    if (argc > 2 && strcmp(argv[1], "-m") == 0) {
        char *end;
        long m = strtol(argv[2], &end, 10);

        if (*end != '\0' || m < 1 || m > MAX_TASKS) {
            fprintf(stderr, "error: the number of cores must be from 1 to %d\n", MAX_TASKS);
            return 2;
        }
        cores = (int)m;
        argc -= 2;
        argv += 2;
    }
    if (argc == 3 || argc == 4) {
        if (strcmp(argv[1], "RMS") == 0)
            pick = sched_pick_rms;
        else if (strcmp(argv[1], "EDF") == 0)
            pick = sched_pick_edf;
    }
    if (!pick) {
        fprintf(stderr, "usage: simulator [-m CORES] RMS|EDF FILE.taskset [OUTPUT.trace]\n");
        return 2;
    }

    taskset_read(&ts, argv[2]);
    if (argc == 4) {
        trace = fopen(argv[3], "w");
        if (!trace) {
            fprintf(stderr, "error: %s: cannot write the file\n", argv[3]);
            return 1;
        }
        fprintf(trace, "# taskset %s\n# policy %s\n", file_name(argv[2]), argv[1]);
        if (cores > 1)
            fprintf(trace, "# cores %d\n", cores);
        fprintf(trace, "time,event,task,job,core\n");
    }

    simulate(pick);

    if (trace) {
        int failed = ferror(trace);
        if (fclose(trace) != 0 || failed) {
            fprintf(stderr, "error: %s: cannot write the file\n", argv[3]);
            return 1;
        }
    }
    print_summary();
    free(ts.overruns);
    return 0;
}
