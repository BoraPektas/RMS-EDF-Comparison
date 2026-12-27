/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "taskset.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* Returns 0 if the line is not valid. */
static int read_line(taskset_t *ts, const char *line)
{
    char key[10];
    unsigned long v[4] = {0};
    int found = sscanf(line, "%9s %lu %lu %lu %lu", key, &v[0], &v[1], &v[2], &v[3]);

    if (found < 1 || key[0] == '#')
        return 1; /* an empty line or a comment */
    if (strcmp(key, "horizon") == 0 && found == 2) {
        ts->horizon = v[0];
        return 1;
    }
    if (strcmp(key, "overrun") == 0 && found == 4 && ts->overrun_count < MAX_OVERRUNS) {
        ts->overruns[ts->overrun_count++] = (overrun_t){v[0], v[1], v[2]};
        return 1;
    }
    /* IDs are 1, 2, 3... in order. */
    if (ts->count == MAX_TASKS || v[0] != (unsigned long)ts->count + 1)
        return 0;
    if (strcmp(key, "task") == 0 && found == 4 && v[1] > 0 && v[2] > 0)
        ts->tasks[ts->count++] = (task_spec_t){v[1], v[2], 0, 0};
    else if (strcmp(key, "once") == 0 && found == 5 && v[2] > 0 && v[3] > 0)
        ts->tasks[ts->count++] = (task_spec_t){v[2], v[3], v[1], 1};
    else
        return 0;
    return 1;
}

void taskset_read(taskset_t *ts, const char *path)
{
    char line[200];
    FILE *f = fopen(path, "r");

    memset(ts, 0, sizeof *ts);
    while (f && fgets(line, sizeof line, f))
        if (!read_line(ts, line)) {
            fprintf(stderr, "error: %s: not valid: %s", path, line);
            exit(1);
        }
    if (!f || ts->count == 0 || ts->horizon == 0) {
        fprintf(stderr, "error: %s: needs a horizon and at least one task\n", path);
        exit(1);
    }
    fclose(f);
}

uint64_t taskset_execution_time(const taskset_t *ts, int task, uint32_t job)
{
    for (int i = 0; i < ts->overrun_count; i++)
        if (ts->overruns[i].task == (uint32_t)task + 1 && ts->overruns[i].job == job)
            return (uint64_t)ts->tasks[task].C + ts->overruns[i].extra;
    return ts->tasks[task].C;
}
