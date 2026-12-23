/* SPDX-License-Identifier: GPL-3.0-or-later */
#include <avr/interrupt.h>
#include <avr/io.h>
#include <avr/sleep.h>
#include <stdio.h>
#include "serial.h"

static int put(char c, FILE *stream)
{
    (void)stream;
    while (!(UCSR0A & 1 << UDRE0))
        ;
    UCSR0A |= 1 << TXC0; /* writing 1 clears the "all sent" flag */
    UDR0 = c;
    return 0;
}

static FILE serial = FDEV_SETUP_STREAM(put, NULL, _FDEV_SETUP_WRITE);

void serial_init(void)
{
    UCSR0A = 1 << U2X0;
    UBRR0 = (F_CPU / 4 / 115200 - 1) / 2; /* as the Arduino core does */
    UCSR0B = 1 << TXEN0;
    stdout = &serial;
}

void serial_finish(void)
{
    while (!(UCSR0A & 1 << TXC0))
        ;
    cli();
    sleep_enable();
    for (;;)
        sleep_cpu();
}
