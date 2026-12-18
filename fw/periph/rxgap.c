/* Copyright (C) 2026 Sascha Ittner */
/* SPDX-License-Identifier: GPL-3.0-or-later */
/* rxgap: two LOW pulses on a CPU pin through the bench host's GPIO17 -> BC548 stimulus (sixth part, B11: a frame with
 * no gap behind its first stop bit on RxD, pin 22; the optocoupler's output and the BC548's collector are both open
 * collector with the test board's 15 k pull-up, so each only pulls low). GPIO17 high = the pin low. Ends with GPIO17 low (off).
 *
 *   rxgap L1_US H_US L2_US     pin low L1, high H, low L2, then high
 *
 * Built on the host by pijob's first use (gcc -O2); the times are busy waits on the ARM counter (52 ns a count) with
 * SCHED_FIFO when allowed: the scope's CH2 on the pin records every waveform as it was. The register access is
 * copied from the bench host's GPIO pulse program (model/tools/gpiopulse.c). */
#define _GNU_SOURCE
#include <fcntl.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <unistd.h>

#define PIN 17
#define GPSET0 (0x1c / 4)
#define GPCLR0 (0x28 / 4)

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

int main(int argc, char **argv)
{
    if (argc != 4) {
        fprintf(stderr, "usage: rxgap L1_US H_US L2_US\n");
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
    uint32_t r = g[PIN / 10];
    r &= ~(7u << ((PIN % 10) * 3));
    r |= 1u << ((PIN % 10) * 3);
    g[PIN / 10] = r;
    cpu_set_t cs;
    CPU_ZERO(&cs);
    CPU_SET(3, &cs);
    sched_setaffinity(0, sizeof cs, &cs);
    struct sched_param sp = {.sched_priority = 99};
    sched_setscheduler(0, SCHED_FIFO, &sp);
    mlockall(MCL_CURRENT | MCL_FUTURE);
    uint64_t f = freq();
    uint64_t d1 = (uint64_t)(atof(argv[1]) * 1e-6 * f), d2 = (uint64_t)(atof(argv[2]) * 1e-6 * f),
             d3 = (uint64_t)(atof(argv[3]) * 1e-6 * f);
    g[GPCLR0] = 1u << PIN;
    uint64_t t = cnt() + f / 5000;                   /* 200 us of warm-up */
    while (cnt() < t)
        ;
    t = cnt();
    g[GPSET0] = 1u << PIN;
    while (cnt() < t + d1)
        ;
    g[GPCLR0] = 1u << PIN;
    while (cnt() < t + d1 + d2)
        ;
    g[GPSET0] = 1u << PIN;
    while (cnt() < t + d1 + d2 + d3)
        ;
    g[GPCLR0] = 1u << PIN;
    printf("rxgap %s %s %s us\n", argv[1], argv[2], argv[3]);
    return 0;
}
