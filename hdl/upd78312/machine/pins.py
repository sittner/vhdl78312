#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""uPD78312: what the pins do around a bus cycle, from the raw samples of the captures. The cycle tables (test_N.txt) keep one line per falling ALE edge; this tool goes back to the samples.

Time base: a cycle's time is the falling edge of its ALE; unit = one state (166.67 ns); negative = before it.
  T4     from when AD0-AD7 hold the cycle's low address byte (until ALE falls)
  T5     the same for the probed high address bits (wiring w17: A8, A9, A12, A13); '-' = they did not change in the
         12 states before the cycle
  D      T5 - T4 (negative: the high byte is on the pins earlier than the low byte)
  rise   the rising edge of the regular ALE (the last one before the fall, a dip of up to 2 samples merged)
  spike  the pods saw ALE high and low again in the state before the regular ALE (the "extra ALE pulse" of m1.py)
  with the analog record of ALE (CH1; times corrected by the skew measured in the capture):
  peak   the highest voltage in the state before the regular ALE's rising edge, and when (against the fall)
  wide   how long that excursion is above 1.4 V (ns; 0 = it stays below the pods' threshold)
  level  the regular ALE's high level (median)

  pins.py SET [SET ...] [-v] [--addr] [--only i,j,...]
        SET or iram:SET as for m1.py. Every cycle the machine starts in a capture that agrees in every cycle is
        measured and grouped by row and word (fetches as "fetch"); --addr splits the groups by the cycle's low
        address byte; -v prints every instance.
  pins.py raw SET N FROM TO      every edge of every channel between two states of test N (states from the marker);
                                 N = TEST_CAPTURE for a set of `cpubus.py nmi` (q29, q47 ...: CH2 is shown too), or a path
  pins.py cycles SET N FROM TO   every cycle between two states of test N with its pins, without the machine (for
                                 captures the machine cannot follow)
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..', 'model', 'tools'))
import m1                                                       # noqa: E402
import m2                                                       # noqa: E402
import m3                                                       # noqa: E402,F401  (the field rows: lists and strings run from them only)
import cpubus                                                   # noqa: E402

ST = cpubus.STATE * 1e-9             # s per state
HI = {8: 12, 9: 13, 12: 14, 13: 15}  # w17: address bit -> pod channel
BACK = 12                            # states searched before a cycle


class Cap:
    """one stored capture: pods, and the analog records if it has them (skew taken out)"""

    def __init__(self, path):
        z = np.load(path)
        self.v, self.xi, self.xo = z['v'], float(z['xi']), float(z['xo'])
        self.w17 = 'an1' in z
        self.astb = ((self.v >> 10) & 1).astype(np.int8)
        self.ad = self.v & 0xff
        self.hi = (self.v >> 12) & 0xf
        d = np.diff(self.astb)
        self.fall = np.flatnonzero(d == -1) + 1
        self.rise = np.flatnonzero(d == 1) + 1
        # the falls of regular ALE pulses: high for at least 0.4 state before (a spike is a few samples)
        k = np.searchsorted(self.rise, self.fall) - 1
        self.regular = self.fall[(k >= 0) & (self.fall - self.rise[np.maximum(k, 0)] >= int(0.4 * ST / self.xi))]
        rd, wr = (self.v >> 8) & 1, (self.v >> 9) & 1
        self.mark = None
        for k, f in enumerate(self.fall[:-1]):          # the marker write: 15H to D1E0H (data at the end of /WR)
            if self.ad[f - 2] == 0xe0:
                low = np.flatnonzero(wr[f:self.fall[k + 1]] == 0)
                if len(low) and self.ad[f + low[-1]] == 0x15:
                    self.mark = int(f)
                    break
        self.ale = self.a8 = None
        if self.w17:
            cpubus.W = cpubus.WIRINGS['w17']
            self.skew = cpubus.skew(self.v, self.xi, self.xo, z, 1, 10)[0]
            self.ale = cpubus.volts(z, 1)
            self.a8 = cpubus.volts(z, 3)

    def state(self, i):
        """sample index -> states from the marker write's ALE fall"""
        return (i - self.mark) * self.xi / ST

    def an_index(self, i):
        """pod sample index (may be fractional) -> index into the analog record at the same moment"""
        y, axi, axo = self.ale
        return int(round((self.xo + i * self.xi - self.skew - axo) / axi))

    def cycle(self, f):
        """the pins around the cycle whose ALE falls at sample f"""
        v, xi = self.v, self.xi
        n = int(BACK * ST / xi)
        a = int(self.ad[f - 2])
        j = f - 2
        while j > f - n and self.ad[j - 1] == a:
            j -= 1
        out = dict(a=a, t4=(j - f) * xi / ST, prev4=int(self.ad[j - 2]) if j > 2 else None)
        # the regular ALE: back from the fall, dips of up to 2 samples merged
        r = f - 1
        while r > f - n:
            if self.astb[r - 1] == 1:
                r -= 1
            elif self.astb[max(r - 3, 0):r].any() and (f - r) * xi < 0.9 * ST:
                r -= 1                                  # a short dip inside the pulse
            else:
                break
        # with a dip the pulse found above includes the spike: the regular rise is the last rise before the fall
        last = self.rise[self.rise < f]
        reg = int(last[-1]) if len(last) else r
        out['spike'] = reg != r or bool(((self.rise < reg) & (self.rise > reg - int(1.0 * ST / xi))).any())
        out['rise'] = (reg - f) * xi / ST
        if self.w17:
            h = int(self.hi[f - 2])
            j5 = f - 2
            while j5 > f - n and self.hi[j5 - 1] == h:
                j5 -= 1
            out['hi'] = h
            # unchanged since before the cycle before (its ALE fall): the high byte was not set for this cycle
            before = self.regular[self.regular < f - int(0.5 * ST / xi)]
            held = j5 <= f - n or (len(before) and j5 <= before[-1])
            out['t5'] = None if held else (j5 - f) * xi / ST
            out['prev5'] = int(self.hi[j5 - 2]) if j5 > 2 else None
            y, axi, axo = self.ale
            fa, ra = self.an_index(f - 0.5), self.an_index(reg - 0.5)
            hi = y[ra:fa]
            out['level'] = float(np.median(hi)) if len(hi) else 0.0
            # the analog rising edge of the regular ALE: back from the middle of the pulse to below the threshold
            k = (ra + fa) // 2
            while k > 0 and y[k] > cpubus.THR:
                k -= 1
            lo = max(k - int(1.0 * ST / axi), 0)
            win = y[lo:k - int(6e-9 / axi)]
            if len(win):
                pk = int(np.argmax(win))
                out['peak'] = float(win[pk])
                out['tpeak'] = ((lo + pk) - fa) * axi / ST
                out['wide'] = float((win > cpubus.THR).sum() * axi * 1e9)
                out['base'] = float(np.median(win))
        return out


def collect(sets, only=None):
    """[(set, test, name of the test, state, kind, row, word index, the row's words, pins)] for every cycle the
    machine starts in the captures that agree in every cycle"""
    rows = []
    orig = m1.pulses_of

    def hook(setname, i, path, lo, hi, real):
        cap = Cap(path.replace('.txt', '.npz'))
        if cap.mark is None:
            return
        falls = {}
        for f in cap.regular:
            falls.setdefault(int(round(cap.state(f))), []).append(int(f))
        for t, kind, name, idx, row in m1.BUSLOG:
            if not lo <= t < hi or t not in falls:
                continue
            f = falls[t][-1]                               # the regular fall (a spike's fall is earlier)
            rows.append((setname, i, t, kind, name, idx, row, cap.cycle(f)))

    m1.pulses_of = hook
    m1.PULSES, m1.TRACE = {}, []
    for s in sets:
        m1.BUSLOG = []
        iram = s.startswith('iram:')
        name = s.split(':')[-1]
        tests = m1.tests_of(os.path.join(m1.WORK, 'build', 'itest', 'bq', name + '_trace.json'))
        for i in range(len(tests)):
            if only is not None and i not in only:
                continue
            m1.BUSLOG.clear()
            m2.quiet(m1.check_iram if iram else m1.check, name, 0, {i})
    m1.pulses_of, m1.PULSES, m1.TRACE, m1.BUSLOG = orig, None, None, None
    return rows


def rng(xs, fmt='{:+.2f}'):
    xs = [x for x in xs if x is not None]
    if not xs:
        return '-'
    xs = sorted(xs)
    med = xs[len(xs) // 2]
    return fmt.format(med) + ('' if xs[0] == xs[-1] else ' (' + fmt.format(xs[0]) + ' .. ' + fmt.format(xs[-1]) + ')')


def report(rows, by_addr=False, verbose=False):
    groups = {}
    for setname, i, t, kind, name, idx, row, p in rows:
        hi5 = f'{p["prev5"]:04b}>{p["hi"]:04b}' if 't5' in p and p['t5'] is not None else ''
        key = (name or 'fetch', kind, idx + 1 if name else 0, row, f'{p["a"]:02X}' if by_addr else '', hi5)
        groups.setdefault(key, []).append((setname, i, t, p))
    print('row / word (the row), A13 A12 A9 A8 before > in the cycle: instances; T4; T5; D = T5 - T4; ALE rise; spikes seen by '
          'the pods; analog: peak V (when), ns above 1.4 V, regular level')
    for key in sorted(groups):
        name, kind, idx, row, addr, hi5 = key
        g = groups[key]
        ps = [x[3] for x in g]
        d = [p['t5'] - p['t4'] for p in ps if p.get('t5') is not None]
        line = (f'{name:20s} {kind:5s} word {idx} [{row}]' + (f' A={addr}' if addr else '') + (f' {hi5}' if hi5 else ' (high bits unchanged)' if 't5' in ps[0] else '')
                + f': n {len(g)}; T4 {rng([p["t4"] for p in ps])}; T5 {rng([p.get("t5") for p in ps])}; D {rng(d)}; rise {rng([p["rise"] for p in ps])}; '
                + f'spikes {sum(p["spike"] for p in ps)}')
        if 'peak' in ps[0]:
            line += (f'; peak {rng([p.get("peak") for p in ps], "{:.2f}")} V at {rng([p.get("tpeak") for p in ps])}, '
                     f'{rng([p.get("wide") for p in ps], "{:.0f}")} ns, level {rng([p.get("level") for p in ps], "{:.2f}")} V')
        print(line)
        if verbose:
            for setname, i, t, p in g:
                print(f'      {setname} {i} state {t}: A={p["a"]:02X} (from {p["prev4"]:02X}) T4 {p["t4"]:+.2f}'
                      + (f' T5 {p["t5"]:+.2f}' if p.get('t5') is not None else '') + f' rise {p["rise"]:+.2f}'
                      + (' spike' if p['spike'] else '')
                      + (f' peak {p["peak"]:.2f} V at {p["tpeak"]:+.2f}, {p["wide"]:.0f} ns' if 'peak' in p else ''))


def cap_path(setname, n):
    """the capture N of a set: test_N.npz of a bench.sh set; for a set taken through `cpubus.py nmi` (m2.NMISETS)
    N is TEST_CAPTURE (nmi_TEST_CAPTURE.npz in the first of the set's folders that has it); or a path"""
    if os.path.exists(str(n)):
        return str(n)
    if setname in m2.NMISETS:
        for d in m2.NMISETS[setname][0].split():
            q = os.path.join(m1.WORK, d, f'nmi_{n}.npz')
            if os.path.exists(q):
                return q
        sys.exit(f'{setname}: no capture nmi_{n}.npz (N is TEST_CAPTURE for a set of cpubus.py nmi)')
    return os.path.join(m1.WORK, 'build', 'itest', 'bq', setname, f'test_{n}.npz')


def raw(setname, n, s0, s1):
    path = cap_path(setname, n)
    cap = Cap(path)
    names = {8: '/RD', 9: '/WR', 10: 'ALE', 11: '/RESET', 12: 'A8', 13: 'A9', 14: 'A12', 15: 'A13'}
    i0, i1 = [int(cap.mark + s * ST / cap.xi) for s in (s0, s1)]
    ev = []
    v = cap.v
    for i in range(max(i0, 1), min(i1, len(v))):
        if v[i] != v[i - 1]:
            x = int(v[i] ^ v[i - 1])
            what = []
            if x & 0xff:
                what.append(f'AD {int(v[i - 1]) & 0xff:02X}>{int(v[i]) & 0xff:02X}')
            what += [f'{names[b]} {"rises" if v[i] >> b & 1 else "falls"}' for b in range(8, 16) if x >> b & 1]
            ev.append((cap.state(i - 0.5), 'pods  ', ', '.join(what)))
    if cap.w17:
        z = np.load(path)
        ch2 = [(cpubus.volts(z, 2), 'CH2 (pin 17 / 20)')] if 'an2' in z else []
        for (y, axi, axo), nm in [(cap.ale, 'ALE'), (cap.a8, 'A8')] + ch2:
            a0, a1 = cap.an_index(i0), cap.an_index(i1)
            hi = y[a0:a1] > cpubus.THR
            for k in np.flatnonzero(hi[1:] != hi[:-1]) + 1:
                t = (axo + (a0 + k - 0.5) * axi + cap.skew - cap.xo) / cap.xi
                ev.append((cap.state(t), 'analog', f'{nm} {"rises" if hi[k] else "falls"} through 1.4 V'))
    for t, src, what in sorted(ev):
        print(f'{t:9.2f}  {src}  {what}')


def cycles(setname, n, s0, s1):
    cap = Cap(cap_path(setname, n))
    rd, wr = (cap.v >> 8) & 1, (cap.v >> 9) & 1
    prev = None
    for k, f in enumerate(cap.regular):
        t = cap.state(f)
        if not s0 <= t <= s1:
            continue
        nxt = cap.regular[k + 1] if k + 1 < len(cap.regular) else len(cap.v)
        p = cap.cycle(int(f))
        kind = 'W' if (wr[f:nxt] == 0).any() else 'R' if (rd[f:nxt] == 0).any() else '-'
        print(f'{t:8.2f} {"" if prev is None else f"{t - prev:5.2f}":>5s} {kind} A0-7={p["a"]:02X}'
              + (f' A13,12,9,8={p["hi"]:04b}' if 'hi' in p else '') + f'  T4 {p["t4"]:+.2f}'
              + (f' T5 {p["t5"]:+.2f} (from {p["prev5"]:04b})' if p.get('t5') is not None else ' T5 -' if 'hi' in p else '')
              + f' ALE rise {p["rise"]:+.2f}' + (' spike' if p['spike'] else '')
              + (f' peak {p["peak"]:.2f} V at {p["tpeak"]:+.2f}' if 'peak' in p else ''))
        prev = t


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['raw'] and len(a) == 5:
        raw(a[1], a[2], float(a[3]), float(a[4]))
    elif a[:1] == ['cycles'] and len(a) == 5:
        cycles(a[1], a[2], float(a[3]), float(a[4]))
    elif a:
        only = None
        if '--only' in a:
            k = a.index('--only')
            only = {int(x) for x in a[k + 1].split(',')}
            del a[k:k + 2]
        sets = [x for x in a if not x.startswith('-')]
        report(collect(sets, only), '--addr' in a, '-v' in a)
    else:
        print(__doc__)
