#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Test sets for the remaining chip measurements (fw/itest/README.md, "Campaign"); needs monitor v3 (RAM jump tables).

  campaign.py tests2.json timing.json outdir

writes outdir/c_res.json (result dumps through the monitor), c_time.json (TM0 timing), c_trace.json (bus traces,
one test per call, marker write before the part of interest).
"""
import copy
import json
import random
import sys

sys.path.insert(0, __file__.rsplit('/', 1)[0])
import itest

rng = random.Random(7)
MARK = ['sel     rb6', 'mov     a,#15h', 'mov     !0d1e0h,a', 'sel     rb7']      # bus-trace marker (bank 6: A of bank 6)
TM0A = ['sel     rb6', 'movw    ax,0ff88h', 'movw    0fe4ch,ax', 'sel     rb7']      # TM0 -> FE4C
TM0B = ['sel     rb6', 'movw    ax,0ff88h', 'movw    0fe4eh,ax', 'sel     rb7']      # TM0 -> FE4E
TMIC0, CCW = '0ffceh', '0ff4eh'


def base(psw=None):
    return {'key': [0], 'mn': 'CUSTOM', 'bytes': [0], 'regs': [rng.randrange(256) for _ in range(16)],
            'psw': (rng.randrange(256) & ~0x20) | 0x7000 if psw is None else psw, 'sp': 0xd130, 'fix': [],
            'p1': rng.randrange(0, itest.PAT_LEN - 32), 'p2': rng.randrange(0, itest.PAT_LEN - 64)}


def custom(name, code, trace=False, **kw):
    t = base(kw.pop('psw', None))
    t['mn'] = name
    t['code'] = (MARK if trace else []) + code
    if trace:
        t['trace'] = True
    t.update(kw)
    return t


def install(entry, label):
    """write BR !label into a RAM jump table entry (monitor v3: CF00 + 3i)"""
    a = 0xcf00 + 3 * entry
    return ['mov     a,#2ch', f'mov     !0{a:04X}h,a', f'mov     a,#({label}) & 0ffh', f'mov     !0{a + 1:04X}h,a',
            f'mov     a,#({label}) >> 8', f'mov     !0{a + 2:04X}h,a']


def irq_code(tpf):
    # TMF0 (jump table entry 6) requested by software with IE = 1: the handler returns at once (RETI), the pushed PC / PSW
    # stay in the RAM area; the source is masked again afterwards
    return (install(6, 'h{i}') + ([f'set1    {CCW}.1'] if tpf else []) +
            [f'mov     {TMIC0},#07h', f'set1    {TMIC0}.7', 'nop', 'nop', f'mov     {TMIC0},#47h'] +
            ([f'clr1    {CCW}.1'] if tpf else []) + ['br      !t{i}', 'h{i}:', 'reti'])


def flag_code():
    # can software set an interrupt request flag? masked TMIC0, SET1 TMIC0.7, read TMIC0 into A (IE = 0)
    return [f'mov     {TMIC0},#47h', f'set1    {TMIC0}.7', f'mov     a,{TMIC0}', f'mov     {TMIC0},#47h']


def timer_irq_code(nops=16):
    # a real TMF0: TM0 restarted with MD0 = 3 (underflow after about 24 states), TMIC0 unmasked, IE = 1 from the record;
    # the handler returns at once; then timer 0 back to free running from FFFFH and TMIC0 masked
    return (install(6, 'h{i}') + ['movw    0ff8ah,#0003h', f'mov     {TMIC0},#07h', 'mov     0ff80h,#80h'] + ['nop'] * nops +
            [f'mov     {TMIC0},#47h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h', 'br      !t{i}', 'h{i}:', 'reti'])


def brk_code(tpf):
    return (install(17, 'h{i}') + ([f'set1    {CCW}.1'] if tpf else []) + ['brk', 'nop'] +
            ([f'clr1    {CCW}.1'] if tpf else []) + ['br      !t{i}', 'h{i}:', 'reti'])


def callt_code():
    # CALLT [40H] with CCW.TPF = 1: table at 8040 (monitor v3: -> CF60, RET); if the chip ignored TPF it would read the
    # internal ROM's table at 0040H, which holds no entry: put these tests last
    return [f'set1    {CCW}.1', 'callt   [40h]', f'clr1    {CCW}.1']


def call_code(target, k_bytes=None, n=0):
    """TM0, CALL target (internal RAM FE00 with a copied block, or a RET elsewhere), TM0"""
    pre = []
    if k_bytes is not None:
        pre = ['movw    hl,#c{i}', 'movw    de,#0fe00h', f'mov     c,#{len(k_bytes) * n + 1}', 'movbk   [de+],[hl+]']
    code = pre + TM0A + [f'call    !0{target:04X}h'] + TM0B + ['br      !t{i}']
    if k_bytes is not None:
        code += ['c{i}:'] + [f'db      {", ".join(f"0{b:02X}h" for b in k_bytes)}' for _ in range(n)] + ['db      56h']
    return code


def main():
    tests2 = json.load(open(sys.argv[1]))
    timing = json.load(open(sys.argv[2]))
    out = sys.argv[3]
    pat = tests2['pat']

    # ---- result dumps -----------------------------------------------------------------------------------------------
    res = []
    for tpf in (0, 1):
        for _ in range(3):
            res.append(custom(f'IRQ TMF0 TPF={tpf}', irq_code(tpf), psw=(rng.randrange(256) & ~0x20) | 0x7200))
        for _ in range(2):
            res.append(custom(f'BRK TPF={tpf}', brk_code(tpf)))
    for n in range(1, 7):                                  # BRKCS RBn: R5:R4 of bank n = target (fixup)
        t = custom(f'BRKCS RB{n}', [f'brkcs   rb{n}'])
        t['fix'] = [(0xfe80 + (7 - n) * 16 + 4, ['T'])]
        res.append(t)
    for op in (0x30, 0x31):                               # rotates and shifts by 0
        for sel in range(4):
            for _ in range(2):
                r = rng.randrange(8) if sel < 3 else rng.choice([0, 2, 4, 6, 1, 3, 5, 7])
                b1 = sel << 6 | r
                t = base()
                t['mn'] = ['RORC', 'ROR', 'SHR', 'SHRW'][sel] + ' by 0' if op == 0x30 else ['ROLC', 'ROL', 'SHL', 'SHLW'][sel] + ' by 0'
                t['bytes'] = [op, b1]
                res.append(t)
    for t in tests2['tests']:                              # PSWH through the sfr forms (01 xx FF)
        if t['key'][0] == 1 and len(t['bytes']) > 2 and isinstance(t['bytes'][2], int):
            u = copy.deepcopy(t)
            u['bytes'][2] = 0xff
            res.append(u)
    for _ in range(2):
        res.append(custom('CALLT TPF=1', callt_code()))
    json.dump({'pat': pat, 'tests': res}, open(f'{out}/c_res.json', 'w'))

    # ---- timing (TM0) -----------------------------------------------------------------------------------------------
    tim = []
    forms = {}
    for t in timing['tests'][1:]:
        d = itest.describe(t).split('  ')[0].strip()
        forms.setdefault(d, t)
    pick = ['00', '06 00 0C', '06 80 3C', '14 00', '28 T', '01 68 08 22', '01 98 0A', '05 08']
    for pw in (0, 1, 2, 3):
        for d in pick:
            if d in forms:
                u = copy.deepcopy(forms[d])
                u['mm'] = 0x07 | pw << 4
                tim.append(u)
    blocks = {'NOP': [0x00], 'MOV A,X': [0xd0], 'ADD A,#11H': [0xa8, 0x11], 'BR $': [0x14, 0x00], 'MOVW AX,#1234H': [0x60, 0x34, 0x12]}
    for name, kb in blocks.items():
        for n in (0, 8):
            tim.append(custom(f'IRAM {name} x{n}', call_code(0xfe00, kb, n), block=n, iram=True))
    tim.append(custom('CALL into the internal ROM (the test ROM\'s RET at 0800H)', call_code(0x0800), block=0))
    tim.append(custom('CALL external RET', TM0A + ['call    !c{i}'] + TM0B + ['br      !t{i}', 'c{i}:', 'db      56h'], block=0))
    json.dump({'pat': pat, 'tests': tim}, open(f'{out}/c_time.json', 'w'))

    # ---- bus traces -------------------------------------------------------------------------------------------------
    tr = []
    tr.append(custom('IRQ TMF0 TPF=0', irq_code(0), trace=True, psw=0x7200))
    tr.append(custom('IRQ TMF0 TPF=1', irq_code(1), trace=True, psw=0x7200))
    tr.append(custom('BRK', brk_code(0), trace=True))
    t = custom('BRKCS RB5', ['brkcs   rb5'], trace=True)
    t['fix'] = [(0xfe80 + 2 * 16 + 4, ['T'])]
    tr.append(t)
    for name, kb in blocks.items():
        tr.append(custom(f'IRAM {name} x8', call_code(0xfe00, kb, 8), trace=True))
    tr.append(custom('CALL internal ROM RET', call_code(0x0800), trace=True))
    for pw in (1, 2, 3):
        for d in ('00', '06 00 0C', '14 00', '28 T'):
            if d in forms:
                u = copy.deepcopy(forms[d])
                u['mm'] = 0x07 | pw << 4
                u['trace'] = True
                u['block'] = 8
                tr.append(u)
    seen = set()
    for t in tests2['tests']:                              # single executions of the forms that cannot be repeated
        if t['mn'] in itest.TIMING_SKIP and t['mn'] not in seen:
            seen.add(t['mn'])
            u = copy.deepcopy(t)
            u['trace'] = True
            u['block'] = 1
            u['psw'] &= ~0x20
            tr.append(u)
    tr.append(custom('CALLT TPF=1', callt_code(), trace=True))
    json.dump({'pat': pat, 'tests': tr}, open(f'{out}/c_trace.json', 'w'))
    irq = [custom('FLAG SET1 TMIC0.7', flag_code(), psw=0x7000) for _ in range(2)]
    irq += [custom('TIMER IRQ', timer_irq_code(), psw=(rng.randrange(256) & ~0x20) | 0x7200) for _ in range(3)]
    json.dump({'pat': pat, 'tests': irq}, open(f'{out}/c_irq.json', 'w'))
    tri = [custom('TIMER IRQ', timer_irq_code(), trace=True, psw=0x7200)]
    json.dump({'pat': pat, 'tests': tri}, open(f'{out}/c_irqtr.json', 'w'))
    print(f'c_res {len(res)}, c_time {len(tim)}, c_trace {len(tr)}, c_irq {len(irq)} tests')


if __name__ == '__main__':
    main()
