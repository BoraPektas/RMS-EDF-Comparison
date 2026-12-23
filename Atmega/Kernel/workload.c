/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * The loop is calibrated by counting instruction cycles, which are fixed on this chip
 * because it has no cache. One pass of the outer loop takes exactly one tick:
 *
 *   ldi, ldi          2
 *   sbiw, brne        4 * PASSES - 1   (the last brne takes 1 cycle, not 2)
 *   nop, nop, nop     3
 *   sbiw, brne        4                (3 on the last tick)
 */
#include "kernel.h"
#include "workload.h"

#define PASSES (KERNEL_TICK_CYCLES / 4 - 2)

void workload_run(uint16_t ticks)
{
    __asm__ volatile(
        "1: ldi  r30, lo8(%1) \n"
        "   ldi  r31, hi8(%1) \n"
        "2: sbiw r30, 1       \n"
        "   brne 2b           \n"
        "   nop               \n"
        "   nop               \n"
        "   nop               \n"
        "   sbiw %0, 1        \n"
        "   brne 1b           \n"
        : "+w"(ticks)
        : "i"(PASSES)
        : "r30", "r31");
}
