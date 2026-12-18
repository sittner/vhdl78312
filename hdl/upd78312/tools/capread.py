#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The chip's bus cycles read from a capture's raw pod record (DIR/NAME.npz, wiring w16 / w17: D0-D7 = AD0-AD7,
D8 = /RD, D9 = /WR, D10 = ALE, D11 = /RESET). Written for the VHDL core's gate 1 (hdl/upd78312/README.md 2); it
does not use the CPU machine. One line per ALE falling edge:

  t_ns  ale_high_ns  kind  addr  data  rd_ns wr_ns

t_ns from the rising edge of /RESET (reset captures) or from the record's start; kind '-' (no strobe in the cycle),
'R' (/RD low), 'W' (/WR low); addr = AD0-7 two samples before ALE falls; data = AD0-7 in the strobe's last low
sample; rd_ns / wr_ns = how long the strobe was low.

  capread.py dump FILE.npz [first [count]]
"""
import sys

import numpy as np


def cycles(path):
    z = np.load(path)
    v = z['v'].astype(np.int64)
    xi = float(z['xi']) * 1e9
    astb, rd, wr, rst = (v >> 10) & 1, (v >> 8) & 1, (v >> 9) & 1, (v >> 11) & 1
    up = np.flatnonzero((rst[:-1] == 0) & (rst[1:] == 1)) + 1
    i0 = int(up[0]) if len(up) else 0
    d = np.diff(astb)
    fall, rise = np.flatnonzero(d == -1) + 1, np.flatnonzero(d == 1) + 1
    fall = fall[fall > i0]
    out = []
    for k, f in enumerate(fall):
        r = rise[rise < f]
        hi = (f - r[-1]) * xi if len(r) else 1e9
        nxt = fall[k + 1] if k + 1 < len(fall) else len(v)
        srd = np.flatnonzero(rd[f:nxt] == 0)
        swr = np.flatnonzero(wr[f:nxt] == 0)
        kind = 'W' if len(swr) else 'R' if len(srd) else '-'
        a = int(v[f - 2] & 0xff)
        st = swr if len(swr) else srd
        dat = int(v[f + st[-1]] & 0xff) if len(st) else None
        out.append(((f - i0) * xi, hi, kind, a, dat, len(srd) * xi, len(swr) * xi))
    return out


def main(a):
    if a[0] == 'dump':
        c = cycles(a[1])
        lo = int(a[2]) if len(a) > 2 else 0
        n = int(a[3]) if len(a) > 3 else len(c)
        prev = None
        for t, hi, kind, ad, dat, lr, lw in c[lo:lo + n]:
            dt = '' if prev is None else f'{t - prev:7.0f}'
            print(f'{t:10.0f} {dt:>7s} hi={hi:5.0f} {kind} {ad:02X} {"" if dat is None else "%02X" % dat:2s} '
                  f'rd={lr:4.0f} wr={lw:4.0f}')
            prev = t
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main(sys.argv[1:])
