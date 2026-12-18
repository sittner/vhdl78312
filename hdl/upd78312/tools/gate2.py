#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Gate 2 (hdl/upd78312/README.md 2): directed programs written from the manual ([M] 10.6: each instruction's
function and flag columns), run on the joined core from /RESET (the mask ROM's MOV MM,#07H ; BR !2000H, then this
program at 2000H in the external image). Every result (and the PSW's low byte where the manual names flags) is
stored to external RAM with MOV !addr16,A, so it appears as a write cycle in the core's bus log; the expected bytes
are computed here from the manual's definitions (no model). Prints per group: checks, equal; the instructions used.

The cases (README 2.3): the program goes on with tools/gate2_cases.py (every class not on gates/gate2_exclude.txt,
at fXX / 2 from its MOV STBC,#00H; results by their full store address in the bus log; the test bench's SFR scratch
device, SDEV); the run ends at a write to FD91H. Then: the state counts of the brief's examples (the rows' words,
tb_core.vhd's coverage), the open rows (gates/open_rows.txt: checks tagged with a row fault), the coverage
(tools/coverage.py check: classes / rows / ROM B words / micro-addresses / branch sides / the manual's instructions;
fails when a class not excluded was not run). Verdict line: "gate2: PASS" (exit 0), "gate2: FAIL (open rows: n)" when
every failing check is a listed row fault, else "gate2: FAIL (...)" (both exit 1; since the close session, README 2.4,
no row is open and the option that let open rows pass a make target is gone). The assembler's encodings of the forms its two bugs
touched are checked against the data sheet first.

  gate2.py [--plant NAME] [--xp N] [--dinw] [--asm] [--results FILE]   (build first: tools/build_core.sh;
           --asm: assemble only; --results: every check's result, one line each, for diff)
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK, irom  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)
sys.path.insert(0, HERE)
import capcmp  # noqa: E402,F401
import counts  # noqa: E402
import coverage  # noqa: E402
import gate1  # noqa: E402
import gate2_cases  # noqa: E402

W = os.path.join(WORK, 'build', 'hdl', 'cpu3')
ASLINC = os.path.join(ROOT, 'asm', 'asl-current', 'include')     # (in git: the vendored assembler's names)
IROM = irom()                    # the internal ROM image: the test ROM (model/tools/cpuroot.py)
NST = 400000                    # states (fXX / 2 from the program's MOV STBC on); the run ends at `end`
CY, SUB, PV, AC, Z, S = 0, 1, 2, 4, 6, 7

prog = []          # asm lines
checks = []        # (group, description, address, expected byte)
addr = [0xD000]


def bit(p, n, v):
    return (p & ~(1 << n)) | (int(bool(v)) << n)


def par(v):
    return int(bin(v & 0xff).count('1') % 2 == 0)


def store(group, desc, val):
    a = addr[0]
    prog.append(f'        mov     !0{a:04x}h,a')
    checks.append((group, desc, a, val & 0xff))
    addr[0] += 1


def store_psw(group, desc, val, mask=0xd7):
    """store the PSW's low byte (bits 7 6 4 2 1 0: S Z AC P/V SUB CY; bits 5 RSS and 3 UF are 0 here)"""
    prog.append('        mov     a,pswl')
    a = addr[0]
    prog.append(f'        mov     !0{a:04x}h,a')
    checks.append((group, desc + ' PSW', a, val & mask))
    addr[0] += 1


def set_psw(p):
    prog.append(f'        mov     pswl,#0{p:02x}h')


def arith(fn, a, b, c):
    if fn in ('add', 'addc'):
        cin = c if fn == 'addc' else 0
        r = a + b + cin
        return r & 0xff, int(r > 0xff), int((a & 15) + (b & 15) + cin > 15), int(((a ^ r) & (b ^ r) & 0x80) != 0)
    cin = c if fn == 'subc' else 0
    r = a - b - cin
    return r & 0xff, int(r < 0), int((a & 15) - (b & 15) - cin < 0), int(((a ^ b) & (a ^ r) & 0x80) != 0)


def main(a):
    global prog
    plant = a[a.index('--plant') + 1] if '--plant' in a else None
    rom = open(IROM, 'rb').read()
    vec = lambda a: rom[a] | rom[a + 1] << 8                                   # noqa: E731
    prog.extend(['        cpu     78310', '        page    0', '        include "reg78310.inc"', '        org     2000h',
                 '        br      !start',
                 # the mask ROM's vectors lead into the external image: EXIF0 (0004H), BRK (003EH)
                 f'        org     0{vec(4):04x}h', '        br      !hx4', f'        org     0{vec(0x3e):04x}h',
                 '        br      !hbrk',
                 '        org     2100h', 'start:  di',
                 '        mov     rfm,#00h', '        movw    sp,#0dfffh',
                 '        mov     stbc,#00h'])           # fCLK = fXX / 2 (CK1 = 0): four times the states per second
    # ---- 8-bit ALU, A with an immediate, a register, saddr, [DE] (10.6.2 - 10.6.4) ---------------------------
    pairs = [(0x12, 0x34), (0xff, 0x01), (0x7f, 0x01), (0x80, 0x80), (0x0f, 0x01), (0x00, 0x00), (0x99, 0x66)]
    for fn in ('add', 'addc', 'sub', 'subc', 'and', 'or', 'xor', 'cmp'):
        for k, (x, y) in enumerate(pairs):
            for cyin in (0, 1):
                form = ('#', 'r', 's', 'm')[k % 4]
                if form == 'm':
                    prog.extend(['        movw    de,#0d800h', f'        mov     a,#0{y:02x}h', '        mov     [de],a'])
                set_psw(cyin)
                prog.append(f'        mov     a,#0{x:02x}h')
                if form == '#':
                    prog.append(f'        {fn:7s} a,#0{y:02x}h')
                elif form == 'r':
                    prog.append(f'        mov     b,#0{y:02x}h')
                    prog.append(f'        {fn:7s} a,b')
                elif form == 's':
                    prog.append(f'        mov     0fe40h,#0{y:02x}h')
                    prog.append(f'        {fn:7s} a,0fe40h')
                else:
                    prog.append(f'        {fn:7s} a,[de]')
                p = cyin
                if fn in ('and', 'or', 'xor'):
                    r = {'and': x & y, 'or': x | y, 'xor': x ^ y}[fn]
                    p = bit(bit(bit(bit(p, S, r & 0x80), Z, r == 0), PV, par(r)), SUB, 0)
                else:
                    r, cy, ac, v = arith('sub' if fn == 'cmp' else fn, x, y, cyin)
                    p = bit(bit(bit(bit(bit(bit(p, S, r & 0x80), Z, r == 0), AC, ac), PV, v), SUB,
                                fn in ('sub', 'subc', 'cmp')), CY, cy)
                    if fn == 'cmp':
                        r = x
                if plant == 'expect' and fn == 'add' and k == 0:
                    r ^= 1
                g = f'ALU {form}'
                store(g, f'{fn} {x:02x},{y:02x} cy{cyin}', r)
                store_psw(g, f'{fn} {x:02x},{y:02x} cy{cyin}', p)
    # ---- INC / DEC (CY kept), INCW / DECW (no flags) ---------------------------------------------------------
    for x in (0x00, 0x0f, 0x7f, 0x80, 0xff):
        for fn in ('inc', 'dec'):
            set_psw(0x01)
            prog.append(f'        mov     a,#0{x:02x}h')
            prog.append(f'        {fn}     a')
            r, cy, ac, v = arith('add' if fn == 'inc' else 'sub', x, 1, 0)
            p = bit(bit(bit(bit(bit(1, S, r & 0x80), Z, r == 0), AC, ac), PV, v), SUB, fn == 'dec')
            store('INC/DEC', f'{fn} {x:02x}', r)
            store_psw('INC/DEC', f'{fn} {x:02x}', p)
    for x in (0x00ff, 0xffff, 0x1000):
        for fn in ('incw', 'decw'):
            prog.append(f'        movw    de,#0{x:04x}h')
            prog.append(f'        {fn}    de')
            prog.append(f'        movw    ax,de')
            r = (x + 1) & 0xffff if fn == 'incw' else (x - 1) & 0xffff
            store('INCW/DECW', f'{fn} {x:04x} A', r >> 8)
            prog.append('        mov     a,x')
            store('INCW/DECW', f'{fn} {x:04x} X', r)
    # ---- MULU / DIVUW / MULUW / DIVUX (10.6.5) ------------------------------------------------------------------
    for x, y in ((0x12, 0x34), (0xff, 0xff), (0x80, 0x02)):
        prog += [f'        mov     a,#0{x:02x}h', f'        mov     c,#0{y:02x}h', '        mulu    c']
        store('MUL/DIV', f'mulu {x:02x}*{y:02x} A', (x * y) >> 8)
        prog.append('        mov     a,x')
        store('MUL/DIV', f'mulu {x:02x}*{y:02x} X', x * y)
    for x, y in ((0x1234, 0x56), (0xffff, 0xff), (0x0100, 0x03)):
        prog += [f'        movw    ax,#0{x:04x}h', f'        mov     c,#0{y:02x}h', '        divuw   c']
        q, rm = x // y, x % y
        store('MUL/DIV', f'divuw {x:04x}/{y:02x} A', q >> 8)
        prog.append('        mov     a,x')
        store('MUL/DIV', f'divuw {x:04x}/{y:02x} X', q)
        prog.append('        mov     a,c')
        store('MUL/DIV', f'divuw {x:04x}/{y:02x} C', rm)
    for x, y in ((0x1234, 0x5678), (0xffff, 0xffff)):
        prog += [f'        movw    ax,#0{x:04x}h', f'        movw    bc,#0{y:04x}h', '        muluw   bc']
        pr = x * y
        store('MUL/DIV', f'muluw A', pr >> 24)
        prog.append('        mov     a,x')
        store('MUL/DIV', f'muluw X', pr >> 16)
        prog.append('        mov     a,b')
        store('MUL/DIV', f'muluw B', pr >> 8)
        prog.append('        mov     a,c')
        store('MUL/DIV', f'muluw C', pr)
    for x, y in ((0x12345678, 0x1234), (0xffffffff, 0xffff)):
        prog += [f'        movw    ax,#0{x >> 16:04x}h', f'        movw    de,#0{x & 0xffff:04x}h',
                 f'        movw    bc,#0{y:04x}h', '        divux   bc']
        q, rm = x // y, x % y
        prog.append('        push    ax')
        for nm, v in (('b', rm >> 8), ('c', rm)):
            prog.append(f'        mov     a,{nm}')
            store('MUL/DIV', f'divux {nm}', v)
        prog.append('        movw    ax,de')
        store('MUL/DIV', 'divux d', q >> 8)
        prog.append('        mov     a,x')
        store('MUL/DIV', 'divux e', q)
        prog.append('        pop     ax')
        store('MUL/DIV', 'divux a', q >> 24)
        prog.append('        mov     a,x')
        store('MUL/DIV', 'divux x', q >> 16)
    # ---- shifts and rotations (10.6.7) ---------------------------------------------------------------------------
    for x in (0x81, 0x5a):
        for ins in ('ror', 'rol', 'rorc', 'rolc', 'shr', 'shl'):
            for n in (1, 3):
                set_psw(0x01)
                prog += [f'        mov     a,#0{x:02x}h', f'        {ins:7s} a,{n}']
                v, cy = x, 1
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
                p = bit(bit(bit(1, CY, cy), PV, par(v)), SUB, 0)
                if ins in ('shr', 'shl'):
                    p = bit(bit(bit(p, S, v & 0x80), Z, v == 0), AC, 0)
                store('SHIFT', f'{ins} {x:02x},{n}', v)
                store_psw('SHIFT', f'{ins} {x:02x},{n}', p)
    # ---- ADJ4 after a decimal ADD / SUB (10.6.8) ------------------------------------------------------------------
    for x, y, fn in ((0x19, 0x28, 'add'), (0x99, 0x01, 'add'), (0x45, 0x17, 'sub'), (0x10, 0x01, 'sub')):
        prog += [f'        mov     a,#0{x:02x}h', f'        {fn}     a,#0{y:02x}h', '        adj4']
        dx = int(f'{x:x}'); dy = int(f'{y:x}')
        r = (dx + dy) % 100 if fn == 'add' else (dx - dy) % 100
        store('ADJ4', f'{x:02x} {fn} {y:02x}', int(str(r), 16))
    # ---- ROR4 / ROL4 [rp] (10.6.7) -------------------------------------------------------------------------------
    for ins in ('ror4', 'rol4'):
        prog += ['        movw    hl,#0d810h', '        mov     a,#2bh', '        mov     [hl],a', '        mov     a,#13h',
                 f'        {ins}    [hl]']
        na = 0x10 | (0xb if ins == 'ror4' else 0x2)
        nm = 0x32 if ins == 'ror4' else 0xb3
        store('ROR4/ROL4', f'{ins} A', na)
        prog.append('        mov     a,[hl]')
        store('ROR4/ROL4', f'{ins} mem', nm)
    # ---- the Boolean processor (10.6.9) ---------------------------------------------------------------------------
    prog += ['        mov     0fe41h,#0a5h', '        set1    0fe41h.1', '        clr1    0fe41h.0', '        not1    0fe41h.7',
             '        mov     a,0fe41h']
    store('BIT', 'set1 clr1 not1 saddr', 0x26)
    prog += ['        clr1    cy', '        mov1    cy,0fe41h.1', '        mov     a,#00h', '        mov1    a.4,cy']
    store('BIT', 'mov1 cy,saddr.1; mov1 a.4,cy', 0x10)
    prog += ['        and1    cy,0fe41h.0', '        mov1    a.0,cy']
    store('BIT', 'and1 cy,saddr.0', 0x10)
    prog += ['        or1     cy,/0fe41h.0', '        mov1    a.1,cy']
    store('BIT', 'or1 cy,/saddr.0', 0x12)
    prog += ['        xor1    cy,0fe41h.2', '        mov1    a.2,cy']
    store('BIT', 'xor1 cy,saddr.2', 0x12)
    prog += ['        set1    cy', '        not1    cy', '        mov1    a.7,cy', '        set1    cy', '        mov1    a.6,cy']
    store('BIT', 'set1 / not1 cy', 0x52)
    prog += ['        mov     a,#80h', '        bt      a.7,$bt1', '        mov     a,#11h', 'bt1:    bf      a.6,$bt2',
             '        mov     a,#22h', 'bt2:    nop']
    store('BIT', 'bt / bf taken', 0x80)
    # ---- branches, DBNZ, CALL / RET, PUSH / POP, XCH (10.6.10 - 10.6.13) -------------------------------------------
    prog += ['        mov     a,#05h', '        cmp     a,#05h', '        bz      $b1', '        mov     a,#0eeh',
             'b1:     bnz     $b2', '        add     a,#10h', 'b2:     nop']
    store('BRANCH', 'bz taken, bnz not taken', 0x15)
    prog += ['        mov     a,#00h', '        mov     c,#07h', 'l1:     add     a,#03h', '        dbnz    c,$l1']
    store('BRANCH', 'dbnz loop', 21)
    prog += ['        mov     a,#01h', '        call    !sub1', '        add     a,#01h']
    store('BRANCH', 'call / ret', 0x42)
    prog += ['        movw    ax,#1234h', '        push    ax', '        movw    ax,#0000h', '        pop     bc',
             '        mov     a,b']
    store('STACK', 'push ax / pop bc', 0x12)
    prog.append('        mov     a,c')
    store('STACK', 'push ax / pop bc', 0x34)
    prog += ['        mov     a,#33h', '        mov     b,#44h', '        xch     a,b']
    store('XCH', 'xch a,b', 0x44)
    # ---- strings (10.6.14) ---------------------------------------------------------------------------------------
    prog += ['        movw    hl,#0d820h', '        mov     a,#5ah', '        mov     [hl+],a', '        mov     a,#6bh',
             '        mov     [hl+],a', '        mov     a,#7ch', '        mov     [hl+],a',
             '        movw    hl,#0d820h', '        movw    de,#0d830h', '        mov     c,#03h', 'g2mbk:  movbk   [de+],[hl+]',
             '        movw    de,#0d831h', '        mov     a,[de]']
    store('STRING', 'movbk', 0x6b)
    prog += ['        movw    de,#0d840h', '        mov     a,#99h', '        mov     c,#04h', 'g2mvm:  movm    [de+],a',
             '        mov     a,0fe00h', '        movw    de,#0d843h', '        mov     a,[de]']
    store('STRING', 'movm', 0x99)
    prog += ['        mov     a,c']
    store('STRING', 'movm C', 0)
    # ---- every class not on the exclusion list (tools/gate2_cases.py) -----------------------------------------------
    cs = gate2_cases.Cases(0x9000)
    cs.nstr.update({'g2mbk': 3, 'g2mvm': 4})        # the strings of the first groups (C = 3, 4)
    cs.body()
    prog += cs.prog
    prog.append('        mov     !0fd91h,a')         # the test bench ends the run
    prog.append('fin:    br      fin')
    prog.append('sub1:   add     a,#40h')
    prog.append('        ret')
    prog += cs.handlers()
    prog += cs.tail()
    prog.append('        end')
    asm = os.path.join(W, 'gate2.asm')
    open(asm, 'w').write('\n'.join(prog) + '\n')
    lst = os.path.join(W, 'gate2.lst')
    r = subprocess.run([gate1.ASL, '-q', '-L', '-i', ASLINC, '-olist', lst, '-o',
                        os.path.join(W, 'gate2.p'), asm], capture_output=True, text=True)
    if r.returncode or re.search(r'berlappende Belegung|overlapping', r.stdout + r.stderr, re.I):
        # (an overlap is a warning to the assembler: the program ran into a fixed table; rows session)
        sys.exit('gate2: asl: ' + r.stdout[-3000:] + r.stderr[-2000:])
    binf = os.path.join(W, 'gate2.bin')
    subprocess.run([gate1.P2BIN, '-q', os.path.join(W, 'gate2.p'), binf, '-r', '$0-$ffff', '-l', '0'], check=True)
    img = bytearray(open(binf, 'rb').read())
    for ad, v in cs.pre.items():
        img[ad] = v
    open(binf, 'wb').write(img)
    lab = {}
    for ln in open(lst, errors='replace'):
        mm = re.match(r'\s*\d+/\s*([0-9A-F]+) :.*?\s(\w+):\s', ln)
        if mm:
            lab[mm.group(2).lower()] = int(mm.group(1), 16)
    # the assembler's encodings the program relies on, against the data sheet's operation codes [DS encodings,
    # p.7-35 ff.]: ALU saddr,saddr = 0111 1fff (fff: ADD 0, ADDC 1, SUB 2, SUBC 3, AND 4, XOR 5, OR 6, CMP 7);
    # ADDW / SUBW / CMPW AX,sfrp = 01H, 0001 11ff (ff: 01, 10, 11) (two bugs of the assemblers)
    fn = {'add': 0, 'addc': 1, 'sub': 2, 'subc': 3, 'and': 4, 'xor': 5, 'or': 6, 'cmp': 7}
    encbad = []
    for ln in open(lst, errors='replace'):
        mm = re.match(r'\s*\d+/\s*[0-9A-F]+ : ((?:[0-9A-F]{2} )+)\s+(\w+)\s+(\S+)', ln)
        if not mm:
            continue
        by, mn, op = mm.group(1).split(), mm.group(2).lower(), mm.group(3).lower()
        if mn in fn and re.fullmatch(r'0fe[0-9a-f]{2}h,0fe[0-9a-f]{2}h', op) and int(by[0], 16) != 0x78 + fn[mn]:
            encbad.append(ln.strip())
        w = {'addw': 0x1d, 'subw': 0x1e, 'cmpw': 0x1f}.get(mn)
        if w and re.fullmatch(r'ax,0ff[2-9a-f][0-9a-f]h', op) and by[:2] != ['01', '%02X' % w]:
            encbad.append(ln.strip())
    if encbad:
        sys.exit('gate2: the assembler encodes against the data sheet:\n  ' + '\n  '.join(encbad[:8]))
    if '--asm' in a:
        print(f'gate2: assembled ({len(checks) + len(cs.checks)} checks)')
        return 0
    gate1.results_arg(a)
    gate1.DINW = '--dinw' in a          # bus_din only in the clock ending at H (tb_core.vhd)
    gate1.XP = int(a[a.index('--xp') + 1]) if '--xp' in a else 1
    log, dt = gate1.simulate(binf, NST, 'gate2', ('-gSDEV=true',))
    # every byte the program wrote to external memory, by its full address (the store areas are written once)
    mem, end = {}, None
    for ln in open(log):
        p = ln.split()
        if p[0] == 'end':
            end = int(p[1])
            break
        if p[1] == 'W' and len(p) >= 8:
            mem[int(p[5], 16) << 8 | int(p[7], 16)] = int(p[3], 16)
    allc = [(g, d, ad, w, 0xff, None) for g, d, ad, w in checks] + cs.checks
    groups, bad, openf = {}, [], {}
    # the bus windows of the undefined opcodes (gate2_cases.Cases.windows): between the marker writes to FD93H and
    # FD94H no write and no cycle outside the code from the first marker to a queue's length behind the second (the
    # fetches; a data cycle of the opcode, e.g. 09 80's read of its address, falls outside). 09 82's forms (an
    # (address, byte) pair): the next instruction's address has two cycles, the first an external read (R: the data
    # read, also when the address is in internal RAM) and the second its fetch; behind the read exactly one write, of
    # the byte to FFBBH; every other cycle a fetch. (Not judged: the 9 states from the read to the write of q22 11, 26.
    # The core's fetches go between them: internal-RAM code is fetched ahead like external code, README 6.)
    wins, cur = [], None
    for ln in open(log):
        p = ln.split()
        if p[0] == 'end':
            break
        if p[1] not in ('-', 'R', 'W') or len(p) < 8:
            continue
        ad16 = int(p[5], 16) << 8 | int(p[7], 16)
        if p[1] == 'W' and ad16 == 0xfd93:
            cur = []
        elif p[1] == 'W' and ad16 == 0xfd94 and cur is not None:
            wins.append(cur)
            cur = None
        elif cur is not None:
            cur.append((p[1], ad16, int(p[0]), p[3]))
    at = lambda x: x if isinstance(x, int) else lab[x.lower()]     # noqa: E731
    for k, (name, w0, w1, nb, decc) in enumerate(cs.windows):
        cyc = wins[k] if k < len(wins) else None
        lo, hi = at(w0), at(w1) + 12
        if decc is None:
            ok = cyc is not None and all(kd != 'W' and lo <= a_ <= hi for kd, a_, _, _ in cyc)
            extra = [] if cyc is None else [f'{kd} {a_:04x}' for kd, a_, _, _ in cyc if kd == 'W' or not lo <= a_ <= hi]
            desc = f'{name}: no bus cycle but the fetches ({nb} bytes)'
        else:
            nx, want = at(decc[0]), decc[1]
            wr = [j for j, c in enumerate(cyc or []) if c[0] == 'W']
            rd = [j for j, c in enumerate(cyc or []) if c[1] == nx]
            ok = (cyc is not None and len(wr) == 1 and len(rd) == 2 and cyc[rd[0]][0] == 'R' and rd[0] < wr[0] and
                  cyc[wr[0]][1:4:2] == (0xffbb, f'{want:02X}') and
                  all(lo <= c[1] <= hi for j, c in enumerate(cyc) if j not in wr))
            extra = [] if cyc is None else [f'{kd} {a_:04x} {d_}' for kd, a_, _, d_ in cyc if
                                            kd == 'W' or a_ == nx or not lo <= a_ <= hi]
            desc = f'{name}: the fetches, a read at {nx:04X}H, the write of {want:02X}H to FFBBH ({nb} bytes)'
        gate1.result('UNDEF', 'pass' if ok else 'FAIL', desc, f'{"no window" if cyc is None else len(cyc)} cycles',
                     ' '.join(extra[:4]), None)
        groups.setdefault('UNDEF', [0, 0])
        groups['UNDEF'][0] += 1
        groups['UNDEF'][1] += ok
        if not ok:
            bad.append(f'    UNDEF: {desc}: {"no window" if cyc is None else ", ".join(extra[:4])}')
    # the special forms' windows (gate2_cases.Cases.special): the cycles from the marker write to FD95H to the one to
    # FD96H, each as (kind, state offset from FD95H's cycle, address: the code's relative to the window's label);
    # an instance with a wrong check byte must equal its reference (the right one) in all three
    cwins, cur = [], None
    for ln in open(log):
        p = ln.split()
        if p[0] == 'end':
            break
        if p[1] not in ('-', 'R', 'W') or len(p) < 8:
            continue
        ad16 = int(p[5], 16) << 8 | int(p[7], 16)
        if p[1] == 'W' and ad16 == 0xfd95:
            cur = [int(p[4]), []]
        elif cur is not None:
            cur[1].append((p[1], int(p[4]) - cur[0], ad16))
            if p[1] == 'W' and ad16 == 0xfd96:
                cwins.append(cur[1])
                cur = None
    cw = {}
    for k, (name, w, ref) in enumerate(cs.cmpwin):
        lo = lab[w.lower()]
        cyc = cwins[k] if k < len(cwins) else None
        cw[name] = None if cyc is None else [(kd, dt_, f'+{a_ - lo}' if lo <= a_ < lo + 32 else f'{a_:04X}')
                                             for kd, dt_, a_ in cyc]
        if ref is None:
            continue
        a_, b_ = cw[ref], cw[name]
        ok = a_ is not None and b_ is not None and a_ == b_
        desc = f'{name}: the cycles and states equal {ref}\'s'
        fmt = lambda c: 'no window' if c is None else ' '.join(f'{x[0]}{x[1]}@{x[2]}' for x in c)   # noqa: E731
        gate1.result('CONTROL', 'pass' if ok else 'FAIL', desc, fmt(b_)[:200], fmt(a_)[:200], None)
        groups.setdefault('CONTROL', [0, 0])
        groups['CONTROL'][0] += 1
        groups['CONTROL'][1] += ok
        if not ok:
            bad.append(f'    CONTROL: {desc}: {fmt(b_)[:160]} against {fmt(a_)[:160]}')
    for g, desc, ad, want, mask, op in allc:
        if isinstance(want, tuple) and want[0] == 'pc2':
            # a pushed PC that may be either of two boundaries (the undefined opcodes with a request): two bytes,
            # high first, equal to one of the two labels' addresses
            hi, lo = mem.get(ad), mem.get(ad + 1)
            got = None if hi is None or lo is None else hi << 8 | lo
            ok = got in (lab[want[1].lower()], lab[want[2].lower()])
            gate1.result(g, 'pass' if ok else 'FAIL', desc, f'got {"----" if got is None else "%04x" % got}',
                         f'want {lab[want[1].lower()]:04x} or {lab[want[2].lower()]:04x}', op)
            groups.setdefault(g, [0, 0])
            groups[g][0] += 1
            groups[g][1] += ok
            if not ok:
                bad.append(f'    {g}: {desc}: got {"----" if got is None else "%04x" % got}')
            continue
        if isinstance(want, tuple):
            want = (lab[want[1].lower()] >> (8 * want[0])) & 0xff
        got = mem.get(ad)
        ok = got is not None and got & mask == want & mask
        gate1.result(g, 'pass' if ok else 'FAIL', desc, f'got {"--" if got is None else "%02x" % got}',
                     f'want {want & mask:02x} mask {mask:02x}', op)
        groups.setdefault(g, [0, 0])
        groups[g][0] += 1
        groups[g][1] += ok
        if not ok:
            if op:
                openf.setdefault(op, []).append(desc)
            else:
                bad.append(f'    {g}: {desc}: got {"--" if got is None else "%02x" % got}, want {want & mask:02x}'
                           f'{"" if mask == 0xff else " (mask %02x)" % mask}')
    for g, (n, e) in groups.items():
        print(f'  {g}: {e} / {n}')
    for b in bad[:60]:
        print(b)
    if len(bad) > 60:
        print(f'    ... {len(bad) - 60} more')
    ins = sorted({ln.split()[0] for ln in prog if ln.startswith('        ') and ln.split()[0] not in
                  ('cpu', 'page', 'include', 'org', 'end', 'db', 'dw')})
    print(f'  mnemonics used ({len(ins)}): ' + ' '.join(ins))
    tot = sum(e for n, e in groups.values())
    # the state counts against the manual's Table 10.1 (tools/counts.py, README 4.7): every class and form gate 2
    # runs, the row's words per instance (tb_core.vhd's COV .rows) under the one rule; written to W/counts.txt
    # (`make hdl-cpu-counts-table` copies it to gates/counts.txt)
    nstr = {lab[k.lower()]: n for k, n in cs.nstr.items()}
    res, skip = counts.compare(lst, os.path.join(W, 'gate2.cov.rows'), nstr)
    cntv = counts.write_table(res, skip, os.path.join(W, 'counts.txt'))
    rows = {}
    if os.path.exists(coverage.OPEN):
        for ln in open(coverage.OPEN):
            if ln.strip() and not ln.startswith('#'):
                rows[ln.split('|')[0].strip()] = ln.strip()
    # an open count is listed when open_rows.txt has a line "Sn | count | FORM | CONDITION | ..."
    cnt_ids = {}
    for k, ln in rows.items():
        p = [x.strip() for x in ln.split('|')]
        if len(p) > 3 and p[1] == 'count':
            cnt_ids[(p[2], p[3])] = k
    ncnt = len(res)
    for c, sig, f, ct, man, src, meas, sfr, v, note in res:
        ms = ' '.join(f'{w}x{n}' for w, n in sorted(meas.items()))
        gate1.result('state count', 'pass' if v in ('equal', 'capture overrides', 'accepted against the manual') else 'FAIL',
                     f'{c} {sig}: {f} ({ct})', f'words {ms} +{"/".join(map(str, sorted(sfr)))}',
                     f'manual {man} {v}', cnt_ids.get((f, ct)) or cnt_ids.get((f, '*')))
        if v == 'open':
            k = cnt_ids.get((f, ct)) or cnt_ids.get((f, '*'))
            print(f'  state count OPEN: class {c} {sig}: {f} ({ct}): manual {man} ({src}), words {ms} '
                  f'+ SFR accesses {"/".join(map(str, sorted(sfr)))}{"; " + note if note else ""}'
                  + ('' if k else '  (NOT on gates/open_rows.txt)'))
            if k:
                openf.setdefault(k, []).append(f'{f} ({ct}) (state count)')
            else:
                bad.append(f'    state count {f} ({ct}): open and not on gates/open_rows.txt')
    print(f'  state counts: {ncnt} class / form entries: ' + ', '.join(f'{k} {n}' for k, n in sorted(cntv.items()))
          + f'; instances not compared {sum(skip.values())} (W/counts.txt)')
    okc = cntv.get('equal', 0) + cntv.get('capture overrides', 0) + cntv.get('accepted against the manual', 0)
    # the open rows (gates/open_rows.txt): row faults against the manual, not repaired here (each is settled by a capture or accepted as built)
    for k in sorted(set(rows) | set(openf)):
        print(f'  open row {k}: {rows.get(k, "(not on gates/open_rows.txt)")[:300]}')
        print(f'      failing here: {len(openf.get(k, []))}: ' + '; '.join(openf.get(k, [])[:6]))
    print(f'gate2: {tot} / {len(allc) + len(cs.windows) + sum(r is not None for _, _, r in cs.cmpwin)} checks equal, state counts {okc} / {ncnt} ({dt:.0f} s simulation, {end} '
          f'states)')
    cov = coverage.check([os.path.join(W, 'gate2.cov')])
    unlisted = [k for k in openf if k not in rows]
    if bad or cov or unlisted:
        print(f'gate2: FAIL ({len(bad)} checks fail that are on no open row; coverage '
              f'{"FAIL" if cov else "pass"}; open rows: {len(openf)})')
        return 1
    if openf:
        print(f'gate2: FAIL (open rows: {len(openf)})')
        return 1
    print('gate2: PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
