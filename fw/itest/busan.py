#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Analysis of the bus traces (model/tools/cpubus.py captures of itest trace tests): per instruction form the steady-state
period between consecutive copies of the instruction and the bus cycles inside one period.

  busan.py trace.json layout.json capdir [timing.json tres_emu.json tres_dev.json]

Fetch cycles (A12 = 0) get their full code address by following the low address bits through the snippet's layout (from the
assembler listing: copy k starts at t0_{k-1}, copy 0 at s0 + 14). f_k = the fetch of copy k's first byte; the period is the
median of f_{k+1} - f_k over copies 2..6 (prefetch has filled by then). The pattern lists the cycles from f_4 to f_5:
F = fetch (+ offset of the byte inside the copy), R / W = external data read / write, I = internal access (ASTB without
strobe: SFR / internal RAM), with the time in states from f_4.
"""
import json
import statistics
import sys

sys.path.insert(0, __file__.rsplit('/', 1)[0])
import itest


def cycles(path):
    out = []
    for l in open(path):
        f = l.split()
        t = float(f[0])
        rest = l[l.index(f[0]) + len(f[0]):].split()
        if rest and rest[0] not in ('F', 'R', 'W', '-'):
            rest = rest[1:]
        kind = rest[0]
        a12 = int(rest[1].split('=')[1])
        a5 = int(rest[2].split('=')[1], 16)
        out.append((t, kind, a12, a5))
    return out


def analyse(cyc, lay):
    s0 = lay['s0']
    starts = [s0 + 14] + [lay[f't0_{k}'] for k in range(7)]
    end = lay['t0'] + 3
    cur = s0 + 7                        # last byte of the marker instruction
    first = {}
    events = []                         # (t, kind, full address or low bits)
    for t, kind, a12, a5 in cyc:
        if t < 0:
            continue
        if kind == 'F':
            nxt = None                  # next address with these low bits; a taken branch may fetch bytes again (queue flush)
            for a in list(range(cur + 1, cur + 33)) + list(range(cur, cur - 16, -1)):
                if a & 31 == a5 and s0 <= a <= end:
                    nxt = a
                    break
            if nxt is None or nxt > end:
                break                   # left the snippet (BR !done)
            cur = nxt
            events.append((t, 'F', cur))
            for k, c in enumerate(starts):
                if c == cur:
                    first[k] = t                # the last fetch of the first byte (after a flush: the refetch)
        else:
            events.append((t, {'-': 'I'}.get(kind, kind), a5))
    if len(first) < 7:
        return None
    per = [first[k + 1] - first[k] for k in range(2, 7)]
    t4, t5 = first[4], first[5]
    pat = []
    for t, kind, a in events:
        if t4 <= t < t5:
            if kind == 'F':
                off = a - starts[4]
                pat.append(f'{t - t4:.0f}F{off:+d}')
            else:
                pat.append(f'{t - t4:.0f}{kind}{a:02X}')
    return statistics.median(per), per, pat


def main():
    j = json.load(open(sys.argv[1]))
    lay = json.load(open(sys.argv[2]))
    cap = sys.argv[3]
    tim = {}
    if len(sys.argv) > 6:
        tt = json.load(open(sys.argv[4]))['tests']
        ra, rb = json.load(open(sys.argv[5]))['results'], json.load(open(sys.argv[6]))['results']

        def ticks(r):
            b = bytes.fromhex(r)
            return ((b[20 + 0x1c] | b[20 + 0x1d] << 8) - (b[20 + 0x1e] | b[20 + 0x1f] << 8)) & 0xffff
        ba, bb = ticks(ra[0]), ticks(rb[0])
        for i, t in enumerate(tt[1:], 1):
            tim[itest.describe(t)] = ((ticks(ra[i]) - ba) * 6 / t['block'], (ticks(rb[i]) - bb) * 6 / t['block'])
    print(f'{"form":34s} {"emu":>6s} {"timer":>6s} {"bus":>6s}  pattern of one copy (states from its first fetch)')
    for k, t in enumerate(j['tests']):
        if not t.get('block'):
            continue
        r = analyse(cycles(f'{cap}/test_{k}.txt'), lay[str(k)])
        d = itest.describe(t)
        e, c = tim.get(d, (float('nan'), float('nan')))
        if r is None:
            print(f'{d:34s} {e:6.2f} {c:6.2f}      ?  (copies not found)')
            continue
        p, per, pat = r
        spread = '' if max(per) - min(per) < 0.5 else f' (copies {" ".join(f"{x:.0f}" for x in per)})'
        print(f'{d:34s} {e:6.2f} {c:6.2f} {p:6.2f}  {" ".join(pat)}{spread}')


if __name__ == '__main__':
    main()
