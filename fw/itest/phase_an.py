#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Analysis of the counter-unit phase test (fw/itest/phase.py): timer periods per pair, and the bus pattern of one
steady-state copy per trace (times in states from the copy's first fetch; I = internal cycle with its low address byte).

  phase_an.py build/itest/phase
"""
import json
import sys

sys.path.insert(0, __file__.rsplit('/', 1)[0])
import phase as P

D = sys.argv[1] if len(sys.argv) > 1 else 'build/itest/phase'


def ticks(r):
    x = bytes.fromhex(r)
    return ((x[20 + 0x1c] | x[20 + 0x1d] << 8) - (x[20 + 0x1e] | x[20 + 0x1f] << 8)) & 0xffff


def timer():
    t = json.load(open(f'{D}/p_time.json'))['tests']
    r = json.load(open(f'{D}/p_time_dev.json'))['results']
    out = {}
    for i in range(0, len(t), 2):
        a, b = ticks(r[i]), ticks(r[i + 1])          # blocks of 8 and 24 pairs
        out[t[i]['mn']] = (b - a) * 6 / 16
    return out


def copy_pattern(path, b):
    cyc = []
    for l in open(path).read().splitlines():
        f = l.split()
        if len(f) < 4:
            continue
        t = float(f[0])
        kind = f[2] if len(f) > 4 or f[2] in 'FWR-' else f[1]
        rest = l[l.index(kind + ' A0-7='):].split()
        a = int(rest[1].split('=')[1], 16)
        d = int(rest[2].split('=')[1], 16) if len(rest) > 2 else None
        cyc.append((t, rest[0], a, d))
    cyc = [c for c in cyc if c[0] >= 0]
    fetch = [c for c in cyc if c[1] == 'F']
    n = len(b)
    for j in range(len(fetch) - n):                    # first copy: fetched bytes = the pair's bytes
        if [fetch[j + q][3] for q in range(n)] == b:
            a0 = fetch[j][2]
            break
    else:
        return None
    starts = []
    for c in cyc:                                      # first fetch of each copy (address a0 + k*n, low byte)
        if c[1] == 'F' and (c[2] - a0) % 256 % n == 0 and (c[2] - a0) % 256 // n < 8:
            starts.append((c[0], (c[2] - a0) % 256 // n))
    st = dict((k, t) for t, k in reversed(starts))
    if 5 not in st or 4 not in st:
        return None
    t4, t5 = st[4], st[5]
    pat = []
    for t, kind, a, d in cyc:
        if t4 <= t < t5:
            if kind == 'F':
                pat.append(f'{t - t4:.1f}F+{(a - a0) % 256 - 4 * n}')
            else:
                pat.append(f'{t - t4:.1f}{"I" if kind == "-" else kind}{a:02X}')
    return t5 - t4, pat


def main():
    tim = timer()
    tests = json.load(open(f'{D}/p_trace.json'))['tests']
    for i, t in enumerate(tests):
        r = copy_pattern(f'{D}/trace/test_{i}.txt', t['bytes'])
        per, pat = r if r else (float('nan'), ['?'])
        print(f'{t["mn"]:34s} timer {tim[t["mn"]]:6.2f} bus {per:6.2f}  {" ".join(pat)}')


if __name__ == '__main__':
    main()
