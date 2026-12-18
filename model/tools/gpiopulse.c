/* Copyright (C) 2026 Sascha Ittner */
/* SPDX-License-Identifier: GPL-3.0-or-later */
/* gpiopulse: short pulses on the bench host's GPIO17 (Raspberry Pi 3 B+, BCM2837), for the test board CPU's INTE2 / NMI
 * stimulus (benchhost.py builds and runs it; docs/upd78312/test-board.md). GPIO17 -> 2.2 k -> base of a BC548, emitter
 * to ground, collector on the CPU pin (15 k pull-up to +5 V on the board): GPIO high = the pin LOW.
 *
 *   gpiopulse hold                      GPIO17 high: the pin low (the transistor on)
 *   gpiopulse release                   GPIO17 low: the pin high
 *   gpiopulse pulse N GAP_US SURE_US    from "hold": GPIO17 low for N turns of a register-read loop, then high again
 *                                       (the pin: a HIGH pulse, its rising edge the pull-up's RC behind the transistor's
 *                                       storage time, its falling edge the transistor's); GAP_US later a second one of
 *                                       SURE_US microseconds (0: none), the pulse that releases the CPU when the first
 *                                       did not. Ends in "hold". Prints the GPIO's low times as the ARM counter saw them
 *                                       (52 ns per count: a rough figure; the width that counts is CH2's)
 *
 * The register writes go to /dev/gpiomem (user in group gpio). Run with sudo for SCHED_FIFO: without it the kernel
 * may stretch a pulse; the scope sees every pulse as it was anyway. */
#define _GNU_SOURCE
#include <fcntl.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

#define PIN 17
#define GPSET0 (0x1c / 4)
#define GPCLR0 (0x28 / 4)
#define GPLEV0 (0x34 / 4)

static volatile uint32_t *g;

static inline uint64_t cnt(void)
{
    uint64_t v;
    __asm__ volatile("isb; mrs %0, cntvct_el0" : "=r"(v));
    return v;
}

static inline uint64_t freq(void)
{
    uint64_t v;
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(v));
    return v;
}

static void output(void)
{
    uint32_t r = g[PIN / 10];                       /* GPFSEL1: bits 21..23 = function of GPIO17, 001 = output */
    r &= ~(7u << ((PIN % 10) * 3));
    r |= 1u << ((PIN % 10) * 3);
    g[PIN / 10] = r;
}

static void wait_us(double us)
{
    uint64_t end = cnt() + (uint64_t)(us * 1e-6 * freq());
    while (cnt() < end)
        ;
}

int main(int argc, char **argv)
{
    if (argc < 2) {
        fprintf(stderr, "usage: gpiopulse hold | release | pulse N GAP_US SURE_US\n");
        return 2;
    }
    int fd = open("/dev/gpiomem", O_RDWR | O_SYNC);
    if (fd < 0) {
        perror("/dev/gpiomem");
        return 1;
    }
    g = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (g == MAP_FAILED) {
        perror("mmap");
        return 1;
    }
    output();
    if (!strcmp(argv[1], "hold")) {
        g[GPSET0] = 1u << PIN;
    } else if (!strcmp(argv[1], "release")) {
        g[GPCLR0] = 1u << PIN;
    } else if (!strcmp(argv[1], "pulse") && argc == 5) {
        int n = atoi(argv[2]);
        double gap = atof(argv[3]), sure = atof(argv[4]);
        cpu_set_t cs;
        CPU_ZERO(&cs);
        CPU_SET(3, &cs);
        sched_setaffinity(0, sizeof cs, &cs);
        struct sched_param sp = {.sched_priority = 99};
        sched_setscheduler(0, SCHED_FIFO, &sp);     /* fails quietly without root */
        mlockall(MCL_CURRENT | MCL_FUTURE);
        g[GPSET0] = 1u << PIN;
        wait_us(200);                                /* warm: the code and the page in the cache / TLB */
        uint32_t x = 0;
        uint64_t t0 = cnt();
        g[GPCLR0] = 1u << PIN;
        for (int i = 0; i < n; i++)
            x += g[GPLEV0];
        g[GPSET0] = 1u << PIN;
        uint64_t t1 = cnt();
        double ns = 1e9 / freq();
        uint64_t t2 = t1, t3 = t1;
        if (sure > 0) {                              /* (nothing printed before it: a printf took 200 us) */
            wait_us(gap);
            t2 = cnt();
            g[GPCLR0] = 1u << PIN;
            wait_us(sure);
            g[GPSET0] = 1u << PIN;
            t3 = cnt();
        }
        printf("short %d turns: %.0f ns (counter)", n, (t1 - t0) * ns);
        if (sure > 0)
            printf("; sure %.0f ns, %.1f us behind", (t3 - t2) * ns, (t2 - t1) * ns / 1000);
        printf("%s\n", x == 0xdeadbeef ? " " : "");
    } else {
        fprintf(stderr, "usage: gpiopulse hold | release | pulse N GAP_US SURE_US\n");
        return 2;
    }
    return 0;
}
