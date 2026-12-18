#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""uPD78312 datapath: the micro-words of m1's rows with fields, run by one
interpreter that enforces the limits, and the minimum word count the limits allow for each row.

Fixed choices (made once; a change is a finding to report, not a knob). D = documented by NEC, R = forced by a
row that a capture pins, A = assumed:
  C1  The register file is the internal RAM behind ONE port: one access per state, a read or a write, of a byte or of
      a register pair. (A; for the 16 bits: the block diagram's 16-bit internal bus, and a saddrp word is ONE cycle
      on the pins. US 4,870,562 has an 8-bit internal data bus; `m3.py rows --bytebus` tests that reading.)
  C2  One transfer on the internal bus per state: one source, any sinks. A register-file access is such a transfer. (A)
  C3  TA and TB are the ALU's input latches: their only way out is through the ALU. The result is latched in L. (A,
      from "ALU with temporary registers TA / TB" in the block diagram)
  C4  Within a state the transfer comes first, the ALU pass second (two-phase clock, D): a value transferred in a
      state can pass the ALU in that state; L can be transferred from the next state on. (R: ALU A,saddr = -$2 R)
  C5  One ALU pass per state. The ALU is 16 bits wide (D: "16-bit ALU" in the data sheet's feature list).
  C6  The first word of a row makes no transfer of its own: the last transfer of the row before it (a register
      write, or the data state of a store) falls into it. That "tail" is one write into the file. (R: MOV A,[HL]
      ends with its read cycle; ALU r,r has three accesses and three words)
  C7  A bus cycle to internal RAM uses the file's port in its data state (the last state). (A)
  C8  No instruction is shorter than three states (D: "the shortest instructions require three states").
  C9  The Boolean processor (D: block diagram; "1-bit and 8-bit logic") does one bit operation per state, on a PSW
      bit without the bus.
  BP  (bit forms) The Boolean processor has a byte latch on the ring: loaded from the internal bus,
      read back onto it; the instruction's 3-bit field selects the bit. (D for the block and its place on the
      ring: block diagram; A for the latch: nothing is drawn inside or between.) Within a state the transfer comes
      first, the bit operation second, as C4 has it for the ALU (R: SET1 saddr.bit = '- -$2 R W', pinned: the
      byte read in the data state is written in the next state); the changed byte can be transferred from the
      next state on. Bus sources / sinks 'BP'; 'RT' = the register of a bit operand (A, X).
  PC  (branches) PC and SP are registers on the ring (D: block diagram), bus sources and sinks like any
      other, not file accesses (C1 does not count them). PC as a source is the address of the next instruction
      (D: manual 10-63, "the start address of the next instruction") and is that only when all bytes of the
      instruction have been taken. PCL / PCH: its bytes as sinks (RET: the two pops).
  SPC The prefetch pointer in the address path (D: block diagram). Loaded from the internal bus or from the ALU
      output, as AD (D: the same bar). A branch target fetch can start in the state that loads SPC (as a cycle
      with AD; A1 is not a limit), and behind a running cycle.
  SPn The stack pointer counts up and down by itself, one count per state (A for the counter; R under C2 / C3 / C6:
      with SP only through the ALU, PUSH PSW would need six states and has five at most, pinned). The count takes
      effect at the end of the state. "decremented before write ... incremented after read" (D: manual 3-8).
      SP reaches a cycle through the address latch: SP -> AD is a transfer (D for the path; A for the latch).
  DO16 The write data latch holds a word; a stack push writes its high byte, then its low byte, in two cycles (A)
Added for the stack lists and the strings:
  ZL  The sequencer's condition latch "the pass was zero": loaded by a pass the micro-word marks (z), held until
      the next marked pass. (R: DBNZ adds its target between the decrement and the decision, timer form 1347)
  N   The list counter, 3 bits, preset to 7 or 0, one count per state: it names the pair of the file a list bit
      stands for. (A)
  sl / sr  ALU passes that move TB one place; the bit moved out is the condition lb. (A; where the chip's shifter
      sits is open: the shift rows have no fields yet)
  PSW A register on the ring (D: block diagram): a word as a source, its two bytes as sinks.
  RBL The bank the file is addressed with is taken from the PSW in the first word of an instruction, and so for
      the tail. (R: 22 POPU tests; `m3.py func --no-rbl`)
  LOOP / EXIT / IF  the sequencer's loop, its way out, a decision between two runs of words (A). `m3.py rows`
      places every part of a loop row by itself; checked() holds a loop row's words to m1.expand().
  SPn against "SP through the ALU": `m3.py rows --spalu`. SPn is forced by PUSH PSW only; POP PSW and the push of
      a list follow from their jobs without it. Not decided.
Added for the shifts, ROR4 / ROL4, the word forms and the 01 prefix:
  sh  the instruction's shift / rotate as an ALU pass on TB, one place (D: the block diagram has no shifter beside
      the ALU); the count is the 3-bit field of the second byte, through the ALU in TA with ZL (not N)
  d4m / d4a  ROR4 / ROL4's two passes: the memory's new byte, A's new value (A: a pass function by the opcode)
  The 01 prefix is a row of three words without a job; the rows behind it are the rows without it (Insn.pre).
  MULU / MULUW / DIVUW / DIVUX: under C5 with add and shift as two passes they are shorter than the limits allow
  (MULU 17 against 18; the others by far). On the user's decision they run on MD (UNDECIDED): the cheapest
  machine that meets the counts, a 16-bit shift register Q and one restoring / shift-add step per state ('ms',
  'ds'), TB cleared at the start (clr). psw_read(): the PSW through the 01 prefix (the stored PSW tests).
  m3.py rows: a turn of a loop is also placed as two turns (what the second costs: TURN_BUDGET), and a loop row
  as a whole without a turn (C8). m3.py gaps: every word without a job by its place.
Added for memory operands whose address comes from a register:
  AD  The bus unit's address latch. A cycle's address comes from the instruction bytes (saddr, sfr, !addr16: formed
      by the bus unit) or from AD; AD is loaded from the internal bus or from the ALU output. (D: block diagram,
      manual PDF 35: the bar in the address path has both inputs)
  A1  NOT a limit, a hypothesis only (`m3.py rows --a1`): a cycle with AD starts in a later state than the one that
      loads AD. No row forces it and no document states it; it would take one word off the unexplained words of
      the register modes. The default minimum lets the cycle start in the state that loads AD.

  m3.py rows [--bytebus] [--a1] [--hand N] [--hand-data N] [--h2] [--spalu]
                        every field row: measured words, the minimum the limits allow, verdict, words
                        without a job. --bytebus: a register pair takes two transfers (the patent's 8-bit data
                        bus); --a1: with the hypothesis A1; --hand N: with hypothesis H3 (a cycle starts N states
                        after its address was sent over the 16-bit address path; !addr16 sends its immediate in
                        word 2); --hand-data N: write data of the execution unit reach the pins N states after
                        they were sent (H1's write-data part); --h2: with hypothesis H2 (the first bus word two
                        states behind the word that makes the address; the doubled states taken as given);
                        --spalu: the lists, POP PSW and INCW / DECW SP with SP through the ALU instead of the
                        counter SPn (PUSH PSW cannot be written so)
  m3.py sets            the directed test sets (the runs of 2026-11-14: division by 0; the PSW as an sfr operand)
  m3.py readings        the shift place and MULU under readings that are not field rows
  m3.py gaps            every word marked gap in every field row, by what is in front of it and behind it
  m3.py func            the chip's instruction tests whose instruction under test has a field row: executed from the
                        fields alone, compared with the chip. --no-rbl: without the
                        bank latch RBL (the PSW's bank bits as they are), to show the tests that force it
"""
import atexit
import heapq
import itertools
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(__file__))
import m1                                                       # noqa: E402
import m2                                                       # noqa: E402
from m2 import CY, SUB, PV, AC, RSS, Z, S, IE, ACC             # noqa: E402


class Limit(Exception):
    """a micro-word asks for more than the datapath has"""


def w(x=None, alu=None, bus=None, k=0, keep=False, bit=False, gap=False, ad=False, dbl=False, spc=False, sp=None,
      n=None, z=False, clr=False, ack=None, stop=False, stby=False, rst=False):
    """one micro-word.
    x    the bus transfer (source, sink, ...): R0 / R1 = the instruction's register operand 0 / 1, RA = register A,
         RB / RX = the base pair / the index register of the memory operand, I = the immediate operand (for a
         memory operand: its displacement), D = the bus unit's read data, L = the ALU result; sinks also TA, TB,
         DO (the bus unit's write data), AD (the bus unit's address latch)
    alu  (function, part, flags): op = the instruction's operation (ADD ... XOR, CMP = SUB), pa / pb = pass TA / TB,
         inc, dec, adj, add (TA + TB, for an address); part b = byte, w = word; flags: the pass writes the PSW flags
    ad   the ALU output of this state's pass goes to the address latch AD
    bus  ('Ra', i) = a read cycle starts (address = memory operand i, formed by the bus unit from the instruction
         bytes; 'AD' = the address latch; 'P' = the pointer of [saddrp], a word), 'Rd' = its data state;
         ('Wa', i) = a write cycle starts (its data state is the next state)
    dbl  this word is the first state of the cycle that follows, doubled: that cycle's address is on the pins and
         ALE is high from this state on (m1's B; pins.py: 311 of 311 instances). The word needs the bus free and
         starts no cycle of its own. The interpreter requires a cycle start behind it (only dbl words between) and
         the cycle's address to be the one the bus unit has in this state. Why a row has it is not known: the
         limits do not require it, so it is no job for the minimum
    k    the instruction's first k bytes are taken at the end of this word ('-$k'); keep: they stay in the queue
    bit  the Boolean processor does one bit operation (C9). True: on a PSW bit named by the opcode (SET1 CY, SWRS,
         DI / EI). 'cy': CY <- the operand bit (MOV1), CY <- CY and / or / xor the operand bit, inverted for "/";
         'mod': the operand bit <- 1 / 0 / its inverse / CY (SET1, CLR1, NOT1, MOV1; BFSET, BTCLR); 'test': the
         operand bit goes to the sequencer's condition T. The operand bit is a PSW bit (pages 02: no bus) or the
         bit of the byte in BP that the instruction's bit field selects; the transfer of the state comes first
    spc  the ALU output of this state's pass goes to the prefetch pointer SPC (the branch target on the address path)
    sp   'dec' / 'inc': the stack pointer counts by one at the end of this state
    bus  (branches) 'J' = the first state of the branch word: the doubled first state of the target fetch (the
         target must be in SPC from an earlier state: it is on the pins), the queue is flushed; 'Jf' = its second
         state, in which the target fetch starts. A write cycle of a 16-bit DO: ('Wa', i, 'H' / 'L')
         'j' = the first state of J alone (BR [rp] / CALL [rp]): the fetches go to the address in SPC; the word
         behind it, k = 'T', lasts until two bytes are in the queue and takes them: the target word, read
         through the fetch path. Bus source 'QT' = those two bytes (the queue's way into the ring)
    Q(c) / SL  not words: the sequencer's decision between two words ("?" and "/" of m1's rows). c = 'cc' (the PSW
         flags the mnemonic names), 'nz' (the pass held in ZL was not zero: DBNZ), 'T' (the bit tested: BT / BTCLR
         branch on 1, BF / BFSET on 0). The words behind Q run when the branch is taken, those behind SL when not
    spec(wd)  a word in front of the decision whose jobs serve the taken outcome only (the target's sum, the changed
         bit of BTCLR / BFSET): the pins leave one word between the decision and J, and the target is on the pins
         in J's first state, so the chip has it before it decides. Not a job of the outcome "not taken"
    z    the zero output of this state's pass goes to the sequencer's condition latch ZL (conditions 'z' / 'nz').
         Needed: DBNZ adds its target between the decrement and the decision (the pins leave one
         word before J), so the decrement's zero output has to be held over the add
    n    the list counter N (stack lists): 7 / 0 = preset, 'dec' / 'inc' = one count at the end of this state
    LOOP(body) / EXIT(c) / IF(c, a, b)  not words: the sequencer's loop (back to the first word of the body), the
         way out of it when c holds, a decision between two runs of words. c = 'z' (the condition latch ZL),
         'lb' (the bit the last shift pass moved out is 1), and the conditions of Q
    ack  'bus' (the context-switch entry): a second state with the bus held: the level comes from the controller
    ack  'ms' (macro service): the transfer's state with the bus held: the controller names the channel and the mode
    bit  'msend' (macro service): the request flag of the transfer's source <- 0, or its ISM <- 0 when the count
         reached 0 (ZL); the scan counter is cleared with it
    ack  (interrupt session) the sequencer has the bus for this state and no ALE comes: an access to the interrupt
         controller over the peripheral bus (m1's A). 'int': the acknowledge (the vector number comes back, the
         request flag is cleared, the ISPR bit set); 'ret': a return's reset of the ISPR bit and of EOS
    stop from this word on the bus unit starts no fetch, until the branch word (m1's 'word!')
    bus  ('Ra', 'VEC') = the read of the vector word from the mask ROM (m1's V; the bus unit forms the address from
         the vector number); 'jt' = the one-state branch word j to a table address the bus unit forms itself
         (CALLT: 0040H + 2n from the opcode, 8000H more with TPF = 1)
    gap  the chip takes this word; the limits do not require it and no job is known for it
    stby the word of the standby routine in which the CPU clock stands: its transfer is made before the clock
         stands (C6 does not hold for it: no instruction's tail falls into it)"""
    return dict(x=x, alu=alu, bus=bus, k=k, keep=keep, bit=bit, gap=gap, ad=ad, dbl=dbl, spc=spc, sp=sp, n=n, z=z,
                clr=clr, ack=ack, stop=stop, stby=stby, rst=rst, mark=None, spec=False)


def LOOP(body):
    return dict(w(), mark='loop', body=body)


def EXIT(cond):
    return dict(w(), mark='exit', cond=cond)


def IF(cond, a, b=()):
    return dict(w(), mark='if', cond=cond, a=list(a), b=list(b))


def Q(cond):
    return dict(w(), mark='?', cond=cond)


SL = dict(w(), mark='/')


def spec(wd):
    return dict(wd, spec=True)


def path(words, taken):
    """the words of one outcome of a row with a decision (the marker Q stays in as the place of the decision)"""
    marks = [i for i, wd in enumerate(words) if wd['mark']]
    if not marks:
        return words
    q, sl = marks
    return words[:q + 1] + (words[q + 1:sl] if taken else words[sl + 1:])


FIELDS = {}                         # (length, signature) -> (words, tail transfer or None)
A1 = 0                              # states from the load of the address latch to the start of a cycle with it (--a1: 1)
HAND = None                         # hypothesis H3 (--hand N): states from an address sent over the 16-bit address path (a
#                                     pair from the file, the ALU output, a 16-bit immediate) to the start of its cycle;
#                                     the bus unit's own read data (the pointer of [saddrp]) are not sent
HAND_DATA = None                    # hypothesis H1, write data (--hand-data N): states from write data sent by the
#                                     execution unit (not the bus unit's read data) to the data state of the write
H2 = False                          # hypothesis H2 (--h2): "address routine, a sequencer word, operation routine": the
#                                     first bus word of the operation (a cycle start, a doubled first state, the
#                                     target fetch) comes two states after the state that makes the address, when
#                                     the address comes out of the register file, the ALU or a 16-bit immediate;
#                                     not for SP, PC, read data, queue data. The doubled states are taken as given
#                                     (jobs of the operation routine), so the count shows the address words alone
HYP = {}                            # field rows as a hypothesis has them, used for the count under --hand only
NO_RBL = False                      # `m3.py func --no-rbl`: the file addressed with the PSW's bank bits as they are


RUN = {}                            # (length, signature) -> the words as they run, with the XIT marks (strings)


def no_xit(words):
    """the words without the XIT marks (a string's way out for a request has no state of its own): what the
    tallies and the search for the minimum read"""
    out = []
    for wd in words:
        if wd['mark'] == 'xit':
            continue
        out.append(dict(wd, body=no_xit(wd['body'])) if wd['mark'] == 'loop' else wd)
    return out


def row(words, tail, *keys):
    plain = no_xit(words) if any(wd['mark'] == 'xit' for wd in str_words(words)) else words
    for key in keys:                                # (one object per row: the tallies count rows by it)
        FIELDS[key] = (plain, tail)
        RUN[key] = (words, tail)


def str_words(words):
    """every word of a row, the bodies of its loops included"""
    for wd in words:
        yield wd
        if wd['mark'] == 'loop':
            yield from str_words(wd['body'])


def tokens(words):
    """the row as m1 writes it"""
    out = []
    for wd in words:
        if wd['mark'] == 'loop':                        # m1 expands the loop and what follows it (m1.expand)
            out.append('*')
            break
        if wd['mark']:
            out.append(wd['mark'])
            continue
        b = wd['bus']
        kind = b if isinstance(b, str) else b[0] if b else None
        if kind in ('Rd', 'Jf'):
            continue
        t = 'B' if wd['dbl'] else 'A' if wd['ack'] else {'Ra': 'R', 'Wa': 'W', 'J': 'J', 'j': 'j', 'jt': 'j', None: '-'}[kind]
        if kind == 'Ra' and b[1] == 'VEC':
            t = 'V'
        if wd['k'] == 'T':
            t = 'T'
        elif wd['k']:
            t += ('^' if wd['keep'] else '$') + str(wd['k'])
        out.append(t + ('!' if wd['stop'] else ''))
    return out


# ---- the rows ---------------------------------------------------------------------------------------------------------
W1 = w()                                        # the first word: nothing of its own (C6)
OPB, OPW = ('op', 'b', True), ('op', 'w', True)
PA, PB, PAW, PBW = ('pa', 'b', False), ('pb', 'b', False), ('pa', 'w', False), ('pb', 'w', False)
GAP = w(gap=True)

# one byte, the register in the opcode
row([W1, GAP, GAP], None, (1, 'NOP '))
row([W1, w(x=('R1', 'TA'), alu=PA), w(x=('L', 'R0'))], None, (1, 'MOV R8,R8'))
row([W1, w(x=('R0', 'TA'), alu=('inc', 'b', True)), w(x=('L', 'R0'))], None, (1, 'INC R8'))
row([W1, w(x=('R0', 'TA'), alu=('dec', 'b', True)), w(x=('L', 'R0'))], None, (1, 'DEC R8'))
row([W1, w(x=('R0', 'TA'), alu=('inc', 'w', False)), w(x=('L', 'R0'))], None, (1, 'INCW R16'))
row([W1, w(x=('R0', 'TA'), alu=('dec', 'w', False)), w(x=('L', 'R0'))], None, (1, 'DECW R16'))
row([W1, w(x=('R0', 'TA'), alu=PA), w(x=('R1', 'TB')), w(x=('L', 'R1'), alu=PB)], ('L', 'R0'), (1, 'XCH R8,R8'))
row([W1, w(x=('RA', 'TA'), alu=('adj', 'b', True)), w(x=('L', 'RA'))], None, (1, 'ADJ4 '))
row([W1, w(bit=True), GAP], None, (1, 'SET1 bit(sfr)'), (1, 'CLR1 bit(sfr)'), (1, 'NOT1 bit(sfr)'), (1, 'SWRS '))
row([W1, w(bit=True), GAP, GAP, GAP], None, (1, 'DI '), (1, 'EI '))
# The 01 prefix: three words without a job; what it leaves is a state of the decoder (the next instruction's saddr
# is an sfr: m2.run passes it on as Insn.pre). The rows behind it are the rows without it, from the same fields
row([W1, GAP, GAP], None, (1, '01 prefix'))
# register, immediate (the immediate is taken at the end of the second word)
row([W1, w(k=2), w(x=('I', 'R0'))], None, (2, 'MOV R8,IMM'))
row([W1, w(k=3), w(x=('I', 'R0'))], None, (3, 'MOVW R16,IMM'))
row([W1, w(x=('R0', 'TA'), k=2), w(x=('I', 'TB'), alu=OPB)], ('L', 'R0'), (2, 'ALU R8,IMM'))
row([W1, w(x=('R0', 'TA'), k=2), w(x=('I', 'TB'), alu=OPB)], None, (2, 'CMP R8,IMM'))
row([W1, w(x=('R0', 'TA'), k=3), w(x=('I', 'TB'), alu=OPW), GAP], ('L', 'R0'), (3, 'ALUW R16,IMM'))
row([W1, w(x=('R0', 'TA'), k=3), w(x=('I', 'TB'), alu=OPW), GAP], None, (3, 'CMPW R16,IMM'))
# register, register (two bytes: the second is taken at the end of the first word)
L1 = w(k=2)
row([L1, w(x=('R1', 'TA'), alu=PA), w(x=('L', 'R0'))], None, (2, 'MOV R8,R8'))
row([L1, w(x=('R1', 'TA'), alu=PAW), w(x=('L', 'R0'))], None, (2, 'MOVW R16,R16'))
row([L1, w(x=('R1', 'TB')), w(x=('R0', 'TA'), alu=OPB)], ('L', 'R0'), (2, 'ALU R8,R8'))
row([L1, w(x=('R1', 'TB')), w(x=('R0', 'TA'), alu=OPB)], None, (2, 'CMP R8,R8'))
row([L1, w(x=('R1', 'TB')), w(x=('R0', 'TA'), alu=OPW), GAP], ('L', 'R0'), (2, 'ALUW R16,R16'))
row([L1, w(x=('R1', 'TB')), w(x=('R0', 'TA'), alu=OPW), GAP], None, (2, 'CMPW R16,R16'))
row([L1, w(x=('R0', 'TA'), alu=PA), w(x=('R1', 'TB')), w(x=('L', 'R1'), alu=PB)], ('L', 'R0'), (2, 'XCH R8,R8'))
row([L1, w(x=('R0', 'TA'), alu=PAW), w(x=('R1', 'TB')), w(x=('L', 'R1'), alu=PBW), GAP], ('L', 'R0'),
    (2, 'XCHW R16,R16'))
row([L1, w(x=('I', 'BANK')), GAP, GAP], None, (2, 'SEL RB'), (2, 'SEL RB,ALT'))
# saddr / sfr operands: a cycle of the bus unit
row([L1, w(bus=('Ra', 1)), w(bus='Rd')], ('D', 'R0'),
    (2, 'MOV R8,saddr'), (2, 'MOVW R16,saddr'), (2, 'MOV R8,sfr'), (2, 'MOVW R16,sfr'),
    (2, 'MOVW R16,SP'))                                 # (MOVW AX,SP / SP,AX / SP,#word: a cycle at FFFCH, as an sfr)
row([L1, w(x=('R0', 'TA'), bus=('Ra', 1)), w(x=('D', 'TB'), alu=OPB, bus='Rd')], ('L', 'R0'), (2, 'ALU R8,saddr'))
row([L1, w(x=('R0', 'TA'), bus=('Ra', 1)), w(x=('D', 'TB'), alu=OPB, bus='Rd')], None, (2, 'CMP R8,saddr'))
row([L1, w(x=('R1', 'DO'), dbl=True), w(bus=('Wa', 0))], None,
    (2, 'MOV saddr,R8'), (2, 'MOVW saddr,R16'), (2, 'MOV sfr,R8'), (2, 'MOVW sfr,R16'), (2, 'MOVW SP,R16'))
row([w(k=3), w(x=('I', 'DO'), dbl=True), w(bus=('Wa', 0))], None, (3, 'MOV saddr,IMM'), (3, 'MOV sfr,IMM'))
row([w(k=4), w(x=('I', 'DO'), dbl=True), w(bus=('Wa', 0))], None, (4, 'MOVW saddr,IMM'), (4, 'MOVW sfr,IMM'),
    (4, 'MOVW SP,IMM'))
# MOV STBC,#byte (09 44 /byte byte): the first state of the write is there four times (ALE four states wide, q23 60,
# 61). The fields have one job for the four words (the immediate to the write data); what the other three do is not
# known. The comparison of the third byte with the complement of the fourth is not in the fields (STBCCHK below)
row([w(k=4), w(x=('I', 'DO'), dbl=True), w(dbl=True), w(dbl=True), w(dbl=True), w(bus=('Wa', 0))], None,
    (4, 'MOV sfr,IMM'))
row([w(k=3), w(x=('I', 'TB'), dbl=True), w(bus=('Ra', 0)), w(x=('D', 'TA'), alu=OPB, bus='Rd'),
     w(x=('L', 'DO'), bus=('Wa', 0))], None, (3, 'ALU saddr,IMM'))
row([w(k=3), w(x=('I', 'TB'), dbl=True), w(bus=('Ra', 0)), w(x=('D', 'TA'), alu=OPB, bus='Rd')], None,
    (3, 'CMP saddr,IMM'))                               # (q18: no word behind the read)
row([L1, w(bus=('Ra', 0)), w(x=('D', 'TA'), alu=('inc', 'b', True), bus='Rd'), w(x=('L', 'DO'), bus=('Wa', 0))], None,
    (2, 'INC saddr'))
row([L1, w(bus=('Ra', 0)), w(x=('D', 'TA'), alu=('dec', 'b', True), bus='Rd'), w(x=('L', 'DO'), bus=('Wa', 0))], None,
    (2, 'DEC saddr'))
row([L1, w(x=('R0', 'DO'), bus=('Ra', 1)), w(bus='Rd'), w(x=('D', 'R0'), bus=('Wa', 1))], None, (2, 'XCH R8,saddr'),
    (2, 'XCHW R16,saddr'))
row([w(k=3), w(bus=('Ra', 1)), w(bus='Rd'), w(x=('D', 'DO'), bus=('Wa', 0))], None, (3, 'MOV saddr,saddr'),
    (3, 'MOVW saddr,saddr'))
row([w(k=3), w(bus=('Ra', 1)), w(x=('D', 'TB'), bus='Rd'), w(bus=('Ra', 0)), w(x=('D', 'TA'), alu=OPB, bus='Rd'),
     w(x=('L', 'DO'), bus=('Wa', 0))], None, (3, 'ALU saddr,saddr'))

# ---- bit forms: the Boolean processor ---------------------------------------------------------
# Pages 02 (PSWL / PSWH bits: no bus, C9) and 03 (bits of A and X: the register goes to BP, back from it), no cycle
G = lambda n: [GAP] * n
CYOPS = ('MOV1', 'AND1', 'OR1', 'XOR1')
MODS = ('SET1', 'CLR1', 'NOT1')
row([L1, w(bit='cy')] + G(4), None, *[(2, f'{m} CY,bit(sfr)') for m in CYOPS])
row([L1, w(x=('RT', 'BP'), bit='cy')] + G(4), None, *[(2, f'{m} CY,bit(R8)') for m in CYOPS])
row([L1, w(bit='mod')] + G(7), None, (2, 'MOV1 bit(sfr),CY'))
row([L1, w(bit='mod')] + G(6), None, *[(2, f'{m} bit(sfr)') for m in MODS])
# (the write back into the file: put behind the bit operation; the limits would let it fall into the tail)
row([L1, w(x=('RT', 'BP'), bit='mod'), w(x=('BP', 'RT'))] + G(5), None, (2, 'MOV1 bit(R8),CY'))
row([L1, w(x=('RT', 'BP'), bit='mod'), w(x=('BP', 'RT'))] + G(4), None, *[(2, f'{m} bit(R8)') for m in MODS])
# Page 08 (three bytes: the bit field in the second, the address in the third) and the two-byte SET1 / CLR1 saddr.bit
RBIT, WBIT = ('Ra', 'bit'), ('Wa', 'bit')
row([L1, w(k=3), GAP, w(bus=RBIT), w(x=('D', 'BP'), bit='cy', bus='Rd'), GAP], None,
    *[(3, f'{m} CY,bit({x})') for m in CYOPS for x in ('sfr', 'saddr')])
row([L1, w(k=3), GAP, w(bus=RBIT), w(x=('D', 'BP'), bit='mod', bus='Rd'), w(x=('BP', 'DO'), bus=WBIT)], None,
    *[(3, f'{m} bit({x})') for m in MODS for x in ('sfr', 'saddr')])
row([L1, w(k=3), GAP, w(bus=RBIT), w(x=('D', 'BP'), bit='mod', bus='Rd'), GAP, w(x=('BP', 'DO'), bus=WBIT)], None,
    (3, 'MOV1 bit(saddr),CY'), (3, 'MOV1 bit(sfr),CY'))
row([W1, w(k=2), w(bus=RBIT), w(x=('D', 'BP'), bit='mod', bus='Rd'), w(x=('BP', 'DO'), bus=WBIT)], None,
    (2, 'SET1 bit(saddr)'), (2, 'CLR1 bit(saddr)'))

# ---- memory operands whose address does not come from the instruction bytes alone ---------------------------------------
# The address goes to the bus unit's address latch AD: from the internal bus (a register pair read from the file,
# the read data of a pointer) or from the ALU output (block diagram, manual PDF 35: both paths are drawn). The
# rows load AD in the word the chip's lengths leave for it; the minimum lets a cycle start in the state of the load
# (A1 is a hypothesis, not a limit). Words marked gap: the chip takes them, no job is known.
ADDW = ('add', 'w', False)
STEP = {'+': ('inc', 'w', False), '-': ('dec', 'w', False)}


def mode_words(n, mode):
    """the words of an addressing mode up to (not including) the first cycle or B word, as the chip has them"""
    if mode in ('P', '+', '-'):                 # register indirect: the pair goes to AD; [rp+] / [rp-]: and through the
        first = [W1] if n == 1 else [L1]        # ALU back into the file (the address is the old value: manual 10-76)
        if mode == 'P':
            return first + [w(x=('RB', 'AD')), GAP]
        return first + [w(x=('RB', 'AD', 'TA'), alu=STEP[mode]), w(x=('L', 'RB'))]
    if mode in ('X8', 'X16') and n == 2:        # base index [rp + r]: the sum of pair and register (manual 10-80)
        return [L1, w(x=('RB', 'TA')), w(x=('RX', 'TB'), alu=ADDW, ad=True), GAP]
    if mode == 'D' and n == 3:                  # base [rp + byte] (manual 10-78)
        return [w(k=3), w(x=('RB', 'TA')), w(x=('I', 'TB'), alu=ADDW, ad=True), GAP]
    if n == 4:                                  # index word[rp], word[r] (manual 10-79): the bytes are taken in word 2
        return [w(k=4, keep=True), w(x=('RB' if mode == 'D' else 'RX', 'TA'), k=4), w(x=('I', 'TB'), alu=ADDW, ad=True),
                GAP]
    raise ValueError((n, mode))


RA_, RD_, WA_ = ('Ra', 'AD'), 'Rd', ('Wa', 'AD')
for _n, _modes in ((1, 'P+-'), (2, ('P', '+', '-', 'X8', 'X16')), (3, ('D',)), (4, ('D', 'X8'))):
    for _m in _modes:
        _pre = lambda: mode_words(_n, _m)
        row(_pre() + [w(bus=RA_), w(bus=RD_)], ('D', 'R0'), (_n, f'MOV R8,[{_m}]'))
        row(_pre() + [w(x=('R1', 'DO'), dbl=True), w(bus=WA_)], None, (_n, f'MOV [{_m}],R8'))
        if _n == 1:
            continue
        row(_pre() + [w(x=('R0', 'TA'), bus=RA_), w(x=('D', 'TB'), alu=OPB, bus=RD_), GAP], ('L', 'R0'),
            (_n, f'ALU R8,[{_m}]'))
        row(_pre() + [w(x=('R0', 'TA'), bus=RA_), w(x=('D', 'TB'), alu=OPB, bus=RD_), GAP], None, (_n, f'CMP R8,[{_m}]'))
        row(_pre() + [w(x=('R1', 'TB'), dbl=True), w(bus=RA_), w(x=('D', 'TA'), alu=OPB, bus=RD_),
                      w(x=('L', 'DO'), bus=WA_)], None, (_n, f'ALU [{_m}],R8'))
        row(_pre() + [w(x=('R1', 'TB'), dbl=True), w(bus=RA_), w(x=('D', 'TA'), alu=OPB, bus=RD_)], None,
            (_n, f'CMP [{_m}],R8'))
        row(_pre() + [w(x=('R0', 'DO'), bus=RA_), w(bus=RD_), w(x=('D', 'R0'), bus=WA_), GAP], None,
            (_n, f'XCH R8,[{_m}]'))
# [saddrp]: the pointer is read as a word; its read data go to AD in the data state
PTR = [L1, w(bus=('Ra', 'P')), w(x=('D', 'AD'), bus=RD_)]
row(PTR + [w(bus=RA_), w(bus=RD_)], ('D', 'R0'), (2, 'MOV R8,[S]'))
row([L1, w(x=('R1', 'DO'), bus=('Ra', 'P')), w(x=('D', 'AD'), bus=RD_), w(bus=WA_)], None, (2, 'MOV [S],R8'))
row([L1, w(x=('R0', 'DO'), bus=('Ra', 'P')), w(x=('D', 'AD'), bus=RD_), w(bus=RA_), w(bus=RD_),
     w(x=('D', 'R0'), bus=WA_)], None, (2, 'XCH R8,[S]'))
# !addr16 (09 page): the address bytes stay in the queue; the bus unit takes them when the cycle starts
row([w(k=4, keep=True), GAP, GAP, w(bus=('Ra', 1), k=4), w(bus=RD_)], ('D', 'R0'), (4, 'MOV R8,addr16'))
# (the store: two words before the cycle as the load, no doubled state. A -> write data needs one of the two; which
# one no measurement shows: put into the word before the cycle, as in every other store)
row([w(k=4, keep=True), GAP, w(x=('R1', 'DO')), w(bus=('Wa', 0), k=4)], None, (4, 'MOV addr16,R8'))

# ---- branches -------------------------------------------------------------------------------
# The target goes to the prefetch pointer SPC (and to PC). A relative target is PC + jdisp through the ALU: PC -> TA,
# jdisp -> TB, the sum to SPC from the ALU output, then L -> PC. The branch word J is two states: its first is the
# doubled first state of the target fetch (so the target is in SPC before it), its second starts the fetch.
# Which of the words before J carries which job is not measurable; the jobs are put as early as the limits allow
# behind the decision, except where the pins force them in front of it (one word before J: DBNZ, the bit branches).
J1, JF = w(bus='J'), w(bus='Jf')
TA_PC, ADDJ, PC_L = w(x=('PC', 'TA')), w(x=('JD', 'TB'), alu=ADDW, spc=True), w(x=('L', 'PC'))
J1PC = w(x=('L', 'PC'), bus='J')
CC2 = ('BC', 'BNC', 'BZ', 'BNZ', 'BV', 'BNV', 'BN', 'BP', 'BL', 'BNL', 'BE', 'BNE', 'BPE', 'BPO')
CC3 = ('BLT', 'BGE', 'BLE', 'BGT', 'BNH', 'BH')
row([w(k=3), w(x=('TG', 'PC', 'SPC')), J1, JF], None, (3, 'BR TGT'))
row([L1, TA_PC, ADDJ, PC_L, GAP, J1, JF], None, (2, 'BR TGT'))
row([L1, w(x=('R0', 'PC', 'SPC')), GAP, J1, JF], None, (2, 'BR R16'))
row([L1, GAP, GAP, Q('cc'), TA_PC, ADDJ, J1PC, JF, SL], None, *[(2, m + ' TGT') for m in CC2])
row([w(k=3)] + G(4) + [Q('cc'), TA_PC, ADDJ, J1PC, JF, SL], None, *[(3, m + ' TGT') for m in CC3])
DECB = ('dec', 'b', False)
row([L1, w(x=('R0', 'TA'), alu=DECB, z=True), w(x=('L', 'R0')), spec(TA_PC), spec(ADDJ), Q('nz'), PC_L, J1, JF, SL], None,
    (2, 'DBNZ R8,TGT'))
row([w(k=3), w(bus=('Ra', 0)), w(x=('D', 'TA'), alu=DECB, bus='Rd', z=True), w(x=('L', 'DO'), bus=('Wa', 0)), spec(TA_PC),
     spec(ADDJ), Q('nz'), PC_L, J1, JF, SL], None, (3, 'DBNZ saddr,TGT'))
# Bit branches. The bit is tested in word 2 (pages 02 / 03: the bit field is in the second byte; decode per byte
#, before that the test stood behind the last byte latch) or in the data state of the read (page 08). BTCLR / BFSET: the bit is changed only when the branch is taken (manual: "if ... then clear").
row([L1, w(x=('RT', 'BP'), bit='test'), w(k=3), GAP, spec(TA_PC), spec(ADDJ), GAP, Q('T'), PC_L, J1, JF, SL], None,
    (3, 'BF bit(R8),TGT'), (3, 'BT bit(R8),TGT'))
row([L1, w(bit='test'), w(k=3), GAP, spec(TA_PC), spec(ADDJ), GAP, Q('T'), PC_L, J1, JF, SL], None,
    (3, 'BF bit(sfr),TGT'), (3, 'BT bit(sfr),TGT'))
row([W1, w(k=4), spec(TA_PC), w(bus=RBIT), w(x=('D', 'BP'), bit='test', bus='Rd'), spec(ADDJ), GAP,
     Q('T'), PC_L, J1, JF, SL], None,
    *[(4, f'{m} bit({x}),TGT') for m in ('BF', 'BT') for x in ('saddr', 'sfr')])
row([W1, w(k=3), w(bus=RBIT), w(x=('D', 'BP'), bit='test', bus='Rd'), spec(TA_PC), spec(ADDJ),
     Q('T'), PC_L, J1, JF, SL], None,
    (3, 'BT bit(saddr),TGT'))
row([L1, w(x=('RT', 'BP'), bit='test'), w(k=3), GAP, spec(TA_PC), spec(ADDJ), GAP, Q('T'), w(x=('L', 'PC'), bit='mod'),
     w(x=('BP', 'RT')), J1, JF, SL], None, (3, 'BFSET bit(R8),TGT'), (3, 'BTCLR bit(R8),TGT'))
row([L1, w(bit='test'), w(k=3), GAP, spec(TA_PC), spec(ADDJ), GAP, Q('T'), w(bit='mod'), PC_L, J1, JF, GAP, SL], None,
    (3, 'BFSET bit(sfr),TGT'), (3, 'BTCLR bit(sfr),TGT'))
# (page 08: the bit is changed in the word before the decision, in BP only; the write is the first word of "taken")
row([W1, w(k=4), spec(TA_PC), w(bus=RBIT), w(x=('D', 'BP'), bit='test', bus='Rd'),
     spec(w(x=('JD', 'TB'), alu=ADDW, spc=True, bit='mod')),
     Q('T'), w(x=('BP', 'DO'), bus=WBIT), PC_L, GAP, GAP, J1, JF, SL, GAP], None,
    (4, 'BFSET bit(saddr),TGT'), (4, 'BTCLR bit(saddr),TGT'), (4, 'BFSET bit(sfr),TGT'), (4, 'BTCLR bit(sfr),TGT'))
# BR [rp] / CALL [rp]: the pair's value goes to SPC only; the target word comes through the queue
TW, QPC = w(k='T'), w(x=('QT', 'PC', 'SPC'))
row([L1, w(x=('RB', 'SPC')), GAP, w(bus='j'), TW, QPC, J1, JF], None, (2, 'BR [P]'))
# Calls and RET. The return address goes to the write data latch (a word) before PC takes the target; the pushes
# follow the branch word. The word between the two writes is not measurable; the fields do not require it.
WD = w()                            # the data state of a write to internal RAM: the next cycle cannot start in it
PUSH2 = [w(x=('SP', 'AD'), bus=('Wa', 'AD', 'H'), sp='dec'), WD, w(x=('SP', 'AD'), bus=('Wa', 'AD', 'L'))]
row([w(k=3), w(x=('PC', 'DO'), sp='dec'), w(x=('TG', 'PC', 'SPC')), J1, JF] + PUSH2, None, (3, 'CALL TGT'))
row([L1, w(x=('PC', 'DO'), sp='dec'), w(x=('TG', 'PC', 'SPC')), J1, JF] + PUSH2, None, (2, 'CALLF TGT'))
row([L1, w(x=('PC', 'DO'), sp='dec'), w(x=('R0', 'PC', 'SPC')), GAP, J1, JF] + PUSH2, None, (2, 'CALL R16'))
row([L1, w(x=('PC', 'DO'), sp='dec'), w(x=('RB', 'SPC')), w(bus='j'), TW, QPC, J1, JF] + PUSH2, None, (2, 'CALL [P]'))
row([W1, w(x=('SP', 'AD'), bus=RA_, sp='inc'), w(x=('D', 'PCL'), bus=RD_), w(x=('SP', 'AD'), bus=RA_, sp='inc'),
     w(x=('D', 'PCH'), bus=RD_), w(x=('PC', 'SPC')), J1, JF], None, (1, 'RET '))

# ---- entries, returns, context switches ------------------------------------------
# One micro-routine for BRK and the vectored entry: the PSW to the write data and SP counted down; the vector word
# read from the mask ROM (a cycle of 3 states; from here on no prefetch) and parked in TA / L, because PC has to go to
# the write data first and that latch holds the PSW until the second push has put it on the pins; the two PSW
# pushes; one word in which the low push's data are still on the bus; PC to the write data; the vector to PC and SPC
# and IE <- 0; the branch word; the two PC pushes behind the target's fetch, as in every call.
# The entry differs in word 2 only: it has the bus for that state without ALE (ack: the interrupt controller gives
# the vector number over the peripheral bus). BRK needs none: its vector is fixed.
def _entry(w2):
    return [W1, w2, w(bus=('Ra', 'VEC'), stop=True), w(x=('D', 'TA'), alu=PAW, bus='Rd'), GAP,
            w(x=('SP', 'AD'), bus=('Wa', 'AD', 'H'), sp='dec'), WD, w(x=('SP', 'AD'), bus=('Wa', 'AD', 'L')),
            GAP, w(x=('PC', 'DO'), sp='dec'), w(x=('L', 'PC', 'SPC'), bit='ie0'), J1, JF] + PUSH2


row(_entry(w(x=('PSW', 'DO'), sp='dec')), None, (1, 'BRK '))
row(_entry(w(x=('PSW', 'DO'), sp='dec', ack='int')), None, (0, 'INT'))
# CALLT: the table word comes through the queue, as the target word of CALL [rp]; the table's address needs no
# transfer (one word in front of j: C6 leaves none), the bus unit forms it from the opcode
row([W1, w(x=('PC', 'DO'), sp='dec', bus='jt'), TW, QPC, J1, JF] + PUSH2, None, (1, 'CALLT [S]'))
# The entry with TPF = 1: acknowledge, the branch to the table, the PSW pushes between the table's fetches, then as CALLT
row([W1, w(x=('PSW', 'DO'), sp='dec', ack='int'), w(bus='jt'), GAP, w(x=('SP', 'AD'), bus=('Wa', 'AD', 'H'), sp='dec'), WD,
     w(x=('SP', 'AD'), bus=('Wa', 'AD', 'L')), w(k='T', x=('PC', 'DO'), sp='dec'), w(x=('QT', 'PC', 'SPC'), bit='ie0'),
     J1, JF] + PUSH2, None, (0, 'INT TPF'))
# RETI: the two pops of RET, PC to SPC, the two pops of POP PSW, the state with the bus for the interrupt controller
# (the ISPR bit and EOS), the branch word; four words behind it without a known job
row([W1, w(x=('SP', 'AD'), bus=RA_, sp='inc'), w(x=('D', 'PCL'), bus=RD_), w(x=('SP', 'AD'), bus=RA_, sp='inc'),
     w(x=('D', 'PCH'), bus=RD_), w(x=('PC', 'SPC')), w(x=('SP', 'AD'), bus=RA_, sp='inc'), w(x=('D', 'PSWL'), bus=RD_),
     w(x=('SP', 'AD'), bus=RA_, sp='inc'), w(x=('D', 'PSWH'), bus=RD_), w(ack='ret', rst=True), J1, JF] + G(4), None, (1, 'RETI '))
# BRKCS: nothing on the bus but the branch. The old PSW through the ALU (TB, L) into R7:R6 of the new bank; the bank
# number into the PSW and into the bank latch (the order SEL RBn has, which clears RSS too) and IE <- 0; R5:R4 of
# the new bank to SPC and through the ALU, the old PC into its place, the target to PC. Three words without a job.
row([L1, w(x=('PSW', 'TB'), alu=PBW), w(x=('I', 'BANKL'), bit='ie0'), w(x=('L', 'R76')), w(x=('R54', 'TA', 'SPC'), alu=PAW),
     w(x=('PC', 'R54')), w(x=('L', 'PC'))] + G(3) + [J1, JF], None, (2, 'BRKCS RB'))
CS_GAPS = int(os.environ.get('CS_GAPS', '2'))   # (3 = BRKCS's routine unchanged: the prediction of q31)
# The context-switch entry (CSE = 1; PREDICTED before any capture, set q31): the entry's first word and
# its state with the bus held (the acknowledge gives the level), then BRKCS's routine unchanged, with the level in
# place of the instruction's bank number. 13 states; the manual has 12 (Table 5-1) and 11 (page 5-25)
row([W1, w(x=('PSW', 'TB'), alu=PBW, ack='int'), w(x=('LVL', 'BANKL'), bit='ie0', ack='bus'), w(x=('L', 'R76')),
     w(x=('R54', 'TA', 'SPC'), alu=PAW), w(x=('PC', 'R54')), w(x=('L', 'PC'))] + G(CS_GAPS) + [J1, JF], None, (0, 'INT CS'))
# RETCS: R5:R4 to PC and SPC, the immediate into R5:R4, the branch word, R7:R6 to the PSW; the fourth word behind the
# branch has the bus for the interrupt controller (the pins: q39, the fetch grid slips by one state there, the
# address pins move without ALE)
row([L1, w(k=3, x=('R54', 'PC', 'SPC')), w(x=('TGM', 'R54')), J1, JF, w(x=('R76', 'PSW')), GAP, GAP, w(ack='ret', rst=True)], None,
    (3, 'RETCS addr16'))
# Standby: the word the clock stands in (PC to the prefetch pointer: its transfer is made
# before the clock stands, the address is on the pins from then on; `stby` marks it: not a row's first word in the
# sense of C6), and the branch word behind the release
row([w(x=('PC', 'SPC'), stby=True), J1, JF], None, (0, 'STBY'))

# ---- macro service ---------------------------------------------------------
# One micro-routine per mode (the controller hands the mode to the sequencer with the request). The channel is in
# the register file (D: manual 5-21, "in the internal RAM area"): one access per state (C1). SFRP:MSC is one word of
# the file: MSC to TA and through the ALU (count - 1, its zero output held in ZL), SFRP to the bus unit as the low
# byte of an sfr address; the count written back; MSP read for the pass that counts it up (in the first state of
# the first cycle) and, SFR -> memory, again in the state the memory cycle starts (AD). The SFR side is ONE cycle, a byte or a word; the memory side one cycle per byte.
# Behind the cycles: MSP written back (not when it is kept), the bit operation on the source's control register
# (flag, or ISM at count 0), two words without a job.
INCW_ = ('inc', 'w', False)
MS_KEPT = os.environ.get('MS_KEPT', 'late')     # a hypothesis switch for the rows that keep MSP
# the head is the entry's: a first word without a transfer (C6), then the state with the bus held (ack)
MSHEAD = [W1, w(ack='ms'), w(x=('RMC', 'TA', 'AS'), alu=DECB, z=True), w(x=('L', 'RMCL'))]
MSP_TA = dict(x=('RMP', 'TA'), alu=INCW_)       # MSP through the ALU, in the first state of the first cycle
# The word between the two memory cycles of a 16-bit transfer is the second cycle's first state, doubled (R:
# ALE is two states wide in front of the second cycle in q31 40, 42, 48, 50 and q35 13, and in q35 13 the word waits
# for a fetch that runs between the two writes: W08@233, the fetch, W09@242, not 241). Until then: a word without a job
MS2 = w(dbl=True)


def _ms(bits, out, inc):
    w16 = bits == 16
    if out:                                         # SFR -> memory
        cyc = [w(bus=('Ra', 'AS'), **MSP_TA), w(x=('D', 'DO'), bus='Rd'),
               w(x=('RMP', 'AD'), bus=('Wa', 'AD', 'L') if w16 else WA_), WD]
        if w16:                                     # (the second memory cycle has its first state doubled: MS2)
            cyc += [w(x=('L', 'TA', 'AD'), alu=INCW_), MS2, w(bus=('Wa', 'AD', 'H')), WD]
    else:                                           # memory -> SFR
        cyc = [w(x=('RMP', 'AD', 'TA'), alu=INCW_, bus=RA_), w(x=('D', 'DOL' if w16 else 'DO'), bus=RD_)]
        if w16:
            cyc += [w(x=('L', 'TA', 'AD'), alu=INCW_), MS2, w(bus=RA_), w(x=('D', 'DOH'), bus=RD_)]
        cyc += [GAP, w(bus=('Wa', 'AS')), WD]
    if MS_KEPT == 'short':                          # (as predicted for q31: the write-back's word is not there)
        return MSHEAD + cyc + ([w(x=('L', 'RMP'))] if inc else []) + [w(bit='msend'), GAP, GAP]
    return MSHEAD + cyc + [w(x=('L', 'RMP')) if inc else GAP, w(bit='msend'), GAP] + ([GAP] if inc else [])


for _b in (8, 16):
    for _o in (True, False):
        for _i in (True, False):
            row(_ms(_b, _o, _i), None, (0, f'MS {_b} {"out" if _o else "in"} {"inc" if _i else "kept"}'))

# ---- stack ---------------------------------------------------------------------------------------
# PUSH PSW / POP PSW: the PSW is a register on the ring (D: block diagram). SP counts by itself (SPn).
row([W1, w(x=('PSW', 'DO'), sp='dec'), w(x=('SP', 'AD'), bus=('Wa', 'AD', 'H'), sp='dec'), WD,
     w(x=('SP', 'AD'), bus=('Wa', 'AD', 'L'))], None, (1, 'PUSH LIST'))
row([W1, w(x=('SP', 'AD'), bus=RA_, sp='inc'), w(x=('D', 'PSWL'), bus=RD_), w(x=('SP', 'AD'), bus=RA_, sp='inc'),
     w(x=('D', 'PSWH'), bus=RD_), GAP], None, (1, 'POP LIST'))
row([L1, w(sp='inc')] + G(3), None, (2, 'INCW SP'))
row([L1, w(sp='dec')] + G(3), None, (2, 'DECW SP'))
# The lists. The list byte goes to TB; per list bit: a pass that tests "empty" (the way out), a shift pass that moves
# the bit out (PUSH from bit 7: to the left; POP from bit 0: to the right), the rest back to TB; the list counter N
# names the pair in the file. Where in the four words of a bit the passes sit is not measurable. 'RNP': pair N, in
# PUSHU / POPU for N = 5 the PSW (POPU: the file's pair 5 takes the word too, and UP is written at the end).
PBB, SLB, SRB, DECWA, INCWA = ('pb', 'b', False), ('sl', 'b', False), ('sr', 'b', False), ('dec', 'w', False), \
    ('inc', 'w', False)
row([W1, GAP, w(k=2), w(x=('I', 'TB'), n=7),
     LOOP([w(alu=PBB, z=True), EXIT('z'), w(alu=SLB),
           IF('lb', [w(x=('L', 'TB')), w(x=('RNP', 'DO'), sp='dec'),
                     w(x=('SP', 'AD'), bus=('Wa', 'AD', 'H'), sp='dec'), WD, GAP,
                     w(x=('SP', 'AD'), bus=('Wa', 'AD', 'L'), n='dec')],
              [w(x=('L', 'TB'), n='dec'), GAP])])] + G(4), None, (2, 'PUSH LIST'))
row([W1, GAP, w(k=2), w(x=('I', 'TB'), n=0),
     LOOP([w(alu=PBB, z=True), EXIT('z'), w(alu=SRB),
           IF('lb', [w(x=('L', 'TB')), w(x=('SP', 'AD'), bus=RA_, sp='inc'), w(bus=RD_), w(x=('D', 'RNPL')),
                     w(x=('SP', 'AD'), bus=RA_, sp='inc'), w(bus=RD_), w(x=('D', 'RNPH'), n='inc')],
              [w(x=('L', 'TB'), n='inc'), GAP])])] + G(4), None, (2, 'POP LIST'))
# PUSHU / POPU: the pointer is UP, a pair in the file: read once in front (the word these rows have more than PUSH /
# POP), counted through the ALU (TA), written back once in the tail. The pointer's passes use L, so the rest of the
# list goes back to TB before them.
row([W1, GAP, w(x=('RU', 'TA')), w(k=2), w(x=('I', 'TB'), n=7),
     LOOP([w(alu=PBB, z=True), EXIT('z'), w(alu=SLB),
           IF('lb', [w(x=('L', 'TB'), alu=DECWA), w(x=('RNP', 'DO')),
                     w(x=('L', 'AD', 'TA'), bus=('Wa', 'AD', 'H'), alu=DECWA), WD, GAP,
                     w(x=('L', 'AD', 'TA'), bus=('Wa', 'AD', 'L'), n='dec')],
              [w(x=('L', 'TB'), n='dec'), GAP])]), w(alu=PAW)] + G(3), ('L', 'RU'), (2, 'PUSHU LIST'))
row([W1, GAP, w(x=('RU', 'TA', 'AD')), w(k=2), w(x=('I', 'TB'), n=0),
     LOOP([w(alu=PBB, z=True), EXIT('z'), w(alu=SRB),
           IF('lb', [w(x=('L', 'TB'), alu=INCWA), w(bus=RA_), w(x=('L', 'AD', 'TA'), bus=RD_, alu=INCWA),
                     w(x=('D', 'RNPL')), w(bus=RA_), w(x=('L', 'AD', 'TA'), bus=RD_), w(x=('D', 'RNPH'), n='inc')],
              [w(x=('L', 'TB'), n='inc'), GAP])]), w(alu=PAW)] + G(3), ('L', 'RU'), (2, 'POPU LIST'))

# ---- strings -----------------------------------------------------------------------------------
# Per element: the pointers DE (RB) and HL (RS) go from the file to the address latch and through the ALU back into
# the file (as [rp+] / [rp-]), C (RC) through the ALU back into the file; the way out is the zero output of C's
# pass. Every access to the file is a state of its own (C1), and none falls into the data state of a cycle (C7:
# the element may be in internal RAM). Which word carries which job is not measurable, except where noted.
STPW, DECB_, PAB, CMPB = ('stp', 'w', False), ('dec', 'b', False), ('pa', 'b', False), ('cmp', 'b', True)
# XIT (D: manual 253, "until rewriting the program counter"; R: q27 21, 22, MOVBK): a string that finds a request
# pending behind an element (pointers and count are in the file by then) ends with a branch to its own address in
# place of the two words to the next element; the entry follows at that boundary, and the RETI starts the string
# again. No state of its own. Measured for MOVBK; MOVM has the same words and is written the same (A); XCHM,
# XCHBK has no way out here (not measured); the compare strings have MOVM's (two captures of a set
# that also runs the measured chip's mask-ROM code: not part of this repository). Where the string's own address
# comes from is not known (all four words in front of the branch have a job): fitted, 2 captures.
XIT = dict(w(), mark='xit')
PM, BK = ('[+],R8', '[-],R8'), ('[+],[+]', '[-],[-]')
# MOVM: A to the write data once
row([L1, w(x=('RA', 'DO')), GAP, GAP,
     LOOP([w(x=('RB', 'AD', 'TA'), bus=WA_, alu=STPW), WD, w(x=('L', 'RB')), w(x=('RC', 'TA'), alu=DECB_, z=True), EXIT('z'),
           w(x=('L', 'RC')), XIT, GAP, GAP])], ('L', 'RC'), *[(2, 'MOVM ' + o) for o in PM])
# MOVBK: the byte read goes to the write data in the read's data state
row([L1, GAP, GAP, GAP,
     LOOP([w(x=('RS', 'AD', 'TA'), bus=RA_, alu=STPW), w(x=('D', 'DO'), bus=RD_), w(x=('L', 'RS')),
           w(x=('RB', 'AD', 'TA'), bus=WA_, alu=STPW), WD, w(x=('L', 'RB')), w(x=('RC', 'TA'), alu=DECB_, z=True), EXIT('z'),
           w(x=('L', 'RC')), XIT, GAP, GAP])], ('L', 'RC'), *[(2, 'MOVBK ' + o) for o in BK])
# XCHM: A to the write data before the read (the write follows the read at once), the byte read to A in the write's
# first state
row([L1, w(x=('RA', 'DO')), GAP, GAP,
     LOOP([w(x=('RB', 'AD', 'TA'), bus=RA_, alu=STPW), w(bus=RD_), w(x=('D', 'RA'), bus=WA_), WD, w(x=('L', 'RB')),
           w(x=('RC', 'TA'), alu=DECB_, z=True), GAP, EXIT('z'),
           w(x=('L', 'RC')), w(x=('RA', 'DO')), GAP])], ('L', 'RC'), *[(2, 'XCHM ' + o) for o in PM])
# XCHBK: the byte of the second read stays in the bus unit's read data latch until the first write has taken the
# write data; HL is read again for the second write and stepped then
row([L1, GAP, GAP, GAP,
     LOOP([w(x=('RS', 'AD'), bus=RA_), w(x=('D', 'DO'), bus=RD_), GAP,
           w(x=('RB', 'AD', 'TA'), bus=RA_, alu=STPW), w(bus=RD_), w(x=('L', 'RB'), bus=WA_), w(x=('D', 'DO')),
           w(x=('RS', 'AD', 'TA'), alu=STPW), w(x=('L', 'RS'), bus=WA_), WD, w(x=('RC', 'TA'), alu=DECB_, z=True), GAP,
           EXIT('z'), w(x=('L', 'RC')), GAP, GAP])], ('L', 'RC'), *[(2, 'XCHBK ' + o) for o in BK])
# Compare strings: they end one word behind the read on their condition, with DE, HL and C written. Under C1 / C6 /
# C7 that leaves no state for C behind the compare: C is counted before the element (in front of the loop for
# the first, in the three words behind the count test for the next), and the count test reads it again.
# The way out for a request (XIT) stands where C and the pointers describe the elements done: in MOVM / MOVBK behind
# the element's count written back, here in front of the next element's count written back (C is counted ahead).
# the two captures of m3's XIT note (CMPME left by a timer request during the string); the other three places of CNT_AHEAD fail both
CNT_AHEAD = [w(alu=DECB_), XIT, w(x=('L', 'RC')), GAP]      # (TA holds C from the count test)
CMP_END = [w(x=('L', 'RB'), alu=CMPB), EXIT('end'), w(x=('RC', 'TA'), alu=PAB, z=True), EXIT('z')] + CNT_AHEAD
row([L1, w(x=('RC', 'TA'), alu=DECB_), w(x=('L', 'RC')), w(x=('RA', 'TB')),
     LOOP([w(x=('RB', 'AD', 'TA'), bus=RA_, alu=STPW), w(x=('D', 'TA'), bus=RD_)] + CMP_END)], None,
    *[(2, f'CMPM{c} {o}') for c in ('E', 'NE', 'C', 'NC') for o in PM])
row([L1, w(x=('RC', 'TA'), alu=DECB_), w(x=('L', 'RC')), GAP,
     LOOP([w(x=('RS', 'AD', 'TA'), bus=RA_, alu=STPW), w(x=('D', 'TB'), bus=RD_), w(x=('L', 'RS')),
           w(x=('RB', 'AD', 'TA'), bus=RA_, alu=STPW), w(x=('D', 'TA'), bus=RD_)] + CMP_END)], None,
    *[(2, f'CMPBK{c} {o}') for c in ('E', 'NE', 'C', 'NC') for o in BK])

# ---- 09 82 / 09 83 on the plain uPD78312 (from four captures; not measured again) -----------
# Read from four captures (q22 11, 12, 26, 27), not from a mechanism: 09 82 has the load's words up to its read, but
# the read is an external cycle (with /RD) at the next instruction's address; the byte read is written to xxBBH
# (external, with /WR) nine states later, and C is counted down (the function tests): one turn of a block transfer
# with whatever its address latches hold. Not MOVBK's turn: its write is three words behind the read, here nine.
# 09 83: the load's words, then a cycle at FF00H + the fourth byte (an SFR: no data on the pins). As a read of that SFR
# it would hold the bus 10 states (unit_cycle); the chip has the next fetch 3 states behind it: a write, of a byte
# the captures cannot show ('U')
row([w(k=4, keep=True), GAP, GAP, w(bus=('Ra', 'NEXTX'), k=4), w(x=('D', 'DO'), bus=RD_), w(x=('RC', 'TA'), alu=DECB_),
     GAP, GAP, GAP, GAP, w(bus=('Wa', 'BBX')), GAP, GAP, GAP, GAP], ('L', 'RC'), (4, 'DECC '))
row([w(k=4, keep=True), GAP, GAP, GAP, GAP, GAP, w(x=('U', 'DO')), w(bus=('Wa', 'SFR4'), k=4)], None, (4, 'NOP4 '))

# ---- ROR4 / ROL4 and the word and compare forms with memory operands -----------
# ROR4 / ROL4 [rp]: the [rp] mode's words (the pair to AD, one word without a job, A to TA in it), the read, a pass
# for the memory's new byte (to the write data in the write's first state), a pass for A's new value, A in the tail.
# Two passes: one pass could give both bytes, but L's high byte alone into A is no transfer of the file (C1)
D4M, D4A = ('d4m', 'b', False), ('d4a', 'b', False)
row([L1, w(x=('RB', 'AD')), w(x=('RA', 'TA')), w(bus=RA_), w(x=('D', 'TB'), alu=D4M, bus=RD_),
     w(x=('L', 'DO'), alu=D4A, bus=WA_), GAP], ('L', 'RA'), (2, 'ROR4 [P]'), (2, 'ROL4 [P]'))
# The word forms: the byte forms' words with a word cycle and a 16-bit pass. The extra word of ADDW / SUBW / CMPW
# with AX as first operand is there with saddrp too (as with #word and rp)
row([L1, w(x=('R0', 'TA'), bus=('Ra', 1)), w(x=('D', 'TB'), alu=OPW, bus='Rd'), GAP], ('L', 'R0'), (2, 'ALUW R16,saddr'))
row([L1, w(x=('R0', 'TA'), bus=('Ra', 1)), w(x=('D', 'TB'), alu=OPW, bus='Rd'), GAP], None, (2, 'CMPW R16,saddr'))
row([w(k=4), w(x=('I', 'TB'), dbl=True), w(bus=('Ra', 0)), w(x=('D', 'TA'), alu=OPW, bus='Rd'),
     w(x=('L', 'DO'), bus=('Wa', 0))], None, (4, 'ALUW saddr,IMM'))
row([w(k=4), w(x=('I', 'TB'), dbl=True), w(bus=('Ra', 0)), w(x=('D', 'TA'), alu=OPW, bus='Rd')], None,
    (4, 'CMPW saddr,IMM'))
row([w(k=3), w(bus=('Ra', 1)), w(x=('D', 'TB'), bus='Rd'), w(bus=('Ra', 0)), w(x=('D', 'TA'), alu=OPW, bus='Rd'),
     w(x=('L', 'DO'), bus=('Wa', 0))], None, (3, 'ALUW saddr,saddr'))
for _a in (OPB, OPW):
    row([w(k=3), w(bus=('Ra', 1)), w(x=('D', 'TB'), bus='Rd'), w(bus=('Ra', 0)), w(x=('D', 'TA'), alu=_a, bus='Rd')],
        None, (3, 'CMP saddr,saddr' if _a == OPB else 'CMPW saddr,saddr'))
# INCW / DECW saddrp: INC saddr's jobs; two words in front of the read that INC saddr has not (three bytes: 07 page?)
for _m in ('INCW', 'DECW'):
    row([w(k=3), GAP, GAP, w(bus=('Ra', 0)), w(x=('D', 'TA'), alu=STEP['+' if _m == 'INCW' else '-'], bus='Rd'),
         w(x=('L', 'DO'), bus=('Wa', 0))], None, (3, f'{_m} saddr'))
# XCH / XCHW saddr,saddr: both reads, then the writes in the other order (q23). The first byte read waits in DO,
# the second in the bus unit's read data latch (as in XCHBK) until the first write has taken DO
row([w(k=3), w(bus=('Ra', 1)), w(x=('D', 'DO'), bus='Rd'), w(bus=('Ra', 0)), w(bus='Rd'), w(bus=('Wa', 0)), WD,
     w(x=('D', 'DO'), bus=('Wa', 1))], None, (3, 'XCH saddr,saddr'), (3, 'XCHW saddr,saddr'))

# ---- MULU, MULUW, DIVUW, DIVUX with the multiply / divide step unit MD (UNDECIDED) ---------
# MD (the user's decision: the cheapest part that meets the chip's counts; basis R from the four rows, A
# for its form; the documented ALU cannot do it: two passes a step at least): a 16-bit shift register Q on the bus,
# and one step per state: multiply = TB + (Q0 ? TA : 0) shifted right with its carry, the bit out into Q's top;
# divide (restoring, as the stored division-by-0 tests and the 78K/0 manual require) = (TB << 1 | Q15) - TA kept
# when there is no borrow, the quotient bit into Q from below. The step's result goes to TB and L. TB is cleared
# when the unit starts (clr). The steps are written out; a 4-bit step counter is the same on the pins. Which word
# carries which job is not measurable: the jobs early, the words without a job behind them. DIVUX runs the 16-step
# division twice (AX, then DE through Q, the remainder carried in TB): 48 = 2 x (16 + 8), DIVUW 16 + 9.
MSB, MSW, DSB, DSW = ('ms', 'b', False), ('ms', 'w', False), ('ds', 'b', False), ('ds', 'w', False)
row([L1, w(x=('R0', 'Q')), w(x=('RA', 'TA')), w(alu=MSB, clr=True)] + [w(alu=MSB)] * 7 + [w(x=('Q', 'RXR'))] + G(5),
    ('L', 'RA'), (2, 'MULU R8'))
row([L1, w(x=('R0', 'Q')), w(x=('RAX', 'TA')), w(alu=MSW, clr=True)] + [w(alu=MSW)] * 15 + [w(x=('Q', 'R0'))] + G(6),
    ('L', 'RAX'), (2, 'MULUW R16'))
row([L1, w(x=('R0', 'TA')), w(x=('RAX', 'Q')), w(alu=DSB, clr=True)] + [w(alu=DSB)] * 15 + [w(x=('Q', 'RAX'))] + G(5),
    ('L', 'R0'), (2, 'DIVUW R8'))
row([L1, w(x=('R0', 'TA')), w(x=('RAX', 'Q')), w(alu=DSW, clr=True)] + [w(alu=DSW)] * 15 + [w(x=('Q', 'RAX'))] + G(5) +
    [w(x=('RDE', 'Q'))] + [w(alu=DSW)] * 16 + [w(x=('Q', 'RDE'))] + G(5), ('L', 'R0'), (2, 'DIVUX R16'))

# ---- shifts and rotates -----------------------------------------------------------
# The block diagram has no shifter: the shift is an ALU pass on TB ('sh', the instruction's kind by its opcode; the
# list rows' sl / sr are the same pass without flags). The count is the 3-bit field of the second byte; it goes
# through the ALU in TA as C does in the strings and the count of DBNZ (not the list counter N: N names a pair of the
# file and is preset, the count is loaded from the instruction; a count through the ALU fits the chip's three words
# per place). The value stays in TB between the passes; the count is tested before the first place (n = 0: nothing
# is done, the flags stay). Which word carries which job is not measurable (only 4 + 3n in all).
for _p, _sig in (('b', 'SHIFT R8,IMM'), ('w', 'SHIFT R16,IMM')):
    row([L1, w(x=('R0', 'TB')), w(x=('I', 'TA'), alu=PAB, z=True),
         LOOP([EXIT('z'), w(alu=('sh', _p, True)), w(x=('L', 'TB'), alu=DECB_, z=True), w(x=('L', 'TA'))]),
         w(alu=('pb', _p, False))], ('L', 'R0'), (2, _sig))

# Hypothesis H3: the 16-bit immediate of !addr16 is sent over the internal bus to the address
# path in word 2, like a register pair. Not field rows of the machine: used by `m3.py rows --hand N` for the count.
HYP[(4, 'MOV R8,addr16')] = ([w(k=4, keep=True), w(x=('I', 'AD')), w(), w(bus=RA_, k=4), w(bus=RD_)], ('D', 'R0'))
HYP[(4, 'MOV addr16,R8')] = ([w(k=4, keep=True), w(x=('I', 'AD')), w(x=('R1', 'DO')), w(bus=WA_, k=4)], None)

TOKENS = {}
# Hypothesis "SP through the ALU" for the lists (`m3.py rows --spalu`): the list rows as PUSHU /
# POPU have them, with SP in the place of UP: read in word 2, counted through the ALU, written back behind the loop
# (SP is not in the file: no tail). Not field rows of the machine.
HYP_SP = {
    (2, 'PUSH LIST'): ([W1, w(x=('SP', 'TA')), w(k=2), w(x=('I', 'TB'), n=7),
                        LOOP([w(alu=PBB, z=True), EXIT('z'), w(alu=SLB),
                              IF('lb', [w(x=('L', 'TB'), alu=DECWA), w(x=('RNP', 'DO')),
                                        w(x=('L', 'AD', 'TA'), bus=('Wa', 'AD', 'H'), alu=DECWA), WD, GAP,
                                        w(x=('L', 'AD', 'TA'), bus=('Wa', 'AD', 'L'), n='dec')],
                                 [w(x=('L', 'TB'), n='dec'), GAP])]), w(alu=PAW), w(x=('L', 'SP'))] + G(2), None),
    (2, 'POP LIST'): ([W1, w(x=('SP', 'TA', 'AD')), w(k=2), w(x=('I', 'TB'), n=0),
                       LOOP([w(alu=PBB, z=True), EXIT('z'), w(alu=SRB),
                             IF('lb', [w(x=('L', 'TB'), alu=INCWA), w(bus=RA_),
                                       w(x=('L', 'AD', 'TA'), bus=RD_, alu=INCWA), w(x=('D', 'RNPL')), w(bus=RA_),
                                       w(x=('L', 'AD', 'TA'), bus=RD_), w(x=('D', 'RNPH'), n='inc')],
                                [w(x=('L', 'TB'), n='inc'), GAP])]), w(alu=PAW), w(x=('L', 'SP'))] + G(2), None),
    (2, 'INCW SP'): ([L1, w(x=('SP', 'TA'), alu=INCWA), w(x=('L', 'SP'))] + G(2), None),
    (2, 'DECW SP'): ([L1, w(x=('SP', 'TA'), alu=DECWA), w(x=('L', 'SP'))] + G(2), None),
    (1, 'POP LIST'): ([W1, w(x=('SP', 'AD', 'TA'), bus=RA_, alu=INCWA), w(x=('D', 'PSWL'), bus=RD_),
                       w(x=('L', 'AD', 'TA'), bus=RA_, alu=INCWA), w(x=('D', 'PSWH'), bus=RD_), w(x=('L', 'SP'))], None),
}
SPALU = False

for _key, (_words, _tail) in FIELDS.items():
    TOKENS[_key] = tokens(_words)
    assert _key in m1.ROWS and TOKENS[_key] == m1.ROWS[_key][0], (_key, ' '.join(tokens(_words)), m1.ROWS.get(_key))
    assert not _tail or not any(wd['mark'] in ('?', '/') for wd in _words), _key


# ---- the interpreter --------------------------------------------------------------------------------------------------
# What an opcode decides beyond its row is a decode output: a generated table per decode class, the
# opcode bits it reads and its value per bit pattern (m3.decfields, from the decoder reference at table construction;
# the micro-ROM file holds it). The run reads the latched opcode bits only. The meanings below are used at the table's
# construction (from the decoder's mnemonics) and, as values, by the datapath.
WORDS = ('MOVW', 'XCHW', 'ADDW', 'SUBW', 'CMPW', 'INCW', 'DECW')
OPS = {'ADD': 'add', 'ADDW': 'add', 'ADDC': 'adc', 'SUB': 'sub', 'SUBW': 'sub', 'CMP': 'sub', 'CMPW': 'sub',
       'SUBC': 'sbc', 'AND': 'and', 'OR': 'or', 'XOR': 'xor'}
CC = {'BC': 'c', 'BL': 'c', 'BNC': 'nc', 'BNL': 'nc', 'BZ': 'z', 'BE': 'z', 'BNZ': 'nz', 'BNE': 'nz', 'BV': 'v',
      'BPE': 'v', 'BNV': 'nv', 'BPO': 'nv', 'BN': 's', 'BP': 'ns', 'BGT': 'gt', 'BGE': 'ge', 'BLT': 'lt', 'BLE': 'le',
      'BH': 'h', 'BNH': 'nh'}
CCF = {c: m2.CONDS[k] for k, c in CC.items()}           # the condition select: a function of CY, Z, S, P/V
BFN = {'SET1': 'set', 'BFSET': 'set', 'CLR1': 'clr', 'BTCLR': 'clr', 'NOT1': 'not', 'MOV1': 'mov', 'AND1': 'and',
       'OR1': 'or', 'XOR1': 'xor', 'SWRS': 'not', 'DI': 'clr', 'EI': 'set'}
# the decode outputs: name -> its meaning per encoding (mnemonic, signature, length, operand strings), None = not an
# output of that class. A one-bit output is 0 where a class does not list it (a PLA output); the others must be listed
DECOUT = {
    'fn': lambda mn, sig, n, ops: OPS.get(mn),                              # the ALU function of `op`
    'cc': lambda mn, sig, n, ops: CC.get(mn),                               # the branch condition
    'ec': lambda mn, sig, n, ops: sig.split()[0].replace('CMPBK', '').replace('CMPM', '').lower()
    if sig.startswith(('CMPBK', 'CMPM')) else None,                         # a compare string's end condition
    'bf': lambda mn, sig, n, ops: BFN.get(mn),                              # the Boolean processor's function
    'pb': lambda mn, sig, n, ops: {'SWRS': RSS, 'DI': IE, 'EI': IE}.get(mn, _psw_bit(ops) if n == 1 and
                                                                        mn in ('SET1', 'CLR1', 'NOT1') else None),
    'stp': lambda mn, sig, n, ops: next(({'+': 'inc', '-': 'dec'}.get(o.split(':')[1]) for o in ops
                                         if o.startswith('IND:')), None),   # a string pointer's step
    'usr': lambda mn, sig, n, ops: int(mn in ('PUSHU', 'POPU')),            # list bit 5 is the PSW
    'icnt': lambda mn, sig, n, ops: int(sig.startswith('SHIFT')),           # source I is the count field
    'cs': lambda mn, sig, n, ops: int(mn == 'RETCS'),                       # the return is RETCS
    'ror': lambda mn, sig, n, ops: int(mn == 'ROR4'),
    'left': lambda mn, sig, n, ops: int(mn in ('ROL', 'ROLC', 'SHL', 'SHLW')),
    'shin': lambda mn, sig, n, ops: 1 if mn in ('ROR', 'ROL') else 2 if mn in ('RORC', 'ROLC') else 0,
    'shf': lambda mn, sig, n, ops: int(mn.startswith('SH')),                # a shift writes S, Z, AC
    'bsel': lambda mn, sig, n, ops: int('CY,bit' in sig),                   # the bit operand is the second one
    'brk': lambda mn, sig, n, ops: int(mn == 'BRK'),                        # the vector word is 003EH
    'wide': lambda mn, sig, n, ops: int(mn in WORDS),                       # a memory operand is a word
    'ts': lambda mn, sig, n, ops: int(mn in ('BT', 'BTCLR')),               # the tested bit's sense
    'rss': lambda mn, sig, n, ops: int(mn == 'SEL' and len(ops) > 1),       # SEL RBn,ALT sets RSS
    'ms16': lambda mn, sig, n, ops: int(sig.startswith('MS 16')),           # (an entry) a transfer's SFR is a word
}
DECBITS = {'usr', 'icnt', 'cs', 'ror', 'left', 'shin', 'shf', 'bsel', 'brk', 'wide', 'ts', 'rss', 'ms16'}


def _psw_bit(ops):
    o = m2.parse(ops[0])
    return 8 * (o[2] & 1) + o[3] if o[0] == 'BIT' and o[1] == 'MEM' and o[2] >= 0xfffe else None


MISSING = ('missing',)              # a former's byte that is neither latched nor visible


class OperandMismatch(Exception):
    """the operand former and the decoder reference differ: not a Limit (no capture line catches it; the run stops)"""


OPSEEN = set()                      # (class, operand) pairs the former formed and the decoder confirmed (the coverage)


def opcheck(I, i, o):
    """the cross-check of the operand former (the checker's side, no hardware): o (None: a byte not there) must be
    the decoder reference's operand i, known where it is known"""
    d = I.op[i] if I.op is not None and i < len(I.op) else m2.UNKNOWN
    if (o is None) != (d == m2.UNKNOWN) or (o is not None and o != d):
        raise OperandMismatch(f'{I.sig} at {I.ipc}: bytes {I.b}: operand {i} formed as {o}, the decoder has {d}')
    if o is not None:
        OPSEEN.add((I.cls, i))


@atexit.register
def _opcov():
    if os.environ.get('OPCOV') and OPSEEN:
        with open(f'{os.environ["OPCOV"]}.{os.getpid()}', 'w') as f:
            f.write(''.join(f'{c} {i}\n' for c, i in sorted(OPSEEN)))


class DpCheck:
    """the checker's notions of one row (no hardware; one per row, as Seq.nw / turns): which latches the row has
    loaded (a transfer from one it has not is a Limit), the word that loaded AD / SPC / BP, the bytes the row's
    words have taken, a doubled first state's address. The datapath's values never depend on it."""

    def __init__(self):
        self.loaded = set()
        self.word, self.AD_word, self.SPC_word, self.BP_word = 0, None, None, None
        self.BPmod = False
        self.taken = 1
        self.pre = None

    def need(self, I, name, what):
        if name not in self.loaded:
            raise Limit(f'{I.sig}: {what}')


class Datapath:
    """The datapath (docs/upd78312/cpu.md 3.4, 8.17): TA, TB (the ALU's input latches), L (its result), D / DO (read / write data),
    AD (the address latch), PC, SPC (the branch target), BP / T (the Boolean processor's byte and tested bit), ZL, N,
    CO, Q (MD), AS (a transfer's SFR), MSR / MSB (the channel the controller names), CA / CN / WV (the cycle a word
    puts out), IER (a written PSW set IE), DL / DLR / JT (the PSW read's latch, [O] 5.3), VEC (the request's vector).
    One per machine (M.dp); the latches keep what they hold across rows. Each state: the transfer (state()), the
    ALU pass, the flags of the word. What an opcode decides comes from the decode outputs (out()), never from a
    mnemonic. The checker's notions of the row are in ck (DpCheck)."""
    STATE = {'TA': 16, 'TB': 16, 'L': 16, 'D': 16, 'DO': 16, 'AD': 16, 'PC': 16, 'SPC': 16, 'BP': 8, 'T': 1, 'ZL': 1,
             'N': 3, 'CO': 1, 'Q': 16, 'AS': 8, 'MSR': 8, 'MSB': 8, 'CA': 17, 'CN': 1, 'WV': 16, 'IER': 1, 'DL': 8,
             'DLR': 1, 'JT': 8, 'VEC': 16}
    WIRES = ('M', 'I', 'ck', 'Zp')
    # M: the machine (the register file in its RAM, the PSW, SP, the controller); I: the instruction latches (the bus
    # unit's: opcode bytes, the decode class, the operand values); ck: the checker of the row (DpCheck); Zp: the ALU's
    # zero output in the state (a wire)

    def __init__(self, M):
        self.M, self.I, self.ck = M, None, DpCheck()
        self.TA = self.TB = self.L = self.D = self.DO = self.AD = self.PC = self.SPC = 0
        self.BP = self.T = self.ZL = self.N = self.CO = self.Q = self.AS = self.MSR = self.MSB = 0
        self.CA = self.CN = self.WV = self.IER = self.DL = self.DLR = self.JT = self.VEC = 0
        self.Zp = False

    def start(self, I):
        """a row's first word: the decode loads PC with the next instruction's address; DLR is cleared"""
        self.I, self.ck = I, DpCheck()
        self.PC = I.next & 0xffff
        self.DLR = 0

    def opbytes(self):
        bs = list(self.I.b) if len(self.I.b) >= 2 else list(self.M.peek(self.I.n))
        if self.I.alt is not None and len(bs) > 1:      # (09 8x: decoded with the second byte the decoder puts in)
            bs[1] = self.I.b1
        return bs

    def out(self, name, need=True):
        """a decode output of the instruction's class: from the opcode bits its table names"""
        f = rom().outs.get((self.I.cls, name))
        if f is None:
            if need:
                raise Limit(f'{self.I.sig}: no decode output {name}')
            return 0
        bits, tab = f
        if not bits:
            return tab[()]
        bs = self.opbytes()
        v = tab.get(tuple(bs[j] >> p & 1 for j, p in bits))
        if v is None:
            raise Limit(f'{self.I.sig}: decode output {name} has no value for these opcode bits')
        return v

    def psw5(self):
        return bool(self.out('usr', need=False)) and self.N == 5    # PUSHU / POPU: list bit 5 is the PSW

    def reg(self, name):
        """(address in the file, bytes) of a register operand"""
        if name == 'RA':
            return self.M.a8(ACC), 1
        if name == 'RT':                                # the register of the bit operand (A or X)
            o = self.bitop()
            if o[1] != 'R8':
                raise Limit(f'{self.I.sig}: the bit operand {o} is not in a register')
            return self.M.a8(o[2]), 1
        if name in ('RAX', 'RDE', 'RXR'):               # AX, DE (pairs), X: the fixed operands of MULU ... DIVUX
            return (self.M.a16(m2.AX), 2) if name == 'RAX' else (self.M.a16((6, False)), 2) if name == 'RDE' else \
                (self.M.a8(m2.XR), 1)
        if name in ('RMP', 'RMC', 'RMCL'):              # the macro service channel: MSP; SFRP:MSC as a word; MSC
            self.ck.need(self.I, 'MS', 'the channel before the controller has named it')
            b = 0xfe00 | self.MSB
            return (b, 2) if name == 'RMP' else (b + 2, 2) if name == 'RMC' else (b + 2, 1)
        if name in ('R54', 'R76'):                      # R5:R4 / R7:R6 of the bank in hand (context switch)
            return self.M.a16((2 if name == 'R54' else 3, False)), 2
        if name == 'RU':                                # the user stack pointer UP (pair 5)
            return self.M.a16((5, False)), 2
        if name.replace('P', '') in ('RN', 'RNL', 'RNH'):       # the pair the list counter names, or one of its bytes
            self.ck.need(self.I, 'N', 'the list counter is used before it is set')
            a = self.M.a16((self.N, False))
            nm = name.replace('P', '')
            return (a, 2) if nm == 'RN' else (a + (nm == 'RNH'), 1)
        if name == 'RC':                                # the count of a string
            return self.M.a8(m2.CR), 1
        if name in ('RB', 'RX', 'RS'):                  # the memory operand's base pair / index register; RS: the
            ix = self.ops_of('IND')                     # base pair of a second one (strings)
            if len(ix) <= (name == 'RS'):
                raise Limit(f'{self.I.sig}: no memory operand for {name}')
            ind = self.operand(ix[name == 'RS'])
            if name == 'RS':
                return self.M.a16(ind[2]), 2
            r = ind[2] if name == 'RB' else ind[4]
            if r == 'SP' and name == 'RB':              # [SP+byte]: SP is a register on the bus, not in the file
                return 'SP', 2
            if r is None or r == 'SP':
                raise Limit(f'{self.I.sig}: the memory operand has no {name} in the register file ({ind})')
            if name == 'RB' or ind[1] == 'X16':
                return self.M.a16(r), 2
            return self.M.a8(r), 1
        i = int(name[1])
        if i >= self.nops() or self.opkind(i) not in ('R8', 'R16'):
            raise Limit(f'{self.I.sig}: operand {name} is not a register')
        r = self.operand(i)                                  # (the register from the opcode bits, the generated field)
        return (self.M.a8(r[1:]), 1) if r[0] == 'R8' else (self.M.a16(r[1:]), 2)

    def opreg(self, i):
        """register operand i from the instruction's bytes through the generated field (m3.regfields, the micro-ROM
        file): each bit of the register number wired from an opcode bit; RSS's dependence from the number"""
        f = rom().regs.get((self.I.cls, i))
        if f is None:
            raise Limit(f'{self.I.sig}: no register field for operand {i}')
        kind, bits, rss = f
        bs = self.opbytes()
        num = sum((c[1] if c[0] == 'c' else bs[c[0]] >> c[1] & 1) << kb for kb, c in enumerate(bits))
        return (kind, num, bool(rss >> num & 1))

    # ---- the operand former: every operand from the instruction latch through the generated table ----
    def latch(self):
        """the latch bytes the former sees: the latched ones and, for the instruction in hand, the queue's visible bytes
        behind them (what the decode per byte sees: Seq.dec); 09 8x: the second byte the decoder puts in"""
        I = self.I
        bs = list(self.M.peek(I.n)) if I is getattr(getattr(self.M, 'bus', None), 'I', None) else list(I.b)
        if I.alt is not None and len(bs) > 1:
            bs[1] = I.b1
        return bs

    def nops(self):
        return rom().nops.get(self.I.cls, 0)

    def _part(self, i, part, bs):
        """one part of operand i: the former on its latch byte OR the table of opcode bits; None: a byte not there"""
        f = rom().ops.get((self.I.cls, i), {}).get(part)
        if f is None:
            raise Limit(f'{self.I.sig}: no operand former for operand {i} ({part})')
        fm, bits, tab = f
        if max([j for j, _ in bits] + ([fm[1] + (fm[0] == 'w')] if fm else []), default=-1) >= len(bs):
            return MISSING
        pat = tuple(bs[j] >> p & 1 for j, p in bits)
        if pat not in tab:
            raise Limit(f'{self.I.sig}: the operand former has no value for these opcode bits ({part} {i}: {bs})')
        v = tab[pat]
        return v if fm is None else OPFORM[fm[0]](bs, fm[1], self.I.pre, fm[2]) | v

    def opkind(self, i):
        return self._part(i, 'kind', self.latch())

    def ops_of(self, *kinds):
        return [i for i in range(self.nops()) if self.opkind(i) in kinds]

    def formed(self, i):
        """operand i from the latch: (the operand as the decoder writes it, the former's value v), cross-checked against
        the decoder (opcheck: a difference stops the run); a byte that is not there: Limit (as before)"""
        if i >= self.nops():
            raise Limit(f'{self.I.sig}: no operand {i}')
        bs, k = self.latch(), self.opkind(i)
        o = v = None
        if k in ('R8', 'R16'):
            need = max([c[0] for c in rom().regs[(self.I.cls, i)][1] if c[0] != 'c'], default=0)
            o = self.opreg(i) if len(bs) > need else None
        elif k in ('SP', 'ALT'):
            o = (k,)
        else:
            p = {nm: self._part(i, nm, bs) for nm in rom().ops[(self.I.cls, i)] if nm != 'kind'}
            if MISSING not in p.values():
                v = p.get('v')
                if k == 'TGT':                          # (the decoder writes a relative target as the sum the ALU makes)
                    o = (k, (self.I.next + v) & 0xffff if self.isrel(i) else v)
                elif k == 'IND':
                    o = (k, p['mode'], p['base'], v, p['idx'])
                elif k == 'BIT':
                    o = (k, p['sp'], p['reg'] if p['sp'] == 'R8' else v, p['bit'], p['inv'])
                else:
                    o = (k, v)
        opcheck(self.I, i, o)
        if o is None:
            raise Limit(f'{self.I.sig}: an operand is used before its byte is taken')
        return o, v

    def operand(self, i):
        return self.formed(i)[0]

    def opval(self, i):
        """operand i's value from the former: an immediate, an address, a relative target's displacement (sign-extended
        jdisp: the ALU adds PC), an index's displacement, a bit's byte"""
        return self.formed(i)[1]

    def isrel(self, i):
        fm = rom().ops[(self.I.cls, i)]['v'][0]
        return fm is not None and fm[0] == 'j'

    def state(self, wd, first=False, port_busy=False, tail=False):
        """one state: the transfer, then the ALU pass. Raises Limit on anything the datapath does not have."""
        M, I, ck = self.M, self.I, self.ck
        port = 1 if port_busy else 0                    # accesses to the register file in this state
        if wd['x']:
            if first:
                raise Limit(f'{I.sig}: a transfer in the first word (C6)')
            src, sinks = wd['x'][0], wd['x'][1:]
            if src == 'PSW' or (src == 'RNP' and self.psw5()):
                v = M.psw
            elif src[0] == 'R':
                a, n = self.reg(src)
                if a == 'SP':
                    v = M.sp
                else:
                    v = M.mem[a] | (M.mem[a + 1] << 8 if n == 2 else 0)
                    port += 1
            elif src in ('PC', 'JD', 'TG'):
                if ck.taken < I.n:
                    raise Limit(f'{I.sig}: {src} before the instruction\'s bytes are all taken')
                if src == 'PC':
                    v = self.PC
                else:                                   # TG: an absolute target; JD: jdisp sign-extended (the ALU adds
                    j = self.ops_of('TGT')              # PC: TA_PC, ADDJ)
                    if not j or self.isrel(j[0]) != (src == 'JD'):
                        raise Limit(f'{I.sig}: {src} without a {"relative" if src == "JD" else "absolute"} target')
                    v = self.opval(j[0])
            elif src == 'QT':
                b = M.peek(I.n + 2)
                if ck.taken < I.n + 2 or len(b) < I.n + 2:
                    raise Limit(f'{I.sig}: the target word before it is taken from the queue')
                v = b[-2] | b[-1] << 8
            elif src == 'SP':
                v = M.sp
            elif src == 'U':                            # a byte the machine does not know (09 83's write datum)
                v = m2.pattern(0xffd1, M.fill) if M.fill else 0
            elif src == 'LVL':                          # a context-switch entry: the level, from the acknowledge
                v = self.VEC
            elif src == 'TGM':                          # RETCS: its 16-bit immediate
                if ck.taken < I.n:
                    raise Limit(f'{I.sig}: the immediate before the instruction\'s bytes are all taken')
                j = self.ops_of('MEM')
                if not j:
                    raise Limit(f'{I.sig}: TGM without an immediate')
                v = self.opval(j[0])
            elif src == 'I' and self.out('icnt', need=False):
                v = I.b[1] >> 3 & 7                     # the count: the 3-bit field of the second byte (bits 5-3)
            elif src == 'I':                            # an immediate, a bank number, an index's displacement, the list
                j = self.ops_of('IMM', 'RB') or self.ops_of('IND')      # byte as it is in the code (latch byte 1)
                if j:
                    v = self.opval(j[0])
                elif self.ops_of('LIST'):
                    v = I.b[1]
                else:
                    raise Limit(f'{I.sig}: the source I without an immediate')
            elif src in ('L', 'D', 'BP', 'Q'):
                ck.need(I, src, f'{src} is transferred before it is loaded')
                v = getattr(self, src)
            else:
                raise Limit(f'{I.sig}: no bus source {src}')
            if tail and not (src in ('L', 'D', 'I', 'BP') and len(sinks) == 1 and sinks[0][0] == 'R'):
                raise Limit(f'{I.sig}: the tail is one write into the file (C6)')
            for s in sinks:
                if s in ('PSWH', 'PSW'):                 # (for a return: did the PSW it restores set IE?)
                    self.IER = int(not M.flag(IE) and bool((v if s == 'PSWH' else v >> 8) & 2))
                    if s == 'PSWH' and self.IER and M.ic is not None:
                        M.ic.ie_written()                # (a return's own clear behind its held state follows)
                    if s == 'PSW' and self.IER and M.ic is not None:
                        M.ic.ie_word()                   # (RETCS: the PSW is written as a word, in this state)
                if s in ('PSWL', 'PSWH') or (s in ('RNPL', 'RNPH') and self.psw5()):
                    M.psw_byte(s[-1] == 'H', v)          # (POPU bit 5: the file's pair 5 takes it as well)
                if s in ('PSWL', 'PSWH'):
                    continue
                if s == 'PSW':                           # the PSW as a word (RETCS)
                    M.psw_byte(0, v)
                    M.psw_byte(1, v >> 8)
                    continue
                if s[0] == 'R':
                    a, n = self.reg(s)
                    M.mem[a] = v & 0xff
                    if n == 2:
                        M.mem[a + 1] = v >> 8 & 0xff
                    port += 1
                elif s == 'AS':                          # the bus unit's sfr address: FFH and the word's high byte
                    self.AS = v >> 8 & 0xff
                    ck.loaded.add('AS')
                elif s in ('DOL', 'DOH'):                # one byte of the write data latch (a word read in two cycles)
                    self.DO = self.DO & 0xff00 | v & 0xff if s == 'DOL' else self.DO & 0xff | (v & 0xff) << 8
                    ck.loaded.add('DO')
                elif s in ('TA', 'TB', 'DO', 'AD', 'BP', 'Q', 'PC', 'SPC'):
                    setattr(self, s, v & (0xff if s == 'BP' else 0xffff))
                    ck.loaded.add(s)
                    if s == 'BP':
                        ck.BP_word = ck.word
                    if s == 'AD':
                        ck.AD_word = ck.word
                    if s == 'SPC':
                        ck.SPC_word = ck.word
                elif s == 'SP':
                    M.sp = v & 0xffff
                elif s in ('PCL', 'PCH'):
                    self.PC = self.PC & 0xff00 | v & 0xff if s == 'PCL' else self.PC & 0xff | (v & 0xff) << 8
                elif s in ('BANK', 'BANKL'):             # the bank field of the PSW (SEL RBn; ",ALT" sets RSS)
                    M.psw = M.psw & ~0x7000 | (v & 7) << 12
                    M.flag(RSS, self.out('rss', need=False))
                    if s == 'BANKL' and not NO_RBL:      # BRKCS: and the bank latch, for the accesses that follow
                        M.rbl = v & 7
                else:
                    raise Limit(f'{I.sig}: no bus sink {s}')
        if port > 1:
            raise Limit(f'{I.sig}: {port} accesses to the register file in one state (C1, C7)')
        if wd['clr']:                                   # MD: the unit's start clears TB (no transfer)
            self.TB = 0
            ck.loaded.add('TB')
        if wd['alu']:
            if tail:
                raise Limit(f'{I.sig}: an ALU pass in the tail (C6)')
            self.alu(*wd['alu'])
        if wd['z']:
            if not wd['alu']:
                raise Limit(f'{I.sig}: the condition latch is loaded in a state without a pass')
            self.ZL = int(self.Zp)
            ck.loaded.add('ZL')
        if wd['ad']:
            if not wd['alu']:
                raise Limit(f'{I.sig}: the ALU output goes to AD in a state without a pass')
            self.AD, ck.AD_word = self.L, ck.word
            ck.loaded.add('AD')
        if wd['spc']:
            if not wd['alu']:
                raise Limit(f'{I.sig}: the ALU output goes to SPC in a state without a pass')
            self.SPC, ck.SPC_word = self.L, ck.word
            ck.loaded.add('SPC')
        if wd['bit']:
            if tail:
                raise Limit(f'{I.sig}: a bit operation in the tail (C6)')
            self.boolean(wd['bit'])
        if wd['sp']:
            M.sp = M.sp + (1 if wd['sp'] == 'inc' else -1) & 0xffff
        if wd['rst'] and M.ic is not None:              # RETI / RETCS: the ISPR bit unless EOS
            M.ic.isr_reset()
        if wd['ack'] == 'ret':                          # RETI / RETCS: the state with the bus held, EOS <- 0
            if M.ic is not None:
                M.ic.ret(bool(self.IER), bool(self.out('cs', need=False)))
            else:
                M.mem[0xff4e] &= 0xfe
        if wd['ack'] == 'int' and M.ic is not None:     # an entry: the flag is cleared, the ISPR bit set
            M.ic.ack()
        if wd['ack'] == 'ms':                           # a transfer: the controller names the channel
            a, b = M.ic.ms_ack()
            self.MSR, self.MSB = a & 0xff, b & 0xff
            ck.loaded.add('MS')
        if wd['n'] is not None:
            if wd['n'] in (0, 7):
                self.N = wd['n']
                ck.loaded.add('N')
            else:
                ck.need(I, 'N', 'the list counter counts before it is set')
                self.N = self.N + (1 if wd['n'] == 'inc' else -1) & 7

    def alu(self, fn, part, flags):
        """one pass: TA, TB -> L, a byte (part b) or a word (part w)"""
        f, ck = self.M.flag, self.ck
        bits = 16 if part == 'w' else 8
        top, mask = 1 << bits - 1, (1 << bits) - 1
        need = {'pa': 'A', 'pb': 'B', 'inc': 'A', 'dec': 'A', 'adj': 'A', 'op': 'AB', 'add': 'AB', 'sl': 'B', 'sr': 'B',
                'cmp': 'AB', 'stp': 'A', 'sh': 'B', 'd4m': 'AB', 'd4a': 'AB', 'ms': 'AB', 'ds': 'AB'}[fn]
        if ('A' in need and 'TA' not in ck.loaded) or ('B' in need and 'TB' not in ck.loaded):
            raise Limit(f'{self.I.sig}: an ALU pass on a temporary register that is not loaded')
        a, b = self.TA & mask, self.TB & mask
        if fn in ('ms', 'ds'):                          # MD (undecided): one multiply / divide step in one state
            ck.need(self.I, 'Q', 'a multiply / divide step before Q is loaded')
            if fn == 'ms':                              # TB + (Q0 ? TA : 0), shifted right with its carry; the bit
                s = b + (a if self.Q & 1 else 0)        # that falls out goes into Q's top as Q shifts right
                self.Q = self.Q >> 1 | (s & 1) << bits - 1
                r = s >> 1
            else:                                       # restoring: (TB << 1 | Q15) - TA; keep it if no borrow
                s = b << 1 | self.Q >> 15 & 1
                q = s >= a
                r = (s - a if q else s) & mask
                self.Q = (self.Q << 1 | q) & 0xffff
            self.TB = self.L = r & mask
            ck.loaded.add('L')
            self.Zp = self.L == 0
            return
        if fn == 'stp':                                 # a string's pointer: up or down, by the opcode
            fn = self.out('stp')
        op = self.out('fn') if fn == 'op' else 'sub' if fn == 'cmp' else fn
        logic = op in ('and', 'or', 'xor')
        cin = f(CY) if op in ('adc', 'sbc') else 1 if op in ('inc', 'dec') else 0
        cy = None
        if op in ('pa', 'pb'):
            r = a if op == 'pa' else b
        elif op in ('sl', 'sr'):                        # TB one place to the left / right; the bit moved out: CO
            self.CO = b >> bits - 1 & 1 if op == 'sl' else b & 1
            ck.loaded.add('CO')
            r = b << 1 if op == 'sl' else b >> 1
        elif op in ('d4m', 'd4a'):                      # ROR4 / ROL4 (manual 10-153): TA = A, TB = the memory byte;
            ror = self.out('ror', need=False)           # d4m: the memory's new byte, d4a: A's new value
            if op == 'd4m':
                r = (a & 15) << 4 | b >> 4 if ror else (b & 15) << 4 | a & 15
            else:
                r = a & 0xf0 | (b & 15 if ror else b >> 4)
        elif op == 'sh':                                # the instruction's shift / rotate (ROR ... SHLW), one place: the
            left = self.out('left', need=False)         # same pass as sl / sr, with the bit shifted in chosen by the
            self.CO = b >> bits - 1 & 1 if left else b & 1      # opcode (the bit moved out, CY, 0); the bit moved out
            shin = self.out('shin', need=False)                 # to CY
            ck.loaded.add('CO')
            cin = self.CO if shin == 1 else f(CY) if shin == 2 else 0
            r = b << 1 | cin if left else b >> 1 | cin << bits - 1
        elif op in ('add', 'adc', 'inc'):
            if op == 'inc':
                b = 0
            r = a + b + cin
            half, ovf, cy = (a & 15) + (b & 15) + cin > 15, bool(~(a ^ b) & (a ^ r) & top), r > mask
        elif op in ('sub', 'sbc', 'dec'):
            if op == 'dec':
                b = 0
            r = a - b - cin
            half, ovf, cy = (a & 15) - (b & 15) - cin < 0, bool((a ^ b) & (a ^ r) & top), r < 0
        elif logic:
            r = a & b if op == 'and' else a | b if op == 'or' else a ^ b
        elif op == 'adj':
            adj, cy = 0, f(CY)
            if f(AC) or a & 15 > 9:
                adj |= 0x06
            if cy or a > 0x99:
                adj, cy = adj | 0x60, 1
            half = (a & 15) < (adj & 15) if f(SUB) else (a & 15) + (adj & 15) > 15
            r = a - adj if f(SUB) else a + adj
        else:
            raise Limit(f'{self.I.sig}: no ALU function {op}')
        r &= mask
        self.L, self.Zp = r, r == 0
        ck.loaded.add('L')
        if not flags:
            return
        if op == 'sh':                                  # (manual 10-147 ... 10-152: P, SUB 0, CY; S, Z, AC 0 for SHx)
            f(CY, self.CO), f(PV, m2.even(r)), f(SUB, 0)
            if self.out('shf', need=False):
                f(S, r & top), f(Z, r == 0), f(AC, 0)
        elif op == 'adj':
            f(AC, half), f(CY, cy), f(Z, r == 0), f(S, r & top), f(PV, m2.even(r))
        elif logic:
            f(PV, m2.even(r)), f(SUB, 0), f(Z, r == 0), f(S, r & top)
        else:                                           # the half carry is the carry out of bit 3, also for a word
            f(AC, half), f(PV, ovf), f(SUB, op in ('sub', 'sbc', 'dec')), f(S, r & top), f(Z, r == 0)
            if op not in ('inc', 'dec'):
                f(CY, cy)

    def bitop(self):
        """the instruction's bit operand (not the CY of a two-operand form)"""
        bits = self.ops_of('BIT')
        sel = 1 if self.out('bsel', need=False) else 0
        if len(bits) <= sel:
            raise Limit(f'{self.I.sig}: no bit operand')
        return self.operand(bits[sel])

    def boolean(self, what=True):
        """the Boolean processor: one operation on one bit"""
        I, f, M, ck = self.I, self.M.flag, self.M, self.ck
        if what == 'ie0':                               # an entry or a context switch: IE <- 0
            f(IE, 0)
            return
        if what == 'msend':                             # a transfer's end: the request flag <- 0, or ISM <- 0 when the
            ck.need(I, 'ZL', 'the transfer ends before the count was tested')   # count reached 0 (a bit of the
            M.ic.ms_end(0xff00 | self.MSR, self.ZL)                             # source's control register)
            return
        if what is not True:
            o = self.bitop()
            n = o[3]
            psw = o[1] == 'MEM' and o[2] >= 0xfffe and I.b[0] != 0x08 and not I.pre     # a PSW bit: no bus (C9)
            if psw:
                v = M.psw >> 8 * (o[2] & 1) & 0xff
            else:
                ck.need(I, 'BP', 'a bit operation on BP before it is loaded')
                if ck.BP_word is not None and ck.BP_word < ck.word and what == 'mod' and ck.BPmod:
                    raise Limit(f'{I.sig}: a second change of BP')
                v = self.BP
            b = v >> n & 1
            if what == 'test':
                self.T = b
                ck.loaded.add('T')
                return
            bf = self.out('bf')
            if what == 'cy':
                b ^= o[4]
                f(CY, b if bf == 'mov' else f(CY) & b if bf == 'and' else f(CY) | b if bf == 'or' else f(CY) ^ b)
                return
            if what != 'mod':
                raise Limit(f'{I.sig}: no bit operation {what}')
            nb = {'set': 1, 'clr': 0, 'not': 1 - b, 'mov': f(CY)}[bf]
            v = v & ~(1 << n) | nb << n
            if psw:
                M.psw_byte(o[2] & 1, v)
            else:
                self.BP, ck.BPmod = v, True
            return
        bf, pb = self.out('bf'), self.out('pb')         # a bit of the PSW without a bus (SET1 CY, SWRS, DI, EI)
        if bf not in ('set', 'clr', 'not'):
            raise Limit(f'{I.sig}: no bit operation {bf} on a PSW bit')
        f(pb, {'set': 1, 'clr': 0, 'not': not f(pb)}[bf])
        if pb == IE and bf == 'set' and M.ic is not None:   # "the IE flag is set to (1)" by EI: the scan counter is
            M.ic.ie_set()                                   # cleared

    def addr(self, i):
        """(address, bytes) of memory operand i, as the bus unit gets it; 'AD' = its address latch, 'P' = the pointer
        of [saddrp] (a word at an even address)"""
        I = self.I
        if i == 'AD':
            self.ck.need(I, 'AD', 'a cycle with the address latch before it is loaded')
            return self.AD, 1
        if i == 'P':
            return self.opval(self.ops_of('IND')[0]) & 0xfffe, 2
        if i == 'AS':                                   # the transfer's SFR: a byte, or a word in the 16-bit modes
            return 0xff00 | self.AS, 2 if self.out('ms16', need=False) else 1
        if i == 'VEC':                                  # the vector word: BRK 003EH (an entry: from the acknowledge)
            return (0x3e if self.out('brk', need=False) else self.VEC), 2
        # 09 82 / 09 83 (no instruction of the manual): read from four captures (q22 11, 12,
        # 26, 27). 'NEXTX': the next instruction's address (where the prefetch pointer stands), as an external cycle
        # (m2.XT); 'BBX': xxBBH, external (A13, A12, A9, A8 = 1 on the pins; the high byte is not known: FFBBH is
        # written as XT, which the machine does not store); 'SFR4': FF00H + the instruction's fourth byte
        if i == 'NEXTX':
            return I.next | m2.XT, 1
        if i == 'BBX':
            return 0xffbb | m2.XT, 1
        if i == 'SFR4':
            bs = list(I.b) if len(I.b) > 3 else self.M.peek(I.n)     # (the fourth byte: taken, or still in the queue)
            return 0xff00 | bs[3], 1
        if i == 'bit':                                  # the byte of a bit operand in memory
            o = self.bitop()
            if o[1] != 'MEM':
                raise Limit(f'{I.sig}: the bit operand {o} is not in memory')
            return o[2], 1
        k = self.opkind(i) if i < self.nops() else None
        if k == 'SP':                                   # SP through its address FFFCH: a cycle of two states
            return 0xfffc, 2
        if k != 'MEM':
            raise Limit(f'{I.sig}: operand {i} is {k}, not a memory operand')
        a = self.opval(i)
        return (a & 0xfffe, 2) if self.out('wide', need=False) else (a, 1)

    def cond(self, c):
        """a condition of the sequencer"""
        I, f, ck = self.I, self.M.flag, self.ck
        if c == 'cc':
            return bool(CCF[self.out('cc')](f(CY), f(Z), f(S), f(PV)))
        if c in ('nz', 'z'):
            ck.need(I, 'ZL', 'a decision on a pass whose zero output was not held')
            return self.ZL == (c == 'z')
        if c == 'lb':
            ck.need(I, 'CO', 'a decision on a shift pass that was not made')
            return bool(self.CO)
        if c == 'T':
            ck.need(I, 'T', 'a decision on a bit that was not tested')
            return bool(self.T) == bool(self.out('ts', need=False))
        if c == 'end':                                  # a compare string: its condition says "stop"
            return {'e': not f(Z), 'ne': f(Z), 'c': not f(CY), 'nc': f(CY)}[self.out('ec')]
        raise Limit(f'{I.sig}: no condition {c}')


# The PSW through the 01 prefix in a form the manual does not have (ALU / CMP / XCH r,sfr; ADDW / SUBW / CMPW / XCHW rp,sfrp
# with sfr = FEH / FFH; manual 10-87 / 10-88 has MOV only): nothing answers the read. What the read latch then holds,
# MEASURED on 94 captures (q42, q51, q52, q53, q6c 37 - 39) and the 96 stored tests; three RULES READ FROM CAPTURES,
# no part yet. The values are the readings the sets refuted, kept as neighbours for
# `m2.py bus SET NAME=value`:
PSW_LO = 'queue'    # code in internal RAM, the low byte (and a byte read of FFFEH or FFFFH): 'queue' = the queue's head, or
#                     with an empty queue the byte last taken from it; 'word' = the high byte of the memory word the
#                     instruction's last byte lies in (the rule of q42: the same while every block is called at an
#                     even address; fails 8 of q52 / q53)
PSW_HI = 'dlt'      # code in internal RAM, a word read of FFFEH: its high byte. 'dlt' = the low byte of the last word that
#                     went over the stack path (M.dl: a CALL's return address, a PUSH; the first word a RET / RETI / POP
#                     reads) AND the low byte of the last branch target; 'dl' = that byte alone (54 / 94); 'tgt' = the
#                     target's low byte (83 / 94); 'zero' = 00H (q42 / q51: every block was called at FE00H)
PSWH_I = 'hi'       # code in internal RAM, a byte read of FFFFH: 'hi' = as a read of FFFEH; 'zero'; 'pswh' = PSWH (q51: 0 of 8)
PSW_XHI = 'dl'      # external code, a word read of FFFEH: its high byte. 'dl' = M.dl; 'pre' = the low address byte of the
#                     01 prefix (the 96 stored tests: the instruction is the first of its snippet there, where the
#                     harness's RETI went: the same byte); 'tgt' = the low byte of the last branch target ('atgt',
#                     the last target not made by a displacement, needed a list of mnemonics in the bus unit: gone)
# DL_SRC (q56, the follow-up of the INTE2 session): which cycles load M.dl. 'ad' = every cycle addressed through the
# address latch AD (q55: a part, 110 / 110; a read: the row's first such byte, a write: its byte); the neighbours the
# set q56 decides: 'pins' = only such a cycle at an external address (the latch on the pins' side: every AD cycle of
# q55 was external); 'writes' = only the writes; 'reads' = a row's first AD read wins over its writes (XCH A,[HL])
# 'stores' (the stop rule's fallback): every write loads its byte,
# whatever its address source; no read loads it
DL_SRC = 'stores'
# LATCH_SPLIT (the check line q42 since q58): the latch's byte in the high half of the unanswered word read differs
# between the machine's three fillings, so that every byte that depends on it is "not known" to the cycle check
# (m2._known); `latch.py check` counts the latch byte against the chip's on its own
LATCH_SPLIT = False
# DLOG (latch.py): every data cycle of a field row into M.dlog, (state, the row's address, the row, 'R' / 'W', address,
# bytes, value), and each unanswered word read of FFFEH as 'PSW' with (the word, the last target's low byte, code in
# internal RAM, the mnemonic). Off in every check line but `latch`
DLOG = False


def _dlog(M, e):
    if not hasattr(M, 'dlog'):
        M.dlog = []
    M.dlog.append(e)
PSWH_X = 'next'     # external code, a byte read of FFFFH: 'next' = the next opcode byte, as a read of FFFEH (q51 24 - 27);
#                     'pre' = the word rule's high byte (0 of 4); 'pswh'


def psw_read(M, I, dp, a, n, d):
    """the read data of a cycle. The PSW through its sfr address FFFEH / FFFFH behind the 01 prefix: the forms sfr,#imm
    read the PSW (the 96 stored tests); in the forms with a register destination the read is answered by nothing
    on the sfr side and returns what the rules above say (PSW_LO ... PSWH_X)"""
    if not (I.pre and a >= 0xfffe and dp.nops() and dp.opkind(0) in ('R8', 'R16')):
        return d
    r = _psw_read(M, I, a, n)
    if DLOG and n == 2:
        _dlog(M, (M.t, I.ipc, I.sig, 'PSW', a, n, (r, M.jtgt & 0xff, 0xfe00 <= I.ipc < 0xff00, I.mn)))
    return r


def _psw_read(M, I, a, n):
    if 0xfe00 <= I.ipc < 0xff00:
        w1 = (I.next - 1 & 0xffff) | 1
        pk = M.peek(I.n + 1)
        lowb = (pk[I.n] if len(pk) > I.n else pk[-1]) if PSW_LO == 'queue' else M.mem[w1]
        alt = {'zero': 0, 'pswh': M.psw >> 8, 'hi': lowb, 'tgt': M.jtgt & 0xff, 'dlt': M.dl & M.jtgt & 0xff, 'dl': M.dl}
        if n == 2:
            return lowb | _split(M, alt[PSW_HI]) << 8
        return lowb if a == 0xfffe else alt[PSWH_I]
    nxt, pre = M.mem[I.next & 0xffff], I.ipc - 1 & 0xff
    xhi = {'pre': pre, 'tgt': M.jtgt & 0xff, 'dl': M.dl}[PSW_XHI]
    return nxt | _split(M, xhi) << 8 if n == 2 else nxt if a == 0xfffe else {'pre': pre, 'next': nxt, 'pswh': M.psw >> 8}[PSWH_X]


def _split(M, hi):
    """the latch byte of a word read: under LATCH_SPLIT another byte in each filling (not known to the cycle check)"""
    return hi ^ (0, 0x5a, 0xa5)[M.fill] if LATCH_SPLIT else hi


def dl_loads(a, w):
    """does an AD cycle at address a (w: 'R' / 'W') load M.dl under DL_SRC"""
    if DL_SRC == 'stores':
        return w == 'W'
    if DL_SRC == 'writes':
        return w == 'W'
    if DL_SRC == 'pins':                                # an external cycle: not internal RAM, SFR / PSW / SP, mask ROM
        return 0x2000 <= a < 0xfe00
    return True


# ---- the micro-ROM and the sequencer ---------------------------------------------------------
# A row's words with their marks are assembled once into micro-ROM words: the real words in order, each mark a branch
# word that takes no state (it is decided in the state of the word it leads to: a condition select on the next-address
# mux). The generated table `build/hdl/ucode_rom.txt` (`ucode.py rom`, made again when m1.py - m3.py change) holds every
# row's words as field indices into the value tables; the sequencer executes the words it reads back from that table.
# Branch kinds: '?' c / 'if' c (if not c: to the target), '/' and 'jmp' (to the target), 'turn' (back to the loop body's
# first word), 'exit' c (if c: behind the loop), 'xit' (a request pending: the branch word J to the instruction's own
# address, the row ends without a tail). A target 'END' is the row's end.
ROMFIELDS = ('x', 'alu', 'bus', 'k', 'keep', 'bit', 'ad', 'dbl', 'spc', 'sp', 'n', 'z', 'clr', 'ack', 'stop', 'stby', 'rst')
ROMFILE = os.path.join(m1.WORK, 'build', 'hdl', 'ucode_rom.txt')


def assemble(words):
    """the micro-ROM words of one row: [('w', word) | [kind, condition, target]] with targets relative to the row"""
    out, exits = [], []

    def emit(ws):
        q = None
        for wd in ws:
            m = wd['mark']
            if m is None:
                out.append(('w', wd))
            elif m == '?':
                q = len(out)
                out.append(['?', wd['cond'], None])
            elif m == '/':
                out.append(['/', None, 'END'])
                out[q][2] = len(out)
            elif m == 'if':
                at = len(out)
                out.append(['if', wd['cond'], None])
                emit(wd['a'])
                j = None
                if wd['b']:
                    j = len(out)
                    out.append(['jmp', None, None])
                out[at][2] = len(out)
                emit(wd['b'])
                if j is not None:
                    out[j][2] = len(out)
            elif m == 'loop':
                if exits:
                    raise SystemExit('m3.assemble: a loop inside a loop')
                start = len(out)
                exits.append([])
                emit(wd['body'])
                out.append(['turn', None, start])
                for e in exits.pop():
                    out[e][2] = len(out)
            elif m == 'exit':
                exits[-1].append(len(out))
                out.append(['exit', wd['cond'], None])
            elif m == 'xit':
                out.append(['xit', None, None])
            else:
                raise SystemExit(f'm3.assemble: no mark {m}')
    emit(words)
    return out


class Rom:
    """the micro-ROM as the sequencer reads it: words (decoded field dicts or branch words, absolute targets), the
    row table {decode class: (base, end, tail)}, the decode {(b0, b1 or None): class} and the entries {kind code:
    class}, the classes' (length, signature) names (logs and error texts only), the register fields {(class, operand):
    wiring} and the decode outputs {(class, name): (opcode bits, value per bit pattern)}"""

    def __init__(self, words, rows, tails, regs, classes=(), dec=None, ent=None, outs=None, ops=None):
        self.words, self.rows, self.tails, self.regs = words, rows, tails, regs
        self.classes, self.dec, self.ent, self.outs = list(classes), dec or {}, ent or {}, outs or {}
        self.ops = ops or {}                                    # the operand former: {(class, operand): {part: spec}}
        self.nops = {}
        for c, i in self.ops:
            self.nops[c] = max(self.nops.get(c, 0), i + 1)


def _rom_key():
    import hashlib
    h = hashlib.sha1()
    for f in (os.path.join(os.path.dirname(os.path.abspath(__file__)), x) for x in ('m1.py', 'm2.py', 'm3.py')):
        h.update(open(f, 'rb').read())
    h.update(repr((CS_GAPS, MS_KEPT)).encode())
    return h.hexdigest()[:16]


def load_rom(path=ROMFILE):
    """the generated micro-ROM from its file; made again (ucode.py rom) when the file is missing or was made from
    other sources. A word changed in the file by hand is what runs"""
    import ast
    if not os.path.exists(path) or open(path).readline().split()[-1] != _rom_key():
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = f'{path}.{os.getpid()}'
        with open(tmp, 'w') as f:
            write_rom(f)
        os.replace(tmp, path)
    vals, words, rows, tails, regs = {}, [], {}, None, {}
    classes, dec, ent, outs, byname, ops = [], {}, {}, {}, {}, {}
    for ln in open(path):
        p = ln.rstrip('\n').split('\t')
        if p[0] == 'field':
            vals[p[1]] = [ast.literal_eval(x) for x in p[2:]]
        elif p[0] == 'tails':
            tails = [ast.literal_eval(x) for x in p[1:]]
        elif p[0] == 'cls':
            classes.append(ast.literal_eval(p[2]))
            byname[classes[-1]] = int(p[1])
        elif p[0] == 'row':
            for k in ast.literal_eval(p[4]):
                rows[byname[tuple(k)]] = (int(p[1]), int(p[2]), tails[int(p[3])])
        elif p[0] == 'w':
            wd = dict(w(), **{f: vals[f][int(i)] for f, i in zip(ROMFIELDS, p[2:])})
            words.append(('w', wd))
        elif p[0] == 'b':
            words.append([p[2], ast.literal_eval(p[3]), int(p[4])])
        elif p[0] == 'reg':
            regs[(int(p[1]), int(p[2]))] = ast.literal_eval(p[3])
        elif p[0] == 'dec':
            dec[(int(p[1], 16), None if p[2] == '--' else int(p[2], 16))] = int(p[3])
        elif p[0] == 'ent':
            ent[int(p[1])] = int(p[2])
        elif p[0] == 'out':
            outs[(int(p[1]), p[2])] = (ast.literal_eval(p[3]), ast.literal_eval(p[4]))
        elif p[0] == 'opf':
            ops.setdefault((int(p[1]), int(p[2])), {})[p[3]] = tuple(ast.literal_eval(x) for x in p[4:7])
    R = Rom(words, rows, tails, regs, classes, dec, ent, outs, ops)
    m2.DECODE, m2.ENTRY, m2.CLASSES = R.dec, R.ent, R.classes      # (the bus unit's decoder and entry select)
    return R


def rom_rows():
    """[(keys, words, tail)]: each distinct row of RUN once (keys = the (length, signature) pairs that run it), sorted;
    the row number is the index (the decode table's row)"""
    by = {}
    for k, (words, tail) in RUN.items():
        by.setdefault(id(words), [words, tail, []])[2].append(k)
    for ws, tl, ks in by.values():
        for k in ks:
            if k[0] == 0 and FIELDS[k][0] is not ws:
                raise SystemExit(f'm3: the entry row {k} has a way out for a request (XIT): not built')
    return sorted(((sorted(ks), ws, tl) for ws, tl, ks in by.values()), key=lambda r: (r[0][0][0], r[0][0][1]))


def write_rom(f):
    """the micro-ROM table (`ucode.py rom`): value tables per field, the tails, per row its words (field indices) and
    branch words (kind, condition, absolute target)"""
    rs = rom_rows()
    ents = [assemble(ws) for _, ws, _ in rs]
    real = [e[1] for es in ents for e in es if e[0] == 'w']
    vals = {fd: sorted({repr(wd[fd]) for wd in real}) for fd in ROMFIELDS}
    tails = sorted({repr(tl) for _, _, tl in rs})
    print(f'# the micro-ROM (generated by hdl/upd78312/machine/m3.py write_rom from the field rows; `ucode.py rom`) '
          f'{_rom_key()}', file=f)
    for fd in ROMFIELDS:
        print('\t'.join(['field', fd] + vals[fd]), file=f)
    print('\t'.join(['tails'] + tails), file=f)
    dec, ent, classes = decode_table()
    num = {k: i for i, k in enumerate(classes)}
    for i, k in enumerate(classes):
        print(f'cls\t{i}\t{k!r}', file=f)
    addr = 0
    for (ks, _, tl), es in zip(rs, ents):
        base = addr
        print(f'row\t{base}\t{base + len(es)}\t{tails.index(repr(tl))}\t{ks!r}', file=f)
        for e in es:
            if e[0] == 'w':
                print('\t'.join(['w', str(addr)] + [str(vals[fd].index(repr(e[1][fd]))) for fd in ROMFIELDS]), file=f)
            else:
                tg = -1 if e[2] is None else base + (len(es) if e[2] == 'END' else e[2])
                print(f'b\t{addr}\t{e[0]}\t{e[1]!r}\t{tg}', file=f)
            addr += 1
    for (k, i), v in regfields().items():
        print(f'reg\t{num[k]}\t{i}\t{v!r}', file=f)
    for (b0, b1), k in sorted(dec.items(), key=lambda e: (e[0][0], -1 if e[0][1] is None else e[0][1])):
        print(f'dec\t{b0:02X}\t{"--" if b1 is None else f"{b1:02X}"}\t{num[k]}', file=f)
    for code, k in sorted(ent.items()):
        print(f'ent\t{code}\t{num[k]}', file=f)
    for (k, name), (bits, tab) in sorted(decfields().items(), key=lambda e: (num[e[0][0]], e[0][1])):
        print(f'out\t{num[k]}\t{name}\t{bits!r}\t{tab!r}', file=f)
    for (k, i), spec in sorted(opfields().items(), key=lambda e: (num[e[0][0]], e[0][1])):
        for nm, (fm, bits, tab) in spec.items():
            print(f'opf\t{num[k]}\t{i}\t{nm}\t{fm!r}\t{bits!r}\t{tab!r}', file=f)


def entry_name(code):
    """the entry row a request's kind code selects (m2.ENT_*: INT 0, INT TPF 1, INT CS 2, STBY 3; a transfer 8 +
    16-bit 4 + out 2 + kept 1): the name of its field row, for the table's construction"""
    if code & m2.ENT_MS:
        return f'MS {16 if code & 4 else 8} {"out" if code & 2 else "in"} {"kept" if code & 1 else "inc"}'
    return ('INT', 'INT TPF', 'INT CS', 'STBY')[code]


def decode_table():
    """the decode from opcode bytes (generated; m2.Insn.key over every first byte, and every second byte behind a
    page byte): {(b0, b1 or None): (length, signature)}, the entries {kind code: (0, name)}, and the decode classes:
    every (length, signature) the decode or the rows have, sorted (the class number is the index)"""
    dec = {}
    for b0 in range(256):
        for b1 in (range(256) if m1.is_page(b0) else (None,)):
            I = m2.Insn([b0], 0, False)
            try:
                I.key(b1)
            except KeyError:
                continue
            dec[(b0, b1)] = (I.n, I.sig)
    ent = {c: (0, entry_name(c)) for c in list(range(4)) + list(range(8, 16)) if (0, entry_name(c)) in RUN}
    classes = sorted(set(dec.values()) | set(RUN) | set(ent.values()) | {v[:2] for v in m1.table()[0].values()})
    return dec, ent, classes


def decfields():
    """the decode outputs (generated from the decoder reference, m1.table / m1.mnemonics): {((length,
    signature), name): (the opcode bits it reads as (byte, bit) pairs, {bit pattern: value})}: the fewest bits of
    bytes 0 and 1 that give the value for every encoding of the class (no output when the class has none; a one-bit
    output that is 0 is not listed: 0 where not listed). An entry's outputs are constants from its row name"""
    tab, _ = m1.table()
    mns = m1.mnemonics()
    by = {}
    for (b0, b1), (n, sig, ops) in tab.items():
        by.setdefault((n, sig), []).append(((b0, b1), mns[(b0, b1)], ops))
    for k in RUN:
        if k[0] == 0:
            by[k] = [((0, 0), '', [])]
    out = {}
    cand = [(j, p) for j in (0, 1) for p in range(8)]
    for k, es in sorted(by.items()):
        for name, fn in DECOUT.items():
            vals = [fn(mn, k[1], k[0], ops) for _, mn, ops in es]
            if all(v is None for v in vals) or (name in DECBITS and not any(vals)):
                continue
            if any(v is None for v in vals):
                raise SystemExit(f'm3.decfields: {name} is not an output of every encoding of {k}')
            for r in range(5):
                for S in itertools.combinations(cand, r):
                    m = {}
                    if all(m.setdefault(tuple(b[j] >> p & 1 for j, p in S), v) == v for (b, _, _), v in zip(es, vals)):
                        out[(k, name)] = (S, m)
                        break
                if (k, name) in out:
                    break
            else:
                raise SystemExit(f'm3.decfields: no opcode bits give {name} for {k}')
    bad = [k for (k, nm), (S, m) in out.items() if nm == 'pb' and IE in m.values() and k[1].split()[0] != 'EI']
    bad = [k for k in bad if k[1].split()[0] != 'DI']
    if bad:                                     # (EI's scan-counter clear is "bf = set on IE": no other row may set IE)
        raise SystemExit(f'm3.decfields: a PSW bit operation on IE other than EI / DI: {bad}')
    return out


def regfields():
    """the register operands from the opcode bits (generated from the decoder reference, m1.table): {((length,
    signature), operand index): (kind, the source of each bit of the register number: (byte, bit) or ('c', constant),
    the numbers whose register depends on RSS as a mask)}. Every encoding of the signature must give the same wiring,
    else no field is made"""
    tab, _ = m1.table()
    by = {}
    for (b0, b1), (n, sig, ops) in tab.items():
        for i, o in enumerate(ops):
            p = m2.parse(o)
            if p[0] in ('R8', 'R16'):
                by.setdefault(((n, sig), i), []).append(((b0, b1), p[1], p[2], p[0]))
    out = {}
    for k, es in sorted(by.items()):
        bits = []
        for kb in range(4):
            want = [num >> kb & 1 for _, num, _, _ in es]
            src = ('c', want[0]) if len(set(want)) == 1 else next(
                ((j, p) for j in (0, 1) for p in range(8) if all((b[j] >> p & 1) == x for (b, *_), x in zip(es, want))),
                None)
            bits.append(src)
        fl = {}
        if None in bits or len({kd for *_, kd in es}) > 1 or any(fl.setdefault(num, f) != f for _, num, f, _ in es):
            raise SystemExit(f'm3.regfields: no wiring for {k}')
        out[k] = (es[0][3], tuple(bits), sum(1 << num for num, f in fl.items() if f))
    return out


# ---- the operand former: every operand value from the instruction latch's bytes ----------------------
# A value is one former on one latch byte k (or the word at k, k+1), OR'ed with a table of at most five opcode bits of
# bytes 0 / 1 (a decode output): wiring, one gate for saddr's bit 8, nothing else. The relative target's addition is
# the ALU's (the rows' TA_PC / ADDJ): the former gives the sign-extended byte. Generated from the decoder reference
# (the emulator's decoder, m2.operands) on every encoding the machine's decode gives the class.
OPFORM = {
    'b': lambda bs, k, pre, pf: bs[k],                                  # byte k
    'w': lambda bs, k, pre, pf: bs[k] | bs[k + 1] << 8,                 # bytes k, k+1 (low first)
    'f': lambda bs, k, pre, pf: 0xff00 | bs[k],                         # sfr: FF00H + byte k
    # saddr (manual 10-71): bits 15 - 9 = 1, bit 8 = NOR(bits 7 - 5) of byte k; behind the 01 prefix an sfr (pf: the
    # class has a prefixed form)
    's': lambda bs, k, pre, pf: 0xfe00 | bs[k] | (0x100 if bs[k] < 0x20 or (pre and pf) else 0),
    'j': lambda bs, k, pre, pf: bs[k] | (0xff00 if bs[k] & 0x80 else 0),    # jdisp sign-extended (manual 10-63)
    'u': lambda bs, k, pre, pf: bs[k] & 0xdf | (bs[k] & 0x20) << 3,      # PUSHU / POPU's list: bit 5 names the PSW
}
OPFILLS = ((0x00, 0x00), (0xff, 0xff), (0x20, 0x34), (0x1f, 0x80), (0x7f, 0x01), (0xa5, 0x5a), (0xe0, 0x9c), (0x00, 0xff),
           (0xff, 0x00), (0x0f, 0xf0), (0x96, 0x69))     # (MOV STBC,#byte: the third byte the fourth one's complement)


def _op_parts(o):
    """the parts of a decoder operand the former forms: {part: value}; 'v' is the integer the formers make"""
    k = o[0]
    if k in ('IMM', 'MEM', 'TGT', 'LIST', 'RB'):
        return {'kind': k, 'v': o[1]}
    if k == 'IND':
        return {'kind': k, 'mode': o[1], 'base': o[2], 'v': o[3], 'idx': o[4]}
    if k == 'BIT':
        return {'kind': k, 'sp': o[1], ('reg' if o[1] == 'R8' else 'v'): o[2], 'bit': o[3], 'inv': o[4]}
    return {'kind': k}                                  # (R8 / R16: the register fields, regfields; SP, ALT)


def _op_samples():
    """{class: [(bytes, pre, ipc, [operand])]}: every encoding the machine's decode gives a class (bytes 0 / 1 in full,
    bytes 2, 3 with the fillings OPFILLS), with and without the 01 prefix, decoded by m2.Insn (the decoder reference:
    its operands as the datapath gets them; the relative targets made absolute at ipc)"""
    dec, _, _ = decode_table()
    want, got = [], {}
    pats = []
    for (b0, b1), k in dec.items():
        if k[1] == '01 prefix':
            continue
        n = k[0]
        for x in (range(256) if b1 is None else (b1,)):
            fills = OPFILLS if b1 is not None or x in (0x00, 0x1f, 0x20, 0x7f, 0x80, 0xff) else (OPFILLS[x % len(OPFILLS)],)
            for f in (fills if n > 2 else OPFILLS[:1]):
                bs = ([b0, x] + list(f))[:n] if n > 1 else [b0]
                for pre in (False, True):
                    pats.append((k, bs, pre, b1))
    real = m2.operands
    m2.operands = lambda bs: (want.append(bytes(bs).hex()), ('NOP', []))[1]     # (pass 1: the keys to decode)
    try:
        for k, bs, pre, b1 in pats:
            I = m2.Insn(list(bs), 0x1000, pre)
            I.key(b1)
            I.dec()
        keys = sorted(set(want) - set(m2._dc))
        if keys:
            out = subprocess.run([m2.DUMP, '--stdin'], input=''.join(' '.join(x[i:i + 2] for i in range(0, len(x), 2))
                                                                       + '\n' for x in keys),
                                 capture_output=True, text=True, check=True).stdout.splitlines()
            got = {x: o.split()[1:] for x, o in zip(keys, out)}

        def look(bs):
            x = bytes(bs).hex()
            o = got[x] if x in got else m2._dc[x]
            return o[0], [m2.parse(y) for y in o[1:]]
        m2.operands = look
        res = {}
        for k, bs, pre, b1 in pats:
            I = m2.Insn(list(bs), 0x1000, pre)
            I.key(b1)
            I.dec()
            if I.mn != 'ILLEGAL':                       # (an encoding the decoder reference has no instruction for)
                res.setdefault(k, []).append((bs, pre, I.op, I.next))
        return res
    finally:
        m2.operands = real


class _Tgt(tuple):
    """a target as (absolute, displacement from the next instruction's address): the generator's sample"""


def _fit_table(es, cand):
    """the fewest opcode bits (of cand) that give the value for every sample: (bits, {pattern: value}) or None"""
    for r in range(6):
        for S in itertools.combinations(cand, r):
            m = {}
            if all(m.setdefault(tuple(b[j] >> p & 1 for j, p in S), v) == v for b, v in es):
                return S, m
    return None


def opfields():
    """the operand former's table (generated from the decoder reference): {(class, operand): {part:
    (former, opcode bits, {pattern: value})}}, former None or (kind, byte k, prefix flag); a part's value is the
    former's output OR the table's (they never overlap: wiring). The parts: kind, v (an immediate, an address, a
    relative target's displacement, an index's displacement, a bit's byte), mode / base / idx (IND), sp / reg / bit /
    inv (BIT). R8 / R16 values are the register fields (regfields)."""
    out = {}
    for k, ss in sorted(_op_samples().items()):
        n = k[0]
        page = m1.is_page(ss[0][0][0])
        nops = {len(op) for _, _, op, _ in ss}
        if len(nops) != 1:
            raise SystemExit(f'm3.opfields: {k} has {nops} operands in its encodings')
        cand = [(0, p) for p in range(8)] + ([(1, p) for p in range(8)] if page else [])
        for i in range(nops.pop()):
            parts = {}
            for bs, pre, op, nxt in ss:
                o = op[i]
                for nm, v in _op_parts(o).items():
                    if o[0] == 'TGT' and nm == 'v':
                        v = _Tgt((v, (v - nxt) & 0xffff))   # (absolute; and as a displacement from the next address)
                    parts.setdefault(nm, []).append((bs, pre, v))
            spec = {}
            for nm, es in parts.items():
                tgt = isinstance(es[0][2], _Tgt)
                t = None if tgt else _fit_table([(b, v) for b, _, v in es], cand)
                fit = None if t is None else (None,) + t
                if fit is None and nm == 'v':
                    forms = [(f, j, pf) for j in range(1, n) for f in ('b', 'w', 's', 'f', 'j', 'u')
                             for pf in ((1, 0) if f == 's' else (0,)) if f != 'w' or j + 1 < n]
                    for f, j, pf in forms:
                        res = []
                        for b, p, v in es:
                            v = v[1] if tgt and f == 'j' else v[0] if tgt else v
                            fv = OPFORM[f](b, j, p, pf)
                            r = (v - fv) & 0xffff
                            if r & fv:
                                break
                            res.append((b, r))
                        else:
                            t = _fit_table(res, [c for c in cand if c[0] < j])
                            if t is not None:
                                fit = ((f, j, pf),) + t
                                break
                if fit is None:
                    raise SystemExit(f'm3.opfields: no former for {k} operand {i} part {nm}')
                spec[nm] = fit
            out[(k, i)] = spec
    return out


def placed(entries):
    """a variant's assembled words with absolute targets (base 0): what the sequencer runs for `m2.py pin`"""
    return [e if e[0] == 'w' else [e[0], e[1], len(entries) if e[2] == 'END' else e[2]] for e in entries]


ROM = None


def rom():
    global ROM
    if ROM is None:
        ROM = load_rom()
    return ROM


class Seq:
    """The sequencer: the micro-program counter UPC over the micro-ROM, the micro-branches, the
    pending C6 tail. One per machine (M.seq); m2.run drives it with the bus unit's protocol: next(seq) at a row's
    start gives the first word's bus request (a token), seq.send(read data) ends the word in hand and gives the next
    word's, StopIteration ends the row. The datapath's work of a word is done where the sequencer hands it over: a
    cycle word's (and a branch word's) when it is issued, a plain word's when it ends. The tail a row leaves (TAIL:
    the source / sink select, TREG: the file address it was resolved to, TPB: its port flag) is the transfer of the
    next row's first word (or of a page byte's state): that word makes no transfer of its own (C6)."""
    STATE = {'upc': 11, 'end': 11, 'tail': 3, 'treg': 8, 'tpb': 1, 'wpb': 1, 'busy': 1}   # (treg: file address 7 + width 1)
    WIRES = ('M', 'I', 'dp', 'words', 'rt', 'tI', 'tck', 'turns', 'out', 'left', 'nw')
    # M: the machine (memory, PSW, the controller, the bus unit's take); I: the instruction latches (opcode bytes,
    # decoded operands); dp: the datapath (TA, TB, L, D, DO, AD, BP, ZL, N, CO, T); words: the micro-ROM (or a pin
    # variant's words, `m2.py pin` / `hyp.py`); rt: the row's tail field (the micro-ROM's row table); tI, tck: the
    # previous row's instruction latch and checker, which the pending tail's transfer reads in the next row's first
    # word (the latch holds the old bytes through that word: C4); turns / out / left: what checked() compares with m1 (no hardware); nw: the words run
    # in the row (the datapath's limit checks only: "the word that loaded AD", C6's first word; no hardware)

    def __init__(self, M):
        self.M = M
        self.I = self.words = self.tI = self.tck = self.rt = None
        self.dp = M.dp
        self.upc = self.end = 0
        self.tail = self.treg = None
        self.tpb = self.wpb = self.busy = False
        self.turns, self.out, self.left, self.nw = 0, None, False, 0

    def start(self, I, words, base, end, rt):
        """a new row: UPC <- its entry address (from the decode); RBL <- the PSW's bank bits"""
        M = self.M
        self.I, self.words, self.upc, self.end, self.rt = I, words, base, end, rt
        self.dp.start(I)
        M.rbl = None if NO_RBL else M.psw >> 12 & 7
        self.wpb = self.busy = False
        self.turns, self.out, self.left, self.nw = 0, None, False, 0
        return self

    def __iter__(self):
        return self

    def __next__(self):
        return self._guard(self._issue)

    def send(self, rval):
        return self._guard(self.clock, rval)

    def _guard(self, fn, *a):
        try:
            return fn(*a)
        except (IndexError, TypeError):
            if self.I.full:
                raise
            raise Limit(f'{self.I.sig}: an operand is used before its byte is taken')

    def dec(self):
        self.I.dec(self.M.peek(self.I.n), partial=True)     # decode per byte: with the bytes that are there

    def page(self):
        """a page byte's state (the first state of the instruction behind it): the pending tail is its transfer"""
        self.flush()

    def flush(self):
        """the pending tail's transfer, in the first state of the next row (TAIL / TREG / TPB)"""
        if self.tail is None:
            return
        dp, x = self.dp, self.tail
        I, ck = dp.I, dp.ck
        dp.I, dp.ck = self.tI, self.tck                # (the previous row's latch and checker for this one transfer)
        try:
            if dp.reg(x[1]) != self.treg:
                raise Limit(f'{dp.I.sig}: the tail\'s register changed between its row and the next row\'s first word')
            dp.state(w(x=x), port_busy=self.tpb, tail=True)
        finally:
            dp.I, dp.ck = I, ck
        self.tail = self.tI = self.tck = self.treg = None

    def _issue(self):
        """UPC through the branch words to the next word with a state; its bus request (None: the row ends)"""
        M, I, dp = self.M, self.I, self.dp
        while True:
            if self.upc == self.end:
                return self._row_end()
            e = self.words[self.upc]
            if e[0] != 'w':
                kind, cond, tgt = e
                nxt = self.upc + 1
                if kind == '?':
                    self.dec()
                    taken = dp.cond(cond)
                    _note(M, 'decisions', bool(taken))
                    nxt = nxt if taken else tgt
                elif kind == 'if':
                    nxt = nxt if dp.cond(cond) else tgt
                elif kind in ('/', 'jmp'):
                    nxt = tgt
                elif kind == 'turn':
                    self.turns += 1
                    nxt = tgt
                elif kind == 'exit':
                    if dp.cond(cond):
                        self.out = cond
                        nxt = tgt
                elif kind == 'xit':
                    if M.ic is not None and M.ic.request() is not None:
                        _note(M, 'xits', True)
                        self.left = True
                        return ('J', I.ipc)             # the branch word to the string's own address
                self.upc = nxt
                continue
            wd = e[1]
            tok = self._pre(wd)
            if tok is not None:
                return tok
            self._post(wd, None)                        # (Jf: the second state of J, no request of its own)
            self.upc += 1

    def clock(self, rval):
        """the word in hand ends in this state (rval: a read's data): its work, then UPC + 1 and the next request"""
        e = self.words[self.upc] if self.upc < self.end else None
        if self.left:                                   # (the string's way out: the row ends, no tail)
            raise StopIteration
        self._post(e[1], rval)
        self.upc += 1
        r = self._issue()
        if r is None:
            raise StopIteration
        return r

    def _row_end(self):
        """the row's last word has ended: TAIL / TREG / TPB for the next row's first word"""
        M, I, dp = self.M, self.I, self.dp
        tail = self.rt
        if tail:
            self.dec()
            M.rbl = None if NO_RBL else M.psw >> 12 & 7
            self.tI, self.tck, self.tail, self.tpb = I, dp.ck, tail, self.wpb
            self.treg = dp.reg(tail[1])
        M.rbl = None
        return None

    def _pre(self, wd):
        """a word is issued: the bus request it makes (and, for a cycle or branch word, its datapath work now)"""
        M, I, dp = self.M, self.I, self.dp
        b = wd['bus']
        kind = b if isinstance(b, str) else b[0] if b else None
        self.busy, self.wpb = self.wpb, False
        if wd['stop']:
            M.stop_mark = True
        if kind == 'jt':                                # the table's address: formed by the bus unit from the opcode
            self.dec()
            if I.n == 0:                                # an entry with TPF = 1: the table word of its vector
                return ('j', dp.VEC)
            return ('j', dp.opval(dp.ops_of('IND')[0]) | (0x8000 if M.mem[0xff4e] & 2 else 0))
        if kind == 'Jf':
            return None
        if kind in ('J', 'j'):
            self.dec()
            if 'SPC' not in dp.ck.loaded or dp.ck.SPC_word >= self.nw:
                raise Limit(f'{I.sig}: the branch word before the target is in SPC (its first state has it on the pins)')
            return (kind, dp.SPC & 0xffff)
        if kind in ('Ra', 'Wa'):
            if wd['k']:
                M.take_now(wd['k'])
                dp.ck.taken = max(dp.ck.taken, wd['k'])
            self.dec()
            if A1 and b[1] == 'AD' and dp.ck.AD_word is not None and dp.ck.AD_word >= self.nw:
                raise Limit(f'{I.sig}: a cycle with the address latch in the state it is loaded (A1)')
            dp.ck.word = self.nw
            if self.nw == 0:
                self.flush()
            dp.state(wd, first=self.nw == 0, port_busy=self.busy)  # (the state's transfer may load AD)
            a, n = dp.addr(b[1])
            if dp.ck.pre is not None and dp.ck.pre != (a, n):
                raise Limit(f'{I.sig}: the cycle has another address than its doubled first state had')
            dp.ck.pre = None
            dp.CA, dp.CN = a, int(n == 2)
            if kind == 'Ra':
                return ('R', a, n)
            if 'DO' not in dp.ck.loaded:
                raise Limit(f'{I.sig}: a write cycle without data in DO')
            dp.WV = dp.DO if len(b) < 3 else dp.DO >> 8 & 0xff if b[2] == 'H' else dp.DO & 0xff
            return ('W', a, dp.WV, n)
        return ('B', 0) if wd['dbl'] else ('A', 0) if wd['ack'] else ('-', wd['k'], wd['keep'])

    def _post(self, wd, rval):
        """the word in hand ends: the rest of its work (a read's data, a plain word's transfer and pass)"""
        M, I, dp = self.M, self.I, self.dp
        b = wd['bus']
        kind = b if isinstance(b, str) else b[0] if b else None
        if kind in ('jt', 'Jf', 'J', 'j'):
            dp.ck.word = self.nw
            dp.state(wd, port_busy=self.busy)
        elif kind == 'Ra':
            a, n = dp.CA, 1 + dp.CN
            dp.D = psw_read(M, I, dp, a, n, rval)
            dp.ck.loaded.add('D')
            if DLOG:
                _dlog_cycle(M, I, 'R', a, n, dp.D)
            if b[1] == 'AD' and not dp.DLR and dl_loads(a, 'R'):   # DL (q55): a cycle addressed through AD loads
                dp.DL, dp.DLR = dp.D & 0xff, 1          # the latch the unanswered PSW read returns high
            self.upc += 1
            self.nw += 1
            rd = self.words[self.upc]
            if rd[0] != 'w' or rd[1]['bus'] != 'Rd':
                raise Limit(f'{I.sig}: a read cycle without its data state')
            dp.ck.word = self.nw
            dp.state(rd[1], port_busy=0xfe00 <= a < 0xff00)
        elif kind == 'Wa':
            a, n = dp.CA, 1 + dp.CN
            if DLOG:
                _dlog_cycle(M, I, 'W', a, n, dp.WV)
            if (b[1] == 'AD' or DL_SRC == 'stores') and dl_loads(a, 'W') and not (DL_SRC == 'reads' and dp.DLR):
                dp.DL = dp.WV & 0xff                    # DL: ... and every write so addressed (its last byte)
            self.wpb = 0xfe00 <= a < 0xff00
        else:
            if wd['k'] == 'T':
                dp.ck.taken = I.n + 2
            elif wd['k'] and not wd['keep']:
                dp.ck.taken = max(dp.ck.taken, wd['k'])
            if wd['x'] or wd['alu'] or wd['bit'] or wd['dbl']:
                self.dec()                              # (with the bytes that are there: an operand whose byte is
            if wd['dbl']:                               # missing raises Limit when a word uses it)
                self._doubled()
            dp.ck.word = self.nw
            if self.nw == 0:
                if wd['stby'] and wd['x'] and self.tail is not None:
                    raise Limit(f'{I.sig}: a first word with a transfer of its own while a tail is pending (C6)')
                self.flush()
            dp.state(wd, first=self.nw == 0 and not wd['stby'], port_busy=self.busy)
        self.nw += 1

    def _doubled(self):
        """a doubled first state: the cycle behind it (the next word with a cycle start) must have its address now"""
        I, dp = self.I, self.dp
        j = self.upc + 1
        while j < self.end and (self.words[j][0] != 'w' or self.words[j][1]['dbl']):
            j += 1
        nx = self.words[j][1] if j < self.end and self.words[j][0] == 'w' else None
        nb = nx['bus'] if nx else None
        if not isinstance(nb, tuple) or nb[0] not in ('Ra', 'Wa'):
            raise Limit(f'{I.sig}: a doubled first state without a cycle start behind it')
        if nx['k'] or self.words[self.upc][1]['k']:
            raise Limit(f'{I.sig}: a doubled first state before the address bytes are taken')
        if nb[1] == 'AD' and (dp.ck.AD_word is None or dp.ck.AD_word >= self.nw):
            raise Limit(f'{I.sig}: a doubled first state before the address latch is loaded')
        if not I.full:
            raise Limit(f'{I.sig}: a doubled first state before the instruction\'s bytes are there')
        pre = dp.addr(nb[1])
        if dp.ck.pre is not None and dp.ck.pre != pre:
            raise Limit(f'{I.sig}: the address changes between two doubled states')
        dp.ck.pre = pre


def _dlog_cycle(M, I, kind, a, n, v):
    _dlog(M, (M.t, I.ipc, I.sig, kind, a, n, v))


def _note(M, what, v):
    """the diagnostic logs of the run (M.decisions, M.xits) with the state they happened in (no part of a block)"""
    getattr(M, what).append((M.t, v) if what == 'decisions' else M.t)


_program = m2.program


NOT_RUN = set()                     # row variants of `m2.py pin` / `hyp.py try` that cannot be built from the fields


def variant(key, row):
    """the field words of a row for a variant of its tokens (`m2.py pin`, `hyp.py try`): the same words with a job in
    the same order, and words without a job put in or taken out of the runs of plain '-' between them (a loop
    row: in front of the loop). None: the variant cannot be built from the field row: it has other words with a
    job, or a run would lose a word that has one. Every variant of a row that has fields runs from the fields"""
    words, tail = FIELDS[key]
    at = [i for i, wd in enumerate(words) if wd['mark'] == 'loop']
    if bool(at) != ('*' in row):
        return None
    front, rest = (words[:at[0]], words[at[0]:]) if at else (list(words), [])
    want = row[:row.index('*')] if at else list(row)
    groups = []                                     # (token, the words it stands for: a read cycle has two)
    for wd in front:
        tk = tokens([wd])
        if tk:
            groups.append((tk[0], [wd]))
        elif groups:
            groups[-1][1].append(wd)
        else:
            return None

    def runs(toks):
        jobs, counts, n = [], [], 0
        for t in toks:
            if t == '-':
                n += 1
            else:
                jobs.append(t)
                counts.append(n)
                n = 0
        return jobs, counts + [n]
    jh, ch = runs([g[0] for g in groups])
    jw, cw = runs(want)
    if jh != jw:
        return None
    out, gi = [], 0
    for i, n in enumerate(ch):
        ws = [wd for _, g in groups[gi:gi + n] for wd in g]
        gi += n
        d = cw[i] - n
        if d < 0:
            gaps = [k for k, wd in enumerate(ws) if wd['gap']]
            if len(gaps) < -d:
                return None
            for k in reversed(gaps[:-d]):
                del ws[k]
        out += ws + [GAP] * max(d, 0)
        if i < len(jh):
            out += groups[gi][1]
            gi += 1
    return out + rest


def program(M, I):
    """m2's dispatcher with the field rows in front: an instruction whose decode class has a row runs from the
    micro-ROM (the row from the class the opcode bytes select); a row the testbench changed (bench_row) from its
    variant"""
    R = rom()
    if I.cls not in R.rows or not getattr(M, 'use_fields', True):
        return _program(M, I)
    M.fielded.add(M.t)
    sq = bench_row(M, I)
    return sq if sq is not None else checked(M, I, M.seq.start(I, R.words, *R.rows[I.cls]))


def bench_row(M, I):
    """the testbench's changed row (`m2.py pin`, hyp.py: m1.ROWS changed by name), built from the field row; None:
    the row as the micro-ROM has it (the checker's side, keyed by the row's name)"""
    key = (I.n, I.sig)
    if key not in FIELDS or TOKENS[key] == m1.ROWS[key][0]:
        return None
    vw = variant(key, m1.ROWS[key][0])
    if vw is None:
        NOT_RUN.add(' '.join(m1.ROWS[key][0]))
        raise m2.Stop(f'{I.sig}: the variant {" ".join(m1.ROWS[key][0])} cannot be built from the field row '
                      f'(other words with a job, or a word with a job dropped)')
    pw = placed(assemble(vw))
    sq = M.seq.start(I, pw, 0, len(pw), FIELDS[key][1])
    return checked(M, I, sq) if '*' in m1.ROWS[key][0] else sq


def checked(M, I, gen):
    """a row with a loop: the words the fields ran must be the words m1 has for it (m1.expand: from the list byte,
    or from the number of elements the fields went through), else the run stops. (The sequencer is driven with
    next() at a row's start and send() for every word's end: `yield from` would turn send(None) into next())"""
    row = m1.ROWS[(I.n, I.sig)][0]
    if '*' not in row:
        return gen
    return _checked(M, I, gen, row)


def _checked(M, I, gen, row):
    got, val = [], None
    try:
        while True:
            tok = gen.send(val) if got else next(gen)
            got.append(tok[0])
            val = yield tok
    except StopIteration:
        pass
    sq = M.seq
    if sq.left:                                         # left for a request (XIT): m1 has no such row to compare with
        return
    mn = I.sig.split()[0]
    count = (sq.turns + 1, sq.out == 'end') if mn.startswith('CMP') else sq.turns + 1
    want = [m1.word(t)[0] for t in row[:row.index('*')] + m1.expand(I.sig, I.b, count)]
    if got != want:
        raise m2.Stop(f'{I.sig}: the fields ran {" ".join(got)}, m1 has {" ".join(want)}')


m2.program = program
# m1's rows are these rows as tokens (a view): a field row that reads otherwise is an error here, not a second machine
_bad = [k for k in FIELDS if k not in m1.ROWS or TOKENS.get(k) != m1.ROWS[k][0]] + [k for k in m1.ROWS if k not in FIELDS]
if _bad:
    raise SystemExit(f'm3.py: field rows and m1.ROWS differ for {_bad[:6]}')


def entry(M, I):
    """an entry: the field row of its kind code (INT, INT TPF, INT CS, STBY; a macro-service transfer's: m2.ENT_MS)"""
    M.fielded.add(M.t)
    if I.kind & m2.ENT_MS:
        M.transfers.append((M.t, I.sig))
    elif I.kind != m2.ENT_STBY:
        M.entries.append((M.t, I.sig, M.dp.VEC))
    R = rom()
    return M.seq.start(I, R.words, *R.rows[I.cls])


m2.entry = entry
rom()                               # (the micro-ROM read once at import: made again here if m1.py - m3.py changed)
_init = m2.Machine.__init__


def _machine_init(self, phase=0, fill=0):
    _init(self, phase, fill)
    self.fielded = set()
    self.dp = Datapath(self)        # the datapath (one per machine: its latches keep what they hold across rows)
    self.seq = Seq(self)            # the sequencer (one per machine: the pending tail lives across rows)
    self.decisions = []             # (state, taken) of every branch decision the fields made
    self.xits = []                  # states in which a string found a request and left (XIT)
    self.entries = []               # (state of the first word, row, vector address) of every entry
    self.transfers = []             # (state of the first word, row) of every macro-service transfer


m2.Machine.__init__ = _machine_init


# ---- the minimum the limits allow --------------------------------------------------------------------------------------
class Last(dict):
    """the latest job of a kind. In a part of a loop (inner) a job of an earlier part is not in the search: a
    missing entry then puts no constraint (-1: the job lies before the part)"""
    inner = False

    def __getitem__(self, k):
        if k not in self and self.inner:
            return -1
        return dict.__getitem__(self, k)


def jobs_of(words, tail, pair=False, nospec=False, inner=False):
    """the row's jobs with their order constraints: [(kind, min state, ram, tailable, wd)], [(later, earlier, offset,
    exact)]. A word marked gap contributes nothing; a doubled first state (dbl) is no job by itself (only its
    transfer is). inner: the words are a part of a loop (one way through its body, or the words behind it): C6
    does not apply to their first word, and what earlier parts loaded is there."""
    flat, dec_at = [], {}                               # the words; decisions in front of word index
    for wd in words:
        if wd['mark']:
            if wd.get('cond'):
                dec_at.setdefault(len(flat), []).append(wd['cond'])
            continue
        flat.append(wd if not (nospec and wd['spec']) else w(k=wd['k'], keep=wd['keep']))
    words = flat
    first_k = words[0]['k'] if words else 0
    lo0 = 1 if inner else 2                             # the first state that can make a transfer or a pass
    seq = [(s + 1, wd) for s, wd in enumerate(words)] + ([(len(words) + 1, w(x=tail))] if tail else [])
    after = None                                        # the job that makes the condition known
    latch = max([s for s, wd in seq if wd['k'] and wd['k'] != 'T' and not wd['bus']] or [0])   # the operand bytes are there after it
    jobs, cons = [], []
    last = Last()                                       # the latest job of a kind / loading a register
    last.inner = inner
    lat = {}                                            # 'AD' / 'DO' -> states its latest load needs before its use
    pend = []                                           # (cycle job, 'AD'): constraints on a load in the same word

    made = lambda src: 0 if src in ('D', 'SP', 'PC', 'QT') else 2      # H2: states from the address word
    dpend = []                                          # H2: doubled states waiting for their cycle

    def add(kind, lo, ram=False, tailable=False, wd=None):
        jobs.append([kind, lo, ram, tailable, wd])
        if H2 and kind in ('Ra', 'Wa', 'F') and dpend:  # the cycle starts in the state behind its doubled state
            cons.append((len(jobs) - 1, dpend[-1], 1, True))
            dpend.clear()
        if after is not None and after >= 0:            # a word of one outcome: not before the condition is known
            cons.append((len(jobs) - 1, after, 1, False))
        return len(jobs) - 1

    uses_bytes = lambda wd: wd['x'] and wd['x'][0] in ('I', 'PC', 'JD', 'TG')
    for s, wd in seq:
        for c in dec_at.get(s - 1, []):                 # a decision in front of this word
            made_by = last.get('b') if c == 'T' else None if c in ('cc', 'end') else last.get('z' if c in ('z', 'nz') else 'p')
            after = made_by if made_by is not None else after
        b = wd['bus']
        kind = b if isinstance(b, str) else b[0] if b else None
        if H2 and (wd['dbl'] or kind in ('J', 'j')):    # the doubled first state: a job in front of its cycle
            j = add('d', 2)
            if dpend:
                cons.append((j, dpend[-1], 1, True))
            nxt = [x for x in words[s:] if not x['dbl']][:1]
            nb = nxt[0]['bus'] if nxt and not kind else None
            what = 'SPC' if kind else 'AD' if isinstance(nb, tuple) and nb[1] == 'AD' else None
            if what and what in last:
                cons.append((j, last[what], lat.get(what, 0), False))
            dpend.append(j)
            if kind == 'j':
                dpend.clear()
                last['jd'] = j
        if kind == 'jt':                                # the branch to a table the bus unit addresses by itself: a job,
            last['SPC'] = last['jd'] = add('jt', lo0)   # and the place the target word's fetches go to
        if wd['ack']:                                   # the state with the bus for the interrupt controller: a job
            last['ack'] = add('ack', lo0)
        if wd['k'] == 'T':                              # the target word: fetched from SPC's address, one word at least
            j = add('T', latch + 1)
            cons.append((j, last['SPC'], lat.get('SPC', 0), False))
            if H2:
                cons.append((j, last['jd'], 1, False))
            last['T'] = j
        if kind == 'Jf':                                # the target fetch: with SPC loaded, behind a running cycle
            j = add('F', latch + 1)
            cons.append((j, last['SPC'], lat.get('SPC', 0), False))
            for c in ('Rd', 'Wa'):
                if c in last:
                    cons.append((j, last[c], CYCLE[c], False))
            last['F'] = j
        if kind == 'Ra':
            j = add('Ra', latch + 1)
            for c in ('Rd', 'Wa', 'F'):
                if c in last:
                    cons.append((j, last[c], CYCLE[c], False))
            if b[1] == 'AD':                            # A1: not in the state that loads the address latch
                pend.append((j, 'AD'))
            last['Ra'] = j
        elif kind == 'Rd':
            j = add('Rd', 2, ram=True)
            cons.append((j, last['Ra'], 1, True))
            last['Rd'] = j
        if wd['x']:
            src, sinks = wd['x'][0], wd['x'][1:]
            ram = src[0] == 'R' or any(x[0] == 'R' for x in sinks)
            j = add('x', max(lo0, latch + 1 if uses_bytes(wd) else lo0), ram,
                    src in ('L', 'D', 'I', 'BP') and len(sinks) == 1 and sinks[0][0] == 'R', wd)
            if src == 'L':
                cons.append((j, last['p'], 1, False))
                last['Lx'] = j
            if src == 'D':
                cons.append((j, last['Rd'], 0, False))
            regs = ['PC' if x in ('PCL', 'PCH') else x for x in (src,) + sinks]
            for r in [x for x in regs if x[0] == 'R' or x == 'PC']:    # accesses to one register keep their order
                if r in last:
                    cons.append((j, last[r], 1, False))
                last[r] = j
            if src == 'Q' and 'Qw' in last:             # Q as the last step left it: from the next state on
                cons.append((j, last['Qw'], 1, False))
            if 'Q' in sinks and 'Qx' in last:           # not before Q's old value has been transferred out
                cons.append((j, last['Qx'], 1, False))
            if src == 'Q':
                last['Qx'] = j
            for t in ('TA', 'TB', 'Q'):
                if t in sinks:
                    if ('use', t) in last:                         # not before the pass that used the old value
                        cons.append((j, last[('use', t)], 1, False))
                    last[t] = j
            if 'DO' in sinks:
                last['DO'] = j
                lat['DO'] = 0 if HAND_DATA is None or src == 'D' else HAND_DATA - 1
            if 'AD' in sinks:
                last['AD'] = j
                lat['AD'] = made(src) if H2 else A1 if HAND is None or src == 'D' else HAND
            if 'BP' in sinks:
                last['BP'] = j
            if 'SPC' in sinks:
                last['SPC'] = j
                lat['SPC'] = made(src) if H2 else 0
            if src == 'QT':
                cons.append((j, last['T'], 1, False))
            if src == 'SP':                             # behind a count down (push), before a count up (pop)
                if 'sdec' in last:
                    cons.append((j, last['sdec'], 1, False))
                if 'sinc' in last:
                    cons.append((j, last['sinc'], 1, False))
                last['SPx'] = j
            if src == 'BP':                             # the changed byte: from the state after the bit operation
                cons.append((j, last['b'], 1, False))
            if pair:                                    # an 8-bit data bus: the second byte is a transfer of its own
                jobs[j][3] = False
                j2 = add('x', jobs[j][1], ram, src in ('L', 'D', 'I', 'BP') and len(sinks) == 1 and sinks[0][0] == 'R', wd)
                cons.extend([(j2, e, off, ex) for jj, e, off, ex in cons if jj == j] + [(j2, j, 1, False)])
                for key in [key for key, v in last.items() if v == j]:
                    last[key] = j2
        if kind == 'Wa':
            j = add('Wa', latch + 1)
            if b[1] == 'AD':
                cons.append((j, last['AD'], lat.get('AD', 0), False))
            for c in ('Rd', 'Wa', 'F'):
                if c in last:
                    cons.append((j, last[c], CYCLE[c], False))
            if 'DO' in last:
                cons.append((j, last['DO'], lat.get('DO', 0), False))
            last['Wa'] = j
        if wd['alu']:
            fn, part, _ = wd['alu']
            j = add('p', lo0, wd=wd)
            for t in {'pa': ['TA'], 'pb': ['TB'], 'sl': ['TB'], 'sr': ['TB'], 'op': ['TA', 'TB'], 'add': ['TA', 'TB'],
                      'cmp': ['TA', 'TB'], 'sh': ['TB'], 'd4m': ['TA', 'TB'], 'd4a': ['TA', 'TB'],
                      'ms': ['TA', 'TB', 'Q'], 'ds': ['TA', 'TB', 'Q']}.get(fn, ['TA']):
                if t in last:
                    cons.append((j, last[t], 0, False))
                last[('use', t)] = j
            if 'p' in last:
                cons.append((j, last['p'], 1, False))
            if 'Lx' in last and last['Lx'] > last.get('p', -1):    # L is not overwritten before it was transferred
                cons.append((j, last['Lx'], 0, False))
            last['p'] = j
            if fn in ('ms', 'ds'):
                last['Qw'] = j
            if wd['z']:
                last['z'] = j
            if wd['ad']:
                last['AD'] = j
                lat['AD'] = 2 if H2 else A1 if HAND is None else HAND
            if wd['spc']:
                last['SPC'] = j
                lat['SPC'] = 2 if H2 else 0
        if wd['bit']:
            j = add('b', 2 if first_k == 2 else max(1, latch + 1))    # (the bit field: in the second byte)
            if 'BP' in last and wd['bit'] is not True:  # in or after the state that loads BP (transfer first)
                cons.append((j, last['BP'], 0, False))
            last['b'] = j
        if wd['n'] is not None:                         # the list counter: one count per state
            j = add('n', 1)
            if 'n' in last:
                cons.append((j, last['n'], 1, False))
            for r in ('RN', 'RNP', 'RNPL', 'RNPH'):     # the pair it names: accessed before it counts on
                if r in last:
                    cons.append((j, last[r], 0, False))
            last['n'] = j
        if wd['sp']:
            j = add('s', 1)
            for c in ('sdec', 'sinc'):
                if c in last:
                    cons.append((j, last[c], 1, False))
            if wd['sp'] == 'inc' and 'SPx' in last:
                cons.append((j, last['SPx'], 0, False))
            last['s' + wd['sp']] = j
        for j, what in pend:                            # (the word's transfer and pass come after its cycle start
            cons.append((j, last[what], lat.get(what, 0), False))    # in this loop, but an Ra word never loads AD itself)
        pend.clear()
    return jobs, cons, latch


CYCLE = {'Rd': 1, 'F': 1, 'Wa': 2}   # states from a cycle's job to the next cycle start: behind the data state of a
#                                      read, behind the start of a target fetch, behind the start of a write (an
#                                      internal RAM write is two states: the search counts with the shortest cycles)


TURN_BUDGET = 200000                # search nodes for two turns of a loop placed together (m3.py rows)


class Budget(Exception):
    """the search placed more jobs than it was given (need(..., budget=k))"""


def need(words, tail, pair=False, nospec=False, inner=False, more=False, budget=None):
    """the least number of words in which the row's jobs fit under C1-C7 (the byte latch stays where the chip has it).
    more: words of the same row follow this part (the words in front of a loop, one turn of it): nothing of it
    falls into a tail, and the data state of a write lies inside the part"""
    jobs, cons, latch = jobs_of(words, tail, pair, nospec, inner)
    if not jobs:
        return max(1, latch) if not inner else latch
    by = {}                                             # a constraint is tested when the later-placed of its two
    for c in cons:                                      # jobs is placed (jobs are placed in their order; a word's
        if c[1] >= 0:                                   # cycle start is listed before the transfer that loads AD)
            by.setdefault(max(c[0], c[1]), []).append(c)        # (-1: a job of an earlier part of the loop)

    # earliest state of each job from the order constraints (a fixed point: some constraints point forward in the
    # list); the latest for a tried length n in fits(). Both only cut the search: they follow from the constraints.
    asap = [jb[1] for jb in jobs]
    for _ in range(len(jobs) + 1):
        moved = False
        for l, e, off, _x in cons:
            if e >= 0 and asap[l] < asap[e] + off:
                asap[l], moved = asap[e] + off, True
        if not moved:
            break
    use_of = lambda jb: [k for k in (jb[0] if jb[0] in ('x', 'p', 's', 'n') else None, 'ram' if jb[2] else None) if k]

    def fits(n):
        st = [0] * len(jobs)
        alap = [n + 1 if jb[3] and not more else n - 1 if more and jb[0] == 'Wa' else n for jb in jobs]
        for _ in range(len(jobs) + 1):
            moved = False
            for l, e, off, _x in cons:
                if e >= 0 and alap[e] > alap[l] - off:
                    alap[e], moved = alap[l] - off, True
            if not moved:
                break
        if any(a > b for a, b in zip(asap, alap)):
            return False
        succ = {}                                       # constraints that a placed job puts on later jobs
        for l, e, off, _x in cons:
            if e >= 0 and l > e:
                succ.setdefault(e, []).append((l, off))
        kinds = {}                                      # per resource of one per state: the jobs that need it
        for x, jb in enumerate(jobs):
            for k in use_of(jb):
                kinds.setdefault(k, []).append(x)

        def room(j, cap, lb):
            """the jobs from j on that need a resource of one per state can still be given distinct free states
            in their windows [lb, alap] (earliest deadline first: exact for this relaxation, so a cut only)"""
            for k, js in kinds.items():
                rest = sorted((lb[x], alap[x]) for x in js if x >= j)
                if not rest:
                    continue
                h, t, i_ = [], rest[0][0], 0
                while i_ < len(rest) or h:
                    if not h and t < rest[i_][0]:
                        t = rest[i_][0]
                    while i_ < len(rest) and rest[i_][0] <= t:
                        heapq.heappush(h, rest[i_][1])
                        i_ += 1
                    if (t, k) in cap:
                        t += 1
                        continue
                    d = heapq.heappop(h)
                    if d < t:
                        return False
                    t += 1
            return True

        def place(j, cap, lb):
            if j == len(jobs):
                return True
            if budget is not None:
                spent[0] += 1
                if spent[0] > budget:
                    raise Budget()
            if not room(j, cap, lb):
                return False
            kind, lo, ram, tailable, _ = jobs[j]
            for s in range(max(lo, lb[j]), min(n + 1, alap[j]) + 1):
                if s == n + 1 and (not tailable or more):
                    break
                if more and kind == 'Wa' and s == n:
                    break
                at = lambda k: s if k == j else st[k]
                if any((at(l) != at(e) + off) if exact else (at(l) < at(e) + off) for l, e, off, exact in by.get(j, [])):
                    continue
                use = [(s, kind)] if kind in ('x', 'p', 's', 'n') else []
                if ram:
                    use.append((s, 'ram'))
                if kind == 'Wa':
                    use.append((s + 1, 'ram'))
                if s == n + 1:
                    use.append((s, 'tail'))
                if any(u in cap for u in use):
                    continue
                st[j] = s
                nlb = lb
                for l, off in succ.get(j, ()):
                    if nlb[l] < s + off:
                        if nlb is lb:
                            nlb = list(lb)
                        nlb[l] = s + off
                if any(nlb[l] > alap[l] for l, _ in succ.get(j, ())):
                    continue
                if place(j + 1, cap | set(use), nlb):
                    return True
            return False
        return place(0, frozenset(), list(asap))
    spent = [0]
    for n in range(max(0 if inner else 1, latch), len([wd for wd in words if not wd['mark']]) + 4):
        if fits(n):
            return n
    return None


COND = {'z': ('the list is empty / the count is 0', 'more to do'), 'lb': ('bit set', 'bit clear'), 'end': ('the condition ends it', None),
        'c0': ('the count is 0', None)}


def parts(words, tail):
    """a row with a loop as the parts the search can place: the words in front of the loop; every way through the
    body that goes round (per decision: both runs); for every way out, the body up to it and the words behind the
    loop. -> [(label, words, tail, inner, more words follow)]"""
    at = [i for i, wd in enumerate(words) if wd['mark'] == 'loop'][0]
    body, rest = words[at]['body'], words[at + 1:]
    mark = lambda c: dict(w(), mark='?', cond=c)
    out = [('in front of the loop', words[:at], None, False, True)]

    def ways(ws, head, label):
        for i, wd in enumerate(ws):
            if wd['mark'] == 'exit':
                end.append((label + [COND.get(wd['cond'], (wd['cond'],))[0]], head + [mark(wd['cond'])]))
                head = head + [mark(wd['cond'])]
            elif wd['mark'] == 'if':
                for run, nm in ((wd['a'], 0), (wd['b'], 1)):
                    ways(list(run) + ws[i + 1:], head + [mark(wd['cond'])], label + [COND[wd['cond']][nm]])
                return
            else:
                head = head + [wd]
        turn.append((label, head))
    turn, end = [], []
    ways(body, [], [])
    for label, ws in turn:
        out.append(('per turn' + (': ' + ', '.join(label) if label else ''), ws, None, True, True))
    for label, ws in end:
        out.append(('the end: ' + ', '.join(label), ws + rest, tail, True, False))
    return out


def show_rows(bytebus=False):
    seen = {}
    for key, (words, tail) in FIELDS.items():
        if (HAND is not None or H2) and key in HYP:             # the row as the hypothesis has it (same words on the bus)
            words, tail = HYP[key]
            assert tokens(words) == m1.ROWS[key][0]
        if SPALU and key in HYP_SP:
            words, tail = HYP_SP[key]
            assert tokens(words) == m1.ROWS[key][0]
        seen.setdefault(id(words), [words, tail, []])[2].append(key)
    tally = dict(own=0, min=0, longer=0, shorter=0)
    each = dict(own=0, min=0, longer=0, shorter=0)      # per outcome of a decision / per part of a loop
    print(f'{"row":34s} {"measured":16s} words  jobs  minimum  verdict')
    for allw, tail, keys in seen.values():
        pair = bytebus and any(k[1].split()[0] in ('MOVW', 'ALUW', 'CMPW', 'XCHW', 'INCW', 'DECW') for k in keys)
        names = ', '.join(sorted({k[1].strip() + ('' if k[0] > 1 else ' (1 byte)') for k in keys}))
        cond = any(wd['mark'] for wd in allw)
        worst = 'own'
        if any(wd['mark'] == 'loop' for wd in allw):    # a loop: each part placed by itself (C8 is for the whole row)
            ps = parts(allw, tail)
            front = ps[0][1]
            for label, pw, ptail, inner, more in ps + [('the whole row without a turn: ' + p[0].split(': ', 1)[1],
                                                         front + p[1], p[2], False, False)
                                                        for p in ps if p[0].startswith('the end')]:
                words = [wd for wd in pw if not wd['mark']]
                if label.startswith('per turn'):        # in a run of turns: what the second turn costs (a turn's
                    alone = need(pw, ptail, pair, inner=inner, more=more)    # jobs can share states with the next
                    try:                                # turn's); alone: placed by
                        jobs = need(pw * 2, ptail, pair, inner=inner, more=more, budget=TURN_BUDGET) - alone
                    except Budget:                      # (a workaround: two turns past the budget are judged alone)
                        jobs = alone
                        label += ' [two turns: not settled within the search budget; judged alone]'
                    #                                     itself. (Three turns can cost less again: a list's set bit
                    #                                     7 / 12 / 16; three long string turns take minutes to place)
                    label += f' (placed alone: {alone})'
                else:
                    jobs = need(pw, ptail, pair, inner=inner, more=more)
                if label.startswith('the whole row'):   # C8 holds for a whole row
                    jobs = max(3, jobs)
                n = len(words)
                gaps = [i + 1 for i, wd in enumerate(words) if wd['gap']]
                v = 'follows' if jobs == n else f'{n - jobs} more than the limits require' if n > jobs else \
                    f'SHORTER than the limits allow by {jobs - n}'
                if jobs < n and gaps:
                    v += f'; no job: word {", ".join(map(str, gaps[-(n - jobs):]))}'
                cls = 'shorter' if n < jobs else 'longer' if n > jobs else 'own'
                each[cls] += 1
                worst = max(worst, cls, key=['own', 'min', 'longer', 'shorter'].index)
                print(f'{names[:34]:34s} {label}\n{"":34s} {" ".join(tokens(words)):16s} {n:3d}   {jobs:3d}    {jobs:3d}     {v}')
            tally[worst] += 1
            continue
        for taken in ((True, False) if cond else (None,)):
            pw = path(allw, taken)                      # (the measured count is in states: J is two, R two)
            words = [wd for wd in pw if not wd['mark']]
            n, jobs = len(words), need(pw, tail if taken is not True else None, pair, nospec=taken is False)
            mn = max(3, jobs)                           # C8: no instruction is shorter than three states
            gaps = [i + 1 for i, wd in enumerate(words) if wd['gap']]
            bmark = [i + 1 for i, wd in enumerate(words) if wd['dbl'] or wd['bus'] in ('J', 'j')]
            v = 'follows' if mn == n else f'{n - mn} more than the limits require' if n > mn else \
                f'SHORTER than the limits allow by {mn - n}'
            if mn == n and jobs < 3:
                v += ' (the three-state minimum)'
            if mn < n and gaps:
                v += f'; no job: word {", ".join(map(str, gaps[-(n - mn):]))}'
            if bmark:
                v += f'; word {", ".join(map(str, bmark))}: the doubled first state of the cycle behind it'
            cls = 'shorter' if n < mn else 'longer' if n > mn else 'own' if jobs >= 3 else 'min'
            each[cls] += 1
            worst = max(worst, cls, key=['own', 'min', 'longer', 'shorter'].index)
            what = '' if taken is None else ' taken' if taken else ' not taken'
            print(f'{(names + what)[:34]:34s} {" ".join(tokens(words)):16s} {n:3d}   {jobs:3d}    {mn:3d}     {v}')
        tally[worst] += 1
        if len(names) > 30:
            print(f'    ({names})')
    print(f'{len(seen)} rows with fields: {tally["own"]} have the measured length from their own jobs, {tally["min"]} only '
          f'through the three-state minimum (C8), {tally["longer"]} are longer than the limits require, '
          f'{tally["shorter"]} are shorter than the limits allow; {len(FIELDS)} signatures with fields, '
          f'{len(m1.ROWS) - len(FIELDS)} signatures of m1 without')
    print(f'counted per outcome of a decision and per part of a loop ({sum(each.values())}): {each["own"]} own jobs, '
          f'{each["min"]} three-state minimum, {each["longer"]} longer, {each["shorter"]} shorter')


# ---- the words without a job, by their place ------------------
def places(words, inloop=False, behind_loop=False):
    """[(place tags, word)] for every word marked gap in a row (into the runs of a decision and the body of a loop).
    A word's place is read from its neighbours in the row as written: what the word before it did (a byte latch,
    a read's data state, a write's start, a pass, a transfer only) and what the word behind it does (a cycle, a
    doubled first state, a branch word, a transfer, a pass)"""
    out = []
    flat = []                                           # (word, after a decision, in a loop body, behind a loop)

    def walk(ws, loop, behind):
        dec = False
        for wd in ws:
            if wd['mark'] in ('?', '/', 'exit'):
                dec = True
                continue
            if wd['mark'] == 'if':
                walk(wd['a'], loop, behind)
                walk(wd['b'], loop, behind)
                continue
            if wd['mark'] == 'loop':
                walk(wd['body'], True, False)
                behind = True
                continue
            flat.append((wd, dec, loop, behind))
            dec = False
    walk(words, False, False)

    def what(wd):
        b = wd['bus']
        kind = b if isinstance(b, str) else b[0] if b else None
        if wd['dbl']:
            return 'doubled state'
        if kind in ('Ra', 'Wa'):
            return 'cycle start'
        if kind == 'Rd':
            return 'read data state'
        if kind in ('J', 'j', 'Jf'):
            return 'branch word'
        if wd['k'] and wd['k'] != 'T':
            return 'byte latch'
        if wd['gap']:
            return 'gap'
        if wd['alu']:
            return 'pass'
        if wd['x']:
            return 'transfer'
        if wd['bit'] or wd['sp'] or wd['n'] is not None:
            return 'counter / bit'
        return 'nothing (write data state)'
    for i, (wd, dec, loop, behind) in enumerate(flat):
        if not wd['gap']:
            continue
        j = i - 1
        while j >= 0 and flat[j][0]['gap']:
            j -= 1
        k = i + 1
        while k < len(flat) and flat[k][0]['gap']:
            k += 1
        before = 'row start' if j < 0 else 'the first word' if j == 0 and not flat[0][0]['k'] else what(flat[j][0])
        if j >= 0 and flat[j][0]['k'] and flat[j][0]['k'] != 'T' and before != 'byte latch':
            before += ' + byte latch'
        after = 'row end' if k >= len(flat) else what(flat[k][0])
        where = 'loop turn' if loop else 'behind a loop' if behind else 'behind a decision' if dec or any(
            x[1] for x in flat[j + 1:i + 1]) else 'straight'
        out.append(((before, after, where, i - j), wd))
    return out


def gaps():
    """the table of goal 3: every word without a job (gap) of every field row, by what is in front of it and what
    follows it"""
    seen = {}
    for key, (words, tail) in FIELDS.items():
        seen.setdefault(id(words), [words, []])[1].append(key)
    by = {}
    for words, keys in seen.values():
        name = sorted(k[1].strip() + ('' if k[0] > 1 else ' (1 byte)') for k in keys)[0] + \
            (f' (+{len(keys) - 1})' if len(keys) > 1 else '')
        for (before, after, where, run), _ in places(words):
            by.setdefault((before, after, where), []).append(name)
    print(f'{"in front of it":28s} {"behind it":26s} {"where":18s} words  rows')
    for (before, after, where), names in sorted(by.items(), key=lambda kv: -len(kv[1])):
        rows_ = sorted(set(names))
        print(f'{before:28s} {after:26s} {where:18s} {len(names):5d}  {len(rows_)}: {", ".join(rows_)[:400]}')
    print(f'{sum(len(v) for v in by.values())} words without a job in {len(seen)} field rows')


# ---- readings that are not field rows ------------------------------------------
def readings():
    """the least words of the shift place and of MULU under readings other than the field rows'"""
    sh = ('sh', 'b', True)

    def show(name, words, tail, measured):
        for label, pw, pt, inner, more in parts(words, tail):
            one = need(pw, pt, inner=inner, more=more)
            two = need(pw * 2, pt, inner=inner, more=more) - one if label.startswith('per turn') else None
            print(f'  {name:46s} {label:44s} {one:3d}' + (f'   in a run: {two}' if two is not None else '') +
                  (f'   (chip {measured})' if label.startswith('per turn') else ''))
    print('shift, one place (the chip: 3):')
    show('the field row (value in TB, count in TA)', FIELDS[(2, 'SHIFT R8,IMM')][0], FIELDS[(2, 'SHIFT R8,IMM')][1], 3)
    show('the register read and written every place', [L1, w(x=('I', 'TA'), alu=PAB, z=True), GAP, GAP,
         LOOP([EXIT('z'), w(x=('R0', 'TB'), alu=sh), w(x=('L', 'R0'), alu=DECB_, z=True), w(x=('L', 'TA'))])], None, 3)
    show('a counter (one count per state)', [L1, w(x=('R0', 'TB')), GAP, GAP,
         LOOP([EXIT('z'), w(x=('L', 'TB'), alu=sh)])], ('L', 'R0'), 3)
    add, sr = ('add', 'w', False), ('sr', 'w', False)
    two = [L1, w(x=('R0', 'TB')), w(x=('RA', 'TA'))]
    for k in range(8):
        two += [w(x=('L', 'TB') if k else None, alu=add), w(x=('L', 'TB'), alu=sr)]
    one = [L1, w(x=('R0', 'TB')), w(x=('RA', 'TA'))] + [w(x=('L', 'TB') if k else None, alu=add) for k in range(8)]
    print(f'MULU (the chip: 17): two passes a step (a conditional add, a shift): {need(two, ("L", "R0"))}; '
          f'one pass a step (not a part of the machine): {need(one, ("L", "R0"))}')
    print('MULUW / DIVUW / DIVUX (the chip: 26 / 25 / 48): passes a step >= 3 / 3 / 4 for a 32 / 24 / 48-bit value, '
          'so >= 48 / 48 / 128 states')


# ---- the chip's instruction tests ---------------------------------------------------------------------------------------
def func():
    dev = json.load(open(os.path.join(m1.WORK, 'build', 'itest', 'res_dev.json')))['results']
    stat = {}                                           # signature -> [tests, as the chip, the tests that differ]
    limits = []
    for start, nt, img in m2.load('batches.json'):
        M = m2.batch(img)
        if M.err:
            limits.append((start, M.err))
        ti = [t for t, nm in M.log if nm == 'RETI '] + [M.t + 1]
        for i in range(nt):
            if start + i >= len(dev) or i + 1 >= len(ti):
                continue
            under = [(t, nm) for t, nm in M.log if ti[i] < t < ti[i + 1]][:1]
            if not under or under[0][0] not in M.fielded:
                continue                                # the instruction under test has no field row
            got = bytes(M.mem[0xd200 + 120 * i:0xd200 + 120 * (i + 1)]).hex()
            s = stat.setdefault(under[0][1], [0, 0, []])
            s[0] += 1
            s[1] += got == dev[start + i] and not M.err
            if got != dev[start + i]:
                s[2].append(start + i)
    for nm, (n, ok, bad) in sorted(stat.items()):
        print(f'  {nm:22s} {ok:4d} / {n:4d} as the chip' + (f'   differs: {bad[:8]}' if bad else ''))
    n, ok = (sum(s[k] for s in stat.values()) for k in (0, 1))
    print(f'func: {ok} / {n} result blocks as on the chip, from the fields alone; '
          f'{len(dev) - n} tests have an instruction under test without a field row')
    return stat
    for b, e in limits:
        print(f'  batch {b}: {e}')


SETS = (('directed (division by 0)', 'dbatches.json', 'dres_dev.json'),
        ('the PSW as an sfr operand', 'pswl_b.json', 'pswl_dev.json'))


def func_sets():
    """the directed test sets run on the chip besides the 3710 (fw/itest/README.md): result blocks"""
    tg = tt = 0
    for name, bname, rname in SETS:
        r = json.load(open(os.path.join(m1.WORK, 'build', 'itest', rname)))
        dev, first = r['results'], r.get('first', 0)
        good, bad = 0, []
        for start, nt, img in m2.load(bname):
            M = m2.batch(img)
            for i in range(nt):
                got = bytes(M.mem[0xd200 + 120 * i:0xd200 + 120 * (i + 1)]).hex()
                ok = got == dev[start + i - first] and not M.err
                good += ok
                if not ok:
                    bad.append(start + i - first)
        tg, tt = tg + good, tt + good + len(bad)
        print(f'  {name:28s} {good:3d} / {good + len(bad):3d}' + (f'   differ: {bad}' if bad else ''))
    print(f'sets: {tg} / {tt} result blocks as on the chip')


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['rows']:
        if '--a1' in a:
            A1 = 1
        if '--hand' in a:
            HAND = int(a[a.index('--hand') + 1])
        if '--h2' in a:
            H2 = True
        if '--spalu' in a:
            SPALU = True
        if '--hand-data' in a:
            HAND_DATA = int(a[a.index('--hand-data') + 1])
        show_rows('--bytebus' in a)
    elif a[:1] == ['sets']:
        func_sets()
    elif a[:1] == ['readings']:
        readings()
    elif a[:1] == ['gaps']:
        gaps()
    elif a[:1] == ['func']:
        NO_RBL = '--no-rbl' in a
        func()
    else:
        print(__doc__)
