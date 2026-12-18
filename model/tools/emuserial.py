#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""make check-emu-serial: the emulator's serial transmitter (model/emu/sertx.h in the system emulator, cycle mode) against the chip
records of the transmitter with a pinned generator: fw/periph/txstf.asm with a BRG write in the code (BRGW) as the sixth
peripheral part's records r6/b7a, b7b, b9 have it (the capture set 2026-11-28/periph, r6, 16 records each; the CPU machine's
line W1 in hdl/upd78312/periph/check.py, wired_lines, replays the same records through the machine).

The program runs in the system emulator ($SYS_EMU, model/tools/cpuroot.py) through the monitor image with each clock chain phase (--clk-phase 0 ... 5); a record is compared
with the run whose phase it has (the state behind its TM0L read, mod 6, from the marker write: the program's TMRD). From the
marker write:
  1. the program's SFR cycles (BRG, TXB, STIC) at the record's states up to the record's deciding poll (the CPU timing the
     rest stands on; behind that poll the program's path depends on its result);
  2. the first TxD fall (--txd-log) within the records' edge tolerance (-0.2 ... +0.7 states, hdl/upd78312/periph/serrec.py):
     the generator reloaded by the BRG write, TxB moved at its middle output, the pin 3 states behind the boundary output
     [C: cpu.md 6.8, A30 b];
  3. STF's set (--txd-log "STF", 6 states behind that middle output) against the record's polls: taken by STIC on the
     interrupt controller's scan phase (the first state s >= the set with s - w even, w the ALE of the last write to any
     interrupt control register) and seen by a read from s + AGE (AGE = 1) on (the CPU machine's IntCtl, sim.Flags.taken;
     cpu.md 6.8 [C: A30, 55 deciding calls]); the poll count that gives must be the record's (D100).
The poll count of the emulator's own run is printed apart: its reads of an interrupt control register see a flag at the
step, not at the state (a difference of the emulator, not of the transmitter).
The planted fault (an emulator built with SER_PLANT_AT_ONCE: TxB into the shift register at once, STF at that instant, the
emulator's earlier rule) must fail.

  emuserial.py [EMU]"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import sys_emu  # noqa: E402  the system emulator (model/tools/cpuroot.py)
sys.path.insert(0, os.path.join(ROOT, 'fw', 'periph'))
sys.path.insert(0, os.path.join(ROOT, 'hdl', 'upd78312', 'periph'))
SETS = (('b7a', (('TMRD', '1'), ('BRGW', '1'), ('MULP', '1'))),
        ('b7b', (('TMRD', '1'), ('BRGW', '1'), ('MULB', '1'), ('MULP', '1'), ('DLYP', '15'))),
        ('b9', (('TMRD', '1'), ('SRICW', '1'), ('BRGW', '1'), ('MULP', '1'))))
MARK = ('D1E0', '15')
ICREG = {f'FF{a:02X}' for a in list(range(0xc0, 0xd4, 2)) + [0xda, 0xdc, 0xde, 0xe0, 0xe2]}
AGE = 1


def emu_run(emu, code, phase, td):
    """(the chain phase, the emulator's first poll count, its TxD falls, its STF sets, its cycles from the marker:
    [(state, kind, r / w, address)])"""
    import periph
    bt, tx = os.path.join(td, 'bt.txt'), os.path.join(td, 'txd.txt')
    res = periph.emu(code, [1, 0xfe], 5, extra=('--cycle', '--clk-phase', str(phase), '--bus-trace', bt, '--txd-log', tx),
                     binary=os.path.abspath(emu))
    rows = [l.split() for l in open(bt)]
    i0 = next(i for i, r in enumerate(rows) if r[1] == 'W' and r[3] == MARK[0] and r[4] == MARK[1])
    t0 = int(rows[i0][0])
    cy = [(int(r[0]) - t0, r[1], r[2], r[3]) for r in rows[max(0, i0 - 400):] if r[1] in 'RWIFf']
    k = next(i for i, c in enumerate(cy) if c[1] == 'I' and c[3] == 'FF88' and c[0] > 0)
    nxt = next(c for c in cy[k + 1:] if c[1] in 'RWIF')
    tl = [l.split() for l in open(tx)]
    falls = [int(f[0]) - t0 for f in tl if f[1] == '0' and int(f[0]) > t0]
    stf = [int(f[0]) - t0 for f in tl if f[1] == 'STF' and int(f[0]) > t0]
    return nxt[0] % 6, res[0], falls, stf, cy


def polls_by_rule(cy, stf_t):
    """the first poll count the chip's take rule gives for STF set in state stf_t: the reads of STIC behind the first TXB
    write, the n-th the first at or after s + AGE"""
    txb = next(t for t, k, d, a in cy if k == 'I' and d == 'w' and a == 'FF57' and t > 0)
    w = max(t for t, k, d, a in cy if k == 'I' and d == 'w' and a in ICREG and t < stf_t)
    s = stf_t if (stf_t - w) % 2 == 0 else stf_t + 1
    reads = [t for t, k, d, a in cy if k == 'I' and d == 'r' and a == 'FFDE' and t > txb]
    return next(i + 1 for i, r in enumerate(reads) if r >= s + AGE)


def main(emu):
    import periph
    import rec
    import serrec
    ok = n = own = 0
    bad = []
    with tempfile.TemporaryDirectory() as td:
        for d, defs in SETS:
            code = periph.build('txstf', 0, mark=True, defs=tuple((k, int(v)) for k, v in defs))
            runs = {}
            for ph in range(6):
                try:
                    c, res, falls, stf, cy = emu_run(emu, code, ph, td)
                except periph.R.MonError as e:     # the routine did not come back (a broken transmitter): no run for it
                    print(f'{d} --clk-phase {ph}: {e}')
                    continue
                runs.setdefault(c, (res, falls, stf, cy))
            for k in range(16):
                b = rec.path(f'r6/{d}/txstf_p0_{k}')
                if not os.path.exists(b + '.json'):
                    continue
                js = rec.meta(b)
                rc = rec.cycles(b)
                i = next(j for j, x in enumerate(rc) if x[1] == '-' and x[2] == 0x88 and x[0] > 0)
                c = rc[i + 1][0] % 6
                n += 1
                if c not in runs:
                    bad.append(f'{d}/{k}: no run with phase {c}')
                    continue
                res, mf, stf, cy = runs[c]
                f = serrec.falls(js)
                want = js['result'][0]
                # up to the record's deciding poll (behind it the program's path depends on the poll's result)
                sf = [x for x in serrec.sfr(b) if x[2] in (0x53, 0x57, 0xde) and -40 < x[0] < f[0]]
                t_txb = next(x[0] for x in sf if x[2] == 0x57)
                cut = [x[0] for x in sf if x[2] == 0xde and x[0] > t_txb][want - 1]
                st_r = [x[0] for x in sf if x[0] <= cut]
                st_m = [t for t, kk, dd, a in cy if kk == 'I' and a in ('FF53', 'FF57', 'FFDE') and -40 < t <= cut]
                cyc = st_r == st_m
                pin = bool(mf) and serrec.edge_ok(f[0], mf[0])
                rule = polls_by_rule(cy, stf[0]) if stf else None
                good = cyc and pin and rule == want
                ok += good
                own += res == want
                if not good:
                    bad.append(f'{d}/{k}: SFR cycles {"equal" if cyc else "differ"}, TxD {mf[:1]} / {f[0]:.1f}, polls by '
                               f'the take rule {rule} / {want}')
    print(f'{os.path.basename(emu)}: {ok} / {n} records of r6/b7a, b7b, b9 (SFR cycles, first start bit, STF by the take '
          f'rule); the emulator\'s own poll count equal in {own} / {n}' +
          ('; ' + '; '.join(bad[:5]) + (' ...' if len(bad) > 5 else '') if bad else ''))
    return ok == n and n > 0


if __name__ == '__main__':
    sys.exit(0 if main(sys.argv[1] if len(sys.argv) > 1 else sys_emu()) else 1)
