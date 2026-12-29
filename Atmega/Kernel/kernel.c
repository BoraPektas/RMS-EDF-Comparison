/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * How it works: a job is an ordinary function call. When the timer interrupt releases a
 * job that should run first, the interrupt calls it right there, on top of the job it
 * interrupted. The interrupted job continues when the interrupt returns.
 *
 * This is enough for RMS and EDF, because a preempted job never continues before the
 * job that preempted it has finished. So no task needs a stack of its own.
 */
#include <avr/interrupt.h>
#include <avr/io.h>
#include <util/delay_basic.h>
#include "kernel.h"

static const task_t *set;
static uint8_t count;
static uint16_t horizon;
static sched_policy_t policy;

static sched_task_t table[MAX_TASKS];
static uint16_t next_release[MAX_TASKS];
static int8_t running; /* the task that has the processor */
static uint16_t now;   /* in ticks */
static volatile bool finished;

log_entry_t event_log[LOG_SIZE];
uint8_t log_count;
bool logging = true;
uint32_t last_completion;

static void log_event(uint8_t event, uint8_t task)
{
    if (!logging || finished || log_count == LOG_SIZE)
        return;
    /* To the nearest tick, because jobs finish slightly early (see ALLOWANCE_CYCLES).
     * The flag is set when a tick has passed that the interrupt has not counted yet. */
    bool next_tick = TCNT1 >= TICK_CYCLES / 2 || TIFR1 & 1 << OCF1A;
    event_log[log_count++] = (log_entry_t){ event, task, now + next_tick };
}

static void run_job(uint8_t task)
{
    log_event(RUN, task);
    running = task;
    sei(); /* the timer may interrupt this job, and run others on top of it */
    for (uint16_t i = 1; i < set[task].C; i++)
        _delay_loop_2(TICK_CYCLES / 4); /* 4 cycles per step */
    _delay_loop_2((TICK_CYCLES - ALLOWANCE_CYCLES) / 4);
    cli();
    last_completion = (uint32_t)now * TICK_CYCLES + TCNT1;
    log_event(COMPLETE, task);
    sched_complete(&table[task]);
    running = SCHED_NONE;
}

/* Run every job that goes before the interrupted one. */
static void schedule(void)
{
    int8_t interrupted = running;
    int8_t next = policy(table, count, interrupted);

    if (next == interrupted)
        return;
    if (interrupted != SCHED_NONE)
        log_event(PREEMPT, interrupted);
    do {
        run_job(next);
        next = policy(table, count, SCHED_NONE);
    } while (next != interrupted);
    if (interrupted != SCHED_NONE)
        log_event(RUN, interrupted);
    running = interrupted;
}

static void tick(void)
{
    for (uint8_t i = 0; i < count; i++) {
        if (next_release[i] != now)
            continue;
        if (table[i].pending) /* the previous job is due now, but not finished */
            log_event(MISS, i);
        if (now == horizon)
            continue;
        sched_release(&table[i]);
        log_event(RELEASE, i);
        next_release[i] += set[i].T;
    }
    if (now == horizon) {
        TIMSK1 = 0; /* no more ticks */
        finished = true;
        return;
    }
    schedule();
}

ISR(TIMER1_COMPA_vect)
{
    now++;
    tick();
}

void kernel_run(const task_t *tasks, uint8_t task_count, uint16_t ticks, sched_policy_t pick)
{
    cli();
    set = tasks;
    count = task_count;
    horizon = ticks;
    policy = pick;
    for (uint8_t i = 0; i < count; i++) {
        sched_init_once(&table[i], tasks[i].first, tasks[i].T);
        next_release[i] = tasks[i].first;
    }
    running = SCHED_NONE;
    now = 0;
    log_count = 0;
    finished = false;

    TCCR1A = 0;
    TCCR1B = 1 << WGM12 | 1 << CS10; /* count cycles, and start again at OCR1A */
    OCR1A = TICK_CYCLES - 1;
    TCNT1 = 0;
    TIFR1 = 1 << OCF1A;
    TIMSK1 = 1 << OCIE1A;
    tick();
    sei();
    while (!finished)
        ;
    cli();
}
