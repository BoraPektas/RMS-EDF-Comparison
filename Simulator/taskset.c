/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "taskset.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* Add one line of the file to ts. Returns 0 if the line is not valid. */
static int read_line(taskset_t *ts, const char *line)
{
    char key[10];
    long v[4] = {0};
    int values = sscanf(line, "%9s %ld %ld %ld %ld", key, &v[0], &v[1], &v[2], &v[3]) - 1;

    if (values < 0 || key[0] == '#')
        return 1; /* an empty line or a comment */
    for (int i = 0; i < values; i++)
        if (v[i] < 0 || v[i] >= INT32_MAX)
            return 0;

    if (strcmp(key, "horizon") == 0 && values == 1) {
        ts->horizon = (uint32_t)v[0];
        return 1;
    }
    if (strcmp(key, "overrun") == 0 && values == 3) {
        if (v[0] < 1 || v[0] > ts->count || ts->overrun_count == MAX_OVERRUNS)
            return 0;
        ts->overruns[ts->overrun_count++] = (overrun_t){v[0], v[1], v[2]};
        return 1;
    }

    /* What is left must be a task or a one-time job. */
    task_spec_t new;
    if (strcmp(key, "task") == 0 && values == 3)
        new = (task_spec_t){.C = v[1], .T = v[2], .first = 0, .once = 0};
    else if (strcmp(key, "once") == 0 && values == 4)
        new = (task_spec_t){.C = v[2], .T = v[3], .first = v[1], .once = 1};
    else
        return 0;
    if (ts->count == MAX_TASKS || v[0] != ts->count + 1 || new.C == 0 || new.T == 0)
        return 0;
    if (ts->count > 0 && ts->tasks[ts->count - 1].once && !new.once)
        return 0; /* one-time jobs come after all tasks */
    ts->tasks[ts->count++] = new;
    return 1;
}

void taskset_read(taskset_t *ts, const char *path)
{
    char line[1000];
    FILE *f = fopen(path, "r");

    if (!f) {
        fprintf(stderr, "error: %s: cannot open the file\n", path);
        exit(1);
    }
    memset(ts, 0, sizeof *ts);
    while (fgets(line, sizeof line, f))
        if (!read_line(ts, line)) {
            line[strcspn(line, "\r\n")] = '\0';
            fprintf(stderr, "error: %s: not valid: %s\n", path, line);
            exit(1);
        }
    fclose(f);
    if (ts->count == 0 || ts->horizon == 0) {
        fprintf(stderr, "error: %s: needs a horizon and at least one task\n", path);
        exit(1);
    }
}

uint64_t taskset_execution_time(const taskset_t *ts, int task, uint32_t job)
{
    for (int i = 0; i < ts->overrun_count; i++)
        if (ts->overruns[i].task == (uint32_t)task + 1 && ts->overruns[i].job == job)
            return (uint64_t)ts->tasks[task].C + ts->overruns[i].extra;
    return ts->tasks[task].C;
}
