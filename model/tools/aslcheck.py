#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Cross-check an ASL 78310 build against MAME's uPD78312 disassembler (build/dasm78k3).

For every instruction in the ASL listing, the binary is disassembled at that address and
must give the same length and the same mnemonic, and the instruction must not be DB/illegal.
Branch/call targets that ASL resolved from labels are checked too (MAME's decoded target must
equal the label value), and so are the register operands and the immediate values (NEC numbering,
RSS = 0).  Catches assembler encoding bugs such as ASL emitting 14 xx xx for "br !addr16" or the
plain register number in an rp1 field.

A second line, independent of MAME (whose uPD78312 table decodes them, as the uPD78312A does): no instruction may be
one of the uPD78312A / 78310A-only forms, MOVW rp1,!addr16 (09 80-87) and MOVW !addr16,rp1 (09 90-97): "16-bit data
transfer instructions between memory and register pair ... uPD78312A Yes, uPD78312 No" (NEC IEU-1265D, Table 1-2,
p. 1-21 = PDF 40). The vendored ASL refuses them for cpu 78310 (asm/test78k3/aform_fail.txt, make check-asl); this catches a regression.

Usage: aslcheck.py image.bin listing.lst [--base 0]
       aslcheck.py --selftest      (fixed cases, the A-form rule on a made-up listing and its plant)
"""
import argparse
import re
import subprocess
import sys
import os

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.append(HERE)
from cpuroot import WORK  # noqa: E402  build/: the work tree (model/tools/cpuroot.py)
DASM = os.path.join(WORK, 'build', 'dasm78k3')
LINE = re.compile(r'^\s*\d+/\s*([0-9A-F]+) : ((?:[0-9A-F]{2} )+)\s*(.*)$')
# ASL pseudo-ops that produce bytes but are not instructions
PSEUDO = {'DB', 'DW', 'BYTE', 'WORD', 'DC', 'DS'}
# ASL mnemonics MAME spells differently
ALIAS = {'JMP': 'BR', 'BE': 'BZ', 'BNE': 'BNZ', 'BL': 'BC', 'BNL': 'BNC'}


# register operands: both sides reduced to NEC's numbers (R0-R15, RP0-RP7), for RSS = 0 (X/A/C/B = R0-R3, AX/BC = RP0/RP1)
REGTOK = re.compile(r'(?<![\w.$!])(RP[0-7]|R1[0-5]|R[0-9]|VPL|VPH|UPL|UPH|VP|UP|DE|HL|SP|AX|BC|A|X|B|C|E|D|L|H)(?!\w)')
REGNUM = {'X': 'R0', 'A': 'R1', 'C': 'R2', 'B': 'R3', 'VPL': 'R8', 'VPH': 'R9', 'UPL': 'R10', 'UPH': 'R11', 'E': 'R12', 'D': 'R13',
          'L': 'R14', 'H': 'R15', 'AX': 'RP0', 'BC': 'RP1', 'VP': 'RP4', 'UP': 'RP5', 'DE': 'RP6', 'HL': 'RP7'}


def a_only(bs):
    """the uPD78312A-only encodings (Table 1-2; codes p. 10-44 = PDF 291: 0000 1001, 1000 0Q2Q1Q0 / 1001 0Q2Q1Q0)"""
    return len(bs) >= 2 and bs[0] == 0x09 and (bs[1] & 0xe8) == 0x80


def regs(operands):
    return [REGNUM.get(t, t) for t in REGTOK.findall(operands.upper())]


def imms(operands, syms):
    """values of the '#' operands that are plain numbers (or known symbols); None when one is an expression (the
    whole operand up to the next comma is taken: "#errtab-2" is an expression, not the symbol ERRTAB)"""
    out = []
    for t in (x.strip() for x in re.findall(r'#\s*([^,]+)', operands.upper())):
        if re.fullmatch(r'[0-9][0-9A-F]*H', t):
            out.append(int(t[:-1], 16))
        elif re.fullmatch(r'[0-9]+', t):
            out.append(int(t))
        elif t in syms:
            out.append(syms[t])
        else:
            return None
    return out


def parse_listing(path):
    insns = []
    syms = {}
    macro = None   # (addr, invocation) of the last "(MACRO)" line: check its expansion as that insn
    for ln in open(path, encoding='latin-1'):
        mm = re.match(r'^\s*\d+/\s*([0-9A-F]+) : \(MACRO\)\[\d+\]\s*(.*)$', ln)
        if mm:
            macro = (int(mm.group(1), 16), mm.group(2).split(';')[0].strip())
            continue
        m = LINE.match(ln)
        if m:
            addr = int(m.group(1), 16)
            bs = bytes.fromhex(m.group(2))
            src = m.group(3).split(';')[0].strip()
            src = re.sub(r'^\w+:\s*', '', src)
            if macro and macro[0] == addr:
                src = macro[1]
            macro = None
            if src:
                insns.append((addr, bs, src))
        for name, val in re.findall(r'\b([A-Z_][A-Z0-9_]*) :\s+([0-9A-F]+) C\b', ln):
            syms[name] = int(val, 16)
    return insns, syms


def selftest():
    """imms on fixed cases (among them "#errtab-2", which must not be read as the symbol alone)"""
    syms = {'ERRTAB': 0x4B0}
    cases = [('a,#12h', [0x12]), ('a,#10', [10]), ('hl,#errtab', [0x4B0]), ('hl,#errtab-2', None),
             ('ax,#errtab+1', None), ('saddr,#55h', [0x55]), ('a,#0ffh', [0xFF])]
    bad = [(op, imms(op, syms), want) for op, want in cases if imms(op, syms) != want]
    for op, got, want in bad:
        print(f'aslcheck selftest: imms({op!r}) = {got}, expected {want}')
    return not bad


def check(image, listing, base=0, a_rule=True):
    """the problems of one build, as printable lines, and the number of instructions checked; a_rule=False only for
    the selftest's plant (the A-form rule off: MAME alone must miss the A form)"""
    img = open(image, 'rb').read()
    out = subprocess.run([DASM, image, '%x' % base], capture_output=True, text=True, check=True).stdout
    dis = {}
    for line in out.splitlines():
        ad, n, fl, txt = line.split('\t', 3)
        dis[int(ad, 16)] = (int(n), txt.strip())
    insns, syms = parse_listing(listing)
    problems = []
    checked = 0
    for addr, bs, src in insns:
        mn = src.split()[0].upper()
        if mn in PSEUDO or mn.endswith('MACRO') or img[addr - base:addr - base + len(bs)] != bs:
            if mn not in PSEUDO and img[addr - base:addr - base + len(bs)] != bs:
                problems.append(f'{addr:04X}: image bytes differ from listing ({bs.hex()})')
            continue
        checked += 1
        n, txt = dis[addr]
        dmn = txt.split()[0] if txt else ''
        bad = []
        if a_rule and a_only(bs):
            bad.append('uPD78312A-only form (09 80-87 / 09 90-97, NEC IEU-1265D Table 1-2): not on the uPD78312')
        if n != len(bs):
            bad.append(f'length {n} != {len(bs)}')
        if txt.startswith('DB ') or dmn == 'DB':
            bad.append('illegal opcode')
        if ALIAS.get(mn, mn) != dmn:
            bad.append(f'mnemonic {dmn} != {mn}')
        # label operand: compare resolved target with MAME's decoded target
        lab = re.search(r'(?:^|[\s,!$])([A-Za-z_]\w*)\s*$', src[len(mn):])
        if lab and lab.group(1).upper() in syms and mn.startswith(('B', 'CALL', 'DBNZ', 'J')):
            want = syms[lab.group(1).upper()]
            got = re.findall(r'[!$]([0-9A-F]+)H', txt)
            if not got or int(got[-1], 16) != want:
                bad.append(f'target {got[-1] if got else "?"} != {want:04X}')
        # register operands (catches wrong register encodings, e.g. the rp1 field) and immediate values
        if regs(src[len(mn):]) != regs(txt[len(dmn):]):
            bad.append('register operands differ')
        want = imms(src[len(mn):], syms)
        got = [int(x, 16) for x in re.findall(r'#([0-9A-F]+)H', txt)]
        if want is not None and want != got and not mn.startswith(('SH', 'RO')):
            bad.append(f'immediate {got} != {want}')
        if bad:
            problems.append(f'{addr:04X}: {bs.hex():<10} {src:<28} MAME: {txt:<28} <- ' + '; '.join(bad))
    return problems, checked


def selftest_a_rule():
    """the A-form rule on the listing a regressed ASL would write (`movw hl,0fe80h` = 09 87 80 FE and
    `movw !1234h,de` = 09 95 34 12, the bytes the vendored ASL emitted before its patch) beside two proper forms:
    the rule flags exactly the two; the plant (the rule off) must miss both, i.e. MAME's checks alone pass them"""
    import tempfile
    rows = [(0x2000, '1C 80', 'movw ax,0fe80h'), (0x2002, '09 87 80 FE', 'movw hl,0fe80h'),
            (0x2006, '09 95 34 12', 'movw !1234h,de'), (0x200A, '1A 80', 'movw 0fe80h,ax')]
    img = bytearray(0x2010)
    lst = []
    for i, (ad, hx, src) in enumerate(rows):
        bs = bytes.fromhex(hx)
        img[ad:ad + len(bs)] = bs
        lst.append(f'{i + 3:6d}/{ad:6X} : {hx + " ":<24}\t{src}')
    with tempfile.TemporaryDirectory() as d:
        ip, lp = os.path.join(d, 'a.bin'), os.path.join(d, 'a.lst')
        open(ip, 'wb').write(img)
        open(lp, 'w').write('\n'.join(lst) + '\n')
        on, n_on = check(ip, lp)
        off, n_off = check(ip, lp, a_rule=False)
    want = ['2002', '2006']
    ok = True
    if n_on != len(rows) or [p[:4] for p in on] != want or not all('uPD78312A-only' in p for p in on):
        print(f'aslcheck selftest: the A-form rule must flag exactly {want} of {len(rows)}, got {n_on} checked: {on}')
        ok = False
    if off or n_off != len(rows):
        print(f'aslcheck selftest: the plant (rule off) must pass all {len(rows)} (MAME decodes the A forms), got: {off}')
        ok = False
    if ok:
        print(f'aslcheck selftest: A-form rule: {len(on)} of {n_on} flagged (2002, 2006); plant a-rule-off: missed '
              '(MAME\'s checks alone pass the A forms), as expected')
    return ok


def main():
    if sys.argv[1:] == ['--selftest']:
        ok = selftest() & selftest_a_rule()
        print(f'aslcheck selftest: {"PASS" if ok else "FAIL"}')
        sys.exit(0 if ok else 1)
    ap = argparse.ArgumentParser()
    ap.add_argument('image')
    ap.add_argument('listing')
    ap.add_argument('--base', type=lambda x: int(x, 0), default=0)
    a = ap.parse_args()
    problems, checked = check(a.image, a.listing, a.base)
    for p in problems:
        print(p)
    print(f'aslcheck: {checked} instructions checked, {len(problems)} problems')
    if not checked:
        print('aslcheck: FAIL: no instruction checked (the listing\'s format not read?): a check over nothing must not pass')
    sys.exit(1 if problems or not checked else 0)


if __name__ == '__main__':
    main()
