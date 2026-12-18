#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Counter-unit phase test (hdl/upd78312/seqmodel/README.md, "Peripheral bus"): each counter-unit form followed by k NOPs
(k = 0-3, 4 states each), so the form meets the 3-state counter clock at other phases. Timer: blocks of 8 and 24 pairs
(the difference removes the overhead). Bus traces: 8 pairs after the marker write.

  phase.py tests2.json outdir        writes outdir/p_time.json and outdir/p_trace.json (pack them with itest.py pack)
"""
import json
import sys

sys.path.insert(0, __file__.rsplit('/', 1)[0])
import campaign as C

FORMS = {                                     # counter-unit forms already traced once (busan_2026-11-14)
    'MOV r,CR01 (read)': [0x20, 0x0a],
    'MOV CR00,#byte (write)': [0x2b, 0x08, 0x76],
    'MOVW CR00,#word (write)': [0x0b, 0x08, 0x17, 0x72],
    'SET1 CR00.0 (RMW)': [0x08, 0x80, 0x08],
    'DEC CR01L (RMW)': [0x27, 0x0a],
    'ADD CR00,#byte (RMW)': [0x01, 0x68, 0x08, 0x22],
    'CMPW CR00,#word (read)': [0x01, 0x0f, 0x08, 0x9a, 0xca],
    'XCHW AX,CR00 (RMW)': [0x01, 0x1b, 0x08],
}


def main():
    pat = json.load(open(sys.argv[1]))['pat']
    out = sys.argv[2]
    tim, tr = [], []
    for name, b in FORMS.items():
        for k in range(4):
            for n in (8, 24):
                t = C.base()
                t.update(mn=f'{name} +{k} NOP', bytes=b + [0x00] * k, block=n, key=[b[0]])
                tim.append(t)
            t = C.base()
            t.update(mn=f'{name} +{k} NOP', bytes=b + [0x00] * k, block=8, key=[b[0]], trace=True)
            tr.append(t)
    json.dump({'pat': pat, 'tests': tim}, open(f'{out}/p_time.json', 'w'))
    json.dump({'pat': pat, 'tests': tr}, open(f'{out}/p_trace.json', 'w'))
    print(f'p_time {len(tim)}, p_trace {len(tr)} tests')


if __name__ == '__main__':
    main()
