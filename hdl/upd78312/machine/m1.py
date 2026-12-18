#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""uPD78312 as a machine: the rows of micro-words as they are written in the tables,
the readers of the chip's bus captures, the comparison with the manual's state counts.

A VIEW: the machine runs in ONE place, m2.run, from the field rows of
m3.py with the bus unit and the interrupt controller; the rows here are the same rows as tokens (m3.py checks at
load that every field row reads as its row here). This file has no run of its own any more: the one it had took
branch decisions, register targets, string counts and address spaces from the test's name or from the capture.
check() below runs a set through m2.bus for the tools that look into a run (m2.py pin, hyp.py, pins.py, acc.py).

The bus unit and the notation of the rows (what m2.run does per state t):
  1. Code in internal RAM only: if the bus is free, a queue latch was free at the end of the state before and the
     execution unit lacked a byte in that state, a fetch cycle starts (3 states; fetch on request). While a fetch
     cycle runs the execution unit's clock is held.
  2. Execution unit: ONE micro-word of the current row, or it stands still (a byte it needs is not there, or the
     word needs the bus and a cycle is running).
  3. External code: if the bus is still free and a queue latch was free at the end of the state before, a fetch
     cycle starts (4 states).
A fetched byte is in the queue from the state after its cycle (internal RAM), or one state later (external:
through the pin latch).
Micro-words:
  -       no bus
  B       the doubled first state of the cycle that follows (the captures of 2026-11-26, pins.py): that cycle's address
          is out and ALE is high one state early (ALE two states wide). It needs the bus free and starts no cycle
          of its own; in m3.py it is the field `dbl`. MOV STBC,#byte has four of them
  R       a read cycle starts in this state (internal RAM 2 states, SFR 3, external 4, by its address); the word
          lasts as long as the cycle
  W       a write cycle starts in this state; the word ends one state before the cycle does
  J       the branch word, 2 states: needs the bus free; the queue is flushed and the target goes to the bus unit;
          an internal target shows as an address cycle in its first state, an external target fetch starts in
          its second state (on the pins that fetch's address and ALE are there from the first state: as B)
  ? a / b the branch decision (no state of its own): words a when taken, words b when not. Whether a conditional
          branch is taken is not computed (no datapath yet): it is read from the test's name or from the capture
          (the target is fetched again)
  j       the first state of J alone (BR [rp] / CALL [rp]): flush, the pair's value to the bus unit, the address
          cycle of an internal target; the T word follows in the next state (measured from internal RAM only)
  T       the target word of BR [rp] / CALL [rp], read through the fetch path: the word lasts until two bytes are in
          the queue (behind the j that sent the fetches to the pair's address) and takes them; the J behind it
          branches to them
  V       the vector word is read from the mask ROM (an entry, BRK): an address cycle of 2 states with the vector's
          address; needs the bus free
  A       the sequencer has the bus for one state and no ALE comes (an entry's acknowledge; RETI, RETCS): needs the
          bus free, as B, and starts no cycle
  word!   from this word on the bus unit starts no fetch, until the branch word
An entry (rows with the key (0, ...)) has no opcode: it runs in place of the next instruction, from a state in which
the execution unit is free. Which state takes it comes from the machine with the interrupt controller (m2.py:
machine_requests): nothing about a request is read from the capture.
Bytes: the opcode is needed at the start of the first word.  word$k: the instruction's first k bytes are latched
at the end of this word; it ends in the state the last of them comes in, also while the clock is held.
word^k: the word lasts until the first k bytes are there, and they stay in the queue; a cycle word with $k takes its
bytes when the cycle starts (the address bytes of !addr16 go from the queue to the bus unit).

  m1.py manual                  every row against the manual's state / idle counts (table 10.1)
  m1.py pulses SET [SET ...]    the extra ALE pulses of the captures that agree (not cycles: no_pulses() drops them),
                                by row and micro-word: where in a row the chip shows one, and the address byte on
                                the pins (FF = bus not driven)
  The captures themselves: m2.py bus SET | @stored | @round | @irq
"""
import functools
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK, irom  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)
QLEN = 3        # queue latches
CYC = {'I': 2, 'S': 3, 'E': 4}      # cycle length: internal RAM (and PSW / SP through their addresses), SFR, external
PWM_WRITE = (0x14, 0x15)            # a write to PWM0 (FF14H / FF15H) has two states, a read three (q23, q24 from internal
#                                     RAM, 44 captures; writes to MM and RFM have three: q24 50-55 and the external sets).
#                                     PWM1 (FF16H / FF17H) is not measured.
ALU = {'ADD', 'ADDC', 'SUB', 'SUBC', 'AND', 'OR', 'XOR'}
SHIFTS = {'ROR', 'ROL', 'RORC', 'ROLC', 'SHR', 'SHL', 'SHRW', 'SHLW'}


@functools.lru_cache(maxsize=None)
def table():
    """{(b0, b1): (length, signature, operands)} from the decoder reference (build/hdl/decode_ref.txt: the emulator's
    decoder, which agrees with the chip on every encoding tested). The signature is the mnemonic group and the
    operand kinds, i.e. addressing mode and direction; pages = first bytes whose second byte selects it."""
    tab = {}

    def kind(o):
        k = o.split(':')[0]
        if k == 'MEM':
            a = int(o.split(':')[1], 16)
            return 'saddr' if 0xfe20 <= a < 0xff00 else 'sfr' if a >= 0xff00 else 'addr16'
        if k == 'IND':
            return '[' + o.split(':')[1] + ']'
        if k == 'BIT':
            return 'bit(' + ('R8' if 'R8' in o else kind('MEM:' + o.split(':')[1].split('.')[0].lstrip('/'))) + ')'
        return k
    for l in open(os.path.join(WORK, 'build', 'hdl', 'decode_ref.txt')):
        p = l.split('|')[0].split()
        if p[2] != '20':
            continue
        mn = p[5] if len(p) > 5 else '?'
        g = 'ALU' if mn in ALU else 'ALUW' if mn in ('ADDW', 'SUBW') else 'SHIFT' if mn in SHIFTS else mn
        ks = [kind(o) for o in p[6:]]
        if mn in ('MOV1', 'AND1', 'OR1', 'XOR1'):      # the carry: MOV1 x1 = to the bit, else to CY
            ks['MOV1' == mn and int(p[1], 16) & 0xf0 == 0x10] = 'CY'
        tab[(int(p[0], 16), int(p[1], 16))] = (int(p[4]), g + ' ' + ','.join(ks), p[6:])
    pages = {b0 for b0 in range(256) if len({tab[(b0, b1)][:2] for b1 in range(0x20, 0x100)}) > 1}
    return tab, pages


@functools.lru_cache(maxsize=None)
def mnemonics():
    """{(b0, b1): mnemonic} from the decoder reference: for the generated decode outputs only (m3.decfields), never
    read by a run"""
    mn = {}
    for l in open(os.path.join(WORK, 'build', 'hdl', 'decode_ref.txt')):
        p = l.split('|')[0].split()
        if p[2] == '20':
            mn[(int(p[0], 16), int(p[1], 16))] = p[5] if len(p) > 5 else '?'
    return mn


# Rows by (length, signature). The comment gives the manual's state / idle count.
# (256 signatures. Field rows for 236 of them are in m3.py; m2.py runs those from the fields.)
ROWS = {}


def rows(row, ai, *keys):
    for k in keys:
        ROWS[k] = (row.split(), ai)


rows('- - -', None, (1, 'NOP '), (1, 'SET1 bit(sfr)'), (1, 'CLR1 bit(sfr)'), (1, 'NOT1 bit(sfr)'), (1, 'SWRS '),
     (1, 'ADJ4 '), (1, 'MOV R8,R8'), (1, 'INC R8'), (1, 'DEC R8'), (1, 'INCW R16'), (1, 'DECW R16'))       # 3 / 3
rows('- - - -', None, (1, 'XCH R8,R8'))                                             # 4 / 4
rows('- - - - -', None, (1, 'DI '), (1, 'EI '))
rows('- - -', None, (1, '01 prefix'))       # three words of its own (24 timer forms); behind it the instruction's row
#                                             with its saddr as an sfr (the manual counts it into a 3-byte "sfr" form)                                     # 3 / 3 in the manual
rows('- -$2 -', None, (2, 'MOV R8,IMM'), (2, 'ALU R8,IMM'), (2, 'CMP R8,IMM'))      # 3 / 3
rows('- -$3 -', None, (3, 'MOVW R16,IMM'))                                          # 3 / 3
rows('- -$3 - -', None, (3, 'ALUW R16,IMM'), (3, 'CMPW R16,IMM'))                   # 4 / 4
rows('-$2 - -', None, (2, 'MOVW R16,R16'), (2, 'ALU R8,R8'), (2, 'CMP R8,R8'), (2, 'MOV R8,R8'))   # 3 / 3
rows('-$2 - - -', None, (2, 'SEL RB'), (2, 'XCH R8,R8'), (2, 'ALUW R16,R16'), (2, 'CMPW R16,R16'))  # 4 / 4
rows('-$2 - - - -', None, (2, 'XCHW R16,R16'))                                      # 5 / 5
rows('-$2 ' + ' '.join('-' * 16), None, (2, 'MULU R8'))                             # 18 / 18
rows('-$2 R', 1, (2, 'MOV R8,saddr'), (2, 'MOVW R16,saddr'), (2, 'ALU R8,saddr'), (2, 'CMP R8,saddr'),
     (2, 'MOV R8,sfr'), (2, 'MOVW R16,sfr'))                                        # 3 / 1; sfr 4 / 1
rows('-$2 B W', 1, (2, 'MOV saddr,R8'), (2, 'MOVW saddr,R16'), (2, 'MOV sfr,R8'), (2, 'MOVW sfr,R16'))   # 3 / 0
rows('-$3 B W', 1, (3, 'MOV saddr,IMM'), (3, 'MOV sfr,IMM'))                        # 3 / 0
rows('-$4 B W', 1, (4, 'MOVW saddr,IMM'), (4, 'MOVW sfr,IMM'))                      # 3 / 0
rows('-$3 B R W', 1, (3, 'ALU saddr,IMM'))                                          # 5 / 0
rows('-$3 B R', 1, (3, 'CMP saddr,IMM'))        # 4 states on the chip (q18); the manual has 5 / 1
rows('-$2 R W', 1, (2, 'INC saddr'), (2, 'DEC saddr'), (2, 'XCH R8,saddr'))         # 4 / 0
rows('- -$2 R W', 1, (2, 'SET1 bit(saddr)'), (2, 'CLR1 bit(saddr)'))                # 5 / 1
rows('-$2 -$3 - R -', 2, (3, 'MOV1 CY,bit(saddr)'))                           # 6 / 4
rows('- - - R', None, (1, 'MOV R8,[P]'), (1, 'MOV R8,[+]'), (1, 'MOV R8,[-]'))                                            # 5 / 3, + 2 external
rows('- - - B W', None, (1, 'MOV [P],R8'), (1, 'MOV [+],R8'), (1, 'MOV [-],R8'))                                          # 5 / 2, + 2
rows('- - W - W', 'sp', (1, 'PUSH LIST'))       # PUSH PSW: 5 / 1, + 2 per push. The word between the pushes is the manual's
# count: it runs in the first push's last state and no bus measurement can show it (also in CALL / CALLF)


rows('-$3 R W', (1, 2), (3, 'MOV saddr,saddr'))                                     # 4 / 0
rows('-$3 R R W', (1, 2, 2), (3, 'ALU saddr,saddr'))                                # 6 / 0
rows('-$2 - - R', None, (2, 'MOV R8,[+]'))                                          # MOV A,[DE+] (16 page)
rows('-$2 - - R -', None, (2, 'ALU R8,[+]'))
rows('- R R -', 'sp', (1, 'POP LIST'))                                              # POP PSW: 6 / 2, + 2 per pop
rows('-^4 - - R$4', 'a16', (4, 'MOV R8,addr16'))                                      # 5 / 3, + 2
rows('-^4 - - R$4 - - - - - W - - - -', None, (4, 'DECC '))        # 09 82 / 09 83 (no instruction of the manual): read from four
rows('-^4 - - - - - - W$4', None, (4, 'NOP4 '))                # captures (q22 11, 12, 26, 27): m3, "09 82 / 09 83"
rows('-^4 - - W$4', 'a16', (4, 'MOV addr16,R8'))    # 4 / 2, + 2. Two words before the cycle, as the load, and no B: the
# write's ALE has the ordinary width in 17 of 17 instances (pins.py). The row '-^4 - B W$4' would give the same
# cycle states (a B there only keeps a prefetch from starting, and none can)
rows('-$3 - - - R', None, (3, 'MOV R8,[D]'))                                        # [HL+byte]: 6 / 4, + 2
rows('-$3 - - - B W', None, (3, 'MOV [D],R8'))
rows('-^4 -$4 - - R', None, (4, 'MOV R8,[X8]'))                                       # word[HL]: 6 / 4, + 2
rows('-^4 -$4 - - B W', None, (4, 'MOV [X8],R8'))
# Branches. J = the branch word (2 states): the target goes to the bus unit over the internal bus, the queue is
# flushed. "? a / b": the words a when the branch is taken, b when not.
rows('-$2 - - - - J', None, (2, 'BR TGT'))                                          # 7 / 0
rows('-$3 - J', None, (3, 'BR TGT'))                                                # 4 / 0
rows('-$3 - - J W - W', 'sp', (3, 'CALL TGT'))                                        # 8 / 0, + 2 per push
rows('-$2 - - J W - W', 'sp', (2, 'CALLF TGT'))                                       # 8 / 0, + 2 per push
rows('- R R - J', 'sp', (1, 'RET '))                                                # 8 / 0, + 2 per pop
rows('-$2 - - ? - - J /', None, *[(2, m + ' TGT') for m in
     ('BC', 'BNC', 'BZ', 'BNZ', 'BV', 'BNV', 'BN', 'BP', 'BL', 'BNL', 'BE', 'BNE', 'BPE', 'BPO')])   # 7 (3) / 0 (3)
rows('-$2 - - - - ? - J /', None, (2, 'DBNZ R8,TGT'))                               # 8 (5) / 0 (5)
rows('- -$3 R - - ? - J /', 1, (3, 'BT bit(saddr),TGT'))                            # 9 (6) / 0 (4)


# Stack lists: the list byte is latched in the third word; then one group of words per list bit, PUSH from bit 7
# down, POP from bit 0 up, and the scan ends behind the last set bit. '*' = the place where the list is expanded.
# The cut of the words (fields): four words up to and with the one behind the byte latch, then per list
# bit four words and, for a set bit, the cycles (PUSH: behind the four; POP: in front of the fourth), then five words.
# PUSHU / POPU have one word more in front of the byte latch (q24 60, 61 from internal RAM; in the 15 captures from
# external code the row waits for the list byte there anyway).
# Shifts and rotates (fields d): 4 + 3n states for a count n of 0 to 7, byte and word alike (48 timer
# forms, 4 of them with n = 0; no capture). Until then generated by decode(): now a row with its count expanded.
rows('-$2 - - *', None, (2, 'SHIFT R8,IMM'), (2, 'SHIFT R16,IMM'))                  # 4 + 3n / 4 + 3n
rows('- - -$2 - *', 'sp', (2, 'PUSH LIST'), (2, 'POP LIST'))                         # 41 + 4n / 41 + 5n in the manual
rows('- - - -$2 - *', 'sp', (2, 'PUSHU LIST'), (2, 'POPU LIST'))


# Strings: per element its cycles, then 3 (XCHM: 4) words; 3 more before the next element. The number of elements
# is the C register: not computed here (no datapath), taken from the test's name; m3.py's fields compute it and are
# held to these words (m3.checked).
STRINGS = {'MOVM': ('W', 3, 3), 'MOVBK': ('R - W', 3, 3), 'XCHM': ('R W', 4, 4), 'XCHBK': ('R - R W - - W', 3, 3)}
for _m in STRINGS:                  # (M: memory and A; BK: two blocks. Each name has only the two
    rows('-$2 - - - *', None,       # operand keys its opcodes produce)
         *[(2, f'{_m} {_o}') for _o in (('[+],[+]', '[-],[-]') if _m.endswith('BK') else ('[+],R8', '[-],R8'))])


# Compare strings: per element its reads, then: one word (the compare; the string ends here when its condition
# says so), one word (the count; it ends here when C is 0), three more words, the next element.
COMPARES = {'CMPM': 'R', 'CMPBK': 'R - R'}
rows('-$2 - - - *', None, *[(2, f'{_m}{_c} {_o}') for _m in COMPARES for _c in ('E', 'NE', 'C', 'NC')
                            for _o in (('[+],[+]', '[-],[-]') if _m.endswith('BK') else ('[+],R8', '[-],R8'))])


def expand(name, args, count=None):
    """the words of a stack list from its list byte, of a string from its element count, of a shift from the count
    in its second byte (bits 5-3)"""
    mn = name.split()[0]
    if mn == 'SHIFT':                               # three words per place, one word behind the last (the cut is the
        return ['-'] * (3 * (args[1] >> 3 & 7) + 1)     # fields': only 4 + 3n in all is measured)
    for c in COMPARES:
        if mn.startswith(c):                         # count = (elements, ended on its condition)
            if not isinstance(count, tuple):
                return None
            out = []
            for j in range(count[0]):
                out += COMPARES[c].split() + (['-'] * 5 if j < count[0] - 1 else ['-'] if count[1] else ['-', '-'])
            return out
    if name.split()[0] in STRINGS:
        e, g, last = STRINGS[name.split()[0]]       # cycles, words behind them: 3 + g, behind the last element
        if not isinstance(count, int):
            return None
        out = []
        for j in range(count):
            out += e.split() + (['-'] * (3 + g) if j < count - 1 else ['-'] * last)
        return out
    push = name.startswith('PUSH')
    bits = [args[1] >> b & 1 for b in (range(7, -1, -1) if push else range(8))]
    out = []
    while bits and 1 in bits:
        if bits.pop(0):
            out += '- - - - W - - W'.split() if push else '- - - R - R -'.split()
        else:
            out += ['-'] * 4
    return out + ['-'] * 5


rows('-$2 -$3 - R W', 2, (3, 'SET1 bit(sfr)'), (3, 'CLR1 bit(sfr)'))                 # 8 / 2
rows('- R R - R R A J - - - -', 'sp', (1, 'RETI '))    # (A: the same state on the bus as a B)                                 # 14 / 0, + 2 per pop
rows('-$4 B W', 'psw', (4, 'MOVW SP,IMM'))

# Rows that no whole capture of the external-code sets pins by itself: written from the manual's state count and
# from the captured row of the same mode (q17 for the indirect modes); checked by the timer forms (m2.py time).
rows('-$4 B R W', 1, (4, 'ALUW saddr,IMM'))                   # 5: as ALU saddr,#byte
rows('-$4 B R', 1, (4, 'CMPW saddr,IMM'))                        # 4 (q18; manual 4 / 1)
rows('-$2 R -', 1, (2, 'ALUW R16,saddr'), (2, 'CMPW R16,saddr'))     # 4
rows('-$2 R W', 1, (2, 'XCHW R16,saddr'))                     # 4
rows('-$3 R R W', (1, 2, 2), (3, 'ALUW saddr,saddr'))                 # 6
rows('-$3 R W', (1, 2), (3, 'MOVW saddr,saddr'))                   # 4
# Bits of the PSW, of A and of X (pages 02, 03): no cycle; the manual's state count is the number of words.
_idle = lambda k: '-$2 ' + ' '.join('-' * (k - 1))
rows(_idle(6), None, *[(2, f'{m} CY,bit({x})') for m in ('MOV1', 'AND1', 'OR1', 'XOR1') for x in ('sfr', 'R8')])
rows(_idle(9), None, (2, 'MOV1 bit(sfr),CY'))
rows(_idle(8), None, (2, 'MOV1 bit(R8),CY'), *[(2, f'{m} bit(sfr)') for m in ('SET1', 'CLR1', 'NOT1')])
rows(_idle(7), None, *[(2, f'{m} bit(R8)') for m in ('SET1', 'CLR1', 'NOT1')])
# Bits in memory (page 08): as the captured MOV1 CY,saddr.bit and SET1 sfr.bit
rows('-$2 -$3 - R -', 2, *[(3, f'{m} CY,bit({x})') for m in ('MOV1', 'AND1', 'OR1', 'XOR1') for x in ('sfr', 'saddr')])
rows('-$2 -$3 - R W', 2, *[(3, f'{m} bit({x})') for m in ('SET1', 'CLR1', 'NOT1') for x in ('sfr', 'saddr')],
        )
rows('-$2 -$3 - R - W', 2, (3, 'MOV1 bit(saddr),CY'), (3, 'MOV1 bit(sfr),CY'))      # a word between read and write (q18; manual 7 / 8)
rows(_idle(5), None, (2, 'INCW SP'), (2, 'DECW SP'))
rows(_idle(4), None, (2, 'SEL RB,ALT'))
# Memory operands: the address part of the mode (as the captured MOV rows), then the operation's cycles
for _n, _pre, _modes in ((2, '-$2 - -', ('[P]', '[+]', '[-]')), (2, '-$2 - - -', ('[X8]', '[X16]')),   # base index: one more (q18)
                         (3, '-$3 - - -', ('[D]',)),
                         (4, '-^4 -$4 - -', ('[D]', '[X8]'))):      # 4 bytes: taken one word after the first
    for _x in _modes:
        rows(_pre + ' R', None, (_n, f'MOV R8,{_x}'))
        rows(_pre + ' B W', None, (_n, f'MOV {_x},R8'))
        rows(_pre + ' R -', None, (_n, f'ALU R8,{_x}'), (_n, f'CMP R8,{_x}'))
        rows(_pre + ' B R', None, (_n, f'CMP {_x},R8'))          # memory destination: B before the read (q17)
        rows(_pre + ' B R W', None, (_n, f'ALU {_x},R8'))
        rows(_pre + ' R W -', None, (_n, f'XCH R8,{_x}'))        # one word behind the write (q17, internal RAM)
rows('-$2 - - R W -', None, (2, 'ROR4 [P]'), (2, 'ROL4 [P]'))        # 7 / 3
rows('-$2 R R', (1, None), (2, 'MOV R8,[S]'))                         # [saddrp]: the pointer, then the byte
rows('-$2 R W', (1, None), (2, 'MOV [S],R8'))
rows('-$2 R R W', (1, None, None), (2, 'XCH R8,[S]'))
rows('-$3 R R', (1, 2), (3, 'CMP saddr,saddr'))                   # 5 (q18; the manual has 6 / 1)
rows('-$3 R R', (1, 2), (3, 'CMPW saddr,saddr'))
rows('-$2 - - J', None, (2, 'BR R16'))
rows('-$2 R', 'psw', (2, 'MOVW R16,SP'))            # 11 FC / 13 FC: SP through its address FFFCH, as an sfr
rows('-$2 B W', 'psw', (2, 'MOVW SP,R16'))


# Rows from the captures of 2026-11-26 (sets q22, q23: every form three times from internal RAM, 0 / 1 NOP in
# front). Each was found with `hyp.py find` as the row of its template that
# agrees with all its captures; the comment gives the manual's count. Where the decision of a conditional branch
# sits ("?") the captures cannot show: it is put where the 2-byte branches have it, behind the last common word.
rows('-$2 - - - J W - W', 'sp', (2, 'CALL R16'))                                    # 9 / 0 (q22 2, 4, 17, 19)
rows('-$3 - - R W', 2, (3, 'INCW saddr'), (3, 'DECW saddr'))                        # 6 / 2
rows('-$3 R R W - W', (1, 2, 2, 1), (3, 'XCH saddr,saddr'), (3, 'XCHW saddr,saddr'))   # 8 / 0: both reads, then the
# writes in the other order (the second operand's byte first)
rows('-$2 ' + ' '.join('-' * 25), None, (2, 'MULUW R16'))                           # 26 on the chip; the manual has 27
rows('-$2 ' + ' '.join('-' * 24), None, (2, 'DIVUW R8'))                            # 25 (divisor 0 and 3 alike); manual 26
rows('-$2 ' + ' '.join('-' * 47), None, (2, 'DIVUX R16'))                           # 48 (two divisors alike); manual 50
rows('-$3 - - - - ? - - J /', None, *[(3, m + ' TGT') for m in ('BLT', 'BGE', 'BLE', 'BGT', 'BNH', 'BH')])   # 9 (5)
rows('-$3 R W - - ? - J /', 1, (3, 'DBNZ saddr,TGT'))                               # 9 (6)
rows('- -$4 - R - - ? - J /', 2, *[(4, f'{m} bit({x}),TGT') for m in ('BF', 'BT') for x in ('saddr', 'sfr')])   # 10 (7); sfr 11 (8)
rows('-$2 - -$3 - - - - ? - J /', None, *[(3, f'{m} bit({x}),TGT') for m in ('BF', 'BT') for x in ('R8', 'sfr')])   # 10 (7): A, X, PSWL
rows('- -$4 - R - ? W - - - J / -', 2, (4, 'BFSET bit(saddr),TGT'), (4, 'BTCLR bit(saddr),TGT'),     # 12 (7): the write
     (4, 'BFSET bit(sfr),TGT'), (4, 'BTCLR bit(sfr),TGT'))      # before the branch. sfr.bit: the saddr row with an SFR
# cycle; no bus capture (not taken on the bench), checked by its 16 timer forms only (m2.py time)
rows('-$2 - -$3 - - - - ? - - J /', None, (3, 'BFSET bit(R8),TGT'), (3, 'BTCLR bit(R8),TGT'))      # 11 (7)
rows('-$2 - -$3 - - - - ? - - J - /', None, (3, 'BFSET bit(sfr),TGT'), (3, 'BTCLR bit(sfr),TGT'))  # 12 (7): PSWL; one word
# behind the branch word (the target's address cycle comes, the fetch one state later than behind any other J)
# BR [rp] / CALL [rp] (q22 5, 6, 20, 21, code in internal RAM, found with `hyp.py find`): a branch to the pair's
# address, the target word through the fetch path (T), one word, the branch to it; CALL's pushes behind that
rows('-$2 - - j T - J', None, (2, 'BR [P]'))
rows('-$2 - - j T - J W - W', 'sp', (2, 'CALL [P]'))
rows('-$4 B B B B W', 1, (4, 'MOV sfr,IMM'))        # MOV STBC,#byte (09 44; q23 60, 61): five words before the write, and
# on the pins the address is there and ALE is high through the last four of them (ALE rises 4.1 states before it
# falls: pins.py). Which of the five are B is from the ALE width, not from the cycles ('-$4 - - - B W' gives the same)


# Entries and context switches (interrupt session). New words:
#   V   the vector word is read from the mask ROM: an address cycle (ALE, no /RD) at the vector's address, 2 states
#       as the data reads from the mask ROM that the harness makes; the first push comes 3 states behind its ALE,
#       so one word follows (no capture can tell a 3-state cycle from this: nothing else can have the bus there)
#   A   the acknowledge state: the sequencer has the bus for one state and no ALE comes (the vector number comes
#       from the interrupt controller, which sits on the peripheral bus); needs the bus free like B
#   w!  from this word on the bus unit starts no fetch, until the branch word (the queue's content is void)
# Key (0, ...): no opcode; the row runs in place of the next instruction (m1.run, irq).
rows('- A V! - W - W - - - J W - W', 'sp', (0, 'INT'))            # vectored entry, TPF = 0
rows('- A j - W - W T - J W - W', 'sp', (0, 'INT TPF'))         # TPF = 1: the vector through the queue, as CALLT's word
rows('- - V! - W - W - - - J W - W', 'sp', (1, 'BRK '))           # 20 / 0 in the manual; always 003EH
rows('- A A - - - - - - J', None, (0, 'INT CS'))                 # the context-switch entry: 11 states, two with the bus held (q31 61 - 63)
# Standby: the routine the sequencer is in while the CPU clock stands, and the three
# states behind the release: PC to the prefetch pointer (this word is begun before the clock stands: the address is on
# the pins all the time), the branch word. ALE is high for the first two of them (as in every branch), the fetch at PC
# starts in the third
rows('- J', None, (0, 'STBY'))
rows('- j T - J W - W', 'sp', (1, 'CALLT [S]'))                 # 13 / 0; measured with TPF = 1 only
rows('-$2 - - - - - - - - - J', None, (2, 'BRKCS RB'))           # 12 / 0: nothing on the bus but the branch
rows('-$2 -$3 - J - - - A', None, (3, 'RETCS addr16'))          # 6 / 0 in the manual. Pinned from internal RAM (q27 11,
# 13): the third byte is asked for one state behind the second, one word, the branch, and four words behind it, as
# RETI has them; one of the four has the bus for a state (the fetch behind the target's first fetch comes a state
# late, 10 of 10 captures; which of the four the captures do not say: put last)

# Macro service (macro-service session): one row per mode, no opcode (key
# (0, ...)); the row runs in place of the next instruction, the queue and PC stay. The head is the entry's: a first
# word, then one state with the bus held and no ALE (A: the controller names the channel and the mode). R / W: the SFR's cycle (one, a byte or a word) and the memory's (one per byte).
# 'out' = SFR -> memory, 'in' = memory -> SFR. Measured: 8 out inc (external and internal memory), 16 out inc,
# 8 in inc (to a counter-unit register); the others are written from these (bench set q32)
rows('- A - - R W - - - - -', None, (0, 'MS 8 out inc'))
rows('- A - - R W - - - -', None, (0, 'MS 8 out kept'))
rows('- A - - R W - - B W - - - - -', None, (0, 'MS 16 out inc'))
rows('- A - - R W - - B W - - - -', None, (0, 'MS 16 out kept'))
rows('- A - - R - W - - - - -', None, (0, 'MS 8 in inc'))
rows('- A - - R - W - - - -', None, (0, 'MS 8 in kept'))
rows('- A - - R - B R - W - - - - -', None, (0, 'MS 16 in inc'))
rows('- A - - R - B R - W - - - -', None, (0, 'MS 16 in kept'))


def unit_cycle(lo, w, t, phase):
    """states of an SFR cycle that starts in state t. The counter unit (CRnn, UDCn, UDCCn) and the timer unit (TMn,
    MDn, TMCn) take the access on their own clocks: the cycle lasts until the unit's clock edge. Both clocks are
    one free-running chain (3 states, and every second edge of it); phase = where it stands (0-5), not known for
    a capture."""
    if 0x88 <= lo <= 0x8f:
        nmin, mod, off = 5, 6, 0                # TMn, MDn
    elif lo in (0x80, 0x82):
        nmin, mod, off = 3, 6, 0                # TMCn
    elif 0x08 <= lo <= 0x0f or 0x1c <= lo <= 0x1f or lo in (0x72, 0x7a):
        nmin, mod, off = 3, 3, 0 if w == 'R' else 2     # CRnn, UDCn, UDCCn: writes end 2 states behind the read edge
    else:
        return CYC['S']
    n = nmin
    while (t + n - phase) % mod != off:
        n += 1
    return n


def word(tok):
    """(kind, k, keep) of a micro-word: kind$k latches the first k bytes; kind^k waits for them and leaves them in
    the queue (a later cycle word with $k takes them when its cycle starts)"""
    tok = tok.rstrip('!')                           # 'word!': see STOP below
    if tok == 'T':                                  # two bytes more than the instruction has: the target word
        return '-', 'T', False
    m = re.fullmatch(r'([^$^]+)(?:([$^])(\d))?', tok)
    return m.group(1), int(m.group(3) or 0), m.group(2) == '^'


def is_page(b0):
    return b0 in table()[1] and b0 != 0x01


@functools.lru_cache(maxsize=None)
def chip(path, exact=False):
    """[(state, kind, low address, data)] after the marker write, states relative to it (exact: not rounded to states)"""
    lines = [l.split() for l in open(path) if l.strip()]
    rec = []
    for p in lines:
        k = [x for x in p if x in ('F', 'W', '-')][0]
        a = int([x for x in p if x.startswith('A0-7=')][0][5:], 16)
        d = [x for x in p if x.startswith('D0-7=')]
        # 'P' = an ALE pulse too short for a cycle (marked "spike" in the tables written)
        rec.append((float(p[0]), 'P' if 'spike' in p and k == '-' else {'F': 'F', 'W': 'W', '-': 'I'}[k], a,
                    int(d[0][5:], 16) if d else None))
    m = [i for i, r in enumerate(rec) if r[1] == 'W' and r[2] == 0xe0 and r[3] == 0x15][0]
    if not exact:                   # an ALE-only record 1.2 ... 1.85 states behind an internal cycle's ALE with the same
        for i in range(1, len(rec)):    # address byte is off the state grid: a spike, not a cycle. Tables of earlier
            r, q = rec[i], rec[i - 1]   # captures do not mark them (q12 21: 1.68 states behind a write to CCW)
            if r[1] == 'I' and q[1] == 'I' and r[2] == q[2] and 1.2 < r[0] - q[0] < 1.85:
                rec[i] = (r[0], 'P', r[2], r[3])
    return [((r[0] - rec[m][0]) if exact else round(r[0] - rec[m][0]), r[1], r[2], r[3]) for r in rec[m + 1:]]


def no_pulses(cyc):
    """without the extra ALE pulses half a state into a state (they are not cycles): an ALE-only record with an
    undriven bus (FFH); one followed by another cycle one state later; the second ALE of a PSW / SP cycle (the same
    address again one state later)"""
    out, skip = [], False
    cyc = [c for c in cyc if c[1] != 'P']       # spikes by their width (tables with the mark)
    for j, c in enumerate(cyc):
        if skip:
            skip = False
            continue
        if c[1] == 'I':
            nxt = cyc[j + 1] if j + 1 < len(cyc) else None
            if c[2] == 0xff and not (nxt and nxt[1] == 'I' and nxt[2] == 0xff and nxt[0] - c[0] <= 1):
                continue
            if nxt and nxt[0] - c[0] <= 1:
                # a cycle with a second ALE: keep the first. The second edge reads the same address, or FFH when
                # port 4 is released by then (seen at 16 ns sampling, q21 10: the SP write of MOVW SP,#word)
                if nxt[1] == 'I' and nxt[2] in (c[2], c[2] + 1 & 0xff, 0xff):
                    skip = True
                else:
                    continue
        out.append(c)
    return out


@functools.lru_cache(maxsize=None)
def tests_of(path):
    return json.load(open(path))['tests']


@functools.lru_cache(maxsize=None)
def system_mem():
    """the code outside a test's image that an entry runs through: the mask ROM (the vector table, 0000H-1FFFH), the
    monitor EPROM (its jump table at 2003H ... and the tables at 8000H for TPF = 1) and the monitor's RAM tables"""
    mem = {}
    mon = open(os.path.join(WORK, 'build', 'remon', 'remon.bin'), 'rb').read()
    mem.update({a: mon[a] for a in range(0x2000, 0xc000)})
    rom = open(irom(), 'rb').read()
    mem.update(enumerate(rom))
    for i in range(32):             # what the monitor writes at reset (fw/remon/remon.asm, vt0 / vt1): the RAM jump
        mem.update({0xcf00 + 3 * i: 0x57, 0xcf01 + 3 * i: 0, 0xcf02 + 3 * i: 0,        # table, RETI per vector,
                    0xcf60 + 3 * i: 0x56, 0xcf61 + 3 * i: 0, 0xcf62 + 3 * i: 0})       # and RET per CALLT entry
    return mem


TRACE = None                         # a list: run() appends (state, row, word index, word) for every state of a word
BUSLOG = None                        # a list: run() appends (state, 'fetch' / R / W / J, row name, word index, the row's
#                                      words) for every cycle it starts: which word of which row a cycle belongs to (pins.py)
PULSES = None                        # a dict: {(row, word index, word, state of the word, address byte): [(set, test)]}


def pulses_of(setname, i, path, lo, hi, real):
    """the extra ALE pulses of a capture that agrees (the records no_pulses() drops), each put into the micro-word
    that the machine runs in the pulse's state. real = the capture's cycles [(state, kind, address)]."""
    words = {}
    for s, name, idx, tok in TRACE:
        words.setdefault(s, (name, idx, tok))
    cycles = {(s, a) for s, k, a in real}
    for tau, k, a, d in chip(path, exact=True):
        s = int((tau + 0.05) // 1)
        if k not in 'IP' or not lo <= tau < hi or ((round(tau), a) in cycles and abs(tau - round(tau)) < 0.2):
            continue
        name, idx, tok = words.get(s, ('(between rows)', 0, ''))
        n = 0                                           # which state of the word (a word held by a fetch lasts longer)
        while words.get(s - n - 1) == (name, idx, tok) and s in words:
            n += 1
        PULSES.setdefault((name, idx, tok, n, f'{a:02X}'), []).append((setname, i, round(tau - s, 1)))


def show_pulses():
    by = {}
    for (name, idx, tok, n, a), v in PULSES.items():
        by.setdefault(name, []).append((idx, n, a, tok, v))
    for name in sorted(by):
        row = ' | '.join(sorted({' '.join(r[0]) for (_, sig), r in ROWS.items() if sig == name}))
        cells = [f'word {idx + 1} ({tok}){f" +{n}" if n else ""}: {a} x{len(v)} at +{min(x[2] for x in v)}..{max(x[2] for x in v)}'
                 for idx, n, a, tok, v in sorted(by[name])]
        print(f'{name:22s} {row:30s} ' + '; '.join(cells))
HOOK = None                          # a function called by report() with every capture's run (acc.py)
LASTLOG = {}                         # (set, test) -> the number of rows the machine started (how far it got)
RESULT = {}                          # (set, test) -> (agrees in every cycle, the test's name)
USED = {}                            # (set, test) -> the rows it used (filled when STAT[3] is cleared per test)
STAT = [0, 0, set(), set()]          # cycles compared, instructions run, their signatures, the rows used ("n signature")


OLD = {'s2': ('s2/s2_trace', 's2/trace'), 's3': ('s3/s3_trace', 's3/trace'), 's4': ('s4/s4_trace', 's4/trace'),
       's5': ('s5/s5_trace', 's5/trace'), 'camp': ('camp/c_trace', 'camp/trace'), 'phase': ('phase/p_trace', 'phase/trace')}


def check(setname, verbose, only=None):
    """a set of captures through the machine (m2.bus: the fields, the bus unit, the interrupt controller; every cycle
    from the monitor's call with address and data byte), for the tools that look into a run: fills USED, RESULT,
    LASTLOG, calls HOOK and, for a capture that agrees, pulses_of() with TRACE / BUSLOG of its run in states from
    the marker write."""
    import m2
    import m3                                                   # noqa: F401
    global TRACE, BUSLOG

    def hook(setname, i, t, path, M, tm, cyc, got, ok, trace, buslog):
        global TRACE, BUSLOG
        lg = [(s - tm, n, nm) for s, n, nm in M.used if s > tm]
        end = next((lg[j][0] for j in range(len(lg) - 2) if [x[2] for x in lg[j:j + 3]] ==
                    ['PUSH LIST', 'SEL RB', 'MOVW R16,SP']), M.t + 1 - tm)     # the harness's code behind the test
        USED[(setname, i)] = {f'{n} {nm}' for s, n, nm in lg if s < end}
        RESULT[(setname, i)] = (ok, t['mn'])
        LASTLOG[(setname, i)] = len([1 for s, n, nm in lg if s < end])
        keep = TRACE, BUSLOG
        if TRACE is not None:
            TRACE = [(s - tm, nm, idx, w) for s, nm, idx, w in trace]
        if BUSLOG is not None:
            BUSLOG = [(s - tm, w, nm, idx, ' '.join(ROWS[k][0]) if (k := next((k for k in ROWS if k[1] == nm), None)) else '')
                      for s, w, nm, idx in buslog]
        real = [(s, k, a) for s, k, a, d in cyc]
        if HOOK is not None:
            HOOK(setname, i, t, 0, [c for c in real if 0 <= c[0] < end], [c[:3] for c in got if 0 <= c[0] < end], end,
                 [(s, nm) for s, n, nm in lg if s < end], ok)
        if ok and PULSES is not None:
            pulses_of(setname, i, path, 0, end, real)
        TRACE, BUSLOG = keep
    m2.CAPHOOK = hook
    try:
        return m2.bus(setname, verbose, only)
    finally:
        m2.CAPHOOK = None


def check_iram(setname, verbose, only=None):
    """the same: a capture is one run whether its test's code is external or copied to internal RAM"""
    return check(setname, verbose, only)


def manual_operands(n, sig):
    """the operand column of the manual's table 10.1 (docs/upd78312/timing_part*.csv) for a row signature: (mnemonic,
    operands, mode column 0 / 1) or None (stack lists, strings, shifts: formulas in n)"""
    mn, _, ops = sig.partition(' ')
    word = mn in ('MOVW', 'ALUW', 'CMPW', 'XCHW', 'INCW', 'DECW')
    mn = {'ALU': 'ADD', 'ALUW': 'ADDW'}.get(mn, mn)
    if mn in STRINGS or mn.startswith('CMPM') or mn.startswith('CMPBK') or mn == 'SHIFT' or ops == 'LIST' and n == 2:
        return None
    alt = 0

    def one(o, first):
        nonlocal alt
        if o in ('R8', 'R16'):
            acc = mn in ('ADD', 'CMP', 'ADDW', 'CMPW', 'XCH', 'XCHW', 'MOV', 'MOVW') and other not in ('R8', 'R16', 'IMM')
            if mn in ('MULU', 'INC', 'DEC', 'DIVUW'):
                return 'r1'
            if mn in ('INCW', 'DECW'):
                return 'rp2'
            if mn in ('BR', 'CALL', 'MULUW', 'DIVUX'):
                return 'rp1'
            if mn == 'DBNZ':
                return 'r2'
            if other == 'IMM':
                return ('AX' if mn != 'MOVW' else 'rp1') if word else ('A' if mn != 'MOV' else 'r1')
            if acc or (n == 1 and first):
                return 'AX' if word else 'A'
            return ('rp' if first else 'rp1') if word else ('r' if first else 'r1')
        if o == 'IMM':
            return '#word' if word else '#byte'
        if o in ('saddr', 'sfr'):
            return o + ('p' if word else '')
        if o == 'addr16':
            return '!addr16'
        if o == '[S]':
            return '[saddrp]'
        if o[0] == '[':
            alt = 0 if o in ('[P]', '[+]', '[-]') else 1        # register indirect / base, base index, index
            return 'mem'
        if o.startswith('bit('):
            x = o[4:-1]
            if x == 'sfr' and n == 1:
                return 'CY'
            # the 02 page (PSWL / PSWH bits) is one byte shorter than the 08 page (sfr.bit); a branch has its displacement
            return {'saddr': 'saddr.bit', 'R8': 'A.bit', 'sfr': 'sfr.bit' if n >= (4 if 'TGT' in ops else 3) else 'PSWL.bit'}[x]
        if o == 'TGT':
            return '!addr11' if mn == 'CALLF' else '!addr16' if mn == 'CALL' or (mn == 'BR' and n == 3) else '$addr16'
        return {'CY': 'CY', 'LIST': 'PSW', 'SP': 'SP', 'RB': 'RBn', 'ALT': 'ALT'}.get(o, o)
    parts = [p for p in ops.split(',') if p]
    out = []
    for j, o in enumerate(parts):
        other = parts[1 - j] if len(parts) == 2 else None
        out.append(one(o, j == 0))
    return mn, ','.join(out), alt


def manual():
    """every row against the manual's table 10.1: state count = the row's words with internal-RAM cycles (R 2 states;
    W 1, its cycle 2; J 2), idle = states that leave the peripheral bus free (the row's states minus B words and
    cycle states). Branch rows: the manual gives idle 0 (the prefetched bytes are lost), not compared."""
    import csv
    tab = {}
    for part in '12':
        for r in csv.DictReader(open(os.path.join(ROOT, 'docs', 'upd78312', f'timing_part{part}.csv'))):
            tab[(r['mnemonic'], r['operands'].replace(' ', ''))] = r
    num = lambda x, alt: int(re.findall(r'\d+', x)[min(alt, len(re.findall(r'\d+', x)) - 1)])
    same = diff = none = 0
    for (n, sig), (row, ai) in sorted(ROWS.items()):
        m = manual_operands(n, sig)
        r = tab.get(m[:2]) if m else None
        if r is None:
            none += 1
            print(f'{n} {sig:24s} {" ".join(row):26s} not in the table as one row' + (f' (looked for {m[0]} {m[1]})' if m else ''))
            continue
        nt = None
        if '?' in row:                                  # taken / not taken
            q, sl = row.index('?'), row.index('/')
            row, nt = row[:q] + row[q + 1:sl], row[:q] + row[sl + 1:]
        cnt = lambda rw: (sum({'R': 2, 'J': 2, 'V': 2}.get(word(t)[0], 1) for t in rw),
                          sum(1 for t in rw if word(t)[0] == '-') - sum(1 for t in rw if word(t)[0] == 'W'))
        st, idle = cnt(row)
        mem = r['operands'].endswith('mem') or r['operands'].startswith('mem')
        note = r['notes']
        mst = num(r['states'], 0)
        mid = num(r['idle'], 0)
        if mem and m[2]:                                # base / base index / index modes: the second number
            a = re.search(r'(\d+), (\d+)', note)
            mst = mst + 1
            mid = mid + (0 if 'mem,A' in r['operands'] and m[0] in ('MOV',) else 1)
        mnt = re.search(r'not taken (\d+)', note)
        ok = st == mst and (idle == mid or 'J' in row)
        if nt is not None and mnt:
            ok = ok and cnt(nt)[0] == int(mnt.group(1))
        same, diff = same + ok, diff + (not ok)
        print(f'{n} {sig:24s} {" ".join(row):26s} row {st} / {idle}   manual {mst} / {mid}'
              + (f', not taken {cnt(nt)[0]} against {mnt.group(1)}' if nt is not None and mnt else '')
              + ('' if ok else '   DIFFERS'))
    print(f'{same} rows as the manual, {diff} differ, {none} not compared')


if __name__ == '__main__':
    if sys.argv[1:2] == ['manual']:
        manual()
        sys.exit()
    if sys.argv[1:2] == ['forms']:
        sys.exit('m1.py forms is gone: python3 m2.py bus @irq (the interrupt captures by one command, with the tally by form)')
    v = '-v' in sys.argv
    if sys.argv[1:2] == ['pulses']:
        del sys.argv[1]
        PULSES, TRACE = {}, []
    else:
        sys.exit('m1.py SET is gone (it had a run of its own): python3 m2.py bus SET | @stored | @round | @irq')
    for s in [a for a in sys.argv[1:] if a != '-v']:
        check(s.split(':')[-1], v)
    show_pulses()
