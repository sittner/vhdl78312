# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Part 6: the A/D converter's sequencer, timing only (circuit rows 3.1 c H1,
3.14 c G-1). The converted value is an input of the part.

Registers: ADM FF68H (CS 7, TRG 6, FR 4, ANI1 - 0 2 - 1, MS 0), ADCR FF6AH (read only), ADF in ADIC FFE0H [M: PDF
165 - 171].

H1 (3.1 c; r2 P1, p16_13 / p16_03 with the pads measured): a step counter 0 ... 9 on a step clock of 12 (FR = 1) or
18 (FR = 0) states, which is the timer chain's 6-state clock behind a divider by 2 or 3 that the start resets. A write
of ADM is in the register from its cycle's second state (a read sees it), and the sequencer sees CS = 1 one state
behind the end of the 3-state write cycle: the start is taken at the first 6-state edge at least SEEN = 4 states
behind the cycle's first state (with TRG = 1: at the first edge at or behind EXIF2's set signal); the ten steps run
from that edge; at the end of the tenth ADCR is loaded and ADF set (one state behind the edge, as every flag). So the
first conversion is 120 / 180 states from the edge, and the 7 ... 12 states 1.2 a found beyond one period are the
write-to-edge latency (4 ... 9) and the flag's state, not a synchroniser period: p16_13 / p16_03, 16 / 16 records with
the chain's phase the records pin (the TM0 read in front ends on the edge); SEEN = 2 (the write's acting state + 1)
fits 10 / 16, an extra 6-state period 0 / 16 (check lines). SEEN = 5 fits too: one state open. The next conversion
starts at once
("regardless of whether or not an interrupt request is acknowledged", PDF 169) with the next input in scan mode
(AN0 ... ANI, P3). A write of ADM while converting stops and initialises: no ADF, ADCR kept (P2); with CS = 1 a new
start. CS = 0 stops. TRG = 1 holds the sequencer until the first valid INTE2 edge (r3/p14b: no conversion while it
waits) and restarts it at every later one.
"""
import sim

SEEN = 4        # states from the write cycle's first state to the first state a 6-state edge can take CS in
SYNC = 0        # states spent behind the synchronising edge before the first step (the refuted reading of 1.2 a: 6)


class ADC:
    def __init__(self, chain, flags, value=lambda ch, t: 0xa2):
        self.ch, self.fl = chain, flags
        self.value = value
        self.adm = 0
        self.adcr = None
        self.pending = False            # a start waiting for the 6-state edge
        self.seen = 0
        self.t_end = None               # the state the running conversion ends in (its tenth step's edge)
        self.inp = 0
        self.log = []

    def owns(self, lo):
        return lo in (0x68, 0x6a)

    def when(self, lo, w, t0, n):
        return (t0 + (sim.WR if w == 'W' else 2), False)

    def period(self):
        return 120 if self.adm & 0x10 else 180

    def write(self, lo, v, t):
        if lo != 0x68:
            return
        self.adm = v
        self.t_end = None
        self.pending = bool(v & 0x80) and not v & 0x40
        self.seen = t - sim.WR + SEEN
        self.inp = 0 if not v & 1 else v >> 1 & 3

    def read(self, lo, t):
        return self.adm if lo == 0x68 else self.adcr

    def exif2(self, t):
        """EXIF2's set signal in state t (G-1): with CS = TRG = 1 a (re)start"""
        if self.adm & 0xc0 == 0xc0:
            self.t_end = None
            self.pending = True
            self.seen = t
            self.inp = 0 if not self.adm & 1 else self.adm >> 1 & 3

    def tick(self, t):
        if self.pending and self.ch.e6(t) and t >= self.seen:
            self.pending = False
            self.t_end = t + SYNC + self.period()
            self.log.append((t, 'start'))
        if self.t_end is not None and t == self.t_end:
            self.adcr = self.value(self.inp, t)
            self.fl.raised(0xffe0, t + 1)
            self.log.append((t, 'ADF'))
            if not self.adm & 1:                        # scan mode: AN0 ... ANI in turn
                self.inp = 0 if self.inp >= (self.adm >> 1 & 3) else self.inp + 1
            self.t_end = t + self.period()
