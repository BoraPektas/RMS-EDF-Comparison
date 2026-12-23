/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Calibrated workload (B3).
 */
#ifndef WORKLOAD_H
#define WORKLOAD_H

#include <stdint.h>

/* Keep the processor busy for this many ticks (at least 1) of the caller's own time.
 * Time spent in interrupts and other tasks does not count. */
void workload_run(uint16_t ticks);

#endif
