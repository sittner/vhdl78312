#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""P10, TxD half: from the captures of `txstf` mode 1 + MARK with TxD on CH4 (probe
set w18t): per capture the write of TXB (FF57H), the STIC polls (FFDEH) and the one that found STF (the poll right in
front of the `MOV STIC,#40H` write), the start bit's falling edge (pcap.rail_edges), the last read of RXB (FF56H) of
the monitor's call request.  Prints the wait write -> start bit, STF's window against the start bit, the distance of
the next two start bits, and (start - last RXB read) mod 192."""
import json
import glob
import sys
sys.path.insert(0, __file__.rsplit('/', 1)[0])
from p16_fit import cycles


def one(base):
    j = json.load(open(base + '.json'))
    c = [x for x in cycles(base + '.txt') if not x[4] and x[3] == '1111']
    sfr = [(t, a) for t, k, a, hi, s in c]
    w = [t for t, a in sfr if a == '57' and t > 0]
    rxb = [t for t, a in sfr if a == '56' and t < 0]
    de = [t for t, a in sfr if a == 'DE' and t > w[0]]
    # STIC: polls ~37 - 41 states apart; the clear (MOV STIC,#40H) follows the finding poll within 25 states
    found = next(i for i in range(len(de) - 1) if de[i + 1] - de[i] < 25)
    lo = de[found - 1] if found > 0 else w[0]
    hi = de[found]
    st = [t for t, k in j['edges']['TxD'] if k == 'falls']
    return dict(polls=j['result'][0], w=w[0], s=st[0], stf=(lo, hi), d2=st[1] - st[0] if len(st) > 1 else None,
                r=rxb[-1] if rxb else None)


def main():
    rows = []
    for f in sorted(glob.glob('build/periph/bench/p10t/txstf_p*_*.json')):
        b = f[:-5]
        x = one(b)
        rows.append(x)
        print(f'{b.rsplit("/", 1)[1]:14s} polls {x["polls"]}  write->start {x["s"] - x["w"]:7.1f}  STF in ({x["stf"][0] - x["s"]:7.1f}, '
              f'{x["stf"][1] - x["s"]:7.1f}] of the start  next start +{x["d2"]:7.2f}  '
              f'(start - last RXB read) mod 192 = {(x["s"] - x["r"]) % 192:6.1f}  write-RXB mod 192 = {(x["w"] - x["r"]) % 192:6.1f}')
    lo = max(r['stf'][0] - r['s'] for r in rows)
    hi = min(r['stf'][1] - r['s'] for r in rows)
    print(f'STF against the start bit, all captures together: ({lo:.1f}, {hi:.1f}]')


if __name__ == '__main__':
    main()
