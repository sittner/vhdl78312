# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Part 4: the ports' read multiplexer and the real-time output port (circuit
rows: 3.5 "per bit a latch, a tri-state driver enabled by PM (and PMC), a read multiplexer PM ? pin : latch"; 3.12 c
R-1).

Registers: P0 - P3 FF00H - FF03H (latches), PM0 - PM3 FF20H - FF23H (1 = input), PMC2 FF32H, PMC3 FF33H (1 = control
mode); the low nibbles of PM2, PM3, PMC2, PMC3 read 1 whatever is written (r3/p21_op*: PM3 written 40H reads 4FH, PM2
C0H reads CFH) [M: Figures 4-5, 4-7, 4-8]. RTPC FF38H (BYTE 3, TRG 2, P0HM 1, P0LM 0; reset 08H), the buffers P0L FF3AH
and P0H FF3BH [M: PDF 140 - 145].

The read multiplexer per bit (Tables 4-2 ... 4-5): an output bit returns its latch, an input bit its pin; port 2's low
nibble and port 3's low nibble are pins always; a control-mode bit with PM = 0 returns the block's internal signal
(P24: TxD, P34 / P35: PWM0 / 1, P36 / P37: TO0 / TO1), with PM = 1 the pin, except P25 / P27 which return their latch
with PM = 0 (r3/p21_op*: P2 = 59H / 79H, bit 5 the latch). A read samples in the state F1 of its cycle (a parameter of
the class, fitted on r2/P22b: part 2).

A bit instruction on a port is the CPU's read cycle and write cycle of the whole byte (the machine's rows); the part
needs nothing more for "SET1 P1.0 with PM1 = 00H sets P1.5 / P1.6 from their pins" (r3/p21_op1: 61H).

The real-time port (R-1): two 4-bit buffer latches; a transfer strobe into port 0's output latch, per nibble in
real-time mode (P0LM / P0HM), from the timer's flag-set pulse at every underflow (also while the flag stays set:
r3/P23c1): P0H on TMF1, P0L on TMF0 with BYTE = 0 and on TMF1 with BYTE = 1 (the selector follows BYTE alone:
r3c/P23d1, d2); a write of TRG = 1 a third strobe (Table 4-14, not measured). A write of FF3AH sets P0L (its low
nibble), of FF3BH P0H (its high nibble), both from either address in the 8-bit real-time mode (Table 4-13); a read of
either returns P0H | P0L (r3b/P23d0, d0b). The buffers keep their value through RESET (P23 r) and read 0 after
power-on (P23 d0, ph). A write of P0 does not reach a nibble in real-time mode (Table 4-13).
"""
import sim

R2 = False      # the refuted reading R-2: a transfer only on the flag's 0 -> 1 transition (r3/P23c1)


class Ports:
    def __init__(self, f1, pins=None, timer=None, pwm=None, serial=None):
        self.f1 = f1
        self.pins = dict(pins or {})        # (port, bit) -> level: the board's inputs
        self.tm, self.pwm, self.ser = timer, pwm, serial
        self.p = {0: 0x28, 1: 0, 2: 0x20, 3: 0}     # latches (P0 as the monitor leaves it)
        self.pm = {0: 0x10, 1: 0x60, 2: 0xcf, 3: 0x4f}
        self.pmc = {2: 0xff, 3: 0x0f}
        self.rtpc = 0x08
        self.p0l, self.p0h = 0, 0
        self.log = []

    def owns(self, lo):
        return lo in (0x00, 0x01, 0x02, 0x03, 0x20, 0x21, 0x22, 0x23, 0x32, 0x33, 0x38, 0x3a, 0x3b)

    def when(self, lo, w, t0, n):
        return (t0 + (sim.WR if w == 'W' else self.f1), False)

    def write(self, lo, v, t):
        if lo <= 3:
            mask = 0xff
            if lo == 0:
                mask &= ~(0x0f if self.rtpc & 1 else 0) & ~(0xf0 if self.rtpc & 2 else 0)
            self.p[lo] = self.p[lo] & ~mask | v & mask
        elif 0x20 <= lo <= 0x23:
            self.pm[lo - 0x20] = v | (0x0f if lo in (0x22, 0x23) else 0)
        elif lo in (0x32, 0x33):
            self.pmc[lo - 0x30] = v | 0x0f
        elif lo == 0x38:
            self.rtpc = v
            if v & 4:
                self._transfer(True, True)
        elif lo in (0x3a, 0x3b):
            both = self.rtpc & 0x0b == 0x0b
            if lo == 0x3a or both:
                self.p0l = v & 0x0f
            if lo == 0x3b or both:
                self.p0h = v >> 4

    def _pin(self, port, bit):
        return self.pins.get((port, bit), 0)

    def read(self, lo, t):
        if 0x20 <= lo <= 0x23:
            return self.pm[lo - 0x20]
        if lo in (0x32, 0x33):
            return self.pmc[lo - 0x30]
        if lo == 0x38:
            return self.rtpc
        if lo in (0x3a, 0x3b):
            return self.p0h << 4 | self.p0l
        port = lo
        v = 0
        for b in range(8):
            inp = self.pm.get(port, 0) >> b & 1
            if port == 0 and (b < 4 and self.rtpc & 1 or b >= 4 and self.rtpc & 2):
                x = self.p[0] >> b & 1                      # a real-time nibble reads its output latch
            elif port in (2, 3) and b < 4:
                x = self._pin(port, b)
            elif port in (2, 3) and self.pmc[port] >> b & 1:
                if port == 2 and b in (5, 7):
                    x = self._pin(port, b) if inp else self.p[port] >> b & 1
                elif inp:
                    x = self._pin(port, b)
                else:
                    x = self._internal(port, b)
            else:
                x = self._pin(port, b) if inp else self.p[port] >> b & 1
            v |= (x & 1) << b
        return v

    def _internal(self, port, b):
        if port == 3 and b in (6, 7) and self.tm is not None:
            return self.tm.to(b - 6)
        if port == 3 and b in (4, 5) and self.pwm is not None:
            return self.pwm.out(b - 4)
        if port == 2 and b == 4:
            return self.ser.txd() if self.ser is not None else 1     # TxD idles high
        if port == 2 and b == 6:
            return self.ser.sck() if self.ser is not None else 1
        return 0

    # -- the real-time transfer: the timer's flag-set pulses -----------------------------------------------------
    def flag_pulse(self, i, t, was=0):
        """the timer part sets TMFi in state t (its flag-set pulse); was: the flag was already set"""
        if R2 and was:
            return
        lo = (i == 0 and not self.rtpc & 8) or (i == 1 and self.rtpc & 8)
        hi = i == 1
        self._transfer(lo and self.rtpc & 1, hi and self.rtpc & 2)

    def _transfer(self, lo, hi):
        if lo:
            self.p[0] = self.p[0] & 0xf0 | self.p0l
        if hi:
            self.p[0] = self.p[0] & 0x0f | self.p0h << 4

    def tick(self, t):
        pass
