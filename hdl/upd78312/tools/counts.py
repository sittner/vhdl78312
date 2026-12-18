#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Gate 2's state counts against the manual's Table 10.1 (hdl/upd78312/README.md 2.4, 4.7): every instruction
gate 2 runs, by its class and the form the table distinguishes, the row's words against the manual's count.

The measurement: tb_core.vhd's COV file `.rows` (one line per row run: class, words, the PC at its start). A row's
words are the instruction's states when no word stands (cpu.md 4.4); the 01 prefix's row and the row behind it are
one instruction (the manual's sfr forms).

The expectation comes from the manual only: docs/upd78312/timing_part1.csv / timing_part2.csv (the transcripts of
Table 10.1 [M p.10-8 - 10-32]; part 1 is printed 10-8 - 10-16, part 2 names its page per row), under the table's own
conditions: the number before "/" for saddr operands in FE20H - FEFFH and the one after it for FF00H - FF1FH (its
symbol (iii)); the first of "a, b" for register indirect and the second for the other modes (its table on 10-7);
taken / not taken (symbol (ii)); n = the shift count, the registers of a list, the elements until the string ends
(symbol (i)). Which form and which condition an instance is comes from its class (the decode), the assembled text
(gate2.lst) and, for the conditions decided at run time, from the program: a branch is taken when the next row starts
at its target (the listing's label), a string's n is stated by the case that wrote it (gate2_cases.Cases.nstr; a
string left for a request is not compared: the manual's interrupted count is not judged, the way out is the core's: cpu.md 7, two-phase.md 5.1).

ONE rule between the two countings (README 4.7): the manual counts states with the operands in internal memory; an
access to the SFR area (FF00H - FFFBH) is a cycle of 3 states, one more than internal RAM's 2 (cpu.md 3.1.1), so
**manual states = the row's words + one per access to the SFR area** (SP and the PSW at FFFCH - FFFFH are 2-state
cycles: none). The accesses of an instance are its operation's ([DS p.32 - 43]): a source is read, a destination
written, an operand both read and written by XCH, the ALU (CMP: read only), INC / DEC, DBNZ, the bit operations that
change a bit (SET1, CLR1, NOT1, MOV1 to the bit, BTCLR / BFSET when taken); the pointer of [saddrp] is read. No other
offset is applied; a class that needs one is a disagreement.

Verdicts: `equal` (every instance's words + the rule = the manual's count); `capture overrides` (the row differs from
the manual and a chip capture pins the row's count: gates/counts_evidence.txt, each entry with its source; the row
must equal the chip's count); `accepted against the manual` (no capture pins it; the row was accepted as built
[O]: gates/counts_accepted.txt, each entry with its reason, a probable misprint of the manual's or a figure no capture
can test; the row must equal the count listed there); `open` (any other difference: it must be listed on
gates/open_rows.txt, and gate 2 fails either way).

  counts.py again              the comparison again on gate 2's last run (build/hdl/cpu3/counts.txt)
"""
import ast
import collections
import csv
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)
sys.path.insert(0, HERE)
import coverage  # noqa: E402

DOCS = os.path.join(ROOT, 'docs', 'upd78312')
EVID = os.path.join(ROOT, 'hdl', 'upd78312', 'gates', 'counts_evidence.txt')
ACCEPTED = os.path.join(ROOT, 'hdl', 'upd78312', 'gates', 'counts_accepted.txt')
TABLE = os.path.join(ROOT, 'hdl', 'upd78312', 'gates', 'counts.txt')
ASLINC = os.path.join(ROOT, 'asm', 'asl-current', 'include', 'reg78310.inc')
WORD_MN = ('MOVW', 'XCHW', 'ADDW', 'SUBW', 'CMPW', 'INCW', 'DECW')
ALU = ('ADD', 'ADDC', 'SUB', 'SUBC', 'AND', 'OR', 'XOR')


def manual():
    """(mnemonic, operands) -> dict(states, notes, src)"""
    tab = {}
    for part in '12':
        path = os.path.join(DOCS, f'timing_part{part}.csv')
        for i, r in enumerate(csv.DictReader(open(path)), 2):
            page = re.search(r'p\.(10-\d+)', r['notes'])
            r['src'] = f'timing_part{part}.csv:{i} [M {"p." + page.group(1) if page else "p.10-8 - 10-16"}]'
            tab[(r['mnemonic'], r['operands'].replace(' ', ''))] = r
    return tab


def formula(s, n):
    """'5' / '4+3n' / '41+4n' -> int (n needed for a formula)"""
    m = re.fullmatch(r'(\d+)(?:\+(\d+)n)?', s)
    if not m:
        raise ValueError(s)
    if m.group(2) and n is None:
        raise ValueError(f'{s}: n not known')
    return int(m.group(1)) + (int(m.group(2)) * n if m.group(2) else 0)


def expected(r, cond):
    """the manual's states for the row r under the conditions cond (sfrarea, alt, taken, n)"""
    notes = r['notes']
    if cond.get('taken') is not None:
        if cond.get('sfrarea'):
            m = re.search(r'FF1FH: taken (\d+) / not taken (\d+)', notes)
        else:
            m = re.search(r'taken (\d+) / not taken (\d+)', notes)
        if not m:
            raise ValueError('no taken / not taken in the table')
        return int(m.group(1) if cond['taken'] else m.group(2))
    if cond.get('sfrarea'):
        m = re.search(r'FF1FH\)?: (\d+)', notes)
        if not m:
            raise ValueError('no SFR-area count in the table')
        return int(m.group(1))
    if cond.get('alt'):
        m = re.search(r'states ""?(\d+), (\d+)', notes)
        if not m:
            raise ValueError('no second count for the mode in the table')
        return int(m.group(2))
    return formula(r['states'], cond.get('n'))


def symbols():
    sy = {'pswl': 0xfffe, 'pswh': 0xffff}
    for ln in open(ASLINC):
        m = re.match(r'(\w+)\s+equ\s+0([0-9a-f]+)h', ln, re.I)
        if m:
            sy[m.group(1).lower()] = int(m.group(2), 16)
    return sy


def listing(path):
    """address -> (length, mnemonic, operand texts); labels"""
    ins, lab = {}, {}
    for ln in open(path, errors='replace'):
        m = re.match(r'\s*\d+/\s*([0-9A-F]+) :\s+((?:[0-9A-F]{2} )+)\s*(.*)', ln)
        if not m:
            continue
        a, by, src = int(m.group(1), 16), m.group(2).split(), m.group(3)
        src = src.split(';')[0]
        lm = re.match(r'\s*(\w+):\s*(.*)', src)
        if lm:
            lab[lm.group(1).lower()] = a
            src = lm.group(2)
        p = src.split(None, 1)
        if not p or p[0].lower() in ('db', 'dw', 'org', 'equ', 'include', 'cpu', 'page', 'end'):
            continue
        ops = [o.strip().lower() for o in re.split(r',(?![^\[]*\])', p[1])] if len(p) > 1 else []
        ins[a] = (len(by), p[0].upper(), ops, by)
    return ins, lab


def addr_of(t, sy):
    """an operand text that names an address (a number or an SFR name; a bit operand's byte) -> the address"""
    t = t.lstrip('/').split('.')[0]
    m = re.fullmatch(r'0?([0-9a-f]+)h', t)
    if m:
        return int(m.group(1), 16)
    return sy.get(t)


def form(sig, nb, mn, ops, pre):
    """the class signature (and the instance's text) -> the manual's operand column, and per operand its kind
    ('mem' / 'saddr' / 'sfr' / 'reg' / ...) for the access rule"""
    m0, _, os_ = sig.strip().partition(' ')
    parts = [p for p in os_.split(',') if p] if os_ else []
    word = mn in WORD_MN or mn in ('MULUW', 'DIVUX', 'SHRW', 'SHLW')
    out = []
    for j, o in enumerate(parts):
        other = parts[1 - j] if len(parts) == 2 else None
        if o == 'R8':
            if mn in ('MULU', 'DIVUW', 'INC', 'DEC'):
                out.append('r1')
            elif mn == 'DBNZ':
                out.append('r2')
            elif m0 == 'SHIFT':
                out.append('r1')
            elif mn in ('MOV', 'XCH') and other == 'R8':
                out.append(('A' if j == 0 else 'r1') if nb == 1 else ('r' if j == 0 else 'r1'))
            elif other == 'R8':
                out.append('r' if j == 0 else 'r1')
            elif other == 'IMM':
                out.append('r1' if mn == 'MOV' else 'A')
            elif mn.startswith('CMPM') or mn in ('MOVM', 'XCHM'):
                out.append('A')
            else:
                out.append('A')
        elif o == 'R16':
            if mn in ('INCW', 'DECW'):
                out.append('rp2')
            elif mn in ('MULUW', 'DIVUX', 'BR', 'CALL') or m0 == 'SHIFT':
                out.append('rp1')
            elif other == 'R16':
                out.append('rp' if j == 0 else 'rp1')
            elif other == 'IMM':
                out.append('rp1' if mn == 'MOVW' else 'AX')
            else:
                out.append('AX')
        elif o == 'IMM':
            out.append('n' if m0 == 'SHIFT' else '#word' if word else '#byte')
        elif o in ('saddr', 'sfr'):
            k = 'sfr' if (o == 'sfr' or pre) else 'saddr'
            t = ops[j] if j < len(ops) else ''
            if k == 'sfr' and mn == 'MOV' and t in ('pswl', 'pswh'):
                out.append(t.upper())                   # MOV PSWL,#byte / PSWL,A / A,PSWL: rows of their own
            else:
                out.append(k + ('p' if word else ''))
        elif o == 'addr16':
            out.append('!addr16')
        elif o == '[S]':
            out.append('[saddrp]')
        elif o in ('[P]', '[+]', '[-]', '[D]', '[X8]', '[X16]', '[D4]', '[X84]'):
            if mn in ('ROR4', 'ROL4', 'BR', 'CALL'):
                out.append('[rp1]')
            elif m0 in ('MOVM', 'XCHM', 'MOVBK', 'XCHBK') or m0.startswith('CMPM') or m0.startswith('CMPBK'):
                out.append({'[+]': '[DE+]', '[-]': '[DE-]'}[o] if j == 0 else {'[+]': '[HL+]', '[-]': '[HL-]'}[o])
            else:
                out.append('mem')
        elif o.startswith('bit('):
            x = o[4:-1]
            t = ops[j] if j < len(ops) else ''
            inv = '/' if t.startswith('/') else ''
            if x == 'sfr' and nb == 1:
                out.append('CY')
            elif x == 'saddr':
                out.append(inv + ('sfr.bit' if pre else 'saddr.bit'))
            elif x == 'R8':
                out.append(inv + ('X.bit' if t.lstrip('/').startswith('x') else 'A.bit'))
            else:
                psw = t.lstrip('/').split('.')[0] in ('pswl', 'pswh')
                out.append(inv + (t.lstrip('/').split('.')[0].upper() + '.bit' if psw else 'sfr.bit'))
        elif o == 'TGT':
            out.append('!addr11' if mn == 'CALLF' else '!addr16' if mn == 'CALL' or (mn == 'BR' and nb == 3)
                       else '$addr16')
        elif o == 'LIST':
            out.append('PSW' if nb == 1 else 'post')
        elif o == 'SP':
            out.append('SP')
        elif o == 'CY':
            out.append('CY')
        elif o == 'RB':
            out.append('RBn')
        elif o == 'ALT':
            out.append('ALT')
        else:
            out.append(o)
    if mn == 'CALLT':
        out = ['[addr5]']
    if mn == 'MOV' and nb == 4 and parts == ['sfr', 'IMM'] and ops and ops[0] in ('stbc', 'wdm'):
        out = [ops[0].upper(), '#byte']
    if mn == 'MOVW' and out == ['SP', '#word']:
        pass
    return ','.join(out)


# the operation's accesses per operand position (the access rule; [DS p.32 - 43])
def accesses(mn, n_ops, taken):
    """-> per operand position 'r', 'w', 'rw' or '' (no memory access counted)"""
    if mn in ('MOV', 'MOVW'):
        return ['w', 'r'][:n_ops]
    if mn in ('XCH', 'XCHW'):
        return ['rw', 'rw'][:n_ops]
    if mn in ALU + ('ADDW', 'SUBW'):
        return ['rw', 'r'][:n_ops]
    if mn in ('CMP', 'CMPW'):
        return ['r', 'r'][:n_ops]
    if mn in ('INC', 'DEC', 'INCW', 'DECW', 'DBNZ', 'SET1', 'CLR1', 'NOT1'):
        return ['rw', ''][:n_ops]
    if mn == 'MOV1':
        return None                                     # by position of the bit operand (below)
    if mn in ('AND1', 'OR1', 'XOR1'):
        return ['', 'r'][:n_ops]
    if mn in ('BT', 'BF'):
        return ['r', ''][:n_ops]
    if mn in ('BTCLR', 'BFSET'):
        return ['rw' if taken else 'r', ''][:n_ops]
    return [''] * n_ops


def sfr_accesses(mn, sig, ops, pre, taken, sy):
    """the instance's accesses to the SFR area FF00H - FFFBH (the rule)"""
    parts = [p for p in sig.strip().partition(' ')[2].split(',') if p]
    acc = accesses(mn, len(parts), taken)
    if acc is None:                                     # MOV1 CY,bit: read; MOV1 bit,CY: read and write
        acc = ['', 'r'] if parts[0] == 'CY' else ['rw', '']
    k = 0
    for j, o in enumerate(parts):
        if o not in ('saddr', 'sfr', '[S]') and not (o.startswith('bit(') and o != 'bit(R8)'):
            continue
        if j >= len(ops):
            continue
        a = addr_of(ops[j].strip('[]'), sy)
        if o == '[S]':                                  # the pointer is read; the access below goes through it
            a = addr_of(ops[j].strip('[]'), sy)
            if a is not None and 0xff00 <= a <= 0xfffb:
                k += 1
            continue
        if a is None:
            continue
        if pre and o == 'saddr':
            a = 0xff00 | (a & 0xff)
        if 0xff00 <= a <= 0xfffb:
            k += len(acc[j]) if j < len(acc) else 0
    return k


def instances(lst, rows, nstr):
    """-> list of dict(cls, words, pc, mn, ops, csvops, cond, sfr, why)"""
    L = coverage.Layout()
    ins, lab = listing(lst)
    sy = symbols()
    recs = [tuple(int(x) for x in ln.split()) for ln in open(rows) if ln.strip()]
    pre_cls = {c for c, k in L.names.items() if k == (1, '01 prefix')}
    out = []
    k = 0
    while k < len(recs):
        c, w, pc = recs[k]
        nb, sig = L.names[c]
        nxt = recs[k + 1] if k + 1 < len(recs) else None
        k += 1
        if nb == 0 or pc not in ins:
            continue
        pre = False
        words = w
        if c in pre_cls:
            if nxt is None or nxt[2] != pc + 1:
                continue
            c, w2, _ = nxt
            nb, sig = L.names[c]
            words += w2
            pre = True
            nxt = recs[k + 1] if k + 1 < len(recs) else None
            k += 1
        ln, mn, ops, by = ins[pc]                     # (a prefixed instruction is one listing line with its 01)
        d = dict(cls=c, sig=sig, nb=nb, words=words, pc=pc, mn=mn, ops=ops, pre=pre, cond={}, why=None)
        m0 = sig.strip().split(' ')[0]
        # conditions of the instance
        if any(o.startswith('[') and o not in ('[P]', '[+]', '[-]', '[S]') for o in sig.split(' ', 1)[-1].split(',')):
            d['cond']['alt'] = True
        if 'TGT' in sig and mn not in ('BR', 'CALL', 'CALLF'):
            tgt = lab.get(ops[-1].lstrip('$'))
            if nxt is None or tgt is None:
                d['why'] = 'branch: next row or target not known'
            else:
                d['cond']['taken'] = nxt[2] == tgt
        nent = nxt is not None and L.names[nxt[0]][0] == 0
        if m0 in ('MOVM', 'XCHM', 'MOVBK', 'XCHBK') or m0.startswith('CMPM') or m0.startswith('CMPBK'):
            if nent:
                d['why'] = 'a string left for a request (not judged: the way out is the core\'s: cpu.md 7, two-phase.md 5.1)'
            elif pc not in nstr:
                d['why'] = 'a string whose n the case does not state'
            else:
                n_ = nstr[pc]
                d['cond']['n'] = n_[0] if isinstance(n_, tuple) else n_
                if isinstance(n_, tuple) and (m0.startswith('CMPM') or m0.startswith('CMPBK')):
                    d['cond']['end'] = n_[1]
        if m0 == 'SHIFT':
            d['cond']['n'] = int(ops[1].rstrip('h'), 16 if ops[1].endswith('h') else 10)
        if m0 in ('PUSH', 'POP', 'PUSHU', 'POPU') and nb == 2:
            d['cond']['n'] = len(ops)
            d['post'] = int(by[1], 16)
        if any(o in ('saddr', 'bit(saddr)') for o in sig.split(' ', 1)[-1].split(',')) and not pre:
            sp_ = [(addr_of(t, sy) or 0) >= 0xff00 for t, o in zip(ops, sig.split(' ', 1)[-1].split(','))
                   if o in ('saddr', 'bit(saddr)')]
            if all(sp_):
                d['cond']['sfrarea'] = True
            elif any(sp_):
                d['why'] = ('one of two saddr operands in FF00H - FF1FH: the table\'s symbol (iii) gives no count '
                            'for it')
        d['csvops'] = form(sig, nb, mn, ops, pre)
        d['sfr'] = sfr_accesses(mn, sig, ops, pre, d['cond'].get('taken'), sy)
        if d['cond'].get('sfrarea'):
            d['sfr_manual'] = True
        out.append(d)
    return out


def evidence(path=EVID):
    """gates/counts_evidence.txt (or counts_accepted.txt, the same format): (mnemonic, operands, condition or '*') ->
    (the chip's states: a number, a formula in n, or 'list', with its source)"""
    ev = {}
    if os.path.exists(path):
        for ln in open(path):
            if ln.strip() and not ln.startswith('#'):
                p = [x.strip() for x in ln.split(' | ')]
                if len(p) != 5:
                    sys.exit(f'counts: {path}: five fields expected: {ln.strip()}')
                ev[(p[0], p[1], p[2])] = (p[3], p[4])
    return ev


def chip_list(mn, post):
    """a stack list's states as the chip runs it (cpu.md 3.2.3 [C: check-machine stored, time, irq]: "the lists end
    behind the last set bit of the list byte (the manual's 41 + 4n is the loop over all eight bits)"): the manual's
    terms (PUSH 41 + 4n = 9 + 8 x 4 + 4n: 4 per bit, 4 more per register; POP 41 + 5n: 5 more; PUSHU / POPU one
    more in front) with the bits behind the last set bit left out (PUSH from bit 7 down, POP from bit 0 up)"""
    push = mn.startswith('PUSH')
    bits = [post >> b & 1 for b in (range(7, -1, -1) if push else range(8))]
    last = max([i for i, x in enumerate(bits) if x], default=-1)
    st = 9 + (1 if mn.endswith('U') else 0)
    for x in bits[:last + 1]:
        st += 4 + ((4 if push else 5) if x else 0)
    return st


def chip_count(chip, cond, post):
    f = chip[0]
    if f == 'list':
        return chip_list(*post) if post else None
    try:
        return formula(f.replace(' ', ''), cond.get('n'))
    except ValueError:
        return None


def condtext(cond):
    t = []
    if cond.get('sfrarea'):
        t.append('FF00H-FF1FH')
    if cond.get('alt'):
        t.append('base / index')
    if cond.get('taken') is not None:
        t.append('taken' if cond['taken'] else 'not taken')
    if cond.get('n') is not None:
        t.append(f'n={cond["n"]}')
    if cond.get('end'):
        t.append(f'ended by its {cond["end"]}')
    return ', '.join(t) or '-'


def compare(lst, rows, nstr):
    """-> (groups: [(cls, sig, form, cond, manual, src, measured set, sfr, verdict, note)], not compared: [...])"""
    tab = manual()
    ev = evidence()
    acc = evidence(ACCEPTED)
    grp = collections.OrderedDict()
    skip = collections.Counter()
    for d in instances(lst, rows, nstr):
        if d['why']:
            skip[(d['sig'], d['why'])] += 1
            continue
        mn = d['mn']
        key = (mn, d['csvops'])
        r = tab.get(key)
        ct = condtext(d['cond'])
        g = (d['cls'], d['sig'].strip(), mn, d['csvops'], ct)
        e = grp.setdefault(g, dict(r=r, cond=d['cond'], meas=collections.Counter(), sfr=set(), err=None, chip=set(),
                                   inst=[]))
        e['meas'][d['words']] += 1
        e['sfr'].add(d['sfr'])
        e['inst'].append(d)
    res = []
    for (c, sig, mn, ops, ct), e in grp.items():
        r = e['r']
        if r is None:
            res.append((c, sig, f'{mn} {ops}', ct, None, 'not in Table 10.1', e['meas'], e['sfr'], 'not in the table',
                        ''))
            continue
        try:
            man = expected(r, e['cond'])
        except ValueError as x:
            res.append((c, sig, f'{mn} {ops}', ct, None, r['src'], e['meas'], e['sfr'], 'not comparable', str(x)))
            continue
        # the rule: manual = words + SFR-area accesses
        got = {w + s for w in e['meas'] for s in e['sfr']} if len(e['sfr']) == 1 else None
        if got is None:
            res.append((c, sig, f'{mn} {ops}', ct, man, r['src'], e['meas'], e['sfr'], 'open',
                        'instances with different SFR accesses in one group'))
            continue
        if got == {man}:
            v, note = 'equal', ''
        else:
            chip = ev.get((mn, ops, ct)) or ev.get((mn, ops, '*')) or next(
                (v_ for (m_, o_, c_), v_ in ev.items() if m_ == mn and o_ == ops and c_ not in ('*', '-')
                 and c_ in ct), None)
            # the chip's count per instance (a number, a formula in n, the lists' rule), against words + accesses
            cc = None if not chip else {chip_count(chip, d['cond'], (mn, d['post']) if 'post' in d else None)
                                        for d in e['inst']}
            ok = chip and None not in cc and all(d['words'] + d['sfr'] == chip_count(
                chip, d['cond'], (mn, d['post']) if 'post' in d else None) for d in e['inst'])
            ac = acc.get((mn, ops, ct)) or acc.get((mn, ops, '*'))
            if ac and not chip and all(d['words'] + d['sfr'] == chip_count(ac, d['cond'], None) for d in e['inst']):
                v, note = 'accepted against the manual', f'row {ac[0]}: {ac[1]}'
            elif ok:
                v, note = 'capture overrides', f'chip {"/".join(map(str, sorted(cc)))}: {chip[1]}'
            else:
                v, note = 'open', (f'chip {chip[0]} = {"/".join(map(str, sorted(x for x in cc if x is not None)))}'
                                   f' does not fit: {chip[1]}' if chip else '')
        res.append((c, sig, f'{mn} {ops}', ct, man, r['src'], e['meas'], e['sfr'], v, note))
    return res, skip


def write_table(res, skip, path=TABLE):
    cnt = collections.Counter(v for *_, v, _ in res)
    out = ['# hdl/upd78312/gates/counts.txt: generated by tools/gate2.py (tools/counts.py; README 4.7); do not edit',
           '# per class and form of Table 10.1 [M p.10-8 - 10-32] that gate 2 runs: class, signature, the manual\'s '
           'form, the condition, the manual\'s states (its source), the measured row words (count of instances), the '
           'SFR-area accesses (the one rule: manual = words + accesses), the verdict',
           f'# {len(res)} entries: ' + ', '.join(f'{k} {n}' for k, n in sorted(cnt.items()))]
    for c, sig, f, ct, man, src, meas, sfr, v, note in res:
        ms = ' '.join(f'{w}x{n}' for w, n in sorted(meas.items()))
        out.append(f'{c:3d} | {sig} | {f} | {ct} | {"-" if man is None else man} | {src} | {ms} | +{"/".join(map(str, sorted(sfr)))} | {v}'
                   + (f' | {note}' if note else ''))
    out.append('')
    out.append('# instances not compared (signature: reason, instances)')
    for (sig, why), n in sorted(skip.items()):
        out.append(f'# {sig.strip()}: {why} ({n})')
    open(path, 'w').write('\n'.join(out) + '\n')
    return cnt


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['again']:
        # the comparison again on gate 2's last run (its listing and .rows), without a simulation: for an edit of
        # this file or of gates/counts_evidence.txt (the program must be the one that ran)
        import gate2_cases
        W = os.path.join(WORK, 'build', 'hdl', 'cpu3')
        cs = gate2_cases.Cases(0x9000)
        cs.nstr.update({'g2mbk': 3, 'g2mvm': 4})            # (as gate2.py)
        cs.body()
        lab = listing(os.path.join(W, 'gate2.lst'))[1]
        res, skip = compare(os.path.join(W, 'gate2.lst'), os.path.join(W, 'gate2.cov.rows'),
                            {lab[k.lower()]: n for k, n in cs.nstr.items()})
        print(write_table(res, skip, os.path.join(W, 'counts.txt')))
    else:
        sys.exit(__doc__)
