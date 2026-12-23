/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Test firmware for B2: eight tasks preempt each other for 30 seconds under each policy.
 * Instead of the normal workload, they fill every register with a pattern of their own,
 * wait, and check that the pattern is still there.
 */
#include <avr/pgmspace.h>
#include <stdio.h>
#include "kernel.h"
#include "serial.h"
#include "workload.h"

#define TASKS 8

static const kernel_task_t tasks[TASKS] = {
    { .C = 1, .T = 7 },  { .C = 1, .T = 11 }, { .C = 2, .T = 13 },
    { .C = 2, .T = 17 }, { .C = 3, .T = 29 }, { .C = 9, .T = 50 },
    { .C = 5, .T = 12, .release = 1000, .once = true },
    { .C = 5, .T = 400, .release = 20000, .once = true },
};
static const kernel_overrun_t overruns[] = { { .task = 0, .job = 100, .extra = 60 } };
static const kernel_taskset_t set = {
    .tasks = tasks, .task_count = TASKS, .overruns = overruns, .overrun_count = 1,
    .horizon = 30000,
};

static uint16_t counts[KERNEL_RUN + 1][TASKS];
static volatile uint16_t corrupted;

void kernel_event(uint8_t event, uint8_t task)
{
    counts[event][task]++;
}

#pragma GCC diagnostic ignored "-Wreturn-type" /* the assembly below returns the value */

/* Put pattern + n in register n for r0 to r29 and the lowest pattern bit in the T flag,
 * wait 4 * loops cycles, and return whether anything changed. */
static uint8_t __attribute__((naked, noinline)) registers_change(uint8_t pattern, uint16_t loops)
{
    (void)pattern;
    (void)loops;
    __asm__ volatile(
        ".irp n, 2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,28,29 \n push r\\n \n .endr \n"
        "movw r30, r22 \n"
        "bst  r24, 0 \n"
        ".irp n, 0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23 \n"
        "mov  r\\n, r24 \n inc r24 \n"
        ".endr \n"
        "mov  r25, r24 \n subi r25, -1 \n"
        "mov  r26, r24 \n subi r26, -2 \n"
        "mov  r27, r24 \n subi r27, -3 \n"
        "mov  r28, r24 \n subi r28, -4 \n"
        "mov  r29, r24 \n subi r29, -5 \n"
        "1: sbiw r30, 1 \n brne 1b \n" /* leaves r30 and r31 at 0 */
        "mov  r30, r24 \n subi r30, 24 \n" /* r30 is the pattern again */
        "bld  r31, 0 \n eor r31, r30 \n andi r31, 1 \n" /* 1 if the T flag changed */
        ".irp n, 0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29 \n"
        "cpse r\\n, r30 \n ldi r31, 1 \n inc r30 \n"
        ".endr \n"
        "mov  r24, r31 \n"
        "clr  r1 \n"
        ".irp n, 29,28,17,16,15,14,13,12,11,10,9,8,7,6,5,4,3,2 \n pop r\\n \n .endr \n"
        "ret \n");
}

/* Replaces workload.c. Each call below takes a little less than one tick. */
void workload_run(uint16_t ticks)
{
    static uint8_t seed;
    uint8_t pattern = seed += 37;

    while (ticks--)
        if (registers_change(pattern, (KERNEL_TICK_CYCLES - 400) / 4))
            corrupted++;
}

static bool test(const char *name, kernel_policy_t policy)
{
    bool ok = true;
    uint16_t preemptions = 0;
    uint8_t unused = UINT8_MAX;

    for (uint8_t i = 0; i < TASKS; i++) {
        for (uint8_t event = 0; event <= KERNEL_RUN; event++)
            counts[event][i] = 0;
    }
    corrupted = 0;
    kernel_run(&set, policy);

    for (uint8_t i = 0; i < TASKS; i++) {
        uint16_t jobs = tasks[i].once ? 1 : (set.horizon + tasks[i].T - 1) / tasks[i].T;

        /* The load is about 80%, so at most one job per task can be left at the end. */
        if (counts[KERNEL_RELEASE][i] != jobs || counts[KERNEL_COMPLETE][i] + 1 < jobs)
            ok = false;
        /* Only task 1's overrun makes it late: 60 extra ticks cover 8 of its deadlines. */
        if (i == 0 && counts[KERNEL_MISS][i] < 8)
            ok = false;
        preemptions += counts[KERNEL_PREEMPT][i];
        if (kernel_unused_stack(i) < unused)
            unused = kernel_unused_stack(i);
    }
    if (corrupted || unused == 0 || preemptions < 1000)
        ok = false;
    printf_P(PSTR("%s: %u preemptions, %u corrupted, at least %u of %u stack bytes unused\n"),
             name, preemptions, corrupted, unused, KERNEL_STACK_SIZE);
    return ok;
}

int main(void)
{
    bool ok;

    serial_init();
    ok = test("RMS", sched_pick_rms);
    ok = test("EDF", sched_pick_edf) && ok;
    printf_P(ok ? PSTR("kernel: ok\n") : PSTR("kernel: FAILED\n"));
    serial_finish();
}
