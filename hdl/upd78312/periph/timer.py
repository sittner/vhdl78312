# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Part 2: the timer unit (circuit rows 3.8 c: T-2, O-1 with two clock selectors,
the output flip-flop; 3.14 G for TRG).

Registers: TMC0 FF80H (TS0 7, TCLK0 6, MS0 5, MCLK0 4, ENTO0 3, ALV 2, TRG 1, MOD 0), TMC1 FF82H (TS1 7, TCLK1 6,
ENTO1 3, ALV 2), TM0 FF88H, MD0 FF8AH, TM1 FF8CH, MD1 FF8EH (16 bit, byte accessible); flags TMF0 FFCEH, TMF1 FFD0H,
TMF2 FFD2H [M: PDF 129 - 136].

State elements per timer: the 16-bit down counter TMn, the register MDn, TSn, a start request (TS written 1, or a valid
INTE2 edge with TRG = 1 for timer 0) served at the next count clock; timer 0 in one-shot mode: TM0 and MD0 are two
down counters, each with its run flip-flop (TS0, MS0) and its own clock selector (TCLK0, MCLK0); the output
flip-flops TO0 / TO1.

Timing (the machine's, 12.0 b): a write is taken on the timer clock edge its cycle ends on (`m1.unit_cycle`), a read
returns the register as it stands in the cycle's last state, a flag is set one state behind the edge that sets it
(`IntCtl.UF = -5` from the edge the machine counts as the underflow, which is the borrow edge + 6).
- Interval mode, T-2 (r3/P19h): the start is a request served at the next count clock: there the counter is preset
  from MDn, or, if it holds 0000H, borrows (flag and reload: NOTE 2, r2/P19c). The 6-state clock's first edge is the
  one the TS write ends on. Then one count per clock; the borrow out of 0000H sets the flag and reloads MDn (period
  MD + 1). A write of TMn reaches the counter, also while it counts (r2/P19d, both calls: the low byte 10H
  counted down from the write's edge; 10.4's "does not reach" was the sequence read without its absolute value).
- One-shot (MOD = 1), O-1 (r3/P19f40 ... 4A, P19fm): a write of TM0 (MD0) while that counter stands loads the byte and
  starts it (TS0 / MS0 set by hardware; the other byte kept: r2/P19a40); a write while it runs is ignored (r2/P19a40).
  It counts on its own clock (TCLK0 for TM0, MCLK0 for MD0: fCLK/12 or fCLK/128; r3/P19e1 - e3) and stops at the
  borrow out of 0000H, which clears TS0 / MS0, sets TMF0 / TMF1 and leaves 0000H. MD0 reads as its counter.
- TMF1 comes from MD0 in one-shot mode, from timer 1 otherwise; TMF2 from timer 1 [M: PDF 136].
- The output (P22 b, r2/P22b): a toggle flip-flop clocked by the flag's set pulse (TMF0 for TO0, TMF2 for TO1) while
  ENTOn = 1, cleared while ENTOn = 0; the signal is Q XOR NOT ALV (so a write that sets ENTO and ALV together starts
  at NOT ALV whatever ALV was before).
"""
import sim

TMC = (0x80, 0x82)
WRITE_COUNTED = True    # a byte written on an edge is counted at that edge (False, the refuted order: the write wins)
TMIC = (0xffce, 0xffd0, 0xffd2)


class Timer:
    def __init__(self, chain, tbc, flags, tm=(None, None), md=(None, None)):
        self.ch, self.tbc, self.fl = chain, tbc, flags
        self.tmc = [0, 0]
        self.cnt = list(tm)             # TM0, TM1 (None: not known)
        self.md = list(md)              # MD0 (in one-shot mode MD0's counter), MD1
        self.req = [False, False]       # a start request, served at the next count clock (T-2)
        self.run = [False, False]       # TS0, TS1 (TS0 = TM0 running in one-shot mode)
        self.ms0 = False                # MD0 running (one-shot)
        self.q = [0, 0]                 # the output toggle flip-flops' Q (cleared while ENTOn = 0)
        self.log = []
        self.hooks = []                 # f(i, t): TMFi's set pulse in state t (the real-time port's strobe)

    # -- the bus --------------------------------------------------------------------------------------------------
    def owns(self, lo):
        return 0x80 <= lo <= 0x8f and lo not in (0x81, 0x83, 0x84, 0x85, 0x86, 0x87)

    def when(self, lo, w, t0, n):
        if w == 'W':
            return (t0 + n, True)       # taken on the edge the cycle ends on, before that edge's count
        return (t0 + n - 1, False)      # read in the cycle's last state

    def oneshot(self):
        return self.tmc[0] & 1

    def write(self, lo, v, t):
        if lo in TMC:
            k = lo >> 1 & 1
            self.tmc[k] = v
            if self.oneshot() and k == 0:
                return                      # TS0 / MS0 are set by the counters' writes (PDF 135)
            if v & 0x80:
                self.req[k] = True
            else:
                self.run[k] = self.req[k] = False
            self._out(k)
            return
        k, reg, hi = (lo - 0x88) >> 2, (lo - 0x88) >> 1 & 1, lo & 1
        if k == 0 and self.oneshot():
            if reg == 0 and not self.run[0]:
                self.cnt[0] = _byte(self.cnt[0], hi, v)
                self.run[0] = True
            elif reg == 1 and not self.ms0:
                self.md[0] = _byte(self.md[0], hi, v)
                self.ms0 = True
            self.wedge = t
            return
        if reg == 1:
            self.md[k] = _byte(self.md[k], hi, v)
        else:                               # also while counting (r2/P19d: 10.4 read it wrongly, 12.2)
            self.cnt[k] = _byte(self.cnt[k], hi, v)
        self.wedge = t

    def read(self, lo, t):
        if lo in TMC:
            k = lo >> 1 & 1
            v = self.tmc[k] & 0x5f if k == 0 else self.tmc[k] & 0x7f
            v |= 0x80 if self.run[k] else 0
            if k == 0 and self.ms0:
                v |= 0x20
            return v
        k, reg, hi = (lo - 0x88) >> 2, (lo - 0x88) >> 1 & 1, lo & 1
        x = self.cnt[k] if reg == 0 else self.md[k]
        if x is None or not getattr(x, 'known', 0xffff) >> 8 * hi & 0xff:
            return None
        return x >> 8 * hi & 0xff

    # -- the input of TRG (3.14): EXIF2's set signal ---------------------------------------------------------------
    def exif2(self, t):
        if self.tmc[0] & 2 and not self.oneshot():
            self.req[0] = True

    # -- the clocks ------------------------------------------------------------------------------------------------
    def _clk(self, sel, t):
        return self.tbc.e128(t) if sel else self.ch.e6(t)

    def _flag(self, i, t):
        was = self.fl.reg.get(TMIC[i], 0x47) & 0x80
        self.fl.raised(TMIC[i], t + 1)
        self.log.append((t, f'TMF{i}'))
        for h in self.hooks:
            h(i, t + 1, was)
        k = {0: 0, 2: 1}.get(i)
        if k is not None and self.tmc[k] & 8:
            self.q[k] ^= 1

    def _out(self, k):
        if not self.tmc[k] & 8:
            self.q[k] = 0

    def to(self, k):
        """the TOn signal: Q XOR NOT ALV (3.8 c "Output"; inactive = NOT ALV: P22 b)"""
        return self.q[k] ^ (0 if self.tmc[k] & 4 else 1)

    def tick(self, t):
        for k in (0, 1):                # a counter with a byte not known counts into a value not known
            if isinstance(self.cnt[k], Unknown) and self.run[k]:
                self.cnt[k] = None
            if k == 0 and self.oneshot():
                self._oneshot(t)
                continue
            if not self._clk(self.tmc[k] & 0x40, t):
                continue
            if not WRITE_COUNTED and getattr(self, 'wedge', None) == t and not self.req[k]:
                continue
            if self.req[k]:
                self.req[k] = False
                self.run[k] = True
                if self.cnt[k] == 0:
                    self._uf(k, t)
                self.cnt[k] = self.md[k]
            elif self.run[k] and self.cnt[k] is not None:
                if self.cnt[k] == 0:
                    self._uf(k, t)
                    self.cnt[k] = self.md[k]
                else:
                    self.cnt[k] -= 1

    def _uf(self, k, t):
        for i in ((0,) if k == 0 else ((2,) if self.oneshot() else (1, 2))):
            self._flag(i, t)

    def _oneshot(self, t):
        if not WRITE_COUNTED and getattr(self, 'wedge', None) == t:
            return
        sel = lambda b: self.tbc.e128(t) if self.tmc[0] & b else self.ch.e12(t)
        if self.run[0] and self.cnt[0] is not None and sel(0x40):
            if self.cnt[0] == 0:
                self.run[0] = False
                self._flag(0, t)
            else:
                self.cnt[0] -= 1
        if self.ms0 and self.md[0] is not None and sel(0x10):
            if self.md[0] == 0:
                self.ms0 = False
                self._flag(1, t)
            else:
                self.md[0] -= 1


class Unknown(int):
    """a 16-bit register with one or both bytes not known: `known` is the mask of the known bits"""

    def __new__(cls, v, known):
        x = int.__new__(cls, v)
        x.known = known
        return x


def _byte(old, hi, v):
    """old with one byte written; a byte that was never written stays unknown (None when no byte is known)"""
    if old is None:
        old = Unknown(0, 0)
    known = getattr(old, 'known', 0xffff) | (0xff00 if hi else 0x00ff)
    new = (old & 0xff) | v << 8 if hi else (old & 0xff00) | v
    return int(new) if known == 0xffff else Unknown(new, known)
