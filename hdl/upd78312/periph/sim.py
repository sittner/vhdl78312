# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The frame every part runs in: SFR cycles in, read values and flag states
out, one state at a time.

An access is (t0, 'R' / 'W', lo, value): the cycle's first state (its ALE), the SFR's low address byte, the byte
written (or read, for the comparison). The cycle's length is the CPU machine's (`m1.unit_cycle`: the counter unit's
and the timer unit's registers end on their clock; `m1.PWM_WRITE`: a PWM0 write has two states; every other SFR
cycle three). Which state of its cycle an access acts in is the owning part's (`Part.when`); the defaults are the
machine's: a write acts in its cycle's second state (`IntCtl.WR`), a request flag is read in the cycle's first
(`IntCtl.RD`) and seen one state behind its set (`IntCtl.AGE`), a unit register is read in the cycle's last state.

Per state t the driver runs: the writes that act at the start of state t on a unit's clock edge ("pre": the edge
takes them), every part's tick(t) (the clock edges of state t), then the other writes and the reads of state t."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'machine'))
import m1  # noqa: E402
import m2  # noqa: E402

WR, RD, AGE = m2.IntCtl.WR, m2.IntCtl.RD, m2.IntCtl.AGE
ICREG = set(m2.ICREG)
ALL_TAKEN = os.environ.get('PERIPH_ALL_TAKEN', '1') == '1'   # 14.2 / 14.7: every request flag is taken on the scan's
#   phase (STF: 55 deciding calls; TMF0: r7/b12b); PERIPH_ALL_TAKEN=0 runs the refuted alternative (set directly)


def cyc_len(lo, w, t0, phase):
    if w == 'W' and lo in m1.PWM_WRITE:
        return 2
    return m1.unit_cycle(lo, w, t0, phase)


class Flags:
    """The request flags (bit 7 of each xxIC); the other bits are plain store here (the CPU machine's IntCtl owns the
    mask, the level and the macro service bits)"""

    def __init__(self):
        self.reg = {}
        self.vis = {}                       # register -> the first state a read (in its first state) sees the flag
        self.log = []
        self.w_any = None                   # the ALE of the last write to any interrupt control register (the scan)
        self.w_own = {}                     # ... to each register (the refuted alternative 'stic', 14.1)

    def owns(self, lo):
        return 0xff00 | lo in ICREG

    def when(self, lo, w, t0, n):
        return (t0 + (WR if w == 'W' else RD), False)

    def raised(self, a, t):
        """the source of register a sets its flag in state t"""
        if ALL_TAKEN and not getattr(self, '_in_take', False) and self.w_any is not None and (t - self.w_any) % 2:
            t += 1                                      # (the test of 14.3: every source taken on the scan's phase)
        b = self.reg.get(a, 0x47)
        if not b & 0x80:
            self.reg[a] = b | 0x80
            self.vis[a] = t + AGE
        self.log.append((t, a))

    def taken(self, a, t, how='scan'):
        """a source raises register a's flag in state t and the register takes it on the scan's 2-state phase (14.1,
        STF: 55 deciding calls): at the first state s >= t with s - w even, w the ALE of the last write to any
        interrupt control register (the scan counter is cleared by such a write and counts every 2 states:
        m2.IntCtl.clear). how: 'scan'; the refuted 'stic' (the register's own last write); 0 / 1 (a fixed extra state).
        With no write in the window the phase is the record's: w = None takes s = t. Returns s"""
        if how in (0, 1):
            s = t + how
        else:
            w = self.w_any if how == 'scan' else self.w_own.get(a)
            s = t if w is None or (t - w) % 2 == 0 else t + 1
        self._in_take = True
        self.raised(a, s)
        self._in_take = False
        return s

    def write(self, lo, v, t):
        a = 0xff00 | lo
        self.w_any = self.w_own[a] = t - WR             # t is the acting state: the cycle's ALE is WR earlier
        old = self.reg.get(a, 0x47)
        self.reg[a] = v
        if v & 0x80 and not old & 0x80:
            self.vis[a] = t

    def read(self, lo, t):
        a = 0xff00 | lo
        b = self.reg.get(a, 0x47)
        if b & 0x80 and self.vis.get(a, 0) > t:
            b &= 0x7f
        return b

    def tick(self, t):
        pass


def run(parts, accesses, phase, t_end=None, inputs=()):
    """replay `accesses` through `parts` (the first part that owns an address takes it). inputs: [(t, part, method,
    args)] called at the start of state t, before the ticks (pin events). Returns [(t0, lo, value read)] for the
    reads, in order"""
    ev = []
    for t0, w, lo, v in accesses:
        p = next((p for p in parts if p.owns(lo)), None)
        if p is None:
            raise KeyError(f'no part for FF{lo:02X}')
        n = cyc_len(lo, w, t0, phase)
        ts, pre = p.when(lo, w, t0, n)
        ev.append((ts, 0 if pre else 1, t0, w, lo, v, p))
    ev.sort(key=lambda e: (e[0], e[1], e[2]))
    inp = sorted(inputs, key=lambda x: x[0])
    t = min([e[0] for e in ev] + [x[0] for x in inp])
    t_end = t_end if t_end is not None else max(e[0] for e in ev) + 1
    out, i, j = [], 0, 0
    while t <= t_end:
        while j < len(inp) and inp[j][0] <= t:
            getattr(inp[j][1], inp[j][2])(*inp[j][3])
            j += 1
        while i < len(ev) and ev[i][0] == t and ev[i][1] == 0:
            _, _, t0, w, lo, v, p = ev[i]
            p.write(lo, v, t) if w == 'W' else None
            i += 1
        for p in parts:
            p.tick(t)
        while i < len(ev) and ev[i][0] == t:
            _, _, t0, w, lo, v, p = ev[i]
            if w == 'W':
                p.write(lo, v, t)
            else:
                out.append((t0, lo, p.read(lo, t)))
            i += 1
        t += 1
    return out
