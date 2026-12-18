# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Part 5: the PWM unit (circuit row 3.11 c W-1).

Registers: PWMM FF66H (CT11 7, CT10 6, MOD1 5; CT01 3, CT00 2, MOD0 1), PWM0 FF14H, PWM1 FF16H (16 bit), FRCC FF60H
(ENPWM1 3, ALV1 2, ENPWM0 1, ALV0 0; OVF and CCLK are the capture unit's) [M: PDF 125 - 128].

W-1 per channel: the selected tap's rising edge (TBC7 / 9 / 11 / 15 for CT = 00 / 01 / 10 / 11) sets the output
flip-flop and loads the 16-bit down counter from the PWMn register as it stands (no buffer latch: r3/P22er, the
half-new word 0008H preset when the tap edge falls between the two byte writes); the counter counts fCLK while it is
not 0 and MOD = 1; reaching 0 resets the flip-flop: width N states exactly (r2/P22a, r3/P22e3F, P22e41), 0000H never
active; a value beyond the period is reloaded before it ends: 100 % (r3/P22eh). The signal is Q XOR NOT ALV, held at
NOT ALV while ENPWM = 0 [M: PDF 127]. A read of PWMn returns the register (r3/P22ep). MOD = 0 stops the counter with
its value, MOD = 1 restarts it there ([M] PDF 127; the reload "when the tap is high" is not measured).
"""
import sim

TAP = (7, 9, 11, 15)


class PWM:
    def __init__(self, tbc, own_frcc=True):
        self.tbc = tbc
        self.own_frcc = own_frcc            # FRCC is the capture unit's register too: who decodes it is the wiring's
        self.pwmm = 0
        self.reg = [None, None]
        self.cnt = [0, 0]
        self.q = [0, 0]
        self.frcc = 0

    def owns(self, lo):
        return lo in (0x14, 0x15, 0x16, 0x17, 0x66) or (lo == 0x60 and self.own_frcc)

    def when(self, lo, w, t0, n):
        return (t0 + (sim.WR if w == 'W' else 2), False)

    def write(self, lo, v, t):
        if lo == 0x66:
            self.pwmm = v
            return
        if lo == 0x60:
            self.frcc = v
            return
        n, hi = (lo - 0x14) >> 1, lo & 1
        old = self.reg[n] or 0
        self.reg[n] = (old & 0xff) | v << 8 if hi else (old & 0xff00) | v

    def read(self, lo, t):
        if lo == 0x66:
            return self.pwmm
        n, hi = (lo - 0x14) >> 1, lo & 1
        return None if self.reg[n] is None else self.reg[n] >> 8 * hi & 0xff

    def out(self, n):
        """the PWMn signal (P34 / P35 in control mode)"""
        en, alv = self.frcc >> (2 * n + 1) & 1, self.frcc >> (2 * n) & 1
        return (self.q[n] if en else 0) ^ (0 if alv else 1)

    def tick(self, t):
        for n in (0, 1):
            if not self.pwmm >> (4 * n + 1) & 1:
                continue
            if self.tbc.rise(TAP[self.pwmm >> (4 * n + 2) & 3], t):
                self.cnt[n] = self.reg[n] or 0
                self.q[n] = 1 if self.cnt[n] else 0
            elif self.cnt[n]:
                self.cnt[n] -= 1
                if not self.cnt[n]:
                    self.q[n] = 0
