#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The µPD78312 core's coverage (hdl/upd78312/README.md 2.3): which instruction classes, rows, micro-ROM
words and branch sides a gate runs, against the micro-program as the generator laid it out (the committed package
hdl/upd78312/rtl/upd78312_tab_pkg.vhd: ROM A per micro-address, the branch table; build/hdl/cpu3/pkg/upd78312_layout.txt,
which make check-upd78312-pkg leaves beside the package it generated:
the rows, the classes and the decode with the core's differences of core_rows.txt applied, README 4.6). A gate's coverage is the file tb_core.vhd writes with its generic COV.

  coverage.py table [--uses LST]  write hdl/upd78312/gates/coverage.txt (make hdl-cpu-coverage-table): one line per
                                   class (row, opcodes, mnemonics, form, the manual's page, the gates that run it, from
                                   the .cov files the last gate runs left in build/hdl/cpu3; with --uses a column of
                                   the classes' uses in a program's listing)
  coverage.py check [--uses LST] COV [COV ...]
                                   gate 2's verdict on its coverage: prints classes run / 312, rows / 187, ROM B words,
                                   micro-addresses, branch words with both sides, the manual's instructions run (the
                                   mnemonics of its appendix A index); fails (exit 1) when a class that is not on
                                   gates/gate2_exclude.txt was not run

Sources: the opcodes and the class names are the micro-program's decode (`dec`, `cls`, `row` lines); the mnemonics
are named by the decoder dump build/hdl/decode_ref.txt (names only); the manual's pages are the index of the user
manual's appendix A [M p.539 - 542] (printed page 10-N is PDF page N + 247). The generic measure is the manual's:
its instruction classes (the classes of the decode) and its mnemonics. A program's uses (--uses: an ASL listing, e.g.
a program of a system that uses the core) are an optional input, counted through the same decode; no gate needs one
(docs/upd78312/generic-audit.md row 26).
"""
import ast
import collections
import glob
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)
PKG = os.path.join(ROOT, 'hdl', 'upd78312', 'rtl', 'upd78312_tab_pkg.vhd')
W = os.path.join(WORK, 'build', 'hdl', 'cpu3')
GATES = os.path.join(ROOT, 'hdl', 'upd78312', 'gates')
EXCL = os.path.join(GATES, 'gate2_exclude.txt')
OPEN = os.path.join(GATES, 'open_rows.txt')
DECREF = os.path.join(WORK, 'build', 'hdl', 'decode_ref.txt')
W_END = 254

# the user manual's pages per mnemonic (appendix A's index, printed pages 10-N; PDF = N + 247)
PAGES = {
    'MOV': '10-81..88', 'XCH': '10-88..90', 'MOVW': '10-91..94', 'XCHW': '10-94..95', 'ADD': '10-96..100',
    'ADDC': '10-100..104', 'SUB': '10-105..109', 'SUBC': '10-109..113', 'AND': '10-114..118', 'OR': '10-118..122',
    'XOR': '10-122..126', 'CMP': '10-126..130', 'ADDW': '10-131..134', 'SUBW': '10-134..137', 'CMPW': '10-138..141',
    'MULU': '10-142', 'MULUW': '10-142', 'DIVUW': '10-142', 'DIVUX': '10-143', 'INC': '10-144', 'DEC': '10-144..145',
    'INCW': '10-145', 'DECW': '10-146', 'ROR': '10-147', 'ROL': '10-147', 'RORC': '10-148', 'ROLC': '10-148',
    'SHR': '10-149', 'SHL': '10-150', 'SHRW': '10-151', 'SHLW': '10-152', 'ROR4': '10-153', 'ROL4': '10-153',
    'ADJ4': '10-154', 'MOV1': '10-156..159', 'AND1': '10-159..163', 'OR1': '10-164..168', 'XOR1': '10-168..170',
    'SET1': '10-170..171', 'CLR1': '10-172..173', 'NOT1': '10-173..176', 'CALL': '10-177, 10-180', 'CALLF': '10-178',
    'CALLT': '10-179', 'BRK': '10-180', 'RET': '10-181', 'RETI': '10-181', 'PUSH': '10-182', 'PUSHU': '10-183',
    'POP': '10-183..184', 'POPU': '10-184', 'BR': '10-186..187', 'BC': '10-188', 'BNC': '10-188', 'BZ': '10-189',
    'BNZ': '10-190', 'BV': '10-190', 'BNV': '10-191', 'BN': '10-191', 'BP': '10-192', 'BGT': '10-192',
    'BGE': '10-193', 'BLT': '10-193', 'BLE': '10-194', 'BH': '10-194', 'BNH': '10-195', 'BT': '10-195..198',
    'BF': '10-199..201', 'BTCLR': '10-202..205', 'BFSET': '10-206..208', 'DBNZ': '10-209', 'BRKCS': '10-210',
    'RETCS': '10-211', 'MOVBK': '10-212', 'MOVM': '10-212', 'XCHBK': '10-213', 'XCHM': '10-213', 'CMPBKE': '10-214',
    'CMPME': '10-214', 'CMPBKNE': '10-215..216', 'CMPMNE': '10-215', 'CMPBKC': '10-217', 'CMPMC': '10-216',
    'CMPBKNC': '10-219', 'CMPMNC': '10-218', 'SWRS': '10-220', 'SEL': '10-220..221', 'DI': '10-221', 'EI': '10-221',
    'NOP': '10-221', 'BE': '10-189', 'BNE': '10-190', 'BL': '10-188', 'BNL': '10-188', 'BPE': '10-190',
    'BPO': '10-191',
}
ALU = ('ADD', 'ADDC', 'SUB', 'SUBC', 'AND', 'OR', 'XOR')
# the manual's other names of the same condition branches (the same opcodes [DS p.43])
ALIAS = {'BE': 'BZ', 'BNE': 'BNZ', 'BL': 'BC', 'BNL': 'BNC', 'BPE': 'BV', 'BPO': 'BNV'}


LAYOUT = os.path.join(WORK, 'build', 'hdl', 'cpu3', 'pkg', 'upd78312_layout.txt')


def load_layout():
    """the rows, classes and decode as gen_core.py laid them out (the chip's rows with the core's differences of
    core_rows.txt applied: README 4.6): rows [(base, end, keys)], names {class: key}, class -> its row's base,
    dec {(b0, b1): class}, the strings' exit words (first, end)"""
    rows, names, cbase, dec, xexit = [], {}, {}, {}, None
    for ln in open(LAYOUT):
        p = ln.rstrip('\n').split('\t')
        if p[0] == 'row':
            rows.append((int(p[1]), int(p[2]), ast.literal_eval(p[3])))
        elif p[0] == 'cls':
            names[int(p[1])] = ast.literal_eval(p[2])
            cbase[int(p[1])] = int(p[3])
        elif p[0] == 'dec':
            dec[(p[1], p[2])] = int(p[3])
        elif p[0] == 'xexit':
            xexit = (int(p[1]), int(p[2]))
    return rows, names, cbase, dec, xexit


def load_pkg():
    txt = open(PKG).read()

    def arr(name):
        m = re.search(r'constant %s : \w+ := \(([^;]*)\);' % name, txt)
        return [int(x, 2) for x in re.findall(r'"([01]+)"', m.group(1))]
    return arr('ROMA'), arr('BRT')


class Layout:
    """the micro-program as laid out in the generated package: per row its addresses, words and branch entries"""

    def __init__(self):
        rws, self.names, cbase, self.dec, xx = load_layout()
        self.roma, self.brt = load_pkg()
        self.rows = [keys for _, _, keys in rws]
        rowat = {b: ri for ri, (b, e, k) in enumerate(rws)}
        self.cls2row = {c: rowat[b] for c, b in cbase.items() if b >= 0 and b in rowat}   # -1: no row
        self.span = {ri: (b, e) for ri, (b, e, k) in enumerate(rws)}
        self.xexit = list(range(*xx))
        self.words, self.cond = {}, {}
        for ri, (b, e) in self.span.items():
            self.words[ri] = [a for a in range(b + 1, e) if self.roma[a] < 0x100 and self.roma[a] != W_END]
            self.cond[ri] = sorted({self.roma[a] & 63 for a in range(b + 1, e) if self.roma[a] >= 0x100
                                    and self.brt[self.roma[a] & 63] >> 40})
        self.condname = {e: ('none', 'T', 'cc', 'end', 'lb', 'nz', 'z', 'xit')[self.brt[e] >> 40] for e in range(64)}
        self.ncls = len(self.names)
        self.nwords = len({self.roma[a] for a in range(2048) if self.roma[a] < 249})
        self.ops = collections.defaultdict(list)
        for (b0, b1), c in self.dec.items():
            self.ops[c].append(b0 + ('' if b1 == '--' else b1))


def read_cov(files, counts=False):
    """-> classes, micro-addresses, ROM B words, branch sides (and with counts: class -> the row lengths seen)"""
    C, A, Wd, B = set(), set(), set(), set()
    S = collections.defaultdict(set)
    for f in files:
        for ln in open(f):
            p = ln.split()
            if p[0] == 'S':
                S[int(p[1])].add(int(p[2]))
            else:
                {'C': C, 'A': A, 'W': Wd, 'B': B}[p[0]].add(int(p[1]))
    return (C, A, Wd, B, S) if counts else (C, A, Wd, B)


def uses(L, lst):
    """the classes a program uses (the instructions of its ASL listing `lst`, through the micro-program's decode);
    None without a listing"""
    use = collections.Counter()
    if lst is None:
        return None
    if not os.path.exists(lst):
        sys.exit(f'coverage: the listing {lst} does not exist')
    data = re.compile(r'^(db|dw|dd|ds|dc|equ|org|binclude|align)\b', re.I)

    def look(b0, b1):
        return L.dec.get((b0, '--'), L.dec.get((b0, b1)))
    for ln in open(lst, errors='replace'):
        m = re.match(r'(?:\(\d+\))?\s*\d+/\s*([0-9A-F]+) :\s+((?:[0-9A-F]{2} )+)\s*(.*)', ln)
        if not m:
            continue
        by = m.group(2).split() + ['--', '--']
        s = re.sub(r'^[\w.$]+:\s*', '', m.group(3)).strip()
        if not s or s.startswith(';') or data.match(s):
            continue
        c = look(by[0], by[1])
        if c is None:
            continue
        use[c] += 1
        if L.names[c][1].startswith('01 prefix'):
            c = look(by[1], by[2])
            if c is not None:
                use[c] += 1
    return use


def exclusions():
    ex = {}
    for ln in open(EXCL):
        if ln.strip() and not ln.startswith('#'):
            c, why = ln.split(None, 1)
            ex[int(c)] = why.strip()
    return ex


def mnemonics(L):
    mn = {}
    if os.path.exists(DECREF):
        for ln in open(DECREF):
            p = ln.split()
            if p[2] == '20':
                mn[(p[0], p[1])] = p[5]
    out = {}
    for c in L.names:
        s = []
        for op in L.ops[c]:
            m = mn.get((op[:2], op[2:] or '00'))
            if m and m not in s:
                s.append(m)
        sig = L.names[c][1].strip()
        if sig.startswith('01 prefix') or sig.startswith('POP') or sig.startswith('PUSH'):
            s = [sig.split()[0]]                      # (the decoder dump names these ILLEGAL)
        if not s and sig:
            s = [sig.split()[0]]
        if s and s[0] in ('ALU', 'ALUW'):
            s = list(ALU) if s[0] == 'ALU' else ['ADDW', 'SUBW']
        if sig.startswith('ALU') and not L.ops[c]:
            s = list(ALU) if sig.startswith('ALU ') else ['ADDW', 'SUBW']
        out[c] = sorted(s)
    return out


def gate_of(f):
    t = os.path.basename(f)[:-4]
    return {'monitor': 'gate1', 'r1': 'gate1', 'r2': 'gate1'}.get(t, re.sub(r'[^a-z0-9].*', '', t))


def table(lst=None):
    L = Layout()
    use = uses(L, lst)
    mn = mnemonics(L)
    ex = exclusions()
    runs = collections.defaultdict(set)
    covf = sorted(glob.glob(os.path.join(W, '*.cov')))
    for f in covf:
        C, A, Wd, B = read_cov([f])
        for c in C:
            runs[c].add(gate_of(f))
    out = ['# hdl/upd78312/gates/coverage.txt: generated by `make hdl-cpu-coverage-table` (tools/coverage.py table); '
           'do not edit',
           '# per class: class, row (index, its first signature), opcodes (count, the first four), mnemonics, the form '
           '(the class signature: bytes, operands), the manual\'s page (printed 10-N, PDF N + 247), '
           + (f'the uses in {os.path.relpath(lst, ROOT)}, ' if use is not None else '')
           + 'the gates that run it (from: ' + ', '.join(os.path.basename(f) for f in covf) + ')',
           '# "-" in the gates column: no gate runs it; an exclusion (gates/gate2_exclude.txt) is named']
    for c in sorted(L.names):
        nb, sig = L.names[c]
        ri = L.cls2row.get(c)
        row = f'{ri} {L.rows[ri][0][1]}' if ri is not None else '- (no row)'
        ops = L.ops[c]
        opt = f'{len(ops)}: ' + ' '.join(sorted(ops)[:4]) if ops else '0'
        page = ', '.join(sorted({PAGES[m] for m in mn[c] if m in PAGES})) or '-'
        g = ' '.join(sorted(runs.get(c, ()))) or '-'
        if c in ex:
            g += f' (excluded: {ex[c]})'
        out.append(f'{c:3d} | row {row} | {opt} | {" ".join(mn[c]) or "-"} | {nb} {sig or "(entry)"} | {page} | '
                   + (f'uses {use.get(c, 0)} | ' if use is not None else '') + g)
    miss = [c for c in sorted(L.names) if not runs.get(c) and c not in ex]
    if use is not None:                                  # the listing's classes no gate runs first, by uses
        miss = sorted(miss, key=lambda c: -use.get(c, 0))
    out.append('')
    out.append(f'# the classes no gate runs that are not excluded ({len(miss)})'
               + (', the listing\'s first, by uses' if use is not None else ''))
    out.append('not run: ' + ' '.join(str(c) for c in miss))
    open(os.path.join(GATES, 'coverage.txt'), 'w').write('\n'.join(out) + '\n')
    print(f'coverage: gates/coverage.txt ({len(L.names)} classes; not run {len(miss)}; excluded {len(ex)}'
          + (f'; the listing\'s classes {len(use)}' if use is not None else '') + ')')


def manual_run(L, C):
    """the manual's mnemonics (appendix A's index, PAGES) that a run class carries: (run, all, not run)"""
    mn = mnemonics(L)
    got = {m for c in C for m in mn.get(c, ())}
    got |= {a for a, b in ALIAS.items() if b in got}
    return sorted(m for m in PAGES if m in got), sorted(PAGES), sorted(m for m in PAGES if m not in got)


def check(files, lst=None):
    L = Layout()
    use = uses(L, lst)
    ex = exclusions()
    C, A, Wd, B = read_cov(files)
    rows_run = {L.cls2row[c] for c in C if c in L.cls2row}
    allw = [a for ri in L.words for a in L.words[ri]] + L.xexit
    sides = [(e, s) for ri in L.cond for e in L.cond[ri] for s in (0, 1)]
    both = [e for ri in L.cond for e in L.cond[ri] if 2 * e in B and 2 * e + 1 in B]
    ncond = sum(len(v) for v in L.cond.values())
    mrun, mall, mnot = manual_run(L, C)
    xit = [e for ri in L.cond for e in L.cond[ri] if L.condname[e] == 'xit']
    print(f'coverage: classes run {len(C)} / {L.ncls}; rows run {len(rows_run)} / {len(L.rows)}; ROM B words run '
          f'{len(Wd)} / {L.nwords}; micro-addresses run {len([a for a in allw if a in A])} / {len(allw)}; branch '
          f'words with both sides run {len(both)} / {ncond} (sides {len([1 for e, s in sides if 2 * e + s in B])} / '
          f'{len(sides)}); the manual\'s instructions run {len(mrun)} / {len(mall)}'
          + ('' if use is None else f'; the listing\'s classes run {len([c for c in use if c in C])} / {len(use)}'))
    if mnot:
        print(f'  the manual\'s instructions not run: {" ".join(mnot)} (their classes are excluded: gates/gate2_exclude.txt)')
    miss = [c for c in sorted(L.names) if c not in C and c not in ex]
    exr = [c for c in ex if c in C]
    # rows of classes not excluded: words and branch sides not run
    need = {L.cls2row[c] for c in L.names if c not in ex and c in L.cls2row}
    for ri in sorted(need):
        mw = [a for a in L.words[ri] if a not in A]
        ms = [f'{e}:{L.condname[e]}:{"held" if s else "not"}' for e in L.cond[ri] for s in (0, 1)
              if 2 * e + s not in B]
        if mw or ms:
            print(f'  row {ri} {L.rows[ri][0][1]}: addresses not run {mw}; branch sides not run {ms}')
    mx = [a for a in L.xexit if a not in A]
    if mx:
        print(f'  the strings\' exit words: addresses not run {mx}')
    for c in miss:
        print(f'  NOT RUN: class {c} {L.names[c]} (row {L.cls2row.get(c)}'
              + ('' if use is None else f', uses {use.get(c, 0)}') + ')')
    for c in exr:
        print(f'  note: excluded class {c} {L.names[c]} was run')
    op = [ln for ln in open(OPEN) if ln.strip() and not ln.startswith('#')] if os.path.exists(OPEN) else []
    print(f'coverage: {len(miss)} classes not run that are not excluded ({len(ex)} excluded)'
          + ('' if not miss else ': FAIL'))
    return 1 if miss else 0


if __name__ == '__main__':
    a = sys.argv[1:]
    lst = None
    if '--uses' in a:
        k = a.index('--uses')
        lst = a[k + 1] if k + 1 < len(a) else sys.exit(__doc__)
        a = a[:k] + a[k + 2:]
    if a and a[0] == 'table':
        table(lst)
    elif a and a[0] == 'check':
        sys.exit(check(a[1:], lst))
    else:
        sys.exit(__doc__)
