/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Firmware that runs TestTools/example.taskset and prints the trace afterwards, in the
 * format of SPEC.md. The Makefile builds it twice, as example_rms and example_edf.
 */
#include <avr/pgmspace.h>
#include <stdio.h>
#include "kernel.h"
#include "serial.h"

#ifdef USE_EDF
#define POLICY sched_pick_edf
#define POLICY_NAME "EDF"
#else
#define POLICY sched_pick_rms
#define POLICY_NAME "RMS"
#endif

static const kernel_task_t tasks[] = {
    { .C = 20, .T = 50 },
    { .C = 40, .T = 70 },
};
static const kernel_taskset_t example = { .tasks = tasks, .task_count = 2, .horizon = 350 };

/* Printing during the run would disturb it, so events wait in memory. */
#define LOG_SIZE 100
static struct {
    uint16_t time;
    uint8_t event;
    uint8_t task;
} event_log[LOG_SIZE];
static uint8_t logged;

void kernel_event(uint8_t event, uint8_t task)
{
    if (logged == LOG_SIZE)
        return;
    event_log[logged].time = kernel_time();
    event_log[logged].event = event;
    event_log[logged].task = task;
    logged++;
}

int main(void)
{
    static const char names[][9] PROGMEM = { "complete", "miss", "release", "preempt", "run" };
    uint16_t released[2] = { 0 }, completed[2] = { 0 };

    serial_init();
    kernel_run(&example, POLICY);

    printf_P(PSTR("# taskset example.taskset\n"));
    printf_P(PSTR("# policy " POLICY_NAME "\n"));
    for (uint8_t i = 0; i < 2; i++)
        printf_P(PSTR("# task %u: %u bytes of stack unused\n"), i + 1, kernel_unused_stack(i));
    if (logged == LOG_SIZE)
        printf_P(PSTR("# the log is full, so events may be missing\n"));
    printf_P(PSTR("time,event,task,job,core\n"));
    for (uint8_t i = 0; i < logged; i++) {
        uint8_t event = event_log[i].event, task = event_log[i].task;
        uint16_t job;

        /* Deadlines come just before the next release, so a miss is the latest job. */
        if (event == KERNEL_RELEASE)
            job = ++released[task];
        else if (event == KERNEL_MISS)
            job = released[task];
        else
            job = completed[task] + 1;
        if (event == KERNEL_COMPLETE)
            completed[task]++;
        printf_P(PSTR("%u,%S,%u,%u,0\n"), event_log[i].time, names[event], task + 1, job);
    }
    serial_finish();
}
