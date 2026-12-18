# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Part 1: the clock chain, the time base counter with its taps, the refresh request and the watchdog
(circuit rows: 3.3 c "the figure: a 20-bit counter, three
multiplexers, an edge detector per user"; 3.7 H5 "the request is the selected tap's edge gated by RFEN only").

States are the CPU's (one fCLK period). An edge "at state t" acts at the start of state t: a register a read samples
in state t already holds what the edge put in.

The chain (m1.unit_cycle): one free-running divider, an edge every 3 states
for the counter unit, every second of them (6 states) for the timer unit; where it stands against a record is the
record's unknown `phase` (0 ... 5): the 3-state edges at t = phase (mod 3), the 6-state edges at t = phase (mod 6).
The one-shot's fCLK/12 is one more divider by two behind the 6-state edges, its half `h` the record's unknown
(P19 e / f measured the 12 states, r3/P19e2, r3/P19fm).

The time base counter (PDF 173 - 174): 20 bits of fCLK, cleared by RESET only, never stopped. Its value in state t is
(t0 + t) mod 2^20, t0 the record's unknown (from reset: the CPU session's goal 5). A tap TBCk falls when bits 0 ... k
roll over to 0: (t0 + t) mod 2^(k + 1) = 0. The timers' fCLK/128 is TBC6's falling edge (P12: the same place against
TBF across resets; results/ P12, P12_reset1 / 2).
"""


class Chain:
    def __init__(self, phase=0, h=0):
        self.phase, self.h = phase, h

    def e3(self, t):                    # the counter unit's clock (fCLK/3)
        return (t - self.phase) % 3 == 0

    def e6(self, t):                    # the timer unit's clock (fCLK/6)
        return (t - self.phase) % 6 == 0

    def e12(self, t):                   # the one-shot's fCLK/12: every second 6-state edge
        return (t - self.phase - 6 * self.h) % 12 == 0


class TBC:
    def __init__(self, t0=0):
        self.t0 = t0

    def value(self, t):
        return (self.t0 + t) & 0xfffff

    def bit(self, k, t):
        return (self.t0 + t) >> k & 1

    def fall(self, k, t):
        """TBCk falls at the start of state t"""
        return (self.t0 + t) % (2 << k) == 0

    def rise(self, k, t):
        return (self.t0 + t) % (2 << k) == 1 << k

    def e128(self, t):                  # the timers' fCLK/128 (TBC6, P12)
        return self.fall(6, t)


# ---- the refresh request (3.7; RFM FF41H: RFLV bit 7, RFEN bit 4, RFT bits 1 - 0) ----------------------------------
RFT_TAP = (3, 4, 5, 6)                  # RFT 00 ... 11: TBC3 ... TBC6 (16 / 32 / 64 / 128 states) [M: PDF 238]


def refresh_requests(tbc, rfm, t_from, t_to):
    """the states a refresh cycle is requested in: the selected tap's falling edge while RFEN = 1 (H5: RFLV gates
    only the pin, P13: 10H and 90H give the same loop count, results/ P13). Where the request becomes a bus cycle
    (the slot of a discarded prefetch, P17) is the bus unit's: the CPU machine's"""
    if not rfm & 0x10:
        return []
    k = RFT_TAP[rfm & 3]
    return [t for t in range(t_from, t_to) if tbc.fall(k, t)]


# ---- the watchdog (3.3; WDM FF42H: RUN bit 7, PRC bit 4, WDI2 - 0) -------------------------------------------------
WDI_TAP = {0: 6, 2: 8, 4: 10, 6: 12}    # WDI 000 / 010 / 100 / 110: TBC6 / 8 / 10 / 12 [M: PDF 176]


class Watchdog:
    """An 8-bit counter of the selected tap's falling edges (Figure 4-61, PDF 173): cleared by RESET and by a write of
    1 to RUN; the request is the carry out of bit 7 (256 counts) OR a write of 1 to RUN while bits 7 - 4 are all 0
    and RUN was already 1 (the window: "except just after the 0 to 1 transition", PDF 177). Measured: 256 counts of
    TBC6 / 8 / 10 / 12 (P20, results/ p20a), the window at 16 counts (p20b / p20c), counting in STOP's oscillation
    wait whatever RUN is and then requesting nothing (P28, g3/stopnmi_*)."""

    def __init__(self, tbc):
        self.tbc = tbc
        self.wdm = 0
        self.cnt = 0
        self.req = []                   # states a request is made in (the CPU's acceptance: IntCtl, PRC)

    def write(self, t, v):
        """WDM written (the special instruction); acts in state t"""
        if v & 0x80:
            if self.wdm & 0x80 and self.cnt < 16:
                self.req.append(t)
            self.cnt = 0
        self.wdm = v

    def tick(self, t):
        if not self.wdm & 0x80:
            return
        if self.tbc.fall(WDI_TAP[self.wdm & 6], t):
            self.cnt += 1
            if self.cnt == 256:
                self.req.append(t)
                self.cnt = 0

    # STOP's oscillation wait as a clocked part (the CPU machine's driver ticks it): osc_start in
    # the state of the NMI edge (the counter cleared, the time base counter `tbc` at its position then), osc_tick once
    # per state behind it; carry = the 256th fall of the WDM tap, the state the CPU clock runs again in
    osc = carry = False

    def osc_start(self, tbc):
        self.tbc, self.cnt, self.osc, self.carry = tbc, 0, True, False

    def osc_tick(self, t):
        if self.osc and not self.carry and self.tbc.fall(WDI_TAP[self.wdm & 6], t):
            self.cnt += 1
            self.carry = self.cnt == 256

    def osc_end(self):
        self.osc = self.carry = False
        self.cnt = 0

    def stop_wait(self, t_osc):
        """STOP released (P28): from the state the oscillator's first edge reaches the time base counter (t_osc, an
        input: the crystal's start-up is a property of the board, parked), the counter, cleared by STOP, counts 256
        periods of the WDM tap whatever RUN is; the CPU clock returns at the carry, which requests nothing. Returns
        the state the CPU clock runs again in: 256 tap periods behind t_osc, less the tap's phase there"""
        k = WDI_TAP[self.wdm & 6]
        t, n = t_osc, 0
        while True:
            if self.tbc.fall(k, t):
                n += 1
                if n == 256:
                    return t
            t += 1
