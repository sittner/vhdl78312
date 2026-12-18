#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Gate 3: interrupts, programs made from the manual and docs/upd78312/cpu.md
(no model), run on the joined core from /RESET like gate 2 (tools/gate1.py's simulator, tb/tb_core.vhd).

The requests come from the test bench's stimulus (tb_core.vhd: a write of d to FD80H + i raises the controller's
request input p_flag(i) for the state that ends d states after the write; the peripherals are not built). Sources:
EXIF0 (i = 4, EIC0, vector 0004H -> 2006H), TMF0 (i = 7, TMIC0, 000EH -> 2015H), ADF (i = 13, ADIC, 0028H -> 2033H);
the mask ROM's vectors lead to 2003H + 3k in the external image (read from the ROM). Levels: EXIF0 3, ADF 2, TMF0 1
(0 is the highest). Every handler: SEL RB1 (bank 1: its HL is the log pointer, so it changes neither the string's C
nor its pointers), PUSH AX, logs [10H + i, bank 0's C (FEF2H), the pushed PC low, high] (cpu.md 3.6.4: the PC is
pushed last, high byte first, so [SP] is its low byte), EI, a delay loop, logs [20H + i], POP AX, RETI.

Groups and their verdicts (results judged by the manual's definitions; times printed, not judged: the pins do not
show the rows' boundaries the manual's counts refer to):
  STRING   MOVBK, MOVM, XCHM, XCHBK, CMPBKE, CMPME ([DE+], C = 20): each run without and with a request raised while
           the string runs; both runs' A, C, DE, HL, PSW's flags and memory equal the manual's result; in the run with
           the request the handler ran once, inside the string (0 < C at entry < 20), with the pushed PC = the
           string's own address (cpu.md 3.2.2: "the pushed PC is the string's address, and the RETI starts it
           again").
  PRIORITY two requests pending at once (levels 3 and 1): the higher first, the lower behind its RETI.
  NEST     a higher request during a lower one's handler (after its EI): it nests (ISPR allows).
  HOLD     a lower request during a higher one's handler: held until the RETI.
  EI       a request pending under DI is not taken; after EI it is taken in place of the instruction behind EI
           (cpu.md 3.2.1 item 2).
  VECREAD  two-phase.md 2.4 (the taken request kept): a higher request raised k states after a lower one, k swept over the lower one's entry
           (its acknowledge and its vector read included): each handler runs exactly once.

  gate3.py [--plant NAME] [--xp N] [--a | --b] [--quick] [--results FILE]
           --a / --b: the first / the second program alone; --quick: the quick tier's part (README 2.8): VECREAD k = 0
           ... 8, RACE's mask write and POP PSW, NMI's five cases and its window d = 0 ... 8; --results: every check,
           one line each, for diff; build first: tools/build_core.sh [--plant NAME]; --plant only names the run.
           Each program ends with a write to FD91H (the test bench's end of the run).
Verdict line: "gate3: N / M checks pass".
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK, irom  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)
sys.path.insert(0, HERE)
import capcmp  # noqa: E402
import gate1  # noqa: E402

W = os.path.join(WORK, 'build', 'hdl', 'cpu3')
ASLINC = os.path.join(ROOT, 'asm', 'asl-current', 'include')     # (in git: the vendored assembler's names)
IROM = irom()                    # the internal ROM image: the test ROM (model/tools/cpuroot.py)
SRC = {4: ('eic0', 3, 0x04), 7: ('tmic0', 1, 0x0e), 13: ('adic', 2, 0x28)}
LOG0 = 0xD900
N = 20
S, Z, AC, PV, SUB, CY = 7, 6, 4, 2, 1, 0

prog, checks, labels = [], [], {}
addr = [0xD000]


def L(*x):
    prog.extend(x)


def store(group, desc, want, mask=0xff):
    a = addr[0]
    L(f'        mov     !0{a:04x}h,a')
    checks.append((group, desc, a, want, mask))
    addr[0] += 1


def logmark(v):
    L('        sel     rb1', f'        mov     a,#0{v:02x}h', '        mov     [hl+],a', '        sel     rb0')


def build_program():
    rom = open(IROM, 'rb').read()
    L('        cpu     78310', '        page    0', '        include "reg78310.inc"', '        org     2000h',
      '        br      !start')
    for i, (reg, lvl, vec) in SRC.items():
        tgt = rom[vec] | rom[vec + 1] << 8
        L(f'        org     0{tgt:04x}h', f'        br      !h{i}')
    L('        org     2100h', 'start:  di', '        mov     rfm,#00h', '        movw    sp,#0dfffh',
      '        sel     rb1', f'        movw    hl,#0{LOG0:04x}h', '        sel     rb0',
      '        mov     0fe30h,#18h')                                # the handlers' delay loop count
    for i, (reg, lvl, vec) in SRC.items():
        L(f'        mov     {reg},#0{lvl:02x}h')                    # unmasked, its level, flag clear
    # ---- STRING ----------------------------------------------------------------------------------------------------
    kinds = [('movbk', '[de+],[hl+]'), ('movm', '[de+],a'), ('xchm', '[de+],a'), ('xchbk', '[de+],[hl+]'),
             ('cmpbke', '[de+],[hl+]'), ('cmpme', '[de+],a')]
    blk = 0xD100
    for ki, (ins, ops) in enumerate(kinds):
        for run in (0, 1):
            de, hl = blk, blk + 0x40
            src = [(0x31 + 7 * j + ki) & 0xff for j in range(N)]
            dst = [(0x80 + 3 * j + ki) & 0xff for j in range(N)]
            av = 0x5c + ki
            if ins in ('cmpbke',):
                dst = list(src)                                     # equal blocks: the string runs C elements
            if ins == 'cmpme':
                dst = [av] * N
            for j in range(N):
                L(f'        mov     a,#0{dst[j]:02x}h', f'        mov     !0{de + j:04x}h,a',
                  f'        mov     a,#0{src[j]:02x}h', f'        mov     !0{hl + j:04x}h,a')
            lab = f'st{ki}r{run}'
            L(f'        movw    de,#0{de:04x}h', f'        movw    hl,#0{hl:04x}h', f'        mov     c,#0{N:02x}h',
              '        mov     pswl,#00h', f'        mov     a,#0{av:02x}h')
            if run:
                L('        ei', '        mov     a,#60', '        mov     !0fd84h,a', f'        mov     a,#0{av:02x}h')
            L(f'{lab}:  {ins:7s} {ops}')
            if run:
                L('        di')
            # the manual's result
            mem, a = list(dst), av
            p = 0
            if ins == 'movbk':
                mem = list(src)
            elif ins == 'movm':
                mem = [av] * N
            elif ins == 'xchm':
                for j in range(N):
                    mem[j], a = a, mem[j]
            elif ins == 'xchbk':
                mem = list(src)
            else:
                p = (1 << Z) | (1 << SUB)                           # the last compare: equal
            g = 'STRING'
            store(g, f'{ins} run {run}: A', a)
            L('        mov     a,pswl')
            store(g, f'{ins} run {run}: PSW flags', p, 0xd7)
            L('        mov     a,c')
            store(g, f'{ins} run {run}: C', 0)
            L('        movw    ax,de')                         # A is the pair's high byte, X its low
            store(g, f'{ins} run {run}: DE high', (de + N) >> 8)
            L('        mov     a,x')
            store(g, f'{ins} run {run}: DE low', (de + N) & 0xff)
            L('        movw    ax,hl')
            hlf = hl + N if ops.endswith('[hl+]') else hl
            store(g, f'{ins} run {run}: HL high', hlf >> 8)
            L('        mov     a,x')
            store(g, f'{ins} run {run}: HL low', hlf & 0xff)
            labels[lab] = dict(ins=ins, run=run, de=de, hl=hl, mem=mem,
                               hmem=(list(dst) if ins == 'xchbk' else None))
            blk += 0x80
    # ---- PRIORITY, NEST, HOLD, EI ---------------------------------------------------------------------------------
    def wait(n):
        L(f'        mov     b,#0{n:02x}h', f'w{len(prog)}:   dbnz    b,$w{len(prog)}')
    logmark(0xA1)                                                   # PRIORITY
    L('        mov     a,#2', '        mov     !0fd84h,a', '        mov     a,#2', '        mov     !0fd87h,a')
    wait(30)
    L('        ei')
    wait(120)
    L('        di')
    logmark(0xA2)                                                   # NEST: 4 first, 7 during 4's handler
    L('        ei', '        mov     a,#250', '        mov     !0fd87h,a', '        mov     a,#2', '        mov     !0fd84h,a')
    wait(200)
    L('        di')
    logmark(0xA3)                                                   # HOLD: 7 first, 4 during 7's handler
    L('        ei', '        mov     a,#250', '        mov     !0fd84h,a', '        mov     a,#2', '        mov     !0fd87h,a')
    wait(200)
    L('        di')
    logmark(0xA4)                                                   # EI
    L('        mov     a,#2', '        mov     !0fd84h,a')
    wait(40)
    L('        sel     rb1', '        mov     a,#0a5h', '        mov     [hl+],a', '        mov     a,#0a6h', '        ei',
      'eiafter: mov     [hl+],a', '        sel     rb0')
    wait(80)
    L('        di')
    # ---- VECREAD: 7 raised k states after 4, k swept ----------------------------------------------------------------
    for k in range(0, NVEC):
        logmark(0xC0)
        L('        ei', '        mov     a,#20', '        mov     !0fd84h,a', f'        mov     a,#{k}', '        mov     !0fd87h,a')
        wait(120)
        L('        di')
    logmark(0xEE)
    L('        mov     !0fd91h,a', 'fin:    br      fin')         # the test bench ends the run (README 2.5)
    # the handlers
    for i in SRC:
        L(f'h{i}:     sel     rb1', '        push    ax', f'        mov     a,#0{0x10 + i:02x}h', '        mov     [hl+],a',
          '        mov     a,0fef2h', '        mov     [hl+],a', '        movw    ax,sp', '        movw    de,ax',
          '        incw    de', '        incw    de', '        mov     a,[de+]',
          '        mov     [hl+],a', '        mov     a,[de+]', '        mov     [hl+],a', '        ei',
          '        mov     a,0fe30h', '        mov     b,a', f'hw{i}:    dbnz    b,$hw{i}', f'        mov     a,#0{0x20 + i:02x}h',
          '        mov     [hl+],a', '        pop     ax', '        reti')
    L('        end')


def parse_log(mem):
    """the handlers' records and the main's marks from the log region, in order"""
    out, a = [], LOG0
    while a in mem:
        v = mem[a]
        if 0x10 <= v < 0x20 and v - 0x10 in SRC:
            out.append(('E', v - 0x10, mem.get(a + 1), mem.get(a + 2, 0) | mem.get(a + 3, 0) << 8, a))
            a += 4
        elif 0x20 <= v < 0x30 and v - 0x20 in SRC:
            out.append(('X', v - 0x20))
            a += 1
        else:
            out.append(('M', v))
            a += 1
    return out


# ---- the second program (README 2.5; the rules: README 4.2, 4.3): RACE and NMI -------------------------
# EXIF0 (i = 4, level 3, vector 0004H -> 2006H) for RACE; TMF0 (i = 7, level 1, 000EH -> 2015H) beside NMI (0002H ->
# 2003H, through the internal ROM's vectors). Log records (bank 1's HL, from LOG0): RACE's handler [14H, ISPR, EIC0,
# the pushed PC low, high]; a case [C0H + kind, d]; behind it [D0H, ISPR, EIC0]; the maskable handler beside NMI
# [17H, ISPR] at entry and [27H, ISPR] before its RETI; NMI's handler [4EH, ISPR] and [5EH, ISPR]; an NMI case
# [E0H + n, d]; behind it [D1H, ISPR].
RKINDS = [('mask write (MOV EIC0,#0C3H)', ['mov     eic0,#0c3h'], 48),
          ('flag-clear write (CLR1 EIC0.7)', ['clr1    eic0.7'], 48),
          ('level change, masked (MOV EIC0,#0C1H)', ['mov     eic0,#0c1h'], 32),
          ('DI', ['di'], 32),
          ('CLR1 PSWH.1 (IE)', ['clr1    pswh.1'], 32),
          ('POP PSW (IE = 0)', ['pop     psw'], 32),
          ('MOV PSWH,#00H (IE = 0)', ['mov     pswh,#00h'], 32)]
NCASES = [('NMI with IE = 0', 0), ('NMI with IE = 1', 1), ('NMI during the maskable handler', 2),
          ('a second NMI edge during the NMI routine', 3), ('a maskable request during the NMI routine', 4)]
NWIN = 45
NVEC = 41                        # VECREAD's k = 0 ... NVEC - 1
RSEL = None                      # RACE's kinds run (None: all)
QUICK = (9, (0, 5), 9)           # --quick: VECREAD k = 0 ... 8; RACE's mask write and POP PSW; NMI's window
                                 # d = 0 ... 8 (the cases that caught the plants and the faults found earlier)
LOGB = 0xA000                    # the second program's log (it is longer than the first's room below the stack)
WITH_NMI = True                  # the NMI group (defect 3)
WIN0 = 28


def build_race_program():
    rom = open(IROM, 'rb').read()
    p = []
    lab_k = []

    def L(*x):
        p.extend(x)

    def mark(*v):
        L('        sel     rb1')
        for x in v:
            if isinstance(x, str):
                L(f'        mov     a,{x}', '        mov     [hl+],a')
            else:
                L(f'        mov     a,#0{x:02x}h', '        mov     [hl+],a')
        L('        sel     rb0')

    def wait(n):
        L(f'        mov     b,#0{n:02x}h', f'w{len(p)}:   dbnz    b,$w{len(p)}')
    tg = lambda v: rom[v] | rom[v + 1] << 8                          # noqa: E731
    L('        cpu     78310', '        page    0', '        include "reg78310.inc"', '        org     2000h',
      '        br      !start', f'        org     0{tg(2):04x}h', '        br      !hn',
      f'        org     0{tg(4):04x}h', '        br      !hr', f'        org     0{tg(0x0e):04x}h', '        br      !hm',
      '        org     2100h', 'start:  di', '        mov     rfm,#00h', '        movw    sp,#0dfffh',
      '        sel     rb1', f'        movw    hl,#0{LOGB:04x}h', '        sel     rb0', '        mov     tmic0,#01h',
      '        mov     0fe32h,#30h')                                    # the handlers' delay loop count
    # ---- RACE ----------------------------------------------------------------------------------------------------
    for k, (nm, ins, nd) in enumerate(RKINDS):
        if RSEL is not None and k not in RSEL:
            continue
        for d in range(nd):
            mark(0xC0 + k, d)
            L('        mov     eic0,#03h')
            if k == 5:
                L('        push    psw')                            # IE = 0 on the stack
            L('        ei', f'        mov     a,#{d}', '        mov     !0fd84h,a')
            lab = f'rc{k}d{d}'
            L(f'{lab}: {ins[0]}')
            lab_k.append((k, d, lab))
            L('        nop', '        nop', '        nop', '        nop', '        nop', '        nop', '        di')
            mark(0xD0, 'ispr', 'eic0')
    # ---- NMI -----------------------------------------------------------------------------------------------------
    L('        mov     eic0,#43h')
    if not WITH_NMI:
        NC, NW = [], 0
    else:
        NC, NW = NCASES, NWIN
    for n, (nm, kind) in enumerate(NC):
        mark(0xE0 + n, 0)
        if kind == 0:
            L('        di', '        mov     a,#2', '        mov     !0fd8fh,a')
            wait(60)
        elif kind == 1:
            L('        ei', '        mov     a,#2', '        mov     !0fd8fh,a')
            wait(60)
            L('        di')
        elif kind == 2:                                           # NMI in 150 states, TMF0 now
            L('        ei', '        mov     a,#250', '        mov     !0fd8fh,a', '        mov     a,#2', '        mov     !0fd87h,a')
            wait(250)
            L('        di')
        elif kind == 3:                                           # NMI now; its routine raises the second edge
            L('        di', '        mov     0fe31h,#1', '        mov     a,#2', '        mov     !0fd8fh,a')
            wait(250)
        else:                                                     # TMF0 in 150 states, NMI now (its routine: EI)
            L('        ei', '        mov     a,#150', '        mov     !0fd87h,a', '        mov     a,#2', '        mov     !0fd8fh,a')
            wait(250)
            L('        di')
        mark(0xD1, 'ispr')
    # NMI in the window: the NMI stimulus written first with a delay of WIN0 + d states, TMF0's right behind it
    L('        mov     0fe32h,#02h')                              # short handlers for the sweep
    for d in range(NW):
        mark(0xE8, d)
        L('        ei', f'        mov     a,#{WIN0 + d}', '        mov     !0fd8fh,a', '        mov     a,#2', '        mov     !0fd87h,a')
        wait(60)
        L('        di')
        mark(0xD1, 'ispr')
    mark(0xEE)
    L('        mov     !0fd91h,a', 'fin:    br      fin')         # the test bench ends the run (README 2.5)
    # handlers
    L('hr:     sel     rb1', '        push    ax', '        mov     a,#14h', '        mov     [hl+],a', '        mov     a,ispr',
      '        mov     [hl+],a', '        mov     a,eic0', '        mov     [hl+],a', '        movw    ax,sp',
      '        movw    de,ax', '        incw    de', '        incw    de', '        mov     a,[de+]', '        mov     [hl+],a',
      '        mov     a,[de+]', '        mov     [hl+],a', '        pop     ax', '        reti')
    for nm, tag in (('hm', 0x17), ('hn', 0x4E)):
        L(f'{nm}:     sel     rb1', '        push    ax', f'        mov     a,#0{tag:02x}h', '        mov     [hl+],a',
          '        mov     a,ispr', '        mov     [hl+],a')
        if nm == 'hn':                                            # the second NMI edge, once, when FE31H says so
            L('        cmp     0fe31h,#0', '        bz      $hn1', '        mov     0fe31h,#0', '        mov     a,#20',
              '        mov     !0fd8fh,a', 'hn1:    nop')
        L('        ei', '        mov     a,0fe32h', '        mov     b,a',
          f'{nm}w:    dbnz    b,${nm}w', f'        mov     a,#0{tag + 0x10:02x}h', '        mov     [hl+],a',
          '        mov     a,ispr', '        mov     [hl+],a', '        pop     ax', '        reti')
    L('        end')
    return p, lab_k


def parse_race_log(mem):
    """the second program's records in order: (tag, bytes...)"""
    size = {0x14: 5, 0xD0: 3, 0x17: 2, 0x27: 2, 0x4E: 2, 0x5E: 2, 0xD1: 2, 0xEE: 1}
    out, a = [], LOGB
    while a in mem:
        v = mem[a]
        n = 2 if 0xC0 <= v <= 0xC6 or 0xE0 <= v <= 0xE8 else size.get(v, 1)
        out.append(tuple(mem.get(a + i) for i in range(n)))
        a += n
    return out


def run_race(judge, lab_by_name):
    """the second simulation; judges RACE and NMI"""
    p, lab_k = build_race_program()
    asm = os.path.join(W, 'gate3b.asm')
    open(asm, 'w').write('\n'.join(p) + '\n')
    lst = os.path.join(W, 'gate3b.lst')
    r = subprocess.run([gate1.ASL, '-q', '-L', '-i', ASLINC, '-olist', lst, '-o', os.path.join(W, 'gate3b.p'), asm],
                       capture_output=True, text=True)
    if r.returncode:
        sys.exit('gate3: asl (gate3b): ' + r.stdout[-3000:] + r.stderr[-2000:])
    subprocess.run([gate1.P2BIN, '-q', os.path.join(W, 'gate3b.p'), os.path.join(W, 'gate3b.bin'), '-r', '$0-$ffff', '-l', '0'],
                   check=True)
    lab = {}
    for ln in open(lst, errors='replace'):
        m = re.match(r'\s*\d+/\s*([0-9A-F]+) :.*?\s(\w+):\s', ln)
        if m:
            lab[m.group(2).lower()] = int(m.group(1), 16)
    log, dt = gate1.simulate(os.path.join(W, 'gate3b.bin'), 200000, 'gate3b')
    cyc, rf, rfm = capcmp.sim_log(log)
    mem = {}
    for t, kind, a8, d, tbc, hi, rom in cyc:
        if kind == 'W':
            mem[hi << 8 | a8] = d
    recs = parse_race_log(mem)
    # split into cases: a case mark, then everything up to the next case mark
    cases, cur = [], None
    for x in recs:
        if 0xC0 <= x[0] <= 0xC6 or 0xE0 <= x[0] <= 0xE8 or x[0] == 0xEE:
            cur = [x]
            cases.append(cur)
        elif cur is not None:
            cur.append(x)
    judge('RACE', len(cases) and cases[-1][0] == (0xEE,), 'the program ran to its end')
    ran = {}
    by = {(c[0][0], c[0][1]): c[1:] for c in cases if len(c[0]) == 2}
    for k, d, lb in lab_k:
        body = by.get((0xC0 + k, d))
        if body is None:
            judge('RACE', False, f'{RKINDS[k][0]}, d = {d}: no record')
            continue
        ents = [x for x in body if x[0] == 0x14]
        after = [x for x in body if x[0] == 0xD0]
        ok = len(ents) <= 1 and len(after) == 1 and after[0][1] == 0x00
        why = f'{len(ents)} entries, ISPR behind {after[0][1] if after else None}'
        if ents:
            e = ents[0]
            ok = ok and e[1] == 0x08 and not e[2] & 0x80                  # level 3's bit, its flag cleared
            why += f', in the handler ISPR {e[1]:02X} EIC0 {e[2]:02X} pushed PC {e[3] | e[4] << 8:04X}'
            pc = e[3] | e[4] << 8
            if 3 <= k <= 5:                                              # IE cleared: taken only in its place
                ok = ok and pc == lab[lb]
            elif k == 6:                                                 # the store's data state lies behind
                ok = ok and pc in (lab[lb], lab[lb] + 3)                 # the row: in its place or behind it
            elif k == 1:                                                 # a request set behind the clear: any
                ok = ok and lab[lb] <= pc <= lab[lb] + 9                 # boundary up to the DI
            else:                                                        # masked by the write: in front of it
                ok = ok and pc in (lab[lb], lab[lb] + 3)                 # or right behind it
        elif k >= 3:
            ok = ok and after[0][2] & 0x80 != 0                          # not taken: still pending behind
        ran.setdefault(k, []).append('r' if ents else '.')
        judge('RACE', ok, f'{RKINDS[k][0]}, d = {d}: {why} (instruction at {lab[lb]:04X})')
    for k, v in ran.items():
        print(f'  RACE {RKINDS[k][0]:40s} d = 0 ...: {"".join(v)}  (r: the handler ran)')
    if not WITH_NMI:
        return dt
    # NMI
    for n, (nm, kind) in enumerate(NCASES):
        body = by.get((0xE0 + n, 0), [])
        seq = [x[0] for x in body]
        isp = {x[0]: x[1] for x in body if len(x) > 1}
        after = [x for x in body if x[0] == 0xD1]
        end0 = len(after) == 1 and after[0][1] == 0x00
        if kind in (0, 1):
            ok = seq == [0x4E, 0x5E, 0xD1] and isp[0x4E] == 0 and end0
        elif kind == 2:
            # the maskable handler's level (1: ISPR 02H) in service while NMI's routine runs and still after its RETI
            ok = (seq == [0x17, 0x4E, 0x5E, 0x27, 0xD1] and isp[0x4E] == 0x02 and isp[0x5E] == 0x02
                  and isp[0x27] == 0x02 and end0)
        elif kind == 3:
            ok = seq == [0x4E, 0x5E, 0x4E, 0x5E, 0xD1] and end0
        else:
            ok = seq == [0x4E, 0x5E, 0x17, 0x27, 0xD1] and isp[0x17] == 0x02 and end0
        judge('NMI', ok, f'{nm}: records {[tuple("%02X" % y for y in x) for x in body]}')
    wins = []
    for d in range(NWIN):
        body = by.get((0xE8, d), [])
        seq = [x[0] for x in body]
        after = [x for x in body if x[0] == 0xD1]
        ents = sorted(x for x in seq if x in (0x17, 0x4E))
        ok = ents == [0x17, 0x4E] and seq.count(0x27) == 1 and seq.count(0x5E) == 1 and len(after) == 1 \
            and after[0][1] == 0
        ok = ok and all(x[1] == 0x02 for x in body if x[0] in (0x17, 0x27))
        wins.append(''.join({0x17: 'm', 0x4E: 'n'}.get(x, '') for x in seq))
        judge('NMI', ok, f'NMI {d} states behind the maskable request: records '
                         f'{[tuple("%02X" % y for y in x) for x in body]}')
    print('  NMI in the window: entry orders over d: ' + ' '.join(wins))
    ev = [(ln.split()[1], int(ln.split()[4])) for ln in open(log) if ln.split()[1:2] in (['N'], ['P'])]
    wm = [(d, tbc) for t, kind, a8, d, tbc, hi, rom in cyc if kind == 'W' and LOGB >> 8 <= hi < (LOGB >> 8) + 0x10]
    marks = [wm[i][1] for i in range(len(wm) - 1) if wm[i][0] == 0xE8] + [10 ** 9]
    rel = []
    for a0, b0 in zip(marks, marks[1:]):
        nn = [t for k, t in ev if k == 'N' and a0 < t < b0]
        pp = [t for k, t in ev if k == 'P' and a0 < t < b0]
        if nn and pp:
            rel.append(nn[0] - pp[0])
    print(f'  NMI in the window: the NMI edge against the maskable request\'s pulse, states: {rel}')
    return dt


def main(a):
    global NVEC, RSEL, NWIN
    gate1.results_arg(a)
    if '--quick' in a:                              # the quick tier's part (README 2.8): both programs, cut
        NVEC, RSEL, NWIN = QUICK
    if '--b' in a:                                  # the second program alone (RACE, NMI)
        res = {}

        def judge(g, ok, desc):
            res.setdefault(g, [0, 0])
            res[g][0] += 1
            res[g][1] += bool(ok)
            gate1.result(g, 'pass' if ok else 'FAIL', desc)
            if not ok:
                print(f'    {g}: {desc}: FAIL')
        gate1.XP = int(a[a.index('--xp') + 1]) if '--xp' in a else 1
        dt = run_race(judge, {})
        for g, (n, ok) in res.items():
            print(f'  {g}: {ok} / {n}')
        tot, okc = sum(n for n, _ in res.values()), sum(ok for _, ok in res.values())
        print(f'gate3: {okc} / {tot} checks pass ({dt:.0f} s simulation; the second program only)')
        return 0 if okc == tot else 1
    build_program()
    asm = os.path.join(W, 'gate3.asm')
    open(asm, 'w').write('\n'.join(prog) + '\n')
    lst = os.path.join(W, 'gate3.lst')
    r = subprocess.run([gate1.ASL, '-q', '-L', '-i', ASLINC, '-olist', lst, '-o', os.path.join(W, 'gate3.p'), asm],
                       capture_output=True, text=True)
    if r.returncode:
        sys.exit('gate3: asl: ' + r.stdout[-3000:] + r.stderr[-2000:])
    subprocess.run([gate1.P2BIN, '-q', os.path.join(W, 'gate3.p'), os.path.join(W, 'gate3.bin'), '-r', '$0-$ffff', '-l', '0'],
                   check=True)
    lab = {}
    for ln in open(lst, errors='replace'):
        m = re.match(r'\s*\d+/\s*([0-9A-F]+) :.*?\s(\w+):\s', ln)
        if m:
            lab[m.group(2).lower()] = int(m.group(1), 16)
    gate1.XP = int(a[a.index('--xp') + 1]) if '--xp' in a else 1
    log, dt = gate1.simulate(os.path.join(W, 'gate3.bin'), 260000, 'gate3')
    cyc, rf, rfm = capcmp.sim_log(log)
    mem, wt = {}, {}
    for t, kind, a8, d, tbc, hi, rom in cyc:
        if kind == 'W':
            mem[hi << 8 | a8] = d
            wt.setdefault(hi << 8 | a8, tbc)
    pulses = [(int(ln.split()[4]), int(ln.split()[2], 16)) for ln in open(log) if ln.split()[1:2] == ['P']]
    res = {}                                                        # group -> [checks, pass]

    def judge(g, ok, desc):
        res.setdefault(g, [0, 0])
        res[g][0] += 1
        res[g][1] += bool(ok)
        gate1.result(g, 'pass' if ok else 'FAIL', desc)
        if not ok:
            print(f'    {g}: {desc}: FAIL')
    for g, desc, ad, want, mask in checks:
        got = mem.get(ad)
        judge(g, got is not None and (got & mask) == (want & mask),
              f'{desc}: got {None if got is None else "%02x" % got}, want {want & mask:02x}')
    # the strings' memory and the handlers inside them
    recs = parse_log(mem)
    ents = [x for x in recs if x[0] == 'E']
    for name, v in labels.items():
        de = v['de']
        okm = all(mem.get(de + j) == v['mem'][j] for j in range(N))
        if v['hmem'] is not None:
            okm = okm and all(mem.get(v['hl'] + j) == v['hmem'][j] for j in range(N))
        judge('STRING', okm, f'{v["ins"]} run {v["run"]}: memory')
        if v['run']:
            pc = lab[name]
            mine = [x for x in ents if x[3] == pc]
            judge('STRING', len(mine) == 1 and 0 < mine[0][2] < N,
                  f'{v["ins"]}: one handler inside the string with the pushed PC {pc:04x}: {mine}')
            if mine:
                print(f'  {v["ins"]:7s} interrupted with C = {mine[0][2]} left, pushed PC {mine[0][3]:04X} (the string)')
    # the log's sections
    sec, cur = {}, None
    for x in recs:
        if x[0] == 'M' and x[1] in (0xA1, 0xA2, 0xA3, 0xA4, 0xC0, 0xEE, 0xA5, 0xA6):
            if x[1] in (0xA5, 0xA6):
                sec[cur].append(x)
                continue
            cur = (x[1], len(sec))
            sec[cur] = []
        elif cur is not None:
            sec[cur].append(x)
    seqs = {k[0]: [(e[0], e[1]) if e[0] != 'M' else ('M', e[1]) for e in v] for k, v in sec.items() if k[0] != 0xC0}
    judge('PRIORITY', seqs.get(0xA1) == [('E', 7), ('X', 7), ('E', 4), ('X', 4)], f'order {seqs.get(0xA1)}')
    judge('NEST', seqs.get(0xA2) == [('E', 4), ('E', 7), ('X', 7), ('X', 4)], f'order {seqs.get(0xA2)}')
    judge('HOLD', seqs.get(0xA3) == [('E', 7), ('X', 7), ('E', 4), ('X', 4)], f'order {seqs.get(0xA3)}')
    ei = sec.get(next((k for k in sec if k[0] == 0xA4), None), [])
    judge('EI', [(e[0], e[1]) for e in ei] == [('M', 0xA5), ('E', 4), ('X', 4), ('M', 0xA6)]
          and [e for e in ei if e[0] == 'E'][0][3] == lab['eiafter'], f'order {ei} (the instruction behind EI at {lab.get("eiafter", 0):04X})')
    vr = [v for k, v in sorted(sec.items(), key=lambda kv: kv[0][1]) if k[0] == 0xC0]
    for k, v in enumerate(vr):
        e = sorted(x[1] for x in v if x[0] == 'E')
        judge('VECREAD', e == [4, 7], f'k = {k}: entries {[(x[0], x[1]) for x in v]}')
    print(f'  VECREAD: entry orders over k: ' + ' '.join(''.join('h' if x[1] == 7 else 'l' for x in v if x[0] == 'E')
                                                       for v in vr))
    # VECREAD's coverage: the higher request's pulse against the lower one's vector read (its internal ROM cycle with
    # the vector's address byte, 04H) in states; the sweep must reach both sides of it and the read's own state
    p4 = [tb for tb, i in pulses if i == 4]
    p7 = [tb for tb, i in pulses if i == 7]
    vreads = [tbc for t, kind, a8, d, tbc, hi, rom in cyc if kind == '-' and hi == 0 and a8 == 0x04]
    rel = []
    for tb7 in p7[-len(vr):]:
        before = [v_ for v_ in vreads if v_ >= max([x for x in p4 if x <= tb7 + 60] or [0])]
        if before:
            rel.append(tb7 - min(before, key=lambda v_: abs(v_ - tb7)))
    if rel:
        print(f'  VECREAD: the higher pulse against the lower one\'s vector read, states: {sorted(set(rel))}')
        judge('VECREAD', min(rel) < 0 < max(rel) and 0 in rel, 'the sweep covers the vector read\'s own state')
    # times (printed, not judged): from a request's pulse to its handler's entry record (the handler's first log
    # write), in states, for each entry
    lat = []
    for e in ents:
        te = wt.get(e[4])
        ps = [tb for tb, i in pulses if i == e[1] and te is not None and tb <= te]
        if ps:
            lat.append(te - max(ps))
    if lat:
        print(f'  times (not judged): a request\'s pulse -> its handler\'s entry record: {min(lat)} ... {max(lat)} states '
              f'({len(lat)} entries; the larger ones are requests held by DI, a level in service or a string\'s element)')
    if '--a' not in a:
        dt += run_race(judge, lab)
    for g, (n, ok) in res.items():
        print(f'  {g}: {ok} / {n}')
    tot, okc = sum(n for n, _ in res.values()), sum(ok for _, ok in res.values())
    print(f'gate3: {okc} / {tot} checks pass ({dt:.0f} s simulation)')
    return 0 if okc == tot else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
