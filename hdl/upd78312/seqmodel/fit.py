#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Search the micro-program of each form with data cycles that reproduces its measured bus pattern (period, fetch times,
data-cycle kinds and times). Template: take a bytes, then per data cycle 'exec e, bus kind len', then take the rest,
exec f (and a taken branch where the pattern shows one). R / W cycles are 4 states; internal cycles 1-6.

  fit.py [results/busan_2026-11-14.txt]       prints per form the programs found (or none)
"""
import itertools
import re
import sys

sys.path.insert(0, __file__.rsplit('/', 1)[0])
import seqmodel as S


def candidates(n, kinds):
    ilens = range(1, 7)
    for a in range(1, n + 1):
        for lens in itertools.product(*[(4,) if k in 'RW' else ilens for k in kinds]):
            for es in itertools.product(range(0, 6), repeat=len(kinds)):
                for f in range(0, 6):
                    prog = [('take', a)]
                    for k, l, e in zip(kinds, lens, es):
                        if e:
                            prog.append(('exec', e))
                        prog.append(('bus', k, l))
                    if n - a:
                        prog.append(('take', n - a))
                    if f:
                        prog.append(('exec', f))
                    yield prog


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else 'fw/itest/results/busan_2026-11-14.txt'
    for line in open(path).read().splitlines()[1:]:
        m = re.match(r'(.{34}) +([\d.na]+) +([\d.na]+) +([\d.?]+)\s+(.*)', line)
        if not m or m.group(4) == '?':
            continue
        form = m.group(1).strip()
        parts = form.split()
        mn = parts[-1]
        b = [int(x, 16) if re.fullmatch(r'[0-9A-F]{2}', x) else 0 for x in parts[:-1]]
        if S.program(b, mn, False)[0] is not None:
            continue
        mpat = S.measured_pattern(m.group(5))
        kinds = [x[-1] for x in mpat if x[-1] in 'RWI']
        if not kinds or len(kinds) > 3 or 'F+' + str(len(b)) in ''.join(mpat):
            print(f'{form:34s} skipped ({" ".join(mpat)})')
            continue
        meas = float(m.group(4))
        found = []
        for prog in candidates(len(b), kinds):
            p, pat = S.period(prog, len(b))
            if abs(p - meas) < 0.5 and pat == mpat:
                found.append(prog)
                if len(found) >= 3:
                    break
        short = lambda pr: ' '.join(f'{s[0][0]}{"".join(str(x) for x in s[1:])}' for s in pr)
        print(f'{form:34s} {meas:5.1f} {" ".join(mpat):40s} ' + (' | '.join(short(f) for f in found) if found else 'NONE'))


if __name__ == '__main__':
    main()
