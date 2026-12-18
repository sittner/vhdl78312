#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Gate 2's cases (hdl/upd78312/README.md 2.3): every instruction class not on the exclusion list,
each case's expectation computed here from the manual's definitions (the operation and flag columns of the
instruction set table [DS p.32 - 43]; the instruction pages
[M p.328 - 468], printed 10-81 ... 10-221; the addressing modes [M p.310 - 327]) and, where the manual is silent and
the core's documents decide, from docs/upd78312/cpu.md (named at the case). No value here was taken from a run of
the core.

Imported by tools/gate2.py: Cases(...).body() appends the program behind gate 2's first groups; .tail() the
handlers, subroutines and the tables placed at fixed addresses; .stubs the jumps the mask ROM's vectors reach.

Conventions of the program: bank 0, RSS = 0 between cases; IE = 0 but in the interrupt cases; SP = DFFFH; external
data at E000H - EFFFH (preset in the image), internal RAM scratch at FE20H - FE7FH (written by the program; FEC0H -
FEFFH are banks 0 - 3); the SFR scratch device of the test bench (tb_core.vhd, SDEV) answers every SFR the core does
not own (FF00H - FF07H, FF60H - FF6FH, FFA0H - FFAFH are used). Results are stored with MOV !addr16,A to the store
area (9000H up), one byte each; tools/gate2.py compares the bytes written there.
"""
import os
import sys

CY, SUB, PV, UF, AC, RSS, Z, S = 0, 1, 2, 3, 4, 5, 6, 7
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'model', 'tools'))
from cpuroot import WORK  # noqa: E402  build/: the work tree (model/tools/cpuroot.py)
DECREF = os.path.join(WORK, 'build', 'hdl', 'decode_ref.txt')
# the page bytes (the first byte of a two-byte opcode; 01 is the prefix) [DS p.7 - 35, the encodings]
PAGES = {'02', '03', '05', '06', '07', '08', '09', '0A', '15', '16', '17', '24', '25', '88', '89', '8A', '8B', '8C',
         '8D', '8E', '8F'}
OPS = ('add', 'addc', 'sub', 'subc', 'and', 'or', 'xor')


def bit(p, n, v):
    return (p & ~(1 << n)) | (int(bool(v)) << n)


def par(v):
    return int(bin(v & 0xff).count('1') % 2 == 0)


def alu8(op, x, y, p):
    """[DS p.34 - 35]: ADD / ADDC / SUB / SUBC / CMP: S Z AC V CY, SUB 0 / 1; AND / OR / XOR: S Z P, SUB 0, AC and CY
    unchanged. -> (result, PSWL after; for CMP the result is the first operand unchanged)"""
    if op in ('and', 'or', 'xor'):
        r = {'and': x & y, 'or': x | y, 'xor': x ^ y}[op]
        return r, bit(bit(bit(bit(p, S, r & 0x80), Z, r == 0), PV, par(r)), SUB, 0)
    cin = p & 1 if op in ('addc', 'subc') else 0
    if op in ('add', 'addc'):
        r = x + y + cin
        cy, ac, v = r > 0xff, (x & 15) + (y & 15) + cin > 15, ((x ^ r) & (y ^ r) & 0x80) != 0
    else:
        r = x - y - cin
        cy, ac, v = r < 0, (x & 15) - (y & 15) - cin < 0, ((x ^ y) & (x ^ r) & 0x80) != 0
    r &= 0xff
    p = bit(bit(bit(bit(bit(bit(p, S, r & 0x80), Z, r == 0), AC, ac), PV, v), SUB, op not in ('add', 'addc')), CY, cy)
    return (x if op == 'cmp' else r), p


def alu16(op, x, y, p):
    """ADDW / SUBW / CMPW [DS p.36]: S Z AC V CY, SUB; the half carry is the carry out of bit 3 also for a word
    (cpu.md 3.4.2 [C: function tests, 82 word forms]); V the overflow of the 16-bit operation"""
    if op == 'addw':
        r = x + y
        cy, ac, v = r > 0xffff, (x & 15) + (y & 15) > 15, ((x ^ r) & (y ^ r) & 0x8000) != 0
    else:
        r = x - y
        cy, ac, v = r < 0, (x & 15) - (y & 15) < 0, ((x ^ y) & (x ^ r) & 0x8000) != 0
    r &= 0xffff
    p = bit(bit(bit(bit(bit(bit(p, S, r & 0x8000), Z, r == 0), AC, ac), PV, v), SUB, op != 'addw'), CY, cy)
    return (x if op == 'cmpw' else r), p


def incdec(op, x, p):
    """INC / DEC [DS p.36]: S Z AC V, SUB 0 / 1, CY unchanged"""
    r, q = alu8('add' if op == 'inc' else 'sub', x, 1, p & ~1)
    return r, (q & ~1) | (p & 1)


class Cases:
    def __init__(self, store0=0x9000):
        self.prog, self.checks, self.pre, self.tl = [], [], {}, []
        self.st = store0
        self.dp = 0xE100              # external data
        self.ip = 0xFE40              # internal RAM scratch (written by the program)
        self.n = 0
        self.stubs = []
        self.nstr = {}                # label of a string instruction -> its n (elements until it ends; README 4.7)
        self.windows = []             # (name, label before, label behind, bytes, 09 82's (address, byte) or None): no
        #                               cycle but fetches between; with 09 82's pair also its read there and the write
        #                               of the byte to FFBBH 9 states later (labels or addresses)
        self.cmpwin = []              # (name, label, reference): the cycles between FD95H and FD96H as the reference's
        self.g = ''

    # ---- the program --------------------------------------------------------------------------------------------
    def L(self, *x):
        self.prog.extend(x)

    def lab(self, s='l'):
        self.n += 1
        return f'{s}{self.n}'

    def store(self, d, want, mask=0xff, op=None):
        """want: a byte, or (k, label): byte k (0 low, 1 high) of a label's address (resolved from the listing)"""
        self.L(f'        mov     !0{self.st:04x}h,a')
        self.checks.append((self.g, d, self.st, want if isinstance(want, tuple) else want & 0xff, mask, op))
        self.st += 1

    def sreg(self, d, r, want, op=None):
        """an 8-bit register into the store (A is destroyed)"""
        if r != 'a':
            self.L(f'        mov     a,{r}')
        self.store(d, want, op=op)

    def spair(self, d, rp, want, op=None):
        """a pair (or SP) into the store: high byte, then low (AX is destroyed)"""
        if rp == 'sp':
            self.L('        movw    ax,sp')
        elif rp != 'ax':
            self.L(f'        movw    ax,{rp}')
        self.store(d + ' high', (1, want) if isinstance(want, str) else want >> 8, op=op)
        self.L('        mov     a,x')
        self.store(d + ' low', (0, want) if isinstance(want, str) else want, op=op)

    def spsw(self, d, want, mask=0xd7, op=None):
        self.L('        mov     a,pswl')
        self.store(d + ' PSW', want, mask, op=op)

    def smem(self, d, a, want, op=None):
        """a byte of memory into the store"""
        if 0xfe20 <= a <= 0xff1f:
            self.L(f'        mov     a,0{a:04x}h')
        else:
            self.L(f'        mov     a,!0{a:04x}h')
        self.store(d, want, op=op)

    def psw(self, p):
        self.L(f'        mov     pswl,#0{p:02x}h')

    def ext(self, *vals):
        """external data preset in the image; -> its address"""
        a = self.dp
        for k, v in enumerate(vals):
            self.pre[a + k] = v & 0xff
        self.dp += len(vals) + 3
        return a

    def iram(self, *vals):
        """internal RAM scratch, written by the program (MOV saddr,#byte); -> its address"""
        a = self.ip
        for k, v in enumerate(vals):
            self.L(f'        mov     0{a + k:04x}h,#0{v & 0xff:02x}h')
        self.ip = (self.ip + len(vals) + 2) & ~1    # even: a word operand (saddrp) ignores bit 0 [M p.79]
        if self.ip > 0xfe78:                # FE80H - FE8FH is bank 7 (MOV PSWH reaches it)
            self.ip = 0xfe40
        return a

    def db(self, *b):
        self.L('        db      ' + ', '.join(x if isinstance(x, str) else f'0{x:02x}h' for x in b))

    # ---- memory operands -------------------------------------------------------------------------------------------
    MODES = ('[+]', '[-]', '[P]', '[X16]', '[X8]', '[D]', '[D4]', '[X84]')

    def memop(self, mode, k, ea):
        """the operand text and its set-up for addressing mode `mode` (variant k) at effective address ea [M p.320 -
        325]: -> (setup lines, operand, {pair: value after the instruction}). An 8-bit index or displacement is
        zero-extended (cpu.md 3.4.4 [C]); auto-increment / -decrement act after the access [M p.323]."""
        if mode == '[+]':
            rp = ('de', 'hl')[k % 2]
            return [f'        movw    {rp},#0{ea:04x}h'], f'[{rp}+]', {rp: ea + 1}
        if mode == '[-]':
            rp = ('de', 'hl')[k % 2]
            return [f'        movw    {rp},#0{ea:04x}h'], f'[{rp}-]', {rp: ea - 1}
        if mode == '[P]':
            rp = ('de', 'hl', 'vp', 'up')[k % 4]
            return [f'        movw    {rp},#0{ea:04x}h'], f'[{rp}]', {rp: ea}
        if mode == '[X16]':
            rp = ('de', 'hl')[k % 2]
            ix = (0x0123, 0x01f1)[k % 2]
            return [f'        movw    vp,#0{ea - ix:04x}h', f'        movw    {rp},#0{ix:04x}h'], f'[vp+{rp}]', {rp: ix}
        if mode == '[X8]':
            rp, r = (('de', 'b'), ('hl', 'b'), ('de', 'a'), ('hl', 'a'))[k % 4]
            ix = (0xf3, 0x2c)[k % 2]           # with a carry out of the low byte (k even)
            return [f'        movw    {rp},#0{ea - ix:04x}h', f'        mov     {r},#0{ix:02x}h'], f'[{rp}+{r}]', \
                ({'aix': ix} if r == 'a' else {})
        if mode == '[D]':
            rp = ('de', 'hl', 'vp', 'up', 'sp')[k % 5]
            d = (0xe7, 0x31, 0x80, 0x05, 0x10)[k % 5]
            if rp == 'sp':
                return [f'        movw    sp,#0{ea - d:04x}h'], f'[sp+0{d:02x}h]', {'sp': ea - d}
            return [f'        movw    {rp},#0{ea - d:04x}h'], f'[{rp}+0{d:02x}h]', {}
        if mode == '[D4]':
            rp = ('de', 'hl')[k % 2]
            base = (0x1ff0, 0x2345)[k % 2]
            return [f'        movw    {rp},#0{base:04x}h'], f'0{(ea - base) & 0xffff:04x}h[{rp}]', {rp: base}
        if mode == '[X84]':
            r = ('a', 'b')[k % 2]
            ix = (0xfe, 0x31)[k % 2]
            return [f'        mov     {r},#0{ix:02x}h'], f'0{ea - ix:04x}h[{r}]', ({'aix': ix} if r == 'a' else {})
        raise ValueError(mode)

    def endsp(self, upd):
        if 'sp' in upd:
            self.L('        movw    sp,#0dfffh')

    def chkupd(self, d, upd):
        for rp, v in upd.items():
            if rp in ('de', 'hl', 'vp', 'up'):
                self.spair(f'{d}: {rp}', rp, v & 0xffff)

    # ---- the groups ---------------------------------------------------------------------------------------------
    def body(self):
        self.L('csp     equ     0fe24h', 'cra     equ     0fe26h', 'cps     equ     0fe28h')
        self.mov8()
        self.alu_mem()
        self.alu_saddr_sfr()
        self.alu_rr()
        self.word_ops()
        self.incdec()
        self.shifts()
        self.bits()
        self.branches()
        self.bitbranch()
        self.calls()
        self.stack()
        self.strings()
        self.control()
        self.special()
        # the program reaches the CALLT table entry of TPF = 1 at 805CH (tail()): it goes on behind it, up to the
        # store area at 9000H (gate2.py stops on the assembler's overlap warning)
        self.L('        br      !ucont', '        org     8060h', 'ucont:')
        self.undefined()

    # 8-bit transfers --------------------------------------------------------------------------------------------
    def mov8(self):
        self.g = 'MOV8'
        L = self.L
        # MOV A,mem / MOV mem,A in every mode and variant; the 1-byte forms of [DE+] / [HL-] / [DE] (cpu.md 3.2.1:
        # one-byte opcodes 58 - 5D, 50 - 55) and the 2-byte forms 16 xx through DB
        k = 0
        for mode in self.MODES:
            for v in range(5 if mode == '[D]' else 4 if mode in ('[P]', '[X8]') else 2):
                ea = self.ext(0x5a ^ k, 0xc3 ^ k)
                su, opd, upd = self.memop(mode, v, ea)
                L(*su, f'        mov     a,{opd}')
                self.endsp(upd)
                self.sreg(f'mov a,{opd}', 'a', 0x5a ^ k)
                self.chkupd(f'mov a,{opd}', upd)
                k += 1
                ea = self.ext(0x00)
                su, opd, upd = self.memop(mode, v + 1, ea)
                val = upd.get('aix', 0x3c ^ k)                  # [DE+A],A: A is the index and the datum
                L(*su, *([f'        mov     a,#0{val:02x}h'] if 'aix' not in upd else []), f'        mov     {opd},a')
                self.endsp(upd)
                self.smem(f'mov {opd},a', ea, val)
                self.chkupd(f'mov {opd},a', upd)
                k += 1
        # the 2-byte encodings of the 1-byte register-indirect forms (16 00 ... 16 F0) [DS p.33: "MOV A, mem 2-4"]
        for b1, rp, delta, ld in ((0x00, 'de', 1, 1), (0x10, 'hl', 1, 1), (0x20, 'de', -1, 1), (0x30, 'hl', -1, 1),
                                  (0x40, 'de', 0, 1), (0x50, 'hl', 0, 1), (0x80, 'de', 1, 0), (0x90, 'hl', 1, 0),
                                  (0xa0, 'de', -1, 0), (0xb0, 'hl', -1, 0), (0xc0, 'de', 0, 0), (0xd0, 'hl', 0, 0)):
            ea = self.ext(0x91 ^ b1)
            L(f'        movw    {rp},#0{ea:04x}h', f'        mov     a,#0{0x17 ^ b1:02x}h')
            self.db(0x16, b1)
            if ld:
                self.sreg(f'16 {b1:02X}: A', 'a', 0x91 ^ b1)
            else:
                self.smem(f'16 {b1:02X}: mem', ea, 0x17 ^ b1)
            self.spair(f'16 {b1:02X}: {rp}', rp, (ea + delta) & 0xffff)
        # internal RAM operands (2-state cycles) and external ones at m = 3 (MM = 37H)
        for mm in (None, 0x37):
            if mm:
                L(f'        mov     mm,#0{mm:02x}h')
            for mode in ('[+]', '[X8]', '[D]', '[D4]'):
                ea = self.iram(0xa5) if mm is None else self.ext(0xa6)
                want = 0xa5 if mm is None else 0xa6
                su, opd, upd = self.memop(mode, 0, ea)
                L(*su, f'        mov     a,{opd}')
                self.endsp(upd)
                self.sreg(f'{"iram" if mm is None else "m=3"}: mov a,{opd}', 'a', want)
                ea = self.iram(0) if mm is None else self.ext(0)
                su, opd, upd = self.memop(mode, 1, ea)
                L(*su, '        mov     a,#69h', f'        mov     {opd},a')
                self.endsp(upd)
                self.smem(f'{"iram" if mm is None else "m=3"}: mov {opd},a', ea, 0x69)
            if mm:
                L('        mov     mm,#07h')
        # MOV A,[saddrp] / MOV [saddrp],A (the pointer in saddrp, [M p.318]); the pointer at an odd address: bit 0
        # is ignored [M p.79]
        ea = self.ext(0x7e)
        p = self.iram(ea & 0xff, ea >> 8)
        L(f'        mov     a,[0{p:04x}h]')
        self.sreg('mov a,[saddrp]', 'a', 0x7e)
        ea = self.ext(0)
        p = self.iram(ea & 0xff, ea >> 8)
        L('        mov     a,#0e7h', f'        mov     [0{p:04x}h],a')
        self.smem('mov [saddrp],a', ea, 0xe7)
        # MOV r1,#byte; MOV r,r1 with r above R7; MOV A,r1; MOV saddr,A; MOV A,saddr; MOV saddr,saddr;
        # MOV sfr,A; MOV A,sfr; MOV sfr,#byte (the scratch device); the saddr area FF00H - FF1FH (an SFR cycle)
        L('        mov     r4,#4ch', '        movw    de,#00c4h', '        mov     r13,r4')
        self.spair('mov r13,r4', 'de', 0x4cc4)
        L('        mov     r6,#96h', '        mov     a,r6')
        self.sreg('mov a,r6', 'a', 0x96)
        a = self.iram(0)
        L('        mov     a,#3bh', f'        mov     0{a:04x}h,a', '        mov     a,#00h', f'        mov     a,0{a:04x}h')
        self.sreg('mov saddr,a; mov a,saddr', 'a', 0x3b)
        b = self.iram(0x8d)
        L(f'        mov     0{a:04x}h,0{b:04x}h')
        self.smem('mov saddr,saddr', a, 0x8d)
        L('        mov     a,#0a9h', '        mov     0ff61h,a', '        mov     a,#00h', '        mov     a,0ff61h')
        self.sreg('mov sfr,a; mov a,sfr', 'a', 0xa9)
        L('        mov     0ff62h,#5eh', '        mov     a,0ff62h')
        self.sreg('mov sfr,#byte', 'a', 0x5e)
        L('        mov     0ff03h,#0c7h', '        mov     a,0ff03h', '        mov     0fe90h,0ff03h')
        self.sreg('mov saddr,#byte; mov a,saddr (FF03H: an SFR cycle)', 'a', 0xc7)
        self.smem('mov saddr,saddr from FF03H', 0xfe90, 0xc7)
        # MOV PSWL,A / MOV PSWH,A / MOV A,PSWH / MOV PSWH,#byte (PSWH keeps bits 6 5 4 1: cpu.md 3.4.5 [C])
        L('        mov     a,#0d5h', '        mov     pswl,a', '        mov     a,#00h')
        self.spsw('mov pswl,a', 0xd5, 0xff)
        L('        mov     a,#0ffh', '        mov     pswh,a', '        mov     a,pswh')
        self.sreg('mov pswh,a; mov a,pswh (IE set: DI follows)', 'a', 0x72)
        L('        di', '        mov     pswh,#00h', '        mov     a,pswh')
        self.sreg('mov pswh,#byte', 'a', 0x00)
        self.psw(0)
        # XCH: A,r1 (1 byte), r,r1 (2 bytes, r above R7), A,mem in every mode, A,saddr, A,sfr, A,[saddrp],
        # saddr,saddr
        L('        mov     a,#12h', '        mov     r7,#34h', '        xch     a,r7')
        self.sreg('xch a,r7: A', 'a', 0x34)
        self.sreg('xch a,r7: R7', 'r7', 0x12)
        L('        mov     r5,#56h', '        movw    hl,#9a78h', '        xch     r14,r5')
        self.spair('xch r14,r5: HL', 'hl', 0x9a56)
        self.sreg('xch r14,r5: R5', 'r5', 0x78)
        k = 0
        for mode in self.MODES:
            for v in range(2):
                ea = self.ext(0x40 + k)
                su, opd, upd = self.memop(mode, v + k, ea)
                av = upd.get('aix', 0xb0 + k)
                L(*su, *([f'        mov     a,#0{av:02x}h'] if 'aix' not in upd else []), f'        xch     a,{opd}')
                self.endsp(upd)
                self.sreg(f'xch a,{opd}: A', 'a', 0x40 + k)
                self.smem(f'xch a,{opd}: mem', ea, av)
                self.chkupd(f'xch a,{opd}', upd)
                k += 1
        a = self.iram(0x21)
        L('        mov     a,#43h', f'        xch     a,0{a:04x}h')
        self.sreg('xch a,saddr: A', 'a', 0x21)
        self.smem('xch a,saddr: mem', a, 0x43)
        L('        mov     0ff64h,#65h', '        mov     a,#87h', '        xch     a,0ff64h')
        self.sreg('xch a,sfr: A', 'a', 0x65)
        L('        mov     a,0ff64h')
        self.sreg('xch a,sfr: sfr', 'a', 0x87)
        ea = self.ext(0x5d)
        p = self.iram(ea & 0xff, ea >> 8)
        L('        mov     a,#0d5h', f'        xch     a,[0{p:04x}h]')
        self.sreg('xch a,[saddrp]: A', 'a', 0x5d)
        self.smem('xch a,[saddrp]: mem', ea, 0xd5)
        a, b = self.iram(0x0f), self.iram(0xf0)
        L(f'        xch     0{a:04x}h,0{b:04x}h')
        self.smem('xch saddr,saddr: first', a, 0xf0)
        self.smem('xch saddr,saddr: second', b, 0x0f)

    # ALU with a memory operand (both directions), CMP ------------------------------------------------------------
    def alu_mem(self):
        self.g = 'ALUMEM'
        L = self.L
        pairs = ((0x7f, 0x01), (0x80, 0xff), (0x0f, 0x01), (0x12, 0x34), (0x00, 0x00), (0x99, 0x66), (0xf0, 0x11))
        k = 0
        for mode in self.MODES:
            for dirn in ('a,m', 'm,a'):
                for j, op in enumerate(OPS + ('cmp', 'cmp')):
                    x, y = pairs[(j + k) % len(pairs)]
                    pin = (0x15 if j % 2 else 0xc4) | (j == 1 or j == 3)      # AC / P / S / Z / CY set or clear
                    v = k + j
                    if dirn == 'a,m':
                        ea = self.ext(y)
                        su, opd, upd = self.memop(mode, v, ea)
                        x = upd.get('aix', x)
                        r, p = alu8(op, x, y, pin)
                        L(*su, *([f'        mov     a,#0{x:02x}h'] if 'aix' not in upd else []))
                        self.psw(pin)
                        L(f'        {op:7s} a,{opd}')
                        self.endsp(upd)
                        self.sreg(f'{op} a,{opd}', 'a', r)                  # (the PSW store uses A: last)
                        self.spsw(f'{op} a,{opd} {x:02x},{y:02x}', p)
                    else:
                        ea = self.ext(x)
                        su, opd, upd = self.memop(mode, v, ea)
                        y = upd.get('aix', y)
                        r, p = alu8(op, x, y, pin)
                        L(*su, *([f'        mov     a,#0{y:02x}h'] if 'aix' not in upd else []))
                        self.psw(pin)
                        L(f'        {op:7s} {opd},a')
                        self.endsp(upd)
                        self.sreg(f'{op} {opd},a: A kept', 'a', y)
                        self.spsw(f'{op} {opd},a {x:02x},{y:02x}', p)
                        self.smem(f'{op} {opd},a', ea, r)
                    if upd and j == 0:
                        self.chkupd(f'{op} {mode}', upd)
                k += 1
        # internal RAM and m = 3 for one form each
        for mm in (None, 0x37):
            if mm:
                L(f'        mov     mm,#0{mm:02x}h')
            for op in ('addc', 'sub'):
                x, y = 0x8e, 0x73
                ea = self.iram(x) if mm is None else self.ext(x)
                r, p = alu8(op, x, y, 0x01)
                L(f'        movw    hl,#0{ea:04x}h', f'        mov     a,#0{y:02x}h')
                self.psw(0x01)
                L(f'        {op:7s} [hl],a')
                self.spsw(f'{"iram" if mm is None else "m=3"} {op} [hl],a', p)
                self.smem(f'{"iram" if mm is None else "m=3"} {op} [hl],a', ea, r)
            if mm:
                L('        mov     mm,#07h')

    def alu_saddr_sfr(self):
        """ALU / CMP on saddr, saddr,#byte, saddr,saddr, sfr (the 01 prefix), and the saddr area FF00H - FF1FH"""
        self.g = 'ALUS'
        L = self.L
        pairs = ((0x7f, 0x81), (0xc8, 0x38), (0x0f, 0x0f), (0x5a, 0xa5), (0x01, 0x02), (0xff, 0xff), (0x88, 0x08))
        for j, op in enumerate(OPS + ('cmp',)):
            x, y = pairs[j % len(pairs)]
            pin = 0x01 if j % 2 else 0xd4
            # saddr,#byte
            a = self.iram(x)
            r, p = alu8(op, x, y, pin)
            self.psw(pin)
            L(f'        {op:7s} 0{a:04x}h,#0{y:02x}h')
            self.spsw(f'{op} saddr,#byte', p)
            self.smem(f'{op} saddr,#byte', a, r)
            # saddr,saddr
            a, b = self.iram(x), self.iram(y)
            self.psw(pin)
            L(f'        {op:7s} 0{a:04x}h,0{b:04x}h')
            self.spsw(f'{op} saddr,saddr', p)
            self.smem(f'{op} saddr,saddr: dest', a, r)
            self.smem(f'{op} saddr,saddr: src kept', b, y)
            # A,sfr (01 prefix): the scratch device
            L(f'        mov     0ff66h,#0{y:02x}h', f'        mov     a,#0{x:02x}h')
            self.psw(pin)
            L(f'        {op:7s} a,0ff66h')
            self.sreg(f'{op} a,sfr', 'a', r)
            self.spsw(f'{op} a,sfr', p)
            # sfr,#byte (01 prefix)
            L(f'        mov     0ff67h,#0{x:02x}h')
            self.psw(pin)
            L(f'        {op:7s} 0ff67h,#0{y:02x}h')
            self.spsw(f'{op} sfr,#byte', p)
            L('        mov     a,0ff67h')
            self.store(f'{op} sfr,#byte', r)
            # saddr,#byte on the saddr area's SFR FF05H (an SFR cycle through the saddr form)
            L(f'        mov     0ff05h,#0{x:02x}h')
            self.psw(pin)
            L(f'        {op:7s} 0ff05h,#0{y:02x}h')
            self.spsw(f'{op} FF05H,#byte', p)
            L('        mov     a,0ff05h')
            self.store(f'{op} FF05H,#byte', r)

    def alu_rr(self):
        """ALU r,r1 with r above R7 and r1 not A [DS p.34]; CMP r,r1"""
        self.g = 'ALURR'
        L = self.L
        for j, op in enumerate(OPS + ('cmp',)):
            x, y = (0x9c, 0x64) if j % 2 else (0x35, 0xcb)
            pin = 0x01 if j % 3 else 0x14
            r, p = alu8(op, x, y, pin)
            L(f'        movw    de,#0{x:04x}h', f'        mov     r5,#0{y:02x}h')
            self.psw(pin)
            L(f'        {op:7s} r12,r5')
            self.spsw(f'{op} r12,r5', p)
            L('        movw    ax,de')
            self.sreg(f'{op} r12,r5: R12', 'x', r)
            self.sreg(f'{op} r12,r5: R5 kept', 'r5', y)

    # 16-bit transfers and arithmetic --------------------------------------------------------------------------
    def word_ops(self):
        self.g = 'WORD'
        L = self.L
        # MOVW rp1,#word / rp,rp1 / AX,saddrp / saddrp,AX / saddrp,saddrp / saddrp,#word / AX,sfrp / sfrp,AX /
        # sfrp,#word; the odd saddrp address: bit 0 ignored [M p.79]
        a = self.iram(0x34, 0x12)
        L(f'        movw    ax,0{a:04x}h')
        self.spair('movw ax,saddrp', 'ax', 0x1234)
        self.db(0x1c, a + 1 & 0xff)                       # MOVW AX,saddrp+1 (odd)
        self.spair('movw ax,saddrp at an odd address (bit 0 ignored)', 'ax', 0x1234)
        b = self.iram(0, 0)
        L('        movw    ax,#0a55ah', f'        movw    0{b:04x}h,ax')
        self.smem('movw saddrp,ax: low', b, 0x5a)
        self.smem('movw saddrp,ax: high', b + 1, 0xa5)
        c = self.iram(0, 0)
        L(f'        movw    0{c:04x}h,0{a:04x}h')
        self.smem('movw saddrp,saddrp: low', c, 0x34)
        self.smem('movw saddrp,saddrp: high', c + 1, 0x12)
        d = self.iram(0, 0)
        L(f'        movw    0{d:04x}h,#0c3b4h')
        self.smem('movw saddrp,#word: low', d, 0xb4)
        self.smem('movw saddrp,#word: high', d + 1, 0xc3)
        L('        movw    0ffa0h,#7e81h', '        movw    ax,#0', '        movw    ax,0ffa0h')
        self.spair('movw sfrp,#word; movw ax,sfrp', 'ax', 0x7e81)
        L('        movw    ax,#4cd2h', '        movw    0ffa2h,ax', '        movw    ax,#0', '        movw    ax,0ffa2h')
        self.spair('movw sfrp,ax; movw ax,sfrp', 'ax', 0x4cd2)
        L('        movw    bc,#1b2ch', '        movw    up,bc', '        movw    vp,#0f0e1h')
        self.spair('movw up,bc', 'up', 0x1b2c)
        self.spair('movw vp,#word', 'vp', 0xf0e1)
        # MOVW SP,AX / AX,SP; INCW / DECW SP [DS p.40]
        L('        movw    ax,#0d123h', '        movw    sp,ax', '        incw    sp', '        incw    sp',
          '        decw    sp', '        movw    ax,sp', '        movw    sp,#0dfffh')
        self.spair('movw sp,ax; incw sp x2; decw sp; movw ax,sp', 'ax', 0xd124)
        L('        movw    sp,#0d1ffh', '        incw    sp', '        movw    ax,sp', '        movw    sp,#0dfffh')
        self.spair('incw sp across a byte', 'ax', 0xd200)
        L('        movw    sp,#0d200h', '        decw    sp', '        movw    ax,sp', '        movw    sp,#0dfffh')
        self.spair('decw sp across a byte', 'ax', 0xd1ff)
        # XCHW AX,saddrp / AX,sfrp / saddrp,saddrp / rp,rp1
        a = self.iram(0x11, 0x22)
        L('        movw    ax,#3344h', f'        xchw    ax,0{a:04x}h')
        self.spair('xchw ax,saddrp: AX', 'ax', 0x2211)
        self.smem('xchw ax,saddrp: low', a, 0x44)
        self.smem('xchw ax,saddrp: high', a + 1, 0x33)
        L('        movw    0ffa4h,#5566h', '        movw    ax,#7788h', '        xchw    ax,0ffa4h')
        self.spair('xchw ax,sfrp: AX', 'ax', 0x5566)
        L('        movw    ax,0ffa4h')
        self.spair('xchw ax,sfrp: sfrp', 'ax', 0x7788)
        a, b = self.iram(0x01, 0x02), self.iram(0x03, 0x04)
        L(f'        xchw    0{a:04x}h,0{b:04x}h')
        self.smem('xchw saddrp,saddrp: a low', a, 0x03)
        self.smem('xchw saddrp,saddrp: a high', a + 1, 0x04)
        self.smem('xchw saddrp,saddrp: b low', b, 0x01)
        self.smem('xchw saddrp,saddrp: b high', b + 1, 0x02)
        L('        movw    bc,#0abcdh', '        movw    hl,#0ef01h', '        xchw    hl,bc')
        self.spair('xchw hl,bc: HL', 'hl', 0xabcd)
        self.spair('xchw hl,bc: BC', 'bc', 0xef01)
        # ADDW / SUBW / CMPW in every form; operands with a carry out of bit 15, the half carry (bit 3), the
        # overflow, a borrow and a zero result
        wv = ((0x8ff8, 0x7009), (0x7fff, 0x0001), (0x1234, 0x1234), (0x0008, 0x0019), (0xffff, 0x0001),
              (0x4000, 0xc001), (0x0100, 0x00ff))
        n = 0
        for op in ('addw', 'subw', 'cmpw'):
            for form in ('ax,#word', 'rp,rp1', 'ax,saddrp', 'saddrp,saddrp', 'saddrp,#word', 'ax,sfrp', 'sfrp,#word'):
                x, y = wv[n % len(wv)]
                pin = 0x01 if n % 2 else 0xd4
                r, p = alu16(op, x, y, pin)
                n += 1
                if form == 'ax,#word':
                    L(f'        movw    ax,#0{x:04x}h')
                    self.psw(pin)
                    L(f'        {op:7s} ax,#0{y:04x}h', '        movw    0fe2ah,ax')
                    self.spsw(f'{op} {form}', p)
                    self.spair(f'{op} {form}', '0fe2ah', r)
                elif form == 'rp,rp1':
                    L(f'        movw    vp,#0{x:04x}h', f'        movw    de,#0{y:04x}h')
                    self.psw(pin)
                    L(f'        {op:7s} vp,de')
                    self.spsw(f'{op} vp,de', p)
                    self.spair(f'{op} vp,de: VP', 'vp', r)
                    self.spair(f'{op} vp,de: DE kept', 'de', y)
                elif form == 'ax,saddrp':
                    a = self.iram(y & 0xff, y >> 8)
                    L(f'        movw    ax,#0{x:04x}h')
                    self.psw(pin)
                    L(f'        {op:7s} ax,0{a:04x}h', '        movw    0fe2ah,ax')
                    self.spsw(f'{op} {form}', p)
                    self.spair(f'{op} {form}', '0fe2ah', r)
                elif form == 'saddrp,saddrp':
                    a, b = self.iram(x & 0xff, x >> 8), self.iram(y & 0xff, y >> 8)
                    self.psw(pin)
                    L(f'        {op:7s} 0{a:04x}h,0{b:04x}h')
                    self.spsw(f'{op} {form}', p)
                    L(f'        movw    ax,0{a:04x}h')
                    self.spair(f'{op} {form}', 'ax', r)
                    L(f'        movw    ax,0{b:04x}h')
                    self.spair(f'{op} {form}: src kept', 'ax', y)
                elif form == 'saddrp,#word':
                    a = self.iram(x & 0xff, x >> 8)
                    self.psw(pin)
                    L(f'        {op:7s} 0{a:04x}h,#0{y:04x}h')
                    self.spsw(f'{op} {form}', p)
                    L(f'        movw    ax,0{a:04x}h')
                    self.spair(f'{op} {form}', 'ax', r)
                elif form == 'ax,sfrp':
                    L(f'        movw    0ffa6h,#0{y:04x}h', f'        movw    ax,#0{x:04x}h')
                    self.psw(pin)
                    L(f'        {op:7s} ax,0ffa6h', '        movw    0fe2ah,ax')
                    self.spsw(f'{op} {form}', p)
                    self.spair(f'{op} {form}', '0fe2ah', r)
                else:
                    L(f'        movw    0ffa8h,#0{x:04x}h')
                    self.psw(pin)
                    L(f'        {op:7s} 0ffa8h,#0{y:04x}h')
                    self.spsw(f'{op} {form}', p)
                    L('        movw    ax,0ffa8h')
                    self.spair(f'{op} {form}', 'ax', r)
        # the example of the brief: ADDW saddrp,saddrp with a carry out of bit 15 and the half carry, in internal
        # RAM; its state count judged: 6 [M Table 10.1: ADDW saddrp,saddrp 6] (the row's words, tools/coverage.py)
        x, y = 0xf6c8, 0x1a3b
        r, p = alu16('addw', x, y, 0x00)
        a, b = self.iram(x & 0xff, x >> 8), self.iram(y & 0xff, y >> 8)
        self.psw(0x00)
        L(f'        addw    0{a:04x}h,0{b:04x}h')
        self.spsw('example: addw saddrp,saddrp F6C8H + 1A3BH (CY, AC)', p)
        self.smem('example: addw saddrp,saddrp: low', a, r & 0xff)
        self.smem('example: addw saddrp,saddrp: high', a + 1, r >> 8)

    # INC / DEC ----------------------------------------------------------------------------------------------------
    def incdec(self):
        self.g = 'INCDEC'
        L = self.L
        for x, pin in ((0x7f, 0x01), (0xff, 0x00), (0x00, 0x01), (0x10, 0x00)):
            for op in ('inc', 'dec'):
                a = self.iram(x)
                r, p = incdec(op, x, pin)
                self.psw(pin)
                L(f'        {op}     0{a:04x}h')
                self.spsw(f'{op} saddr {x:02x}', p)
                self.smem(f'{op} saddr {x:02x}', a, r)
        for x in (0x12ff, 0xff00, 0xffff, 0x0000):
            for op in ('incw', 'decw'):
                a = self.iram(x & 0xff, x >> 8)
                r = (x + 1 if op == 'incw' else x - 1) & 0xffff
                self.psw(0xd5)
                L(f'        {op}    0{a:04x}h')
                self.spsw(f'{op} saddrp {x:04x} (no flags)', 0xd5)
                L(f'        movw    ax,0{a:04x}h')
                self.spair(f'{op} saddrp {x:04x}', 'ax', r)
            for op in ('incw', 'decw'):
                r = (x + 1 if op == 'incw' else x - 1) & 0xffff
                L(f'        movw    vp,#0{x:04x}h', f'        {op}    vp')
                self.spair(f'{op} vp {x:04x}', 'vp', r)

    # shifts ---------------------------------------------------------------------------------------------------------
    def shifts(self):
        """SHLW / SHRW rp1,n [DS p.37]: S Z of the word, AC 0, P the parity of the low byte (cpu.md 3.4.2 [M p.65]),
        CY the last bit out, SUB 0; n = 0: nothing, the flags kept [M p.351]. The 8-bit shifts by 0 and 7"""
        self.g = 'SHIFT'
        L = self.L
        for x in (0x8001, 0x4c35):
            for ins in ('shlw', 'shrw'):
                for n in (0, 1, 5):
                    v, cy = x, None
                    for _ in range(n):
                        if ins == 'shlw':
                            cy, v = v >> 15, (v << 1) & 0xffff
                        else:
                            cy, v = v & 1, v >> 1
                    pin = 0xd5
                    p = pin if n == 0 else bit(bit(bit(bit(bit(bit(pin, S, v & 0x8000), Z, v == 0), AC, 0), PV,
                                                           par(v)), SUB, 0), CY, cy)
                    L(f'        movw    bc,#0{x:04x}h')
                    self.psw(pin)
                    L(f'        {ins}    bc,{n}')
                    self.spsw(f'{ins} bc {x:04x},{n}', p)
                    self.spair(f'{ins} bc {x:04x},{n}', 'bc', v)
        for ins in ('ror', 'rol', 'rorc', 'rolc', 'shr', 'shl'):
            for n in (0, 7):
                x = 0xb1
                v, cy = x, 0
                for _ in range(n):
                    if ins == 'ror':
                        cy = v & 1; v = (v >> 1) | (cy << 7)
                    elif ins == 'rol':
                        cy = v >> 7; v = ((v << 1) | cy) & 0xff
                    elif ins == 'rorc':
                        o = v & 1; v = (v >> 1) | (cy << 7); cy = o
                    elif ins == 'rolc':
                        o = v >> 7; v = ((v << 1) | cy) & 0xff; cy = o
                    elif ins == 'shr':
                        cy = v & 1; v >>= 1
                    else:
                        cy = v >> 7; v = (v << 1) & 0xff
                pin = 0x54
                p = pin
                if n:
                    p = bit(bit(bit(p, CY, cy), PV, par(v)), SUB, 0)
                    if ins in ('shr', 'shl'):
                        p = bit(bit(bit(p, S, v & 0x80), Z, v == 0), AC, 0)
                L(f'        mov     r6,#0{x:02x}h')
                self.psw(pin)
                L(f'        {ins:7s} r6,{n}')
                self.spsw(f'{ins} r6,{n}', p)
                self.sreg(f'{ins} r6,{n}', 'r6', v)

    # the Boolean processor ------------------------------------------------------------------------------------------
    def bits(self):
        """MOV1 / AND1 / OR1 / XOR1 / SET1 / CLR1 / NOT1 on A.bit, X.bit, PSWL.bit, PSWH.bit, saddr.bit (the 2- and
        the 3-byte encodings), sfr.bit [DS p.38 - 39]"""
        self.g = 'BIT'
        L = self.L
        # the source byte 0A5H at A, X, saddr, sfr; PSWL = 0A5H too (S, AC, P/V, CY set: its bit 0 is CY)
        def src(kind):
            if kind == 'a':
                L('        mov     a,#0a5h')
                return 'a'
            if kind == 'x':
                L('        mov     x,#0a5h')
                return 'x'
            if kind == 'saddr':
                L('        mov     0fe30h,#0a5h')
                return '0fe30h'
            L('        mov     0ff68h,#0a5h')
            return '0ff68h'
        for kind in ('a', 'x', 'saddr', 'sfr'):
            for b in (0, 1, 5, 6):
                sv = (0xa5 >> b) & 1
                for op, inv in (('mov1', 0), ('and1', 0), ('and1', 1), ('or1', 0), ('or1', 1), ('xor1', 0)):
                    for cyin in (0, 1):
                        o = src(kind)
                        v = sv ^ inv
                        want = {'mov1': v, 'and1': cyin & v, 'or1': cyin | v, 'xor1': cyin ^ v}[op]
                        self.psw(0x44 | cyin)
                        L(f'        {op:7s} cy,{"/" if inv else ""}{o}.{b}')
                        self.spsw(f'{op} cy,{"/" if inv else ""}{kind}.{b} cy{cyin}', 0x44 | want)
        # PSWL.bit / PSWH.bit as the source (02 xx): PSWL = 0D4H, PSWH = 20H (RBS = 2? no: bank bits 6 - 4)
        for b in (2, 4, 7):
            for op, inv in (('mov1', 0), ('and1', 1), ('or1', 0), ('xor1', 0)):
                pin = 0xd4
                sv = ((pin >> b) & 1) ^ inv
                cyin = 1
                want = {'mov1': sv, 'and1': cyin & sv, 'or1': cyin | sv, 'xor1': cyin ^ sv}[op]
                self.psw(pin | cyin)
                L(f'        {op:7s} cy,{"/" if inv else ""}pswl.{b}')
                self.spsw(f'{op} cy,{"/" if inv else ""}pswl.{b}', (pin & ~1) | want)
        L('        sel     rb0', '        mov     pswh,#00h')
        for op, inv in (('mov1', 0), ('or1', 1), ('and1', 0), ('xor1', 0)):
            sv = 0 ^ inv                                          # PSWH.6 (RBS2) = 0 in bank 0
            want = {'mov1': sv, 'and1': 1 & sv, 'or1': 1 | sv, 'xor1': 1 ^ sv}[op]
            self.psw(0x01)
            L(f'        {op:7s} cy,{"/" if inv else ""}pswh.6')
            self.spsw(f'{op} cy,{"/" if inv else ""}pswh.6', want)
        # MOV1 bit,CY; SET1 / CLR1 / NOT1 bit on A, X, saddr (2 and 3 bytes), sfr; PSWL / PSWH bits
        for kind in ('a', 'x', 'saddr', 'sfr'):
            for b in (0, 3, 7):
                for op in ('mov1', 'set1', 'clr1', 'not1'):
                    for cyin in ((0, 1) if op == 'mov1' else (1,)):
                        x0 = 0x5a
                        if kind == 'a':
                            L(f'        mov     a,#0{x0:02x}h')
                            o = 'a'
                        elif kind == 'x':
                            L(f'        mov     x,#0{x0:02x}h')
                            o = 'x'
                        elif kind == 'saddr':
                            L(f'        mov     0fe31h,#0{x0:02x}h')
                            o = '0fe31h'
                        else:
                            L(f'        mov     0ff69h,#0{x0:02x}h')
                            o = '0ff69h'
                        nv = {'mov1': cyin, 'set1': 1, 'clr1': 0, 'not1': ((x0 >> b) & 1) ^ 1}[op]
                        want = bit(x0, b, nv)
                        self.psw(0x40 | cyin)
                        if op == 'mov1':
                            L(f'        mov1    {o}.{b},cy')
                        elif kind == 'saddr' and op in ('set1', 'clr1') and b == 3:
                            # the 3-byte encodings 08 80 / 08 90 + bit, saddr [DS p.39: the 2-byte form A0 / B0]
                            self.db(0x08, (0x80 if op == 'set1' else 0x90) + b, 0x31)
                        else:
                            L(f'        {op}    {o}.{b}')
                        if kind in ('a', 'x'):
                            self.sreg(f'{op} {kind}.{b} cy{cyin}', kind, want)
                        else:
                            L(f'        mov     a,{o}')
                            self.store(f'{op} {kind}.{b} cy{cyin}', want)
                        self.spsw(f'{op} {kind}.{b} cy{cyin}: CY kept', 0x40 | cyin)
        for b, op, cyin in ((0, 'set1', 0), (2, 'clr1', 1), (4, 'not1', 0), (6, 'mov1', 1), (7, 'mov1', 0)):
            pin = 0x54 | cyin                                   # (bit 0 of PSWL is CY)
            nv = {'mov1': cyin, 'set1': 1, 'clr1': 0, 'not1': ((pin >> b) & 1) ^ 1}[op]
            self.psw(pin)
            L(f'        mov1    pswl.{b},cy' if op == 'mov1' else f'        {op}    pswl.{b}')
            self.spsw(f'{op} pswl.{b}', bit(pin, b, nv), 0xff)
        L('        mov     pswh,#00h', '        set1    pswh.4', '        mov     a,pswh')
        self.sreg('set1 pswh.4 (RBS0: bank 1)', 'a', 0x10)
        L('        not1    pswh.4', '        clr1    pswh.5', '        mov     a,pswh')
        self.sreg('not1 pswh.4; clr1 pswh.5', 'a', 0x00)
        self.psw(0x01)
        L('        mov1    pswh.5,cy', '        mov     a,pswh')
        self.sreg('mov1 pswh.5,cy', 'a', 0x20)
        L('        mov     pswh,#00h')
        self.psw(0)

    # conditional and unconditional branches -------------------------------------------------------------------------
    def bcc(self, ins, cond, pin, d):
        L = self.L
        t, j = self.lab('t'), self.lab('j')
        self.psw(pin)
        L(f'        {ins:7s} ${t}', '        mov     a,#0', f'        br      ${j}', f'{t}:     mov     a,#1',
          f'{j}:     nop')
        self.store(d, int(cond))

    def branches(self):
        """BC ... BNH [DS p.41]; BR !addr16, $addr16, rp1, [rp1]"""
        self.g = 'BRANCH'
        for pin in (0x00, 0x01, 0x40, 0x41, 0x04, 0x80, 0x84, 0xc0, 0x85):
            cy, z, v, s = pin & 1, (pin >> 6) & 1, (pin >> 2) & 1, (pin >> 7) & 1
            for ins, c in (('bc', cy), ('bnc', not cy), ('bz', z), ('bnz', not z), ('bv', v), ('bnv', not v),
                           ('bn', s), ('bp', not s), ('bgt', not ((v ^ s) | z)), ('bge', not (v ^ s)),
                           ('blt', v ^ s), ('ble', (v ^ s) | z), ('bh', not (z | cy)), ('bnh', z | cy)):
                self.bcc(ins, c, pin, f'{ins} PSW {pin:02x}')
        # the example of the brief: a conditional branch not taken: the PC behind it (the next instruction runs),
        # the state count 3 [DS p.41, M Table 10.1: BC $addr16 7 (3)]; taken 7
        L = self.L
        for ins, form in (('br', 'rp'), ('br', '[rp]'), ('call', 'rp'), ('call', '[rp]')):
            pass
        t = self.lab('t')
        L(f'        movw    hl,#{t}', '        mov     a,#0', '        br      hl', '        mov     a,#0eeh',
          f'{t}:     nop')
        self.store('br rp1', 0)
        t = self.lab('t')
        ea = self.dp
        self.dp += 4
        self.tl.append(('ptr', ea, t))
        L(f'        movw    de,#0{ea:04x}h', '        mov     a,#0', '        br      [de]', '        mov     a,#0eeh',
          f'{t}:     nop')
        self.store('br [rp1]', 0)
        self.spair('br [rp1]: DE kept', 'de', ea)

    def bitbranch(self):
        """BT / BF / BTCLR / BFSET on A.bit, X.bit, PSWL.bit, PSWH.bit, saddr.bit (3- and 4-byte BT), sfr.bit
        [DS p.41 - 42]: taken if the bit is 1 (BT, BTCLR) or 0 (BF, BFSET); BTCLR / BFSET change the bit only when
        taken; DBNZ r2 / saddr"""
        self.g = 'BITBR'
        L = self.L
        for kind in ('a', 'x', 'saddr', 'saddr4', 'sfr', 'pswl', 'pswh'):
            for b in (1, 6):
                for ins in ('bt', 'bf', 'btclr', 'bfset'):
                    for val in (0x42, 0xbd):
                        if kind == 'saddr4' and ins != 'bt':
                            continue
                        if kind == 'pswh':
                            if b != 1:
                                continue
                            val = 0x02 if val == 0x42 else 0x00           # IE: set / clear (DI below)
                        bv = (val >> b) & 1
                        taken = bv if ins in ('bt', 'btclr') else 1 - bv
                        newv = bit(val, b, 0) if ins == 'btclr' and taken else bit(val, b, 1) if ins == 'bfset' \
                            and taken else val
                        if kind == 'pswl':
                            if b == 6:
                                continue
                            val = (val & ~1) | 0x00
                            newv = bit(val, b, 0) if ins == 'btclr' and taken else bit(val, b, 1) if ins == 'bfset' \
                                and taken else val
                        o = {'a': 'a', 'x': 'x', 'saddr': '0fe32h', 'saddr4': '0fe32h', 'sfr': '0ff6ah',
                             'pswl': 'pswl', 'pswh': 'pswh'}[kind]
                        if kind in ('a', 'x'):
                            L(f'        mov     {kind},#0{val:02x}h')
                        elif kind in ('saddr', 'saddr4'):
                            L(f'        mov     0fe32h,#0{val:02x}h')
                        elif kind == 'sfr':
                            L(f'        mov     0ff6ah,#0{val:02x}h')
                        elif kind == 'pswl':
                            self.psw(val)
                        else:
                            L(f'        mov     pswh,#0{val:02x}h')
                        t, j = self.lab('t'), self.lab('j')
                        if kind == 'saddr4':
                            h = self.lab('h')
                            L(f'{h}:')
                            self.db(0x08, 0xb0 + b, 0x32, f'({t} - ({h} + 4)) & 0ffh')
                        else:
                            L(f'        {ins:7s} {o}.{b},${t}')
                        L('        mov     r6,#0', f'        br      ${j}', f'{t}:     mov     r6,#1', f'{j}:     nop')
                        if kind == 'pswh':
                            L('        mov     a,pswh', '        di')
                            self.store(f'{ins} pswh.{b} {val:02x}: PSWH', newv)
                        elif kind == 'pswl':
                            L('        mov     a,pswl')
                            self.store(f'{ins} pswl.{b} {val:02x}: PSWL', newv, 0xd7)
                        elif kind in ('a', 'x'):
                            self.sreg(f'{ins} {kind}.{b} {val:02x}: {kind}', kind, newv)
                        else:
                            L(f'        mov     a,{o}')
                            self.store(f'{ins} {kind}.{b} {val:02x}: byte', newv)
                        self.sreg(f'{ins} {kind}.{b} {val:02x}: taken', 'r6', taken)
        self.psw(0)
        L('        mov     pswh,#00h')
        # DBNZ: C to 0 (taken while not 0) and the saddr form across 00H (256 passes would be long: 3 passes)
        L('        mov     c,#3', '        mov     r6,#0')
        t = self.lab('t')
        L(f'{t}:     inc     r6', f'        dbnz    c,${t}')
        self.sreg('dbnz c: passes', 'r6', 3)
        self.sreg('dbnz c: C', 'c', 0)
        a = self.iram(2)
        t = self.lab('t')
        L('        mov     r6,#0', f'{t}:     inc     r6', f'        dbnz    0{a:04x}h,${t}')
        self.sreg('dbnz saddr: passes', 'r6', 2)
        self.smem('dbnz saddr: byte', a, 0)
        L('        mov     b,#1', '        mov     r6,#0')
        t = self.lab('t')
        L(f'        dbnz    b,${t}', '        inc     r6', f'{t}:     nop')
        self.sreg('dbnz b from 1: not taken', 'r6', 1)

    # calls and returns ------------------------------------------------------------------------------------------
    def calls(self):
        """CALL rp1 / [rp1] / !addr16, CALLF, CALLT (TPF = 0 and 1), BRK, RET, RETI [DS p.40]: the return address
        pushed (high byte at SP - 1, low at SP - 2), SP - 2 (BRK: the PSW above it, SP - 4, IE <- 0); RETI restores
        PC and PSW"""
        self.g = 'CALL'
        L = self.L
        # the callee: stores SP, the pushed address (POP / PUSH: the stack pair), returns
        L('        movw    sp,#0dfffh')
        for form in ('rp', '[rp]', 'callf', 'callt0', 'callt1'):
            r = self.lab('r')
            if form == 'rp':
                L('        movw    hl,#csub', '        call    hl')
            elif form == '[rp]':
                ea = self.dp
                self.dp += 4
                self.tl.append(('ptr', ea, 'csub'))
                L(f'        movw    de,#0{ea:04x}h', '        call    [de]')
            elif form == 'callf':
                L('        mov     a,#0', '        mov     !0fd90h,a')            # /EA low (the stimulus)
                L('        callf   !0a34h')
            elif form == 'callt0':
                L('        mov     a,#0', '        mov     !0fd90h,a')
                L('        callt   [005ah]')
            else:
                L('        mov     ccw,#02h')                                    # TPF = 1 [M p.67]
                L('        callt   [005ch]')
            L(f'{r}:     nop')
            if form.startswith('call') and form != 'callt1':
                L('        mov     a,#1', '        mov     !0fd90h,a')            # /EA high again
            if form == 'callt1':
                L('        mov     ccw,#00h')
            self.spair(f'{form}: SP in the callee', 'csp', 0xdffd)
            self.spair(f'{form}: the pushed PC', 'cra', r)
            self.sreg(f'{form}: reached', 'r6', 0xc5)
            self.spair(f'{form}: SP after RET', 'sp', 0xdfff)
        # BRK: PSW pushed above the PC, IE cleared, the vector at 003EH (-> 2036H in the mask ROM's table)
        r = self.lab('r')
        L('        mov     pswh,#02h')                              # IE = 1 (no request is raised)
        self.psw(0x95)
        L('        brk', f'{r}:     nop')
        L('        mov     a,pswl', '        mov     r7,a', '        mov     a,pswh', '        mov     r6,a', '        di')
        self.sreg('brk: PSWL restored by RETI', 'r7', 0x95)
        self.sreg('brk: PSWH restored by RETI', 'r6', 0x02)
        self.spair('brk: SP in the handler', 'csp', 0xdffb)
        self.spair('brk: the pushed PC', 'cra', r)
        self.spair('brk: the pushed PSW', 'cps', 0x0295)
        self.sreg('brk: PSWH (IE) in the handler', 'r5', 0x00)
        self.psw(0)

    def stack(self):
        """PUSH / POP post (bit 7 first / bit 0 first [M p.429 - 430]), PUSH / POP PSW, PUSHU / POPU (UP the
        pointer, bit 5 the PSW)"""
        self.g = 'STACK'
        L = self.L
        L('        movw    ax,#1122h', '        movw    bc,#3344h', '        movw    de,#5566h', '        movw    hl,#7788h',
          '        movw    vp,#99aah')
        L('        push    ax,bc,de,vp', '        movw    ax,sp')
        self.spair('push ax,bc,de,vp: SP', 'ax', 0xdfff - 8)
        L('        movw    hl,#0dfffh - 8')
        for k, v in enumerate((0x22, 0x11, 0x44, 0x33, 0xaa, 0x99, 0x66, 0x55)):
            L(f'        mov     a,[hl+]')
            self.store(f'push ax,bc,de,vp: byte {k}', v)
        L('        movw    ax,#0', '        movw    bc,#0', '        movw    de,#0', '        movw    vp,#0')
        L('        pop     ax,bc,de,vp')
        for rp, v in (('ax', 0x1122), ('bc', 0x3344), ('de', 0x5566), ('vp', 0x99aa)):
            self.spair(f'pop ax,bc,de,vp: {rp}', rp, v)
        self.spair('pop: SP', 'sp', 0xdfff)
        self.psw(0xc5)
        L('        mov     pswh,#10h', '        push    psw', '        mov     pswh,#00h')
        self.psw(0)
        L('        pop     psw', '        mov     a,pswl', '        mov     0fe34h,a', '        mov     a,pswh',
          '        mov     0fe35h,a', '        sel     rb0')
        self.smem('push psw; pop psw: PSWL', 0xfe34, 0xc5)
        self.smem('push psw; pop psw: PSWH', 0xfe35, 0x10)
        self.smem('push psw: high byte at SP - 1', 0xdffe, 0x10)
        self.smem('push psw: low byte at SP - 2', 0xdffd, 0xc5)
        # PUSHU / POPU: UP = E800H; bit 5 = PSW
        L('        movw    up,#0e800h', '        movw    ax,#0a1b2h', '        movw    hl,#0c3d4h')
        self.psw(0x85)
        L('        pushu   ax,psw,hl', '        movw    ax,up')
        self.spair('pushu ax,psw,hl: UP', 'ax', 0xe800 - 6)
        for k, v in enumerate((0xb2, 0xa1, 0x85, 0x00, 0xd4, 0xc3)):
            self.smem(f'pushu: byte {k}', 0xe800 - 6 + k, v)
        L('        movw    ax,#0', '        movw    hl,#0')
        self.psw(0)
        L('        popu    ax,psw,hl', '        movw    0fe2ah,ax', '        mov     a,pswl', '        mov     r7,a')
        self.psw(0)
        self.sreg('popu: PSWL', 'r7', 0x85)
        self.spair('popu: AX', '0fe2ah', 0xa1b2)
        self.spair('popu: HL', 'hl', 0xc3d4)
        self.spair('popu: UP', 'up', 0xe800)
        # POPU whose popped PSW selects another bank: the manual is silent; from the chip's stored function tests
        # (fw/itest/README.md, finding 5 and "FPGA against the chip": 22 of 3 710 tests, build/itest/res_dev.json):
        # every slot written into the bank of the start (RBL), the PSW slot's word as read (without the 72FFH mask)
        # also into the start bank's pair 5 (UP's place in the order), the final UP into the popped PSW's bank
        ua = self.ext(0x5a, 0x6b, 0x85, 0xb5, 0x7c, 0x8d)      # AX, the PSW (raw B585H: 3085H, bank 3), HL
        L(f'        movw    up,#0{ua:04x}h', '        movw    ax,#0', '        movw    hl,#0')
        self.psw(0)
        L('        popu    ax,psw,hl', '        mov     a,pswh')
        self.store('popu to bank 3: PSWH (B5H masked)', 0x30)
        L('        sel     rb0')
        for k, v in ((1, 0x6b), (0, 0x5a)):                    # A (FEF1H) first: the read goes through A
            self.smem(f'popu to bank 3: AX byte {k} in the start bank 0', 0xfef0 + k, v)
        for k, v in enumerate((0x7c, 0x8d)):
            self.smem(f'popu to bank 3: HL byte {k} in the start bank 0', 0xfefe + k, v)
        for k, v in enumerate((0x85, 0xb5)):
            self.smem(f'popu to bank 3: the raw PSW byte {k} in bank 0 pair 5', 0xfefa + k, v)
        for k in range(2):
            self.smem(f'popu to bank 3: the final UP byte {k} in bank 3 pair 5', 0xfeca + k, (ua + 6) >> 8 * k)

    # strings ------------------------------------------------------------------------------------------------------
    def strings(self):
        """MOVBK / MOVM / XCHBK / XCHM / CMPBKx / CMPMx, [DE+] and [DE-] [DS p.43, M p.459 - 466]; the compare
        strings ended by the count and by the condition; XCHM's state count judged (2 + 12n [M Table 10.1]);
        MOVBK, MOVM, XCHM, XCHBK, CMPBKE, CMPME each once with a request raised during the string (the way out,
        cpu.md 3.2.2: the handler runs once, the string's result is unchanged)"""
        self.g = 'STRING'
        L = self.L
        # MOVBK / XCHBK [DE-],[HL-]; MOVM / XCHM [DE-],A; XCHM [DE+]
        for ins, dirn in (('movbk', '-'), ('xchbk', '+'), ('xchbk', '-'), ('movm', '-'), ('xchm', '+'), ('xchm', '-')):
            n = 3
            src = [0x31 + 7 * k for k in range(n)]
            dst = [0xc0 + k for k in range(n)]
            sa = self.ext(*([0] * n)) if dirn == '+' else None
            if dirn == '+':
                for k, v in enumerate(src):
                    self.pre[sa + k] = v
                da = self.ext(*dst)
                s0, d0 = sa, da
            else:
                sa = self.ext(*src)
                da = self.ext(*dst)
                s0, d0 = sa + n - 1, da + n - 1
            step = 1 if dirn == '+' else -1
            order = list(range(n)) if dirn == '+' else list(range(n - 1, -1, -1))
            sl = self.lab('st')
            self.nstr[sl] = n
            if ins.endswith('bk'):
                L(f'        movw    hl,#0{s0:04x}h', f'        movw    de,#0{d0:04x}h', f'        mov     c,#{n}')
                L(f'{sl}:   {ins}   [de{dirn}],[hl{dirn}]')
                for k in range(n):
                    self.smem(f'{ins} [de{dirn}]: dst {k}', da + k, src[k])
                    if ins == 'xchbk':
                        self.smem(f'{ins} [hl{dirn}]: src {k}', sa + k, dst[k])
                self.spair(f'{ins} {dirn}: HL', 'hl', (s0 + step * n) & 0xffff)
            else:
                L(f'        movw    de,#0{d0:04x}h', f'        mov     c,#{n}', '        mov     a,#5bh')
                L(f'{sl}:   {ins}    [de{dirn}],a')
                # XCHM: each element (DE) <-> A in turn: A carries the previous element on
                a, mem = 0x5b, list(dst)
                for k in order:
                    if ins == 'xchm':
                        a, mem[k] = mem[k], a
                    else:
                        mem[k] = a
                self.sreg(f'{ins} {dirn}: A', 'a', a)
                for k in range(n):
                    self.smem(f'{ins} [de{dirn}]: {k}', da + k, mem[k])
            self.spair(f'{ins} {dirn}: DE', 'de', (d0 + step * n) & 0xffff)
            self.sreg(f'{ins} {dirn}: C', 'c', 0)
        # one element (n = 1: the other end of the strings' state counts, README 4.7): the element moved / exchanged,
        # DE stepped once, C = 0
        for ins, dirn in (('movbk', '+'), ('xchbk', '-'), ('movm', '+'), ('xchm', '-'), ('cmpbke', '+'),
                          ('cmpmne', '-')):
            step = 1 if dirn == '+' else -1
            sa, da = self.ext(0x4e), self.ext(0x4e if ins.startswith('cmp') else 0x2d)
            sl = self.lab('st')
            self.nstr[sl] = (1, 'condition' if ins == 'cmpmne' else 'count')   # (CMPMNE: (DE) = A ends it)
            if ins.endswith('bk') or ins == 'cmpbke':
                L(f'        movw    hl,#0{sa:04x}h', f'        movw    de,#0{da:04x}h', '        mov     c,#1')
                L(f'{sl}:   {ins:7s} [de{dirn}],[hl{dirn}]')
                if ins == 'movbk':
                    self.smem(f'{ins} n = 1: dst', da, 0x4e)
                elif ins == 'xchbk':
                    self.smem(f'{ins} n = 1: dst', da, 0x4e)
                    self.smem(f'{ins} n = 1: src', sa, 0x2d)
                self.spair(f'{ins} n = 1: HL', 'hl', (sa + step) & 0xffff)
            else:
                L(f'        movw    de,#0{da:04x}h', '        mov     c,#1', '        mov     a,#4eh')
                L(f'{sl}:   {ins:7s} [de{dirn}],a')
                if ins == 'movm':
                    self.smem(f'{ins} n = 1: dst', da, 0x4e)
                elif ins == 'xchm':
                    self.sreg(f'{ins} n = 1: A', 'a', 0x2d)
                    self.smem(f'{ins} n = 1: dst', da, 0x4e)
            self.spair(f'{ins} n = 1: DE', 'de', (da + step) & 0xffff)
            self.sreg(f'{ins} n = 1: C', 'c', 0)
        # the compare strings: [DE+] and [DE-], each ended by its condition (at element 2 of 4) and by the count
        cond = {'e': lambda r, p: (p >> Z) & 1 == 0, 'ne': lambda r, p: (p >> Z) & 1 == 1,
                'c': lambda r, p: p & 1 == 0, 'nc': lambda r, p: p & 1 == 1}
        for kind in ('bk', 'm'):
            for cc in ('e', 'ne', 'c', 'nc'):
                for dirn in ('+', '-'):
                    for endby in ('cond', 'count'):
                        n = 4
                        a_val = 0x50
                        # (DE) - (HL) or (DE) - A: element values chosen so that the condition holds on the first
                        # elements and (endby == 'cond') fails at element 2
                        ok = {'e': (0x50, 0x50), 'ne': (0x51, 0x50), 'c': (0x40, 0x50), 'nc': (0x60, 0x50)}[cc]
                        bad = {'e': (0x51, 0x50), 'ne': (0x50, 0x50), 'c': (0x60, 0x50), 'nc': (0x40, 0x50)}[cc]
                        de_v = [ok[0]] * n
                        hl_v = [ok[1]] * n
                        if endby == 'cond':
                            de_v[2], hl_v[2] = bad
                        if dirn == '-':
                            de_v, hl_v = de_v[::-1], hl_v[::-1]
                        da, ha = self.ext(*de_v), self.ext(*hl_v)
                        d0 = da if dirn == '+' else da + n - 1
                        h0 = ha if dirn == '+' else ha + n - 1
                        step = 1 if dirn == '+' else -1
                        # the manual's loop: compare, C <- C - 1, end if C = 0 or the condition
                        c, k, pin = n, 0, 0x00
                        p = pin
                        while True:
                            x = de_v[k] if dirn == '+' else de_v[n - 1 - k]
                            y = (hl_v[k] if dirn == '+' else hl_v[n - 1 - k]) if kind == 'bk' else a_val
                            _, p = alu8('cmp', x, y, p)
                            c -= 1
                            k += 1
                            endc = cond[cc](0, p)          # (the string's own end; the count's is the other)
                            if c == 0 or endc:
                                break
                        self.psw(pin)
                        sl = self.lab('st')
                        self.nstr[sl] = (k, 'condition' if endc else 'count')   # [M p.10-6 (i)]: executions until it exits
                        if kind == 'bk':
                            L(f'        movw    hl,#0{h0:04x}h', f'        movw    de,#0{d0:04x}h', f'        mov     c,#{n}')
                            L(f'{sl}:   cmpbk{cc:2s} [de{dirn}],[hl{dirn}]')
                        else:
                            L(f'        movw    de,#0{d0:04x}h', f'        mov     c,#{n}', f'        mov     a,#0{a_val:02x}h')
                            L(f'{sl}:   cmpm{cc:3s} [de{dirn}],a')
                        nm = f'cmp{kind}{cc} [de{dirn}] ({endby})'
                        self.spsw(nm, p)
                        self.sreg(f'{nm}: C', 'c', c)
                        self.spair(f'{nm}: DE', 'de', (d0 + step * k) & 0xffff)
                        if kind == 'bk':
                            self.spair(f'{nm}: HL', 'hl', (h0 + step * k) & 0xffff)
        # the way out with a request (EXIF0, level 3) raised during the string: the handler (hx4) counts in FE2EH
        L('        mov     0fe2eh,#0', '        mov     eic0,#03h', '        ei')
        for ins, form in (('movbk', 'bk'), ('movm', 'm'), ('xchm', 'm'), ('xchbk', 'bk'), ('cmpbke', 'bk'),
                          ('cmpme', 'm')):
            n = 12
            src = [0x10 + k for k in range(n)]
            dst = [0x10 + k if ins == 'cmpbke' else 0x10 if ins == 'cmpme' else 0x80 + k for k in range(n)]
            sa, da = self.ext(*src), self.ext(*dst)
            L('        mov     a,#80', '        mov     !0fd84h,a')                    # EXIF0, 80 states on
            if form == 'bk':
                L(f'        movw    hl,#0{sa:04x}h', f'        movw    de,#0{da:04x}h', f'        mov     c,#{n}')
                L(f'        {ins:7s} [de+],[hl+]')
            else:
                L(f'        movw    de,#0{da:04x}h', f'        mov     c,#{n}', '        mov     a,#10h')
                L(f'        {ins:7s} [de+],a')
            L('        mov     r6,c', '        mov     a,0fe2eh', '        mov     0fe2eh,#0')
            self.store(f'{ins} with a request: the handler ran once', 1)
            # results as without a request
            if ins == 'movbk':
                self.smem(f'{ins} with a request: last element', da + n - 1, src[-1])
            elif ins == 'movm':
                self.smem(f'{ins} with a request: last element', da + n - 1, 0x10)
            elif ins == 'xchm':
                self.smem(f'{ins} with a request: first element', da, 0x10)
                self.smem(f'{ins} with a request: last element', da + n - 1, dst[n - 2])
            elif ins == 'xchbk':
                self.smem(f'{ins} with a request: dst last', da + n - 1, src[-1])
                self.smem(f'{ins} with a request: src last', sa + n - 1, dst[-1])
            self.sreg(f'{ins} with a request: C', 'r6', 0)
            self.spair(f'{ins} with a request: DE', 'de', (da + n) & 0xffff)
        L('        di', '        mov     eic0,#47h')

    # CPU control: SEL RBn(,ALT), SWRS, the 01 prefix, NOP, MOV STBC -------------------------------------------------
    def control(self):
        """SEL RBn: RBS <- n, RSS <- 0; SEL RBn,ALT: RSS <- 1; SWRS: RSS <- not RSS [DS p.43]; with RSS = 1 the
        A / X / B / C names are R5 / R4 / R7 / R6 [M Table 3-2]"""
        self.g = 'CONTROL'
        L = self.L
        L('        sel     rb2', '        mov     a,#2ah', '        movw    hl,#2b2ch', '        sel     rb0',
          '        mov     a,0fed1h')                               # bank 2's A: FE80H + (7 - 2) x 16 + 1
        self.store('sel rb2: A of bank 2 at FED1H', 0x2a)
        L('        mov     a,0fedeh')
        self.store('sel rb2: L of bank 2 at FEDEH', 0x2c)
        L('        mov     a,pswh')
        self.store('sel rb0: PSWH', 0x00)
        # the function name A in an implied operand (MOV A,saddr) is R5 with RSS = 1; MOV r1,#byte names the
        # absolute register [M p.69, Table 3-2: "implied addressing by using the function names ... register
        # addressing by using the absolute names"]
        L('        mov     r5,#55h', '        mov     a,#11h', '        mov     0fe2ch,#66h', '        sel     rb0,alt',
          '        mov     a,0fe2ch', '        sel     rb0', '        mov     r6,a', '        mov     a,r5')
        self.store('sel rb0,alt: A (MOV A,saddr) is R5', 0x66)
        self.sreg('sel rb0,alt: R1 kept', 'r6', 0x11)
        L('        swrs', '        mov     a,pswl', '        swrs', '        mov     a,r5')
        self.store('swrs: RSS set (PSWL read into R5)', 0x20, 0x20)
        L('        mov     a,pswl')
        self.store('swrs twice: RSS clear', 0x00, 0x20)
        L('        mov     0fe2dh,#77h', '        mov     a,#0', '        swrs', '        mov     a,0fe2dh', '        swrs')
        self.sreg('swrs: R1 kept', 'a', 0x00)
        self.sreg('swrs: A (MOV A,saddr) is R5', 'r5', 0x77)
        L('        sel     rb3,alt', '        mov     a,pswh', '        sel     rb0', '        mov     a,0fec5h')
        self.store('sel rb3,alt: PSWH (bank 3 R5 at FEC5H)', 0x30)
        L('        sel     rb3,alt', '        mov     a,pswl', '        sel     rb0', '        mov     a,0fec5h')
        self.store('sel rb3,alt: RSS', 0x20, 0x20)

    def special(self):
        """MOV STBC,#byte and MOV WDM,#byte (09 44 / 09 42): four bytes, the third the complement of the fourth [DS
        encodings p.7-59: the third byte drawn as "Data" with a bar]; STBC "can be written only by executing a special
        instruction", WDM "is written only by executing a special instruction" [M p.210, p.175]. With a third byte that
        is not the complement the write does not happen and the instruction takes its states (cpu.md 7,
        open-questions.md 7 (a)). Judged: the register read back by the very next instruction (MOV A,STBC / MOV A,WDM,
        the sfr form 10 44 / 10 42); and for every wrong check byte the cycles between the marker writes to FD95H and
        FD96H (each instance behind a BR !label: the queue starts empty) equal the right instance's: kind, state
        offset, address (gate2.py). STBC in the core holds CK1 (bit 5) only (README 6: HLT / STP not built), so its
        data byte is 20H (CK1: fXX / 8 for the window, MOV STBC,#00H behind it); WDM's bytes use only its defined bits
        (PRC 4, WDI2 - 0 [M p.176]; RUN stays 0: the chip's watchdog does not start). The test bench's scratch device
        holds WDM (SDEV: the core does not own FF42H). Case 4: an ordinary MOV sfr,#byte (2B sfr byte) and SET1
        sfr.bit to the two addresses write nothing (the same sentences of the manual)"""
        self.g = 'CONTROL'
        L = self.L

        def win(name, body, reg, ref=None):
            w = self.lab('sp')
            L(f'        br      !{w}', f'{w}:     mov     !0fd95h,a')
            self.db(*body)
            L(f'        mov     a,{reg}', '        mov     !0fd96h,a')
            self.cmpwin.append((name, w, ref))
            return name

        # STBC: right (20H / DFH), then wrong with the check byte equal to the data byte, and the complement with bit 0
        # flipped; STBC = 00H in front of each (the program runs at fXX / 2 since gate 2's MOV STBC,#00H)
        r = win('mov stbc,#20h (09 44 DF 20)', (0x09, 0x44, 0xdf, 0x20), 'stbc')
        self.store('mov stbc,#20h (check DFH): STBC', 0x20)
        L('        mov     stbc,#00h', '        mov     a,stbc')
        self.store('mov stbc,#00h (check FFH): STBC', 0x00)
        win('09 44 20 20 (check = data)', (0x09, 0x44, 0x20, 0x20), 'stbc', r)
        self.store('09 44 20 20 (check = data): STBC kept', 0x00)
        win('09 44 DE 20 (check bit 0 flipped)', (0x09, 0x44, 0xde, 0x20), 'stbc', r)
        self.store('09 44 DE 20 (check bit 0 flipped): STBC kept', 0x00)
        # WDM: right 13H / ECH, wrong 05H with 05H and with FAH bit 6 flipped (BAH), right 05H / FAH, right 00H
        r = win('mov wdm,#13h (09 42 EC 13)', (0x09, 0x42, 0xec, 0x13), 'wdm')
        self.store('mov wdm,#13h (check ECH): WDM', 0x13)
        win('09 42 05 05 (check = data)', (0x09, 0x42, 0x05, 0x05), 'wdm', r)
        self.store('09 42 05 05 (check = data): WDM kept', 0x13)
        win('09 42 BA 05 (check bit 6 flipped)', (0x09, 0x42, 0xba, 0x05), 'wdm', r)
        self.store('09 42 BA 05 (check bit 6 flipped): WDM kept', 0x13)
        win('mov wdm,#05h (09 42 FA 05)', (0x09, 0x42, 0xfa, 0x05), 'wdm')
        self.store('mov wdm,#05h (check FAH): WDM', 0x05)
        # case 4: the ordinary forms to the two addresses (the assembler emits the special form for the names, so the
        # bytes are given)
        self.db(0x2b, 0x44, 0x20)
        L('        mov     a,stbc')
        self.store('mov sfr,#byte (2B 44 20): STBC not written', 0x00)
        self.db(0x2b, 0x42, 0x13)
        L('        mov     a,wdm')
        self.store('mov sfr,#byte (2B 42 13): WDM not written', 0x05)
        L('        set1    wdm.4', '        mov     a,wdm')
        self.store('set1 wdm.4: WDM not written', 0x05)
        L('        mov     wdm,#00h', '        mov     a,wdm')
        self.store('mov wdm,#00h (check FFH): WDM', 0x00)
        # RFM: Figure 8-8 [M p.238] draws bits 6, 5, 3, 2 as 0; every read of RFM by an instruction in the records
        # gave them 0 (generic-audit.md rows 4, 5). RFEN and RFLV stay 0 (no refresh cycle, no state count moves)
        L('        mov     rfm,#6fh', '        mov     a,rfm')
        self.store('mov rfm,#6fh: RFM reads 03H (bits 6, 5, 3, 2 read 0)', 0x03)
        L('        mov     rfm,#00h', '        mov     a,rfm')
        self.store('mov rfm,#00h: RFM', 0x00)

    def undefined(self):
        """09 80 - 09 97 on the plain µPD78312 (not instructions of its manual: Table 1-2 [M p.40]; generic-audit.md
        rows 1 - 3), bits 1 - 0 of the second byte: 0 (09 80, 84, 90, 94) A <- (addr16) and 1 (09 81, 85, 91, 95)
        (addr16) <- A, as the chip's function tests 1800 - 1827 show (the classes of MOV A,!addr16 / MOV !addr16,A);
        2 (09 82, 86, 92, 96) the chip's row DECC: C <- C - 1 (function tests 1804 - 1829: PSW unchanged), an
        external read at the next instruction's address (whatever the address: from internal RAM too) and 9 states
        later an external write of that byte to FFBBH (q22 11, 26; the high byte FFH is not measured: A13, A12, A9,
        A8 = 1 seen, generic-audit.md row 2); 3 (09 83, 87, 93, 97) a no-operation of four bytes (cpu.md 7,
        core_rows.txt C1: the chip writes an unknown byte to an SFR, generic-audit.md row 3). An opcode the decode has
        no instruction for (5FH, and behind every page byte that has them the first such second byte): a no-operation
        of its length (the core's choice [O], core_rows.txt C2). Judged: A, C, the PSW and the byte at
        the 09 8x form's address (unchanged, or A / the byte moved for bits 1 - 0 = 0 / 1), the next instruction runs
        (the bytes behind the opcode are an instruction of their own); between the marker writes to FD93H / FD94H
        (self.windows) the no-operations: no bus cycle but the fetches; 09 82's forms: the fetches, the read and the
        write (09 82 once more from internal RAM, where the read is the external memory's byte, not the code's); and
        with a request (EXIF0) raised around the opcode, d states after the stimulus
        write: the handler runs once and its pushed PC is the undefined instruction's own address or the one behind
        it (a request is taken at an instruction boundary, cpu.md 3.2.1), the results unchanged. d = 0 ... 9: the
        controller's take on the scan's 2-state phase (cpu.md 3.6.3) puts a request raised at d = 10 behind the next
        instruction in one phase (README 16)"""
        self.g = 'UNDEF'
        L = self.L
        nop4 = [(0x09, b) for b in (0x80, 0x81, 0x82, 0x83, 0x84, 0x85, 0x86, 0x87, 0x90, 0x91, 0x92, 0x93, 0x94,
                                    0x95, 0x96, 0x97)]
        for op in nop4 + [(0x5f,)] + self.illegal2():
            ea = self.ext(0x6d)
            body = list(op) + ([ea & 0xff, ea >> 8] if op in nop4 else [])
            name = ' '.join(f'{x:02X}' for x in op)
            mv = op[1] & 3 if op in nop4 else None          # 0: A <- (addr16), 1: (addr16) <- A, else no operation
            L('        mov     a,#3eh', '        mov     c,#4fh', '        movw    de,#0')
            self.psw(0x41)
            if mv in (0, 1):
                self.db(*body)
            else:
                w0, w1 = self.lab('uw'), self.lab('uw')
                L(f'{w0}:   mov     !0fd93h,a')
                self.db(*body)
                L(f'{w1}:   mov     !0fd94h,a')
                # 09 82's forms: the byte read at the next instruction's address is that instruction's first (09H of
                # MOV !0FD94H,A)
                self.windows.append((name, w0, w1, len(body), (w1, 0x09) if mv == 2 else None))
            L('        mov     r7,a', '        mov     a,pswl', '        mov     r6,a')
            self.sreg(f'{name}: A', 'r7', 0x6d if mv == 0 else 0x3e)
            self.sreg(f'{name}: C', 'c', 0x4e if mv == 2 else 0x4f)
            self.sreg(f'{name}: PSWL', 'r6', 0x41)
            if op in nop4:
                self.smem(f'{name}: the byte at the address', ea, 0x3e if mv == 1 else 0x6d)
            self.psw(0)
        # 09 82 from internal RAM (q22 11, 26: the read at the next instruction's address FExxH is an external cycle,
        # /RD at the pins): the code at FEA0H (bank 5's registers, not used by the program), the external memory's
        # byte at the next instruction's address A7H (the internal RAM there holds 09H, the next instruction's opcode)
        code = [0x09, 0xf1, 0x93, 0xfd, 0x09, 0x82, 0x09, 0xd1, 0x09, 0xf1, 0x94, 0xfd, 0x56]
        for k, b in enumerate(code):
            L(f'        mov     0{0xfea0 + k:04x}h,#0{b:02x}h')
        self.pre[0xfea8] = 0xa7
        L('        mov     a,#3eh', '        mov     c,#4fh')
        self.psw(0x41)
        L('        call    !0fea0h')
        self.windows.append(('09 82 from internal RAM', 0xfea0, 0xfea8, 4, (0xfea8, 0xa7)))
        L('        mov     r7,a', '        mov     a,pswl', '        mov     r6,a')
        self.sreg('09 82 from internal RAM: A', 'r7', 0x3e)
        self.sreg('09 82 from internal RAM: C', 'c', 0x4e)
        self.sreg('09 82 from internal RAM: PSWL', 'r6', 0x41)
        self.psw(0)
        # a request pending around an undefined opcode: entered normally behind it (or in front of it)
        L('        mov     0fe2eh,#0', '        mov     eic0,#03h', '        ei')
        for op in ((0x5f,), self.illegal2()[0], (0x09, 0x83)):
            name = ' '.join(f'{x:02X}' for x in op)
            for d in range(0, 10):
                ea = self.ext(0x6d)
                body = list(op) + ([ea & 0xff, ea >> 8] if op[0] == 0x09 else [])
                u, nx = self.lab('ui'), self.lab('ui')
                L('        movw    0fe30h,#0')
                L(f'        mov     a,#{d}', '        mov     !0fd84h,a')            # EXIF0, d states on
                L(f'{u}:', '        db      ' + ', '.join(f'0{x:02x}h' for x in body))
                L(f'{nx}:   mov     r7,a')
                L('        mov     a,0fe2eh', '        mov     0fe2eh,#0')
                self.store(f'{name} with a request d = {d}: the handler ran once', 1)
                # the pushed PC (the handler keeps it at FE30H / FE31H): the opcode's own address or the next one
                L('        mov     a,0fe31h', f'        mov     !0{self.st:04x}h,a', '        mov     a,0fe30h',
                  f'        mov     !0{self.st + 1:04x}h,a')
                self.checks.append((self.g, f'{name} with a request d = {d}: the pushed PC', self.st, ('pc2', u, nx),
                                    0xff, None))
                self.st += 2
                self.sreg(f'{name} with a request d = {d}: A', 'r7', d)
        L('        di', '        mov     eic0,#47h')

    def illegal2(self):
        """per page byte the first second byte the decode has no instruction for (the decoder reference
        build/hdl/decode_ref.txt names it ILLEGAL; the operand bytes 10 34 as its first line per opcode)"""
        if getattr(self, '_ill', None) is None:
            seen = {}
            for ln in open(DECREF):
                p = ln.split()
                if len(p) > 5 and p[2] == '10' and p[5] == 'ILLEGAL' and p[0] in PAGES and p[0] not in seen:
                    seen[p[0]] = int(p[1], 16)
            self._ill = [(int(pg, 16), b1) for pg, b1 in sorted(seen.items())]
        return self._ill

    # handlers, subroutines, tables -------------------------------------------------------------------------------
    def tail(self, labels=None):
        L = []
        # the callee of the CALL cases: SP, the pushed PC (POP / PUSH back), a mark in R6
        L += ['csub:   movw    ax,sp', '        movw    csp,ax', '        pop     ax', '        movw    cra,ax',
              '        push    ax', '        mov     r6,#0c5h', '        ret']
        # CALLF !0A34H with /EA low: the image's 0A34H; CALLT [005AH] with /EA low: the image's table; [005CH]
        # with TPF = 1: 805CH
        L += ['        org     0a34h', '        br      !csub',
              '        org     005ah', '        dw      csub', '        org     805ch', '        dw      csub']
        for kind, ea, lb in self.tl:                        # the pointers of BR [rp1] / CALL [rp1]
            L += [f'        org     0{ea:04x}h', f'        dw      {lb}']
        return L

    def handlers(self):
        """the handlers behind the mask ROM's vectors: EXIF0 (0004H -> 2006H) counts in FE2EH; BRK (003EH -> 2036H)
        keeps SP, the pushed PC, the pushed PSW and its own PSWH"""
        return ['hx4:    inc     0fe2eh', '        push    ax', '        mov     a,[sp+02h]', '        mov     0fe30h,a',
                '        mov     a,[sp+03h]', '        mov     0fe31h,a', '        pop     ax', '        reti',
                'hbrk:   mov     a,pswh', '        mov     r5,a', '        movw    ax,sp', '        movw    csp,ax',
                '        pop     ax', '        movw    cra,ax', '        pop     ax', '        movw    cps,ax',
                '        push    ax', '        movw    ax,cra', '        push    ax', '        reti']
