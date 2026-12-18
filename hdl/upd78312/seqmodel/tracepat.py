#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Steady-state bus pattern of one copy from a decoded capture (model/tools/cpubus.py text, probe set w14 or w15):
copies of a known byte sequence, matched through the fetched data bits."""
import re


def load(path):
    cyc = []
    for l in open(path):
        f = l.split()
        if not f:
            continue
        t = float(f[0])
        m = re.search(r'([FRW\-]) (?:A12=(\d) A0-4=([0-9A-F]+)(?: D0-4=([0-9A-F]+))?|A0-7=([0-9A-F]+)(?: D0-7=([0-9A-F]+))?)', l)
        if m.group(3) is not None:
            a12, a, d, mask = int(m.group(2)), int(m.group(3), 16), m.group(4), 0x1f
        else:
            a12, a, d, mask = None, int(m.group(5), 16), m.group(6), 0xff
        cyc.append((t, m.group(1), a12, a, int(d, 16) if d else None, mask))
    return cyc


def classify(cyc, img, base=0xc000):
    """reads without A12 (probe set w15): fetch or data read, by following the fetch address through the code image
    (bytes at base...). A read is a fetch if it continues the fetch sequence, repeats one of the last 3 fetched bytes
    (refetch after a branch), or matches exactly one code address with its low byte and value (a jump target)."""
    code = {base + k: v for k, v in enumerate(img)}
    bylow = {}
    for a, v in code.items():
        bylow.setdefault((a & 0xff, v), []).append(a)
    cur = None
    out = []
    for c in cyc:
        t, kind, a12, a, d, mask = c
        if kind != 'F' or a12 is not None:
            out.append(c)
            continue
        hit = None
        if cur is not None:
            for k in (1, 0, -1, -2, -3):
                x = cur + k
                if (x & 0xff) == a and code.get(x) == d:
                    hit = x
                    break
        if hit is None:
            cand = bylow.get((a, d), [])
            if len(cand) == 1:
                hit = cand[0]
        if hit is None:
            out.append((t, 'R', 1, a, d, mask))
        else:
            cur = hit
            out.append((t, 'F', 0, a, d, mask))
    return out


def pattern(path, b, c0=4, drop_float=True, img=None):
    """(period, pattern) of copy c0 (times from its first fetch), or None; img: code image for w15 captures"""
    cyc = [c for c in load(path) if c[0] >= 0]
    if img is not None:
        cyc = classify(cyc, img)
    mask = cyc[0][5]
    if drop_float:          # ALE pulses with an undriven bus during counter waits
        cyc = [c for c in cyc if not (c[1] == '-' and c[3] == mask)]
    fetch = [c for c in cyc if c[1] == 'F' or (c[1] == 'R' and c[2] == 0)]
    n = len(b)
    bm = [x & mask if x is not None else None for x in b]
    def copies_ok(a0):          # the first byte fetched at a0 + k*n for 4 copies (refetches allowed)
        seen = {(c[3], c[4]) for c in fetch}
        return all(((a0 + k * n) % (mask + 1), bm[0]) in seen for k in range(4))
    j0 = next((j for j in range(len(fetch) - n) if all(bm[q] is None or fetch[j + q][4] == bm[q] for q in range(n))
               and copies_ok(fetch[j][3])), None)
    if j0 is None:
        return None
    a0 = fetch[j0][3]
    starts = {}                 # copy -> its first byte's last fetch (a taken branch refetches it)
    top = -1
    for c in fetch[j0:]:
        off = (c[3] - a0) % (mask + 1)
        if off % n == 0 and off // n >= top and off // n <= top + 1 or top < 0 and off % n == 0:
            starts[off // n] = c[0]
            top = off // n
    if c0 + 1 not in starts:
        return None
    t4, t5 = starts[c0], starts[c0 + 1]
    pat = []
    for t, kind, a12, a, d, _ in cyc:
        if t4 - 0.3 <= t < t5 - 0.3:
            if kind == 'F' or (kind == 'R' and a12 == 0):
                pat.append(f'{round(t - t4)}F{(a - a0) % (mask + 1) - c0 * n:+d}')
            else:
                pat.append(f'{round(t - t4)}{"I" if kind == "-" else kind}')
    return round(t5 - t4, 2), pat
