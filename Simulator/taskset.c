/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "taskset.h"

#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MAX_LINE 256 /* without the comment */
#define MAX_VALUES 4

static void fail(const char *path, long line, const char *problem)
{
    if (line > 0)
        fprintf(stderr, "error: %s:%ld: %s\n", path, line, problem);
    else
        fprintf(stderr, "error: %s: %s\n", path, problem);
    exit(1);
}

/* Read one line without its comment. Returns 0 at the end of the file. */
static int read_line(FILE *f, char *text, const char *path, long line)
{
    int c, length = 0, comment = 0;

    while ((c = getc(f)) != EOF && c != '\n') {
        if (c == '#')
            comment = 1;
        if (comment)
            continue;
        if (length == MAX_LINE - 1)
            fail(path, line, "line is too long");
        text[length++] = (char)c;
    }
    text[length] = '\0';
    return c != EOF || length > 0;
}

static uint32_t read_number(const char *word, const char *path, long line)
{
    uint64_t value = 0;

    for (const char *p = word; *p; p++) {
        if (!isdigit((unsigned char)*p))
            fail(path, line, "values must be whole numbers and not negative");
        value = value * 10 + (uint64_t)(*p - '0');
        if (value > INT32_MAX)
            fail(path, line, "value is too large");
    }
    return (uint32_t)value;
}

static void add_task(taskset_t *ts, uint32_t id, task_spec_t task, const char *path, long line)
{
    if (id != (uint32_t)ts->count + 1)
        fail(path, line, "IDs must be 1, 2, 3... in order");
    if (ts->count == MAX_TASKS)
        fail(path, line, "too many tasks");
    if (!task.once && ts->count > 0 && ts->tasks[ts->count - 1].once)
        fail(path, line, "periodic tasks come before one-time jobs");
    ts->tasks[ts->count++] = task;
}

static void add_overrun(taskset_t *ts, overrun_t overrun)
{
    ts->overruns = realloc(ts->overruns, (size_t)(ts->overrun_count + 1) * sizeof overrun);
    if (!ts->overruns) {
        fprintf(stderr, "error: out of memory\n");
        exit(1);
    }
    ts->overruns[ts->overrun_count++] = overrun;
}

static void check(const taskset_t *ts, const char *path)
{
    if (ts->count == 0 || ts->horizon == 0)
        fail(path, 0, "needs a horizon and at least one task");
    for (int i = 0; i < ts->count; i++) {
        if (ts->tasks[i].first >= ts->horizon)
            fail(path, 0, "a one-time job is released after the horizon");
        /* The scheduler core compares deadlines by their signed difference. */
        if ((uint64_t)ts->horizon + ts->tasks[i].T > INT32_MAX)
            fail(path, 0, "horizon plus period must stay below 2^31 ticks");
    }
    for (int i = 0; i < ts->overrun_count; i++)
        if (ts->overruns[i].task > (uint32_t)ts->count)
            fail(path, 0, "overrun for a task that does not exist");
}

void taskset_read(taskset_t *ts, const char *path)
{
    static const struct { const char *name; int values; } items[] = {
        {"tick_us", 1}, {"horizon", 1}, {"task", 3}, {"once", 4}, {"overrun", 3}};
    char text[MAX_LINE];
    FILE *f = fopen(path, "r");

    if (!f)
        fail(path, 0, "cannot open the file");
    memset(ts, 0, sizeof *ts);

    for (long line = 1; read_line(f, text, path, line); line++) {
        uint32_t v[MAX_VALUES] = {0};
        int count = 0, item = 0;
        char *key = strtok(text, " \t\r"), *word;

        if (!key)
            continue;
        while (item < 5 && strcmp(key, items[item].name) != 0)
            item++;
        if (item == 5)
            fail(path, line, "unknown item");
        while ((word = strtok(NULL, " \t\r")) != NULL) {
            if (count == items[item].values)
                fail(path, line, "wrong number of values");
            v[count] = read_number(word, path, line);
            if (v[count] == 0 && !(item == 3 && count == 1)) /* a release can be 0 */
                fail(path, line, "values must be at least 1");
            count++;
        }
        if (count != items[item].values)
            fail(path, line, "wrong number of values");

        switch (item) {
        case 1: ts->horizon = v[0]; break;
        case 2: add_task(ts, v[0], (task_spec_t){v[1], v[2], 0, 0}, path, line); break;
        case 3: add_task(ts, v[0], (task_spec_t){v[2], v[3], v[1], 1}, path, line); break;
        case 4: add_overrun(ts, (overrun_t){v[0], v[1], v[2]}); break;
        }
    }
    if (ferror(f))
        fail(path, 0, "cannot read the file");
    fclose(f);
    check(ts, path);
}

uint64_t taskset_execution_time(const taskset_t *ts, int task, uint32_t job)
{
    /* From the end, so that the last of two overruns for one job counts, as in taskset.py. */
    for (int i = ts->overrun_count - 1; i >= 0; i--)
        if (ts->overruns[i].task == (uint32_t)task + 1 && ts->overruns[i].job == job)
            return (uint64_t)ts->tasks[task].C + ts->overruns[i].extra;
    return ts->tasks[task].C;
}
