#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The external bus cycle in clocks (hdl/upd78312/README.md 4.4): what the core as built shows at its
bus, measured, and the time an external memory has for a read byte, computed for a system clock.

  buscyc.py measure TAG [--xp N] [--nst N] [-g NAME=VALUE ...]
      runs the test bench (tools/build_core.sh first) on build/hdl/cpu3/TAG.hex, the image a gate left there
      (gate2, gate4, monitor ...), with N clocks per crystal period (default 8, the fewest the core's constraint
      allows), writes
      a VCD of the bus unit's signals (build/hdl/cpu3/TAG.bus.vcd, removed afterwards) and prints, per kind of
      external cycle (CK1, wait states m, read / write, fetch, the high byte's cycle of a wide access), the clock
      numbers of its events counted from the S edge that starts its T1 (edge 0; "from clock j" = after edge j - 1,
      i.e. the edge j - 1 changed it), and how many cycles had them.
  buscyc.py budget [--clk MHZ]
      a read's budget at a system clock of MHZ (default 96; fXX = 12 MHz: c = MHZ / 12 clocks per crystal period,
      the fewest clocks n crystal periods can take = floor(c n)): the clocks from a memory request made at the core
      as built and at the other places a request can be made to the edge by which the byte must be there. The
      formulas are README 4.4's.
  buscyc.py wait [--clk MHZ]
      README 4.5: the wait input's decision and the memory's time per wait count, at c = 1, 4 (the test benches' XP)
      and MHZ / 12.
"""
import collections
import math
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)
W = os.path.join(WORK, 'build', 'hdl', 'cpu3')
GHDL = os.environ.get('GHDL', 'ghdl')
SIGS = ['clk', 'dut/sys/s_ce', 'dut/sys/h_ce', 'dut/sys/stbc_r', 'dut/sys/mm_r', 'dut/biu/bus_a', 'dut/biu/bus_as',
        'dut/biu/bus_we', 'dut/biu/bus_rd', 'dut/biu/bus_wr', 'dut/biu/pa', 'dut/biu/k_fetch', 'dut/biu/k_hi']
FXX = 12.0                     # MHz: the crystal


def parse(fn):
    """the values of every signal in each clock (just before its rising edge), one dict per clock"""
    ids, cur, samples = {}, {}, []
    with open(fn) as f:
        for ln in f:
            ln = ln.strip()
            if ln.startswith('$var'):
                p = ln.split()
                ids.setdefault(p[3], []).append(p[4].split('[')[0])
            elif ln.startswith('b'):
                v, i = ln[1:].split()
                for n in ids.get(i, []):
                    cur[n] = v
            elif len(ln) > 1 and ln[0] in '01xzuUXZ-' and not ln.startswith('$'):
                v, i = ln[0], ln[1:]
                for n in ids.get(i, []):
                    if n == 'clk' and v == '1':
                        samples.append(dict(cur))
                    cur[n] = v
    return samples


def val(s, n):
    try:
        return int(s.get(n, 'x'), 2)
    except ValueError:
        return -1


def measure(tag, xp, nst, gens):
    opt = os.path.join(W, f'{tag}.bus.opt')
    vcd = os.path.join(W, f'{tag}.bus.vcd')
    open(opt, 'w').write('$ version 1.1\n' + ''.join(f'/tb_core/{s}\n' for s in SIGS))
    cmd = [GHDL, '-r', '--std=08', '-frelaxed', 'tb_core', f'-gIMG={tag}.hex', f'-gLOG={tag}.bus.log',
           f'-gNST={nst}', f'-gXP={xp}', *[f'-g{g}' for g in gens], '--ieee-asserts=disable',
           f'--read-wave-opt={opt}', f'--vcd={vcd}']
    r = subprocess.run(cmd, cwd=W, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=900)
    if r.returncode != 0 or not os.path.exists(vcd):
        sys.exit(f'buscyc: the simulation failed (exit {r.returncode}): {r.stdout[-400:]}')
    sm = parse(vcd)
    os.remove(vcd)
    sedges = [k for k, s in enumerate(sm) if val(s, 's_ce') == 1]
    hedges = [k for k, s in enumerate(sm) if val(s, 'h_ce') == 1]
    out = collections.Counter()
    for k in range(1, len(sm)):
        s, p = sm[k], sm[k - 1]
        if not (val(s, 'bus_as') == 1 and val(p, 'bus_as') != 1):
            continue
        prevs = [e for e in sedges if e < k - 1]
        if not prevs:
            continue
        s0 = prevs[-1]                                   # the S edge that starts T1 (sample s0 has s_ce = 1)
        try:
            a = val(s, 'bus_a')
            first_a = next(j for j in range(s0 + 1, k + 1) if all(val(sm[i], 'bus_a') == a for i in range(j, k + 1)))
            pa = next((j for j in range(s0 + 1, k) if all(val(sm[i], 'pa') | 1 == a | 1 for i in range(j, k))), None)
            ale0 = next(j for j in range(k, len(sm)) if val(sm[j], 'bus_as') != 1)
            st = 'bus_wr' if val(s, 'bus_we') == 1 else 'bus_rd'
            r0 = next(j for j in range(k, len(sm)) if val(sm[j], st) == 1)
            r1 = next(j for j in range(r0, len(sm)) if val(sm[j], st) != 1)
            # a_hold: bus_a unchanged from the marker to the strobe's end
            hold = all(val(sm[i], 'bus_a') == a for i in range(k, r1 + 1))
            hlast = [e for e in hedges if e < r1][-1]
            send = next(e for e in sedges if e >= hlast)
        except (StopIteration, IndexError):
            continue                                     # the run ended inside the cycle
        key = ((val(s, 'stbc_r') >> 5) & 1, (val(s, 'mm_r') >> 4) & 3, 'W' if st == 'bus_wr' else 'R',
               'fetch' if val(s, 'k_fetch') == 1 else 'data', 'high' if val(s, 'k_hi') == 1 else '-')
        row = (first_a - s0, None if pa is None else pa - s0, k - s0, ale0 - s0, r0 - s0, r1 - s0, hlast - s0,
               send - s0, 'held' if hold else 'CHANGES')
        out[(key, row)] += 1
    print(f'buscyc measure {tag}: XP = {xp} clocks per crystal period; clocks from the S edge that starts T1 (edge 0)')
    print('  (CK1, m, R/W, fetch/data, high byte) | bus_a = the address from clock | P holds it (A0 aside) from clock |'
          ' bus_as from / low from | strobe from / low from | H of the last state (PL, D: edge) | S at its end (edge) |'
          ' bus_a while the strobe is high | cycles')
    for (key, row), n in sorted(out.items(), key=lambda x: (x[0][0], str(x[0][1]))):
        print(f'  {key} | {" | ".join(str(x) for x in row)} | {n}')


def budget(clk):
    c, tclk = clk / FXX, 1e3 / clk

    def mn(periods):
        return math.floor(periods * c + 1e-9)
    print(f'buscyc budget: {clk:g} MHz, fXX = {FXX:g} MHz, {c:g} clocks per crystal period, the fewest clocks taken;')
    print('  the clocks from the edge at which the logic behind the core\'s bus raises its memory request to the edge by')
    print('  which the byte must be in its register (bus_din valid 8 clocks before H of the last state: the core\'s')
    print('  held-input constraint)')
    print('  phase p = crystal periods per half state (1 at fXX / 2, 4 at fXX / 8); m = wait states')
    rows = []
    for ck, p in (('fXX/2', 1), ('fXX/8', 4)):
        for m in (0, 1, 2, 3):
            hl = (7 + 2 * m) * p                     # H of the last state, in crystal periods from S of T1
            asb = mn(hl - 2 * p) - 8 - 1             # as built: request at the edge behind S of T2 (CA, the marker)
            h1 = mn(hl - p) - 8 - 1                  # the request at the edge behind H of T1 (an ALE that rises there)
            k3 = mn(hl) - 8 - 3                      # the request 3 clocks behind S of T1 (a 3-cycle path from P)
            ub = mn(hl) - 1 - 1                      # bound: request at the first edge, the byte one clock before H
            rows.append((ck, m, asb, h1, k3, ub))
    print('  clock  m | as built (S of T2 + 1) | at H of T1 + 1 | at S of T1 + 3 | bound (every path one clock)')
    for ck, m, *cl in rows:
        print(f'  {ck} {m} | ' + ' | '.join(f'{x} = {x * tclk:.0f} ns' for x in cl))


def wait_table(clk):
    """README 4.5: the wait input's timing. Edge 0 = the S that starts T1. D_j = the S that starts the state that is
    the cycle's last unless bus_wait holds it (the bus unit's decision: cs at S), j waits inserted before it:
    (6 + 2m + 2j) phases. R = the edge at which the logic behind the core's bus registers its decode of the cycle
    (S of T2 + 1: bus_as, bus_a and bus_we are there from the clock behind S of T2). bus_wait must hold its value in
    the clock that ends at D_j (a register changed at D_j - 1 at the latest). The memory has from R to the edge V at
    which that logic takes its byte and drops bus_wait (the byte's register and the wait register at V): V <= D_k - 1
    for k waits."""
    tclk = 1e3 / clk
    def mn(c, periods):
        return math.floor(periods * c + 1e-9)
    print('buscyc wait: the wait input\'s decision and the memory\'s time per wait count (README 4.5)')
    print(f'  c = clocks per crystal period (1 / 4: the test benches\' XP; {clk / FXX:g}: {clk:g} MHz, the fewest clocks n '
          'periods take)')
    print('  p = periods per phase (1: fXX / 2, 4: fXX / 8); m = MM\'s waits; clocks counted from edge 0 (S of T1)')
    print('  c      p m | S of T2 | R (the request decoded) | D_0 (decision) | last change for D_0 | R .. D_0 - 1 (raise '
          f'margin) | the memory\'s time with k = 0 1 2 3 waits (clocks = ns at {clk:g} MHz)')
    for c in (1, 4, clk / FXX):
        for p in (1, 4):
            for m in (0, 1, 2, 3):
                st2 = mn(c, 2 * p)
                r = st2 + 1
                d0 = mn(c, (6 + 2 * m) * p)
                hy = []
                for k in range(4):
                    dk = st2 + mn(c, (4 + 2 * m + 2 * k) * p)       # the fewest clocks from S of T2 to D_k
                    hy.append(dk - 1 - r)
                hs = ' '.join(f'{x}' + (f' = {x * tclk:.0f} ns' if c > 4 else '') for x in hy)
                print(f'  {c:<6} {p} {m} | {st2} | {r} | {d0} | {d0 - 1} | {d0 - 1 - r} | {hs}')


if __name__ == '__main__':
    a = sys.argv[1:]
    if not a or a[0] not in ('measure', 'budget', 'wait'):
        sys.exit(__doc__)
    clk = float(a[a.index('--clk') + 1]) if '--clk' in a else 96.0
    if a[0] == 'budget':
        budget(clk)
    elif a[0] == 'wait':
        wait_table(clk)
    else:
        xp = int(a[a.index('--xp') + 1]) if '--xp' in a else 8
        nst = int(a[a.index('--nst') + 1]) if '--nst' in a else 12000
        gens = [a[i + 1] for i, x in enumerate(a) if x == '-g']
        measure(a[1], xp, nst, gens)
