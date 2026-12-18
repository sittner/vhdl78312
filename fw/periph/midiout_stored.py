#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""What the serial logs recorded 2026-11-27 (the capture set `2026-11-27/fwbench`, `*.json`, outside the repository,
written by a bench tool while the test board's EPROM program sent long messages at 31 250 baud) say about the
transmitter: the byte period of the TxD output inside one message.  The raw data are the bench interface's USB packets: (host time of arrival, up to 3 bytes).  The time of a
packet has the USB frame's jitter (1 ms) and the host's, so one byte's time is not in the data; the period is the
slope of arrival time against byte index over a long message.  One state is 0.167 us = 0.05 % of a byte: not
resolved.  A gap of one bit between two bytes (32 us, 10 %) is.

  midiout_stored.py [FILE ...]
"""
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)


def messages(recv):
    """split the packet list into runs without a pause of more than 3 ms: [(times, byte index of each packet's end)]"""
    runs, cur, n, last = [], [], 0, None
    for t, hx in recv:
        if last is not None and t - last > 0.003:
            if len(cur) > 1:
                runs.append(cur)
            cur, n = [], 0
        n += len(hx) // 2
        cur.append((t, n))
        last = t
    if len(cur) > 1:
        runs.append(cur)
    return runs


def slope(run):
    xs = [n for t, n in run]
    ys = [t for t, n in run]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    res = [y - my - b * (x - mx) for x, y in zip(xs, ys)]
    return b, max(abs(r) for r in res)


def main():
    files = sys.argv[1:] or sorted(glob.glob(os.path.join(WORK, 'assets', 'captures', '2026-11-27', 'fwbench', '*.json')))
    allb = []
    for fn in files:
        if fn.endswith('_emu.json'):        # the emulator's run of the same script, not the test board
            continue
        try:
            d = json.load(open(fn))
        except ValueError:
            continue
        if not isinstance(d, dict) or 'recv' not in d:
            continue
        rs = [r for r in messages(d['recv']) if r[-1][1] >= 200]
        if not rs:
            continue
        sl = [slope(r) for r in rs]
        us = [b * 1e6 for b, e in sl]
        allb += us
        print(f'{os.path.basename(fn):22s} {len(rs):3d} messages of 200 bytes or more: {min(us):7.2f} ... {max(us):7.2f} us per byte, '
              f'mean {sum(us) / len(us):7.2f}; largest deviation of a packet from the line {max(e for b, e in sl) * 1e3:.2f} ms')
    if allb:
        m = sum(allb) / len(allb)
        sd = (sum((u - m) ** 2 for u in allb) / max(1, len(allb) - 1)) ** 0.5
        print(f'all: {len(allb)} messages, {m:.3f} us per byte (sd {sd:.3f}); 10 bits at 31 250 baud = 320.000 us = 1920 states at 6 MHz')


if __name__ == '__main__':
    main()
