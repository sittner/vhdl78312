#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Gate 1: the core's bus cycles (tb_core's LOG) against a capture's (tools/capread.py on the raw record). Both in
crystal periods of fXX = 12 MHz (83.33 ns); an ALE pulse shorter than 100 ns in the capture is a switching spike (the
manual's 12.2, "Glitch output of ALE pin"), not a cycle. The cycles are compared in order: kind (- R W), the address
byte the pins show, the data byte, and the crystal periods since the cycle before (the chip's states: 8 per state
at fXX / 8, 2 at fXX / 2).

  capcmp.py CAPTURE.npz SIM.log [--show N] [--json OUT]
prints one line: cycles compared, equal in every field, the first difference (with the cycles around it)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import capread  # noqa: E402

XT = 1e9 / 12e6


def cap_cycles(path):
    out = []
    for t, hi, kind, a, d, lr, lw in capread.cycles(path):
        if hi < 100:
            continue
        out.append((t / XT, '-' if kind == '-' else kind, a, d))
    return out


def sim_cycles(path):
    out = []
    for ln in open(path):
        p = ln.split()
        if p[0] == 'end':
            break
        if p[1] in ('F', 'M', 'P'):
            continue
        out.append((float(p[0]), p[1], int(p[2], 16), None if p[3] == '--' else int(p[3], 16)))
    return out


def sim_log(path):
    """the extended log (tb_core.vhd's header): (cycles, refresh starts, RFM changes); a cycle is
    (t, kind, addr, data, tbc, hi, rom), a refresh (t, tbc), an RFM change (t, rfm, tbc)"""
    cyc, rf, rfm = [], [], []
    for ln in open(path):
        p = ln.split()
        if p[0] == 'end':
            break
        if p[1] == 'F':
            rf.append((float(p[0]), int(p[4])))
        elif p[1] in ('P', 'N', 'E'):                # the test bench's stimuli (requests, NMI, /EA)
            continue
        elif p[1] == 'M':
            rfm.append((float(p[0]), int(p[2], 16), int(p[4])))
        else:
            cyc.append((float(p[0]), p[1], int(p[2], 16), None if p[3] == '--' else int(p[3], 16), int(p[4]),
                        int(p[5], 16), p[6] == '1'))
    return cyc, rf, rfm


def compare(cap, sim):
    n = min(len(cap), len(sim))
    first = None
    eq = 0
    dt_bad = 0
    for i in range(n):
        c, s = cap[i], sim[i]
        same = c[1] == s[1] and c[2] == s[2] and (c[1] == '-' or c[3] == s[3])
        dtc = round(cap[i][0] - cap[i - 1][0]) if i else 0
        dts = round(sim[i][0] - sim[i - 1][0]) if i else 0
        ok = same and dtc == dts
        if ok:
            eq += 1
        if not ok and first is None:
            first = i
        if not same:
            return n, eq, first, i
        if dtc != dts:
            dt_bad += 1
    return n, eq, first, None


def walk(cap, sim):
    """in order while kind and address agree: (cycles walked, data differences, time differences, the first of
    each, the cycle where kind or address first differs or None)"""
    n = min(len(cap), len(sim))
    dd, td, fd, ft = 0, 0, None, None
    for i in range(n):
        c, s = cap[i], sim[i]
        if c[1] != s[1] or c[2] != s[2]:
            return i, dd, td, fd, ft, i
        if c[1] != '-' and c[3] != s[3]:
            dd += 1
            fd = i if fd is None else fd
        if i and round(c[0] - cap[i - 1][0]) != round(s[0] - sim[i - 1][0]):
            td += 1
            ft = i if ft is None else ft
    return n, dd, td, fd, ft, None


def fmt(c, prev):
    dt = '' if prev is None else f'+{round(c[0] - prev[0])}'
    return f'{c[1]} {c[2]:02X} {"--" if c[3] is None else "%02X" % c[3]} {dt}'


def main(a):
    cap = cap_cycles(a[0])
    sim = sim_cycles(a[1])
    show = int(a[a.index('--show') + 1]) if '--show' in a else 6
    n, eq, first, struct = compare(cap, sim)
    v = dict(capture=a[0], cap=len(cap), sim=len(sim), compared=n if struct is None else struct, equal=eq,
             first=first, struct=struct)
    print(f'capcmp {os.path.basename(os.path.dirname(a[0]))}/{os.path.basename(a[0])}: capture {len(cap)} cycles, '
          f'core {len(sim)}; in order up to {"the end" if struct is None else "cycle %d" % struct}: {eq} equal; '
          f'first difference {first}')
    if first is not None and show:
        for i in range(max(0, first - show), min(n, first + show)):
            print(f'  {i:6d}  chip {fmt(cap[i], cap[i - 1] if i else None):18s} core {fmt(sim[i], sim[i - 1] if i else None)}'
                  + ('   <--' if i == first else ''))
    if '--json' in a:
        json.dump(v, open(a[a.index('--json') + 1], 'w'))
    return v


if __name__ == '__main__':
    main(sys.argv[1:])
