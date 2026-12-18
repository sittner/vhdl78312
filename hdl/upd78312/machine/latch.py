#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The PSW read's high byte (the latch, M.dl) against readings written as rules over the data cycles in front of the
read. The machine runs each batch (m2.known) with a log of its data cycles
(m3.DLOG: row, kind, address, byte); a reading is a function (latch, cycle) -> latch.

  latch.py score [SET ...]      per reading: the external and internal-RAM PSW tests it gives the chip's byte, and
                                the ones it misses (default: q51 q52 q53 q55 q56 q57 q58)
  latch.py predict SET [i j]    per test and reading: the latch and AX's high byte (written before the captures)
  latch.py show SET             per test: the chip's latch byte and the data cycles from the marker to the read
  latch.py check [NAME=value]   the machine's own latch byte (m3.DL_SRC, PSW_HI, PSW_XHI) against the chip's, every
                                PSW capture: the check line `latch` (the cycles are the line q42, with LATCH_SPLIT)

The chip's latch byte: AX's high byte in the result block minus the machine's A behind the instruction (the low
bytes must agree: no carry differs). Code in internal RAM: the reading's byte ANDed with the last branch target's
low byte (q55's AND, m3.PSW_HI = 'dlt'). The log is m3's (m3.DLOG)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import m1  # noqa: E402
import m2  # noqa: E402
import m3  # noqa: E402
import acc  # noqa: E402

SETS = ('q51', 'q52', 'q53', 'q55', 'q56', 'q56r', 'q57', 'q58')
def tests(setname):
    """per test: the data cycles from the marker before (the batch's start for the first) to the PSW word read, the
    machine's read word and result AX, and the chip's latch byte when the set has captures"""
    m3.DLOG = True                                  # (m3's own log of the data cycles: M.dlog)
    try:
        js = os.path.join(m1.WORK, 'build', 'itest', 'bq', setname + '_trace')
        tl = m1.tests_of(js + '.json')
        out = []
        for b in json.load(open(js + '_b.json'))['batches']:
            M = m2.known(bytes.fromhex(b[2]), 0)
            log = getattr(M, 'dlog', [])
            marks = [e for e in log if e[3] == 'W' and e[4] == 0xd1e0 and e[6] == 0x15]
            reads = [e for e in log if e[3] == 'PSW']
            for k in range(min(b[1], len(marks))):
                i = b[0] + k
                t0, tm = marks[k - 1][0] if k else -1, marks[k][0]
                tn = marks[k + 1][0] if k + 1 < len(marks) else 1 << 60
                rd = [e for e in reads if tm < e[0] < tn]
                if not rd:
                    continue
                r, jt, iram, mn = rd[0][6]
                sub = -1 if mn == 'SUBW' else 1        # AX - the word: the chip's high byte moves the other way
                mach = acc.resreg([c for c in M.out if tm <= c[0] < tn])[3:]
                t = {'set': setname, 'i': i, 'mn': tl[i]['mn'], 'psw': r, 'jtgt': jt, 'iram': iram, 'mach': mach,
                     'seg': [e for e in log if t0 < e[0] < rd[0][0] and e[3] != 'PSW'], 'tm': tm}
                known = '?' not in mach and '-' not in mach
                t['A'] = (int(mach, 16) >> 8) - sub * (r >> 8) & 0xff if known else None
                chip = [x for x in (acc.chip_observed(setname, i) or '').split() if x.startswith('AX=')]
                if chip and '?' not in chip[0] and '-' not in chip[0] and known:
                    ca = int(chip[0][3:], 16)
                    if ca & 0xff == int(mach, 16) & 0xff:      # (no borrow / carry of its own: the low bytes agree)
                        t['L'] = (r >> 8) + sub * ((ca >> 8) - (int(mach, 16) >> 8)) & 0xff
                out.append(t)
        return out
    finally:
        m3.DLOG = False


# ---- the readings: a step function per data cycle ---------------------------------------------------------------
def reading(st16, ext_ld, int_ld=lambda L, v: L, saddr_ld=lambda L, v: L, stack_rd=True):
    """stores (through AD, saddr, the stack, a string) load their byte (a word: its last byte); the MOV !addr16,R8
    store: st16(latch, byte); a stack read (RET, RETI, POP, POPU) loads its row's first byte (stack_rd=False: keeps;
    in every capture so far that byte is the one pushed last, so the two give the same); XCH: its read byte;
    loads through [rp] / [rp+byte] / [saddrp]: ext_ld at an external address, int_ld at an internal one; the saddr
    load: saddr_ld; every other cycle keeps the latch"""
    def step(L, e, newrow):
        _, _, sig, k, a, n, v = e
        mn = sig.split()[0]
        if k == 'W':
            if mn in ('MOVBK', 'XCH') or 'SP' in sig:
                return L
            if mn == 'MOV' and 'addr16' in sig:
                return st16(L, v & 0xff)
            return (v >> 8 * (n - 1)) & 0xff
        if mn in ('RETI', 'RET', 'POP', 'POPU'):
            return v & 0xff if newrow and stack_rd else L
        if mn == 'XCH':
            return v & 0xff
        if mn == 'MOV' and '[' in sig:
            return int_ld(L, v) if 0xfe00 <= a < 0xff00 else ext_ld(L, v)
        if mn == 'MOV' and 'R8,saddr' in sig:
            return saddr_ld(L, v)
        return L
    return step


def _ff(L):
    return 0xff if L is None else L


READINGS = {
    'R0': ('a store loads its byte (every form), a load keeps', reading(lambda L, v: v, lambda L, v: L)),
    'R1a': ('R0, but MOV !addr16,A gives A & FCH and an external load clears bit 7',
            reading(lambda L, v: v & 0xfc, lambda L, v: _ff(L) & 0x7f)),
    'R1b': ('R1a with A & (A - 1) for MOV !addr16,A (the lowest set bit cleared)',
            reading(lambda L, v: v & v - 1 & 0xff, lambda L, v: _ff(L) & 0x7f)),
    'R1c': ('R1a with A & latch & FCH for MOV !addr16,A (the old byte takes part)',
            reading(lambda L, v: v & _ff(L) & 0xfc, lambda L, v: _ff(L) & 0x7f)),
    'R1s': ('R1a with stack reads keeping the latch (no case for them)',
            reading(lambda L, v: v & 0xfc, lambda L, v: _ff(L) & 0x7f, stack_rd=False)),
}


def apply(t, step):
    L, row = None, None
    for e in t['seg']:
        newrow = row != (e[1], e[2])
        row = (e[1], e[2])
        L = step(L, e, newrow)
    if L is not None and t['iram']:
        L &= t['jtgt']
    return L


def score(sets):
    ts = [t for s in sets for t in tests(s) if 'L' in t]
    for name, (what, step) in READINGS.items():
        for iram in (False, True):
            part = [t for t in ts if t['iram'] == iram]
            bad = [t for t in part if apply(t, step) != t['L']]
            print(f'{name:4s} {"IRAM" if iram else "ext ":4s} {len(part) - len(bad):3d} / {len(part):3d}  ' +
                  ' '.join(f'{t["set"]}/{t["i"]}:{"--" if apply(t, step) is None else "%02X" % apply(t, step)}>{t["L"]:02X}' for t in bad))
        print(f'     ({what})')


def predict(setname, first=0, last=10 ** 6):
    print('| test | what is run | A | ' + ' | '.join(READINGS) + ' |')
    print('|---|---|---|' + '---|' * len(READINGS))
    for t in tests(setname):
        if not first <= t['i'] <= last:
            continue
        cols = []
        for _, step in READINGS.values():
            L = apply(t, step)
            cols.append('-' if L is None or t['A'] is None else f'{L:02X} / AX {t["A"] + L & 0xff:02X}')
        print(f'| {t["i"]} | {t["mn"]} | {t["A"]:02X} | ' + ' | '.join(cols) + ' |')


def show(setname):
    for t in tests(setname):
        post = [e for e in t['seg'] if e[0] > t['tm'] and not e[2].startswith('MOVBK')]
        print(f'{t["set"]} {t["i"]:3d} L={t.get("L", -1) & 0xff:02X}{"" if "L" in t else "?"} {"IRAM" if t["iram"] else "ext"} '
              f'tgt={t["jtgt"]:02X} {t["mn"][:60]}\n      ' +
              ' ; '.join(f'{e[2]}:{e[3]}{e[4]:04X}={e[6]:0{2 * e[5]}X}' for e in post))


def check(sets=SETS):
    good = n = 0
    for s in sets:
        for t in tests(s):
            if 'L' not in t:
                continue
            n += 1
            ok = t['psw'] >> 8 == t['L']
            good += ok
            if not ok:
                print(f'{s} {t["i"]:3d} machine {t["psw"] >> 8:02X} chip {t["L"]:02X}  {t["mn"][:70]}')
    print(f'latch: {good} / {n} captures')


if __name__ == '__main__':
    a = sys.argv[1:]
    for x in [x for x in a if '=' in x]:            # NAME=value: a parameter of m3 for this run
        setattr(m3, *x.split('=', 1))
    a = [x for x in a if '=' not in x]
    if a[:1] == ['check']:
        check()
    elif a[:1] == ['score']:
        score(a[1:] or SETS)
    elif a[:1] == ['predict']:
        predict(a[1], *(int(x) for x in a[2:4]))
    elif a[:1] == ['show']:
        show(a[1])
    else:
        sys.exit(__doc__)
