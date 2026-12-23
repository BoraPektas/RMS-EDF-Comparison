/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Test firmware for B3: times the workload with Timer 1, with interrupts off.
 */
#include <avr/io.h>
#include <avr/pgmspace.h>
#include <stdio.h>
#include "kernel.h"
#include "serial.h"
#include "workload.h"

/* Timer 1 is 16 bits wide, so longer runs are counted in steps of 1024 cycles. */
static uint32_t cycles_for(uint16_t ticks)
{
    bool is_long = ticks * KERNEL_TICK_CYCLES > 60000;
    uint16_t count;

    TCCR1A = 0;
    TCNT1 = 0;
    GTCCR = 1 << PSRSYNC; /* start a new step of 1024 */
    TCCR1B = is_long ? 1 << CS12 | 1 << CS10 : 1 << CS10;
    workload_run(ticks);
    count = TCNT1;
    TCCR1B = 0;
    return is_long ? count * 1024UL : count;
}

int main(void)
{
    static const uint16_t lengths[] = { 1, 2, 3, 20, 500 };
    bool ok = true;

    serial_init();
    for (uint8_t i = 0; i < sizeof lengths / sizeof *lengths; i++) {
        uint32_t expected = lengths[i] * KERNEL_TICK_CYCLES;
        uint32_t actual = cycles_for(lengths[i]);
        uint32_t error = actual > expected ? actual - expected : expected - actual;

        printf_P(PSTR("%u ticks: %lu cycles, expected %lu\n"), lengths[i], actual, expected);
        if (error > (expected > 60000 ? 1024 : 16)) /* one timer step, or the call itself */
            ok = false;
    }
    printf_P(ok ? PSTR("workload: ok\n") : PSTR("workload: FAILED\n"));
    serial_finish();
}
