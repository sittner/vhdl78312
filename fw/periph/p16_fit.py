#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""P16: the A/D converter's first ADF against the timer read, with the distances
read from the bus captures of `adsync` + MARK (build/periph/bench/p16_ADM/adsync_pPAD_0.txt), not from the emulator.
Per capture: t_tm = the TM0 read cycle (FF88H), t_w = the write cycle of ADM (the second FF68H cycle of SET1 ADM.7),
the ADIC polls (FFE0H reads); the poll that found ADF is the read right in front of CLR1 ADIC.7's read / write pair.
ADF k lies in (previous poll, finding poll]; with the period P (120 / 180, 1.2 a) the eight conversions intersect to
a window for the first ADF.  Times in states from the marker's ALE, each cycle's ALE fall (one sampling offset for all
reads, the same in every capture)."""
import sys

def cycles(path):
    out = []
    for l in open(path):
        f = l.split()
        try:
            t = float(f[0])
        except (ValueError, IndexError):
            continue
        kind = f[2]
        a = next((x[5:] for x in f if x.startswith('A0-7=')), None)
        hi = next((x[11:] for x in f if x.startswith('A13,12,9,8=')), None)
        out.append((t, kind, a, hi, 'spike' in l))
    return out


def fit(path, P):
    cyc = [c for c in cycles(path) if not c[4]]
    sfr = [(t, a) for t, k, a, hi, s in cyc if k == '-' and hi == '1111']
    t_tm = next(t for t, a in sfr if a == '88' and t > 0)
    t_w = [t for t, a in sfr if a == '68' and t > t_tm][1]
    e0 = [t for t, a in sfr if a == 'E0' and t > t_w]
    # CLR1 ADIC.7: two FFE0 cycles less than 6 states apart; the poll in front of the pair found the flag
    found, i = [], 0
    while i < len(e0) - 1:
        if e0[i + 1] - e0[i] < 6:
            found.append(i - 1)
            i += 2
        else:
            i += 1
    lo, hi = -1e9, 1e9
    prev_end = t_w
    for k, j in enumerate(found):
        a = e0[j - 1] if j - 1 >= 0 and (k == 0 or j - 1 > found[k - 1] + 2) else prev_end
        b = e0[j]
        lo, hi = max(lo, a - k * P), min(hi, b - k * P)
        prev_end = e0[j + 2] if j + 2 < len(e0) else b
    return t_tm, t_w, len(found), lo, hi


def main():
    for adm, P in (('13', 120), ('03', 180)):
        print(f'ADM {adm}H (P = {P}): pad, t_tm, t_w - t_tm, conversions, first ADF window behind the write, behind t_tm, (t - t_tm) mod 6')
        for pad in range(8):
            t_tm, t_w, n, lo, hi = fit(f'build/periph/bench/p16_{adm}/adsync_p{pad}_0.txt', P)
            print(f'  {pad}  {t_tm:7.2f}  {t_w - t_tm:6.2f}  {n}  ({lo - t_w:6.2f}, {hi - t_w:6.2f}]  ({lo - t_tm:6.2f}, {hi - t_tm:6.2f}]'
                  f'  {(lo - t_tm) % 6:5.2f} ... {(hi - t_tm) % 6:5.2f}')


if __name__ == '__main__':
    main()
