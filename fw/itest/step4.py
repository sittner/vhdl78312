#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Sequencer step 4 (hdl/upd78312/seqmodel/README.md): the open questions that may show more of the implementation.

  step4.py tests2.json outdir     writes outdir/s4_res.json (result dumps), s4_time.json (timer), s4_trace.json (bus)

Result dumps:
  IRQ FLAGS       the interrupt request flags (bit 7 of FFC0-FFE2, even addresses) before / after starting TM0 as the
                  timing harness does, and a control without TM0: which request makes DI / EI one state longer
  09 8x / 9x      MOVW rp,!abs on the uPD78310A/312A; what the plain uPD78312 does with these bytes
  PSW via 01      XOR / ADD A,PSWL through the 01 sfr forms (A = 0): the byte returned, with different following bytes
Bus traces (and timer blocks where they repeat):
  BRKCS after k NOPs / after MULU   RETCS's early refetch against the queue state at the BRKCS
  09 80 / 09 90 single              the bus cycles of the undocumented forms
  timer interrupt TPF = 0 / 1       the vector read with the tables at 8000H
  CMPBKE / CMPBKNE / CMPME / CMPMNE  compare strings with C = 4 and data that compares all 4 elements
  CALL / RET with m = 1             the prefetch after a return with a wait state
"""
import json
import sys

sys.path.insert(0, __file__.rsplit('/', 1)[0])
import campaign as C

CCW = '0ff4eh'
IC = [0xffc0 + 2 * k for k in range(18)]          # FFC0 ... FFE2


def db(bs):
    return f'db      {", ".join(f"0{b:02X}h" for b in bs)}'


def read_ic(base):
    out = []
    for k, a in enumerate(IC):
        out += [f'mov     a,0{a:04X}h', f'mov     !0{base + k:04X}h,a']
    return out


def tm0_start():
    return ['movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h']


def res_tests():
    res = []
    res.append(C.custom('IRQ FLAGS TM0', read_ic(0xd100) + tm0_start() + [db([0])] * 200 + read_ic(0xd114), psw=0x7000))
    res.append(C.custom('IRQ FLAGS no TM0', read_ic(0xd100) + [db([0])] * 200 + read_ic(0xd114), psw=0x7000))
    for b1 in (0x80, 0x87, 0x90, 0x97):
        res.append(C.custom(f'09 {b1:02X} 10 D1', [db([0x09, b1, 0x10, 0xd1])] + [db([0])] * 4, psw=0x7000))
    for name, op in (('XOR A,PSWL', [0x01, 0x9d, 0xfe]), ('ADD A,PSWL', [0x01, 0x98, 0xfe])):
        for nxt, nb in (('NOP', [0x00, 0x00, 0x00]), ('MOV B,#A5H', [0xbb, 0xa5]), ('MOV C,#3CH', [0xba, 0x3c])):
            res.append(C.custom(f'{name} then {nxt}', ['mov     a,#0'] + [db(op), db(nb)] + [db([0])] * 3, psw=0x7000))
    return res


def blocks():
    """name -> (setup, one copy, teardown, subroutines)"""
    out = {}
    for k in range(4):
        out[f'NOP x{k}, BRKCS RB5'] = (['movw    0fea4h,#h{i}'], [db([0x00] * k + [0x05, 0xdd])] if k else [db([0x05, 0xdd])],
                                      [], ['h{i}:    retcs   !h{i}'])
    out['MULU, BRKCS RB5'] = (['movw    0fea4h,#h{i}'], [db([0x05, 0x08, 0x05, 0xdd])], [], ['h{i}:    retcs   !h{i}'])
    fill = ['movw    de,#0d400h', 'mov     a,#5ah', 'mov     c,#16', db([0x15, 0x00]),     # D400.. = 5A (MOVM)
            'movw    de,#0d500h', 'mov     a,#0a5h', 'mov     c,#16', db([0x15, 0x00])]     # D500.. = A5
    out['CMPBKE C=4'] = (fill, ['movw    de,#0d400h', 'movw    hl,#0d400h', 'mov     c,#4', db([0x15, 0x24])], [], [])
    out['CMPBKNE C=4'] = (fill, ['movw    de,#0d400h', 'movw    hl,#0d500h', 'mov     c,#4', db([0x15, 0x25])], [], [])
    out['CMPME C=4'] = (fill + ['mov     a,#5ah'], ['movw    de,#0d400h', 'mov     c,#4', db([0x15, 0x04])], [], [])
    out['CMPMNE C=4'] = (fill + ['mov     a,#33h'], ['movw    de,#0d400h', 'mov     c,#4', db([0x15, 0x05])], [], [])
    out['CALL/RET m=1'] = ([db([0x2b, 0x40, 0x17])], ['call    !r{i}'], [db([0x2b, 0x40, 0x07])], ['r{i}:    ret'])
    return out


def code(setup, one, down, subs, n, trace):
    return (list(setup) + (C.MARK if trace else C.TM0A) + one * n + ([] if trace else C.TM0B) + list(down) +
            ['br      !t{i}'] + subs)


def main():
    pat = json.load(open(sys.argv[1]))['pat']
    out = sys.argv[2]
    tim, tr = [], []
    for name, (setup, one, down, subs) in blocks().items():
        for n in (8, 24):
            tim.append(C.custom(name, code(setup, one, down, subs, n, False), block=n, psw=0x7000))
        tr.append(C.custom(name, code(setup, one, down, subs, 8, True), psw=0x7000, trace=True))
    for b1 in (0x80, 0x90):
        tr.append(C.custom(f'09 {b1:02X} 10 D1 single', C.MARK + [db([0x09, b1, 0x10, 0xd1])] + [db([0])] * 6, psw=0x7000, trace=True))
    for tpf in (0, 1):
        tr.append(C.custom(f'TIMER IRQ TPF={tpf}', ([f'set1    {CCW}.1'] if tpf else []) + C.MARK + C.timer_irq_code()[:-3] +
                           ([f'clr1    {CCW}.1'] if tpf else []) + C.timer_irq_code()[-3:], psw=0x7200, trace=True))
    json.dump({'pat': pat, 'tests': res_tests()}, open(f'{out}/s4_res.json', 'w'))
    json.dump({'pat': pat, 'tests': tim}, open(f'{out}/s4_time.json', 'w'))
    json.dump({'pat': pat, 'tests': tr}, open(f'{out}/s4_trace.json', 'w'))
    print(f's4_res {len(res_tests())}, s4_time {len(tim)}, s4_trace {len(tr)} tests')


if __name__ == '__main__':
    main()
