#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Gate 5 (hdl/upd78312/README.md 2.7): the wait input bus_wait.

One program from /RESET (/EA high: the mask ROM's reset routine, then the external image from 2000H), in sections; in
each the test bench's wait device (tb_core.vhd, generic WDEV) drives bus_wait in every external cycle by one pattern
(r, L): high in the clocks A + r ... A + r + L - 1, A the clock in which bus_as rises. The sections run every
(CK1, m) the brief names: fXX / 8 (p = 4) at m = 0 and 3, fXX / 2 (p = 1) at m = 0 ... 3, each with the patterns
  k0     high from A + 1, dropped at the last allowed clock for D_0 (low in clock D_0): no wait
  k1     ... dropped at the last allowed clock for D_1: one wait;   k2, k5 likewise
  late1  as k0 but dropped one clock late (high in clock D_0): one wait
  last   raised at the last allowed clock for D_0 (high in clock D_0 only): one wait
  early  raised one clock too late for D_0 (high from clock D_0 + 1 through the last state): no wait, the cycle as it is
and every section runs the same block: fetches, an external read and write, a wide read and write (FFB0H - FFB3H: two
byte cycles each), page instructions with a memory destination (a doubled first state), internal RAM, SFR, a count-unit
register, a call into internal RAM (an internal-RAM fetch); refresh stays on (RFM = 10H: cycles behind a refresh).

The expectation is README 4.5's table, computed here from the section's m, p, the test bench's XP and the pattern
(never from the core's log): pc = p XP clocks per phase; D_j = A - 1 + (4 + 2m + 2j) pc; k = the first j with bus_wait
low in clock D_j. Per external cycle of an armed section: the strobe from clock A + 2 pc, its fall (first clock low) at
A + (5 + 2m + 2k) pc, bus_a and bus_we unchanged from A to the fall, the time base counted 2 + m + k states from clock A
to the fall, bus_wait as the pattern asked; bus_din carries the byte only in the last state's first half (the device
places it by the same table), so every stored result right means the byte was taken at H of the real last state.
Run B: the same image with WCPL (bus_wait high in every clock outside an external cycle's span, from /RESET): the
cycle log and the wait log must equal run A's line for line (bus_wait's own columns aside): an internal cycle, an
internal-ROM fetch, J's address state and a refresh ignore the input. Run C (WSTUCK): bus_wait never falls once armed:
the first armed cycle does not end, the test bench's bound (4096 clocks) stops the run with "wait: no end".

  gate5.py [--xp N] [--results FILE]      (build first: tools/build_core.sh)
Verdict line: "gate5: N / M checks pass".
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)
sys.path.insert(0, HERE)
import gate1  # noqa: E402

W = os.path.join(WORK, 'build', 'hdl', 'cpu3')
ASLINC = os.path.join(ROOT, 'asm', 'asl-current', 'include')     # (in git: the vendored assembler's names)
NST = 60000

prog = []
sections = []          # (number, p, m, pattern name, r, L)
expect = {}            # address -> byte (the last write the program makes there)
pre = {}               # image bytes preset


def L(*x):
    prog.extend(x)


def wr(adr, v):
    L(f'        mov     a,#0{v & 0xff:02x}h', f'        mov     !0{adr:04x}h,a')


def pattern(name, m, pc):
    """(r, L) in clocks relative to A for README 4.5's decision edges D_j = (4 + 2m + 2j) pc - 1 (relative to A)"""
    d = lambda j: (4 + 2 * m + 2 * j) * pc - 1                     # noqa: E731
    if name.startswith('k'):
        k = int(name[1:])
        return 1, d(k) - 1                                          # high A + 1 ... D_k - 1
    if name == 'late1':
        return 1, d(0)                                              # high A + 1 ... D_0
    if name == 'last':
        return d(0), 1                                              # high in clock D_0 only
    if name == 'early':
        return d(0) + 1, 2 * pc                                     # high D_0 + 1 ... (through the last state)
    raise ValueError(name)


def kof(m, pc, r, lw):
    """the waits README 4.5 gives for bus_wait high in clocks r ... r + lw - 1 (relative to A)"""
    j = 0
    while lw > 0 and r <= (4 + 2 * m + 2 * j) * pc - 1 < r + lw:
        j += 1
    return j


def block(s):
    """the section's instructions (s: the section number): every kind of external cycle and internal ones"""
    a_rd, a_st = 0x4000 + s, 0x4100 + 4 * s
    v = (0x5a + 37 * s) & 0xff
    pre[a_rd] = v
    L(f'        mov     a,!0{a_rd:04x}h', f'        mov     !0{a_st:04x}h,a')            # read, write
    expect[a_st] = v
    L('        movw    ax,0ffb0h', '        movw    0ffb2h,ax')                          # wide read, wide write
    expect[0xffb2], expect[0xffb3] = 0x34, 0x12
    L(f'        mov     !0{a_st + 1:04x}h,a', '        mov     a,x', f'        mov     !0{a_st + 2:04x}h,a')
    expect[a_st + 1], expect[a_st + 2] = 0x12, 0x34
    a_d = 0x4800 + s
    w = (0x21 + 11 * s) & 0xff
    pre[a_d] = w
    L(f'        movw    de,#0{a_d:04x}h', '        mov     a,#05h', '        add     [de],a',        # page, memory dest.
      '        xch     a,[de]', f'        mov     !0{a_st + 3:04x}h,a', '        mov     a,#0c3h', '        mov     [de],a')
    expect[a_st + 3] = (w + 5) & 0xff
    expect[a_d] = 0xc3
    L('        mov     0fe30h,a', '        mov     a,0ff61h', '        mov     0ff61h,a',       # internal RAM, SFR
      '        mov     a,0ff09h', '        call    !0fe20h', '        nop')                    # a unit register, IRAM code


def section(n, p, m, name, xp):
    r, lw = pattern(name, m, p * xp)
    sections.append((n, p, m, name, r, lw))
    wr(0xfd99, 0)                                                   # disarm
    L(f'        mov     mm,#0{(m << 4) | 7:02x}h')
    wr(0xfd9a, n)
    wr(0xfd9b, m)
    wr(0xfd9c, p)
    wr(0xfd95, r & 0xff)
    wr(0xfd96, r >> 8)
    wr(0xfd97, lw & 0xff)
    wr(0xfd98, lw >> 8)
    wr(0xfd99, 1)                                                   # armed from the next cycle
    block(n)
    wr(0xfd99, 0)


def build_program(xp):
    L('        cpu     78310', '        page    0', '        include "reg78310.inc"', '        org     2000h',
      '        br      !start', '        org     2100h',
      'start:  di', '        movw    sp,#0dfffh',
      '        mov     0fe20h,#00h', '        mov     0fe21h,#00h', '        mov     0fe22h,#56h')   # nop, nop, ret
    pre[0xffb0], pre[0xffb1] = 0x34, 0x12
    n = 1
    for m, pats in ((0, ('k0', 'k1', 'last', 'early', 'k2')), (3, ('k0', 'k1', 'early'))):          # fXX / 8
        for nm in pats:
            section(n, 4, m, nm, xp)
            n += 1
    L('        mov     stbc,#00h')                                  # fXX / 2
    for m in (0, 1, 2, 3):
        for nm in ('k0', 'k1', 'k2', 'k5', 'late1', 'last', 'early'):
            section(n, 1, m, nm, xp)
            n += 1
    L('        mov     mm,#07h', '        mov     !0fd91h,a', 'fin:    br      fin', '        end')


def run(binf, tag, gens):
    log, dt = gate1.simulate(binf, NST, tag, ('-gSDEV=true', '-gWDEV=true') + gens)
    lines = open(log).read().split('\n')
    wl = open(log + '.wait').read().split('\n')
    return lines, [x for x in wl if x], dt


def main(a):
    gate1.results_arg(a)
    xp = int(a[a.index('--xp') + 1]) if '--xp' in a else 1
    gate1.XP = xp
    gate1.COV = False
    build_program(xp)
    asm = os.path.join(W, 'gate5.asm')
    open(asm, 'w').write('\n'.join(prog) + '\n')
    lst = os.path.join(W, 'gate5.lst')
    r = subprocess.run([gate1.ASL, '-q', '-L', '-i', ASLINC, '-olist', lst, '-o', os.path.join(W, 'gate5.p'), asm],
                       capture_output=True, text=True)
    if r.returncode or 'warning' in (r.stdout + r.stderr).lower():
        sys.exit('gate5: asl: ' + r.stdout[-3000:] + r.stderr[-2000:])
    binf = os.path.join(W, 'gate5.bin')
    subprocess.run([gate1.P2BIN, '-q', os.path.join(W, 'gate5.p'), binf, '-r', '$0-$ffff', '-l', '0'], check=True)
    img = bytearray(open(binf, 'rb').read())
    for ad, v in pre.items():
        img[ad] = v
    open(binf, 'wb').write(img)
    la, wa, dta = run(binf, 'gate5', ())
    lb, wb, dtb = run(binf, 'gate5b', ('-gWCPL=true',))
    lc, wc, dtc = run(binf, 'gate5c', ('-gWSTUCK=true',))
    res = {}

    def judge(g, ok, desc):
        res.setdefault(g, [0, 0])
        res[g][0] += 1
        res[g][1] += bool(ok)
        gate1.result(g, 'pass' if ok else 'FAIL', desc)
        if not ok and res[g][0] - res[g][1] <= 12:
            print(f'    {g}: {desc}: FAIL')

    if any(x.startswith('wait: no end') for x in wa + wb):
        judge('END', False, 'a waited cycle without an end')
    # run C: bus_wait never falls (a memory that never answers): the core waits, the test bench's bound ends the run
    judge('END', wc[-1:] == ['wait: no end'] and any(x.startswith('end ') for x in lc),
          f'bus_wait held high: the first armed cycle does not end and the bound stops the run ({wc[-1:]})')
    secs = {s[0]: s for s in sections}
    kinds = {}
    per_sec = {}
    for ln in wa:
        f = ln.split()
        sec, a0, isw, adr, data, r0, r1, wf, wl_, ah, wh, tba, tb1, kf, kh, dbl, rfb = (
            int(f[0]), int(f[1]), f[2] == '1', int(f[3], 16), int(f[4], 16), int(f[5]), int(f[6]), int(f[7]),
            int(f[8]), f[9] == '1', f[10] == '1', int(f[11]), int(f[12]), f[13] == '1', f[14] == '1', f[15] == '1',
            f[16] == '1')
        if sec not in secs:
            judge('CYCLE', False, f'a cycle in section {sec}, which the program does not have: {ln}')
            continue
        n, p, m, name, r, lw = secs[sec]
        pc = p * xp
        k = kof(m, pc, r, lw)
        hi = [x for x in range(r, r + lw) if x <= r1] if lw > 0 else []   # the device sees the fall one clock late
        want = (2 * pc, (5 + 2 * m + 2 * k) * pc, hi[0] if hi else -1, hi[-1] if hi else -1, True, True, 2 + m + k)
        got = (r0, r1, wf, wl_, ah, wh, tb1 - tba)
        kind = ('fetch' if kf else 'high byte' if kh else 'low byte' if adr in (0xffb0, 0xffb2) else
                'write' if isw else 'read')
        for kk, on in ((kind, True), ('behind a doubled first state', dbl), ('behind a refresh', rfb)):
            if on:
                kinds[kk] = kinds.get(kk, 0) + 1
                per_sec.setdefault(sec, set()).add(kk)
        judge(f'p{p} m{m} {name}', want == got,
              f'section {sec} (p = {p}, m = {m}, {name}: r {r}, L {lw}, k = {k}) {kind} {"W" if isw else "R"} '
              f'{adr:04X}H: strobe / its fall / bus_wait first, last / bus_a, bus_we held / states {got}, want {want}')
    # every section ran every kind of the block
    for sec in secs:
        need = {'fetch', 'read', 'write', 'low byte', 'high byte'}
        judge('KINDS', need <= per_sec.get(sec, set()), f'section {sec}: kinds {sorted(per_sec.get(sec, set()))}')
    judge('KINDS', kinds.get('behind a doubled first state', 0) > 0 and kinds.get('behind a refresh', 0) > 0,
          f'cycles behind a doubled first state {kinds.get("behind a doubled first state", 0)}, behind a refresh '
          f'{kinds.get("behind a refresh", 0)}')
    # the results: the last write to every address the program checks
    mem = {}
    for ln in la:
        p_ = ln.split()
        if len(p_) > 7 and p_[1] == 'W':
            mem[int(p_[5], 16) << 8 | int(p_[7], 16)] = int(p_[3], 16)
    for ad, v in sorted(expect.items()):
        judge('RESULT', mem.get(ad) == v, f'{ad:04X}H = {mem.get(ad)}, want {v:02X}')
    judge('RESULT', 0xfd91 in mem, 'the program reached its end (the write to FD91H)')
    # run B: the input high outside the external cycles changes nothing
    strip = lambda w: [' '.join(x.split()[:7] + x.split()[9:]) for x in w]           # noqa: E731
    da = [x for x in la if not x.startswith('end')]
    db = [x for x in lb if not x.startswith('end')]
    first = next((i for i in range(min(len(da), len(db))) if da[i] != db[i]), None)
    judge('INTERNAL', da == db, f'cycle log with bus_wait high outside the external cycles equal to run A '
                                f'({len(da)} / {len(db)} lines; first difference {first}: '
                                f'{da[first] if first is not None else ""} / {db[first] if first is not None else ""})')
    sa, sb = strip(wa), strip(wb)
    first = next((i for i in range(min(len(sa), len(sb))) if sa[i] != sb[i]), None)
    judge('INTERNAL', sa == sb, f'wait log equal to run A ({len(sa)} / {len(sb)} cycles; first difference {first})')
    print('  kinds of the armed external cycles: ' + ', '.join(f'{k} {v}' for k, v in sorted(kinds.items())))
    for g, (n, ok) in res.items():
        print(f'  {g}: {ok} / {n}')
    tot, okc = sum(n for n, _ in res.values()), sum(ok for _, ok in res.values())
    print(f'gate5: {okc} / {tot} checks pass ({dta + dtb + dtc:.0f} s simulation)')
    return 0 if okc == tot else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
