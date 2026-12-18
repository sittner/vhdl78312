#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The noise remover on INTE2 (the captures of set q54: a short HIGH pulse on CPU pin 20).

  inte2.py table DIR [DIR ...]        per capture of `cpubus.py nmi --turns` (CH2 = CPU pin 20): the short HIGH pulse's
                                      edges at several levels, in states from the marker's ALE (the zero of the cycle
                                      table), its top, whether it made the request (the marker behind it, not behind
                                      the long pulse), the first ALE of the release
  inte2.py fit DIR [DIR ...]          every reading "a request when the pin is high at N sampling edges in a row", the
                                      sampling edges at integer + PHI states from the marker's ALE, the pin read at the
                                      level VT: the captures each one gets wrong

Times: the zero is the marker write's ALE (falling edge, on the analog record; cpubus.pin_edges). The state clock's
edges lie at a fixed phase against it (every ALE of the tables is an integer number of states from it, +- 0.05).
"""
import glob
import os
import re
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'model', 'tools'))
import cpubus  # noqa: E402

LEVELS = tuple(round(0.8 + 0.1 * k, 1) for k in range(17))     # 0.8 ... 2.4 V
SMOOTH = 10e-9                      # s: the RC rise has ringing of a few 10 mV on it; a 10 ns average takes it out


def pulses(edges):
    """crossings [(states, kind)] -> [(rise, fall)] of HIGH pulses; a rise more than 20 states behind the last fall
    begins a new one (the first rise and the last fall of a group: ringing on the slow edge)"""
    out, cur = [], None
    for t, k in edges:
        if cur is not None and cur[1] is not None and k == 'rises' and t - cur[1] > 20:
            out.append(cur[:2])
            cur = None
        if cur is None:
            cur = [t if k == 'rises' else None, None, t]
        if k == 'rises' and cur[0] is None:
            cur[0] = t
        if k == 'falls':
            cur[1] = t
        cur[2] = t
    if cur is not None:
        out.append(cur[:2])
    return [q for q in out if q[0] is not None and q[1] is not None]


def capture(path):
    """one capture: dict with turns, top (V), made, ale (the release's first ALE), and per level (rise, fall) of the
    short pulse or None (its top below the level)"""
    cpubus.W = cpubus.WIRINGS['w19']
    z = np.load(path)
    v, xi, xo = z['v'], float(z['xi']), float(z['xo'])
    cyc = cpubus.decode(v, xi, xo, z)
    chk = open(path[:-4] + '.chk').read()
    m = re.search(r'short (\d+) turns', chk)
    r = {'name': os.path.basename(path)[:-4], 'turns': int(m.group(1)) if m else None, 'lv': {}}
    t0 = cpubus.marker_ns(cyc)
    r['ale'] = (cyc[0][0] - t0) / cpubus.STATE if cyc else None
    low = pulses(cpubus.pin_edges(v, xi, xo, z, cyc, thr=0.5, smooth=SMOOTH))
    if not low:
        return None
    short, sure = (low[0], low[1]) if len(low) > 1 else (low[0], None)
    r['short05'], r['sure'] = short, sure
    # made: the marker (state 0) comes before the long pulse: the short one made the request (test 0: the release;
    # test 1, the loop that polls the flag: the CPU runs all along, its first ALE in the window says nothing)
    r['made'] = sure is None or sure[0] > 0
    y, axi, axo = cpubus.volts(z, 2)
    for lv in LEVELS:
        p = [q for q in pulses(cpubus.pin_edges(v, xi, xo, z, cyc, thr=lv, smooth=SMOOTH)) if q[0] is not None
             and short[0] - 2 <= q[0] <= short[1] + 2]
        r['lv'][lv] = p[0] if p and p[0][1] is not None else None
    # the short pulse's top
    ys = np.convolve(y, np.ones(5) / 5, 'same')
    tm = cpubus.pin_edges(v, xi, xo, z, cyc, thr=0.5, smooth=SMOOTH)
    r['top'] = None
    if tm is not None:
        # pin_edges' axis: states = (t - tm) / STATE; find tm from one crossing: t of the analog sample at short[0]
        y5 = ys > 0.5
        ed = np.flatnonzero(y5[1:] != y5[:-1]) + 1
        if len(ed):
            k0 = ed[0]
            k1 = k0 + int((short[1] - short[0]) * cpubus.STATE * 1e-9 / axi) + 2
            r['top'] = float(ys[k0:k1].max())
    return r


def load(dirs):
    out = []
    for d in dirs:
        for p in sorted(glob.glob(os.path.join(d, 'nmi_*.npz')), key=lambda s: [int(x) for x in re.findall(r'\d+', os.path.basename(s))]):
            r = capture(p)
            if r is not None:
                r['dir'] = d
                out.append(r)
    return out


def table(rs):
    print(f'{"capture":12s} {"turns":>5s} {"top V":>5s} {"made":>4s} {"ALE":>8s}  ' + ' '.join(f'{lv:>13.1f}V' for lv in LEVELS))
    for r in sorted(rs, key=lambda r: (r['lv'][1.4][1] - r['lv'][1.4][0]) if r['lv'][1.4] else -1):
        cols = ' '.join(f'{p[0]:7.2f}+{p[1] - p[0]:5.2f}' if p else f'{"-":>14s}' for p in (r['lv'][lv] for lv in LEVELS))
        print(f'{r["name"]:12s} {r["turns"] or 0:5d} {r["top"] or 0:5.2f} {"yes" if r["made"] else "no":>4s} '
              f'{r["ale"] if r["ale"] is not None else float("nan"):8.2f}  {cols}')


def count(p, phi, per=1.0):
    """sampling edges at per * k + phi inside the pulse p = (rise, fall)"""
    if p is None:
        return 0
    a, b = p
    return max(0, int(np.floor((b - phi) / per)) - int(np.ceil((a - phi) / per)) + 1)


def fit(rs, show=25):
    best = []
    for lv in LEVELS:
        for per in (1.0, 0.5):
            for n in (1, 2, 3, 4, 5, 6):
                for phi in np.arange(0, per, 0.025):
                    bad = [r['name'] for r in rs if (count(r['lv'][lv], phi, per) >= n) != r['made']]
                    best.append((len(bad), lv, per, n, round(phi, 3), bad))
    best.sort(key=lambda x: x[0])
    print(f'{len(rs)} captures, {sum(r["made"] for r in rs)} made a request')
    for b in best[:show]:
        print(f'{b[0]:3d} wrong: level {b[1]} V, sampled every {b[2]} states, N = {b[3]}, at k * {b[2]} + {b[4]:.3f}: '
              f'{" ".join(b[5][:8])}')
    for per in (1.0, 0.5):
        for n in range(1, 7):
            e = min(b[0] for b in best if b[2] == per and b[3] == n)
            print(f'  every {per} states, N = {n}: at best {e} wrong')
    # the width alone (reading A): the best split by width at each level
    for lv in LEVELS:
        w = sorted(((r['lv'][lv][1] - r['lv'][lv][0]) if r['lv'][lv] else 0.0, r['made']) for r in rs)
        errs = min(sum(m for x, m in w[:i]) + sum(not m for x, m in w[i:]) for i in range(len(w) + 1))
        print(f'width alone at {lv} V: {errs} wrong at the best split')


def main():
    if len(sys.argv) < 3 or sys.argv[1] not in ('table', 'fit'):
        print(__doc__)
        return
    rs = load(sys.argv[2:])
    (table if sys.argv[1] == 'table' else fit)(rs)


if __name__ == '__main__':
    main()
