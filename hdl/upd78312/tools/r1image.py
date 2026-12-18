#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""r1's image for gate 1 (build/itest/rstphase_r1.bin): r1 ran an earlier version of fw/remon/rstphase.asm that was not
kept, so its image is rebuilt from the bytes r1's captures fetched: the 2100H page as the captures fetched it (every
byte the program ran is fetched; the bytes of all captures agree), the rest from r2's image. The machine's reset run
(hdl/upd78312/machine/m2.py, `reset @all`) uses the same function.

    r1image.py            writes build/itest/rstphase_r1.bin from r1's stored captures and r2's image (make's rule)"""
import glob
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'model', 'tools'))
from cpuroot import WORK  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)


def fetches(path):
    """the fetch cycles of a capture table: (low address bits, data bits), in order (an ALE pulse too short for a
    cycle, marked spike, is no cycle)"""
    out = []
    for p in (l.split() for l in open(path) if l.strip()):
        k = [x for x in p if x in ('F', 'W', '-', 'R')][0]
        if k not in ('F', 'R'):
            continue
        a = [x for x in p if x.startswith('A0-')][0]
        d = [x for x in p if x.startswith('D0-')]
        if d:
            out.append((int(a[5:], 16), int(d[0][5:], 16)))
    return out


def fetched_image(paths, base, out):
    """base's image with the 2100H page as the captures fetched it (from the fetch of `start`'s DI at 2100H on)"""
    img = bytearray(open(base, 'rb').read())
    seen = {}
    for path in paths:
        on = False
        for a, v in fetches(path):
            on = on or (a == 0 and v == 0x4a)
            if on and seen.setdefault(0x2100 + a, v) != v:
                raise SystemExit(f'r1image: two bytes at {0x2100 + a:04X}')
    for a, v in seen.items():
        img[a] = v
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if os.path.islink(out):                         # (a worktree's link into the main checkout: never written through)
        os.unlink(out)
    open(out, 'wb').write(img)
    return out


def r1_image(work=WORK):
    """r1's captures (the tables of more than 100 lines) over r2's image: build/itest/rstphase_r1.bin"""
    reset = os.path.join(work, 'assets', 'cpubus_bench_2026-11-17', 'reset')
    ps = [p for p in sorted(glob.glob(os.path.join(reset, 'r1', '*.txt'))) if sum(1 for _ in open(p)) > 100]
    if not ps:
        raise SystemExit(f'r1image: no capture tables in {reset}/r1')
    return fetched_image(ps, os.path.join(reset, 'rstphase.bin'), os.path.join(work, 'build', 'itest', 'rstphase_r1.bin'))


if __name__ == '__main__':
    if len(sys.argv) > 1:
        sys.exit(__doc__)
    print(f'r1image: {r1_image()}')
