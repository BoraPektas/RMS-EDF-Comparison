/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * How it works:
 *
 * - Timer 1 interrupts once per tick. Most ticks only decrease a counter. The rest of
 *   the kernel runs when the counter reaches the next release or deadline.
 * - A task repeats: run the workload for one job, then call job_done().
 * - Both the tick and job_done() save all registers on the task's own stack, choose the
 *   next task, and load that task's registers.
 * - When no task is ready, kernel_run() itself has the processor and waits. The kernel's
 *   C code also uses that stack, so task stacks can stay small.
 */
#include <avr/interrupt.h>
#include <avr/io.h>
#include <string.h>
#include <util/atomic.h>
#include "kernel.h"
#include "workload.h"

#if KERNEL_TICK_CYCLES > 65536 || KERNEL_TICK_US < 500
#error "KERNEL_TICK_US must be from 500 to 4096"
#endif

#define STACK_FILL 0xA5

typedef struct {
    sched_time_t next; /* next release, or the deadline of a released one-time job */
    uint16_t job;      /* number of the oldest unfinished job */
    uint8_t *sp;       /* saved stack pointer */
    bool over;         /* a one-time job that needs no more attention */
} task_state_t;

static const kernel_taskset_t *set;
static kernel_policy_t policy;
static sched_task_t table[KERNEL_MAX_TASKS];
static task_state_t state[KERNEL_MAX_TASKS];
static uint8_t stacks[KERNEL_MAX_TASKS][KERNEL_STACK_SIZE];
static sched_time_t next_event; /* tick at which the counter reaches 0 */
static volatile bool stopped;

/* Used by the assembly below, so these are not static. */
volatile uint16_t kernel_countdown; /* ticks left until next_event */
volatile int8_t kernel_running;     /* index of the running task, or SCHED_NONE */
uint8_t *kernel_saved_sp;           /* in: the interrupted stack; out: the one to load */
uint8_t *kernel_idle_sp;            /* saved stack of kernel_run() */

/* Save the context, call a C function on the kernel_run() stack, and load the context
 * that the function chose. Interrupts must be off; reti turns them on again. */
#define SWITCH_CONTEXT(function)                                                        \
    "push r0                        \n"                                                 \
    "in   r0, __SREG__              \n"                                                 \
    "push r0                        \n"                                                 \
    ".irp n, 1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31\n" \
    "push r\\n                      \n"                                                 \
    ".endr                          \n"                                                 \
    "clr  r1                        \n" /* C code expects r1 to be 0 */                 \
    "in   r28, __SP_L__             \n"                                                 \
    "in   r29, __SP_H__             \n"                                                 \
    "sts  kernel_saved_sp, r28      \n"                                                 \
    "sts  kernel_saved_sp+1, r29    \n"                                                 \
    "lds  r24, kernel_running       \n"                                                 \
    "sbrc r24, 7                    \n" /* negative: already on that stack */           \
    "rjmp 2f                        \n"                                                 \
    "lds  r28, kernel_idle_sp       \n"                                                 \
    "lds  r29, kernel_idle_sp+1     \n"                                                 \
    "out  __SP_L__, r28             \n"                                                 \
    "out  __SP_H__, r29             \n"                                                 \
    "2:                             \n"                                                 \
    "call " #function "             \n"                                                 \
    "lds  r28, kernel_saved_sp      \n"                                                 \
    "lds  r29, kernel_saved_sp+1    \n"                                                 \
    "out  __SP_L__, r28             \n"                                                 \
    "out  __SP_H__, r29             \n"                                                 \
    ".irp n, 31,30,29,28,27,26,25,24,23,22,21,20,19,18,17,16,15,14,13,12,11,10,9,8,7,6,5,4,3,2,1\n" \
    "pop  r\\n                      \n"                                                 \
    ".endr                          \n"                                                 \
    "pop  r0                        \n"                                                 \
    "out  __SREG__, r0              \n"                                                 \
    "pop  r0                        \n"                                                 \
    "reti                           \n"

#define CONTEXT_BYTES 33 /* r0 to r31 and SREG, without the return address */

ISR(TIMER1_COMPA_vect, ISR_NAKED)
{
    __asm__ volatile(
        "push r24                   \n"
        "in   r24, __SREG__         \n"
        "push r24                   \n"
        "push r25                   \n"
        "lds  r24, kernel_countdown \n"
        "lds  r25, kernel_countdown+1 \n"
        "sbiw r24, 1                \n"
        "sts  kernel_countdown+1, r25 \n"
        "sts  kernel_countdown, r24 \n"
        "breq 1f                    \n"
        "pop  r25                   \n" /* nothing happens in this tick */
        "pop  r24                   \n"
        "out  __SREG__, r24         \n"
        "pop  r24                   \n"
        "reti                       \n"
        "1:                         \n"
        "pop  r25                   \n"
        "pop  r24                   \n"
        "out  __SREG__, r24         \n"
        "pop  r24                   \n"
        SWITCH_CONTEXT(kernel_tick));
}

/* The running task finished its job. Returns when its next job gets the processor. */
static void __attribute__((naked, noinline)) job_done(void)
{
    __asm__ volatile("cli \n" SWITCH_CONTEXT(kernel_complete));
}

/* Handle tick 0. Returns when the processor is idle for the first time. */
static void __attribute__((naked, noinline)) start(void)
{
    __asm__ volatile("cli \n" SWITCH_CONTEXT(kernel_tick));
}

static void store_context(void)
{
    if (kernel_running == SCHED_NONE)
        kernel_idle_sp = kernel_saved_sp;
    else
        state[kernel_running].sp = kernel_saved_sp;
}

static void dispatch(void)
{
    int8_t next = policy(table, set->task_count, kernel_running);

    if (next != kernel_running) {
        if (kernel_running != SCHED_NONE)
            kernel_event(KERNEL_PREEMPT, kernel_running);
        if (next != SCHED_NONE)
            kernel_event(KERNEL_RUN, next);
        kernel_running = next;
    }
    kernel_saved_sp = next == SCHED_NONE ? kernel_idle_sp : state[next].sp;
}

/* A release or a deadline is due, or the horizon is reached. */
void __attribute__((used)) kernel_tick(void)
{
    sched_time_t now = next_event;
    sched_time_t step = set->horizon - now;

    store_context();

    /* A periodic job is due when the next one is released. If any job of the task is
     * unfinished at that moment, the latest one is, so it misses its deadline. */
    for (uint8_t i = 0; i < set->task_count; i++)
        if (!state[i].over && state[i].next == now && table[i].pending)
            kernel_event(KERNEL_MISS, i);

    if (step == 0) {
        TIMSK1 = 0;
        kernel_running = SCHED_NONE;
        kernel_saved_sp = kernel_idle_sp;
        stopped = true;
        return;
    }

    for (uint8_t i = 0; i < set->task_count; i++) {
        task_state_t *s = &state[i];

        if (s->over)
            continue;
        if (s->next == now) {
            if (set->tasks[i].once && now != set->tasks[i].release) {
                s->over = true; /* this was its deadline */
                continue;
            }
            sched_release(&table[i]);
            kernel_event(KERNEL_RELEASE, i);
            s->next += set->tasks[i].T;
        }
        if (s->next - now < step)
            step = s->next - now;
    }
    if (step > UINT16_MAX)
        step = UINT16_MAX; /* look again then */
    kernel_countdown = step;
    next_event = now + step;

    dispatch();
}

/* The running task finished its job. */
void __attribute__((used)) kernel_complete(void)
{
    store_context();
    kernel_event(KERNEL_COMPLETE, kernel_running);
    sched_complete(&table[kernel_running]);
    state[kernel_running].job++;
    kernel_running = SCHED_NONE;
    dispatch();
}

/* Every task runs this function, on its own stack. */
static void task_main(void)
{
    uint8_t self = kernel_running;

    for (;;) {
        uint16_t ticks = set->tasks[self].C;

        for (uint8_t i = 0; i < set->overrun_count; i++)
            if (set->overruns[i].task == self && set->overruns[i].job == state[self].job)
                ticks = set->tasks[self].C + set->overruns[i].extra; /* the last one counts */
        workload_run(ticks);
        job_done();
    }
}

static void init_task(uint8_t i)
{
    const kernel_task_t *task = &set->tasks[i];
    uint8_t *sp = &stacks[i][KERNEL_STACK_SIZE - 1];

    /* A context that starts task_main() with all registers 0. */
    *sp-- = (uint16_t)task_main & 0xFF;
    *sp-- = (uint16_t)task_main >> 8;
    memset(sp - CONTEXT_BYTES + 1, 0, CONTEXT_BYTES);

    state[i] = (task_state_t){ .next = task->once ? task->release : 0,
                               .job = 1, .sp = sp - CONTEXT_BYTES };
    if (task->once)
        sched_init_once(&table[i], task->release, task->T);
    else
        sched_init(&table[i], task->T);
}

void kernel_run(const kernel_taskset_t *taskset, kernel_policy_t pick)
{
    cli();
    set = taskset;
    policy = pick;
    memset(stacks, STACK_FILL, sizeof stacks);
    for (uint8_t i = 0; i < set->task_count; i++)
        init_task(i);
    kernel_running = SCHED_NONE;
    next_event = 0;
    stopped = false;

    TCCR1A = 0;
    TCCR1B = 0; /* stopped while it is set up */
    OCR1A = KERNEL_TICK_CYCLES - 1;
    TCNT1 = 0;
    TIFR1 = 1 << OCF1A;
    TIMSK1 = 1 << OCIE1A;
    TCCR1B = 1 << WGM12 | 1 << CS10; /* restart at OCR1A, count every cycle */

    start();
    while (!stopped)
        ;
    cli();
    TCCR1B = 0;
}

sched_time_t kernel_time(void)
{
    sched_time_t time;

    ATOMIC_BLOCK(ATOMIC_RESTORESTATE)
        time = next_event - kernel_countdown;
    return time;
}

uint8_t kernel_unused_stack(uint8_t task)
{
    uint8_t unused = 0;

    while (unused < KERNEL_STACK_SIZE && stacks[task][unused] == STACK_FILL)
        unused++;
    return unused;
}
