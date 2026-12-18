#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Sequencer step 3 (hdl/upd78312/seqmodel/README.md): repeated blocks of the remaining control-transfer forms, for the
timer (8 and 24 copies) and the bus (8 copies after the marker write, probe set w15). Needs monitor v3 (RAM jump tables).

  step3.py tests2.json outdir        writes outdir/s3_time.json and outdir/s3_trace.json

  CALLF !addr11       -> the test ROM's RET at 0800H (fw/irom-test/irom.asm)
  CALLT [40H], TPF=1  -> the monitor's table at 8040H -> RET in work RAM (CF60H)
  BRK, TPF=0          -> vector 003EH (internal ROM) -> slot 2036H -> RAM entry 17 (RETI)
  BRK, TPF=1          -> vector 803EH (EPROM)    -> the monitor's mapping -> RETI
  BRKCS RB5           -> R5:R4 of bank 5 = handler RETCS !handler (sets the vector back)
  DI, EI              -> blocks of the 1-byte instruction (EI with all sources masked by the harness)
"""
import json
import sys

sys.path.insert(0, __file__.rsplit('/', 1)[0])
import campaign as C

CCW = '0ff4eh'


def db(bs):
    return f'db      {", ".join(f"0{b:02X}h" for b in bs)}'


BLOCKS = {
    # name: (setup, one copy, teardown, subroutines)
    'CALLF 0800H': ([], [db([0x90, 0x00])], [], []),
    'CALLT [40H] TPF=1': ([f'set1    {CCW}.1'], [db([0xe0])], [f'clr1    {CCW}.1'], []),
    'BRK TPF=0': ([], [db([0x5e])], [], []),
    'BRK TPF=1': ([f'set1    {CCW}.1'], [db([0x5e])], [f'clr1    {CCW}.1'], []),
    'BRKCS RB5': (['movw    0fea4h,#h{i}'], [db([0x05, 0xdd])], [], ['h{i}:    retcs   !h{i}']),
    'DI': ([], [db([0x4a])], [], []),
    'EI': ([], [db([0x4b])], [db([0x4a])], []),
}


def code(setup, one, down, subs, n, trace):
    return (list(setup) + (C.MARK if trace else C.TM0A) + one * n + ([] if trace else C.TM0B) + list(down) +
            ['br      !t{i}'] + subs)


def main():
    pat = json.load(open(sys.argv[1]))['pat']
    out = sys.argv[2]
    tim, tr = [], []
    for name, (setup, one, down, subs) in BLOCKS.items():
        for n in (8, 24):
            tim.append(C.custom(name, code(setup, one, down, subs, n, False), block=n, psw=0x7000))
        tr.append(C.custom(name, code(setup, one, down, subs, 8, True), psw=0x7000, trace=True))
    json.dump({'pat': pat, 'tests': tim}, open(f'{out}/s3_time.json', 'w'))
    json.dump({'pat': pat, 'tests': tr}, open(f'{out}/s3_trace.json', 'w'))
    print(f's3_time {len(tim)}, s3_trace {len(tr)} tests')


if __name__ == '__main__':
    main()
