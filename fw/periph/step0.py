#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The stored records first, before the third part's bench: what the sfrseq records of the second round
(build/periph/bench/r2/<job>/sfrseq_p0_K.{txt,json}) say beyond the result bytes.

  step0.py writes DIR       the pre list's SFR write cycles with their times (states from the marker's ALE) and each
                            sample's read cycle with its value: the input of every item below
  step0.py all              the items of 11.0 b in one pass (the numbers 11.0 quotes)

An internal SFR access shows on the bus as an ALE with the SFR's low address byte and no strobe (a '-' line of the
cpubus table); `MOV [HL],A` to FFxxH is such a cycle. The time of a line is its ALE's fall."""
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)
R2 = os.path.join(WORK, 'build', 'periph', 'bench', 'r2')
if not os.path.isdir(R2):
    R2 = os.path.join(WORK, 'assets', 'captures', '2026-11-28', 'periph', 'r2')


def lines(txt):
    out = []
    for s in open(txt):
        f = s.split()
        if len(f) < 4 or f[2] == 'spike' or 'spike' in f:
            continue
        try:
            t = float(f[0])
        except ValueError:
            continue
        a = int(f[3].split('=')[1], 16) if f[3].startswith('A0-7=') else None
        d = int(f[4].split('=')[1], 16) if len(f) > 4 and f[4].startswith('D0-7=') else None
        out.append((t, f[2], a, d))
    return out


def job(base):
    """(par, result, [(t, addr, value)] of the pre writes, [(t, value)] of the samples, [(t, addr, value)] post)"""
    js = json.load(open(base + '.json'))
    par, res = js['par'], js['result']
    n1, smp, n, n2 = par[:4]
    pre = [(par[4 + 2 * i], par[5 + 2 * i]) for i in range(n1)]
    post = [(par[4 + 2 * n1 + 2 * i], par[5 + 2 * n1 + 2 * i]) for i in range(n2)]
    ln = lines(base + '.txt')
    # the pre writes: the last n1 '-' cycles before the marker whose addresses are the list's, in order
    before = [x for x in ln if x[0] < 0 and x[1] == '-']
    w, j = [], len(before) - 1
    for a, v in reversed(pre):
        while j >= 0 and before[j][2] != a:
            j -= 1
        w.append((before[j][0] if j >= 0 else None, a, v))
        j -= 1
    w.reverse()
    # the samples: '-' cycles of the sampled address after the marker, each followed by the W of D1xx with its value
    s = []
    for i, x in enumerate(ln):
        if x[0] >= 0 and x[1] == '-' and x[2] == smp:
            nxt = next((y for y in ln[i + 1:i + 6] if y[1] == 'W'), None)
            s.append((x[0], nxt[3] if nxt else None))
    return par, res, w, s, post


def show(d):
    for base in sorted(glob.glob(os.path.join(d, 'sfrseq_p0_*.json'))):
        base = base[:-5]
        par, res, w, s, _ = job(base)
        print(os.path.relpath(base, ROOT))
        print('  writes: ' + '; '.join(f'FF{a:02X}={v:02X} @{t:+.1f}' if t is not None else f'FF{a:02X}={v:02X} @?'
                                      for t, a, v in w))
        print('  samples: ' + ' '.join(f'{t:.0f}:{v:02X}' if v is not None else f'{t:.0f}:?' for t, v in s[:60]))


def first(s, pred):
    for i, (t, v) in enumerate(s):
        if v is not None and pred(v):
            return i
    return None


def all_items():
    J = lambda name, k=0: job(os.path.join(R2, name, f'sfrseq_p0_{k}'))
    print('== P19 g: TMC0 while the one-shot runs (the result bytes in hex)')
    for nm in ('P19a40', 'P19a40L'):
        par, res, w, s, _ = J(nm)
        print(f'  {nm}: values {sorted(set(res))} = ' + ', '.join(f'{v:02X}H' for v in sorted(set(res))))
    print('== P19 a / b: the one-shot, start write -> end (states), sampled TMC0 (MS0) / TMIC1 (TMF1)')
    for nm, bit, what in (('P19a40L', 0x20, 'MS0 = 0'), ('P19b40L', 0x80, 'TMF1 = 1'), ('P19a40', 0x20, 'MS0 = 0'),
                          ('P19b40', 0x80, 'TMF1 = 1'), ('P19a', 0x20, 'MS0 = 0'), ('P19b', 0x80, 'TMF1 = 1')):
        for k in (0, 1):
            try:
                par, res, w, s, _ = J(nm, k)
            except FileNotFoundError:
                continue
            wl = [(t, a, v) for t, a, v in w if a in (0x8a, 0x8b)]
            if what == 'MS0 = 0':
                i = first(s, lambda v: not v & bit)
            else:
                i = first(s, lambda v: v & bit)
            ws = ' '.join(f'FF{a:02X}={v:02X}@{t:+.1f}' for t, a, v in wl)
            if i is None:
                print(f'  {nm}/{k}: {ws}; {what} never in {len(s)} samples (first {s[0][0]:.1f})')
            elif i == 0:
                print(f'  {nm}/{k}: {ws}; {what} already at the first sample {s[0][0]:+.1f}')
            else:
                print(f'  {nm}/{k}: {ws}; {what} between samples {s[i - 1][0]:+.1f} and {s[i][0]:+.1f}: '
                      + ' / '.join(f'{s[i - 1][0] - t:.1f} ... {s[i][0] - t:.1f} after FF{a:02X}' for t, a, v in wl))
    print('== P22 c: CLR1 from TO1, UDC1L samples (value, read time)')
    for k in (0,):
        par, res, w, s, _ = J('P22c', k)
        print('  writes: ' + '; '.join(f'FF{a:02X}={v:02X}@{t:+.1f}' for t, a, v in w))
        print('  samples: ' + ' '.join(f'{t:.0f}:{v}' for t, v in s[:40]))


def main():
    if len(sys.argv) == 3 and sys.argv[1] == 'writes':
        show(sys.argv[2])
    elif sys.argv[1:] == ['all']:
        all_items()
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main()
