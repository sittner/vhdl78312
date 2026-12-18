# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Reading the peripheral bench records.

A record's `.txt` is the cpubus table of the capture: one line per bus cycle, its ALE's fall in states from the marker
write's ALE, the kind (F fetch, R, W, '-' = a cycle with ALE and no strobe: an internal access), A0-7, D0-7 and the
high address bits the probe set has (A13, 12, 9, 8). An SFR access is a '-' line with A13, 12, 9, 8 = 1111. The
times are integers to +- 0.1 states (the state clock's edges lie at a fixed phase against the marker's ALE): they are
rounded. `.json` holds the program's parameters, the result bytes and the pin edges `pcap.py` took from the `.npz`.
"""
import ast
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)
REC = os.path.join(WORK, 'assets', 'captures', '2026-11-28', 'periph')
RES = os.path.join(ROOT, 'fw', 'periph', 'results')


BUILD = os.path.join(WORK, 'build', 'periph', 'bench')


def path(rel):
    """a record under the archive, or in build/periph/bench/ while a bench round's records are not yet archived (r4 was
    archived in the fifth part)"""
    p = os.path.join(REC, rel)
    if not os.path.exists(os.path.dirname(p)) and os.path.exists(os.path.dirname(os.path.join(BUILD, rel))):
        return os.path.join(BUILD, rel)
    return p


def cycles(base):
    """[(t, kind, lo, data, hi, t_float)] of a record (base without extension), in time order; spikes left out; t
    rounded to a state (late in a long record the float times are quantized to about half a state: see regular())"""
    out = []
    for s in open(base + '.txt'):
        f = s.split()
        if len(f) < 3 or 'spike' in f:
            continue
        try:
            t = float(f[0])
        except ValueError:
            continue
        kv = {x.split('=')[0]: x.split('=')[1] for x in f if '=' in x}
        lo = int(kv['A0-7'], 16) if 'A0-7' in kv else None
        d = int(kv['D0-7'], 16) if 'D0-7' in kv else None
        hi = kv.get('A13,12,9,8')
        out.append((round(t), f[2], lo, d, hi, t))
    return sorted(out, key=lambda c: c[5])         # the table's segments are not always in time order


def meta(base):
    j = json.load(open(base + '.json'))
    e = j.get('edges')
    if isinstance(e, str):
        e = ast.literal_eval(e)
    j['edges'] = e or {}
    return j


def sfrseq(base):
    """an `sfrseq` record (fw/periph/sfrseq.asm): (writes [(t, lo, v)] of the pre list, samples [(t, value)], the
    sampled SFR's low byte, the json). The pre list's writes are the last n1 SFR cycles before the marker whose
    addresses are the list's, in order (as fw/periph/step0.py); a sample is an SFR cycle of the sampled address
    after the marker, its value the byte of the W to D1xxH that follows it."""
    js = meta(base)
    par = js['par']
    n1, smp, n, n2 = par[:4]
    pre = [(par[4 + 2 * i], par[5 + 2 * i]) for i in range(n1)]
    cy = cycles(base)
    sfr = [c for c in cy if c[1] == '-' and c[4] == '1111']
    before = [c for c in sfr if c[0] < 0]
    w, j = [], len(before) - 1
    for a, v in reversed(pre):
        while j >= 0 and before[j][2] != a:
            j -= 1
        if j < 0:
            raise ValueError(f'{base}: write FF{a:02X} not in the record')
        w.append((before[j][0], a, v))
        j -= 1
    w.reverse()
    s = []
    for i, c in enumerate(cy):
        if c[0] >= 0 and c[1] == '-' and c[4] == '1111' and c[2] == smp:
            nxt = next((y for y in cy[i + 1:i + 6] if y[1] == 'W'), None)
            s.append((c[0], nxt[3] if nxt else None))
    s = s[:n]
    return w, regular(s, cy), smp, js


def sfrrot(base, lows=(0x8c, 0x03, 0x1e)):
    """an `sfrrot` record (fw/periph/sfrrot.asm): (writes as sfrseq, samples [(t, lo, value)] in turn, json)"""
    js = meta(base)
    par = js['par']
    n1 = par[0]
    pre = [(par[4 + 2 * i], par[5 + 2 * i]) for i in range(n1)]
    cy = cycles(base)
    before = [c for c in cy if c[0] < 0 and c[1] == '-' and c[4] == '1111']
    w, j = [], len(before) - 1
    for a, v in reversed(pre):
        while j >= 0 and before[j][2] != a:
            j -= 1
        w.append((before[j][0], a, v))
        j -= 1
    w.reverse()
    s = []
    for i, c in enumerate(cy):
        if c[0] >= 0 and c[1] == '-' and c[4] == '1111' and c[2] in lows:
            nxt = next((y for y in cy[i + 1:i + 6] if y[1] == 'W'), None)
            s.append((c[0], c[2], nxt[3] if nxt else None))
    return w, s[:3 * par[2]], js


def regular(s, cy):
    """sample times inside the loop from its period: late in a long record the ALE times are quantized to about half
    a state (the pods' sample interval), so a time is not rounded on its own there. The loop is fixed code: from the
    second sample on the distance is one constant S (the most common rounded distance; every raw distance must lie
    within 0.6 states of it, or the record's own times are kept)"""
    if len(s) < 4:
        return s
    raw = {c[0]: c[5] for c in cy}
    ft = [raw[t] for t, _ in s]
    d = [b - a for a, b in zip(ft[1:], ft[2:])]
    S = max(set(round(x) for x in d), key=lambda v: sum(1 for x in d if round(x) == v))
    if any(abs(x - S) > 0.6 for x in d):
        return s
    t1 = s[1][0]
    return [s[0]] + [(t1 + S * k, v) for k, (_, v) in enumerate(s[1:])]
