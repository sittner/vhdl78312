#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The q54 captures' short pulses on INTE2 (the bench captures cpubus_bench_2026-11-28d/inte2_*, 205 captures; the CPU machine's
reading, hdl/upd78312/machine/inte2.py): one line per capture, "DIR/NAME RISE FALL MADE", the pulse's edges at 1.4 V in
states from the marker's ALE (m2.INTE_VT) and whether the pulse made the request (the marker behind the short pulse).
The input of `extint_test q54` (make check-emu-extint). About 2.5 minutes (the analog records are decoded).

    q54pulses.py OUT"""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)
sys.path.insert(0, os.path.join(ROOT, 'hdl', 'upd78312', 'machine'))
import inte2  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, 'model', 'tools'))
import need  # noqa: E402  the inputs' places (docs/checks.md)

DIRS = [os.path.join(WORK, need.path('assets', 'cpubus_bench_2026-11-28d'), d) for d in ('inte2_h', 'inte2_hb', 'inte2_l')]
VT = 1.4                            # m2.INTE_VT

rs = inte2.load(DIRS)
with open(sys.argv[1], 'w') as f:
    f.write(f'# q54: the short HIGH pulse on INTE2 at {VT} V (states from the marker ALE), made = the request came; '
            f'{len(rs)} captures (q54pulses.py)\n')
    for r in rs:
        p = r['lv'][VT]
        name = os.path.basename(r['dir']) + '/' + r['name']
        if p is None:
            f.write(f'{name} - - {int(r["made"])}\n')
        else:
            f.write(f'{name} {p[0]:.4f} {p[1]:.4f} {int(r["made"])}\n')
print(f'q54pulses: {len(rs)} captures, {sum(r["made"] for r in rs)} made a request')
