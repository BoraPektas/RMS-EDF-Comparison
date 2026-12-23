/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef SERIAL_H
#define SERIAL_H

/* Send printf() output to the serial port at 115200 baud. */
void serial_init(void);

/* Wait until everything has been sent, then stop the processor for good. */
void serial_finish(void);

#endif
