#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The CPU bench requests as bus-trace sets (one capture per test, marker write before the
part of interest; probe set w15).

  bench.py tests2.json outdir [set ...]     writes outdir/<set>_trace.json     (sets: see SETS)
  bench.py --list SET [SET ...]             the tests of a set with their numbers (use these in a prediction table)

Run a set with fw/itest/bench.sh <set>: pack, a dry run in the emulator, the captures, cmp_bus.py.
"""
import json
import sys

sys.path.insert(0, __file__.rsplit('/', 1)[0])
import campaign as C

MARK = C.MARK


def db(*bs):
    return f'db      {", ".join(f"0{b:02X}h" for b in bs)}'


def tr(name, body, setup=(), subs=(), **kw):
    """a trace test: setup, the marker write, body, BR !t{i}, subroutines"""
    t = C.custom(name, list(setup) + MARK + list(body) + ['br      !t{i}'] + list(subs), **kw)
    t['trace'] = True
    return t


UP_POP = {'regs_up': 0xd110}


def regs(up=None):
    r = [C.rng.randrange(256) for _ in range(16)]
    if up is not None:
        r[10], r[11] = up & 0xff, up >> 8
    return r


def q1():
    """requests 1-3: POP / POPU and PUSH / PUSHU list scans, PUSH / POP with part of their bytes in the queue"""
    out = []
    for m in (0x01, 0x02, 0x04, 0x10, 0x80, 0x05, 0x81, 0x03):
        out.append(tr(f'POP {m:02X}', [db(0x34, m)], sp=0xd110, psw=0x7000))
    for m in (0x01, 0x02, 0x08, 0x80):
        out.append(tr(f'POPU {m:02X}', [db(0x36, m)], regs=regs(0xd110), psw=0x7000))
    for m in (0x05, 0x81, 0x0a, 0x03, 0x80):
        out.append(tr(f'PUSH {m:02X}', [db(0x35, m)], psw=0x7000))
    for m in (0x82, 0x03):
        out.append(tr(f'PUSHU {m:02X}', [db(0x37, m)], regs=regs(0xd130), psw=0x7000))
    # part of the bytes in the queue: MULU fills the queue with 3 bytes; k one-byte NOPs after it leave 3 - k of them
    hl = ['movw    hl,#0d108h']
    for name, op, sp in (('PUSH 01', 0x35, 0xd130), ('POP 01', 0x34, 0xd110)):
        for k in (0, 1, 2, 3):
            out.append(tr(f'MULU, NOP x{k}, {name}', [db(0x05, 0x08)] + [db(0x00)] * k + [db(op, 0x01)], sp=sp, psw=0x7000))
        out.append(tr(f'MOV A,[HL], {name}', [db(0x5d), db(op, 0x01)], setup=hl, sp=sp, psw=0x7000))
        out.append(tr(f'MOVW AX,#, {name}', [db(0x05, 0x08), db(0x60, 0x34, 0x12), db(op, 0x01)], sp=sp, psw=0x7000))
    return out


def q1b():
    """follow-up of q1: POPU bits, and the execution time of one-byte instructions that wait in the queue (after MULU
    the queue holds 3 bytes; MOVW AX,saddrp after them shows by its data cycle when it starts)"""
    out = []
    for m in (0x04, 0x10, 0x40, 0x03, 0x0c, 0x06):
        out.append(tr(f'POPU {m:02X}', [db(0x36, m)], regs=regs(0xd110), psw=0x7000))
    for m in (0x01, 0x02, 0x08):
        out.append(tr(f'POPU {m:02X} UP=D118', [db(0x36, m)], regs=regs(0xd118), psw=0x7000))
    one = {'NOP': 0x00, 'SET1 CY': 0x41, 'SWRS': 0x43, 'MOV A,X': 0xd0, 'XCH A,X': 0xd8, 'INC X': 0xc0, 'DEC X': 0xc8,
           'INCW AX': 0x44, 'DECW AX': 0x4c, 'ADJ4': 0x04, 'MOV A,B': 0xd3, 'DI': 0x4a}
    for name, op in one.items():
        out.append(tr(f'MULU, {name}, MOVW AX,saddrp', [db(0x05, 0x08), db(op), db(0x1c, 0x40)], psw=0x7000))
    for name in ('NOP', 'INC X', 'MOV A,X'):
        out.append(tr(f'MULU, {name} x2, MOVW AX,saddrp', [db(0x05, 0x08), db(one[name]), db(one[name]), db(0x1c, 0x40), db(0x00)], psw=0x7000))
    out.append(tr('MULU, MOVW AX,saddrp', [db(0x05, 0x08), db(0x1c, 0x40)], psw=0x7000))
    return out


def q4():
    """request 4: RET / RETI when the queue is full (after POP, PUSH, MULU), 4 calls each"""
    out = []
    subs = {
        'NOP ; RET': [db(0x00), 'ret'],
        'PUSH 01 ; POP 01 ; RET': [db(0x35, 0x01, 0x34, 0x01), 'ret'],
        'POP 01 ; PUSH 01 ; RET': [db(0x34, 0x01, 0x35, 0x01), 'ret'],
        'MULU ; RET': [db(0x05, 0x08), 'ret'],
        'MULU ; NOP ; RET': [db(0x05, 0x08, 0x00), 'ret'],
        'MULU ; NOP x2 ; RET': [db(0x05, 0x08, 0x00, 0x00), 'ret'],
        'PUSH 03 ; POP 03 ; RET': [db(0x35, 0x03, 0x34, 0x03), 'ret'],
    }
    for name, sub in subs.items():
        out.append(tr(name, ['call    !r{i}'] * 4, subs=['r{i}:'] + sub, psw=0x7000))
    for name, sub in (('MULU ; RETI', [db(0x05, 0x08), 'reti']), ('NOP ; RETI', [db(0x00), 'reti']),
                      ('MULU ; NOP ; RETI', [db(0x05, 0x08, 0x00), 'reti'])):
        out.append(tr(name, [db(0x49), 'call    !r{i}'] * 4, subs=['r{i}:'] + sub, psw=0x7000))
    return out


def q13():
    """request 13: acknowledge time of a vectored interrupt and of macro service after TMF0 (TM0 with MD0 = md: an
    underflow every 6 (md + 1) states), against instruction boundaries shifted by a first instruction (pre) and
    with different instructions running (fill); the TMC0 write after a TMIC0 write"""
    out = []
    pres = {'': [], 'MULU, ': [db(0x05, 0x08)], 'MULU x2, ': [db(0x05, 0x08)] * 2, 'INCW x1, ': [db(0x44)]}
    fills = {'NOP': [db(0x00)] * 40, 'MULU': [db(0x05, 0x08)] * 10, 'ADD A,#': [db(0xa8, 0x11)] * 20}
    end = [f'mov     {C.TMIC0},#47h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h']

    def vect(name, md, pre, fill, tmic_first=True, between=()):
        setup = C.install(6, 'h{i}')
        start = ([f'mov     {C.TMIC0},#07h'] if tmic_first else []) + list(between) + [f'movw    0ff8ah,#0{md:04X}h'] * 0
        body = [f'movw    0ff8ah,#0{md:04X}h'] + start + ['mov     0ff80h,#80h'] + pre + fill + end
        t = C.custom(name, setup + MARK + body + ['br      !t{i}', 'h{i}:', 'reti'], psw=0x7200)
        t['trace'] = True
        return t
    for md in (3, 4, 5, 6, 8, 12):
        for pn in ('', 'MULU, '):
            out.append(vect(f'IRQ md={md} {pn}NOP', md, pres[pn], fills['NOP']))
    for md in (5, 8):
        for pn in ('MULU x2, ', 'INCW x1, '):
            out.append(vect(f'IRQ md={md} {pn}NOP', md, pres[pn], fills['NOP']))
        for fn in ('MULU', 'ADD A,#'):
            out.append(vect(f'IRQ md={md} {fn}', md, [], fills[fn]))
    # the TMC0 write: directly, 1 and 4 NOPs after MOV TMIC0,#07H
    out.append(vect('IRQ md=8 TMIC0, NOP x1, TMC0', 8, [], fills['NOP'], between=[db(0x00)]))
    out.append(vect('IRQ md=8 TMIC0, NOP x4, TMC0', 8, [], fills['NOP'], between=[db(0x00)] * 4))
    out.append(vect('IRQ md=8 TMIC0, MULU, TMC0', 8, [], fills['NOP'], between=[db(0x05, 0x08)]))

    def msv(name, md, pre, fill, msc=4):
        code = ['movw    0feech,#0D108h', f'mov     0feeeh,#0{msc:02X}h', 'mov     0feefh,#040h', 'mov     0ffcfh,#017h',
                'mov     0ffceh,#67h'] + MARK + [f'movw    0ff8ah,#0{md:04X}h', 'mov     0ff80h,#80h'] + pre + fill + \
               ['mov     0ffceh,#47h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h', 'br      !t{i}']
        t = C.custom(name, code, psw=0x7200)
        t['trace'] = True
        return t
    for md in (3, 5, 6, 8, 12):
        for pn in ('', 'MULU, '):
            out.append(msv(f'MS md={md} {pn}NOP', md, pres[pn], fills['NOP']))
    out.append(msv('MS md=8 MULU', 8, [], fills['MULU']))
    out.append(msv('MS md=8 ADD A,#', 8, [], fills['ADD A,#']))
    return out


def qx():
    """instructions whose bytes all wait in the queue (after MULU, which fills it with 3 bytes): when does the data
    cycle / the branch come? 2- and 3-byte forms; a NOP after them keeps the following code the same. CALLF: to the
    test ROM's RET at 0800H (fw/irom-test); the stored capture of that test (13) was taken with a RET of the measured
    chip's own ROM program"""
    out = []
    forms = {
        'MOV A,saddr': [db(0x20, 0x40)], 'MOVW AX,saddrp': [db(0x1c, 0x40)], 'MOV saddr,A': [db(0x22, 0x40)],
        'MOV saddr,#byte': [db(0x3a, 0x40, 0x12)], 'ADD saddr,#byte': [db(0x68, 0x40, 0x01)],
        'CMP saddr,#byte': [db(0x6f, 0x40, 0x01)], 'MOV A,[HL+1]': [db(0x06, 0x30, 0x01)],
        'MOV [HL+1],A': [db(0x06, 0xb0, 0x01)], 'MOV A,[HL]': [db(0x5d)], 'MOV [HL],A': [db(0x55)],
        'BR $+2': [db(0x14, 0x00)], 'BR !addr16': ['br      !x{i}', 'x{i}:'], 'CALL !addr16': ['call    !r{i}'],
        'CALLF': [db(0x90, 0x00)], 'MOVW AX,#word ; MOVW AX,saddrp': [db(0x60, 0x34, 0x12), db(0x1c, 0x40)],
        'SEL RB7 ; MOVW AX,saddrp': [db(0x05, 0xaf), db(0x1c, 0x40)], 'PUSH PSW': [db(0x49), db(0x48)],
        'MOV A,#byte ; MOVW AX,saddrp': [db(0xb9, 0x12), db(0x1c, 0x40)],
        'INC saddr': [db(0x26, 0x40)], 'BT saddr.0,$+3': [db(0x70, 0x40, 0x00)], 'SET1 saddr.0': [db(0xb0, 0x40)],
        'MOV1 CY,saddr.0': [db(0x08, 0x00, 0x40)], 'XCH A,saddr': [db(0x21, 0x40)],
    }
    hl = ['movw    hl,#0d108h']
    for name, code in forms.items():
        out.append(tr(f'MULU ; {name}', [db(0x05, 0x08)] + code + [db(0x00)] * 3, setup=hl, subs=['r{i}:    ret'], psw=0x7000))
    return out


def iram(name, code, target=0xfe00, pad=0, hl=None, pre=(), setup=(), subs=(), psw=0x7000, post=(), at=0xfe00, **kw):
    """code bytes copied to FE00 (at: another address; after pad NOP bytes) with a RET behind, called at target; hl:
    HL for the code (the copy leaves it behind the block's source); pre: instructions between the copy and the
    call; post: behind the call; setup: before the marker; subs: code behind the block's source"""
    blk = [0x00] * pad + list(code) + [0x56]
    body = ['movw    hl,#c{i}', f'movw    de,#0{at:04X}h', f'mov     c,#{len(blk)}', 'movbk   [de+],[hl+]'] + \
           ([f'movw    hl,#0{hl:04X}h'] if hl is not None else []) + list(pre) + [f'call    !0{target:04X}h'] + list(post)
    t = C.custom(name, list(setup) + MARK + body + ['br      !t{i}', 'c{i}:'] + [db(*blk[k:k + 8]) for k in range(0, len(blk), 8)] + list(subs), psw=psw, **kw)
    t['trace'] = True
    return t


def q6():
    """request 6: code in internal RAM"""
    NOP, ADD, MOVW, INC, MULU = [0x00], [0xa8, 0x11], [0x60, 0x34, 0x12], [0xc0], [0x05, 0x08]
    out = [
        iram('IRAM NOP x12', NOP * 12),
        iram('IRAM (ADD A,# ; NOP) x5', (ADD + NOP) * 5),
        iram('IRAM (ADD A,# ; NOP x2) x4', (ADD + NOP * 2) * 4),
        iram('IRAM (ADD A,# ; NOP x3) x3', (ADD + NOP * 3) * 3),
        iram('IRAM ADD A,# x6 odd', ADD * 6, target=0xfe01, pad=1),
        iram('IRAM NOP x9 odd', NOP * 9, target=0xfe01, pad=1),
        iram('IRAM MOVW AX,# x5 odd', MOVW * 5, target=0xfe01, pad=1),
        iram('IRAM MOV A,saddr x6', [0x20, 0x40] * 6),
        iram('IRAM MOV saddr,A x6', [0x22, 0x40] * 6),
        iram('IRAM MOV A,!addr16 x4', [0x09, 0xf0, 0x08, 0xd1] * 4),
        iram('IRAM MOV A,[HL] x6', [0x5d] * 6),
        iram('IRAM (INC X ; ADD A,#) x4', (INC + ADD) * 4),
        iram('IRAM (MOVW AX,# ; NOP) x4', (MOVW + NOP) * 4),
        iram('IRAM INC X x10', INC * 10),
        iram('IRAM BR $+2 x6 even', [0x14, 0x00] * 6),
        iram('IRAM BR $+2 x6 odd', [0x14, 0x00] * 6, target=0xfe01, pad=1),
        iram('IRAM (NOP ; BR $+2) x4', [0x00, 0x14, 0x00] * 4),
        iram('IRAM MULU x4', MULU * 4),
        iram('IRAM (MULU ; NOP) x3', (MULU + NOP) * 3),
        iram('IRAM SEL RB7 x6', [0x05, 0xaf] * 6),
        iram('IRAM MOV A,#byte x6', [0xb9, 0x12] * 6),
        iram('IRAM DI x6', [0x4a] * 6),
        iram('IRAM PUSH 01 ; POP 01', [0x35, 0x01, 0x34, 0x01] * 2),
        iram('IRAM BR !addr16 x3', [0x2c, 0x03, 0xfe, 0x2c, 0x06, 0xfe, 0x2c, 0x09, 0xfe]),
    ]
    for t in out:
        t['regs'] = regs()
        t['regs'][14], t['regs'][15] = 0x08, 0xd1      # HL = D108 for MOV A,[HL] (bank 7)
    return out


def q6b():
    """item 1 of the overnight session: code in internal RAM, the cases that separate the burst rules: every class with
    0 / 1 (2, 3) NOPs before it (the burst boundary inside the instruction at each place), data cycles to internal RAM,
    an SFR and external memory, conditional branches taken and not taken, calls inside internal RAM and into the
    internal ROM (the test ROM's RET at 0800H; the stored captures of these tests, 38 and 42, were taken with a RET of
    the measured chip's own ROM program: fw/irom-test/README.md)"""
    N = [0x00]
    out = []

    def add(name, code, reps, ks=(0, 1), tail=(), hl=None):
        for k in ks:
            out.append(iram(f'IRAM NOP x{k} ; {name} x{reps}', N * k + list(code) * reps + list(tail), hl=hl))
    add('MOV A,saddr', [0x20, 0x40], 4, ks=(1,))
    add('MOV saddr,A', [0x22, 0x40], 4, ks=(1,))
    add('MOV saddr,#byte', [0x3a, 0x40, 0x12], 3, ks=(0, 1, 2))
    add('ADD saddr,#byte', [0x68, 0x40, 0x01], 3)
    add('INC saddr', [0x26, 0x40], 4)
    add('MOVW AX,saddrp', [0x1c, 0x40], 4)
    add('SET1 saddr.0', [0xb0, 0x40], 4)
    add('XCH A,saddr', [0x21, 0x40], 4)
    add('MOV A,!addr16', [0x09, 0xf0, 0x08, 0xd1], 3, ks=(1, 2, 3))
    add('MOV !addr16,A', [0x09, 0xf1, 0x09, 0xd1], 3, ks=(0, 1, 2))
    add('MOVW AX,#word', [0x60, 0x34, 0x12], 4, ks=(0,))
    add('ADDW AX,#word', [0x2d, 0x34, 0x12], 4, ks=(0, 1, 2))
    add('SEL RB7', [0x05, 0xaf], 4, ks=(1,))
    add('MOV A,[HL]', [0x5d], 5, ks=(0, 1), hl=0xd108)
    add('MOV [HL],A', [0x55], 5, hl=0xd108)
    add('MOV A,[HL+1]', [0x06, 0x30, 0x01], 3, ks=(0, 1, 2), hl=0xd108)
    add('MOV A,P0', [0x10, 0x00], 4)
    for k in (0, 1):
        out.append(iram(f'IRAM NOP x{k} ; SET1 CY ; BC $+2 x4 (taken)', N * k + [0x41] + [0x83, 0x00] * 4))
        out.append(iram(f'IRAM NOP x{k} ; SET1 CY ; BNC $+2 x4 (not taken)', N * k + [0x41] + [0x82, 0x00] * 4))
        out.append(iram(f'IRAM NOP x{k} ; BR !addr16 x3', N * k + [0x2c, 3 + k, 0xfe, 0x2c, 6 + k, 0xfe, 0x2c, 9 + k, 0xfe]))
        out.append(iram(f'IRAM NOP x{k} ; CALLF !0800H x3', N * k + [0x90, 0x00] * 3))   # the test ROM's RET (fw/irom-test)
    # calls inside internal RAM: CALL to a RET at FE10 (even) and FE11 (odd)
    out.append(iram('IRAM CALL !FE10 x2 ; CALL !FE11', [0x28, 0x10, 0xfe, 0x28, 0x10, 0xfe, 0x28, 0x11, 0xfe, 0x56] + N * 6 + [0x56, 0x56]))
    out.append(iram('IRAM NOP ; CALL !FE10 x2 ; CALL !FE11', N + [0x28, 0x10, 0xfe, 0x28, 0x10, 0xfe, 0x28, 0x11, 0xfe, 0x56] + N * 5 + [0x56, 0x56]))
    out.append(iram('IRAM MOV A,#byte ; NOP ; MOVW AX,#word ; MOV A,saddr ; ADD A,#byte ; MULU ; NOP',
                    [0xb9, 0x12, 0x00, 0x60, 0x34, 0x12, 0x20, 0x40, 0xa8, 0x11, 0x05, 0x08, 0x00]))
    for t in out:
        t['regs'] = regs()
    return out


def q6c():
    """item 1, second round: the classes q6b left open (page prefixes with 2, 3, 4 and 5 bytes, register,register forms,
    bit tests, DBNZ, shifts, strings, stack lists and PSW, word forms, data in internal RAM through a pointer and a
    16-bit address), a vectored interrupt and a macro-service transfer while code runs in internal RAM"""
    N = [0x00]
    out = []

    def add(name, code, reps, ks=(0, 1), **kw):
        for k in ks:
            out.append(iram(f'IRAM NOP x{k} ; {name} x{reps}', N * k + list(code) * reps, **kw))
    de = ['movw    de,#0d400h']
    add('MOV A,[DE+] (16 00)', [0x16, 0x00], 4, pre=de)
    add('ADD A,[DE+] (16 08)', [0x16, 0x08], 4, pre=de)
    add('MOV A,[HL+word] (0A 30)', [0x0a, 0x30, 0x01, 0x00], 3, ks=(0, 1, 2, 3), hl=0xd108)
    add('MOV [HL+word],A (0A B0)', [0x0a, 0xb0, 0x01, 0x00], 3, ks=(0, 1), hl=0xd108)
    add('MOV [HL+1],A (06 B0)', [0x06, 0xb0, 0x01], 3, ks=(0, 1, 2), hl=0xd108)
    add('MOV X,A (24 08?) register,register', [0x24, 0x10], 4)
    add('ADD A,X (88 10) register,register', [0x88, 0x10], 4)
    add('ADD A,saddr (98 40)', [0x98, 0x40], 4)
    add('ADD saddr,saddr (78 41 40)', [0x78, 0x41, 0x40], 3, ks=(0, 1, 2))
    add('MOV saddr,saddr (38 41 40)', [0x38, 0x41, 0x40], 3, ks=(0, 1, 2))
    add('MOVW saddrp,#word (0C 40)', [0x0c, 0x40, 0x34, 0x12], 3, ks=(0, 1, 2, 3))
    add('MOVW saddrp,AX (1A 40)', [0x1a, 0x40], 4)
    add('CMP A,#byte (AF)', [0xaf, 0x11], 4, ks=(1,))
    add('MOV1 CY,saddr.0 (08 00 40)', [0x08, 0x00, 0x40], 3, ks=(0, 1, 2))
    add('CLR1 saddr.0 (A0 40)', [0xa0, 0x40], 4)
    add('XOR A,PSWL via sfr (01 9D FE)', [0x01, 0x9d, 0xfe], 3, ks=(0, 1, 2))
    add('SHR A,3 (30 xx)', [0x30, 0x99], 4)
    add('SHR A,1 (30 xx)', [0x30, 0x89], 4)
    add('INCW AX (44)', [0x44], 6, ks=(0,))
    add('PUSH PSW ; POP PSW', [0x49, 0x48], 3)
    add('PUSH 81 ; POP 81', [0x35, 0x81, 0x34, 0x81], 2)
    add('POP 01 ; PUSH 01', [0x34, 0x01, 0x35, 0x01], 2, ks=(1,))
    # bit tests: saddr FE40 bit 0 is set by the block itself
    for k in (0, 1, 2):
        out.append(iram(f'IRAM NOP x{k} ; BT saddr.0 taken x3', N * k + [0xb0, 0x40] + [0x70, 0x40, 0x00] * 3))
        out.append(iram(f'IRAM NOP x{k} ; BT saddr.0 not taken x3', N * k + [0xa0, 0x40] + [0x70, 0x40, 0x00] * 3))
    for k in (0, 1):
        out.append(iram(f'IRAM NOP x{k} ; DBNZ C,$-0 loop of 3', N * k + [0xba, 0x03, 0x32, 0xfe, 0x00]))   # MOV C,#3 ; DBNZ C,$ ; NOP
        out.append(iram(f'IRAM NOP x{k} ; MOVBK C=3', N * k + [0xba, 0x03, 0x15, 0x20, 0x00], pre=['movw    de,#0d400h', 'movw    hl,#0d500h']))
        out.append(iram(f'IRAM NOP x{k} ; MOVM C=3', N * k + [0xba, 0x03, 0x15, 0x00, 0x00], pre=de))
        out.append(iram(f'IRAM NOP x{k} ; MOV A,!FE40 x3 (16-bit address into internal RAM)', N * k + [0x09, 0xf0, 0x40, 0xfe] * 3))
        out.append(iram(f'IRAM NOP x{k} ; MOV A,[HL] x4, HL = FE40', N * k + [0x5d] * 4, hl=0xfe40))
        out.append(iram(f'IRAM NOP x{k} ; MOV [HL],A x4, HL = FE40', N * k + [0x55] * 4, hl=0xfe40))
        out.append(iram(f'IRAM NOP x{k} ; PUSH PSW ; CALL !FE10 (RETI)', N * k + [0x49, 0x28, 0x10, 0xfe, 0x49, 0x28, 0x10, 0xfe, 0x56] + N * (7 - k) + [0x57]))
    # interrupts while code runs in internal RAM: TM0 with MD0 = md, the handler (RETI) in external memory
    for md in (5, 8):
        for fill, code in (('NOP', N * 40), ('ADD A,#', [0xa8, 0x11] * 20), ('MULU', [0x05, 0x08] * 10)):
            out.append(iram(f'IRAM IRQ md={md} {fill}', code, setup=C.install(6, 'h{i}'),
                            pre=[f'movw    0ff8ah,#0{md:04X}h', f'mov     {C.TMIC0},#07h', 'mov     0ff80h,#80h'],
                            subs=['h{i}:', f'mov     {C.TMIC0},#47h', 'reti'], psw=0x7200))
    # macro service (TMF0, SFR P0 -> D108.., MSC = 4) while code runs in internal RAM
    for md in (5, 8):
        for fill, code in (('NOP', N * 40), ('ADD A,#', [0xa8, 0x11] * 20)):
            out.append(iram(f'IRAM MS md={md} {fill}', code,
                            setup=['movw    0feech,#0D108h', 'mov     0feeeh,#04h', 'mov     0feefh,#040h', 'mov     0ffcfh,#017h'],
                            pre=[f'movw    0ff8ah,#0{md:04X}h', 'mov     0ffceh,#67h', 'mov     0ff80h,#80h'], psw=0x7200))
    for t in out:
        t['regs'] = regs()
    return out


def q13b():
    """item 2 of the overnight session: macro-service acceptance. Requests raised by software at a known state (a write
    of the request flag) at every priority, by TM0 at priorities 0 / 3 / 5, two sources at once, a request raised during
    a transfer with the timer stopped right after it (is it lost?), vectored requests at priority 0 and 7 for
    comparison, macro service at wait states. Channel 7 (FEEC): MSP = D108, SFRP = FF40 (MM); channel 6 (FEE8) for the
    second source CRIC00 (FFC0 / FFC1): MSP = D120."""
    out = []
    N, MULU = [db(0x00)], [db(0x05, 0x08)]
    ch7 = lambda msc: ['movw    0feech,#0D108h', f'mov     0feeeh,#0{msc:02X}h', 'mov     0feefh,#040h', 'mov     0ffcfh,#017h']
    ch6 = lambda msc: ['movw    0fee8h,#0D120h', f'mov     0feeah,#0{msc:02X}h', 'mov     0feebh,#040h', 'mov     0ffc1h,#016h']
    end = ['mov     0ffceh,#47h', 'mov     0ffc0h,#47h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h']
    fills = {'NOP': N * 40, 'MULU, NOP': MULU + N * 40, 'MULU': MULU * 10, 'ADD A,#': [db(0xa8, 0x11)] * 20}

    def t(name, setup, body, subs=()):
        x = C.custom(name, list(setup) + MARK + list(body) + end + ['br      !t{i}'] + list(subs), psw=0x7200)
        x['trace'] = True
        return x
    stop = ['mov     0ff80h,#00h', 'mov     0ffceh,#47h']
    # A: the request flag written by software (IF = 1, MK = 1, ISM = 1) at priority pr
    for pr in (0, 1, 2, 3, 5, 7):
        for fn in ('NOP', 'MULU, NOP', 'ADD A,#'):
            out.append(t(f'MS sw request pr={pr} {fn}', stop + ch7(2), [f'mov     0ffceh,#0{0xe0 + pr:02X}h'] + fills[fn]))
    for pr in (0, 3, 7):
        out.append(t(f'MS sw request pr={pr} MULU', stop + ch7(2), [f'mov     0ffceh,#0{0xe0 + pr:02X}h'] + fills['MULU']))
        out.append(t(f'MS SET1 TMIC0.7 pr={pr} NOP', stop + ch7(2) + [f'mov     0ffceh,#0{0x60 + pr:02X}h'], ['set1    0ffceh.7'] + fills['NOP']))
    # B: TM0 requests at other priorities
    for pr in (0, 3, 5):
        for md in (5, 8):
            out.append(t(f'MS TM0 md={md} pr={pr} NOP', stop + ch7(4) + [f'mov     0ffceh,#0{0x60 + pr:02X}h'],
                         [f'movw    0ff8ah,#0{md:04X}h', 'mov     0ff80h,#80h'] + fills['NOP']))
    # C: vectored requests by software and by TM0 at priority 0 and 7
    for pr in (0, 7):
        for fn in ('NOP', 'MULU, NOP'):
            out.append(t(f'IRQ sw request pr={pr} {fn}', stop + C.install(6, 'h{i}'), [f'mov     0ffceh,#0{0x80 + pr:02X}h'] + fills[fn], subs=['h{i}:', 'reti']))
    out.append(t('IRQ TM0 md=8 pr=0 NOP', stop + C.install(6, 'h{i}') + ['mov     0ffceh,#00h'],
                 ['movw    0ff8ah,#0008h', 'mov     0ff80h,#80h'] + fills['NOP'], subs=['h{i}:', 'mov     0ffceh,#40h', 'reti']))
    # D: two macro-service sources, both raised by software (the second write is to TMIC0)
    for p1, p2 in ((0, 7), (7, 0), (3, 3), (5, 2)):
        out.append(t(f'MS two sources CRIC00 pr={p1}, TMIC0 pr={p2}', stop + ch7(2) + ch6(2),
                     [f'mov     0ffc0h,#0{0xe0 + p1:02X}h', f'mov     0ffceh,#0{0xe0 + p2:02X}h'] + fills['NOP']))
    # E: a request raised during a transfer (md = 4: the second underflow falls into the first transfer), the timer stopped
    # after k NOPs; the request flag is read at the end (FFCE -> D1F0). md = 5 for comparison (second underflow after it)
    for md in (4, 5):
        for k in range(6, 15):
            out.append(t(f'MS md={md}, stop after {k} NOPs', stop + ch7(4) + ['mov     0ffceh,#67h'],
                         [f'movw    0ff8ah,#0{md:04X}h', 'mov     0ff80h,#80h'] + N * k + ['mov     0ff80h,#00h'] + N * 30 +
                         ['mov     a,0ffceh', 'mov     !0d1f0h,a']))
    # F: wait states
    for mm in (0x17, 0x27):
        out.append(t(f'm={mm >> 4 & 3} MS TM0 md=8 NOP', stop + ch7(4) + ['mov     0ffceh,#67h'],
                     [f'mov     0ff40h,#0{mm:02X}h', 'movw    0ff8ah,#0008h', 'mov     0ff80h,#80h'] + fills['NOP'] + ['mov     0ff40h,#07h']))
    return out


def q13c():
    """item 2: when is a macro-service request found? The request flag is written by software at priority pr; a shift
    by c (4 + 3c states) follows, then NOPs. The transfer starts at the end of the shift when the request has been
    found in time, else at a later instruction end: the smallest c that still gets the transfer gives the time per
    priority. With a NOP before the shift the grid moves by 4 states."""
    out = []
    ch7 = ['movw    0feech,#0D108h', 'mov     0feeeh,#02h', 'mov     0feefh,#040h', 'mov     0ffcfh,#017h']
    stop = ['mov     0ff80h,#00h', 'mov     0ffceh,#47h']
    end = ['mov     0ffceh,#47h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h']
    for pr in range(8):
        for pre in (0, 1):
            for c in range(1, 8):
                body = [f'mov     0ffceh,#0{0xe0 + pr:02X}h'] + [db(0x00)] * pre + [db(0x30, 0x81 + 8 * c)] + [db(0x00)] * 24
                x = C.custom(f'MS pr={pr}, NOP x{pre}, SHR A,{c}', stop + ch7 + MARK + body + end + ['br      !t{i}'], psw=0x7200)
                x['trace'] = True
                out.append(x)
    return out


def q16():
    """item 4 of the overnight session, single cases: the strings at m = 0 ... 3 (XCHM at m = 2 had its read before a
    fetch), MOVW SP,#word after instructions that leave the queue fuller (after reset the chip wrote SP before the
    next fetch), MOVW sfrp / MOV !addr16 after a full queue."""
    out = []
    for m in range(4):
        mm = 0x07 | m << 4
        w = lambda body: ([f'mov     0ff40h,#0{mm:02X}h'] if m else []) + body + (['mov     0ff40h,#07h'] if m else [])
        for name, op, setup in (('XCHM', 0x01, ['movw    de,#0d400h']), ('XCHBK', 0x21, ['movw    de,#0d400h', 'movw    hl,#0d500h']),
                                ('MOVBK', 0x20, ['movw    de,#0d400h', 'movw    hl,#0d500h']), ('MOVM', 0x00, ['movw    de,#0d400h'])):
            out.append(tr(f'm={m} {name} C=3', w(['mov     c,#3', db(0x15, op), db(0x00), db(0x00)]), setup=setup, psw=0x7000))
        out.append(tr(f'm={m} MULU ; {"XCHM"} C=3', w(['mov     c,#3', db(0x05, 0x08), db(0x15, 0x01), db(0x00), db(0x00)]),
                      setup=['movw    de,#0d400h'], psw=0x7000))
    sp = ['movw    sp,#0d130h', db(0x00), db(0x00), db(0x00)]
    for name, pre in (('DI ; MOV RFM,#0', [db(0x4a), 'mov     0ff41h,#00h']), ('NOP', [db(0x00)]), ('DI', [db(0x4a)]), ('DI x2', [db(0x4a)] * 2),
                      ('MULU', [db(0x05, 0x08)]), ('MOV RFM,#0', ['mov     0ff41h,#00h']), ('DI x3', [db(0x4a)] * 3)):
        out.append(tr(f'{name} ; MOVW SP,#word', pre + sp, psw=0x7000, sp=0xd130))
    for name, pre in (('MULU', [db(0x05, 0x08)]), ('DI x3', [db(0x4a)] * 3), ('PUSH 01 ; POP 01', [db(0x35, 0x01, 0x34, 0x01)])):
        out.append(tr(f'{name} ; MOVW MD0,#word', pre + ['movw    0ff8ah,#0ffffh', db(0x00), db(0x00)], psw=0x7000))
        out.append(tr(f'{name} ; MOV !addr16,A', pre + ['mov     !0d109h,a', db(0x00), db(0x00)], psw=0x7000))
        out.append(tr(f'{name} ; MOVW saddrp,#word', pre + [db(0x0c, 0x40, 0x34, 0x12), db(0x00), db(0x00)], psw=0x7000))
    return out


def q11():
    """request 11: compare strings ending on their condition after k elements or on the count; MOVW AX,saddrp behind
    them shows the end. D400 / D500 hold 00 01 02 03 .. (written first); A or the second block decide the exit."""
    out = []
    fill = ['movw    hl,#0d400h', 'mov     a,#0'] + ['mov     [hl+],a', 'inc     a'] * 6 + \
           ['movw    hl,#0d500h', 'mov     a,#0'] + ['mov     [hl+],a', 'inc     a'] * 6
    tail = [db(0x1c, 0x40), db(0x00)]
    ops = {'CMPME': 0x04, 'CMPMNE': 0x05, 'CMPBKE': 0x24, 'CMPBKNE': 0x25}
    for name, op in ops.items():
        for k in (1, 2, 3, 4):
            # CMPME: repeat while equal -> ends when [DE] != A; CMPMNE: repeat while not equal -> ends when equal
            if name == 'CMPME':        # memory D400.. = 0,1,2..: equal only at the first -> exit after 2nd; use a block of equal bytes
                pre = ['movw    de,#0d480h', f'mov     a,#0'] ; setup2 = [f'movw    hl,#0d480h', 'mov     a,#0'] + ['mov     [hl+],a'] * (k - 1) + ['mov     a,#1', 'mov     [hl+],a', 'mov     a,#0']
            elif name == 'CMPMNE':     # ends at the first byte equal to A: D400+k-1 = k-1
                pre = ['movw    de,#0d400h', f'mov     a,#{k - 1}']; setup2 = []
            elif name == 'CMPBKE':     # blocks equal for k-1 bytes: D400 against D500 with byte k-1 changed
                pre = ['movw    de,#0d400h', 'movw    hl,#0d500h']; setup2 = [f'mov     a,#0ffh', f'mov     !0{0xd500 + k - 1:04X}h,a']
            else:                      # CMPBKNE: blocks differ until byte k-1: D400 against D501.. (shifted) with one equal byte
                pre = ['movw    de,#0d400h', 'movw    hl,#0d501h']; setup2 = [f'mov     a,#{k - 1}', f'mov     !0{0xd501 + k - 1:04X}h,a']
            out.append(tr(f'{name} cond after {k}', ['mov     c,#8', db(0x15, op)] + tail, setup=fill + setup2 + pre, psw=0x7000))
        for k in (1, 2, 3):
            if name == 'CMPME':
                pre = ['movw    de,#0d480h', 'mov     a,#0']; setup2 = ['movw    hl,#0d480h', 'mov     a,#0'] + ['mov     [hl+],a'] * 4
            elif name == 'CMPMNE':
                pre = ['movw    de,#0d400h', 'mov     a,#0eeh']; setup2 = []
            elif name == 'CMPBKE':
                pre = ['movw    de,#0d400h', 'movw    hl,#0d500h']; setup2 = []
            else:
                pre = ['movw    de,#0d400h', 'movw    hl,#0d501h']; setup2 = []
            out.append(tr(f'{name} count {k}', [f'mov     c,#{k}', db(0x15, op)] + tail, setup=fill + setup2 + pre, psw=0x7000))
    return out


def q12():
    """request 12: a branch target fetch right after an internal cycle"""
    out = []
    pre = {'SET1 P0.0': 'set1    0ff00h.0', 'SET1 CCW.1': 'set1    0ff4eh.1', 'SET1 TMIC0.6': 'set1    0ffceh.6', 'CLR1 CCW.1': 'clr1    0ff4eh.1',
           'MOV saddr,#byte': 'mov     0fe40h,#12h', 'MOV A,saddr': 'mov     a,0fe40h', 'MOV P0,#byte': None, 'INC saddr': db(0x26, 0x40)}
    br = {'BR $+2': [db(0x14, 0x00)], 'BR !addr16': ['br      !x{i}', 'x{i}:'], 'CALL !addr16': ['call    !r{i}']}
    for pn, pc in pre.items():
        if pc is None:
            continue
        for bn, bc in br.items():
            out.append(tr(f'{pn} ; {bn}', [pc] + bc + [db(0x00)] * 2, subs=['r{i}:    ret'], psw=0x7000))
    out.append(tr('SET1 CCW.1 ; CALLT [40H]', ['set1    0ff4eh.1', 'callt   [40h]', 'clr1    0ff4eh.1'], psw=0x7000))
    out.append(tr('SET1 CCW.1 ; NOP ; CALLT [40H]', ['set1    0ff4eh.1', db(0x00), 'callt   [40h]', 'clr1    0ff4eh.1'], psw=0x7000))
    return out


def q7b():
    """request 7 (check): DI runs of 6-9 with NOPs behind, data cycles while the queue is full of DI, other instructions
    inside a run"""
    DI, NOP = db(0x4a), db(0x00)
    out = [tr(f'DI x{n}, NOP x8', [DI] * n + [NOP] * 8, psw=0x7000) for n in (6, 7, 8, 9, 12)]
    out.append(tr('DI x12, MOV A,!addr16, MOV !addr16,A, MOV A,saddr', [DI] * 12 + ['mov     a,!0d108h', 'mov     !0d109h,a', 'mov     a,0fe40h'] + [NOP] * 4, psw=0x7000))
    out.append(tr('DI x4, MOV A,X, DI x8', [DI] * 4 + [db(0xd0)] + [DI] * 8 + [NOP] * 4, psw=0x7000))
    out.append(tr('DI x7, SET1 CY, DI x7', [DI] * 7 + [db(0x41)] + [DI] * 7 + [NOP] * 4, psw=0x7000))
    out.append(tr('DI x12, PUSH 01, POP 01', [DI] * 12 + [db(0x35, 0x01, 0x34, 0x01)] + [NOP] * 4, psw=0x7000))
    out.append(tr('DI x12, MULU', [DI] * 12 + [db(0x05, 0x08)] + [NOP] * 4, psw=0x7000))
    return out


def q9():
    """request 9: TM0 with fCLK/128, TM1, UDC1: two reads k NOPs apart (the values go to FE4C / FE4E and are on the bus
    when the harness copies the result block)"""
    out = []
    rd = lambda a, dst: ['sel     rb6', f'movw    ax,0{a:04X}h', f'movw    0{dst:04X}h,ax', 'sel     rb7']
    for k in range(0, 34, 3):
        body = ['movw    0ff8ah,#0ffffh', 'mov     0ff80h,#0c0h'] + rd(0xff88, 0xfe4c) + [db(0x00)] * k + rd(0xff88, 0xfe4e) + ['mov     0ff80h,#80h']
        out.append(tr(f'TM0 /128, {k} NOPs', body, psw=0x7000))
    for k in (0, 5, 10, 15):
        body = ['movw    0ff8eh,#0ffffh', 'mov     0ff82h,#80h'] + rd(0xff8c, 0xfe4c) + [db(0x00)] * k + rd(0xff8c, 0xfe4e) + ['mov     0ff82h,#00h']
        out.append(tr(f'TM1, {k} NOPs', body, psw=0x7000))
    for k in (0, 1, 2, 3, 6):
        body = ['mov     0ff7ah,#80h'] + rd(0xff1e, 0xfe4c) + [db(0x00)] * k + rd(0xff1e, 0xfe4e) + ['mov     0ff7ah,#00h']
        out.append(tr(f'UDC1, {k} NOPs', body, psw=0x7000))
    return out


def q10():
    """request 10: wait states (MM = 17H / 27H) with stack lists, strings, an interrupt entry and a macro-service transfer"""
    out = []
    for mm in (0x17, 0x27):
        w = lambda body: [f'mov     0ff40h,#0{mm:02X}h'] + body + ['mov     0ff40h,#07h']
        m = mm >> 4 & 3
        out.append(tr(f'm={m} PUSH 03 ; POP 03 x2', w([db(0x35, 0x03, 0x34, 0x03)] * 2), psw=0x7000))
        out.append(tr(f'm={m} MOVBK C=4', w(['mov     c,#4', db(0x15, 0x20)]), setup=['movw    de,#0d400h', 'movw    hl,#0d500h'], psw=0x7000))
        out.append(tr(f'm={m} XCHM C=3', w(['mov     c,#3', db(0x15, 0x01)]), setup=['movw    de,#0d400h'], psw=0x7000))
        out.append(tr(f'm={m} PUSH PSW ; CALL ; RETI', w([db(0x49), 'call    !r{i}']), subs=['r{i}:    reti'], psw=0x7000))
        out.append(tr(f'm={m} MOV [HL+],A x3 ; MOV A,[HL]', w([db(0x51)] * 3 + [db(0x5d)]), setup=['movw    hl,#0d108h'], psw=0x7000))
        t = C.custom(f'm={m} IRQ md=8', C.install(6, 'h{i}') + MARK + w(['movw    0ff8ah,#0008h', f'mov     {C.TMIC0},#07h', db(0x00), 'mov     0ff80h,#80h'] +
                     [db(0x00)] * 30 + [f'mov     {C.TMIC0},#47h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h']) + ['br      !t{i}', 'h{i}:', 'reti'], psw=0x7200)
        t['trace'] = True
        out.append(t)
    return out


def q17():
    """the machine's open findings: 4-byte forms (!addr16, [HL+word], word[A]) back to back and with their bytes waiting
    in the queue; ALU / CMP / XCH with a memory destination through [HL], [HL+byte], [HL+word] (external code and
    code in internal RAM)"""
    forms = {
        'MOV A,!addr16': [0x09, 0xf0, 0x08, 0xd1], 'MOV !addr16,A': [0x09, 0xf1, 0x09, 0xd1],
        'MOV A,[HL+word]': [0x0a, 0x20, 0x01, 0x00], 'MOV [HL+word],A': [0x0a, 0xa0, 0x01, 0x00],
        'ADD A,[HL+word]': [0x0a, 0x28, 0x01, 0x00], 'ADD [HL+word],A': [0x0a, 0xa8, 0x01, 0x00],
        'CMP [HL+word],A': [0x0a, 0xaf, 0x01, 0x00], 'XCH A,[HL+word]': [0x0a, 0x24, 0x01, 0x00],
        'MOV A,word[A]': [0x0a, 0x10, 0x00, 0xd1],
        'MOV A,[HL+byte]': [0x06, 0x20, 0x01], 'MOV [HL+byte],A': [0x06, 0xa0, 0x01],
        'ADD A,[HL+byte]': [0x06, 0x28, 0x01], 'ADD [HL+byte],A': [0x06, 0xa8, 0x01],
        'CMP [HL+byte],A': [0x06, 0xaf, 0x01], 'XCH A,[HL+byte]': [0x06, 0x24, 0x01],
        'MOV A,[HL] (16)': [0x16, 0x50], 'MOV [HL],A (16)': [0x16, 0xd0], 'ADD A,[HL] (16)': [0x16, 0x58],
        'ADD [HL],A (16)': [0x16, 0xd8], 'CMP [HL],A (16)': [0x16, 0xdf], 'XCH A,[HL] (16)': [0x16, 0x54],
        'CMP A,[HL] (16)': [0x16, 0x5f],
    }
    hl = ['movw    hl,#0d108h']
    out = []
    for name, code in forms.items():
        out.append(tr(f'{name} x4', [db(*code)] * 4 + [db(0x00)] * 4, setup=hl, psw=0x7000))
        out.append(tr(f'MULU ; {name}', [db(0x05, 0x08), db(*code)] + [db(0x00)] * 4, setup=hl, psw=0x7000))
    for name in ('ADD [HL],A (16)', 'CMP [HL],A (16)', 'XCH A,[HL] (16)', 'CMP A,[HL] (16)', 'ADD [HL+byte],A',
                 'ADD [HL+word],A', 'ADD A,[HL+word]'):
        for k in (0, 1):
            out.append(iram(f'IRAM NOP x{k} ; {name} x3', [0x00] * k + forms[name] * 3, hl=0xd108))
    return out


def q18_forms():
    """{name: code bytes} of one safe encoding per row signature of the machine (hdl/upd78312/machine/m1.py) that can
    run from internal RAM with HL = D108H, A = 4, VP = 0010H, FE40H = D108H, FE42H = 0001H and all flags 0. Left
    out (named in SKIPPED): sfr operands, calls and returns, 3-byte BR, stack lists, strings, SEL, DI / EI, SP forms,
    MULU and the shifts (measured in q6 ... q17 or needing their own set-up)."""
    import os
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'hdl', 'upd78312', 'machine'))
    import m1
    tab, pages = m1.table()
    enc = {}
    for (b0, b1), (n, sig, ops) in sorted(tab.items()):
        if (n, sig) in m1.ROWS:
            enc.setdefault((n, sig), []).append((b0, b1, ops))
    taken = {'BNC', 'BNZ', 'BNV', 'BP', 'BNL', 'BNE', 'BPO', 'DBNZ'}
    forms, skipped = {}, []
    for (n, sig), cands in sorted(enc.items()):
        mn = sig.split()[0]
        if ('sfr' in sig and n != 2) or 'SP' in sig or 'LIST' in sig or mn in ('CALL', 'CALLF', 'RET', 'RETI', 'SEL', 'DI', 'EI',
                'MULU', 'SWRS') or mn in m1.STRINGS or mn.startswith('CMPM') or mn.startswith('CMPBK') or \
                (mn == 'BR' and n == 3) or sig in ('BR R16', 'MOV R8,sfr', 'MOV sfr,R8', 'MOVW R16,sfr', 'MOVW sfr,R16'):
            skipped.append(f'{n} {sig}')
            continue

        def good(c):                                    # prefer HL as the base, A / AX as the register, bit 0, PSWL
            o = ' '.join(c[2])
            return (('IND' not in o) or ':7:' in o or 'X16:4:0:7' in o or 'X8:N' in o, 'FFFF' not in o,
                    'R8:1r' in o or 'R16:0r' in o or 'R8' not in o, '.0' in o or 'BIT' not in o)
        b0, b1, ops = max(cands, key=good)
        o = ' '.join(ops)
        if 'IND' in o and not (':7:' in o or 'X16:4:0:7' in o or 'X8:N' in o or 'IND:S' in o):
            skipped.append(f'{n} {sig} (no encoding with HL)')
            continue
        if b0 in pages:
            code = [b0, b1] + {2: [], 3: [0x40] if b0 == 0x08 else [0x01], 4: [0x00, 0xd1] if 'X8:N' in o else [0x01, 0x00]}[n]
        elif n == 1:
            code = [b0]
        elif 'TGT' in sig:
            code = [b0] + ([0x40] if 'saddr' in sig else []) + [0x00]
        elif 'saddr' in sig or '[S]' in sig:
            code = [b0, 0x40] + {2: [], 3: [0x42] if 'saddr,saddr' in sig else [0x01], 4: [0x01, 0x00]}[n]
        elif 'IMM' in sig:
            code = [b0] + [0x01, 0x00][:n - 1]
        elif 'R8,R8' in sig or 'R16,R16' in sig:
            code = [b0, 0x08]                           # the register byte: destination 0, source 0 (as MULU's 05 08)
        else:
            skipped.append(f'{n} {sig} (no builder)')
            continue
        how = ''
        if 'TGT' in sig and mn != 'BR':
            how = ' taken' if mn in taken else ' not taken'
        if 'addr16' in sig:
            code[2:] = [0x08, 0xd1]
        forms[f'{sig}{how} ({" ".join(f"{x:02X}" for x in code)})'] = code
    return forms, skipped


def q18():
    """the machine's open findings, "Rows whose length the chip data do not pin": every row signature with a safe encoding, three
    times back to back from internal RAM (every word shows there: fetch on request), after 0 and 1 NOP. Then the
    stack in internal RAM (SP = FE70H): PUSH PSW / POP PSW, a list, CALL !addr16 / RET, so that a word between two
    pushes or pops shows; INCW SP / DECW SP."""
    forms, skipped = q18_forms()
    pre = ['mov     a,#4', db(0x61, 0x10, 0x00), 'movw    0fe40h,#0d108h', 'movw    0fe42h,#0001h']
    out = []
    for name, code in forms.items():
        for k in (0, 1):
            n = 1 if name.startswith('XCH R8,[X8]') else 3      # (A is the index: one copy, the address stays known)
            out.append(iram(f'IRAM NOP x{k} ; {name} x{n}', [0x00] * k + code * n + [0x00], hl=0xd108, pre=pre))
    sp_in, sp_out = [0x0b, 0xfc, 0x70, 0xfe], [0x0b, 0xfc, 0x2e, 0xd1]       # MOVW SP,#FE70H / #D12EH (the caller's)
    for name, code in (('PUSH PSW ; POP PSW', [0x49, 0x48]), ('PUSH 03 ; POP 03', [0x35, 0x03, 0x34, 0x03]),
                       ('CALL !FE10 ; RET', None), ('INCW SP ; DECW SP', [0x05, 0xc8, 0x05, 0xc9])):
        for k in (0, 1):
            if code is None:                            # the subroutine (a RET) at FE10H; the call sits at FE04H + k
                body = [0x00] * k + sp_in + [0x28, 0x10, 0xfe] * 2 + sp_out + [0x56]
                body += [0x00] * (0x10 - len(body)) + [0x56]
                out.append(iram(f'IRAM SP=FE70 NOP x{k} ; {name} x2', body, sp=0xd130))
            else:
                out.append(iram(f'IRAM SP=FE70 NOP x{k} ; {name} x2', [0x00] * k + sp_in + code * 2 + sp_out, sp=0xd130))
    return out


def poke(addr, *bs):
    """instructions that write bytes into external RAM (a stub of code at a fixed address); changes A"""
    out = []
    for k, x in enumerate(bs):
        out += [f'mov     a,#0{x:02X}h', f'mov     !0{addr + k:04X}h,a']
    return out


def q19():
    """Captured 2026-11-26 (a bench round): structure tests 1, 2, 7 and the address-space request (the bench request),
    probe set w17, code in internal RAM: register-addressed loads and stores, three copies, 0 / 1 NOP in front.
    Test 1: four forms at D108H. Test 2: MOV A,[HL] at six addresses (how many lines of port 4 fall from FFH).
    Test 7: MOV [HL],A and ADD [HL],A. Address space: [HL] and [HL+byte] with the operand in internal RAM, at an SFR
    (P0, FF00H: reading the port is harmless) and external. The names carry "HL = FE.." / "HL = FF.." for m1.py
    (it has no datapath: the operand's space is read from the name)."""
    out = []

    def add(name, code, hl, pre=()):
        for k in (0, 1):
            out.append(iram(f'IRAM NOP x{k} ; {name} x3', [0x00] * k + list(code) * 3 + [0x00], hl=hl, pre=pre))
    add('MOV A,[HL], HL = D108', [0x5d], 0xd108)
    add('MOV [HL],A, HL = D108', [0x55], 0xd108)
    add('MOV A,[HL+1], HL = D108 (06 20)', [0x06, 0x20, 0x01], 0xd108)
    add('MOV A,[HL+0001H], HL = D108 (0A 20)', [0x0a, 0x20, 0x01, 0x00], 0xd108)
    for hl in (0xd109, 0xd10f, 0xd100, 0xd1ff, 0xfe40):
        add(f'MOV A,[HL], HL = {hl:04X}', [0x5d], hl)
    add('ADD [HL],A, HL = D108 (16 D8)', [0x16, 0xd8], 0xd108)
    add('MOV A,[HL+1], HL = FE3F (06 20)', [0x06, 0x20, 0x01], 0xfe3f)
    add('MOV A,[HL], HL = FF00', [0x5d], 0xff00)
    add('MOV A,[HL+1], HL = FEFF, operand FF00 (06 20)', [0x06, 0x20, 0x01], 0xfeff)
    add('MOV [HL],A, HL = FE40', [0x55], 0xfe40)
    for t in out:
        t['regs'] = regs()
    return out


def q20():
    """Captured 2026-11-26 (a bench round): structure test 3 (probe set w17, code in internal RAM): an address from the
    instruction bytes (MOV A,!addr16, MOV !addr16,A, BR !addr16 to external code: a RET written to D1F0H) and from
    SP (PUSH PSW ; POP PSW with the stack at D12EH)."""
    out = []
    stub = poke(0xd1f0, 0x56)
    for k in (0, 1):
        N = [0x00] * k
        out.append(iram(f'IRAM NOP x{k} ; MOV A,!D108 x3', N + [0x09, 0xf0, 0x08, 0xd1] * 3 + [0x00]))
        out.append(iram(f'IRAM NOP x{k} ; MOV !D109,A x3', N + [0x09, 0xf1, 0x09, 0xd1] * 3 + [0x00]))
        out.append(iram(f'IRAM NOP x{k} ; BR !D1F0 (a RET in external RAM)', N + [0x2c, 0xf0, 0xd1], setup=stub))
        out.append(iram(f'IRAM NOP x{k} ; NOP x3 ; BR !D1F0 (a RET in external RAM)', N + [0x00] * 3 + [0x2c, 0xf0, 0xd1], setup=stub))
        out.append(iram(f'IRAM NOP x{k} ; PUSH PSW ; POP PSW x3', N + [0x49, 0x48] * 3 + [0x00]))
        out.append(iram(f'IRAM NOP x{k} ; PUSH PSW ; NOP x3 ; POP PSW ; NOP x3 (x2)', N + ([0x49] + [0x00] * 3 + [0x48] + [0x00] * 3) * 2))
    for t in out:
        t['regs'] = regs()
    return out


def q21():
    """Captured 2026-11-26 (a bench round): structure test 4 (external code, the queue full behind MULU): does a change of SP
    right before a stack cycle cost states? POP PSW behind NOP, behind MOVW SP,#word and behind INCW SP; PUSH PSW
    behind NOP, behind DECW SP and behind MOVW SP,#word. Every sequence pops what it pushed and leaves SP as it was
    (D130H in the test body)."""
    MULU, NOP, PUSH, POP = db(0x05, 0x08), db(0x00), db(0x49), db(0x48)
    INC, DEC = db(0x05, 0xc8), db(0x05, 0xc9)
    seqs = {
        'PUSH PSW ; MULU ; NOP ; POP PSW': [PUSH, MULU, NOP, POP],
        'PUSH PSW ; INCW SP x2 ; MULU ; MOVW SP,#D12E ; POP PSW': [PUSH, INC, INC, MULU, 'movw    sp,#0d12eh', POP],
        'PUSH PSW ; DECW SP ; MULU ; INCW SP ; POP PSW': [PUSH, DEC, MULU, INC, POP],
        'MULU ; NOP ; PUSH PSW ; POP PSW': [MULU, NOP, PUSH, POP],
        'INCW SP ; MULU ; DECW SP ; PUSH PSW ; POP PSW': [INC, MULU, DEC, PUSH, POP],
        'DECW SP x2 ; MULU ; MOVW SP,#D130 ; PUSH PSW ; POP PSW': [DEC, DEC, MULU, 'movw    sp,#0d130h', PUSH, POP],
    }
    out = []
    for name, code in seqs.items():
        for k in (0, 1):
            out.append(tr(f'NOP x{k} ; ({name}) x3', [NOP] * k + code * 3 + [NOP] * 4, psw=0x7000, sp=0xd130))
    return out


def q22():
    """Captured 2026-11-26 (a bench round): structure tests 5, 6, 8 and the pulse in external code (probe set w17).
    5: BR rp / CALL rp (05 4D / 05 5D with DE) from internal RAM (target inside the block, and a RET in external RAM)
       and from external code behind MULU. BR [rp] / CALL [rp] (05 6F / 05 7F with HL -> FE42H) taken along.
    6: MOV A,[SP+1] / MOV [SP+1],A (06 10 / 06 90) from internal RAM; SP is lowered by 2 first, so that the store
       writes into the gap and not into the return address.
    8: the plain uPD78312 has no MOVW rp,!addr16 (09 80-97 act as MOV A,!addr16 / MOV !addr16,A / C <- C - 1 / nothing:
       fw/itest step 4): the four encodings 09 80 ... 09 83 from internal RAM.
    Pulse: MULU ; MOV A,[HL] and MULU ; MOV A,[HL+1] from external code, three times."""
    out = []
    stub = poke(0xd1f0, 0x56)
    for k in (0, 1):
        N = [0x00] * k
        # BR DE to the instruction behind it, three times: MOVW DE,#FE05+k ; BR DE ; (target) ...
        blk, a = list(N), 0xfe00 + k
        for _ in range(3):
            blk += [0x65, (a + 5) & 0xff, 0xfe, 0x05, 0x4d]
            a += 5
        out.append(iram(f'IRAM NOP x{k} ; (MOVW DE,#next ; BR DE) x3', blk + [0x00]))
        out.append(iram(f'IRAM NOP x{k} ; MOVW DE,#D1F0 ; BR DE (a RET in external RAM)', N + [0x65, 0xf0, 0xd1, 0x05, 0x4d], setup=stub))
        # CALL DE to a RET at FE20H
        blk = N + [0x65, 0x20, 0xfe] + [0x05, 0x5d] * 3 + [0x00, 0x56]
        blk += [0x00] * (0x20 - len(blk)) + [0x56]
        out.append(iram(f'IRAM NOP x{k} ; MOVW DE,#FE20 ; CALL DE x3 (a RET at FE20)', blk[:-1]))
        out.append(tr(f'NOP x{k} ; (MULU ; BR DE to the next instruction) x3',
                      [db(0x00)] * k + ['movw    de,#x{i}', db(0x05, 0x08), db(0x05, 0x4d), 'x{i}:',
                                        'movw    de,#y{i}', db(0x05, 0x08), db(0x05, 0x4d), 'y{i}:',
                                        'movw    de,#z{i}', db(0x05, 0x08), db(0x05, 0x4d), 'z{i}:'] + [db(0x00)] * 4, psw=0x7000))
        out.append(tr(f'NOP x{k} ; (MULU ; CALL DE) x3', [db(0x00)] * k + ['movw    de,#r{i}'] + [db(0x05, 0x08), db(0x05, 0x5d)] * 3 + [db(0x00)] * 4,
                      subs=['r{i}:    ret'], psw=0x7000))
        # BR [HL] / CALL [HL]: the target word at FE42H
        blk, a = list(N), 0xfe00 + k
        for _ in range(3):
            blk += [0x0c, 0x42, (a + 6) & 0xff, 0xfe, 0x05, 0x6f]         # MOVW FE42H,#next ; BR [HL]
            a += 6
        out.append(iram(f'IRAM NOP x{k} ; (MOVW FE42,#next ; BR [HL]) x3, HL = FE42', blk + [0x00], hl=0xfe42))
        blk = N + [0x05, 0x7f] * 3 + [0x00, 0x56]
        blk += [0x00] * (0x20 - len(blk)) + [0x56]
        out.append(iram(f'IRAM NOP x{k} ; CALL [HL] x3 (a RET at FE20), HL = FE42', blk[:-1], hl=0xfe42, pre=['movw    0fe42h,#0fe20h']))
        # [SP+1]
        out.append(iram(f'IRAM NOP x{k} ; DECW SP x2 ; MOV A,[SP+1] x3 ; INCW SP x2 (06 10)', N + [0x05, 0xc9] * 2 + [0x06, 0x10, 0x01] * 3 + [0x05, 0xc8] * 2))
        out.append(iram(f'IRAM NOP x{k} ; DECW SP x2 ; MOV [SP+1],A x3 ; INCW SP x2 (06 90)', N + [0x05, 0xc9] * 2 + [0x06, 0x90, 0x01] * 3 + [0x05, 0xc8] * 2))
        for b1, what in ((0x80, 'acts as MOV A,!addr16'), (0x81, 'acts as MOV !addr16,A'), (0x82, 'C <- C - 1'), (0x83, 'nothing')):
            out.append(iram(f'IRAM NOP x{k} ; 09 {b1:02X} 09 D1 x3 (plain 78312: {what})', N + [0x09, b1, 0x09, 0xd1] * 3 + [0x00]))
        hl = ['movw    hl,#0d108h']
        out.append(tr(f'NOP x{k} ; (MULU ; MOV A,[HL]) x3', [db(0x00)] * k + [db(0x05, 0x08), db(0x5d)] * 3 + [db(0x00)] * 4, setup=hl, psw=0x7000))
        out.append(tr(f'NOP x{k} ; (MULU ; MOV A,[HL+1]) x3 (06 20)', [db(0x00)] * k + [db(0x05, 0x08), db(0x06, 0x20, 0x01)] * 3 + [db(0x00)] * 4, setup=hl, psw=0x7000))
    for t in out:
        t['regs'] = regs()
    return out


def q23():
    """Captured 2026-11-26 (a bench round): the rows without chip data (the bench request, "Still without chip data"), from
    internal RAM where the form allows it, three copies, 0 / 1 NOP in front, probe set w17.
    SFRs chosen: reads from P0 (FF00H; reading a port changes nothing); writes and read-modify-writes to PWM0
    (FF14H / FF15H: the PWM register of a unit whose pin P3.4 is a port pin under the monitor,
    PMC3 = 0FH, so the value goes nowhere); MOV STBC,#00H writes the value the monitor set (6 MHz). Not used: P0-P3
    as destinations (bank lines, /EA, the serial link; docs/upd78312/test-board.md), WDM (starts the watchdog), the counter and timer units (their cycles
    wait for the unit clock: measured in q9).
    Bits: FE41H = D1H (bits 0, 4, 6, 7 set), A = X = 15H (bits 0, 2, 4)."""
    out = []
    pre = ['mov     a,#15h', 'mov     x,#15h', 'movw    0fe40h,#0d108h', 'movw    0fe42h,#0001h', 'movw    0fe44h,#0105h', 'mov     0fe46h,#01h']

    def add(name, code, n=3, tail=(0x00,), **kw):
        kw.setdefault('pre', pre)
        for k in (0, 1):
            out.append(iram(f'IRAM NOP x{k} ; {name}', [0x00] * k + list(code) * n + list(tail), **kw))
    S = 0x14                                             # PWM0L as a short address (FF14H)
    for name, code in (
            ('ADD A,PWM0L (98 14) sfr', [0x98, S]), ('ADD FE40,P0 (78 00 40) sfr', [0x78, 0x00, 0x40]),
            ('ADD PWM0L,#1 (68 14 01) sfr', [0x68, S, 0x01]), ('CMP PWM0L,#1 (6F 14 01) sfr', [0x6f, S, 0x01]),
            ('ADDW AX,PWM0 (1D 14) sfr', [0x1d, S]), ('ADDW FE40,PWM0 (3D 14 40) sfr', [0x3d, S, 0x40]),
            ('ADDW PWM0,#1 (0D 14 01 00) sfr', [0x0d, S, 0x01, 0x00]), ('CMP A,P0 (9F 00) sfr', [0x9f, 0x00]),
            ('CMP FE40,P0 (7F 00 40) sfr', [0x7f, 0x00, 0x40]), ('CMPW AX,PWM0 (1F 14) sfr', [0x1f, S]),
            ('CMPW FE40,PWM0 (3F 14 40) sfr', [0x3f, S, 0x40]), ('CMPW PWM0,#1 (0F 14 01 00) sfr', [0x0f, S, 0x01, 0x00]),
            ('INC PWM0L (26 14) sfr', [0x26, S]), ('DEC PWM0L (27 14) sfr', [0x27, S]),
            ('MOV FE40,P0 (38 00 40) sfr', [0x38, 0x00, 0x40]), ('MOVW FE40,PWM0 (3C 14 40) sfr', [0x3c, S, 0x40]),
            ('XCH A,PWM0L (21 14) sfr', [0x21, S]), ('XCH FE40,PWM0L (39 14 40) sfr', [0x39, S, 0x40]),
            ('XCHW AX,PWM0 (1B 14) sfr', [0x1b, S]), ('XCHW FE40,PWM0 (2A 14 40) sfr', [0x2a, S, 0x40]),
            ('MOV A,PWM0L (20 14) sfr', [0x20, S]), ('MOV PWM0L,A (22 14) sfr', [0x22, S]),
            ('MOVW AX,PWM0 (1C 14) sfr', [0x1c, S]), ('MOVW PWM0,AX (1A 14) sfr', [0x1a, S]),
            ('MOV PWM0L,#1 (3A 14 01) sfr', [0x3a, S, 0x01]), ('MOVW PWM0,#1 (0C 14 01 00) sfr', [0x0c, S, 0x01, 0x00]),
            ('SET1 PWM0L.0 (B0 14) sfr', [0xb0, S]), ('CLR1 PWM0L.0 (A0 14) sfr', [0xa0, S]),
            ('MOV1 CY,PWM0L.0 (08 00 14) sfr', [0x08, 0x00, S]),
            ('ADD A,MM via the prefix (01 98 40) sfr', [0x01, 0x98, 0x40]), ('MOV STBC,#00 (09 44 FF 00) sfr', [0x09, 0x44, 0xff, 0x00]),
            ('INCW FE40 (07 E8 40)', [0x07, 0xe8, 0x40]), ('DECW FE40 (07 E9 40)', [0x07, 0xe9, 0x40]),
            ('XCH FE40,FE42 (39 42 40)', [0x39, 0x42, 0x40]), ('XCHW FE40,FE42 (2A 42 40)', [0x2a, 0x42, 0x40]),
            ('MULUW BC (05 2A)', [0x05, 0x2a]), ('DIVUW C (05 1A)', [0x05, 0x1a]), ('DIVUX BC (05 EA)', [0x05, 0xea])):
        add(name + ' x3', code)
    add('DIVUW C, C = 3 (05 1A) x3', [0x05, 0x1a], pre=pre + ['mov     c,#3'])
    add('DIVUX BC, BC = 0003 (05 EA) x3', [0x05, 0xea], pre=pre + ['movw    bc,#3'])
    add('MOV A,[UP+1], UP = D108 (06 30) x3', [0x06, 0x30, 0x01], pre=pre + ['movw    up,#0d108h'])
    add('MOV A,[VP+1], VP = D108 (06 40) x3', [0x06, 0x40, 0x01], pre=pre + ['movw    vp,#0d108h'])
    add('MOV [VP+1],A, VP = D108 (06 C0) x3', [0x06, 0xc0, 0x01], pre=pre + ['movw    vp,#0d108h'])
    # 3-byte conditional branches (07 F8 ... FD) to the next instruction. Flags from ADD A,#1 with A = 1 (all 0) and
    # from SUB A,#1 with A = 0 (S and CY set).
    for st, fl, taken in (('flags 0', [0xb9, 0x01, 0xa8, 0x01], {'BGE', 'BGT', 'BH'}), ('S, CY', [0xb9, 0x00, 0xaa, 0x01], {'BLT', 'BLE', 'BNH'})):
        for mn, b1 in (('BLT', 0xf8), ('BGE', 0xf9), ('BLE', 0xfa), ('BGT', 0xfb), ('BNH', 0xfc), ('BH', 0xfd)):
            for k in (0, 1):
                out.append(iram(f'IRAM NOP x{k} ; {st} ; {mn} $+3 x3 {"taken" if mn in taken else "not taken"} (07 {b1:02X})',
                                [0x00] * k + fl + [0x07, b1, 0x00] * 3 + [0x00], pre=pre))
    # bit branches to the next instruction: saddr (08 page, 4 bytes), A / X (03 page), PSWL (02 page), sfr (08 page)
    bits = lambda base, bs, tail: [x for b in bs for x in [base[0], base[1] + b] + tail]
    for mn, op, t_set in (('BF', 0xa0, False), ('BT', 0xb0, True), ('BFSET', 0xc0, False), ('BTCLR', 0xd0, True)):
        for taken in (True, False):
            how = 'taken' if taken else 'not taken'
            bs = (0, 4, 6) if taken == t_set else (1, 2, 3)          # FE41H = D1H
            add(f'{mn} FE41.{bs[0]},{bs[1]},{bs[2]} $+4 {how} (08 {op:02X}+bit 41 00)', bits([0x08, op], bs, [0x41, 0x00]), n=1)
            bs = (0, 2, 4) if taken == t_set else (1, 3, 5)          # A = 15H
            add(f'{mn} A.{bs[0]},{bs[1]},{bs[2]} $+3 {how} (03 {op + 8:02X}+bit 00)', bits([0x03, op + 8], bs, [0x00]), n=1)
            add(f'{mn} X.{bs[0]},{bs[1]},{bs[2]} $+3 {how} (03 {op:02X}+bit 00)', bits([0x03, op], bs, [0x00]), n=1)
            # PSWL bit 0 = CY: SET1 CY (41) / CLR1 CY (40) before each copy
            cy = 0x41 if taken == t_set else 0x40
            add(f'({"SET1" if cy == 0x41 else "CLR1"} CY ; {mn} PSWL.0 $+3) x3 {how} (02 {op:02X} 00)', [cy, 0x02, op, 0x00])
    for taken in (True, False):
        how = 'taken' if taken else 'not taken'
        # P0 bits as they stand are not known: BT / BF on MM (FF40H = 07H: bits 0-2 set, bits 4-7 clear), 4 bytes
        add(f'BT MM.{"0,1,2" if taken else "4,5,6"} $+4 {how} (08 B8+bit 40 00) sfr', bits([0x08, 0xb8], (0, 1, 2) if taken else (4, 5, 6), [0x40, 0x00]), n=1)
        add(f'BF MM.{"4,5,6" if taken else "0,1,2"} $+4 {how} (08 A8+bit 40 00) sfr', bits([0x08, 0xa8], (4, 5, 6) if taken else (0, 1, 2), [0x40, 0x00]), n=1)
    # DBNZ saddr: FE44H = 05H (three times not zero), FE45H = FE46H = 01H and FE47H made 1 (zero at once)
    add('DBNZ FE44,$+3 x3 taken (3B 44 00)', [0x3b, 0x44, 0x00])
    add('DBNZ FE45 / FE46 / FE47,$+3 not taken (3B 4x 00)', [0x3b, 0x45, 0x00, 0x3b, 0x46, 0x00, 0x3b, 0x47, 0x00], n=1, pre=pre + ['mov     0fe47h,#01h'])
    # CALLT [40H] with TPF = 1 (monitor v3: the table entry points to a RET in the work RAM), BRK, BRKCS / RETCS
    T = 'set1    0ff4eh.1'
    for k in (0, 1):
        N = [db(0x00)] * k
        out.append(iram(f'IRAM NOP x{k} ; CALLT [40H] x3 (E0), TPF = 1', [0x00] * k + [0xe0] * 3 + [0x00], pre=[T], post=['clr1    0ff4eh.1']))
        out.append(tr(f'NOP x{k} ; CALLT [40H] x3, TPF = 1', [T] + N + ['callt   [40h]'] * 3 + [db(0x00)] * 2 + ['clr1    0ff4eh.1'], psw=0x7000))
        out.append(tr(f'NOP x{k} ; (MULU ; CALLT [40H]) x3, TPF = 1', [T] + N + [db(0x05, 0x08), 'callt   [40h]'] * 3 + [db(0x00)] * 2 + ['clr1    0ff4eh.1'], psw=0x7000))
        out.append(tr(f'NOP x{k} ; BRK x3', N + ['brk'] * 3 + [db(0x00)] * 2, setup=C.install(17, 'h{i}'), subs=['h{i}:', 'reti'], psw=0x7000))
        out.append(tr(f'NOP x{k} ; (MULU ; BRK) x3', N + [db(0x05, 0x08), 'brk'] * 3 + [db(0x00)] * 2, setup=C.install(17, 'h{i}'), subs=['h{i}:', 'reti'], psw=0x7000))
        # BRKCS RB5: R5:R4 of bank 5 (FEA4H) = the routine, which returns with RETCS !itself
        t = tr(f'NOP x{k} ; BRKCS RB5 x3 (RETCS)', N + ['brkcs   rb5'] * 3 + [db(0x00)] * 2, setup=['movw    0fea4h,#h{i}'],
               subs=['h{i}:', 'retcs   !h{i}'], psw=0x7000)
        out.append(t)
    for t in out:
        t['regs'] = regs()
    return out


def q24():
    """Captured 2026-11-26 (a bench round): rows that `m2.py pin` reported as not pinned before the round and that q23 does not
    hold, from internal RAM, probe set w17: the forms with a full sfr address (MOV / MOVW with PWM0, FF14H; the bit
    operations of the 08 page on PWM0L.0 and of the 02 page on PSWL.0 = CY), NOT1 CY, SWRS (four times: RSS as
    before), SEL RB7,ALT (followed by SEL RB7), MOVW AX,SP ; MOVW SP,AX, PUSHU / POPU (UP = D140H), and the strings
    XCHM, XCHBK, CMPME, CMPMNE, CMPBKE, CMPBKNE with a count that ends them (memory as in q11)."""
    out = []
    pre = ['mov     a,#15h', 'movw    0fe40h,#0d108h']
    S = 0x14

    def add(name, code, n=3, tail=(0x00,), **kw):
        kw.setdefault('pre', pre)
        for k in (0, 1):
            out.append(iram(f'IRAM NOP x{k} ; {name}', [0x00] * k + list(code) * n + list(tail), **kw))
    for name, code in (
            ('MOV A,PWM0L (10 14) sfr', [0x10, S]), ('MOV PWM0L,A (12 14) sfr', [0x12, S]),
            ('MOVW AX,PWM0 (11 14) sfr', [0x11, S]), ('MOVW PWM0,AX (13 14) sfr', [0x13, S]),
            ('MOV PWM0L,#1 (2B 14 01) sfr', [0x2b, S, 0x01]), ('MOVW PWM0,#1 (0B 14 01 00) sfr', [0x0b, S, 0x01, 0x00]),
            ('MOV1 CY,PWM0L.0 (08 08 14) sfr', [0x08, 0x08, S]), ('AND1 CY,PWM0L.0 (08 28 14) sfr', [0x08, 0x28, S]),
            ('OR1 CY,PWM0L.0 (08 48 14) sfr', [0x08, 0x48, S]), ('XOR1 CY,PWM0L.0 (08 68 14) sfr', [0x08, 0x68, S]),
            ('MOV1 PWM0L.0,CY (08 18 14) sfr', [0x08, 0x18, S]), ('SET1 PWM0L.0 (08 88 14) sfr', [0x08, 0x88, S]),
            ('CLR1 PWM0L.0 (08 98 14) sfr', [0x08, 0x98, S]), ('NOT1 PWM0L.0 (08 78 14) sfr', [0x08, 0x78, S]),
            ('MOV1 CY,PSWL.0 (02 00)', [0x02, 0x00]), ('AND1 CY,PSWL.0 (02 20)', [0x02, 0x20]),
            ('OR1 CY,PSWL.0 (02 40)', [0x02, 0x40]), ('XOR1 CY,PSWL.0 (02 60)', [0x02, 0x60]),
            ('MOV1 PSWL.0,CY (02 10)', [0x02, 0x10]), ('SET1 PSWL.0 (02 80)', [0x02, 0x80]),
            ('CLR1 PSWL.0 (02 90)', [0x02, 0x90]), ('NOT1 PSWL.0 (02 70)', [0x02, 0x70]),
            ('NOT1 CY (42)', [0x42]), ('MOVW AX,SP ; MOVW SP,AX (11 FC 13 FC)', [0x11, 0xfc, 0x13, 0xfc]),
            # SFRs outside the PWM unit, written with the value they have: MM = 07H, RFM = 00H (as q16 writes it)
            ('MOV A,MM (10 40) sfr', [0x10, 0x40]), ('MOV MM,#07 (2B 40 07) sfr', [0x2b, 0x40, 0x07]),
            ('MOV RFM,#00 (2B 41 00) sfr', [0x2b, 0x41, 0x00]), ('MOV A,RFM ; MOV RFM,A (10 41 12 41) sfr', [0x10, 0x41, 0x12, 0x41])):
        add(name + ' x3', code)
    add('SWRS (43) x4', [0x43], n=4)
    add('SEL RB7,ALT (05 BF) x3 ; SEL RB7', [0x05, 0xbf], tail=(0x05, 0xaf, 0x00))
    add('PUSHU 01 ; POPU 01 x2 (37 01 36 01), UP = D140', [0x37, 0x01, 0x36, 0x01], n=2, pre=pre + ['movw    up,#0d140h'])
    fill = ['movw    hl,#0d400h', 'mov     a,#0'] + ['mov     [hl+],a', 'inc     a'] * 6 + \
           ['movw    hl,#0d500h', 'mov     a,#0'] + ['mov     [hl+],a', 'inc     a'] * 6 + \
           ['movw    hl,#0d480h', 'mov     a,#0'] + ['mov     [hl+],a'] * 4
    de, hl = 'movw    de,#0d400h', 'movw    hl,#0d500h'
    for name, op, n, p in (('XCHM C=3', 0x01, 3, [de]), ('XCHBK C=3', 0x21, 3, [de, hl]),
                           ('CMPME count 2', 0x04, 2, ['movw    de,#0d480h', 'mov     a,#0']),
                           ('CMPMNE count 2', 0x05, 2, [de, 'mov     a,#0eeh']),
                           ('CMPBKE count 2', 0x24, 2, [de, hl]), ('CMPBKNE count 2', 0x25, 2, [de, 'movw    hl,#0d501h'])):
        add(f'{name} (15 {op:02X})', [0xba, n, 0x15, op], n=1, pre=p, setup=fill)
    for t in out:
        t['regs'] = regs()
    return out


def q25():
    """Captured 2026-11-26 (a bench round): the 16 string encodings that had no chip data (`m2.py pin` after q24): the decrementing
    forms of MOVM, XCHM, MOVBK, XCHBK and of the compare strings, and the compare strings on carry (CMPMC, CMPMNC,
    CMPBKC, CMPBKNC, both directions). Internal RAM, probe set w17, memory as in q11 / q24 (D400H.. and D500H.. =
    00 01 02 .., D480H.. = 00). The compare strings run to their count (C = 2): the first operand minus the second
    gives the carry (memory at DE less than A, or than the byte at HL)."""
    out = []
    fill = ['movw    hl,#0d400h', 'mov     a,#0'] + ['mov     [hl+],a', 'inc     a'] * 6 + \
           ['movw    hl,#0d500h', 'mov     a,#0'] + ['mov     [hl+],a', 'inc     a'] * 6 + \
           ['movw    hl,#0d480h', 'mov     a,#0'] + ['mov     [hl+],a'] * 4
    de = lambda a: f'movw    de,#0{a:04X}h'
    hl = lambda a: f'movw    hl,#0{a:04X}h'
    a_ = lambda v: f'mov     a,#0{v:02X}h'
    for name, op, n, p in (
            ('MOVM [DE-],A C=3', 0x10, 3, [de(0xd405)]), ('XCHM [DE-],A C=3', 0x11, 3, [de(0xd405)]),
            ('MOVBK [DE-],[HL-] C=3', 0x30, 3, [de(0xd405), hl(0xd505)]), ('XCHBK [DE-],[HL-] C=3', 0x31, 3, [de(0xd405), hl(0xd505)]),
            ('CMPME [DE-],A count 2', 0x14, 2, [de(0xd482), a_(0)]), ('CMPMNE [DE-],A count 2', 0x15, 2, [de(0xd402), a_(0xee)]),
            ('CMPMNC [DE-],A count 2', 0x16, 2, [de(0xd402), a_(0)]), ('CMPMC [DE-],A count 2', 0x17, 2, [de(0xd402), a_(0xee)]),
            ('CMPMNC [DE+],A count 2', 0x06, 2, [de(0xd400), a_(0)]), ('CMPMC [DE+],A count 2', 0x07, 2, [de(0xd400), a_(0xee)]),
            ('CMPBKNC [DE+],[HL+] count 2', 0x26, 2, [de(0xd401), hl(0xd500)]), ('CMPBKC [DE+],[HL+] count 2', 0x27, 2, [de(0xd400), hl(0xd501)]),
            ('CMPBKE [DE-],[HL-] count 2', 0x34, 2, [de(0xd402), hl(0xd502)]), ('CMPBKNE [DE-],[HL-] count 2', 0x35, 2, [de(0xd402), hl(0xd503)]),
            ('CMPBKNC [DE-],[HL-] count 2', 0x36, 2, [de(0xd403), hl(0xd502)]), ('CMPBKC [DE-],[HL-] count 2', 0x37, 2, [de(0xd402), hl(0xd503)])):
        for k in (0, 1):
            out.append(iram(f'IRAM NOP x{k} ; {name} (15 {op:02X})', [0x00] * k + [0xba, n, 0x15, op, 0x00], pre=p, setup=fill))
    for t in out:
        t['regs'] = regs()
    return out


def q26():
    """Captured 2026-11-26 (a bench round): BZ and BN taken (q18 has them not taken only: its flags are 0), internal RAM, probe
    set w17. Z from SUB A,#1 with A = 1, S from SUB A,#1 with A = 0."""
    out = []
    for name, fl, op in (('Z ; BZ $+2 x3 taken (81 00)', [0xb9, 0x01, 0xaa, 0x01], 0x81),
                         ('S ; BN $+2 x3 taken (87 00)', [0xb9, 0x00, 0xaa, 0x01], 0x87)):
        for k in (0, 1):
            out.append(iram(f'IRAM NOP x{k} ; {name}', [0x00] * k + fl + [op, 0x00] * 3 + [0x00]))
    for t in out:
        t['regs'] = regs()
    return out


def q27():
    """Interrupt set, captured 2026-11-26 (the machine's open findings, "Interrupts"; the bench request,
    "Interrupt session"): what the stored captures do not pin in the rows of the entry, BRK, BRKCS / RETCS, and two
    older requests (d7, f3). Probe set w17. Nothing here writes a port, WDM or STBC; TMIC0 / TM0 / CCW.TPF are put
    back by every test (as q13 / q13b / q23 do)."""
    out = []
    N = [0x00]
    TM = C.TMIC0
    T = 'set1    0ff4eh.1'
    h = dict(subs=['h{i}:', 'reti'])
    end = [f'mov     {TM},#47h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h']
    # A: an entry with the request pending for certain, code in internal RAM: the request flag is written with IE = 0
    # (psw 7000H), EI stands in the block; priority 0 ... 3 moves the scan's pass by two states each. And the same
    # in external code.
    for pr in (0, 1, 2, 3):
        for k in (0, 1):
            out.append(iram(f'IRAM IRQ pending, pr={pr}, NOP x{k} ; EI ; NOP x8', N * k + [0x4b] + N * 8,
                            setup=C.install(6, 'h{i}'), pre=[f'mov     {TM},#0{0x80 + pr:02X}h'],
                            post=['di', f'mov     {TM},#47h'], psw=0x7000, **h))
    for k in (0, 1):
        out.append(tr(f'IRQ pending, pr=0, NOP x{k} ; EI ; NOP x8', [f'mov     {TM},#080h'] + [db(0x00)] * k + ['ei'] +
                      [db(0x00)] * 8 + ['di', f'mov     {TM},#47h'], setup=C.install(6, 'h{i}'), psw=0x7000, **h))
    # B: BRK from internal RAM (the words in front of the vector read), BRKCS / RETCS from internal RAM (the routine
    # at FE10H returns with RETCS !FE10H; R5:R4 of bank 5 = FE10H)
    for k in (0, 1):
        out.append(iram(f'IRAM NOP x{k} ; BRK x2', N * k + [0x5e] * 2 + N, setup=C.install(17, 'h{i}'), **h))
        blk = N * k + [0x05, 0xdd] * 3 + N + [0x56]
        out.append(iram(f'IRAM NOP x{k} ; BRKCS RB5 x3 (RETCS at FE10)', blk + N * (0x10 - len(blk)) + [0x29, 0x10, 0xfe],
                        setup=['movw    0fea4h,#0fe10h']))
    # C: BRK in external code behind 2 / 3 NOPs and behind a 2-byte instruction (where the prefetch stops)
    for name, pre in (('NOP x2', [db(0x00)] * 2), ('NOP x3', [db(0x00)] * 3), ('MOV A,#byte', [db(0xb9, 0x11)])):
        out.append(tr(f'{name} ; BRK x3', pre + ['brk'] * 3 + [db(0x00)] * 2, setup=C.install(17, 'h{i}'), psw=0x7000, **h))
    # D: the entry with TPF = 1: request by software (priority 0) and by TM0
    for fn, fill in (('NOP', [db(0x00)] * 24), ('MULU, NOP', [db(0x05, 0x08)] + [db(0x00)] * 24)):
        out.append(tr(f'TPF=1 IRQ sw request pr=0 {fn}', [T, f'mov     {TM},#080h'] + fill + end + ['clr1    0ff4eh.1'],
                      setup=['mov     0ff80h,#00h', f'mov     {TM},#47h'] + C.install(6, 'h{i}'), psw=0x7200, **h))
    for md in (5, 8):
        out.append(tr(f'TPF=1 IRQ md={md} NOP', [T, f'movw    0ff8ah,#0{md:04X}h', f'mov     {TM},#07h', 'mov     0ff80h,#80h'] +
                      [db(0x00)] * 40 + end + ['clr1    0ff4eh.1'], setup=C.install(6, 'h{i}'), psw=0x7200, **h))
    # d7: a timer request while a long string runs (MOVBK, C = 40H: 642 states; TM0 every 246 / 276 states)
    for md in (40, 45):
        out.append(tr(f'IRQ md={md} MOVBK C=64', ['movw    de,#0d400h', 'movw    hl,#0d500h', 'mov     c,#40h',
                                                  f'movw    0ff8ah,#0{md:04X}h', f'mov     {TM},#07h', 'mov     0ff80h,#80h',
                                                  'movbk   [de+],[hl+]'] + [db(0x00)] * 4 + end,
                      setup=C.install(6, 'h{i}'), psw=0x7200, **h))
    # f3: a timer request around the 01 prefix: 01 9D 40 = XOR A,MM through the prefix (a read of FF40H), 20 times
    for md in (5, 6, 7, 8):
        out.append(tr(f'IRQ md={md} (01 ; XOR A,sfr) x20', [f'movw    0ff8ah,#0{md:04X}h', f'mov     {TM},#07h', 'mov     0ff80h,#80h'] +
                      [db(0x01, 0x9d, 0x40)] * 20 + end, setup=C.install(6, 'h{i}'), psw=0x7200, **h))
    for t in out:
        t['regs'] = regs()
    return out


def q28():
    """Acceptance set, captured 2026-11-26 (the machine's open findings, "Acceptance and macro service"; the bench request
    "Acceptance session, set q28"): the request against the instruction boundaries in one-state
    steps. Probe set w17. Nothing here writes a port, WDM or STBC; every test leaves TM0 free running from FFFFH
    with TMIC0 masked, as the harness expects it.
    A (0 - 42): a request that is pending at every RETI (TM0 with MD0 = 3: a period of 24 states, shorter than the
       handler's way), at level 0, 1, 2, 3, 7: which instruction boundary behind the RETI takes the next entry. The
       main code is a run of one instruction whose length steps the boundaries by one state from test to test (ROR
       A,n: 4 + 3n states); the handler counts six entries and masks TMIC0.
    B (43 - 70): the first entry of a timer request raised long after the last clear of the scan: TMIC0 written, TM0
       started with MD0 = 6 / 7, one ROR A,n (n = 1 ... 7) that moves the boundaries against the underflow, NOPs.
    C (71 - 76): returns with EOS = 1. BRK with `SET1 CCW.0 ; RETI` against `RETI` (is the state with the bus held
       there when no ISPR bit is reset?); a TM0 entry at level 7 that returns with EOS = 1 (the ISPR bit stays: no
       further entry at that level), ISPR stored to D1E1H before and behind a second return without EOS that
       resets the bit (PUSH PSW ; CALL ; RETI)."""
    out = []
    TM = C.TMIC0
    end = [f'mov     {TM},#47h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h']
    cnt = ['h{i}:', 'dbnz    0fe40h,$x{i}', f'mov     {TM},#47h', 'x{i}:', 'reti']
    fills = [(f'ROR A,{n}', [db(0x30, 0x41 | n << 3)] * 30) for n in range(1, 8)]
    for pr in (0, 1, 2, 3, 7):
        for fn, fill in fills:
            out.append(tr(f'IRQ pending at RETI, pr={pr}, {fn} x30', ['mov     0fe40h,#6', 'movw    0ff8ah,#00003h',
                          f'mov     {TM},#0{pr:02X}h', 'mov     0ff80h,#80h'] + fill + end,
                          setup=C.install(6, 'h{i}'), subs=cnt, psw=0x7200))
    for pr in (3, 7):
        for fn, fill in (('NOP', [db(0x00)] * 60), ('ADD A,#', [db(0xa8, 0x11)] * 40), ('MULU', [db(0x05, 0x08)] * 16),
                         ('INCW', [db(0x44)] * 60)):
            out.append(tr(f'IRQ pending at RETI, pr={pr}, {fn}', ['mov     0fe40h,#6', 'movw    0ff8ah,#00003h',
                          f'mov     {TM},#0{pr:02X}h', 'mov     0ff80h,#80h'] + fill + end,
                          setup=C.install(6, 'h{i}'), subs=cnt, psw=0x7200))
    for pr in (7, 0):
        for md in (6, 7):
            for n in range(1, 8):
                out.append(tr(f'IRQ first entry, pr={pr}, md={md}, ROR A,{n} ; NOP x24', [f'movw    0ff8ah,#0{md:04X}h',
                              f'mov     {TM},#0{pr:02X}h', 'mov     0ff80h,#80h', db(0x30, 0x41 | n << 3)] + [db(0x00)] * 24 + end,
                              setup=C.install(6, 'h{i}'), subs=['h{i}:', f'mov     {TM},#47h', 'reti'], psw=0x7200))
    for name, pre in (('NOP x2', [db(0x00)] * 2), ('MOV A,#byte', [db(0xb9, 0x11)])):
        for eos in (0, 1):
            out.append(tr(f'{name} ; BRK x3, handler {"SET1 CCW.0 ; " if eos else ""}RETI', pre + ['brk'] * 3 + [db(0x00)] * 2,
                          setup=C.install(17, 'h{i}'), subs=['h{i}:'] + (['set1    0ff4eh.0'] if eos else []) + ['reti'],
                          psw=0x7000))
    isp = ['sel     rb6', 'mov     a,0ff4ah', 'mov     !0d1e1h,a', 'sel     rb7']
    for eos in (0, 1):
        out.append(tr(f'IRQ md=5 pr=7 NOP x30, handler {"SET1 CCW.0 ; " if eos else ""}RETI ; ISPR ; PUSH PSW ; CALL ; RETI ; ISPR',
                      ['movw    0ff8ah,#00005h', f'mov     {TM},#07h', 'mov     0ff80h,#80h'] + [db(0x00)] * 30 + end + isp +
                      [db(0x49), 'call    !r{i}'] + isp,
                      setup=C.install(6, 'h{i}'), subs=['h{i}:'] + (['set1    0ff4eh.0'] if eos else []) + ['reti', 'r{i}:', 'reti'],
                      psw=0x7200))
    for t in out:
        t['regs'] = regs()
    return out


def q30_pads():
    """the pads of q30: one ROR A,n (4 + 3n states) and a tail of one-byte instructions that run from the queue it
    leaves full; together they move what follows in one-state steps against the unit's clock"""
    tails = (('', []), (' ; NOP', [0x00]), (' ; NOP x2', [0x00] * 2), (' ; INCW', [0x44]), (' ; INCW ; NOP', [0x44, 0x00]))
    return [(f'ROR A,{n}{tn}', [db(0x30, 0x41 | n << 3)] + [db(b) for b in tl]) for n in range(1, 8) for tn, tl in tails]


def q30_entry(pr, md, p1, p2):
    """one timer-entry test of q30 B: MD0 written (the program is on the timer's clock from here), pad 1, TMIC0
    written (the scan counter is cleared), TM0 started, pad 2, NOPs"""
    pads = q30_pads()
    TM = C.TMIC0
    stop = ['mov     0ff80h,#00h', f'mov     {TM},#47h', 'mov     0ff72h,#00h', 'mov     0ffc0h,#47h']
    end = [f'mov     {TM},#47h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h']
    (n1, c1), (n2, c2) = pads[p1], pads[p2]
    return tr(f'TMF0 entry, pr={pr}, md={md}, {n1} ; TMIC0 ; TMC0 ; {n2} ; NOP x24', [f'movw    0ff8ah,#0{md:04X}h'] + c1 +
              [f'mov     {TM},#0{pr:02X}h', 'mov     0ff80h,#80h'] + c2 + [db(0x00)] * 24 + end,
              setup=stop + C.install(6, 'h{i}'), subs=['h{i}:', f'mov     {TM},#47h', 'reti'], psw=0x7200)


Q30_CAND = [(pr, md, p1, p2) for pr in (0, 3, 7) for md in range(4, 12) for p1 in (0, 1, 3, 5, 6, 8, 10, 11, 13, 15, 16, 18)
            for p2 in (0, 5, 10, 15)]


def q30cand():
    """the candidates for q30 B (never captured): acc.py select runs them through the machine and keeps the tests
    in which the open readings differ (fw/itest/q30_sel.json)"""
    return [q30_entry(*c) for c in Q30_CAND]


def q30():
    """Macro-service sets, step 1 (the bench request, "Macro-service
    session, Step 1: set q30"): the three one-state questions. Probe set w17. Nothing here writes a port, WDM or
    STBC; every test leaves TM0 free running from FFFFH with TMIC0 masked, UDC0 stopped with CRIC00 masked, MM = 07H.
    A: TM0 started with MD0 = 4, a pad, then TMIC0 read (-> D1F0H) and TM0's low byte read (-> D1F1H); IE = 0,
       TMIC0 masked: in which state does software see the request flag?
    B: the timer's request against the scan counter: MD0 written, pad 1, TMIC0 written (the clear), TM0 started, pad
       2, NOPs. The tests are the candidates (Q30_CAND) in which the machine's open readings give different
       entries: fw/itest/q30_sel.json, written by `acc.py select q30cand`
    C: CRF00 as a second hardware source, the read only: UDC0 = 0 counting up on fCLK/3 against CR00 = 9, a pad,
       CRIC00 read (-> D1F0H) and UDC0's low byte (-> D1F1H). (Its entries: set q31, predicted from these reads)
    D: the entry's held state against a fetch: a request pending at every RETI (as q28 A) at level 3 / 7 with
       MM = 07H, 17H, 27H, 37H (m = 0 ... 3) and runs of ADD A,#byte, MOV A,#byte, NOP, INCW, ROR A,1, NOP ; ADD
       A,#byte; a request written by software at level 0 ... 7 in front of ADD A,#byte, m = 0, 1
    The numbers: bench.py --list q30."""
    import os
    out = []
    TM, CR = C.TMIC0, '0ffc0h'
    pads = q30_pads()
    stop = ['mov     0ff80h,#00h', f'mov     {TM},#47h', 'mov     0ff72h,#00h', f'mov     {CR},#47h']
    end = [f'mov     {TM},#47h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h']
    cend = ['mov     0ff72h,#00h', f'mov     {CR},#47h']
    for pn, pad in pads:
        out.append(tr(f'TMF0 read, md=4, {pn}', ['movw    0ff8ah,#00004h', 'mov     0ff80h,#80h'] + pad +
                      [f'mov     a,{TM}', 'mov     !0d1f0h,a', 'mov     a,0ff88h', 'mov     !0d1f1h,a'] + end,
                      setup=stop, psw=0x7000))
    sel = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'q30_sel.json')
    for k in json.load(open(sel)):
        out.append(q30_entry(*Q30_CAND[k]))
    cstart = ['movw    0ff1ch,#00000h', 'movw    0ff08h,#00009h']
    for pn, pad in pads:
        out.append(tr(f'CRF00 read, CR00=9, {pn}', cstart + ['mov     0ff72h,#80h'] + pad +
                      [f'mov     a,{CR}', 'mov     !0d1f0h,a', 'mov     a,0ff1ch', 'mov     !0d1f1h,a'] + cend,
                      setup=stop, psw=0x7000))
    cnt = ['h{i}:', 'dbnz    0fe40h,$x{i}', f'mov     {TM},#47h', 'x{i}:', 'reti']
    fills = (('ADD A,#', [db(0xa8, 0x11)] * 60), ('MOV A,#byte', [db(0xb9, 0x11)] * 60), ('NOP', [db(0x00)] * 90),
             ('INCW', [db(0x44)] * 90), ('ROR A,1', [db(0x30, 0x49)] * 50), ('NOP ; ADD A,#', [db(0x00), db(0xa8, 0x11)] * 40))
    for m in range(4):
        for pr in (3, 7):
            for fn, fill in fills:
                out.append(tr(f'm={m} IRQ pending at RETI, pr={pr}, {fn}', [f'mov     0ff40h,#0{m << 4 | 7:02X}h',
                              'mov     0fe40h,#6', 'movw    0ff8ah,#00003h', f'mov     {TM},#0{pr:02X}h', 'mov     0ff80h,#80h'] +
                              fill + end + ['mov     0ff40h,#07h'],
                              setup=stop + C.install(6, 'h{i}'), subs=cnt, psw=0x7200))
    for m in (0, 1):
        for pr in range(8):
            out.append(tr(f'm={m} IRQ sw request pr={pr} ADD A,#', [f'mov     0ff40h,#0{m << 4 | 7:02X}h',
                          f'mov     {TM},#0{0x80 + pr:02X}h'] + [db(0xa8, 0x11)] * 24 + end + ['mov     0ff40h,#07h'],
                          setup=stop + C.install(6, 'h{i}'), subs=['h{i}:', 'reti'], psw=0x7200))
    for t in out:
        t['regs'] = regs()
    return out


def q31_cr(pr, cr, p1, p2):
    """one CRF00-entry test of q31 A: UDC0 = 0, CR00 = cr, pad 1, CRIC00 written (the scan counter is cleared), UDC0
    started, pad 2, NOPs; the handler (RAM jump table entry 9) stops the counter and masks CRIC00"""
    pads = q30_pads()
    (n1, c1), (n2, c2) = pads[p1], pads[p2]
    return tr(f'CRF00 entry, pr={pr}, CR00={cr}, {n1} ; CRIC00 ; UDCC0 ; {n2} ; NOP x24', ['movw    0ff1ch,#00000h',
              f'movw    0ff08h,#0{cr:04X}h'] + c1 + [f'mov     0ffc0h,#0{pr:02X}h', 'mov     0ff72h,#80h'] + c2 + [db(0x00)] * 24 +
              ['mov     0ff72h,#00h', 'mov     0ffc0h,#47h'],
              setup=['mov     0ff80h,#00h', f'mov     {C.TMIC0},#47h', 'mov     0ff72h,#00h', 'mov     0ffc0h,#47h'] +
              C.install(9, 'h{i}'), subs=['h{i}:', 'mov     0ff72h,#00h', 'mov     0ffc0h,#47h', 'reti'], psw=0x7200)


Q31_CAND = [(pr, cr, p1, p2) for pr in (0, 3, 7) for cr in range(9, 25) for p1 in (0, 1, 3) for p2 in (0, 5, 10, 15)]


def q31cand():
    """the candidates for q31 A (never captured): `acc.py select q31cand` keeps the tests in which the open readings
    of the CRF00 request differ (fw/itest/q31_sel.json)"""
    return [q31_cr(*c) for c in Q31_CAND]


def q31():
    """Macro-service session, second set (the bench request "Macro-service session: set q31"). Probe
    set w17. Nothing here writes a port, WDM or STBC; MM is written with 07H only (its value); every test leaves TM0
    free running from FFFFH with TMIC0 masked and UDC0 stopped with CRIC00 masked.
    A: the entry of CRF00 (UDC0 against CR00 on fCLK/3), the second hardware source: the tests of Q31_CAND in which
       the readings of its request time differ (q31_sel.json)
    B: every transfer mode with memory external (D108H) and internal (FE30H): SFR -> memory from MM, 8 / 16 bits,
       MSP incremented / kept; memory -> SFR to MM (8 bits, the bytes are 07H) and to CR01 (16 bits); TM0 with
       MD0 = 8, MSC = 3: three transfers, then the count is 0 (ISM cleared, the flag stays, TMIC0 masked). The channel
       and TMIC0 are stored behind the block (D120H ..., D1F0H)
    C: MSC = 0 with the source open: the vectored entry behind the last transfer (software request at level 0, 3, 7,
       MSC = 1; TM0 with MD0 = 8, MSC = 2)
    D: a macro-service request with IE = 0, then EI
    E: a macro-service request (CRF00, written by software, channel 6) inside the handler of a level-3 entry, at
       level 0, 3, 7 with EI in the handler, and at level 0 without
    F: the context-switch entry (TMIC0 with CSE = 1, level 3): by software in NOPs and behind MULU, by TM0. R5:R4 of
       every bank is the handler's address, so that the handler is reached whatever bank the chip selects; the
       handler stores 5AH at D1F0H and returns with RETCS"""
    import os
    out = []
    TM, CR = C.TMIC0, '0ffc0h'
    stop = ['mov     0ff80h,#00h', f'mov     {TM},#47h', 'mov     0ff72h,#00h', f'mov     {CR},#47h']
    end = [f'mov     {TM},#47h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h']
    sel = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'q31_sel.json')
    for k in json.load(open(sel)):
        out.append(q31_cr(*Q31_CAND[k]))
    N = [db(0x00)]
    rdback = [x for k, a in enumerate((0xfeec, 0xfeed, 0xfeee, 0xfeef)) for x in (f'mov     a,0{a:04X}h', f'mov     !0{0xd120 + k:04X}h,a')] + \
        [f'mov     a,{TM}', 'mov     !0d1f0h,a']
    ch7 = lambda tmms, msp, msc, sfrp: [f'movw    0feech,#0{msp:04X}h', f'mov     0feeeh,#0{msc:02X}h', f'mov     0feefh,#0{sfrp:02X}h',
                                        f'mov     0ffcfh,#0{tmms:02X}h']
    modes = [('8 out inc', 0x17, 0x40, None), ('8 out kept', 0x97, 0x40, None), ('16 out inc', 0x37, 0x40, None),
             ('16 out kept', 0xb7, 0x40, None), ('8 in inc (-> MM)', 0x07, 0x40, 0x07), ('8 in kept (-> MM)', 0x87, 0x40, 0x07),
             ('16 in inc (-> CR01)', 0x27, 0x0a, 0x31), ('16 in kept (-> CR01)', 0xa7, 0x0a, 0x31)]
    for name, tmms, sfrp, fill in modes:
        for msp in (0xd108, 0xfe30):
            pre = []
            if fill is not None:                        # the source bytes
                pre = [f'mov     a,#0{fill:02X}h'] + [f'mov     !0{msp + k:04X}h,a' for k in range(6)]
            out.append(tr(f'MS {name}, memory {msp:04X}, TM0 md=8, MSC=3', ['movw    0ff8ah,#00008h', 'mov     0ff80h,#80h'] + N * 70 +
                          end + rdback, setup=stop + pre + ch7(tmms, msp, 3, sfrp) + [f'mov     {TM},#67h'], psw=0x7200))
    for pr in (0, 3, 7):
        out.append(tr(f'MS sw request pr={pr}, MSC=1, the source open: the entry behind the transfer',
                      [f'mov     {TM},#0{0xa0 + pr:02X}h'] + N * 30 + end + rdback,
                      setup=stop + ch7(0x17, 0xd108, 1, 0x40) + C.install(6, 'h{i}'), subs=['h{i}:', f'mov     {TM},#47h', 'reti'], psw=0x7200))
    out.append(tr('MS TM0 md=8, MSC=2, the source open: the entry behind the second transfer',
                  ['movw    0ff8ah,#00008h', f'mov     {TM},#27h', 'mov     0ff80h,#80h'] + N * 60 + end + rdback,
                  setup=stop + ch7(0x17, 0xd108, 2, 0x40) + C.install(6, 'h{i}'), subs=['h{i}:', f'mov     {TM},#47h', 'reti'], psw=0x7200))
    out.append(tr('MS sw request pr=0 with IE = 0 ; NOP x12 ; EI ; NOP x12 ; DI', [f'mov     {TM},#0e0h'] + N * 12 + ['ei'] + N * 12 + ['di'] +
                  end + rdback, setup=stop + ch7(0x17, 0xd108, 2, 0x40), psw=0x7000))
    ch6 = ['movw    0fee8h,#0D120h', 'mov     0feeah,#02h', 'mov     0feebh,#040h', 'mov     0ffc1h,#016h']
    for l2, ei in ((0, 1), (3, 1), (7, 1), (0, 0)):
        out.append(tr(f'MS (CRF00 by software, pr={l2}) inside the handler of a level-3 entry, {"EI" if ei else "no EI"} in the handler',
                      [f'mov     {TM},#083h'] + N * 30 + [f'mov     {CR},#47h'] + end,
                      setup=stop + ch6 + C.install(6, 'h{i}'),
                      subs=['h{i}:'] + (['ei'] if ei else []) + [f'mov     {CR},#0{0xe0 + l2:02X}h'] + N * 12 + [f'mov     {TM},#47h', 'reti'],
                      psw=0x7200))
    banks = [f'movw    0fe{0x84 + 16 * k:02X}h,#h{{i}}' for k in range(8)]
    hcs = ['h{i}:', 'mov     a,#5ah', 'mov     !0d1f0h,a', f'mov     {TM},#47h', 'retcs   !h{i}']
    out.append(tr('CS entry: TMIC0 CSE = 1, level 3, by software ; NOP x24', [f'mov     {TM},#093h'] + N * 24 + end,
                  setup=stop + banks, subs=hcs, psw=0x7200))
    out.append(tr('CS entry: TMIC0 CSE = 1, level 3, by software ; MULU ; NOP x24', [f'mov     {TM},#093h', db(0x05, 0x08)] + N * 24 + end,
                  setup=stop + banks, subs=hcs, psw=0x7200))
    out.append(tr('CS entry: TMIC0 CSE = 1, level 3, TM0 md=8 ; NOP x40', ['movw    0ff8ah,#00008h', f'mov     {TM},#13h', 'mov     0ff80h,#80h'] +
                  N * 40 + end, setup=stop + banks, subs=hcs, psw=0x7200))
    for t in out:
        t['regs'] = regs()
    return out


def q34_read(p1, k, p2):
    """one read test of q34 T: MD0 = 4 written (the program is on the timer's clock from here), pad 1 (it sets how
    long the TMC0 write cycle is), TM0 started, k NOPs and pad 2, then TMIC0 read (-> D1F0H) and TM0's low byte (->
    D1F1H); IE = 0, TMIC0 masked"""
    pads = q30_pads()
    TM = C.TMIC0
    stop = ['mov     0ff80h,#00h', f'mov     {TM},#47h', 'mov     0ff72h,#00h', 'mov     0ffc0h,#47h']
    end = [f'mov     {TM},#47h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h']
    (n1, c1), (n2, c2) = pads[p1], pads[p2]
    return tr(f'TM0 read, md=4, {n1} ; TMC0 ; NOP x{k} ; {n2}', ['movw    0ff8ah,#00004h'] + c1 + ['mov     0ff80h,#80h'] +
              [db(0x00)] * k + c2 + [f'mov     a,{TM}', 'mov     !0d1f0h,a', 'mov     a,0ff88h', 'mov     !0d1f1h,a'] + end,
              setup=stop, psw=0x7000)


def q34cand():
    """the candidates for the first pad of q34 T (never captured): the machine says how long the TMC0 write cycle
    behind each is; one pad per length 3 ... 8 goes into fw/itest/q34_sel.json"""
    return [q34_read(p1, 0, 0) for p1 in range(35)]


def q34():
    """Standby-and-bench session, first set (the bench request "set q34"). Probe set w17. Nothing here
    writes a port, WDM or STBC; every test leaves TM0 free running from FFFFH with TMIC0 masked, MM = 07H.
    G (request g1): a store to 0000H after MM was written with one of its "0" bits set (bit 3, 6, 7; the mode and
       wait bits as they are), then MM = 07H again and the store once more. And every capture of the set has the
       harness's own store to 0000H, 256 states before the marker
    F: the context-switch entry (TMIC0 with CSE = 1) at level 0, 3, 7 by software: R5:R4 of every bank is the
       handler's address, R7:R6 of bank k is A0H + k : 50H + k; the handler stores 5AH (D1F0H) and R4 ... R7 of the
       bank it runs in (D1F1H ... D1F4H) and returns with RETCS; the code behind stores R6 of every bank (D1F5H ...)
       and R7 of every bank (D1E8H ...). Once with EI in the handler and the request set again there (RETCS's clear)
    T: the timer's count as software reads it against its request behind a TMC0 write cycle of 3 ... 8 states (pad 1:
       q34_sel.json), MD0 = 4: TMIC0 and TM0 read behind 0 ... 29 NOPs (four states apart, three underflows); and
       per write length the entries of three underflows at level 7 and 0 (the handler counts them)"""
    import os
    out = []
    TM = C.TMIC0
    N = [db(0x00)]
    stop = ['mov     0ff80h,#00h', f'mov     {TM},#47h', 'mov     0ff72h,#00h', 'mov     0ffc0h,#47h']
    end = [f'mov     {TM},#47h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h']
    st0 = ['mov     a,#3ch', 'mov     !00000h,a']
    out.append(tr('store to 0000H ; NOP x8', st0 + N * 8, setup=stop, psw=0x7000))
    for v in (0x0f, 0x47, 0x87):
        out.append(tr(f'MM = {v:02X}H ; store to 0000H ; MM = 07H ; store to 0000H', [f'mov     0ff40h,#0{v:02X}h'] + N * 4 + st0 +
                      N * 4 + ['mov     0ff40h,#07h'] + N * 4 + st0 + N * 4, setup=stop, psw=0x7000))
    banks = [x for k in range(8) for x in (f'movw    0fe{0x84 + 16 * k:02X}h,#h{{i}}', f'movw    0fe{0x86 + 16 * k:02X}h,#0{0x50a0 + 0x101 * k:04X}h')]
    dump = [x for k in range(8) for x in (f'mov     a,0fe{0x86 + 16 * k:02X}h', f'mov     !0{0xd1f5 + k:04X}h,a')] + \
        [x for k in range(8) for x in (f'mov     a,0fe{0x87 + 16 * k:02X}h', f'mov     !0{0xd1e8 + k:04X}h,a')]
    hcs = lambda pre: ['h{i}:'] + pre + ['mov     a,#5ah', 'mov     !0d1f0h,a'] + \
        [x for k in range(4) for x in (db(0xd4 + k), f'mov     !0{0xd1f1 + k:04X}h,a')] + [f'mov     {TM},#47h', 'retcs   !h{i}']
    for pr in (0, 3, 7):
        out.append(tr(f'CS entry: TMIC0 CSE = 1, level {pr}, by software ; NOP x24 ; the banks stored',
                      [f'mov     {TM},#0{0x90 + pr:02X}h'] + N * 24 + end + dump, setup=stop + banks, subs=hcs([]), psw=0x7200))
    cnt2 = ['h{i}:', 'ei', 'dbnz    0fe40h,$x{i}', f'mov     {TM},#57h', 'br      $y{i}', 'x{i}:', f'mov     {TM},#093h', 'y{i}:'] + N * 4 + ['retcs   !h{i}']
    out.append(tr('CS entry twice: level 3 by software, EI and the request set again in the handler ; NOP x40',
                  ['mov     0fe40h,#2', f'mov     {TM},#093h'] + N * 40 + end, setup=stop + banks, subs=cnt2, psw=0x7200))
    sel = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'q34_sel.json')))
    for p1 in sel:                              # (a second pad does not move the read: its states hide behind the
        for k in range(30):                     # fetches. One NOP = four states with external code)
            out.append(q34_read(p1, k, 0))
    cnt = ['h{i}:', 'dbnz    0fe40h,$x{i}', f'mov     {TM},#47h', 'x{i}:', 'reti']
    pads = q30_pads()
    for p1 in sel:
        for pr in (7, 0):
            out.append(tr(f'TMF0 entries x3, pr={pr}, md=4, {pads[p1][0]} ; TMIC0 ; TMC0 ; NOP x60',
                          ['mov     0fe40h,#3', 'movw    0ff8ah,#00004h', f'mov     {TM},#0{pr:02X}h'] + pads[p1][1] +
                          ['mov     0ff80h,#80h'] + N * 60 + end, setup=stop + C.install(6, 'h{i}'), subs=cnt, psw=0x7200))
    for t in out:
        t['regs'] = regs()
    return out


def q35():
    """Standby set, HALT (the bench request "set q35"). `MOV
    STBC,#01H` as in q32. Probe set w17. NODRY=1 (the emulator's HALT is not what is tested). Every test leaves TM0
    free running from FFFFH with TMIC0 masked, UDC0 stopped with CRIC00 masked, ADIC masked, MM = 07H.
    A (0 - 5): HALT with IE = 0, TM0 open at level 0 / 3, MD0 = 20, 21, 22 (the underflow 6 states later each): does
       the release go through the scan (q32 2 had level 7 only)
    B (6 - 11): HALT inside the handler of a level-3 entry (ADF written by software, jump table entry 16), without
       and with EI in the handler. The request: CRF00 (UDC0 from 0 against CR00 = 20 on fCLK/3) at level 3 (the
       same), 5 (lower), 1 (higher). The way out if that does not release it: TM0 with MD0 = 60 at level 0 (its
       handler stores 5DH at D1F2H; CRF00's stores 5CH at D1F1H)
    C (12 - 14): a transfer as the only request (TM0, MD0 = 20, MSC = 2: two transfers, then the entry): 8 bits memory
       -> SFR with MSP kept (D108H -> MM, the byte is 07H), 16 bits SFR -> memory (MM -> D108H), and 8 bits SFR ->
       memory with MM = 37H (three wait states: a fetch runs when the transfer's row ends)"""
    out = []
    TM, CR, AD = C.TMIC0, '0ffc0h', '0ffe0h'
    N = [db(0x00)]
    stop = ['mov     0ff80h,#00h', f'mov     {TM},#47h', 'mov     0ff72h,#00h', f'mov     {CR},#47h', f'mov     {AD},#47h']
    end = [f'mov     {TM},#47h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h']
    h = ['h{i}:', f'mov     {TM},#47h', 'reti']
    halt = ['mov     stbc,#01h']
    for pr in (0, 3):
        for md in (20, 21, 22):
            out.append(tr(f'HALT, IE = 0, TM0 md={md} open at level {pr}', [f'movw    0ff8ah,#0{md:04X}h', f'mov     {TM},#0{pr:02X}h',
                          'mov     0ff80h,#80h'] + N * 2 + halt + N * 8 + end, setup=stop + C.install(6, 'h{i}'), subs=h, psw=0x7000))
    for ei in (0, 1):
        for lv, what in ((3, 'the same'), (5, 'a lower'), (1, 'a higher')):
            hh = ['h{i}:'] + (['ei'] if ei else []) + ['movw    0ff1ch,#00000h', 'movw    0ff08h,#00014h', f'mov     {CR},#0{lv:02X}h',
                  'movw    0ff8ah,#0003ch', f'mov     {TM},#00h', 'mov     0ff72h,#80h', 'mov     0ff80h,#80h'] + N * 2 + halt + N * 8 + \
                 ['mov     0ff72h,#00h', f'mov     {CR},#47h', 'mov     0ff80h,#00h', f'mov     {TM},#47h', f'mov     {AD},#47h', 'reti',
                  'c{i}:', f'mov     {CR},#47h', 'mov     a,#5ch', 'mov     !0d1f1h,a', 'reti',
                  'r{i}:', f'mov     {TM},#47h', 'mov     a,#5dh', 'mov     !0d1f2h,a', 'reti']
            out.append(tr(f'HALT in a level-3 handler, {"EI" if ei else "IE = 0"}, CRF00 at level {lv} ({what}), TM0 md=60 at level 0',
                          [f'mov     {AD},#83h'] + N * 16 + end,
                          setup=stop + C.install(16, 'h{i}') + C.install(6, 'r{i}') + C.install(9, 'c{i}'), subs=hh, psw=0x7200))
    ch7 = lambda tmms, msp, msc, sfrp: [f'movw    0feech,#0{msp:04X}h', f'mov     0feeeh,#0{msc:02X}h', f'mov     0feefh,#0{sfrp:02X}h',
                                        f'mov     0ffcfh,#0{tmms:02X}h']
    fill = ['mov     a,#07h'] + [f'mov     !0{0xd108 + k:04X}h,a' for k in range(4)]
    for name, tmms, pre, mm in (('8 bits memory -> MM, MSP kept', 0x87, fill, 0x07), ('16 bits MM -> memory', 0x37, [], 0x07),
                                ('8 bits MM -> memory, m = 3', 0x17, [], 0x37)):
        out.append(tr(f'HALT, IE = 1, TM0 md=20 in macro service (MSC = 2), {name}',
                      ([f'mov     0ff40h,#0{mm:02X}h'] if mm != 7 else []) +
                      ['movw    0ff8ah,#00014h', f'mov     {TM},#27h', 'mov     0ff80h,#80h'] + N * 2 + halt + N * 8 + end +
                      (['mov     0ff40h,#07h'] if mm != 7 else []),
                      setup=stop + pre + ch7(tmms, 0xd108, 2, 0x40) + C.install(6, 'h{i}'), subs=h, psw=0x7200))
    for t in out:
        t['regs'] = regs()
    return out


def q37():
    """Standby session, what q35 left (the bench request "set q37"). HALT tests of the kinds of q35 B
    and C. Probe set w17, NODRY=1; every test leaves the timers, counters and control registers as q35 does.
    S (0 - 95): HALT in the handler of a level-3 entry with EI; a request the level in service holds (CRF00 at level
       3, 5, 7; or none: CRIC00 masked) becomes pending first; the way out is TM0 at level 0, 1, 2 with MD0 = 57 ...
       64 (its flag 6 states later each): where does the scan find the way out when a held request is pending
    S2 (96 - 103): level 3 held, way out at level 0, with CR00 = 44 (the held request 72 states later)
    T (104 - 115): a transfer as the only request (MSC = 2) with MM = 07H, 17H, 27H, 37H (m = 0 ... 3): 8 bits MM ->
       memory with MSP incremented / kept, 8 bits memory -> MM with MSP kept (the bytes are MM's value)"""
    out = []
    TM, CR, AD = C.TMIC0, '0ffc0h', '0ffe0h'
    N = [db(0x00)]
    stop = ['mov     0ff80h,#00h', f'mov     {TM},#47h', 'mov     0ff72h,#00h', f'mov     {CR},#47h', f'mov     {AD},#47h']
    end = [f'mov     {TM},#47h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h']
    h = ['h{i}:', f'mov     {TM},#47h', 'reti']
    halt = ['mov     stbc,#01h']

    def held(lb, lh, md, cr=20):
        hh = ['h{i}:', 'ei', 'movw    0ff1ch,#00000h', f'movw    0ff08h,#0{cr:04X}h', f'mov     {CR},#0{0x47 if lb is None else lb:02X}h',
              f'movw    0ff8ah,#0{md:04X}h', f'mov     {TM},#0{lh:02X}h', 'mov     0ff72h,#80h', 'mov     0ff80h,#80h'] + N * 2 + halt + N * 8 + \
             ['mov     0ff72h,#00h', f'mov     {CR},#47h', 'mov     0ff80h,#00h', f'mov     {TM},#47h', f'mov     {AD},#47h', 'reti',
              'c{i}:', f'mov     {CR},#47h', 'mov     a,#5ch', 'mov     !0d1f1h,a', 'reti',
              'r{i}:', f'mov     {TM},#47h', 'mov     a,#5dh', 'mov     !0d1f2h,a', 'reti']
        return tr(f'HALT in a level-3 handler, EI, CRF00 (CR00={cr}) {"masked" if lb is None else f"held at level {lb}"}, TM0 md={md} at level {lh}',
                  [f'mov     {AD},#83h'] + N * 16 + end,
                  setup=stop + C.install(16, 'h{i}') + C.install(6, 'r{i}') + C.install(9, 'c{i}'), subs=hh, psw=0x7200)
    for lb in (None, 3, 5, 7):
        for lh in (0, 1, 2):
            for md in range(57, 65):
                out.append(held(lb, lh, md))
    for md in range(57, 65):
        out.append(held(3, 0, md, cr=44))
    ch7 = lambda tmms, msp, msc, sfrp: [f'movw    0feech,#0{msp:04X}h', f'mov     0feeeh,#0{msc:02X}h', f'mov     0feefh,#0{sfrp:02X}h',
                                        f'mov     0ffcfh,#0{tmms:02X}h']
    for name, tmms, src in (('8 bits MM -> memory', 0x17, False), ('8 bits MM -> memory, MSP kept', 0x97, False),
                            ('8 bits memory -> MM, MSP kept', 0x87, True)):
        for m in range(4):
            mm = m << 4 | 7
            pre = (['mov     a,#0%02Xh' % mm] + [f'mov     !0{0xd108 + k:04X}h,a' for k in range(4)]) if src else []
            out.append(tr(f'HALT, IE = 1, TM0 md=20 in macro service (MSC = 2), {name}, m = {m}',
                          ([f'mov     0ff40h,#0{mm:02X}h'] if m else []) +
                          ['movw    0ff8ah,#00014h', f'mov     {TM},#27h', 'mov     0ff80h,#80h'] + N * 2 + halt + N * 8 + end +
                          (['mov     0ff40h,#07h'] if m else []),
                          setup=stop + pre + ch7(tmms, 0xd108, 2, 0x40) + C.install(6, 'h{i}'), subs=h, psw=0x7200))
    for t in out:
        t['regs'] = regs()
    return out


def q38():
    """Standby session, the scan counter's last count (the bench request "set q38"): q37 S with the
    handler's level 1, 2, 5, 6, 7 in place of 3 (ADF written by software at that level), no second request; the
    way out is TM0 at a higher level with MD0 = 57 ... 64. Probe set w17, NODRY=1."""
    out = []
    TM, CR, AD = C.TMIC0, '0ffc0h', '0ffe0h'
    N = [db(0x00)]
    stop = ['mov     0ff80h,#00h', f'mov     {TM},#47h', 'mov     0ff72h,#00h', f'mov     {CR},#47h', f'mov     {AD},#47h']
    end = [f'mov     {TM},#47h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h']
    halt = ['mov     stbc,#01h']
    for la, lhs in ((1, (0,)), (2, (0, 1)), (5, (0, 3)), (6, (0,)), (7, (0, 3))):
        for lh in lhs:
            for md in range(57, 65):
                hh = ['h{i}:', 'ei', f'movw    0ff8ah,#0{md:04X}h', f'mov     {TM},#0{lh:02X}h', 'mov     0ff80h,#80h'] + N * 2 + halt + N * 8 + \
                     ['mov     0ff80h,#00h', f'mov     {TM},#47h', f'mov     {AD},#47h', 'reti',
                      'r{i}:', f'mov     {TM},#47h', 'mov     a,#5dh', 'mov     !0d1f2h,a', 'reti']
                out.append(tr(f'HALT in a level-{la} handler, EI, TM0 md={md} at level {lh}', [f'mov     {AD},#0{0x80 + la:02X}h'] + N * 16 + end,
                              setup=stop + C.install(16, 'h{i}') + C.install(6, 'r{i}'), subs=hh, psw=0x7200))
    for t in out:
        t['regs'] = regs()
    return out


def q39():
    """Standby-and-bench session, what q34 left of the context switch (the bench request "set q39").
    Probe set w17. Nothing here writes a port, WDM or STBC; every test leaves TM0 free running from FFFFH with TMIC0
    masked, MM = 07H.
    R (0 - 39): a return against the scan counter (32 - 39: RETCS at the levels 0, 2, 4, 6, two pads). An entry of TMF0 written by software at level 1, 3, 5, 7; the
       handler does EI, sets the same request again the first time (it is held by the level in service), runs a
       pad (ROR A,n: 4 + 3n states, n = 1 ... 4) and returns: with RETI (a vectored entry), with RETCS (a
       context-switch entry). IE is 1 before and behind the return in both. The handler stores 5AH at D1F0H
    M (40 - 43): the entry behind a transfer that counts MSC to 0 with CSE = 1 (TMIC0 = ISM + CSE): by software at
       level 0, 3, 7 with MSC = 1, and TM0 (MD0 = 8) with MSC = 2. R5:R4 of every bank is the handler's address"""
    out = []
    TM = C.TMIC0
    N = [db(0x00)]
    stop = ['mov     0ff80h,#00h', f'mov     {TM},#47h', 'mov     0ff72h,#00h', 'mov     0ffc0h,#47h']
    end = [f'mov     {TM},#47h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h']
    banks = [f'movw    0fe{0x84 + 16 * k:02X}h,#h{{i}}' for k in range(8)]
    for cs, lv, n in [(cs, lv, n) for cs in (0, 1) for lv in (1, 3, 5, 7) for n in (1, 2, 3, 4)] + \
            [(1, lv, n) for lv in (0, 2, 4, 6) for n in (1, 2)]:        # (36 - 43: RETCS at the even levels)
        if True:
            if True:
                rq = 0x80 + lv + (0x10 if cs else 0)
                hh = ['h{i}:', 'ei', 'mov     a,#5ah', 'mov     !0d1f0h,a', 'dbnz    0fe40h,$x{i}', f'mov     {TM},#47h', 'br      $y{i}',
                      'x{i}:', f'mov     {TM},#0{rq:02X}h', 'y{i}:', db(0x30, 0x41 | n << 3), ('retcs   !h{i}' if cs else 'reti')]
                out.append(tr(f'{"CS entry, RETCS" if cs else "entry, RETI"}: level {lv} by software, EI and the request set again in the handler ; ROR A,{n}',
                              ['mov     0fe40h,#2', f'mov     {TM},#0{rq:02X}h'] + N * 40 + end,
                              setup=stop + (banks if cs else C.install(6, 'h{i}')), subs=hh, psw=0x7200))
    ch7 = lambda tmms, msp, msc, sfrp: [f'movw    0feech,#0{msp:04X}h', f'mov     0feeeh,#0{msc:02X}h', f'mov     0feefh,#0{sfrp:02X}h',
                                        f'mov     0ffcfh,#0{tmms:02X}h']
    hcs = ['h{i}:', 'mov     a,#5ah', 'mov     !0d1f0h,a', f'mov     {TM},#47h', 'retcs   !h{i}']
    for pr in (0, 3, 7):
        out.append(tr(f'MS sw request pr={pr}, MSC=1, CSE = 1: the context-switch entry behind the transfer',
                      [f'mov     {TM},#0{0xb0 + pr:02X}h'] + N * 30 + end,
                      setup=stop + ch7(0x17, 0xd108, 1, 0x40) + banks, subs=hcs, psw=0x7200))
    out.append(tr('MS TM0 md=8, MSC=2, CSE = 1: the context-switch entry behind the second transfer',
                  ['movw    0ff8ah,#00008h', f'mov     {TM},#37h', 'mov     0ff80h,#80h'] + N * 60 + end,
                  setup=stop + ch7(0x17, 0xd108, 2, 0x40) + banks, subs=hcs, psw=0x7200))
    for t in out:
        t['regs'] = regs()
    return out


# ---- the returns against the scan counter (goal 1 of the rest bench round, set q40) ----------
# The measuring tool is HALT behind the return: the main code runs into `MOV STBC,#01H` and TM0 (started in the handler,
# opened at level P by the handler's last write to a control register, which clears the scan counter) releases it
# where the scan passes P: the release shows the counter's phase behind the return to the state, with no
# instruction boundary in the way. The return is moved against the counter by two pads whose last instruction is
# long enough to leave the return's bytes in the queue (no wait for a fetch: q39's pads were swallowed by one).
Q40_X1 = [('-', [])] + [(f'ROR A,{n}', [db(0x30, 0x41 | n << 3)]) for n in range(1, 8)] + \
    [('MULU', [db(0x05, 0x08)]), ('MULUW', ['muluw   de'])]
Q40_X2 = [(f'ROR A,{n}', [db(0x30, 0x41 | n << 3)]) for n in range(3, 8)]
Q40_CAND = [(cs, lv, 0, 'ret', a, b) for cs in (0, 1) for lv in range(8) for a in range(len(Q40_X1)) for b in range(len(Q40_X2))] + \
    [(cs, lv, 0, grp, a, b) for grp in ('eos', 'ie') for cs in (0, 1) for lv in (1, 3, 5, 7) for a in (0, 3, 8, 9) for b in (0, 2)] + \
    [(cs, lv, 3, 'ret', a, b) for cs in (0, 1) for lv in (1, 5) for a in (0, 8, 9) for b in (0, 1, 2)]


def q40_test(cs, lv, p, grp, a, b, md=40):
    """one test of q40: an entry of ADF written by software at level lv (cs: a context-switch entry, left by RETCS);
    the handler starts TM0, opens TMIC0 at level p (the clear), runs the pads and returns; the main code goes into
    HALT; TM0's handler stores 5DH at D1F2H.
    grp: 'ret' = IE is 1 before and behind the return; 'eos' = the control, EOS set in front of the return (ISPR's
    bit is not reset; the main code resets it behind the test with PUSH PSW ; CALL ; RETI); 'ie' = the handler has
    no EI: the return sets IE"""
    TM, AD = C.TMIC0, '0ffe0h'
    N = [db(0x00)]
    stop = ['mov     0ff80h,#00h', f'mov     {TM},#47h', 'mov     0ff72h,#00h', 'mov     0ffc0h,#47h', f'mov     {AD},#47h']
    end = [f'mov     {TM},#47h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h']
    hh = ['h{i}:'] + ([] if grp == 'ie' else ['ei']) + \
         [f'mov     {AD},#47h', f'movw    0ff8ah,#0{md:04X}h', 'mov     0ff80h,#80h', f'mov     {TM},#0{p:02X}h'] + \
         Q40_X1[a][1] + Q40_X2[b][1] + (['set1    0ff4eh.0'] if grp == 'eos' else []) + [('retcs   !h{i}' if cs else 'reti'),
         'r{i}:', f'mov     {TM},#47h', 'mov     a,#5dh', 'mov     !0d1f2h,a', 'reti'] + (['z{i}:', 'reti'] if grp == 'eos' else [])
    banks = [f'movw    0fe{0x84 + 16 * k:02X}h,#h{{i}}' for k in range(8)]
    t = tr(f'{"CS entry, RETCS" if cs else "entry, RETI"}, level {lv}, {grp}: TM0 md={md} at level {p}, HALT behind the return ; '
           f'{Q40_X1[a][0]} ; {Q40_X2[b][0]}',
           [f'mov     {AD},#0{0x80 + lv + (0x10 if cs else 0):02X}h'] + N * 8 + ['mov     stbc,#01h'] + N * 8 + end +
           (['push    psw', 'call    !z{i}'] if grp == 'eos' else []),
           setup=stop + (banks if cs else C.install(16, 'h{i}')) + C.install(6, 'r{i}'), subs=hh, psw=0x7200)
    t['regs'] = regs()
    return t


def q40cand():
    """the candidates for q40 (never captured): `acc.py select q40cand` runs them through the machine and keeps, per
    return, level and group, one test for every state of the counter the return can fall on (fw/itest/q40_sel.json)"""
    return [q40_test(*c) for c in Q40_CAND]


def q40():
    """Goal 1 of the rest bench round (set q40): the tests of Q40_CAND
    that `acc.py select q40cand` kept. Probe set w17, NODRY=1 (the emulator's HALT is not what is tested). STBC is
    written with 01H only (HALT). Every test leaves TM0 free running from FFFFH with
    TMIC0 and ADIC masked."""
    import os
    sel = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'q40_sel.json')
    return [q40_test(*Q40_CAND[k]) for k in json.load(open(sel))]


def q42():
    """g3 (the bench request, "set q42"): a read of the PSW through the 01 prefix with the code in internal RAM. One
    instruction per test (XOR / ADD / XCH A,PSWL: 01 9D / 98 / 21 FE; ADDW AX,PSW: 01 1D FE) with its last byte at an
    even (k = 0) and at an odd address (k = 1) and three different one-byte instructions behind it (NOP, INC C,
    SET1 CY), then RET. A = 41H in front of XCH (it is written to PSWL). The result is A / AX in the result block"""
    out = []
    for name, op in (('XOR A,PSWL', 0x9d), ('ADD A,PSWL', 0x98), ('XCH A,PSWL', 0x21), ('ADDW AX,PSW', 0x1d)):
        for k in (0, 1):
            for nb, nn in ((0x00, 'NOP'), (0xc2, 'INC C'), (0x41, 'SET1 CY')):
                out.append(iram(f'IRAM NOP x{k} ; {name} (01 {op:02X} FE) ; {nn}', [0x00] * k + [0x01, op, 0xfe, nb],
                                pre=['mov     a,#41h'] if op == 0x21 else []))
    for t in out:
        t['regs'] = regs()
    return out


def q43():
    """g4 (the bench request, "set q43"): the divider behind fCLK/128. TM0 started on fCLK/128 from FFFFH; its low
    byte read (-> D1F0H) behind k NOPs (four states each) and a pad, and again 32 NOPs later (-> D1F1H).
    A (0 - 71): k = 0 ... 35, pad none / ROR A,2 (10 states): the read every two states over 144 states
    R (72 - 86): k = 0, 8, 16, 24, 32 three more times: the same test at another time since reset
    B (87 - 118): two starts in one capture: start, 16 NOPs, read, stop, j NOPs (0 ... 31: a whole period of the
       divider in steps of four states), start again, 16 NOPs, read"""
    out = []
    N = [db(0x00)]
    start, stopt = ['movw    0ff8ah,#0ffffh', 'mov     0ff80h,#0c0h'], ['mov     0ff80h,#00h']
    rd = lambda dst: ['mov     a,0ff88h', f'mov     !0{dst:04X}h,a']
    end = ['mov     0ff80h,#00h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h']
    for k in range(36):
        for pn, pad in (('-', []), ('ROR A,2', [db(0x30, 0x51)])):
            out.append(tr(f'TM0 /128: NOP x{k} ; {pn} ; read ; NOP x32 ; read', start + N * k + pad + rd(0xd1f0) + N * 32 + rd(0xd1f1) + end, psw=0x7000))
    for rep in range(3):
        for k in (0, 8, 16, 24, 32):
            out.append(tr(f'TM0 /128: NOP x{k} ; - ; read ; NOP x32 ; read (repeat {rep + 2})', start + N * k + rd(0xd1f0) + N * 32 + rd(0xd1f1) + end, psw=0x7000))
    for j in range(32):
        out.append(tr(f'TM0 /128 twice: NOP x16 ; read ; stop ; NOP x{j} ; start ; NOP x16 ; read',
                      start + N * 16 + rd(0xd1f0) + stopt + N * j + start + N * 16 + rd(0xd1f1) + end, psw=0x7000))
    for t in out:
        t['regs'] = regs()
    return out


def q44():
    """g1 (the bench request, "set q44"): the store to 0000H as an external write cycle. To be run right behind a COLD
    start (the user's power cycle; the monitor comes up from the EPROM emulator by itself, nothing is reloaded),
    and again behind a reload (q44w = the same tests). Every test has the harness's own store to 0000H; the tests
    add a store of their own, a data read of 0010H (the internal ROM's vector-table byte, the low byte of TMF1's
    slot 2018H (fw/irom-test/irom.asm), or the EPROM's: -> D1F0H), and `CALLT [40H]` from external code with TPF = 1
    in front of a store. NOT with TPF = 0: the internal ROM's CALLT table holds no entry for it"""
    out = []
    N = [db(0x00)]
    st0 = ['mov     a,#3ch', 'mov     !00000h,a']
    out.append(tr('store to 0000H ; NOP x8', st0 + N * 8, psw=0x7000))
    out.append(tr('read of 0010H -> D1F0H ; store to 0000H', ['mov     a,!00010h', 'mov     !0d1f0h,a'] + N * 4 + st0 + N * 4, psw=0x7000))
    out.append(tr('store to 1FFFH ; store to 0000H', ['mov     a,#3ch', 'mov     !01fffh,a'] + N * 4 + st0 + N * 4, psw=0x7000))
    out.append(tr('SET1 CCW.1 ; CALLT [40H] ; CLR1 CCW.1 ; store to 0000H', ['set1    0ff4eh.1', 'callt   [40h]', 'clr1    0ff4eh.1'] + N * 4 + st0 + N * 4, psw=0x7000))
    out.append(tr('store to 0000H ; NOP x8 (again)', st0 + N * 8, psw=0x7000))
    for t in out:
        t['regs'] = regs()
    return out


def q44w():
    """q44 again behind a reload of the monitor (a warm reset): the control"""
    return q44()


def q45():
    """Goal 3 of the rest bench round (the bench request, "set
    q45"): HALT with the request already at the sequencer when the STBC write ends. `MOV TMIC0,#...` sets TMF0 by
    software at level L (the counter shows 0 two states behind the write, the request is at the sequencer 4 + 2 L
    states behind it), `MOV STBC,#01H` follows at once (its row takes about twenty states: four bytes to fetch).
    V (0 - 7): IE = 1, a vectored request at level 0 ... 7         D (8 - 15): the same with IE = 0
    T (16 - 23): ISM = 1 (a transfer, channel 7, MM -> D108H, MSC = 2)
    C (24, 25): the controls: no request by software, TM0 (MD0 = 40) at level 0 as the way out, IE = 1 and 0
    TM0 (MD0 = 40) runs in every test: it sets TMF0 again 250 states later (the second transfer of T, which counts
    MSC to 0; a way out for V if the chip goes into HALT with the flag already cleared).
    Probe set w17, NODRY=1. A test that is never released stands until the monitor is reloaded."""
    out = []
    TM = C.TMIC0
    N = [db(0x00)]
    stop = ['mov     0ff80h,#00h', f'mov     {TM},#47h', 'mov     0ff72h,#00h', 'mov     0ffc0h,#47h']
    end = [f'mov     {TM},#47h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h']
    h = ['h{i}:', f'mov     {TM},#47h', 'mov     a,#5dh', 'mov     !0d1f2h,a', 'reti']
    halt = ['mov     stbc,#01h']
    ch7 = ['movw    0feech,#0D108h', 'mov     0feeeh,#02h', 'mov     0feefh,#040h', 'mov     0ffcfh,#017h']
    for name, base, psw, pre in (('IE = 1, vectored', 0x80, 0x7200, []), ('IE = 0', 0x80, 0x7000, []), ('IE = 1, a transfer (MSC = 2)', 0xa0, 0x7200, ch7)):
        for lv in range(8):
            out.append(tr(f'HALT with the request there: {name}, TMF0 by software at level {lv} ; MOV STBC',
                          ['movw    0ff8ah,#00028h', 'mov     0ff80h,#80h', f'mov     {TM},#0{base + lv:02X}h'] + halt + N * 8 + end,
                          setup=stop + pre + C.install(6, 'h{i}'), subs=h, psw=psw))
    for psw in (0x7200, 0x7000):
        out.append(tr(f'HALT, the control: no request by software, TM0 md=40 at level 0, IE = {psw >> 9 & 1}',
                      ['movw    0ff8ah,#00028h', 'mov     0ff80h,#80h', f'mov     {TM},#00h'] + halt + N * 8 + end,
                      setup=stop + C.install(6, 'h{i}'), subs=h, psw=psw))
    for t in out:
        t['regs'] = regs()
    return out


def q46():
    """Goal 3: HALT with the code in internal RAM (the bench request "set q46"). The block at FE00H:
    k NOPs, `MOV STBC,#01H` (09 44 FE 01: the third byte is the complement of the fourth), four NOPs, RET; TM0
    (MD0 = 40 / 43, started in external code before the call) at level 0 or 7 releases it; IE = 1 (the handler is
    external code) and IE = 0. Probe set w17, NODRY=1"""
    out = []
    TM = C.TMIC0
    stop = ['mov     0ff80h,#00h', f'mov     {TM},#47h', 'mov     0ff72h,#00h', 'mov     0ffc0h,#47h']
    end = [f'mov     {TM},#47h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h']
    h = ['h{i}:', f'mov     {TM},#47h', 'mov     a,#5dh', 'mov     !0d1f2h,a', 'reti']
    for psw in (0x7200, 0x7000):
        for lv in (0, 7):
            for k in (0, 1):
                for md in (40, 43):
                    out.append(iram(f'IRAM NOP x{k} ; MOV STBC,#01H ; NOP x4: TM0 md={md} at level {lv}, IE = {psw >> 9 & 1}',
                                    [0x00] * k + [0x09, 0x44, 0xfe, 0x01] + [0x00] * 4,
                                    pre=[f'movw    0ff8ah,#0{md:04X}h', f'mov     {TM},#0{lv:02X}h', 'mov     0ff80h,#80h'], post=end,
                                    setup=stop + C.install(6, 'h{i}'), subs=h, psw=psw))
    for t in out:
        t['regs'] = regs()
    return out


def q47():
    """Goal 3: HALT released by NMI (the bench request "set q47"). q33's test with `MOV STBC,#01H`: the
    edge on the NMI pin comes from the bench host (cpubus.py nmi; NOT a set for bench.sh). IE = 0 and IE = 1, and with
    MM = 17H (m = 1). The NMI handler (RAM jump table entry 0) writes the marker"""
    out = []
    for psw in (0x7000, 0x7200):
        for m in (0, 1):
            t = C.custom(f'HALT, released by NMI, IE = {psw >> 9 & 1}, m = {m}', C.install(0, 'h{i}') + ([f'mov     0ff40h,#0{m << 4 | 7:02X}h'] if m else []) +
                         [db(0x00)] * 2 + ['mov     stbc,#01h'] + [db(0x00)] * 4 + ['mov     a,#57h', 'mov     !0CF00h,a'] +
                         (['mov     0ff40h,#07h'] if m else []) + ['br      !t{i}', 'h{i}:'] + MARK + ['reti'], psw=psw)
            t['trace'] = True
            t['regs'] = regs()
            out.append(t)
    return out


def q47b():
    """q47 once more with MM = 27H and 37H (m = 2, 3), IE = 0: is the release later by m states"""
    out = []
    for m in (2, 3):
        t = C.custom(f'HALT, released by NMI, IE = 0, m = {m}', C.install(0, 'h{i}') + [f'mov     0ff40h,#0{m << 4 | 7:02X}h'] +
                     [db(0x00)] * 2 + ['mov     stbc,#01h'] + [db(0x00)] * 4 + ['mov     a,#57h', 'mov     !0CF00h,a'] +
                     ['mov     0ff40h,#07h'] + ['br      !t{i}', 'h{i}:'] + MARK + ['reti'], psw=0x7000)
        t['trace'] = True
        t['regs'] = regs()
        out.append(t)
    return out


def q48():
    """Goal 3: one STOP for the oscillator's start (q33's test once more; cpubus.py nmi with a window of 20 ms and the
    analog ALE alone; NOT a set for bench.sh)"""
    return q33()


def q36():
    """Standby set, STOP (the bench request "set q36"): q33's test
    with MM = 07H, 17H, 37H (m = 0, 1, 3), one capture each through `cpubus.py nmi --scale 7e-4 --pos -5.6e-3`: the
    pin's edge and the first cycle in one window. NOT a set for bench.sh"""
    out = []
    for m in (0, 1, 3):
        t = C.custom(f'STOP, released by NMI, m = {m}', C.install(0, 'h{i}') + ([f'mov     0ff40h,#0{m << 4 | 7:02X}h'] if m else []) +
                     [db(0x00)] * 2 + ['mov     stbc,#02h'] + [db(0x00)] * 4 + ['mov     a,#57h', 'mov     !0CF00h,a'] +
                     (['mov     0ff40h,#07h'] if m else []) + ['br      !t{i}', 'h{i}:'] + MARK + ['reti'], psw=0x7000)
        t['trace'] = True
        t['regs'] = regs()
        out.append(t)
    return out


# ---- the last bench round (the bench request "Last-bench session") --------
def q49():
    """Point 1: HALT released by a vectored request with wait states (q35 / q37 S / q38 are all at m = 0). `MOV MM,#m7`
    (m = 0 ... 3; at m = 0 the write is there too: the same code), TM0 with MD0 = 24 ... 31 (the flag 6 states later
    each: every even state of the scan counter's 16) open at level 0, `MOV STBC,#01H`.
    V (0 - 31): IE = 1, the entry (the handler stores 5DH at D1F2H)     D (32 - 47): IE = 0, MD0 = 24, 25, 26, 27
    Probe set w17, NODRY=1. STBC is written with 01H only. Every test leaves MM = 07H, TM0 free running, TMIC0 masked"""
    out = []
    TM = C.TMIC0
    N = [db(0x00)]
    stop = ['mov     0ff80h,#00h', f'mov     {TM},#47h', 'mov     0ff72h,#00h', 'mov     0ffc0h,#47h']
    end = [f'mov     {TM},#47h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h', 'mov     0ff40h,#07h']
    h = ['h{i}:', f'mov     {TM},#47h', 'mov     a,#5dh', 'mov     !0d1f2h,a', 'reti']
    for psw, mds in ((0x7200, range(24, 32)), (0x7000, range(24, 28))):
        for m in range(4):
            for md in mds:
                out.append(tr(f'HALT, IE = {psw >> 9 & 1}, m = {m}, TM0 md={md} open at level 0',
                              [f'mov     0ff40h,#0{m << 4 | 7:02X}h', f'movw    0ff8ah,#0{md:04X}h', f'mov     {TM},#00h', 'mov     0ff80h,#80h'] +
                              N * 2 + ['mov     stbc,#01h'] + N * 8 + end, setup=stop + C.install(6, 'h{i}'), subs=h, psw=psw))
    for t in out:
        t['regs'] = regs()
    return out


def q51():
    """Point 3: the PSW's word read through the 01 prefix from internal RAM has 00H as its high byte (q42 18 - 23):
    which latch is the 00H. The block at FE00H holds no 00H byte around the instruction and the instruction is not
    at FE00H / FE01H: lead bytes (INC C = C2, INC B = C3: executed), the instruction, two bytes behind it, RET.
    W (0 - 11): ADDW AX,PSW (01 1D FE) with 2, 3, 4, 5 lead bytes (the prefix at FE02H ... FE05H) and three pairs of
       bytes behind it (C2 C3 / C3 C2 / 41 C2: INC C ; INC B / INC B ; INC C / SET1 CY ; INC C)
    S (12 - 15): SUBW AX,PSW (01 1E FE), 2 and 3 lead bytes, two pairs behind
    H (16 - 23): the byte forms on FFFFH (PSWH): XOR A,PSWH (01 9D FF) and ADD A,PSWH (01 98 FF), 2 and 3 lead bytes,
       C2 C3 / C3 C2 behind
    X (24 - 27): the same two byte forms on FFFFH from external code, NOP / INC C behind (the rule of external code
       has the word's high byte only)
    L (28 - 31): XOR A,PSWL (01 9D FE) with 2 ... 5 lead bytes: the control (the rule of q42 at other addresses)
    IE = 0 with bank 7 in every test (PSW = 7000H): PSWH = 70H"""
    out = []
    LEAD = [0xc2, 0xc3, 0xc2, 0xc3, 0xc2]
    PAIRS = (([0xc2, 0xc3], 'INC C ; INC B'), ([0xc3, 0xc2], 'INC B ; INC C'), ([0x41, 0xc2], 'SET1 CY ; INC C'))
    for n in (2, 3, 4, 5):
        for pb, pn in PAIRS:
            out.append(iram(f'IRAM {n} lead bytes ; ADDW AX,PSW (01 1D FE) ; {pn}', LEAD[:n] + [0x01, 0x1d, 0xfe] + pb))
    for n in (2, 3):
        for pb, pn in PAIRS[:2]:
            out.append(iram(f'IRAM {n} lead bytes ; SUBW AX,PSW (01 1E FE) ; {pn}', LEAD[:n] + [0x01, 0x1e, 0xfe] + pb))
    for name, op in (('XOR A,PSWH', 0x9d), ('ADD A,PSWH', 0x98)):
        for n in (2, 3):
            for pb, pn in PAIRS[:2]:
                out.append(iram(f'IRAM {n} lead bytes ; {name} (01 {op:02X} FF) ; {pn}', LEAD[:n] + [0x01, op, 0xff] + pb))
    for name, op in (('XOR A,PSWH', 0x9d), ('ADD A,PSWH', 0x98)):
        for nb, nn in ((0x00, 'NOP'), (0xc2, 'INC C')):
            out.append(tr(f'external {name} (01 {op:02X} FF) ; {nn} ; NOP x4', [db(0x01, op, 0xff), db(nb)] + [db(0x00)] * 4, psw=0x7000))
    for n in (2, 3, 4, 5):
        out.append(iram(f'IRAM {n} lead bytes ; XOR A,PSWL (01 9D FE) ; INC C ; INC B', LEAD[:n] + [0x01, 0x9d, 0xfe, 0xc2, 0xc3]))
    for t in out:
        t['regs'] = regs()
    return out


def q52():
    """Point 3, behind q51 (the bench request "set q52"): in q42 and q51 the block was called at FE00H,
    and in the 96 stored tests the instruction is the first of its snippet: "00H" / "the prefix's low address byte"
    are also the low byte of the last branch target every time. Here the target and the prefix's address differ
    and neither is xx00H.
    I (0 - 7): internal RAM, the block called at FE02H, FE03H, FE06H, FE07H (NOPs in front, not run), ADDW AX,PSW
       first at the target / behind one lead byte (INC C)
    E (8 - 15): external code, `BR $L ; L:` then k = 0 ... 3 lead bytes (INC C / INC B), then ADDW AX,PSW (01 1D FE) or
       SUBW AX,PSW (01 1E FE): the prefix is k bytes behind the last branch target"""
    out = []
    for p in (2, 3, 6, 7):
        for lead, ln in (([], ''), ([0xc2], 'INC C ; ')):
            out.append(iram(f'IRAM called at FE{p:02X}H: {ln}ADDW AX,PSW (01 1D FE) ; INC C ; INC B', lead + [0x01, 0x1d, 0xfe, 0xc2, 0xc3],
                            target=0xfe00 + p, pad=p))
    LEAD = [0xc2, 0xc3, 0xc2]
    for name, op in (('ADDW AX,PSW', 0x1d), ('SUBW AX,PSW', 0x1e)):
        for k in range(4):
            out.append(tr(f'external BR $L ; L: {k} lead bytes ; {name} (01 {op:02X} FE) ; INC C ; NOP x4',
                          ['br      $l{i}', 'l{i}:'] + [db(b) for b in LEAD[:k]] + [db(0x01, op, 0xfe), db(0xc2)] + [db(0x00)] * 4, psw=0x7000))
    for t in out:
        t['regs'] = regs()
    return out


def q53():
    """Point 3, behind q52 (the bench request "set q53"). q52: from internal RAM the word read's high
    byte was 02H, 03H, 02H, 03H for a block called at FE02H, FE03H, FE06H, FE07H (00H at FE00H); from external code
    14H in all eight tests, the low byte of the snippet's own address (where the harness's RETI went), whatever lay
    between. Which bits of the target, and which branches count:
    I (0 - 9): internal RAM, ADDW AX,PSW first at the target FE01H, 04H, 05H, 08H, 09H, 0CH, 10H, 11H, 14H, 18H
    A (10, 11): external, `BR !L ; L:` (the target from the instruction bytes), 0 / 1 lead bytes
    C (12, 13): external, `CALL !S` ; S: 0 / 1 lead bytes ; ADDW AX,PSW ; RET
    R (14, 15): external, `CALL !S` (S: RET), then 0 / 1 lead bytes ; ADDW AX,PSW: behind a RET
    D (16 - 18): external, `BR $L ; L:` then a word read in front: CMPW AX,FE34H (internal RAM) / PUSH AX ; POP AX
       (the stack) / CMP A,!D104H (one byte, external)"""
    out = []
    for p in (0x01, 0x04, 0x05, 0x08, 0x09, 0x0c, 0x10, 0x11, 0x14, 0x18):
        out.append(iram(f'IRAM called at FE{p:02X}H: ADDW AX,PSW (01 1D FE) ; INC C ; INC B', [0x01, 0x1d, 0xfe, 0xc2, 0xc3], target=0xfe00 + p, pad=p))
    ADDW = [db(0x01, 0x1d, 0xfe), db(0xc2)]
    N4 = [db(0x00)] * 4
    for k in (0, 1):
        out.append(tr(f'external BR !L ; L: {k} lead bytes ; ADDW AX,PSW ; INC C ; NOP x4', ['br      !l{i}', 'l{i}:'] + [db(0xc2)] * k + ADDW + N4, psw=0x7000))
    for k in (0, 1):
        out.append(tr(f'external CALL !S ; NOP x4 / S: {k} lead bytes ; ADDW AX,PSW ; INC C ; RET', ['call    !u{i}'] + N4,
                      subs=['u{i}:'] + [db(0xc2)] * k + ADDW + ['ret'], psw=0x7000))
    for k in (0, 1):
        out.append(tr(f'external CALL !S (S: RET) ; {k} lead bytes ; ADDW AX,PSW ; INC C ; NOP x4', ['call    !u{i}'] + [db(0xc2)] * k + ADDW + N4,
                      subs=['u{i}:', 'ret'], psw=0x7000))
    for name, pre in (('CMPW AX,FE34H', [db(0x1f, 0x34)]), ('PUSH AX ; POP AX', ['push    ax', 'pop     ax']), ('MOV A,!D1E0H', ['mov     a,!0d1e0h'])):
        out.append(tr(f'external BR $L ; L: {name} ; ADDW AX,PSW ; INC C ; NOP x4', ['br      $l{i}', 'l{i}:'] + pre + ADDW + N4, psw=0x7000))
    for t in out:
        t['regs'] = regs()
    return out


# ---- the noise remover on INTE2 (point 1 of the bench request) --------
def q54():
    """Point 1: the noise remover on INTE2 (CPU pin 20). The bench host's GPIO17 -> BC548 holds the pin LOW from before
    the load; `cpubus.py nmi --turns` releases it for a short time (a HIGH pulse: the pull-up's RC rise behind the
    transistor's storage time, the transistor's fast fall) and, GAP us later, for a long time (the pulse that ends the
    test when the short one made no request). INTM = 40H: ES2 = 1, the rising edge. NOT a set for bench.sh.
    0: HALT, IE = 1, EXIC2 = 00H (open at level 0; the write clears the scan counter): the handler (RAM jump table
       entry 3, vector 0008H) writes the marker; the release shows the request's state as q40 did
    1: the control: IE = 0, EXIC2 = 40H (masked), a loop `BF EXIC2.7,$L` (the flag read by software); the marker
       behind the loop. Every test leaves INTM = 00H, EXIC2 = 47H, entry 3 = RETI"""
    out = []
    h = ['h{i}:'] + MARK + ['mov     0ffcch,#47h', 'reti']
    back = ['mov     0ff48h,#00h', 'mov     0ffcch,#47h', 'mov     a,#57h', 'mov     !0CF09h,a']
    t = C.custom('INTE2 rising edge, HALT, IE = 1, EXIC2 open at level 0', C.install(3, 'h{i}') +
                 ['mov     0ff48h,#40h', 'mov     0ffcch,#00h'] + [db(0x00)] * 2 + ['mov     stbc,#01h'] + [db(0x00)] * 4 +
                 back + ['br      !t{i}'] + h, psw=0x7200)
    t['trace'] = True
    out.append(t)
    t = C.custom('INTE2 rising edge, IE = 0, EXIC2 masked, the flag polled', ['mov     0ff48h,#40h', 'mov     0ffcch,#40h', 'l{i}:',
                 'bf      0ffcch.7,$l{i}'] + MARK + back + ['br      !t{i}'], psw=0x7000)
    t['trace'] = True
    out.append(t)
    for t in out:
        t['regs'] = regs()
    return out


def q55():
    """Point 2: the three rules of the unanswered read of FFFEH / FFFFH (m3.psw_read), on what q51 - q53 left. The
    word form ADDW AX,PSW (01 1D FE) everywhere; the observable is AX (acc.py resreg).
    S (0 - 5): the stack byte moved with the code in internal RAM: 1 ... 20 NOPs in front of the call (the pushed
       return address's low byte 2CH ... 3FH; it was 2BH in every test so far), called at FE0FH / FE1FH
    T (6 - 11): targets beyond FE18H: the block copied to FE30H / FE50H, called at FE33H, 3CH, 45H, 4EH, 56H, 5AH
    E (12, 13): a stack word behind an entry: BRK from external code / from internal RAM; the read first in the
       (external) handler
    U (14, 15): behind PUSHU AX / PUSHU AX ; POPU AX (external code; UP = D130H)
    D (16, 17): a 16-bit read of external RAM in front (MOVW AX,!D104H); the same behind a CALL's push. (09 80 04 D1 is
       the uPD78312A's MOVW AX,!addr16, absent on the uPD78312 (NEC IEU-1265D Table 1-2), whose chip runs these bytes as
       its own row (docs/upd78312/open-questions.md 9); written as the bytes that ran, since the assembler refuses the
       form for cpu 78310)
    M (18): behind MOVM [DE+],A with C = 2 (a string)
    (The internal ROM is not one of the places: no test runs code there that reads the PSW through the 01 prefix.)"""
    out = []
    ADDW = [0x01, 0x1d, 0xfe, 0xc2]
    A = [db(0x01, 0x1d, 0xfe), db(0xc2)]
    MOVW_A_D104 = db(0x09, 0x80, 0x04, 0xd1)        # the uPD78312A's MOVW AX,!D104H, as it ran (see D above)
    N4 = [db(0x00)] * 4
    for k, p in ((1, 0x0f), (4, 0x0f), (8, 0x0f), (8, 0x1f), (16, 0x1f), (20, 0x0f)):
        out.append(iram(f'IRAM called at FE{p:02X}H behind {k} NOPs: ADDW AX,PSW ; INC C', ADDW, target=0xfe00 + p, pad=p,
                        pre=[db(0x00)] * k))
    for p in (0x33, 0x3c, 0x45, 0x4e, 0x56, 0x5a):       # (FE30H - FE4FH: the harness's saddr test area, data only;
        at = 0xfe30 if p < 0x50 else 0xfe50              # from FE60H on the harness's own bytes: a copy there breaks it)
        out.append(iram(f'IRAM at FE{at & 0xff:02X}H called at FE{p:02X}H: ADDW AX,PSW ; INC C', ADDW, target=0xfe00 + p,
                        pad=p - (at & 0xff), at=at))
    h = ['h{i}:'] + A + ['reti']
    out.append(tr('external BRK ; the handler: ADDW AX,PSW ; INC C ; RETI', ['brk'] + N4, setup=C.install(17, 'h{i}'), subs=h,
                  psw=0x7000))
    out.append(iram('IRAM BRK ; NOP x2 ; the (external) handler: ADDW AX,PSW ; INC C ; RETI', [0x5e, 0x00, 0x00],
                    setup=C.install(17, 'h{i}'), subs=h))
    out.append(tr('external PUSHU AX ; ADDW AX,PSW ; INC C ; NOP x4', ['movw    up,#0d130h', 'pushu   ax'] + A + N4, psw=0x7000))
    out.append(tr('external PUSHU AX ; POPU AX ; ADDW AX,PSW ; INC C ; NOP x4', ['movw    up,#0d130h', 'pushu   ax', 'popu    ax'] + A + N4,
                  psw=0x7000))
    out.append(tr('external MOVW AX,!D104H ; ADDW AX,PSW ; INC C ; NOP x4', [MOVW_A_D104] + A + N4, psw=0x7000))
    out.append(tr('external CALL !S ; S: MOVW AX,!D104H ; ADDW AX,PSW ; INC C ; RET', ['call    !u{i}'] + N4,
                  subs=['u{i}:', MOVW_A_D104] + A + ['ret'], psw=0x7000))
    out.append(tr('external MOVM [DE+],A (C = 2, DE = D120H) ; ADDW AX,PSW ; INC C ; NOP x4',
                  ['movw    de,#0d120h', 'mov     c,#2', 'movm    [de+],a'] + A + N4, psw=0x7000))
    for t in out:
        t['regs'] = regs()
    return out


def q32():
    """HALT (the bench request "Macro-service session: sets q32 / q33").
    `MOV STBC,#01H` (HLT; CK1-0 = 00 as the monitor has them: fCLK = 6 MHz) with TM0 (MD0 = 20: an underflow 126
    states behind its start) as the way out. Probe set w17. NODRY=1: the emulator's HALT is not what is tested.
    0: IE = 1, TMIC0 open at level 7: the entry releases it       1: the same at level 0
    2: IE = 0, TMIC0 open: released, the instruction behind the STBC write runs, no entry (manual Table 6-2)
    3: macro service (channel 7, MM -> D108H, MSC = 2), TMIC0 open: a transfer and HALT again, then the transfer
       that counts MSC to 0 and the entry"""
    out = []
    TM = C.TMIC0
    N = [db(0x00)]
    stop = ['mov     0ff80h,#00h', f'mov     {TM},#47h']
    end = [f'mov     {TM},#47h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h']
    h = ['h{i}:', f'mov     {TM},#47h', 'reti']
    halt = ['mov     stbc,#01h']
    for pr in (7, 0):
        out.append(tr(f'HALT, IE = 1, TM0 md=20 open at level {pr}', ['movw    0ff8ah,#00014h', f'mov     {TM},#0{pr:02X}h', 'mov     0ff80h,#80h'] +
                      N * 2 + halt + N * 8 + end, setup=stop + C.install(6, 'h{i}'), subs=h, psw=0x7200))
    out.append(tr('HALT, IE = 0, TM0 md=20 open at level 7', ['movw    0ff8ah,#00014h', f'mov     {TM},#07h', 'mov     0ff80h,#80h'] +
                  N * 2 + halt + N * 8 + end, setup=stop + C.install(6, 'h{i}'), subs=h, psw=0x7000))
    out.append(tr('HALT, IE = 1, TM0 md=20 in macro service (MSC = 2), open at level 7',
                  ['movw    0ff8ah,#00014h', f'mov     {TM},#27h', 'mov     0ff80h,#80h'] + N * 2 + halt + N * 8 + end,
                  setup=stop + ['movw    0feech,#0D108h', 'mov     0feeeh,#02h', 'mov     0feefh,#040h', 'mov     0ffcfh,#017h'] +
                  C.install(6, 'h{i}'), subs=h, psw=0x7200))
    for t in out:
        t['regs'] = regs()
    return out


def q33():
    """STOP: `MOV STBC,#02H`, released by the falling edge on NMI from the bench host
    (cpubus.py nmi; NOT a set for bench.sh). The NMI handler (RAM jump table entry 0) writes the marker; behind the
    return the code puts the table entry back (RETI) and ends. WDM = 00H (never written by the monitor): the
    watchdog timer counts 256 periods of fCLK / 2^7 before the CPU clock runs again (manual 6-8): 5.5 ms."""
    t = C.custom('STOP, released by NMI', C.install(0, 'h{i}') + [db(0x00)] * 2 + ['mov     stbc,#02h'] + [db(0x00)] * 4 +
                 ['mov     a,#57h', 'mov     !0CF00h,a', 'br      !t{i}', 'h{i}:'] + MARK + ['reti'], psw=0x7000)
    t['trace'] = True
    t['regs'] = regs()
    return [t]


def q29():
    """NMI (the bench request, "Acceptance session, NMI"): the code waits in a loop with IE = 0 until the
    NMI handler (RAM jump table entry 0) has written the marker and cleared a flag; the falling edge on the NMI pin
    comes from the bench host's GPIO (cpubus.py nmi). NOT a set for bench.sh: the emulator's dry run has no NMI and
    would wait for ever. The loop's instruction decides how long the entry can be held off: NOP (3 states), MULU
    (18), ROR A,7 (25)."""
    out = []
    for name, fill in (('NOP x8', [db(0x00)] * 8), ('MULU x4', [db(0x05, 0x08)] * 4), ('ROR A,7 x4', [db(0x30, 0x79)] * 4)):
        t = C.custom(f'NMI, IE = 0, loop of {name}', C.install(0, 'h{i}') + ['mov     0fe40h,#01h', 'l{i}:'] + fill +
                     ['bt      0fe40h.0,$l{i}', 'mov     a,#57h', 'mov     !0CF00h,a', 'br      !t{i}', 'h{i}:'] + MARK +
                     ['clr1    0fe40h.0', 'reti'], psw=0x7000)
        t['trace'] = True
        t['regs'] = regs()
        out.append(t)
    return out


def q18r():
    """q18 again (the same tests) for the probe set w17: the pulse request (ALE analog) and the check of
    the capture path on the bench host"""
    return q18()


PULSE_TESTS = list(range(12, 24)) + list(range(126, 152)) + list(range(240, 244)) + list(range(286, 298))


def q18s():
    """the 54 tests of q18 named in the pulse request (register-addressed rows), second repeat with the
    probe set w17 (the first is in q18r); the index in this set is the position in PULSE_TESTS"""
    t = q18()
    return [t[i] for i in PULSE_TESTS]


def q18t():
    """as q18s: the third repeat"""
    return q18s()


def q56():
    """Follow-up of the INTE2 session (point 1): the PSW latch (M.dl, m3.DL_SRC) on
    loads and stores through [rp], where the rule "every cycle addressed through AD" was a prediction. The read is
    ADDW AX,PSW (01 1D FE) right behind the instruction tested; the observable is AX (acc.py resreg). Every value is
    set by the test so that no two candidates are equal: the memory byte 95H, A = 6AH (X = 00H), the operand at
    D1C6H (external) or FE46H (internal, the harness's saddr test area); the pointer of [saddrp] at FE40H; HL = D1C0H
    for [HL+06H]. The set-up (before the marker) is addressed from the instruction bytes only (MOV !addr16,A, MOV
    saddr,#byte, MOVW rp,#word): by the rule it leaves the latch as the harness's RETI left it.
    X (0 - 8), external code: MOV A,[HL] / MOV [HL],A (HL external), MOV A,[DE] / MOV [DE],A (DE = FE46H, internal),
       XCH A,[HL], MOV A,[HL+06H], MOV A,[FE40H] (the pointer read is not AD, the data read is), the controls MOV
       FE46H,A / MOV A,FE46H
    I (9 - 11), internal RAM, called at FE17H (the AND with the target's 17H on top): MOV A,[HL] / MOV [HL],A (HL =
       D1C6H), MOV A,[HL] with HL = FE46H"""
    out = []
    A = [db(0x01, 0x1d, 0xfe), db(0xc2)]
    N4 = [db(0x00)] * 4
    EXT = ['mov     a,#95h', 'mov     !0d1c6h,a', 'movw    ax,#6a00h']
    INT = ['mov     0fe46h,#95h', 'movw    ax,#6a00h']
    for name, setup, op in (
            ('MOV A,[HL], HL = D1C6H', EXT + ['movw    hl,#0d1c6h'], [db(0x5d)]),
            ('MOV [HL],A, HL = D1C6H', EXT + ['movw    hl,#0d1c6h'], [db(0x55)]),
            ('MOV A,[DE], DE = FE46H', INT + ['movw    de,#0fe46h'], [db(0x5c)]),
            ('MOV [DE],A, DE = FE46H', INT + ['movw    de,#0fe46h'], [db(0x54)]),
            ('XCH A,[HL], HL = D1C6H', EXT + ['movw    hl,#0d1c6h'], [db(0x16, 0x54)]),
            ('MOV A,[HL+06H], HL = D1C0H', EXT + ['movw    hl,#0d1c0h'], [db(0x06, 0x20, 0x06)]),
            ('MOV A,[FE40H] (pointer D1C6H)', EXT + ['movw    0fe40h,#0d1c6h'], [db(0x18, 0x40)]),
            ('MOV FE46H,A (control)', INT, [db(0x22, 0x46)]),
            ('MOV A,FE46H (control)', INT, [db(0x20, 0x46)])):
        out.append(tr(f'external {name} ; ADDW AX,PSW ; INC C ; NOP x4', op + A + N4, setup=setup, psw=0x7000))
    ADDW = [0x01, 0x1d, 0xfe, 0xc2]
    for name, hl, op, pre in (('MOV A,[HL], HL = D1C6H', 0xd1c6, 0x5d, EXT), ('MOV [HL],A, HL = D1C6H', 0xd1c6, 0x55, EXT),
                              ('MOV A,[HL], HL = FE46H', 0xfe46, 0x5d, INT)):
        out.append(iram(f'IRAM called at FE17H: {name} ; ADDW AX,PSW ; INC C', [op] + ADDW, target=0xfe17, pad=0x17, hl=hl,
                        pre=pre))
    for t in out:
        t['regs'] = regs()
    return out


def q56r():
    """q56 again (the same tests): do the bytes of the loads repeat from run to run"""
    return q56()


Q57_DE = 0xd1c8                                         # the store that sets the latch in front of every test (external)


def q57_one(name, setup, op, s=0xff, nops=0, store=True):
    """one q57 test: setup (before the marker: X = 00H, HL / DE, the loaded byte); behind the marker MOV A,#s ; MOV
    [DE],A (DE = D1C8H: a store through [rp], which loads the latch with s: q56 tests 1, 3) ; MOV A,#6AH ; op ; nops
    NOPs ; ADDW AX,PSW ; INC C ; NOP x4. store=False: q56's form (no store in front, the latch as the harness's RETI
    left it)"""
    pre = [f'mov     a,#0{s:02X}h', 'mov     [de],a', 'mov     a,#6ah'] if store else []
    body = pre + op + [db(0x00)] * nops + [db(0x01, 0x1d, 0xfe), db(0xc2)] + [db(0x00)] * 4
    return tr(name, body, setup=['movw    ax,#0000h', f'movw    de,#0{Q57_DE:04X}h'] + setup, psw=0x7000)


def q57():
    """The pointer / reset session's request (the bench request, "set q57"): what the PSW read's high byte (M.dl) is
    behind a load, one input moved at a time. The read is ADDW AX,PSW (01 1D FE) as in q56; X = 00H, so AX's high
    byte minus A behind the instruction is the latch (acc.py resreg). Every test sets the latch first with a store
    through [rp] (MOV [DE],A, DE = D1C8H, the byte s = FFH unless the test moves it), then A = 6AH, then the
    instruction tested. The loaded byte is written in the set-up (before the marker); what the set-up does to the
    latch does not matter: the store behind the marker loads it.
    B  (0):      q56 test 0 as it was (no store in front: the bridge to q56)
    L  (1 - 6):  MOV A,[HL], HL = D1C6H, the loaded byte 00H, FFH, 01H, 80H, 55H, AAH
    A  (7 - 12): MOV A,[HL], the byte 95H, HL = D1C6H (the anchor), D1C7H, D139H, FE46H, FE47H, FE39H
    S  (13, 14): the anchor with the store's byte s = 00H, 6AH
    F  (15 - 17): no load: MOV !D1C6H,A / MOV FE46H,A / MOV !FE46H,A (the 16-bit form at an internal address) with
                 A = 6AH directly in front of the read
    N  (18, 19): the anchor with 1 / 4 NOPs between the load and the read
    Every test twice: 0 - 19, then 20 - 39 the same (the second pass)."""
    out = []
    LD = [db(0x5d)]                                     # MOV A,[HL]

    def put(a, b):                                      # the loaded byte b at a (before the marker)
        return ['mov     a,#0{:02X}h'.format(b), f'mov     !0{a:04X}h,a' if a < 0xfe00 else f'mov     0{a:04X}h,a']
    out.append(tr('B: external MOV A,[HL], HL = D1C6H (95H) ; ADDW AX,PSW ; INC C ; NOP x4 (q56 test 0)',
                  [db(0x5d), db(0x01, 0x1d, 0xfe), db(0xc2)] + [db(0x00)] * 4,
                  setup=['mov     a,#95h', 'mov     !0d1c6h,a', 'movw    ax,#6a00h', 'movw    hl,#0d1c6h'], psw=0x7000))
    for b in (0x00, 0xff, 0x01, 0x80, 0x55, 0xaa):
        out.append(q57_one(f'L: s FFH ; MOV A,[HL], HL = D1C6H ({b:02X}H) ; ADDW AX,PSW', put(0xd1c6, b) + ['movw    hl,#0d1c6h'], LD))
    for a in (0xd1c6, 0xd1c7, 0xd139, 0xfe46, 0xfe47, 0xfe39):
        out.append(q57_one(f'A: s FFH ; MOV A,[HL], HL = {a:04X}H (95H) ; ADDW AX,PSW', put(a, 0x95) + [f'movw    hl,#0{a:04X}h'], LD))
    for s in (0x00, 0x6a):
        out.append(q57_one(f'S: s {s:02X}H ; MOV A,[HL], HL = D1C6H (95H) ; ADDW AX,PSW', put(0xd1c6, 0x95) + ['movw    hl,#0d1c6h'],
                           LD, s=s))
    for name, op in (('MOV !D1C6H,A', ['mov     !0d1c6h,a']), ('MOV FE46H,A', [db(0x22, 0x46)]),
                     ('MOV !FE46H,A', ['mov     !0fe46h,a'])):
        out.append(q57_one(f'F: s FFH ; A = 6AH ; {name} ; ADDW AX,PSW', [], op))
    for k in (1, 4):
        out.append(q57_one(f'N: s FFH ; MOV A,[HL], HL = D1C6H (95H) ; NOP x{k} ; ADDW AX,PSW', put(0xd1c6, 0x95) +
                           ['movw    hl,#0d1c6h'], LD, nops=k))
    out = out + [dict(t, mn='2: ' + t['mn']) for t in out]
    for t in out:
        t['regs'] = regs()
    return out


def q58():
    """The w17 slot's request (the bench request, "set q58"): the PSW latch as a function of one input at a time,
    on q57's frame (q57_one: X = 00H; behind the marker MOV A,#s ; MOV [DE],A (D1C8H) ; MOV A,#6AH ; the
    instruction ; ADDW AX,PSW). The latch is AX's high byte minus A behind the instruction.
    E  (0 - 11):  s moved alone in front of the external load MOV A,[HL] (D1C6H = 95H): 01H, 02H, 04H ... 80H, FEH,
                  7FH, 14H, 15H
    I  (12 - 15): s in front of the internal load MOV A,[HL] (FE46H = 95H): 00H, 55H, AAH, 15H
    W  (16 - 20): MOV !D1C6H,A with A = 00H, FFH, 55H, AAH, 02H over s = FFH
    V  (21, 22):  MOV !D1C6H,A with A = FFH under s = 00H, 55H
    M  (23):      the marker alone: SEL RB7 (its end) directly in front of the internal load MOV A,[HL] (FE46H)
    Added for the pairs of readings the request alone does not separate (the machine's open findings, "q58"):
    X1 (24):      the marker ; MOV A,#6AH ; the internal load (the SEL directly in front of the load, or not)
    X2 (25):      the marker ; MOV A,#6AH ; the external load (q56 test 0 with one instruction between)
    X3 (26):      s = FFH ; MOV A,#6AH ; SEL RB7 ; the external load (a SEL directly in front, with s known)
    X4 (27, 28):  the saddr load MOV A,FE46H behind s = FFH, 15H (q56 test 8 had 04H behind the marker)
    X5 (29):      internal RAM called at FE17H: MOV [HL],A (D1C6H) with A = FFH (q56 test 10 had 2AH from 6AH)
    Every test twice: 0 - 29, then 30 - 59 the same (the second pass)."""
    out = []
    LD = [db(0x5d)]                                     # MOV A,[HL]
    EXT = ['mov     a,#95h', 'mov     !0d1c6h,a', 'movw    hl,#0d1c6h']
    INT = ['mov     a,#95h', 'mov     0fe46h,a', 'movw    hl,#0fe46h']
    for s in (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0xfe, 0x7f, 0x14, 0x15):
        out.append(q57_one(f'E: s {s:02X}H ; MOV A,[HL], HL = D1C6H (95H) ; ADDW AX,PSW', EXT, LD, s=s))
    for s in (0x00, 0x55, 0xaa, 0x15):
        out.append(q57_one(f'I: s {s:02X}H ; MOV A,[HL], HL = FE46H (95H) ; ADDW AX,PSW', INT, LD, s=s))
    for a in (0x00, 0xff, 0x55, 0xaa, 0x02):
        out.append(q57_one(f'W: s FFH ; A = {a:02X}H ; MOV !D1C6H,A ; ADDW AX,PSW', [], [f'mov     a,#0{a:02X}h', 'mov     !0d1c6h,a']))
    for s in (0x00, 0x55):
        out.append(q57_one(f'V: s {s:02X}H ; A = FFH ; MOV !D1C6H,A ; ADDW AX,PSW', [], ['mov     a,#0FFh', 'mov     !0d1c6h,a'], s=s))
    out.append(q57_one('M: marker (SEL RB7) ; MOV A,[HL], HL = FE46H (95H) ; ADDW AX,PSW', INT + ['movw    ax,#6a00h'], LD, store=False))
    out.append(q57_one('X1: marker ; MOV A,#6AH ; MOV A,[HL], HL = FE46H (95H) ; ADDW AX,PSW', INT, ['mov     a,#6ah'] + LD, store=False))
    out.append(q57_one('X2: marker ; MOV A,#6AH ; MOV A,[HL], HL = D1C6H (95H) ; ADDW AX,PSW', EXT, ['mov     a,#6ah'] + LD, store=False))
    out.append(q57_one('X3: s FFH ; MOV A,#6AH ; SEL RB7 ; MOV A,[HL], HL = D1C6H (95H) ; ADDW AX,PSW', EXT, ['sel     rb7'] + LD))
    for s in (0xff, 0x15):
        out.append(q57_one(f'X4: s {s:02X}H ; MOV A,FE46H (95H) ; ADDW AX,PSW', INT, [db(0x20, 0x46)], s=s))
    t = iram('X5: IRAM called at FE17H: MOV [HL],A, HL = D1C6H, A = FFH ; ADDW AX,PSW ; INC C', [0x55, 0x01, 0x1d, 0xfe, 0xc2],
             target=0xfe17, pad=0x17, hl=0xd1c6, pre=['mov     a,#95h', 'mov     !0d1c6h,a', 'movw    ax,#0ff00h'])
    out.append(t)
    out = out + [dict(t, mn='2: ' + t['mn']) for t in out]
    for t in out:
        t['regs'] = regs()
    return out


SETS = {'q58': q58, 'q57': q57,'q56r': q56r, 'q56': q56, 'q55': q55, 'q54': q54, 'q53': q53, 'q52': q52, 'q51': q51, 'q49': q49, 'q48': q48, 'q47b': q47b, 'q47': q47, 'q46': q46, 'q45': q45, 'q44': q44, 'q44w': q44w, 'q43': q43, 'q42': q42, 'q40': q40, 'q40cand': q40cand, 'q39': q39, 'q38': q38, 'q37': q37, 'q36': q36, 'q35': q35, 'q34': q34, 'q34cand': q34cand, 'q33': q33, 'q32': q32, 'q31': q31, 'q31cand': q31cand, 'q30': q30, 'q30cand': q30cand, 'q29': q29, 'q28': q28, 'q27': q27, 'q18': q18, 'q18r': q18r, 'q18s': q18s, 'q18t': q18t, 'q24': q24, 'q25': q25, 'q26': q26, 'q19': q19, 'q20': q20, 'q21': q21, 'q22': q22, 'q23': q23, 'q1': q1, 'q1b': q1b, 'q4': q4, 'q13': q13, 'qx': qx, 'q6': q6, 'q6b': q6b, 'q6c': q6c, 'q13b': q13b, 'q13c': q13c, 'q16': q16, 'q11': q11, 'q12': q12, 'q7b': q7b, 'q9': q9, 'q10': q10, 'q17': q17}


def main():
    for name in (sys.argv[2:] if sys.argv[1:2] == ['--list'] else sys.argv[3:]):
        if name not in SETS:
            sys.exit(f'{name}: no set of this program')
    if sys.argv[1:2] == ['--list']:                 # bench.py --list SET: the set's tests with their numbers, as the
        for name in sys.argv[2:]:                   # generator orders them (for the prediction tables)
            for i, t in enumerate(SETS[name]()):
                print(f'{name} {i:3d}  {t["mn"]}')
        return
    pat = json.load(open(sys.argv[1]))['pat']
    out = sys.argv[2]
    import glob
    import os
    for name in sys.argv[3:] or SETS:
        tests = SETS[name]()
        path = f'{out}/{name}_trace.json'
        new = {'pat': pat, 'tests': tests}
        # a set that has captures keeps its tests: the captures are read with them (names, code, registers)
        if os.path.exists(path) and glob.glob(f'{out}/{name}/test_*.npz') and json.load(open(path)) != json.loads(json.dumps(new)):
            sys.exit(f'{name}: {path} has captures and the tests generated now differ from it; give the changed set a new name')
        json.dump(new, open(path, 'w'))
        print(f'{name}: {len(tests)} tests')


if __name__ == '__main__':
    main()
