#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Micro-programs by rule (instruction class x operand memory type), checked against the timer measurements of all
generated forms (fw/itest timing: 32 copies between TM0 reads, results per form).

  rules.py [--pbus] timing.json tres_dev.json   period per form: chip against rule model, summary per mnemonic
                                                --pbus: peripheral-bus model for the counter-unit SFRs (use_pbus)

Memory types of a data operand: EXT (external memory; [rp] modes and !abs point into the RAM area D1xx in the tests),
RAM (internal RAM, saddr FE20-FEFF), CNT (counter-unit SFRs CR00 / CR01, FF08-FF0B), PSW (FFFE / FFFF).
"""
import json
import re
import subprocess
import sys
from collections import defaultdict

sys.path.insert(0, __file__.rsplit('/', 1)[0])
import seqmodel as S

DUMP = 'build/hdl/dec78k3dump'

READ_ONLY = {'CMP', 'CMPW', 'MOV1', 'AND1', 'OR1', 'XOR1', 'BT', 'BF'}
ALU = {'ADD', 'ADDC', 'SUB', 'SUBC', 'AND', 'XOR', 'OR', 'CMP', 'ADDW', 'SUBW', 'CMPW'}

# data cycles per memory type and access (fitted on the traced forms, fit_2026-11-14.txt)
CYCLES = {
    ('EXT', 'R'): [('bus', 'R', 4)],
    ('EXT', 'W'): [('bus', 'W', 4)],
    ('EXT', 'RMW'): [('bus', 'R', 4), ('bus', 'W', 4)],
    ('EXT', 'ALUW'): [('bus', 'R', 4), ('exec', 1), ('bus', 'W', 4)],      # ALU with a memory destination
    ('EXT', 'WD'): [('bus', 'W', 4), ('bus', 'I', 1)],                     # store in a [base+disp] / index mode
    ('RAM', 'R'): [('bus', 'I', 2)],
    ('RAM', 'W'): [('bus', 'I', 2)],
    ('RAM', 'RMW'): [('bus', 'I', 1), ('exec', 1), ('bus', 'I', 2)],
    ('CNT', 'R'): [('bus', 'I', 3)],
    ('CNT', 'W'): [('bus', 'I', 1), ('exec', 2), ('bus', 'I', 1)],
    ('CNT', 'RMW'): [('bus', 'I', 1), ('exec', 3), ('bus', 'I', 1), ('exec', 3), ('bus', 'I', 1)],
    ('PSW', 'R'): [('bus', 'I', 1)],
    ('PSW', 'W'): [('bus', 'I', 1)],
    ('PSW', 'RMW'): [('bus', 'I', 1), ('bus', 'I', 1)],
}


BT_CNT = 1
SRC_CNT = [('bus', 'P', 3)]
SRC_RAM = []
CNT_EXTRA = True        # empirical extra states for immediate forms on CNT (replaced by the peripheral-bus model)


def use_pbus():
    """counter-unit model (the phase test, captured 2026-11-15; seqmodel README "Peripheral bus"): a counter-unit access is a cycle of
    at least 3 states that ends on the 3-state counter clock; a read ends on one phase, a write 2 states later (seqmodel
    cycle kinds PR / PW). ALU sfr,#imm: 1 state before the read. saddr,saddr forms that write a counter
    register: 3 states between the destination's read and write. Replaces the measured extra states for CNT."""
    global CNT_EXTRA, SRC_RAM, SRC_CNT, PBUS
    CNT_EXTRA = False
    PBUS = True
    CYCLES[('CNT', 'R')] = [('bus', 'PR', 3)]
    CYCLES[('CNT', 'W')] = [('exec', 1), ('bus', 'PW', 3)]
    CYCLES[('CNT', 'RMW')] = [('bus', 'PR', 3), ('bus', 'PW', 3)]
    SRC_RAM = [('bus', 'I', 1)]
    SRC_CNT = [('bus', 'PR', 3), ('exec', 1)]


PBUS = False


def memtype(a):
    if a >= 0xfffe:
        return 'PSW'
    if 0xff08 <= a <= 0xff0b:
        return 'CNT'
    if 0xfe00 <= a <= 0xfeff:
        return 'RAM'
    if a >= 0xff00:
        return 'SFR'
    return 'EXT'


def decode_all(blist):
    out = subprocess.run([DUMP, '--stdin'], input=''.join(' '.join(f'{x:02X}' for x in b) + ' 00 00 00 00\n' for b in blist),
                         capture_output=True, text=True, check=True).stdout.splitlines()
    return [(int(l.split()[0]), l.split()[1], l.split()[2:]) for l in out]


def program_rule(b, mn, ops, taken=False):
    n = len(b)
    if mn == 'MOV1' and b[0] == 0x02 and 0x10 <= b[1] < 0x20:       # MOV1 PSW bit,CY: one extra state
        return [('take', n), ('bus', 'I', 1)]
    if b[:2] in ([0x0b, 0xfc], [0x13, 0xfc]):            # MOVW SP,#word / MOVW SP,AX: SP written, 3 states
        return [('take', n), ('bus', 'I', 3)]
    if b[:2] == [0x11, 0xfc]:                            # MOVW AX,SP: 2 states
        return [('take', n), ('bus', 'I', 2)]
    prog, _ = S.program(b, mn, taken)
    if prog is not None:
        return prog
    if mn in ('RORC', 'ROR', 'SHR', 'SHRW', 'ROLC', 'ROL', 'SHL', 'SHLW'):
        c = (b[1] >> 3) & 7
        return [('take', 1), ('exec', 4 + 3 * c), ('take', 1)] if c > 1 else [('take', n)]
    mem = [o for o in ops if o.split(':')[0] in ('MEM', 'IND') or (o.startswith('BIT:') and not o.startswith('BIT:R8')
                                                                   and not o.startswith('BIT:/R8'))]
    if mn in ('MOV1', 'AND1', 'OR1', 'XOR1'):          # CY is a PSW bit, not the memory operand
        cyw = mn == 'MOV1' and ops[1] == 'BIT:FFFE.0'  # MOV1 bit,CY writes the bit
        mem = [x for x in mem if x != 'BIT:FFFE.0' or (cyw and x is ops[0])]
        ops = list(ops)
        if mem and mem[0].startswith('BIT:FFF'):         # a PSW bit (02 group): one extra state when written
            return [('take', n), ('exec', 1)] if cyw else [('take', n)]
    if not mem:
        return [('take', n)]
    o = mem[0]
    if o.startswith('IND'):
        mt = 'EXT'
    else:
        a = int(re.findall(r'[0-9A-F]{4}', o)[0], 16)
        mt = memtype(a)
    first = ops[0] == o
    if mn in ('XCH', 'XCHW') or (mn == 'MOV1' and ops[1] == 'BIT:FFFE.0' and o is ops[0]):
        acc = 'RMW'                                   # MOV1 bit,CY writes the byte back
    elif mn in READ_ONLY or not first:
        acc = 'R'
    elif mn in ('MOV', 'MOVW'):
        acc = 'W'
    else:
        acc = 'RMW'
    if mt == 'EXT' and o.startswith('IND') and acc == 'W':   # stores through [rp] / index modes: W + 1-state cycle
        acc = 'WD'
    if mt == 'EXT' and acc == 'RMW' and mn in ALU:
        acc = 'ALUW'
    cyc = CYCLES.get((mt, acc))
    if cyc is None:
        return None
    imm = any(x.startswith('IMM') for x in ops)
    k = n - 1 if imm else 1
    if mn in ('CMP', 'CMPW') and first and acc == 'R':
        cyc = cyc + [('bus', 'I', 1)]
    # measured extra states (empirical, fw/itest timing): immediate forms on counter-unit SFRs / PSW, PSW through sfr forms
    extra = 0
    if not CNT_EXTRA and mt == 'CNT':
        pass
    elif imm and mt == 'CNT' and acc == 'RMW':
        extra = 1 if mn in ('ADDW', 'SUBW') else 2
    elif imm and mt == 'CNT' and acc == 'R':
        extra = 1
    elif mt == 'PSW' and b[0] in (0x01, 0x08):
        extra = {'RMW': 3 if imm else 2, 'R': 1 if b[0] == 0x01 else 2, 'W': 1}.get(acc, 0)
    if extra:
        cyc = cyc + [('bus', 'I', extra)]
    src = [x for x in mem[1:] if x.startswith('MEM')]
    src_cnt = bool(src) and memtype(int(src[0][4:8], 16)) == 'CNT'
    if PBUS and imm and mt == 'CNT' and acc == 'RMW':  # ALU sfr,#imm: 1 state before the read
        cyc = [('exec', 1)] + cyc
    if PBUS and src and (src_cnt or mt == 'CNT'):     # saddr,saddr with a counter operand
        if mt == 'CNT' and acc == 'RMW':
            cyc = [('bus', 'PR', 3), ('exec', 3), ('bus', 'PW', 3)]
        elif mn in ('XCH', 'XCHW'):                   # the counter source is written too
            cyc = [c if c != ('exec', 1) else ('exec', 3) for c in cyc]
        cyc = (SRC_CNT if src_cnt else SRC_RAM) + cyc
    elif not CNT_EXTRA and src_cnt:
        cyc = SRC_CNT + cyc
    elif not CNT_EXTRA and src and mt == 'CNT':
        cyc = SRC_RAM + cyc
    wide = o.startswith('MEM') and n == 4 and b[0] == 0x09 or o.startswith('IND') and n == 4 and b[0] == 0x0a
    if wide:                                          # 16-bit address / displacement: all bytes before the cycle, 2 states
        return [('take', n), ('exec', 2)] + cyc
    if mn in ('BT', 'BF', 'BTCLR', 'BFSET') and b[0] == 0x08:   # bit test of saddr / sfr, then the branch
        prog = [('take', n - 1)] + cyc + [('bus', 'I', (3 if CNT_EXTRA else BT_CNT) if mt == 'CNT' else 1), ('take', 1)]
        return prog + [('exec', 4), ('branch',)] if taken else prog
    return [('take', k)] + cyc + ([('take', n - k)] if n - k else [])


def main():
    if '--pbus' in sys.argv:
        sys.argv.remove('--pbus')
        use_pbus()
    tests = json.load(open(sys.argv[1]))['tests']
    res = json.load(open(sys.argv[2]))['results']

    def ticks(r):
        x = bytes.fromhex(r)
        return ((x[20 + 0x1c] | x[20 + 0x1d] << 8) - (x[20 + 0x1e] | x[20 + 0x1f] << 8)) & 0xffff
    base = ticks(res[0])
    rows = []
    blist = [[x if isinstance(x, int) else 0 for x in t['bytes'] if x is not None] for t in tests[1:]]
    dec = decode_all(blist)
    per_mn = defaultdict(lambda: [0, 0, 0])
    for t, r, b, (length, mn, ops) in zip(tests[1:], res[1:], blist, dec):
        chip = (ticks(r) - base) * 6 / t['block']
        b = b[:length]
        # branch outcome (not recorded by the timing tests): the variant closer to the measurement
        prog = program_rule(b, mn, ops, False)
        if mn in S.BRANCHES:
            alt = program_rule(b, mn, ops, True)
            try:
                if alt and prog and abs(S.period(alt, len(b))[0] - chip) < abs(S.period(prog, len(b))[0] - chip):
                    prog = alt
            except RuntimeError:
                pass
        if prog is None:
            per_mn[mn][2] += 1
            continue
        if mn in ('BTCLR', 'BFSET') and b[0] == 0x08:   # first copy taken (bit changed), the rest not: not one program
            per_mn[mn][2] += 1
            continue
        try:
            p, _ = S.period(prog, len(b))
        except RuntimeError:
            per_mn[mn][2] += 1
            continue
        ok = abs(p - chip) < 0.6
        per_mn[mn][0 if ok else 1] += 1
        if not ok:
            rows.append(f'{" ".join(f"{x:02X}" for x in b):14s} {mn:6s} {" ".join(ops):40s} chip {chip:6.2f} model {p:6.2f}')
    tot = [sum(v[i] for v in per_mn.values()) for i in range(3)]
    for mn, (a, d, u) in sorted(per_mn.items(), key=lambda x: -x[1][1]):
        if d or u:
            print(f'{mn:8s} agree {a:4d}  differ {d:4d}  no rule {u:4d}')
    print(f'total: agree {tot[0]}, differ {tot[1]}, no rule {tot[2]}')
    open('build/itest/rules_diff.txt', 'w').write('\n'.join(rows) + '\n')


if __name__ == '__main__':
    main()
