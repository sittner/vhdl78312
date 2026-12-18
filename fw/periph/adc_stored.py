#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""What the stored A/D run of 2026-11-27 (the capture set `2026-11-27/fwbench`, `adc_1.json`, outside the repository;
fw/remon/prog/adconv.asm, mode "seq") says about the converter's times, read from the raw poll counts.

The program starts the converter once (SET1 ADM.7) and then, per conversion, counts its polls of ADIC.7 until ADF is
set.  The loop's times in states are the emulator's cycle mode run of the same program (--bus-trace: the SFR cycles;
instruction and bus timing of that mode are the part of the emulator that is checked against chip captures, the
converter model is not used here):

    t = 0        the write cycle of SET1 ADM.7 starts
    t = 36       the first poll's read cycle of ADIC starts;  one poll more = 37 states
    found + 116  the next conversion's first poll (BF falls through, CLR1 ADIC.7, MOV A,ADCR, two stores, DBNZ, MOV B,#0)

A poll at t finds ADF when the flag was set at or before t (the read's and the write's sampling states inside their
three-state cycles are taken as equal; a difference shifts T1 by that many states and nothing else).
For every stored run: the set of (T1, P) = (time of the first ADF, period of the following ones) that gives exactly
the stored poll counts.

  adc_stored.py [FILE]
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)
FIRST, LOOP, NEXT = 36, 37, 116


def polls(t1, p, n):
    """the poll counts the loop sees for ADF at t1, t1 + p, ...; None if a flag would be lost (a second one set
    before the first is cleared: the count would still be 1, the model stays simple and refuses)"""
    out = []
    t = FIRST                       # time of the next poll
    for i in range(n):
        f = t1 + i * p
        k = 1
        while t < f:
            t += LOOP
            k += 1
        out.append(k)
        t += NEXT
    return out


def fit(seq, plo, phi, step=0.01):
    """ranges of T1 per P that reproduce seq"""
    res = {}
    p = plo
    while p <= phi + 1e-9:
        ok = [t1 for t1 in range(0, 400) if polls(t1, p, len(seq)) == seq]
        if ok:
            res[round(p, 2)] = (min(ok), max(ok))
        p += step
    return res


def main():
    fn = sys.argv[1] if len(sys.argv) > 1 else os.path.join(WORK, 'assets', 'captures', '2026-11-27', 'fwbench', 'adc_1.json')
    d = json.load(open(fn))
    for adm in sorted(d):
        v = d[adm]
        seq = [p for _, p in v['seq']]
        nom = 120 if v['fr'] else 180
        r = fit(seq, nom - 3, nom + 3)
        if not r:
            print(f'ADM {adm}  AN{v["input"]} FR={v["fr"]}: no (T1, P) with P in {nom - 3} ... {nom + 3} gives the stored counts')
            continue
        ps = sorted(r)
        t1 = r.get(float(nom))
        allt = (min(a for a, b in r.values()), max(b for a, b in r.values()))
        print(f'ADM {adm}  AN{v["input"]} FR={v["fr"]}: P = {ps[0]:.2f} ... {ps[-1]:.2f} states; '
              f'T1 = {allt[0]} ... {allt[1]} over that range; at P = {nom}: '
              + (f'T1 = {t1[0]} ... {t1[1]} (the first conversion {t1[0] - nom:+d} ... {t1[1] - nom:+d} states against P)' if t1 else 'no fit'))


if __name__ == '__main__':
    main()
