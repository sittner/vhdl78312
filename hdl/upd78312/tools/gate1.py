#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Gate 1: the joined core from /RESET against the
chip's reset captures (the monitor's 4, the 24 reset-phase captures r1 / r2), with a floating time offset.

The comparison, cycle by cycle in order (the cycles with an ALE: the capture shows no others):
  - kind (- R W: the capture cannot tell a fetch from a data read), the address byte the pins show, the data byte;
    every capture cycle must be matched (no cycle missing, added or reordered); a record that ends inside its last
    cycle before the strobe (kind '-' there, the core's R / W) is compared in that cycle's address only;
  - the time: d_i = (chip's distance from cycle i-1 to cycle i) - (core's), in crystal periods. d_i != 0 is an
    offset change at cycle i. The rule: the offset may change only
      ROM      in a stretch of code that runs from the internal ROM (the core's PC below 2000H in a state between
               the two cycles; this includes the first cycle after a ROM stretch, the target fetch of the branch or
               return that leaves the ROM),
      refresh  at a refresh cycle: one of the core's between the two cycles, or one of the chip's (the captures
               carry no /RFSH: the chip's requests are the time base's rule, cpu.md 3.1.6, every 16 << RFM.1-0
               states from state 14 while RFEN = 1, placed on the chip's state numbers through the offset so far,
               RFM as the program wrote it) between the two cycles' ALE falls (window: from 6 states before cycle
               i-1's to cycle i's),
      unit     behind a cycle to a count-unit / timer-unit register (its length ends on the clock chain's edge,
               and the chain's phase against /RESET is the chip's unknown: cpu.md 2.4, "which stages /RESET clears is
               not known"; the captures differ among themselves there),
    and is counted "elsewhere" otherwise. "elsewhere" other than 0 fails.
  - the refresh cycles as a count and a period: the core's against the requests its own time base and RFM give,
    and beside it the chip's predicted count (not measurable from these captures).
One simulation per memory image (the captures of one image share it); GHDL watched (killed above 1.5 GB resident or
after 30 minutes; a run without its "end" line fails). Prints per capture the comparison and every offset change
with its class; per family the summary; exit 1 on a failure.

  gate1.py [--fam monitor,r1,r2] [--write-base] [--show N] [--dinw] [--xp N] [--results FILE]
           (build first: tools/build_core.sh [--plant NAME]; --results: every capture's comparison and offset change,
           one line each, for diff)

Verdict: every capture matched in kind and address in every cycle; "elsewhere" 0 in every capture; the data equal
in every cycle of the monitor family, and in r1 / r2 the data differences of the unbuilt units' reads as recorded
in hdl/upd78312/gates/gate1_base.txt (--write-base records the run: cycles, matched, data differences, offset
changes per class); the core's refresh cycles one per request at the rule's period.
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)
sys.path.insert(0, HERE)
import capcmp  # noqa: E402
import phasemon  # noqa: E402

W = os.path.join(WORK, 'build', 'hdl', 'cpu3')
# the project's vendored assembler (asm/asl-current: in a worktree `make wt-setup` builds it), for gates 2 - 5: the
# stock /usr/local/bin/asl encodes ADD ... XOR / CMP saddr,saddr as the word forms 30H + n; the vendored
# one encoded SUBW AX,sfrp as CMPW's 01 1FH until the vendored copy was fixed
ASL = os.path.join(ROOT, 'asm', 'asl-current', 'asl')
P2BIN = os.path.join(ROOT, 'asm', 'asl-current', 'p2bin')     # (its own, as asl: never one installed on the machine)
if not os.path.exists(ASL) or not os.path.exists(P2BIN):
    sys.exit(f'gate1: {ASL} or p2bin is not built (make -C asm/asl-current asl p2bin; in a worktree: make wt-setup)')
FAMILIES = {
    'monitor': (os.path.join(WORK, 'build', 'remon', 'remon.bin'),        # (make: a prerequisite of the gate targets)
                [os.path.join(WORK, 'assets', 'cpubus_bench_2026-11-26b', d, f'{n}.npz')
                 for d, n in (('warm', 'reset_0'), ('warm', 'reset_1'), ('cold', 'cold_0'), ('cold', 'cold_1'))]),
    'r1': (os.path.join(WORK, 'build', 'itest', 'rstphase_r1.bin'),       # (make: tools/r1image.py, from r1's captures)
           [os.path.join(WORK, 'assets', 'cpubus_bench_2026-11-17', 'reset', 'r1', f'reset_{k}.npz') for k in range(12)]),
    'r2': (os.path.join(WORK, 'build', 'remon', 'rstphase.bin'),
           [os.path.join(WORK, 'assets', 'cpubus_bench_2026-11-17', 'reset', 'r2', f'reset_{k}.npz') for k in range(12)]),
}
RSS_MAX = 1.5e9
BASE = os.path.join(ROOT, 'hdl', 'upd78312', 'gates', 'gate1_base.txt')
DINW = False                                     # --dinw: bus_din only in the clock ending at H (tb_core.vhd)
XP = 1                                           # --xp N: clocks per crystal period (1, the default, README 2.1:
                                                 # one clock per period, two per state at fXX / 2; 4: the confirmation)
CLASSES = ('rom', 'refresh', 'unit', 'elsewhere')
COV = True                                       # tb_core.vhd's coverage (generic COV) into build/hdl/cpu3/TAG.cov:
                                                 # read by tools/coverage.py (gate 2's verdict, gates/coverage.txt)
GHDL = os.environ.get('GHDL', 'ghdl')            # the backend tools/build_core.sh compiled with (README workaround 11)
RESULTS = None                                   # --results FILE (gates 1 - 4): every check's result, one line each,
                                                 # for comparing two runs with diff (README 2.1)


def results_arg(a):
    """--results FILE: start the per-check result list"""
    global RESULTS
    if '--results' in a:
        RESULTS = a[a.index('--results') + 1]
        open(RESULTS, 'w').close()


def result(*f):
    """one check's line in the --results list (group, verdict, description ...)"""
    if RESULTS:
        with open(RESULTS, 'a') as fh:
            fh.write(' | '.join(str(x) for x in f) + '\n')


def simulate(img, nst, tag, gen=()):
    hexf = os.path.join(W, f'{tag}.hex')
    data = open(img, 'rb').read()
    open(hexf, 'w').write(''.join('%02X\n' % b for b in data))
    log = os.path.join(W, f'{tag}.log')
    if os.path.exists(log):
        os.remove(log)
    cov = os.path.join(W, f'{tag}.cov')
    if os.path.exists(cov):
        os.remove(cov)
    # the simulator's own output into a file (a pipe that nobody reads while it runs could fill and stop it)
    simout = open(os.path.join(W, f'{tag}.sim.out'), 'w')
    p = subprocess.Popen([GHDL, '-r', '--std=08', '-frelaxed', 'tb_core', f'-gIMG={hexf}', f'-gLOG={log}',
                          f'-gNST={nst}', f'-gDINW={str(DINW).lower()}', f'-gXP={XP}', *gen,
                          *([f'-gCOV={cov}'] if COV else []), '--ieee-asserts=disable'], cwd=W, stdout=simout,
                         stderr=subprocess.STDOUT)
    t0 = time.time()
    while p.poll() is None:
        try:
            p.wait(timeout=1)                    # returns as soon as the simulator ends
            break
        except subprocess.TimeoutExpired:
            pass
        try:
            rss = int(open(f'/proc/{p.pid}/statm').read().split()[1]) * os.sysconf('SC_PAGE_SIZE')
        except OSError:
            rss = 0
        if rss > RSS_MAX or time.time() - t0 > 1800:
            p.kill()
            p.wait()
            sys.exit(f'gate1: simulator killed ({rss / 1e6:.0f} MB, {time.time() - t0:.0f} s)')
    simout.close()
    err = open(os.path.join(W, f'{tag}.sim.out')).read()
    lines = open(log).read().split('\n') if os.path.exists(log) else []
    if not any(ln.startswith('end ') for ln in lines):
        sys.exit(f'gate1: the simulation of {tag} did not finish (exit {p.returncode}): {err[-500:]}')
    # the phase monitor ran beside it (tools/phasemon.py): any register loaded at an edge phases.txt does not list
    # fails the gate
    if phasemon.report(log + '.phases', quiet=True):
        sys.exit(f'gate1: the phase monitor of {tag} failed (phases.txt)')
    return log, time.time() - t0


def unit_reg(hi, lo):
    """a count-unit or timer-unit register (cpu.md 3.1.1: UDCn, CRnn, UDCCn; TMCn; TMn / MDn)"""
    return hi == 0xFF and (0x08 <= lo <= 0x0F or 0x1C <= lo <= 0x1F or lo in (0x72, 0x73, 0x7A, 0x7B)
                           or 0x80 <= lo <= 0x83 or 0x88 <= lo <= 0x8F)


def requests(rfm_at, lo, hi):
    """the refresh requests (state numbers) in [lo, hi] by the time base's rule (cpu.md 3.1.6; the request two
    states before the selected tap's fall: state k P + P - 2, P = 16 << RFM.1-0) with RFM as rfm_at(state) gives"""
    out = []
    s = lo
    while s <= hi:
        r = rfm_at(s)
        p = 16 << (r & 3)
        if r & 0x10 and s % p == p - 2:
            out.append(s)
        s += 1
    return out


def compare(cap, sim, rf, rfm):
    """-> dict: matched cycles, the first structural difference, data differences, the offset changes"""
    n = min(len(cap), len(sim))
    res = dict(cycles=len(cap), matched=n, struct=None, dd=0, fd=None, changes=[], cut=False)
    for i in range(n):
        c, s = cap[i], sim[i]
        if i == len(cap) - 1 and c[1] == '-' and s[1] != '-' and c[2] == s[2]:
            res['cut'] = True                # the record ends inside its last cycle, before the strobe: address only
            break
        if c[1] != s[1] or c[2] != s[2]:
            res['matched'], res['struct'] = i, i
            n = i
            break
        if c[1] != '-' and c[3] != s[3]:
            res['dd'] += 1
            res['fd'] = i if res['fd'] is None else res['fd']
    if res['struct'] is None and len(sim) < len(cap):
        res['struct'] = len(sim)
    # the state offset chip - core per cycle (for the chip's refresh requests on its own state numbers)
    rfm_core = [(0, 0x10)] + [(tb, v) for t, v, tb in rfm]
    D = [0.0] * n
    for i in range(1, n):
        dt_c, dt_s = cap[i][0] - cap[i - 1][0], sim[i][0] - sim[i - 1][0]
        ds = sim[i][4] - sim[i - 1][4]
        rate = dt_s / ds if ds > 0 else 2.0
        D[i] = D[i - 1] + (dt_c - dt_s) / rate
    # RFM on the chip's state numbers: a change at the core's state tb is at tb + D of the cycle then in hand
    rfm_chip = []
    for tb, v in rfm_core:
        j = max([k for k in range(n) if sim[k][4] <= tb] or [0])
        rfm_chip.append((tb + (D[j] if n else 0), v))

    def at(tl):
        def f(s):
            v = 0x10
            for tb, x in tl:
                if tb <= s:
                    v = x
            return v
        return f
    chip_req = requests(at(rfm_chip), 0, int(sim[n - 1][4] + D[n - 1]) + 1) if n else []
    core_rf = [tb for t, tb in rf]
    for i in range(1, n):
        dc = round(cap[i][0] - cap[i - 1][0])
        ds = round(sim[i][0] - sim[i - 1][0])
        d = dc - ds
        if d == 0:
            continue
        s0, s1 = sim[i - 1][4], sim[i][4]
        c0, c1 = s0 + D[i - 1], sim[i][4] + D[i]
        why = []
        if sim[i][6]:
            cls = 'rom'
        elif unit_reg(sim[i - 1][5], sim[i - 1][2]):
            cls = 'unit'
        else:
            core_r = [x for x in core_rf if s0 < x <= s1]
            chip_r = [x for x in chip_req if c0 - 6 < x <= c1]
            if core_r or chip_r:
                cls = 'refresh'
                why = [f'core refresh at state {core_r}' if core_r else 'no core refresh',
                       f'chip request at state {[round(x) for x in chip_r]}' if chip_r else 'no chip request']
            else:
                cls = 'elsewhere'
        res['changes'].append((i, d, cls, sim[i - 1][4], why))
    # the refresh cycles: one per request of the core's own rule, at its period
    last = sim[-1][4] if sim else 0
    core_req = requests(at(rfm_core), 0, last)
    res['rf'] = (len(core_rf), len(core_req), sorted(set(b - a for a, b in zip(core_rf, core_rf[1:]))),
                 len([x for x in chip_req if x <= last]))
    return res


def main(a):
    global DINW, XP
    DINW = '--dinw' in a
    XP = int(a[a.index('--xp') + 1]) if '--xp' in a else 1
    results_arg(a)
    fams = a[a.index('--fam') + 1].split(',') if '--fam' in a else list(FAMILIES)
    show = int(a[a.index('--show') + 1]) if '--show' in a else 8
    base = {}
    if os.path.exists(BASE):
        for ln in open(BASE):
            p = ln.split()
            if p and not p[0].startswith('#'):
                base[(p[0], p[1])] = tuple(int(x) for x in p[2:])
    rec, fails = [], []
    table = {c: 0 for c in CLASSES}
    for fam in fams:
        img, caps = FAMILIES[fam]
        last = max(capcmp.cap_cycles(c)[-1][0] for c in caps)
        nst = int(last / 2) + 2000
        log, dt = simulate(img, nst, fam)
        sim, rf, rfm = capcmp.sim_log(log)
        fam_cls = {c: 0 for c in CLASSES}
        for c in caps:
            cap = capcmp.cap_cycles(c)
            r = compare(cap, sim, rf, rfm)
            key = (fam, os.path.relpath(c, WORK))
            cnt = {k: sum(1 for x in r['changes'] if x[2] == k) for k in CLASSES}
            for k in CLASSES:
                fam_cls[k] += cnt[k]
                table[k] += cnt[k]
            rec.append((key, (r['cycles'], r['matched'], r['dd']) + tuple(cnt[k] for k in CLASSES)))
            bad = []
            if r['struct'] is not None:
                bad.append(f'kind / address differ at cycle {r["struct"]}')
            if cnt['elsewhere']:
                bad.append(f'{cnt["elsewhere"]} offset changes elsewhere')
            if fam == 'monitor' and r['dd']:
                bad.append(f'{r["dd"]} data differences')
            if fam != 'monitor':
                b = base.get(key)
                if b is None or b[2] != r['dd']:
                    bad.append(f'data differences {r["dd"]}, recorded {None if b is None else b[2]}')
            ncr, nrq, per, nchip = r['rf']
            if ncr != nrq:
                bad.append(f'refresh cycles {ncr} for {nrq} requests')
            print(f'  {fam} {os.path.basename(c)}: {r["cycles"]} cycles, {r["matched"]} matched in kind and address'
                  f'{"" if r["struct"] is None else " (then differ at %d)" % r["struct"]}'
                  f'{" (the record ends inside the last cycle: its address only)" if r["cut"] else ""}; data differences '
                  f'{r["dd"]}{"" if r["fd"] is None else " (first %d)" % r["fd"]}; offset changes '
                  + ', '.join(f'{k} {cnt[k]}' for k in CLASSES)
                  + f'; refresh: core {ncr} cycles for {nrq} requests, periods {per}, chip predicted {nchip}'
                  + ('' if not bad else '  FAIL: ' + '; '.join(bad)))
            for i, d, cls, st, why in r['changes'][:show]:
                print(f'      cycle {i} (core state {st}): {d:+d} periods, {cls}'
                      + (f' ({"; ".join(why)})' if why else '')
                      + f'  chip {capcmp.fmt(cap[i], cap[i - 1])}  core {capcmp.fmt(sim[i][:4], sim[i - 1][:4])}')
            if len(r['changes']) > show:
                print(f'      ... {len(r["changes"]) - show} more')
            result(fam, 'FAIL' if bad else 'pass', key[1], f'cycles {r["cycles"]} matched {r["matched"]} struct '
                   f'{r["struct"]} cut {r["cut"]} dd {r["dd"]} first {r["fd"]}', cnt, f'refresh {r["rf"]}', bad)
            for ch in r['changes']:
                result(fam, 'change', key[1], ch)
            if bad:
                fails.append(key)
        print(f'gate1 {fam}: {len(caps) - sum(1 for k in fails if k[0] == fam)} / {len(caps)} pass; offset changes '
              + ', '.join(f'{k} {fam_cls[k]}' for k in CLASSES) + f' ({dt:.0f} s simulation, {nst} states)')
    if '--write-base' in a:
        with open(BASE, 'w') as f:
            f.write('# gate1.py --write-base: family, capture, cycles, matched in kind and address, data differences, '
                    'offset changes rom refresh unit elsewhere\n')
            for k, v in rec:
                f.write(f'{k[0]} {k[1]} {" ".join(str(x) for x in v)}\n')
        print(f'gate1: base written ({len(rec)} captures)')
    print(f'gate1: {"PASS" if not fails else "FAIL"}: {len(rec) - len(fails)} / {len(rec)} captures pass; offset '
          'changes ' + ', '.join(f'{k} {table[k]}' for k in CLASSES))
    return 0 if not fails else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
