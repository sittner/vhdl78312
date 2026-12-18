#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Sequencer step 5 (hdl/upd78312/seqmodel/README.md): macro service and the DI / EI counter.

  step5.py tests2.json outdir      writes outdir/s5_res.json (result dumps) and outdir/s5_trace.json (bus)

Macro service: TM0 restarted with MD0 = 3 (TMF0 about every 24 states), TMIC0 = 67H (masked, ISM = 1, level 7),
TMMS0 = mode / direction / channel 7, channel 7 at FEECH (MSP), FEEEH (MSC), FEEFH (SFRP). The masked TMF0 does not
interrupt when MSC reaches 0 (ISM is cleared, the flag stays). Afterwards TMIC0 = 47H, TM0 free running again, and the
channel copied to D120H-D123H for the dump.
DI / EI: blocks of 32 after the marker write, variants that tell a DI / EI count from an instruction count or a request.
"""
import json
import sys

sys.path.insert(0, __file__.rsplit('/', 1)[0])
import campaign as C


def db(bs):
    return f'db      {", ".join(f"0{b:02X}h" for b in bs)}'


def ms(name, tmms, msp, msc, sfrp, mark):
    code = [f'movw    0feech,#0{msp:04X}h', f'mov     0feeeh,#0{msc:02X}h', f'mov     0feefh,#0{sfrp:02X}h',
            f'mov     0ffcfh,#0{tmms:02X}h', 'mov     0ffceh,#67h']
    code += (C.MARK if mark else []) + ['movw    0ff8ah,#0003h', 'mov     0ff80h,#80h'] + [db([0])] * 80
    code += ['mov     0ffceh,#47h', 'movw    0ff8ah,#0ffffh', 'mov     0ff80h,#80h']
    for k, a in enumerate((0xfeec, 0xfeed, 0xfeee, 0xfeef)):
        code += [f'mov     a,0{a:04X}h', f'mov     !0{0xd120 + k:04X}h,a']
    return C.custom(name, code, psw=0x7200, trace=mark)


MS = [  # name, TMMS0, MSP, MSC, SFRP
    ('MS 8-bit inc MM->D108', 0x17, 0xd108, 4, 0x40),
    ('MS 16-bit inc MM->D108', 0x37, 0xd108, 3, 0x40),
    ('MS 8-bit kept MM->D108', 0x97, 0xd108, 4, 0x40),
    ('MS 8-bit inc D108->CR01L', 0x07, 0xd108, 4, 0x0a),
    ('MS 8-bit inc MM->FE30', 0x17, 0xfe30, 4, 0x40),
]

DI, EI, NOP, SETCY = [0x4a], [0x4b], [0x00], [0x41]
DIEI = {
    'DI x32': [DI] * 32,
    'EI x32, DI': [EI] * 32 + [DI],
    '(DI, EI) x16': [DI, EI] * 16,
    '(DI, NOP) x16': [DI, NOP] * 16,
    '(DI, NOP x3) x8': [DI, NOP, NOP, NOP] * 8,
    'NOP x8, DI x24': [NOP] * 8 + [DI] * 24,
    'SET1 CY x32': [SETCY] * 32,
}
CLEAR = ['mov     0ffcah,#47h', 'mov     0ffdeh,#47h', 'mov     0ffe2h,#47h', 'mov     0ffdah,#47h']   # EXIC1 STIC TBIC SEIC


def main():
    pat = json.load(open(sys.argv[1]))['pat']
    out = sys.argv[2]
    res = [ms(*m, mark=False) for m in MS]
    tr = [ms(*m, mark=True) for m in MS if m[0] != 'MS 8-bit kept MM->D108']
    for name, seq in DIEI.items():
        tr.append(C.custom(name, C.MARK + [db(b) for b in seq] + [db(DI)], psw=0x7000, trace=True))
    tr.append(C.custom('flags cleared, DI x32', CLEAR + C.MARK + [db(DI)] * 32, psw=0x7000, trace=True))
    res.append(C.custom('flags after clearing', CLEAR + [f'mov     a,0{0xffc0 + 2 * k:04X}h' for k in range(1)] +
                        sum(([f'mov     a,0{0xffc0 + 2 * k:04X}h', f'mov     !0{0xd100 + k:04X}h,a'] for k in range(18)), []), psw=0x7000))
    json.dump({'pat': pat, 'tests': res}, open(f'{out}/s5_res.json', 'w'))
    json.dump({'pat': pat, 'tests': tr}, open(f'{out}/s5_trace.json', 'w'))
    print(f's5_res {len(res)}, s5_trace {len(tr)} tests')


if __name__ == '__main__':
    main()
