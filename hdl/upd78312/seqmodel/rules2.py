#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Micro-programs per form for the state-by-state model (busq.py), and the check against all chip data:
bus patterns (results/busan_2026-11-14.txt, fw/itest/results/phase_2026-11-15) and timer periods (timing.json).

  rules2.py [-v]          summary; -v lists the differing forms
"""
import json
import re
import sys

sys.path.insert(0, __file__.rsplit('/', 1)[0])
sys.path.insert(0, __file__.rsplit('/', 1)[0] + '/../../../model/tools')
import need                                             # noqa: E402  the inputs' places (docs/checks.md)
import busq as B
import rules as R

READ_ONLY = R.READ_ONLY
ALU = R.ALU
BRANCHES = {'BNZ', 'BZ', 'BNC', 'BC', 'BNV', 'BV', 'BP', 'BN', 'BLT', 'BGE', 'BLE', 'BGT', 'BNH', 'BH', 'BF', 'BT', 'BFSET',
            'BTCLR', 'DBNZ', 'BR'}
WORD = {'MOVW', 'ADDW', 'SUBW', 'CMPW', 'XCHW'}

CYCLES = {
    ('EXT', 'R'): [('bus', 'R', 4)],
    ('EXT', 'W'): [('bus', 'W', 4)],
    ('EXT', 'RMW'): [('bus', 'R', 4), ('bus', 'W', 4)],
    ('EXT', 'ALUW'): [('bus', 'R', 4), ('exec', 1), ('bus', 'W', 4)],
    ('EXT', 'WD'): [('bus', 'W', 4)],                    # store through an index mode (the ALE pulse the first traces
                                                          # showed in its last state is off the grid: no cycle)
    ('EXT', 'WD1'): [('bus', 'X', 1), ('bus', 'W', 4, 0)],   # the 1-byte indirect stores: 1 held state, the write
    ('RAM', 'R'): [('bus', 'I', 2)],
    ('RAM', 'W'): [('bus', 'I', 2)],
    ('RAM', 'RMW'): [('bus', 'I', 2), ('bus', 'I', 2)],
    ('CNT', 'R'): [('bus', 'PR', 3)],
    ('CNT', 'W'): [('bus', 'PW', 3)],
    ('CNT', 'RMW'): [('bus', 'PR', 3), ('bus', 'PW', 3)],
    ('PSW', 'R'): [('bus', 'I', 1)],
    ('PSW', 'W'): [('bus', 'I', 1)],
    ('PSW', 'RMW'): [('bus', 'I', 1), ('bus', 'I', 1)],
}


XCH_SRC_W = True
WD_PAGE = True
CALL_EXEC = 4                                         # CALL !addr16: no displacement to add, 1 state less
BR_EXEC = 5                                           # taken relative branch: target ready 5 states after the last byte
CMP_FIRST = [('bus', 'I', 1)]                 # the compare after a memory-first read: a 1-state cycle
SRC = {'RAM': [('bus', 'I', 2)], 'CNT': [('bus', 'PR', 3)]}


def access(mn, ops):
    """(memory type, access, memory operand) of the data operand, or None"""
    mem = [o for o in ops if o.split(':')[0] in ('MEM', 'IND') or (o.startswith('BIT:') and not o.startswith('BIT:R8')
                                                                   and not o.startswith('BIT:/R8'))]
    if mn in ('MOV1', 'AND1', 'OR1', 'XOR1'):
        cyw = mn == 'MOV1' and ops[1] == 'BIT:FFFE.0'
        mem = [x for x in mem if x != 'BIT:FFFE.0' or (cyw and x is ops[0])]
    if not mem:
        return None
    o = mem[0]
    mt = 'EXT' if o.startswith('IND') else R.memtype(int(re.findall(r'[0-9A-F]{4}', o)[0], 16))
    first = ops[0] == o
    if mn in ('XCH', 'XCHW') or (mn == 'MOV1' and ops[1] == 'BIT:FFFE.0' and o is ops[0]):
        acc = 'RMW'
    elif mn in READ_ONLY or not first:
        acc = 'R'
    elif mn in ('MOV', 'MOVW'):
        acc = 'W'
    else:
        acc = 'RMW'
    if mt == 'EXT' and o.startswith('IND') and acc == 'W':
        acc = 'WD' if WD_PAGE else 'WD1'
    if mt == 'EXT' and acc == 'RMW' and mn in ALU:
        acc = 'ALUW'
    return mt, acc, o, mem


STRING = {0x00: 'W', 0x01: 'RW', 0x20: 'RW', 0x21: 'RRWW'}   # MOVM, XCHM, MOVBK, XCHBK (step-2 traces)
STRING_IT = {0x00: [('bus', 'W', 4), ('exec', 5)],
             0x01: [('bus', 'R', 4), ('bus', 'W', 4), ('exec', 6)],
             0x20: [('bus', 'R', 4), ('exec', 1), ('bus', 'W', 4), ('exec', 5)],
             0x21: [('bus', 'R', 4), ('exec', 1), ('bus', 'R', 4), ('bus', 'W', 4), ('exec', 1), ('bus', 'W', 4), ('exec', 5)]}
STRING_END = {0x00: 2, 0x01: 3, 0x20: 2, 0x21: 2}
for _op in (0x04, 0x05, 0x06, 0x07):                  # CMPME / CMPMNE / CMPMC / CMPMNC: R, 5 (step 4)
    STRING_IT[_op], STRING_END[_op] = [('bus', 'R', 4), ('exec', 5)], 2
for _op in (0x24, 0x25, 0x26, 0x27):                  # CMPBKE / CMPBKNE / CMPBKC / CMPBKNC: R, 1, R, 5 (step 4)
    STRING_IT[_op], STRING_END[_op] = [('bus', 'R', 4), ('exec', 1), ('bus', 'R', 4), ('exec', 5)], 2


# vectored interrupt entry (campaign trace irqtrace): 1 state after the instruction, flush and no prefetch;
# vector from the internal ROM (3-state internal cycle); PSW pushed (high byte first); 2 states; fetch at the jump-table
# entry; the return address pushed after that fetch
IRQ_ENTRY = [('stop',), ('exec', 1), ('bus', 'I', 3), ('bus', 'W', 4), ('bus', 'W', 4), ('exec', 2), ('branch',),
             ('bus', 'W', 4), ('bus', 'W', 4)]
# with CCW.TPF = 1 (step 4): the vector comes through the queue from 8000H + n, like CALLT's table: a branch to the
# vector entry (IRQ_ENTRY_TPF1), then the pseudo-instruction IRQ_VECTOR: low byte, PSW push, high byte, branch, PC push
IRQ_ENTRY_TPF1 = [('stop',), ('exec', 1), ('branch',)]
IRQ_VECTOR = [('take', 1), ('bus', 'W', 4), ('bus', 'W', 4), ('take', 1), ('exec', 1), ('branch',),
              ('bus', 'W', 4), ('bus', 'W', 4)]


# CALLT: a branch to the table entry, the table word taken through the queue (fetch cycles), a branch to the target,
# then the pushes (step 3). The table read is the pseudo-instruction CALLT_TABLE after CALLT in the stream.
CALLT_TABLE = [('take', 2), ('exec', 1), ('branch',), ('bus', 'W', 4), ('bus', 'W', 4)]
# macro service, one transfer (step 5): inserted between two instructions, no flush; the channel (MSP / MSC / SFRP in the
# register-bank area) is not accessed on the bus; 5 states with the bus held at the end (pointer / count update)
MS_HEAD = [('exec', 1), ('bus', 'X', 1), ('exec', 2)]   # captured 2026-11-17: 1 state, 1 state for which it needs the bus (held,
                                              # no ALE: a fetch in progress ends first), 2 states, then the transfer
MS_TAIL = [('exec', 4)]                       # the channel update: 4 states, the bus free (captured 2026-11-17; the earlier
                                              # "5 held states" were a full queue behind a transfer that came in place of
                                              # the next instruction)
MACRO_SERVICE = {
    'sfr->ext 8': [('bus', 'I', 3), ('bus', 'W', 4)] + MS_TAIL,
    'sfr->ext 16': [('bus', 'I', 3), ('bus', 'W', 4), ('bus', 'X', 2), ('bus', 'W', 4)] + MS_TAIL,
    'ext->cnt 8': [('bus', 'R', 4), ('bus', 'X', 1), ('bus', 'PW', 3)] + MS_TAIL,   # counter unit: on its clock
    'sfr->iram 8': [('bus', 'I', 3), ('bus', 'I', 2)] + MS_TAIL,
}


def program(b, mn, ops, taken=False, count=4):
    """micro-program of one instruction; count = C for the string instructions"""
    n = len(b)
    # ---- step 2 (fw/itest/step2.py traces): stack, returns, strings ----
    if b[0] in (0x35, 0x37):                          # PUSH / PUSHU list: bits 7..0, 4 states each, 2 writes per set bit
        # opcode freed, 2 states, the list byte, 6 states; scan from bit 7 down, 4 states per bit, a set bit adds
        # W, 1, W; the scan stops after the last set bit (campaign: PUSH 04); 1 state
        p = [('take', 1), ('release',), ('exec', 2), ('take', 1), ('exec', 6)]
        for bit in range(7, -1, -1):
            if not b[1] & ((2 << bit) - 1):
                break
            p += [('bus', 'W', 4), ('exec', 1), ('bus', 'W', 4), ('exec', 3)] if b[1] >> bit & 1 else [('exec', 4)]
        return p + [('exec', 1)]
    if b[0] in (0x34, 0x36):                          # POP / POPU list: set bits only (0 states for a zero bit)
        # opcode freed, 1 state, the list byte, 5 states (POPU 8: one capture); scan from bit 0 up, 4 states per bit
        # (campaign: POP 08, POPU 02), a set bit is R, 1, R, 4; the scan stops after the last set bit; 2 states
        p = [('take', 1), ('release',), ('exec', 1), ('take', 1), ('exec', 5)]
        for bit in range(8):
            if not b[1] >> bit:
                break
            p += [('bus', 'R', 4), ('exec', 1), ('bus', 'R', 4), ('exec', 4)] if b[1] >> bit & 1 else [('exec', 4)]
        return p + [('exec', 2)]
    if b[0] in (0x4a, 0x4b):                          # DI / EI: 5 states of execution (1 more when the opcode has just
        return [('take', 1), ('fresh', 1), ('release',), ('exec', 5)]   # come in); fetches take 4: the queue fills
    if 0xe0 <= b[0] <= 0xff:                          # CALLT [addr5]: branch to the table (CALLT_TABLE follows)
        return [('take', 1), ('exec', 1), ('branch',)]
    if b[:1] == [0x05] and len(b) > 1 and 0xd8 <= b[1] <= 0xdf:   # BRKCS RBn: opcode freed, 10 states (PC / PSW to
        return [('take', 2), ('release',), ('exec', 10), ('branch',)]   # the bank registers, not on the bus), branch
    if b[0] == 0x29:                                  # RETCS !addr16: target 1 state after the last byte; after the
        return [('take', 3), ('exec', 1), ('branch',), ('bus', 'X', 1)]   # target fetch 1 internal state (vector register)
    if b[0] == 0x2c:                                  # BR !addr16: absolute, target 4 states after the last byte
        return [('take', 3), ('exec', CALL_EXEC), ('branch',)]
    if b[0] == 0x49:                                  # PUSH PSW
        return [('take', 1), ('release',), ('exec', 2), ('bus', 'W', 4), ('bus', 'W', 4)]
    if b[0] == 0x48:                                  # POP PSW
        return [('take', 1), ('bus', 'R', 4), ('bus', 'R', 4)]
    if b[0] == 0x56:                                  # RET: two pops, target 1 state later
        return [('take', 1), ('release',), ('exec', 1), ('bus', 'R', 4), ('bus', 'R', 4), ('exec', 1), ('branch',)]
    if b[0] == 0x57:                                  # RETI: PC, then PSW; 1 internal state on the bus (no ALE)
        # (the next instruction starts 4 states later than after RET: seen with the target in internal RAM)
        return [('take', 1), ('release',), ('exec', 1), ('bus', 'R', 4), ('bus', 'R', 4), ('exec', 1), ('bus', 'R', 4), ('bus', 'R', 4),
                ('bus', 'X', 1), ('branch',), ('exec', 5)]
    if b[0] == 0x5e:                                  # BRK: as the interrupt entry after a 1-state decode (step 3)
        return [('take', 1), ('exec', 1)] + IRQ_ENTRY
    if b[0] == 0x90 + (b[0] & 7) and mn == 'CALLF':  # CALLF !addr11: target 1 state after the last byte, then the pushes
        return [('take', 2), ('release',), ('exec', 2), ('branch',), ('bus', 'W', 4), ('bus', 'W', 4)]
    if b[0] == 0x15 and b[1] in STRING_IT:           # string instructions: count iterations, the last without its gap
        it = STRING_IT[b[1]]
        return ([('take', 2), ('release',), ('exec', 1)] + it * (count - 1) + it[:-1] +
                [('exec', STRING_END[b[1]])])
    if mn in BRANCHES and (b[0] in range(0x80, 0x88) or b[0] in (0x02, 0x03, 0x07, 0x14, 0x32, 0x33)):
        return [('take', n), ('exec', BR_EXEC), ('branch',)] if taken else [('take', n)]
    if mn == 'CALL' and b[0] == 0x28:
        # CALL !addr16: all bytes, target 5 states later, refetch at the target, then the two pushes (no write gap)
        return [('take', 3), ('exec', CALL_EXEC), ('branch',), ('bus', 'W', 4), ('bus', 'W', 4)]
    if n == 1 and mn in ('SET1', 'CLR1', 'NOT1'):    # CY
        return [('take', 1), ('release',), ('exec', 3)]
    if b[:2] == [0x0b, 0xfc]:
        # MOVW SP,#word: a 4-byte immediate form: the immediate stays in the queue (no fetch when its last byte has come
        # in), then the 2-state cycle (captured 2026-11-17)
        return [('meta', {'keep_ofs': 1}), ('stake', 1), ('stake', 1), ('speek', 2), ('fresh', 1), ('bus', 'I', 2, 1)]
    if b[:2] == [0x13, 0xfc]:                            # MOVW SP,AX: SP written, 3 states
        return [('take', n), ('bus', 'I', 3)]
    if b[:2] == [0x11, 0xfc]:                            # MOVW AX,SP: 2 states
        return [('take', n), ('bus', 'I', 2)]
    if mn == 'MOV1' and b[0] == 0x02 and 0x10 <= b[1] < 0x20:
        return [('take', 2), ('bus', 'I', 1)]         # MOV1 PSW bit,CY: one 1-state cycle
    if n == 2 and b[0] in (2, 3, 5) and mn in ('MOV1', 'AND1', 'OR1', 'XOR1', 'SET1', 'CLR1', 'NOT1', 'SEL', 'INCW', 'DECW'):
        return [('take', 2)]                          # CY / PSW bits, SEL, INCW / DECW SP: fetch-bound
    if mn in ('MULU', 'DIVUW', 'MULUW', 'DIVUX'):
        # both bytes at decode, the opcode's slot freed (step 4: the queue fills with 3 bytes during MULU)
        return [('take', 2), ('release',), ('exec', {'MULU': 17, 'DIVUW': 25, 'MULUW': 26, 'DIVUX': 48}[mn])]
    if mn in ('RORC', 'ROR', 'SHR', 'SHRW', 'ROLC', 'ROL', 'SHL', 'SHLW'):
        # 4 + 3c states: the second byte one state after the first (a byte that has just come in costs 1), 3 + 3c; the
        # opcode's slot free (captured 2026-11-17: internal RAM, mask ROM, and shifts before a macro-service transfer)
        c = (b[1] >> 3) & 7
        return [('stake', 1), ('release',), ('stake', 1), ('fresh', 1), ('exec', 3 + 3 * c)]
    global WD_PAGE
    WD_PAGE = n != 1                                  # the 1-byte indirect stores: 1 held state, W4 (campaign captures)
    a = access(mn, ops)
    if a is None:                                     # no bus cycle; one-byte forms: 3 states of execution (bench: NOP)
        # (XCH A,r: 4 states, captured 2026-11-17)
        return [('take', 1), ('release',), ('exec', 4 if mn == 'XCH' else 3)] if n == 1 else [('take', n)]
    mt, acc, o, mem = a
    cyc = CYCLES.get((mt, acc))
    if cyc is None:
        return None
    cyc = list(cyc)
    if mt == 'RAM' and acc == 'W':                    # a write to internal RAM: not right after a fetch either
        cyc = [cyc[0][:3] + (1,)] + cyc[1:]
    imm = any(x.startswith('IMM') for x in ops)
    nimm = (2 if mn in WORD else 1) if imm else 0
    if mn in ('CMP', 'CMPW') and ops[0] == o and acc == 'R':
        if mt == 'EXT':
            cyc = cyc + CMP_FIRST                     # the compare (overlaps the counter clock wait on CNT)
    src = [x for x in mem[1:] if x.startswith('MEM')]
    if src:                                           # saddr,saddr: the source is read first
        smt = R.memtype(int(src[0][4:8], 16))
        cyc = SRC[smt] + cyc
        if mn in ('XCH', 'XCHW') and XCH_SRC_W:     # an exchange writes the source back too
            cyc = cyc + [{'RAM': ('bus', 'I', 2, 1), 'CNT': ('bus', 'PW', 3, 1)}[smt]]
    if mt == 'PSW' and b[0] in (0x01, 0x08):          # PSW through the sfr address (01 / 08 forms): 2-state cycles
        cyc = [c[:2] + (2,) + c[3:] if c[0] == 'bus' else c for c in cyc]   # as internal RAM (step-2 traces)
    # writes (and the first cycle of immediate forms): not in the state right after a fetch
    cyc = [c[:3] + (1,) if c[0] == 'bus' and c[1] in ('W', 'PW') and len(c) < 4 else c for c in cyc]
    if o.startswith('IND:S'):                         # [saddrp]: the pointer is read from internal RAM first
        cyc = [('bus', 'I', 2)] + cyc
    if cyc[0][0] == 'bus' and imm:
        cyc[0] = cyc[0][:3] + (1,)
    wide = (o.startswith('MEM') and n == 4 and b[0] == 0x09) or (o.startswith('IND') and n == 4 and b[0] == 0x0a)
    hold = nimm + (2 if wide else 0)                  # bytes kept in the queue until the data cycles are done:
    bitmem = mn in ('MOV1', 'AND1', 'OR1', 'XOR1', 'SET1', 'CLR1', 'NOT1', 'BT', 'BF', 'BTCLR', 'BFSET')
    regind = o.startswith('IND') and not o.startswith('IND:S')
    # The first data cycle is asked for when the last byte is taken: waiting bytes go one per state, a byte that has
    # just come in costs 1 state ('fresh'). Then the address states of the class (bench): immediate forms 0; a store 1;
    # bit operands 1; register-indirect 1-byte forms 2, other register-indirect modes 1; 16-bit address /
    # displacement 1 (stores 2, fitted)
    store1 = acc in ('W', 'WD', 'WD1') and not src
    extra = ((2 if acc == 'WD' else 1) if wide else 0 if imm else (2 if n == 1 else 1) if regind else
             1 if (bitmem or store1) else 0)
    head = [('fresh', 1)] + ([('exec', extra)] if extra else [])
    rel = [('release',)] if (regind or bitmem) and not wide else []       # these free their opcode's slot at the start (bench)

    def takes(k):
        return [('stake', 1)] + rel + ([('stake', k - 1)] if k > 1 else [])
    # an instruction of 4 or more bytes frees its first byte's slot when it is taken (captured 2026-11-17)
    keep = [('meta', {'keep_ofs': n - 3})] if n >= 4 else []
    prog = keep + takes(n - hold) + ([('speek', hold)] if hold else []) + head + cyc
    if regind and acc == 'R' and cyc and cyc[-1][0] == 'bus' and cyc[-1][1] == 'R':
        prog.append(('take', 0))                      # a register-indirect read: the instruction ends with the read (bench)
    if mn in ('BT', 'BF', 'BTCLR', 'BFSET') and b[0] == 0x08:
        # bit test of saddr / sfr (08 forms): one 1-state cycle after the read; taken: 4 states, then the flush
        prog = takes(n - 1) + head + cyc + [('bus', 'I', 1), ('take', 1)]
        if taken:
            prog += [('exec', 4), ('branch',)]
    if mn == 'BT' and 0x70 <= b[0] <= 0x77:
        # BT saddr.bit (short form): read, then the displacement; taken: 8 states as the relative branches
        # taken: the displacement is taken and the target computed (8 states) while the read runs (bench)
        if taken:
            cyc = [c[:3] + (c[3] if len(c) > 3 else 0, 'async') if c[0] == 'bus' else c for c in cyc]
        prog = takes(n - 1) + head + cyc + [('take', 1)]
        if taken:
            prog += [('exec', 8), ('branch',)]
    return prog


# ---- data --------------------------------------------------------------------------------------------------------------
def busan_rows(path='fw/itest/results/busan_2026-11-14.txt'):
    rows = []
    for line in open(path).read().splitlines()[1:]:
        m = re.match(r'(.{34}) +([\d.na]+) +([\d.na]+) +([\d.?]+)\s+(.*)', line)
        if not m or m.group(4) == '?' or '(copies' in m.group(5):
            continue
        parts = m.group(1).split()
        mn = parts[-1]
        b = [int(x, 16) if re.fullmatch(r'[0-9A-F]{2}', x) else 0 for x in parts[:-1]]
        if 'T' in parts:
            b = b + [0]
        pat = []
        prev = None
        for x in m.group(5).split():
            mm = re.match(r'(\d+)([FRWI])(.*)', x)
            if mm.group(2) == 'I' and mm.group(3) == '1F':
                continue                       # ALE pulse of a waiting counter access (undriven bus), not a cycle
            if mm.group(2) == 'I' and prev and prev[1] == 'W' and int(mm.group(1)) == int(prev[0]) + 3:
                continue                       # ALE pulse in the last state of a write (off the grid in the w15 captures)
            if (b[0] in (1, 8) and mm.group(2) == 'I' and prev and prev[1] == 'I' and prev[2] == mm.group(3)
                    and int(mm.group(1)) == int(prev[0]) + 1 and mm.group(3) in ('1E', '1F')):
                continue                       # second ALE half a state into a PSW access through the sfr address
            prev = (mm.group(1), mm.group(2), mm.group(3))
            pat.append(mm.group(1) + mm.group(2) + (mm.group(3) if mm.group(2) == 'F' else ''))
        rows.append((m.group(1).strip(), b, mn, float(m.group(4)), pat))
    return rows


def phase_rows(path='fw/itest/results/phase_2026-11-15/analysis.txt'):
    sys.path.insert(0, 'fw/itest')
    import phase as P
    forms = dict(P.FORMS)
    rows = []
    for l in open(path):
        name = l[:34].strip()
        base, k = name.rsplit(' +', 1)
        k = int(k.split()[0])
        per = float(l.split('bus')[1].split()[0])
        pat = []
        for mm in re.finditer(r'([\d.]+)(F\+-?\d+|I[0-9A-F]{2})', l.split('bus')[1]):
            if mm.group(2) == 'IFF':
                continue
            kd = 'I' if mm.group(2).startswith('I') else mm.group(2)
            pat.append(f'{round(float(mm.group(1)))}{kd}')
        rows.append((name, forms[base], k, per, pat))
    return rows


def main():
    verbose = '-v' in sys.argv
    br = busan_rows()
    dec = R.decode_all([b for _, b, _, _, _ in br])
    ok_p = ok_t = n = 0
    for (form, b, mn, per, pat), (ln, mn2, ops) in zip(br, dec):
        b = b[:ln]
        taken = sum(1 for x in pat if 'F' in x) > len(b)
        prog = program(b, mn2, ops, taken)
        if prog is None:
            continue
        p, mp = B.period(prog, len(b))
        n += 1
        ok_t += abs(p - per) < 0.6
        ok_p += mp == pat
        if verbose and mp != pat:
            print(f'busan {form:30s} chip {per:5.1f} {" ".join(pat):42s} model {p:5.1f} {" ".join(mp)}')
    print(f'busan: {n} forms, period {ok_t}, pattern {ok_p}')
    pr = phase_rows()
    import phase as P
    dec = R.decode_all(list(P.FORMS.values()))
    dmap = {tuple(b): d for b, d in zip(P.FORMS.values(), dec)}
    ok_p = ok_t = 0
    for name, b, k, per, pat in pr:
        ln, mn, ops = dmap[tuple(b)]
        p, mp = B.period_multi([program(b[:ln], mn, ops)] + [[('take', 1)]] * k, [ln] + [1] * k)
        ok_t += abs(p - per) < 0.6
        ok_p += mp == pat
        if verbose and mp != pat:
            print(f'phase {name:30s} chip {per:5.1f} {" ".join(pat):42s} model {p:5.1f} {" ".join(mp)}')
    print(f'phase: {len(pr)} traces, period {ok_t}, pattern {ok_p}')
    # wait states (campaign traces, m = 1-3: NOP, MOV A,[base+disp], BR $, CALL !addr16)
    import tracepat as T
    ct = json.load(open('build/itest/camp/c_trace.json'))['tests']
    ok_w = 0
    for i in range(10, 22):
        t = ct[i]
        b = [x if isinstance(x, int) else None for x in t['bytes']]
        if None in b:
            b = [0x28, None, None]
        r = T.pattern(need.path('assets', f'cpubus_campaign_2026-11-14/trace/test_{i}.txt'), b)
        (ln, mn, ops), = R.decode_all([[x or 0 for x in b]])
        B.M = (t['mm'] >> 4) & 3
        p, mp = B.period(program([x or 0 for x in b][:ln], mn, ops, mn in ('BR', 'CALL')), ln)
        B.M = 0
        ok_w += bool(r and abs(r[0] - p) < 0.6 and r[1] == mp)
        if verbose and not (r and r[1] == mp):
            print(f'wait  m={(t["mm"] >> 4) & 3} {mn:6s} chip {r} model {p} {" ".join(mp)}')
    print(f'wait states: 12 traces, period and pattern {ok_w}')
    # step 2: stack, returns, strings (fw/itest/step2.py, repeated blocks; subroutines outside the block)
    s2 = step2_check(verbose)
    print(f'step 2: {s2[0]} traces, period {s2[1]}, pattern {s2[2]}; timer {s2[3]} / {s2[4]}')
    # step 3: CALLF, CALLT, BRK, BRKCS / RETCS, DI / EI
    s3 = step3_check(verbose)
    print(f'step 3: {s3[0]} traces, period {s3[1]}, pattern {s3[2]}; timer {s3[3]} / {s3[4]}')
    # step 4: BRKCS against the queue state, compare strings, CALL / RET with m = 1, interrupt entry with TPF = 0 / 1
    s4 = step4_check(verbose)
    print(f'step 4: {s4[0]} traces, agree {s4[1]}')
    # step 5: macro service transfers
    s5 = step5_check(verbose)
    print(f'step 5: macro service {s5[0]} traces, agree {s5[1]}')
    # step 8: code in internal RAM (blocks of one instruction; bench sets q6 / q6b / q6c)
    s8 = step8_check(verbose)
    print(f'step 8: internal RAM {s8[0]} blocks, agree {s8[1]}')
    # interrupt entry (single trace): NOPs, the entry, BR !addr16 in the jump table
    nop = [('take', 1)]
    progs = [nop] * 12 + [IRQ_ENTRY, program([0x2c, 0, 0], 'BR', [])] + [nop] * 8
    sim = B.Sim(progs, [1] * 12 + [0, 3] + [1] * 8)
    sim.run(len(progs))
    ev = sorted([(t, 'F') for t, a in sim.fetches] + [(t, kd) for t, kd in sim.data])
    t0 = next(t for t, kd in ev if kd == 'I')
    model = ' '.join(f'{t - t0}{kd}' for t, kd in ev if -6 <= t - t0 <= 40)
    chip = '-5F 0I 3W 7W 14F 18W 22W 26F 30F 34F 39F'     # irqtrace/test_0.txt from the vector read
    print(f'interrupt entry: {"agrees" if model == chip else "differs: " + model}')
    # timer periods of all generated forms
    tests = json.load(open('build/itest/timing.json'))['tests']
    res = json.load(open('build/itest/tres_dev.json'))['results']

    def ticks(r):
        x = bytes.fromhex(r)
        return ((x[20 + 0x1c] | x[20 + 0x1d] << 8) - (x[20 + 0x1e] | x[20 + 0x1f] << 8)) & 0xffff
    base = ticks(res[0])
    blist = [[x if isinstance(x, int) else 0 for x in t['bytes'] if x is not None] for t in tests[1:]]
    ok = bad = none = 0
    rows = []
    for t, r, b, (ln, mn, ops) in zip(tests[1:], res[1:], blist, R.decode_all(blist)):
        chip = (ticks(r) - base) * 6 / t['block']
        b = b[:ln]
        if mn in ('BTCLR', 'BFSET') and b[0] == 0x08 or mn == 'CALL' or (mn == 'DBNZ' and b[0] == 0x3b):
            # not one program per copy: the first copy branches / changes the bit or the counter
            none += 1
            continue
        best = None
        for tk in ([False, True] if mn in BRANCHES else [False]):
            prog = program(b, mn, ops, tk)
            if prog is None:
                continue
            try:
                if b[0] in (0x4a, 0x4b):              # DI / EI: the queue fills over the block; the mean of 32 copies
                    sim = B.Sim([prog] * 36, 1)
                    ff = sim.run(36)
                    p = (ff[32] - ff[0]) / 32
                else:
                    p = B.period(prog, ln)[0]
            except (IndexError, ZeroDivisionError):
                continue
            if best is None or abs(p - chip) < abs(best - chip):
                best = p
        if best is None:
            none += 1
        elif abs(best - chip) < 0.6:
            ok += 1
        else:
            bad += 1
            rows.append(f'{" ".join(f"{x:02X}" for x in b):14s} {mn:6s} {" ".join(ops):40s} chip {chip:6.2f} model {best:6.2f}')
    print(f'timer: agree {ok}, differ {bad}, no rule {none}')
    open('build/itest/rules2_diff.txt', 'w').write('\n'.join(rows) + '\n')


def step2_check(verbose=False, d='build/itest/s2'):
    import tracepat as T
    tests = json.load(open(f'{d}/s2_trace.json'))['tests']
    imgs = {s0: bytes.fromhex(img) for s0, n, img in json.load(open(f'{d}/s2_trace_b.json'))['batches']}
    tt = json.load(open(f'{d}/s2_time.json'))['tests']
    tr = json.load(open(f'{d}/s2_time_dev.json'))['results']

    def ticks(x):
        x = bytes.fromhex(x)
        return ((x[20 + 0x1c] | x[20 + 0x1d] << 8) - (x[20 + 0x1e] | x[20 + 0x1f] << 8)) & 0xffff
    tim = {}
    for i in range(0, len(tt), 2):
        a, b = ticks(tr[i]), ticks(tr[i + 1])
        if a and b:
            tim[tt[i]['mn']] = (b - a) * 6 / 16
    nooff = lambda pat: [p if 'F' not in p else p.split('F')[0] + 'F' for p in pat]
    n = okp = okt = nt = okt2 = 0
    for i, t in enumerate(tests):
        mn = t['mn']
        if mn.startswith('PUSH/POP ') and mn != 'PUSH/POP PSW':
            m = int(mn.split()[1], 16)
            unit, lens, bb, off = [program([0x35, m], 'PUSH', []), program([0x34, m], 'POP', [])], [2, 2], [0x35, m, 0x34, m], True
        elif mn == 'PUSH/POP PSW':
            unit, lens, bb, off = [program([0x49], '', []), program([0x48], '', [])], [1, 1], [0x49, 0x48], True
        elif mn == 'CALL/RET':
            unit, lens, bb, off = [program([0x28, 0, 0], 'CALL', [], True), program([0x56], 'RET', [])], [3, 1], [0x28, None, None], False
        elif mn == 'PUSH PSW, CALL/RETI':
            unit, lens, bb, off = ([program([0x49], '', []), program([0x28, 0, 0], 'CALL', [], True), program([0x57], 'RETI', [])],
                                   [1, 3, 1], [0x49, 0x28, None, None], False)
        elif 'C=4' in mn:
            op = {'MOVBK': 0x20, 'XCHBK': 0x21, 'MOVM': 0x00, 'XCHM': 0x01}[mn.split()[0]]
            unit, lens, bb, off = [[('take', 2)], program([0x15, op], '', [])], [2, 2], [0xba, 0x04, 0x15, op], True
        else:
            continue
        c = T.pattern(f'{d}/trace/test_{i}.txt', bb, img=imgs[i])
        p, pat = B.period_multi(unit, lens)
        n += 1
        same = abs(p - c[0]) < 0.6 and (pat == c[1] if off else nooff(pat) == nooff(c[1]))
        okp += same
        okt += abs(p - c[0]) < 0.6
        if mn in tim:
            nt += 1
            okt2 += abs(p - (tim[mn] - 0)) < 0.6
        if verbose and not same:
            print(f'step2 {mn:22s} chip {c[0]} {" ".join(c[1])}\n      {"":22s} model {p} {" ".join(pat)}')
        if verbose and mn in tim:
            print(f'step2 timer {mn:22s} chip {tim[mn]:.2f} model {p}')
    return n, okt, okp, okt2, nt


def step3_check(verbose=False, d='build/itest/s3'):
    """repeated blocks of step 3; fetches and data reads compared as reads (targets outside the test image)"""
    import tracepat as T
    tests = json.load(open(f'{d}/s3_trace.json'))['tests']
    imgs = {s0: bytes.fromhex(img) for s0, n, img in json.load(open(f'{d}/s3_trace_b.json'))['batches']}
    tt = json.load(open(f'{d}/s3_time.json'))['tests']
    tr = json.load(open(f'{d}/s3_time_dev.json'))['results']

    def ticks(x):
        x = bytes.fromhex(x)
        return ((x[20 + 0x1c] | x[20 + 0x1d] << 8) - (x[20 + 0x1e] | x[20 + 0x1f] << 8)) & 0xffff
    tim = {tt[i]['mn']: (ticks(tr[i + 1]) - ticks(tr[i])) * 6 / 16 for i in range(0, len(tt), 2)}
    norm = lambda pat: [p.split('F')[0] + 'r' if 'F' in p else (p[:-1] + 'r' if p.endswith('R') else p) for p in pat]
    RET = program([0x56], 'RET', [])
    units = {
        'CALLF 08EBH': ([program([0x90, 0xeb], 'CALLF', []), RET], [2, 1], [False, True], [0x90, 0xeb]),
        'CALLT [40H] TPF=1': ([program([0xe0], 'CALLT', []), CALLT_TABLE, RET], [1, 2, 1], None, [0xe0]),
        'BRK TPF=0': ([program([0x5e], 'BRK', []), program([0x2c, 0, 0], 'BR', []), program([0x57], 'RETI', [])], [1, 3, 1], None, [0x5e]),
        'BRK TPF=1': ([program([0x5e], 'BRK', []), program([0x2c, 0, 0], 'BR', []), program([0x57], 'RETI', [])], [1, 3, 1], None, [0x5e]),
        'BRKCS RB5': ([program([0x05, 0xdd], 'BRKCS', []), program([0x29, 0, 0], 'RETCS', [])], [2, 3], None, None),
        'DI': ([program([0x4a], 'DI', [])], [1], None, [0x4a]),
        'EI': ([program([0x4b], 'EI', [])], [1], None, [0x4b]),
    }
    n = okt = okp = okm = nm = 0
    for i, t in enumerate(tests):
        unit, lens, irom, bb = units[t['mn']]
        p, pat = B.period_multi(unit, lens, irom=irom)
        if bb is None:                                 # BRKCS: the early refetch confuses the copy window; fetch times
            s = B.Sim(unit * 12, lens * 12)
            s.run(24)
            t0 = max(tt_ for tt_, a in s.fetches if a == s.starts[12])
            t1 = max(tt_ for tt_, a in s.fetches if a == s.starts[14])
            mp = sorted(tt_ - t0 for tt_, a in s.fetches if t0 <= tt_ < t1)
            same = t1 - t0 == 39
            cper = 39.0
        else:
            c = T.pattern(f'{d}/trace/test_{i}.txt', bb, img=imgs[i])
            cper = c[0]
            same = abs(p - c[0]) < 0.6 and norm(pat) == norm(c[1])
            if verbose and not same:
                print(f'step3 {t["mn"]:20s} chip {c[0]} {" ".join(c[1])}\n      {"":20s} model {p} {" ".join(pat)}')
        n += 1
        okt += abs(p - cper) < 0.6
        okp += same
        if t['mn'] in tim:
            nm += 1
            pm = p
            if t['mn'] in ('DI', 'EI'):                # timer runs: 4 states until the queue is full, then 5
                ok = 4.0 < tim[t['mn']] <= 5.1
                pm = 5.0
            else:
                ok = abs(pm - tim[t['mn']]) < 0.6
            okm += ok
            if verbose:
                print(f'step3 timer {t["mn"]:20s} chip {tim[t["mn"]]:.2f} model {pm}{"" if ok else "  <-- differs"}')
    return n, okt, okp, okm, nm


def step4_check(verbose=False, d='build/itest/s4'):
    import tracepat as T
    tests = json.load(open(f'{d}/s4_trace.json'))['tests']
    imgs = {s0: bytes.fromhex(img) for s0, n, img in json.load(open(f'{d}/s4_trace_b.json'))['batches']}

    def raw(i):
        L = []
        for l in open(f'{d}/trace/test_{i}.txt'):
            x = l.split()
            tt = float(x[0])
            if tt < 0:
                continue
            k = x[1] if x[1] in 'FWR-' else x[2]
            dd = l.split('D0-7=')[1][:2] if 'D0-7=' in l else ''
            aa = l.split('A0-7=')[1][:2]
            L.append((round(tt), k, aa, dd))
        return L
    n = ok = 0
    nop, brkcs, retcs = [('take', 1)], program([0x05, 0xdd], 'BRKCS', []), program([0x29, 0, 0], 'RETCS', [])
    mulu = program([0x05, 0x08], 'MULU', [])
    for i, t in enumerate(tests):
        mn = t['mn']
        if 'BRKCS' in mn:                              # fetch times over one RETCS -> RETCS period
            pre, lens = ([mulu], [2]) if mn.startswith('MULU') else ([nop] * int(mn[5]), [1] * int(mn[5]))
            unit, ln = pre + [brkcs, retcs], lens + [2, 3]
            s = B.Sim(unit * 10, ln * 10)
            s.run(len(unit) * 10)
            rs = [s.starts[len(unit) * c + len(unit) - 1] for c in range(10)]
            ts = [max(x for x, a in s.fetches if a == r) for r in rs[3:5]]
            mseq = [x - ts[0] for x, a in s.fetches if ts[0] <= x < ts[1]]
            L = raw(i)
            js = [m for m, c in enumerate(L) if c[1] == 'F' and c[3] == '29']
            a0, a1 = L[js[3]][0], L[js[4]][0]
            cseq = [c[0] - a0 for c in L if a0 <= c[0] < a1 and c[1] == 'F']
            same = mseq == cseq and ts[1] - ts[0] == a1 - a0
        elif mn.startswith('CMP'):
            op = {'CMPBKE': 0x24, 'CMPBKNE': 0x25, 'CMPME': 0x04, 'CMPMNE': 0x05}[mn.split()[0]]
            if op >= 0x20:
                unit, ln, bb = ([[('take', 3)], [('take', 3)], [('take', 2)], program([0x15, op], '', [])], [3, 3, 2, 2],
                                [0x65, 0x00, 0xd4, 0x67, 0x00, 0xd4 if op == 0x24 else 0xd5, 0xba, 0x04, 0x15, op])
            else:
                unit, ln, bb = ([[('take', 3)], [('take', 2)], program([0x15, op], '', [])], [3, 2, 2],
                                [0x65, 0x00, 0xd4, 0xba, 0x04, 0x15, op])
            c = T.pattern(f'{d}/trace/test_{i}.txt', bb, img=imgs[i])
            p, pat = B.period_multi(unit, ln)
            same = abs(p - c[0]) < 0.6 and pat == c[1]
        elif mn == 'CALL/RET m=1':
            c = T.pattern(f'{d}/trace/test_{i}.txt', [0x28, None, None], img=imgs[i])
            B.M = 1
            p, pat = B.period_multi([program([0x28, 0, 0], 'CALL', [], True), program([0x56], 'RET', [])], [3, 1])
            B.M = 0
            nooff = lambda q: [x if 'F' not in x else x.split('F')[0] + 'F' for x in q]
            same = abs(p - c[0]) < 0.6 and nooff(pat) == nooff(c[1])
        elif mn.startswith('TIMER IRQ'):
            tpf = mn.endswith('1')
            ent = [IRQ_ENTRY_TPF1, IRQ_VECTOR] if tpf else [IRQ_ENTRY]
            progs = [nop] * 12 + ent + [program([0x2c, 0, 0], 'BR', [])] + [nop] * 8
            sim = B.Sim(progs, [1] * 12 + ([0, 2] if tpf else [0]) + [3] + [1] * 8)
            sim.run(len(progs))
            ev = sorted([(x, 'r') for x, a in sim.fetches] + [(x, 'r' if k in ('R',) else k) for x, k in sim.data if k != 'IF'])
            w0 = next(x for x, k in ev if k == 'W')
            model = [f'{x - w0}{k}' for x, k in ev if -6 <= x - w0 <= 32]
            L = raw(i)
            j = next(m for m in range(2, len(L) - 1) if L[m][1] == 'W' and L[m + 1][1] == 'W' and L[m][0] > 60)
            cw = L[j][0]
            chip = [f'{c[0] - cw}{"r" if c[1] in "FR" else ("I" if c[1] == "-" else c[1])}' for c in L
                    if -6 <= c[0] - cw <= 32 and not (c[1] == '-' and c[2] == 'FF')]
            same = model == chip
            if verbose and not same:
                print(f'step4 {mn}: chip  {" ".join(chip)}\n      {"":14s}model {" ".join(model)}')
        else:
            continue
        n += 1
        ok += bool(same)
        if verbose and not same and not mn.startswith('TIMER'):
            print(f'step4 {mn} differs')
    return n, ok


def step5_check(verbose=False, d='build/itest/s5'):
    """one macro-service transfer between NOPs: the cycles from the last fetch before it to the third fetch after"""
    def chip(i):
        L = []
        for l in open(f'{d}/trace/test_{i}.txt'):
            x = l.split()
            tt = float(x[0])
            if tt < 0 or tt > 700:
                continue
            k = x[1] if x[1] in 'FWR-' else x[2]
            dd = l.split('D0-7=')[1][:2] if 'D0-7=' in l else ''
            L.append((round(tt), k, l.split('A0-7=')[1][:2], dd))
        j = next(n for n, c in enumerate(L) if c[1] == '-' and c[2] == '80')
        seg = [c for c in L[j:] if 40 < c[0] - L[j][0] < 80]
        m = next(n for n, c in enumerate(seg) if not (c[1] == 'F' and c[3] == '00'))
        t0 = seg[m - 1][0]
        return [f'{c[0] - t0}{"F" if c[1] == "F" and c[3] == "00" else ("I" if c[1] == "-" else ("R" if c[1] == "F" else c[1]))}'
                for c in seg[m - 1:m + 5]]

    def model(ms, lead=12):
        nop = [('take', 1), ('release',), ('exec', 3)]
        progs = [nop] * lead + [ms] + [nop] * 12
        sim = B.Sim(progs, [1] * lead + [0] + [1] * 12)
        sim.run(len(progs))
        ev = sorted([(x, 'F') for x, a in sim.fetches] + [(x, k if k != 'IF' else 'I') for x, k in sim.data])
        m = next(n for n, (x, k) in enumerate(ev) if k != 'F')
        return [f'{x - ev[m - 1][0]}{k}' for x, k in ev[m - 1:m + 5]]
    cases = {0: 'sfr->ext 8', 1: 'sfr->ext 16', 2: 'ext->cnt 8', 3: 'sfr->iram 8'}
    ok = 0
    for i, mode in cases.items():
        c = chip(i)
        ms = [model(MS_HEAD + MACRO_SERVICE[mode], lead) for lead in (12, 13, 14)]   # the three counter-clock phases
        m = c if c in ms else ms[0]
        ok += c == m
        if verbose and c != m:
            print(f'step5 {mode}: chip {" ".join(c)} model {" ".join(m)}')
    return len(cases), ok


# ---- step 8: code in internal RAM (captured 2026-11-17) ---------------------------------------------------------------
def ram_program(b):
    """micro-program of an instruction that runs in internal RAM (the measured classes; the same as the emulator's
    cpu78k3_cycle.cpp for code at FE00H-FEFFH), or None"""
    o = b[0]
    if o in (0x00, 0x40, 0x41) or 0xc0 <= o <= 0xcf or 0xd0 <= o <= 0xd7 or o in (0x44, 0x45, 0x46, 0x47, 0x4c, 0x4d, 0x4e, 0x4f):
        return [('take', 1), ('release',), ('exec', 3)]                 # one-byte register forms
    if 0xd8 <= o <= 0xdf:
        return [('take', 1), ('release',), ('exec', 4)]                 # XCH A,r
    if o in (0x4a, 0x4b):
        return [('take', 1), ('release',), ('exec', 5)]                 # DI / EI
    if 0xa8 <= o <= 0xaf or 0xb8 <= o <= 0xbf:                          # ALU A,#byte / MOV r,#byte
        return [('meta', {'ask': 1}), ('stake', 1), ('exec', 2), ('take', 1), ('exec', 1)]
    if 0x60 <= o <= 0x67:                                               # MOVW rp,#word
        return [('meta', {'ask': 1}), ('stake', 1), ('exec', 2), ('take', 2), ('exec', 1)]
    if o in (0x2d, 0x2e, 0x2f):                                         # ADDW / SUBW / CMPW AX,#word
        return [('meta', {'ask': 1}), ('stake', 1), ('exec', 2), ('take', 2), ('exec', 2)]
    if o == 0x05 and b[1] == 0x08:
        return [('stake', 2), ('release',), ('exec', 16)]               # MULU
    if o == 0x05:
        return [('stake', 2), ('exec', 3)]                              # SEL RBn
    if o in (0x24, 0x88):                                               # MOV r,r / ADD r,r (byte forms)
        return [('stake', 2), ('release',), ('exec', 2)]
    if o in (0x20, 0x1c, 0x98):                                         # MOV A,saddr / MOVW AX,saddrp / ADD A,saddr
        return [('stake', 1), ('exec', 1), ('take', 1), ('bus', 'IR', 2), ('take', 0)]
    if o == 0x10:                                                       # MOV A,sfr
        return [('stake', 1), ('exec', 1), ('take', 1), ('bus', 'IR', 3), ('take', 0)]
    if o in (0x22, 0x1a):                                               # MOV saddr,A / MOVW saddrp,AX
        return [('stake', 1), ('exec', 1), ('take', 1), ('exec', 1), ('bus', 'IW', 2, 1)]
    if o in (0x26, 0x21):                                               # INC saddr / XCH A,saddr
        return [('stake', 1), ('exec', 1), ('take', 1), ('bus', 'IR', 2), ('bus', 'IW', 2)]
    if o == 0x3a:                                                       # MOV saddr,#byte
        return [('meta', {'ntake': 2}), ('stake', 1), ('exec', 1), ('take', 1), ('peek', 1), ('bus', 'IW', 2, 1)]
    if o == 0x68:                                                       # ADD saddr,#byte
        return [('meta', {'ntake': 2}), ('stake', 1), ('exec', 1), ('take', 1), ('peek', 1), ('bus', 'IR', 2, 1), ('bus', 'IW', 2)]
    if 0xb0 <= o <= 0xb7 or 0xa0 <= o <= 0xa7:                          # SET1 / CLR1 saddr.bit
        return [('meta', {'ask': 1}), ('stake', 1), ('release',), ('exec', 1), ('take', 1), ('until', 2), ('bus', 'IR', 2), ('bus', 'IW', 2)]
    if o == 0x09 and b[1] == 0xf0:                                      # MOV A,!addr16
        return [('meta', {'ntake': 2, 'keep_ofs': 1}), ('stake', 1), ('exec', 1), ('take', 1), ('peek', 2), ('fresh', 1), ('exec', 1),
                ('bus', 'R', 4), ('take', 0)]
    if o == 0x09 and b[1] == 0xf1:                                      # MOV !addr16,A
        return [('meta', {'ntake': 2, 'keep_ofs': 1}), ('stake', 1), ('exec', 1), ('take', 1), ('peek', 2), ('fresh', 1), ('exec', 1),
                ('bus', 'W', 4, 1)]
    if o == 0x5d:
        return [('stake', 1), ('release',), ('exec', 3), ('bus', 'R', 4), ('take', 0)]     # MOV A,[HL]
    if o == 0x55:
        return [('stake', 1), ('release',), ('exec', 3), ('bus', 'X', 1), ('bus', 'W', 4)]  # MOV [HL],A
    if o == 0x14 or 0x80 <= o <= 0x87:
        return [('stake', 2), ('exec', 4), ('branch',)]                 # BR $addr / a taken conditional branch
    if o == 0x2c:
        return [('take', 3), ('exec', 1), ('until', 4), ('branch',)]    # BR !addr16
    return None


STEP8 = [   # (set, capture, bytes of one instruction, copies in the block); blocks of fw/itest/bench.py q6 / q6b / q6c
    ('q6', 0, [0x00], 12), ('q6', 4, [0xa8, 0x11], 6), ('q6', 6, [0x60, 0x34, 0x12], 5), ('q6', 7, [0x20, 0x40], 6),
    ('q6', 8, [0x22, 0x40], 6), ('q6', 9, [0x09, 0xf0, 0x08, 0xd1], 4), ('q6', 13, [0xc0], 10), ('q6', 14, [0x14, 0x00], 6),
    ('q6', 17, [0x05, 0x08], 4), ('q6', 19, [0x05, 0xaf], 6), ('q6', 20, [0xb9, 0x12], 6), ('q6', 21, [0x4a], 6),
    ('q6', 23, [0x2c, 0x03, 0xfe], 3), ('q6b', 2, [0x3a, 0x40, 0x12], 3), ('q6b', 5, [0x68, 0x40, 0x01], 3),
    ('q6b', 7, [0x26, 0x40], 4), ('q6b', 9, [0x1c, 0x40], 4), ('q6b', 11, [0xb0, 0x40], 4), ('q6b', 13, [0x21, 0x40], 4),
    ('q6b', 18, [0x09, 0xf1, 0x09, 0xd1], 3), ('q6b', 22, [0x2d, 0x34, 0x12], 4), ('q6b', 26, [0x5d], 5), ('q6b', 28, [0x55], 5),
    ('q6b', 33, [0x10, 0x00], 4), ('q6c', 15, [0x88, 0x10], 4),
]


def step8_check(verbose=False, d='build/itest/bq'):
    """blocks of one instruction in internal RAM: every bus cycle of the block (fetch bursts, target cycles, data
    cycles), from the first fetch of the block to its last, against the capture"""
    import os
    import re
    n = ok = 0
    for s, i, b, copies in STEP8:
        path = f'{d}/{s}/test_{i}.txt'
        if not os.path.exists(path):
            continue
        rows = []
        for ln in open(path):
            m = re.match(r'\s*(-?[\d.]+)\s+(?:[\d.]+\s+)?([FRW\-]) A0-7=([0-9A-F]{2})', ln)
            if m and float(m.group(1)) >= 0 and not (m.group(2) == '-' and m.group(3) == 'FF'):
                rows.append((round(float(m.group(1))), m.group(2), int(m.group(3), 16)))
        # the call into the block: a target cycle followed by the two pushes; the block starts with the next cycle
        j = next(j for j in range(len(rows) - 2) if rows[j][1] == '-' and rows[j + 1][1] == 'W' and rows[j + 2][1] == 'W' and rows[j + 1][0] - rows[j][0] < 3)
        t0 = rows[j + 3][0]
        size = len(b) * copies
        chip = []
        for t, kd, a in rows[j + 3:]:
            if kd == 'F' and a in (0x2e, 0x2f) and t - t0 > 6 and not (b[0] in (0x5d,) and a == 0x08):
                break                               # the pops of the RET behind the block
            chip.append((t - t0, 'i' if kd == '-' else 'R' if kd == 'F' else 'W'))
        prog = ram_program(b)
        ret = [('take', 1), ('release',), ('exec', 1), ('bus', 'R', 4), ('bus', 'R', 4)]
        sim = B.Sim([prog] * copies + [ret, ret], [len(b)] * copies + [1, 1], iram=True)
        sim.run(copies + 1)
        ev = sorted((t, 'i' if kd in ('f', 'I') else kd) for t, kd in sim.data)
        m0 = ev[0][0]
        model = [(t - m0, kd) for t, kd in ev][:len(chip)]
        n += 1
        ok += model == chip
        if verbose and model != chip:
            k = next((k for k in range(min(len(model), len(chip))) if model[k] != chip[k]), min(len(model), len(chip)))
            print(f'step 8 {s} {i} {" ".join(f"{x:02X}" for x in b)}: first difference at cycle {k}: chip {chip[max(k - 2, 0):k + 4]} model {model[max(k - 2, 0):k + 4]}')
    return n, ok


if __name__ == '__main__':
    main()
