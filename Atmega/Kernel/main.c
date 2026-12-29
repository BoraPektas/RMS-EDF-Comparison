/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * The Uno experiment. It prints, at 115200 baud:
 *
 *   1. the trace of TestTools/example.taskset under RMS and under EDF
 *   2. the cost in cycles of one RMS decision, one EDF decision and one preemption
 */
#include <avr/interrupt.h>
#include <avr/io.h>
#include <avr/pgmspace.h>
#include <avr/sleep.h>
#include <stdio.h>
#include <stdlib.h>
#include "kernel.h"

static int put(char c, FILE *stream)
{
    (void)stream;
    while (!(UCSR0A & 1 << UDRE0))
        ;
    UDR0 = c;
    return 0;
}

static FILE serial = FDEV_SETUP_STREAM(put, NULL, _FDEV_SETUP_WRITE);

/* The example of Buttazzo (2005), Figure 1. */
static const task_t example[] = { { .C = 2, .T = 5 }, { .C = 4, .T = 7 } };

static void print_trace(const char *name, sched_policy_t policy)
{
    static const char names[][9] PROGMEM = { "complete", "miss", "release", "preempt", "run" };
    uint8_t released[2] = { 0 }, completed[2] = { 0 };

    kernel_run(example, 2, 35, policy);
    printf_P(PSTR("# policy %s\ntime,event,task,job\n"), name);
    for (uint8_t i = 0; i < log_count; i++) {
        uint8_t event = event_log[i].event, task = event_log[i].task;

        if (event == RELEASE)
            released[task]++;
        printf_P(PSTR("%u,%S,%u,%u\n"), event_log[i].time, names[event], task + 1,
                 event == RELEASE || event == MISS ? released[task] : completed[task] + 1);
        if (event == COMPLETE)
            completed[task]++;
    }
}

/* Average cycles of one decision between n ready tasks with random deadlines and periods. */
static uint16_t decision_cost(sched_policy_t policy, uint8_t n)
{
    enum { REPEAT = 200 };
    sched_task_t tasks[10];
    volatile int8_t result;
    uint32_t sum = 0;
    uint16_t reading;

    TCCR1B = 1 << CS10;
    TCNT1 = 0;
    reading = TCNT1; /* what reading the timer itself takes */
    reading = TCNT1 - reading;
    srand(1); /* the same tasks for both policies */
    for (uint8_t r = 0; r < REPEAT; r++) {
        for (uint8_t i = 0; i < n; i++)
            tasks[i] = (sched_task_t){ .period = rand(), .deadline = rand(), .pending = 1 };
        uint16_t start = TCNT1;
        result = policy(tasks, n, SCHED_NONE);
        sum += (uint16_t)(TCNT1 - start) - reading;
    }
    (void)result;
    return sum / REPEAT;
}

/* The same two jobs, once with a preemption and once without. Task 2 is released while
 * task 1 runs, and only the periods decide whether it has to wait. The releases and
 * decisions are the same, so the difference is what the preemption itself takes. */
static int16_t preemption_cost(void)
{
    static const task_t waits[] = { { 3, 10, 0 }, { 1, 20, 1 } };
    static const task_t preempts[] = { { 3, 20, 0 }, { 1, 10, 1 } };
    uint32_t without;

    logging = false;
    kernel_run(waits, 2, 8, sched_pick_rms);
    without = last_completion;
    kernel_run(preempts, 2, 8, sched_pick_rms);
    return last_completion - without;
}

int main(void)
{
    UCSR0A = 1 << U2X0;
    UBRR0 = 16; /* 115200 baud, as the Arduino software does */
    UCSR0B = 1 << TXEN0;
    stdout = &serial;

    print_trace("RMS", sched_pick_rms);
    print_trace("EDF", sched_pick_edf);
    printf_P(PSTR("# compiler: avr-gcc " __VERSION__ "\n")); /* it changes the cycle counts */
    for (uint8_t n = 2; n <= 10; n += 2)
        printf_P(PSTR("# decision between %u tasks: RMS %u cycles, EDF %u cycles\n"), n,
                 decision_cost(sched_pick_rms, n), decision_cost(sched_pick_edf, n));
    printf_P(PSTR("# preemption: %d cycles\n# end\n"), preemption_cost());

    while (UCSR0A & 1 << UDRE0 ? !(UCSR0A & 1 << TXC0) : 1)
        ; /* wait for the last character */
    cli();
    sleep_enable();
    for (;;)
        sleep_cpu();
}
