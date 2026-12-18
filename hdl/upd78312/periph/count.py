# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Part 3: the count unit with capture on CLR (circuit rows 3.9 c: K-1, Compare,
Pins, Capture) and the capture unit (3.10 c C-1).

Count unit registers: UDC0 FF1CH, UDC1 FF1EH, CR00 FF08H, CR01 FF0AH, CR10 FF0CH, CR11 FF0EH (16 bit), UDCC0 FF72H /
UDCC1 FF7AH (CS 7, COV 6, CUF 5, U/D 4 (1 = down), I/E 3, ENCLR 2, MOD 0), CRC FF74H (CM00 0, CM01 1, CM10 4, CM11 5;
1 = capture), flags CRF00 - CRF11 FFC0H - FFC6H [M: PDF 96 - 120].

State elements per channel: the 16-bit up / down counter UDCn; CS as the unit has taken it; the terminal flip-flop of
the modulo mode (K-1); the two capture / compare registers; the CLR pin's edge, delayed by the remover (F2).

Timing (the machine's, 12.0 b): the unit's clock is the chain's 3-state edge (fCLK/3). A write of a counter-unit
register ends two states behind an edge (`m1.unit_cycle`) and is taken at the next edge, before that edge's count; CS
counts from the edge after the one that took it (`m2.CU_START = 1`, q30 C). A read returns the register as it stands in
its cycle's last state, the state before the edge it ends on.
- Count: one step per edge on fCLK/3 (I/E = 0; the CI pin is at ground on this board, F13); normal mode wraps at
  FFFFH / 0000H (r2/P18a).
- K-1, the modulo mode (r2/P18b, P18c, P18f; r3/P18i1 - i4): a terminal flip-flop per channel, set by the count that
  brings the counter to CRn1 (up) or 0000H (down) by counting, or by a CLR clear; the next count clock clears (up) or
  presets from CRn1 (down) in place of counting, and clears the flip-flop. A CPU write of UDCn reaches the counter
  while it counts and does not touch the flip-flop; a write while CS = 0 clears it.
- Compare (normal mode): CRFn0 / CRFn1 set one state behind the edge given by `COMPARE` per channel (r2/P18e*,
  r4/B2e82 / e83): channel 0 at the match, channel 1 one count clock later.
- CLR (r2/P22c, r3/P22d1 / d2): the pin (here the chip's own TO1, P3.7) through the remover and an edge detector, F2
  states from the rising edge; in that state CRn0 captures UDCn (CMn0 = 1), and with ENCLR the counter is cleared at
  the next edge of the count clock, in place of its count (CLR_SYNC). So the capture takes the count before the
  clear (r3/P22d2: 0FH). F2 = 7 or 8 (fitted on r2/P22c call 0, both checked on the other three); taking the capture
  at the count edge too is refuted by r3/P22d1 (12 of 200 samples one period late, for every F2).
- CRn1 capture on TBF (CMn1 = 1): [M] only (no record).
"""
import sim

UDC = (0x1c, 0x1e)
UDCC = (0x72, 0x7a)
CRIC = (0xffc0, 0xffc2, 0xffc4, 0xffc6)         # CRF00, CRF01, CRF10, CRF11
COMPARE = {0: 'match', 1: 'next'}
#   per channel, with the chain's phase the records pin (the UDCC write's length): channel 1, CRF10: 'next', one state
#   behind the count clock AFTER the one that made the match (r2/P18e_cr83, both calls; 'match' refuted); channel 0,
#   CRF00: 'match', one state behind the edge that made it (r4/B2e83, both calls; 'next' refuted) - m2.IntCtl.CUF's
#   reading (q30 C). The same program and timing: the two channels differ by one count clock (12.2, open: why)
CAPTURE_AT_EDGE = False  # the refuted reading: the capture also waits for the count edge (r3/P22d1)
CLR_SYNC = True         # the CLR clear (and capture) is taken at the first count edge at or behind the remover's output
WRITE_COUNTED = True    # a UDC write taken on an edge is counted at that edge (as the timer's: 12.2)


class Count:
    def __init__(self, chain, flags, f2=None, clr_pin=None, udc=(None, None), cr=None):
        self.ch, self.fl = chain, flags
        self.f2 = f2
        self.clr_pin = clr_pin              # callable t -> level of CLR1 (None: the pin is low, as on this board)
        self.udc = list(udc)
        self.udcc = [0, 0]
        self.cs_from = [None, None]         # the edge that took CS = 1 (counting from the edge after it)
        self.term = [False, False]
        self.cr = dict(cr or {})            # 0x08 ... 0x0f -> byte
        self.crc = 0
        self.pend = []                      # [(state, n, what)] CLR events waiting for their state
        self.clr_last = [0, 0]
        self.match_due = {}
        self.log = []

    # -- bus ------------------------------------------------------------------------------------------------------
    def owns(self, lo):
        return 0x08 <= lo <= 0x0f or 0x1c <= lo <= 0x1f or lo in (0x72, 0x74, 0x7a)

    def when(self, lo, w, t0, n):
        if w == 'W':
            return (t0 + n + 1, True)       # taken at the edge after the cycle's end (2 states behind an edge)
        return (t0 + n - 1, False)

    def _cr(self, lo):
        a, b = self.cr.get(lo & ~1), self.cr.get(lo | 1)
        return None if a is None or b is None else a | b << 8

    def write(self, lo, v, t):
        if lo in UDCC:
            n = UDCC.index(lo)
            if v & 0x80 and self.cs_from[n] is None:
                self.cs_from[n] = t
            elif not v & 0x80:
                self.cs_from[n] = None
            self.udcc[n] = v
            return
        if lo == 0x74:
            self.crc = v
            return
        if 0x08 <= lo <= 0x0f:
            self.cr[lo] = v
            return
        n, hi = (lo - 0x1c) >> 1, lo & 1
        old = self.udc[n] if self.udc[n] is not None else 0
        self.udc[n] = (old & 0xff) | v << 8 if hi else (old & 0xff00) | v
        if self.cs_from[n] is None:
            self.term[n] = False
        if not WRITE_COUNTED:
            self.skip = (n, t)

    def read(self, lo, t):
        if lo in UDCC:
            n = UDCC.index(lo)
            return self.udcc[n]
        if lo == 0x74:
            return self.crc
        if 0x08 <= lo <= 0x0f:
            return self.cr.get(lo)
        n, hi = (lo - 0x1c) >> 1, lo & 1
        return None if self.udc[n] is None else self.udc[n] >> 8 * hi & 0xff

    # -- the CLR pin (channel 1: CLR1 = P3.7; channel 0's pin is IC16d's constant high on this board) -------------
    def clr_edge(self, n, t):
        """a rising edge at the pin in state t: the remover and the edge detector give it F2 states later"""
        if self.f2 is not None:
            self.pend.append((t + self.f2, n))

    # -- per state ------------------------------------------------------------------------------------------------
    def tick(self, t):
        if self.clr_pin is not None:
            lv = self.clr_pin(t)
            if lv and not self.clr_last[1]:
                self.clr_edge(1, t)
            self.clr_last[1] = lv
        edge = self.ch.e3(t)
        cleared = set()
        for p in [p for p in self.pend if p[0] <= t]:
            n = p[1]
            if len(p) == 2 and (edge or not CAPTURE_AT_EDGE):   # the remover's output: the capture now (r3/P22d1)
                self.pend.remove(p)
                self._capture(n)
                if self.udcc[n] & 4:
                    p = (t, n, 'clear')
                    self.pend.append(p)
            if len(p) == 3 and (edge or not CLR_SYNC):  # the clear at the count clock, in place of its count
                self.pend.remove(p)
                self.udc[n] = 0
                self.term[n] = False
                cleared.add(n)
        for n in (0, 1):
            if not edge or n in cleared or self.cs_from[n] is None or t <= self.cs_from[n] or self.udc[n] is None:
                continue
            if not WRITE_COUNTED and getattr(self, 'skip', None) == (n, t):
                continue
            self._count(n, t)

    def _capture(self, n):
        if self.crc & (0x10 if n else 0x01):           # CMn0: CRn0 <- UDCn
            v = self.udc[n]
            base = 0x0c if n else 0x08
            if v is not None:
                self.cr[base], self.cr[base + 1] = v & 0xff, v >> 8

    def _count(self, n, t):
        mod, down = self.udcc[n] & 1, self.udcc[n] & 0x10
        crn1 = self._cr(0x0e if n else 0x0a)
        if mod and self.term[n]:
            self.term[n] = False
            self.udc[n] = crn1 if down else 0
            return
        self.udc[n] = (self.udc[n] + (-1 if down else 1)) & 0xffff
        if mod:
            if (down and self.udc[n] == 0) or (not down and self.udc[n] == crn1):
                self.term[n] = True
                self.fl.raised(CRIC[2 * n + 1], t + 1)
            return
        # normal mode: CRFn0 / CRFn1 against CRn0 / CRn1 in compare mode
        for i, lo in ((0, 0x0c if n else 0x08), (1, 0x0e if n else 0x0a)):
            if self.crc & (1 << (4 * n + i)):
                continue
            if self._cr(lo) == self.udc[n]:
                mode = COMPARE[n] if isinstance(COMPARE, dict) else COMPARE
                if mode == 'match':
                    self.fl.raised(CRIC[2 * n + i], t + 1)
                else:
                    self.fl.raised(CRIC[2 * n + i], t + 3 + 1)    # the next count clock (3 states) + 1


class Capture:
    """The capture unit (3.10; CPTM FF64H: CT1 7, MOD1 4, CT0 3, MOD0 0; FRCC FF60H: OVF 7, CCLK 4, PWM bits 3 - 0;
    CPT0 FF10H, CPT1 FF12H). C-1: a 16-bit latch per channel loaded from the time base counter's slice (TBC2 - 17,
    CCLK = 1: TBC4 - 19) by a strobe: EXIFn's set signal (CTn = 0) or UDCn's count clock (CTn = 1), while MODn = 1
    (r2/P18g; r2/P18h: no strobe with CS = 0). A CPU write of CPTn is stored (r3/P25w); OVF is a flip-flop the carry of
    TBC17 / 19 sets and the bus writes both ways (r3/P25o1 - o3)."""

    def __init__(self, tbc, count, cpt=(None, None), frcc=None):
        self.tbc, self.cu = tbc, count
        self.cpt = list(cpt)
        self.cptm = 0
        self.frcc = frcc
        self.last = [None, None]

    def owns(self, lo):
        return lo in (0x10, 0x11, 0x12, 0x13, 0x60, 0x64)

    def when(self, lo, w, t0, n):
        return (t0 + (sim.WR if w == 'W' else 2), False)

    def frc(self, t):
        return self.tbc.value(t) >> (4 if self.frcc and self.frcc & 0x10 else 2) & 0xffff

    def write(self, lo, v, t):
        if lo == 0x64:
            self.cptm = v
        elif lo == 0x60:
            self.frcc = v
        else:
            n, hi = (lo - 0x10) >> 1, lo & 1
            old = self.cpt[n] or 0
            self.cpt[n] = (old & 0xff) | v << 8 if hi else (old & 0xff00) | v

    def read(self, lo, t):
        if lo == 0x64:
            return self.cptm
        if lo == 0x60:
            return self.frcc
        n, hi = (lo - 0x10) >> 1, lo & 1
        return None if self.cpt[n] is None else self.cpt[n] >> 8 * hi & 0xff

    def tick(self, t):
        if self.frcc is not None and self.tbc.value(t) % (1 << (20 if self.frcc & 0x10 else 18)) == 0:
            self.frcc |= 0x80
        for n in (0, 1):
            if not self.cptm & (1 << 4 * n):
                continue
            if self.cptm & (8 << 4 * n):            # CTn = 1: UDCn's count clock
                cu = self.cu
                if cu.ch.e3(t) and cu.cs_from[n] is not None and t > cu.cs_from[n]:
                    self.cpt[n] = self.frc(t)
