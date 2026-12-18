#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Sequencer step 2 (hdl/upd78312/seqmodel/README.md): repeated blocks of the classes not modelled yet, for the timer
(8 and 24 copies; the difference removes the overhead) and the bus (8 copies after the marker write, probe set w15).

  step2.py tests2.json timing.json outdir     writes outdir/s2_time.json and outdir/s2_trace.json

Classes: PUSH / POP lists, PUSH / POP PSW, CALL / RET, PUSH PSW + CALL / RETI, string instructions with C = 4 (pointers
into D400-D5FF), code in internal RAM (block copied to FE00 and called), PSW through the sfr forms.
"""
import copy
import json
import sys

sys.path.insert(0, __file__.rsplit('/', 1)[0])
import campaign as C
import itest

MARK = C.MARK
TM0A, TM0B = C.TM0A, C.TM0B


def db(bs):
    return f'db      {", ".join(f"0{b:02X}h" for b in bs)}'


def blocks():
    """name -> (setup lines, one copy (asm lines), subroutines after the block (asm lines with {i}))"""
    out = {}
    for mask in (0x01, 0x03, 0x0f, 0xff):
        out[f'PUSH/POP {mask:02X}'] = ([], [db([0x35, mask, 0x34, mask])], [])
    out['PUSH/POP PSW'] = ([], [db([0x49, 0x48])], [])
    out['CALL/RET'] = ([], ['call    !r{i}'], ['r{i}:    ret'])
    out['PUSH PSW, CALL/RETI'] = ([], [db([0x49]), 'call    !r{i}'], ['r{i}:    reti'])
    ptr = ['movw    de,#0d400h', 'movw    hl,#0d500h']
    for name, op in (('MOVBK', 0x20), ('XCHBK', 0x21), ('MOVM', 0x00), ('XCHM', 0x01)):
        out[f'{name} C=4'] = (ptr, ['mov     c,#4', db([0x15, op])], [])
    return out


IRAM = {'NOP': [0x00], 'MOV A,X': [0xd0], 'ADD A,#11H': [0xa8, 0x11], 'BR $': [0x14, 0x00], 'MOVW AX,#1234H': [0x60, 0x34, 0x12]}
PSW_FORMS = ['01 6E FE D2', '01 9D FE', '08 7F FE', '08 8D FE', '08 2C FE', '01 1D FE']


def code(setup, one, subs, n, trace):
    c = list(setup) + (MARK if trace else TM0A) + one * n + ([] if trace else TM0B) + ['br      !t{i}'] + subs
    return c


def main():
    pat = json.load(open(sys.argv[1]))['pat']
    timing = json.load(open(sys.argv[2]))
    out = sys.argv[3]
    tim, tr = [], []
    for name, (setup, one, subs) in blocks().items():
        for n in (8, 24):
            tim.append(C.custom(name, code(setup, one, subs, n, False), block=n, psw=0x7000))
        tr.append(C.custom(name, code(setup, one, subs, 8, True), psw=0x7000, trace=True))
    for name, kb in IRAM.items():
        tr.append(C.custom(f'IRAM {name} x8', MARK + C.call_code(0xfe00, kb, 8), trace=True))
    forms = {}
    for t in timing['tests'][1:]:
        forms.setdefault(itest.describe(t).split('  ')[0].strip(), t)
    for d in PSW_FORMS:
        if d in forms:
            u = copy.deepcopy(forms[d])
            u['trace'] = True
            u['block'] = 8
            tr.append(u)
        else:
            print('missing form', d)
    json.dump({'pat': pat, 'tests': tim}, open(f'{out}/s2_time.json', 'w'))
    json.dump({'pat': pat, 'tests': tr}, open(f'{out}/s2_trace.json', 'w'))
    print(f's2_time {len(tim)}, s2_trace {len(tr)} tests')


if __name__ == '__main__':
    main()
