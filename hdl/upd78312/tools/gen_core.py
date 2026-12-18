#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The µPD78312 core's generated tables (hdl/upd78312/README.md 1), from the micro-ROM file
build/hdl/ucode_rom.txt (cpu.md 4: the micro-program, the decode, the operand former's table). Its own parser: it
does not import the CPU machine.

  gen_core.py OUT_DIR [--plant NAME]

Writes OUT_DIR/upd78312_tab_pkg.vhd in the form of docs/upd78312/two-phase.md 5.1 / 5.2 (one ROM read per edge):
  ROMA      2048 x 9   micro-ROM A (block, read at M): per address the word number of the word there, a branch
                       entry (bit 8 = 1), or "end of row" (254; a row's first address: its first word left the ROM)
  ROMB      256 x UWB  micro-ROM B (block, read at B): the decoded words; 249 - 252 the reset words, 254 / 255 none
  BRT       64 x 43    the branch table (LUTs): condition, and for "holds" / "does not hold" the successor's address,
                       word number and "end of row" (every chain resolved to one decision)
  PG1, PG2  256 x 6, 416 x 7   page tables (LUTs): the decode ROM's address of a two-byte opcode
  DECR      2048 x 9   the decode ROM (block, read at M): b0, or 256 + 16 x block + b1 3-0 -> class
  CLS       512 x 23   the class table (block, read at B): base, tail, bytes, first-word kind, prefix, decode's take
  FRM       512 x 71   the former's control word per class (block, read at B)
  FWK_K, FWK_KEEP, TAILS, ENTC   the first-word kinds' byte need, the tails, the entry classes (LUTs)
and stops on a failed check (two-phase.md 3 and 5.1: one file name per word, no Rd word and no word behind a Wa naming
a file register, no tail behind a row ending in Wa, every first word one of six kinds without a transfer, one
condition per decision, at most 64 entries and 248 words; and the older ones: no cycle word loads AD from its own
pass, no word writes the flags and makes a bit operation). Prints per table depth, width and style.
--plant uword: INC R8's pass becomes dec (gate 5).
--plant xit_movm: MOVM's way out disabled (its `xit` resolved as "continue": gate 3 must fail on it).
--plant rowlen: one word with no field more in ADJ4's row (only gate 2's state-count comparison sees it).
--plant dbnz: one word with no field inserted into `row 3 DBNZ saddr,TGT` between its read and its write (one state more per pass:
the monitor's delay loop in external code; gate 1 must fail on it)."""
import ast
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core_rows  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'model', 'tools'))
import headers  # noqa: E402  (the licence header the generated file starts with)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)
ROM = os.path.join(WORK, 'build', 'hdl', 'ucode_rom.txt')
ORDER = ('x', 'alu', 'bus', 'k', 'keep', 'bit', 'ad', 'dbl', 'spc', 'sp', 'n', 'z', 'clr', 'ack', 'stop', 'stby', 'rst')

SRC = ('NONE', 'FILE', 'BP', 'D', 'I', 'TG', 'L', 'LVL', 'PC', 'PSW', 'Q', 'QT', 'SP', 'TGM', 'U')
FSEL = ('R0', 'R1', 'RA', 'RC', 'RAX', 'RDE', 'RXR', 'R54', 'R76', 'RU', 'RT', 'RB', 'RX', 'RS', 'RNP', 'RMP', 'RMC')
SINKS = ('TA', 'TB', 'AD', 'AS', 'BP', 'DO', 'DOL', 'DOH', 'PC', 'PCL', 'PCH', 'PSW', 'PSWL', 'PSWH', 'Q', 'SPC',
         'BANK', 'BANKL')
AFN = ('none', 'add', 'adj', 'cmp', 'd4a', 'd4m', 'dec', 'ds', 'inc', 'ms', 'op', 'pa', 'pb', 'sh', 'sl', 'sr', 'stp')
BK = ('none', 'Ra', 'Rd', 'Wa', 'J', 'Jf', 'j', 'jt')
BSEL = ('AD', 'AS', 'VEC', 0, 1, 'P', 'bit', 'NEXTX', 'BBX', 'SFR4')
BOP = (False, 'test', 'cy', 'mod', 'msend', 'ie0', True)
NOP = (None, 0, 7, 'inc', 'dec')
SPF = (None, 'inc', 'dec')
ACK = (None, 'bus', 'int', 'ms', 'ret')
KF = {0: 0, 2: 2, 3: 3, 4: 4, 'T': 7}
BRK = ('none', '?', '/', 'exit', 'if', 'jmp', 'turn', 'xit')
CND = (None, 'T', 'cc', 'end', 'lb', 'nz', 'z', 'xit')
FN = {'add': 0, 'adc': 1, 'sub': 2, 'sbc': 3, 'and': 4, 'xor': 5, 'or': 6}
CC = {'c': 0, 'nc': 1, 'z': 2, 'nz': 3, 'v': 4, 'nv': 5, 's': 6, 'ns': 7, 'gt': 8, 'ge': 9, 'lt': 10, 'le': 11,
      'h': 12, 'nh': 13}
EC = {'e': 0, 'ne': 1, 'c': 2, 'nc': 3}
BF = {'clr': 0, 'set': 1, 'not': 2, 'mov': 3, 'and': 4, 'or': 5, 'xor': 6}
MODE = {'+': 1, '-': 2, 'D': 3, 'P': 4, 'S': 5, 'X16': 6, 'X8': 7}

# the decoded micro-word: (name, bits), packing order
UWF = [('src', 4), ('fsel', 5), ('frd', 1), ('fwr', 1), ('fbyte', 2)] + [(f'ld_{s.lower()}', 1) for s in SINKS] + [
    ('afn', 5), ('aw', 1), ('af', 1), ('bk', 3), ('bsel', 4), ('bhl', 2), ('bop', 3), ('ad', 1), ('spc', 1), ('z', 1),
    ('clr', 1), ('spm', 2), ('nop', 3), ('ack', 3), ('rst', 1), ('k', 3), ('keep', 1), ('dbl', 1), ('stop', 1),
    ('stby', 1)]
UWB = sum(b for _, b in UWF)


def die(m):
    sys.exit(f'gen_core: CHECK FAILED: {m}')


def load():
    R = dict(fields={}, words={}, br={}, rows=[], cls={}, dec={}, ent={}, out=[], reg=[], opf=[])
    for ln in open(ROM):
        p = ln.rstrip('\n').split('\t')
        t = p[0]
        if t == 'field':
            R['fields'][p[1]] = [ast.literal_eval(x) for x in p[2:]]
        elif t == 'w':
            R['words'][int(p[1])] = [int(x) for x in p[2:]]
        elif t == 'b':
            R['br'][int(p[1])] = (p[2], ast.literal_eval(p[3]), int(p[4]))
        elif t == 'tails':
            R['tails'] = [ast.literal_eval(x) for x in p[1:]]
        elif t == 'row':
            R['rows'].append((int(p[1]), int(p[2]), int(p[3]), ast.literal_eval(p[4])))
        elif t == 'cls':
            R['cls'][int(p[1])] = ast.literal_eval(p[2])
        elif t == 'dec':
            R['dec'][(int(p[1], 16), None if p[2] == '--' else int(p[2], 16))] = int(p[3])
        elif t == 'ent':
            R['ent'][int(p[1])] = int(p[2])
        elif t == 'out':
            R['out'].append((int(p[1]), p[2], ast.literal_eval(p[3]), ast.literal_eval(p[4])))
        elif t == 'reg':
            R['reg'].append((int(p[1]), int(p[2]), ast.literal_eval(p[3])))
        elif t == 'opf':
            R['opf'].append((int(p[1]), int(p[2]), p[3], ast.literal_eval(p[4]), ast.literal_eval(p[5]),
                             ast.literal_eval(p[6])))
    R['wd'] = {a: {f: R['fields'][f][i] for f, i in zip(ORDER, ix)} for a, ix in R['words'].items()}
    return R


def uw_of(wd):
    v = {n: 0 for n, _ in UWF}
    x = wd['x']
    if x:
        src, sinks = x[0], x[1:]
        names = [s for s in (src,) + sinks if s[0] == 'R']
        if len(names) > 1:
            die(f'two file names in one word: {x}')
        if src[0] == 'R':
            v['src'], v['frd'] = SRC.index('FILE'), 1
        else:
            v['src'] = SRC.index('TG' if src in ('TG', 'JD') else src)
        other = [s for s in sinks if s[0] != 'R']
        if len(other) > 3:
            die(f'more than three sinks: {x}')
        for s in other:
            v[f'ld_{s.lower()}'] = 1
        if names:
            n = names[0]
            base = {'RNPL': 'RNP', 'RNPH': 'RNP', 'RMCL': 'RMC'}.get(n, n)
            v['fsel'] = FSEL.index(base)
            v['fbyte'] = 1 if n in ('RNPL', 'RMCL') else 2 if n == 'RNPH' else 0
            if n in sinks:
                v['fwr'] = 1
    if wd['alu']:
        fn, part, fl = wd['alu']
        v['afn'], v['aw'], v['af'] = AFN.index(fn), int(part == 'w'), int(bool(fl))
        # the multiply / divide step's partial result reaches TB through L (two-phase.md 4.4): every step word
        # without `clr` carries the transfer L>TB
        if fn in ('ms', 'ds') and not wd['clr']:
            if x:
                die(f'a step word with a transfer of its own: {x}')
            v['src'], v['ld_tb'] = SRC.index('L'), 1
    b = wd['bus']
    if b:
        kind = b if isinstance(b, str) else b[0]
        v['bk'] = BK.index(kind)
        if isinstance(b, tuple):
            v['bsel'] = BSEL.index(b[1])
            v['bhl'] = 1 if len(b) > 2 and b[2] == 'H' else 2 if len(b) > 2 and b[2] == 'L' else 0
    v['bop'] = BOP.index(wd['bit'])
    for f in ('ad', 'spc', 'z', 'clr', 'rst', 'keep', 'dbl', 'stop', 'stby'):
        v[f] = int(bool(wd[f]))
    v['spm'] = SPF.index(wd['sp'])
    v['nop'] = NOP.index(wd['n'])
    v['ack'] = ACK.index(wd['ack'])
    v['k'] = KF[wd['k']]
    # PSW has one edge (S): the flags of a pass are computed from the PSW before the state, so a word that writes them
    # does not also write the PSW by its transfer (a bit operation is applied on top of the transfer: allowed)
    if any(v[f'ld_{s}'] for s in ('psw', 'pswl', 'pswh', 'bank', 'bankl')) and v['af']:
        die(f'a word writes the PSW by its transfer and by the flags of its pass: {wd}')
    return v


def pack(v):
    r, sh = 0, 0
    for n, b in UWF:
        if not 0 <= v[n] < 1 << b:
            die(f'field {n} = {v[n]}')
        r |= v[n] << sh
        sh += b
    return r


# ---- the operand former -------------------------------------------------------------------------------------------
def bitexpr(bits):
    """the gathered opcode bits as a VHDL unsigned expression (bit 0 first)"""
    if not bits:
        return None
    return "'0' & " + ' & '.join(f'b{byte}({bit})' for byte, bit in reversed(bits))


def former_expr(fm):
    kind, k, pf = fm
    if kind == 'b':
        return f'x"00" & b{k}'
    if kind == 'w':
        return f'b{k + 1} & b{k}'
    if kind == 'j':
        return f'sx(b{k})'
    if kind == 's':
        return f"saddr(b{k}, {'pre' if pf else chr(39) + '0' + chr(39)})"
    if kind == 'u':
        return f'ulist(b{k})'
    die(f'former {fm}')


def desc_reg(spec):
    """a 'reg' line's register: (kind, 4 bit sources, rss flag) -> (VHDL expression of the 8-bit descriptor)"""
    kind, srcs, flag = spec
    bits = []
    for s in reversed(srcs):
        if s[0] == 'c':
            bits.append(f"'{s[1]}'")
        else:
            bits.append(f'b{s[0]}({s[1]})')
    hi = "'1' & " + ("'1'" if kind == 'R16' else "'0'") + ' & ' + ("'1'" if flag else "'0'") + " & '0' & "
    return hi + ' & '.join(bits)


def desc_tab(val):
    """a base / idx / reg table value -> 8-bit descriptor integer"""
    if val is None:
        return 0
    if val == 'SP':
        return 0x80 | 0x10
    num, rss = val
    return 0x80 | (0x20 if rss else 0) | num


def vconst(v, width):
    return f'to_unsigned({v}, {width})'


def gen_form(R, out):
    """per class the opr record; classes with the same text share one branch of the case"""
    ops = {}
    for cl, i, part, fm, bits, tab in R['opf']:
        ops.setdefault(cl, {}).setdefault(i, {})[part] = (fm, bits, tab)
    regs = {(cl, i): spec for cl, i, spec in R['reg']}
    outs = {}
    for cl, nm, bits, tab in R['out']:
        outs.setdefault(cl, {})[nm] = (bits, tab)
    body = {}
    percls = {}
    tabs = []                                  # constant arrays: (name, width, values)

    def table(name_hint, bits, tab, conv, width):
        """VHDL expression for a part's table over opcode bits"""
        if not bits:
            v = conv(tab[()])
            return vconst(v, width)
        n = len(bits)
        vals = []
        for j in range(1 << n):
            pat = tuple((j >> q) & 1 for q in range(n))
            vals.append(conv(tab[pat]) if pat in tab else 0)
        key = (width, tuple(vals))
        for nm, w, vv in tabs:
            if (w, vv) == key:
                break
        else:
            nm = f'T{len(tabs)}'
            tabs.append((nm, width, tuple(vals)))
        return f'{nm}(to_integer(unsigned\'({bitexpr(bits)})))'

    def vpart(spec, width=16):
        fm, bits, tab = spec
        t = table('v', bits, tab, lambda v: 0 if v is None else v, width) if (bits or tab.get(()) not in (None, 0)) \
            else None
        if fm is None:
            return t if t else vconst(0, width)
        f = former_expr(fm)
        return f'({f}) or {t}' if t else f

    for cl, (nb, sig) in sorted(R['cls'].items()):
        a = {}                                 # field -> expression

        def put(f, e):
            if f in a and a[f] != e:
                die(f'class {cl} {sig}: two values for {f}')
            a[f] = e
        pass                                   # the byte count is in the class table (CLS)
        for i in (0, 1):
            if (cl, i) in regs:
                put(f'r{i}', desc_reg(regs[(cl, i)]))
        nind = 0
        for i, parts in sorted(ops.get(cl, {}).items()):
            kind = parts['kind'][2][()]
            if kind in ('R8', 'R16', 'ALT'):
                continue
            if kind == 'SP':                       # MOVW SP,...: the cycle goes to SP's address FFFCH
                put(f'ma{i}', vconst(0xfffc, 16))
                continue
            if kind == 'MEM':
                put(f'ma{i}', vpart(parts['v']))
            elif kind in ('IMM', 'LIST', 'RB'):
                put('imm', vpart(parts['v']))
            elif kind == 'TGT':
                put('tg', vpart(parts['v']))
            elif kind == 'IND':
                mode = parts['mode'][2][()]
                if nind == 0:
                    put('mode', vconst(MODE[mode], 3))
                bn = 'rb' if nind == 0 else 'rs'
                put(bn, table('b', parts['base'][1], parts['base'][2], lambda v: desc_tab(v) | (0x40 if v not in
                                                                                                  (None, 'SP') else 0),
                              8))
                if nind == 0:
                    # the index register: a byte (A, B) in the base-index mode, a pair (DE, HL) in [VP+DE] /
                    # [VP+HL] ([M p.327 (10-80)], base index addressing: "the 8/16 bit register (A, B, DE, HL)")
                    put('rx', table('x', parts['idx'][1], parts['idx'][2],
                                    lambda v: desc_tab(v) | (0x40 if mode == 'X16' and v is not None else 0), 8))
                    put('mpp' if mode == 'S' else 'imm', vpart(parts['v']))
                nind += 1
            elif kind == 'BIT':
                if i != int(outs.get(cl, {}).get('bsel', ((), {(): 0}))[1][()]):
                    continue
                if 'v' in parts:
                    put('mab', vpart(parts['v']))
                    fm, bits, tab = parts['v']
                    if fm is None and set(tab.values()) <= {65534, 65535}:
                        put('o_bpsw', vconst(1, 1))      # the byte is the PSW's: the Boolean processor takes it
                put('bitn', table('n', parts['bit'][1], parts['bit'][2], lambda v: v, 3))
                put('binv', table('i', parts['inv'][1], parts['inv'][2], lambda v: int(bool(v)), 1))
                put('bsr8', table('s', parts['sp'][1], parts['sp'][2], lambda v: int(v == 'R8'), 1))
                if 'reg' in parts:
                    put('rt', table('r', parts['reg'][1], parts['reg'][2], desc_tab, 8))
            else:
                die(f'class {cl}: operand kind {kind}')
        conv = {'fn': (FN, 3), 'cc': (CC, 4), 'ec': (EC, 2), 'bf': (BF, 3), 'stp': ({'inc': 0, 'dec': 1}, 1),
                'pb': (None, 4), 'shin': (None, 2)}
        for nm, (bits, tab) in outs.get(cl, {}).items():
            m, w = conv.get(nm, (None, 1))
            put('o_' + nm, table(nm, bits, tab, (lambda v, m=m: m[v]) if m else (lambda v: int(v)), w))
        text = ''.join(f'      o.{f} := {e};\n' for f, e in sorted(a.items()))
        body.setdefault(text, []).append(cl)
        percls[cl] = dict(a)
    w = out.write
    for nm, width, vals in tabs:
        w(f'  type {nm}_t is array (0 to {len(vals) - 1}) of unsigned({width - 1} downto 0);\n')
        w(f'  constant {nm} : {nm}_t := (' + ', '.join(f'to_unsigned({v}, {width})' for v in vals) + ');\n')
    return body, percls, tabs


# ---- the operand former's control word (FRM): hand-designed rules, one small select per operand --------------------
# The instruction set forms every operand in a handful of ways (two-phase.md 5, the operand former). Each operand has its
# own short list of rules; the class ROM holds the rule number, upd78312_seq.vhd holds the multiplexers (written by
# hand). A class that needs a rule not listed here stops the generator: the list is the design.
ROT = "{C0,C4,C1,C5,C2,C6,C3,C7}"        # a pair number rotated: bit 0 -> bit 2 (as "b(0) b(2) b(1)")
N3 = "{0,1,2,3,4,5,6,7}"
FNT = "{0,1,2,3,4,5,6,0}"
RULES = {
    # 16-bit values
    'imm': [None, 'x"00"b1', 'x"00"b2', 'x"00"b3', 'b2b1', 'b3b2', '#100', 'ulist(b1)', N3 + '[b1(2)b1(1)b1(0)]',
            N3 + '[b1(5)b1(4)b1(3)]'],
    'tg': ['sx(b1)', 'sx(b2)', 'sx(b3)', 'b2b1', '(x"00"b1) or {800,900,A00,B00,C00,D00,E00,F00}[b0(2)b0(1)b0(0)]'],
    'ma0': ["saddr(b1, '0')", "saddr(b2, '0')", 'saddr(b1, pre)', '(x"00"b1) or #FF00', '#FFFC', 'b2b1', 'b3b2',
            '{FF44,FF42}[b1(1)]'],
    'ma1': ["saddr(b1, '0')", 'saddr(b1, pre)', '(x"00"b1) or #FF00', '#FFFC', 'b3b2'],
    'mab': ["saddr(b2, '0')", "saddr(b1, '0')", '(x"00"b2) or #FF00', '{FFFE,FFFF}[b1(3)]', '#FFFE'],
    'mpp': ["saddr(b1, '0')", '{' + ','.join('%X' % (0x40 + 2 * i) for i in range(32)) + '}[b0(4)b0(3)b0(2)b0(1)b0(0)]'],
    # register descriptors (valid | pair | rss | sp | number)
    'r0': [None, "'1''0''1''0''0''0''0''1'", "'1''1''1''0''0''0''0''0'", "'1''1''0''0''0'b1(0)b1(2)b1(1)",
           "'1''0''0''0'b1(7)b1(6)b1(5)b1(4)", "'1''1''0''0''0'b1(7)b1(6)b1(5)", "'1''0''0''0''0'b0(2)b0(1)b0(0)",
           "'1''0''0''0''0'b1(2)b1(1)b1(0)", "'1''1''0''0''0''1'b0(1)b0(0)", "'1''0''1''0''0''0''1'b0(0)",
           "'1''1''0''0''0'b0(0)b0(2)b0(1)"],
    'r1': [None, "'1''0''1''0''0''0''0''1'", "'1''1''1''0''0''0''0''0'", "'1''1''0''0''0'b1(0)b1(2)b1(1)",
           "'1''0''0''0''0'b1(2)b1(1)b1(0)", "'1''0''0''0''0'b0(2)b0(1)b0(0)"],
    'rb': [None, '#C6', '#C4', '{C6,C7}[b1(4)]', '{C6,C7}[b1(5)]', '{C6,C7}[b0(0)]', '{C6,C7,C4,C5}[b1(5)b1(4)]',
           '{C6,90,C7,C5,C4,0,0,0}[b1(6)b1(5)b1(4)]', ROT + '[b1(2)b1(1)b1(0)]'],
    'rx': [None, '{A1,A3}[b1(5)]', '{C6,C7}[b1(4)]'],
    'rs': [None, '#C7'],
    'rt': [None, '{A0,A1}[b1(3)]'],
    # small fields from opcode bits
    'bitn': [None, N3 + '[b1(2)b1(1)b1(0)]', N3 + '[b0(2)b0(1)b0(0)]'],
    'binv': [None, '{0,1}[b1(4)]'],
    'o_fn': [None, '#2', FNT + '[b1(2)b1(1)b1(0)]', FNT + '[b0(2)b0(1)b0(0)]', '{2,0}[b0(0)]', '{2,0}[b1(0)]',
             '{0,2}[b0(1)]'],
    'o_left': [None, '{0,1}[b0(0)]'],
    'o_shin': [None, '{2,1,0,0}[b1(7)b1(6)]'],
    'o_shf': [None, '#1', '{0,1}[b1(7)]'],
}
ZERO = {'#0'}                                # an explicit zero is rule 0 (None) where the list has one
CONSTF = [('mode', 3), ('o_cc', 4), ('o_ec', 2), ('o_bf', 3), ('o_pb', 4), ('o_stp', 1), ('bsr8', 1), ('o_ror', 1),
          ('o_wide', 1), ('o_ts', 1), ('o_brk', 1), ('o_bsel', 1), ('o_cs', 1), ('o_ms16', 1), ('o_icnt', 1),
          ('o_rss', 1), ('o_usr', 1), ('o_bpsw', 1)]


def frm_layout():
    lay, sh = [], 0
    for f, rules in RULES.items():
        b = max(1, (len(rules) - 1).bit_length())
        lay.append((f, sh, b)); sh += b
    for f, b in CONSTF:
        lay.append((f, sh, b)); sh += b
    return lay, sh


def norm_expr(e, tabs):
    import re
    tv = {nm: vals for nm, _, vals in tabs}
    e = re.sub(r'to_unsigned\((\d+), \d+\)', lambda q: '#%X' % int(q.group(1)), e)
    e = re.sub(r"\(to_integer\(unsigned'\('0' & ((?:b\d\(\d\)(?: & )?)+)\)\)\)", r'[\1]', e).replace(' & ', '')
    return re.sub(r'(T\d+)\[', lambda q: '{' + ','.join('%X' % x for x in tv[q.group(1)]) + '}[', e)


def encode_frm(percls, tabs):
    """per class the FRM word; dies on a rule the hand design does not have"""
    lay, width = frm_layout()
    words, used = {}, {f: set() for f in RULES}
    for cl, a in percls.items():
        v = 0
        for f, sh, b in lay:
            if f in RULES:
                if f not in a:
                    code = 0
                else:
                    e = norm_expr(a[f], tabs)
                    if e in ZERO and RULES[f][0] is None:
                        code = 0
                    elif e in RULES[f]:
                        code = RULES[f].index(e)
                    else:
                        die(f'class {cl}: operand {f} formed as {e}: not a rule of the hand-designed former')
                used[f].add(code)
            else:
                e = norm_expr(a[f], tabs) if f in a else '#0'
                if not e.startswith('#'):
                    die(f'class {cl}: {f} = {e} is not a constant of the class')
                code = int(e[1:], 16)
            if not 0 <= code < 1 << b:
                die(f'class {cl}: {f} code {code} does not fit {b} bits')
            v |= code << sh
        words[cl] = v
    for f, u in used.items():
        idle = [i for i in range(len(RULES[f])) if i not in u and not (i == 0 and RULES[f][0] is None)]
        if idle:
            die(f'operand {f}: rules {idle} of the hand design are used by no class')
    return lay, width, words, used


# the first word of a row leaves the micro-ROM (two-phase.md 5.1 item 2): its kind is 3 bits of the class table
FWK = ((0, False, False), (2, False, False), (3, False, False), (4, False, False), (4, True, False), (0, False, True))
FWK_NAME = ('no byte', '$2', '$3', '$4', '^4', 'STBY')
W_END = 254                                  # ROM A's "end of row" marker; ROM B's entry 254 is all zero
W_NONE = 255                                 # ROM B's "no word"


def insert_gap(R, p):
    """a planted fault: a word with no field at address p, every address from p on one higher"""
    def sh(a):
        return a + 1 if a >= p else a
    gap = [R['fields'][f].index(next(v for v in R['fields'][f] if v in (None, False, 0))) for f in ORDER]
    R['words'] = {sh(a): ix for a, ix in R['words'].items()}
    R['words'][p] = gap
    R['br'] = {sh(a): (k, c, sh(t)) for a, (k, c, t) in R['br'].items()}
    R['rows'] = [(sh(b), e + 1 if e >= p else e, t, k) for b, e, t, k in R['rows']]
    R['wd'] = {a: {f: R['fields'][f][i] for f, i in zip(ORDER, ix)} for a, ix in R['words'].items()}


def insert_branch(R, p, b):
    """a branch word at address p (it takes no state), every address from p on one higher"""
    def sh(a):
        return a + 1 if a >= p else a
    R['words'] = {sh(a): ix for a, ix in R['words'].items()}
    R['br'] = {sh(a): (k, c, sh(t) if t >= 0 else t) for a, (k, c, t) in R['br'].items()}
    R['br'][p] = b
    R['rows'] = [(sh(b0), e + 1 if e >= p else e, t, k) for b0, e, t, k in R['rows']]
    R['wd'] = {a: {f: R['fields'][f][i] for f, i in zip(ORDER, ix)} for a, ix in R['words'].items()}


def apply_core_rows(R, CL):
    """the core's differences from the chip's rows (core_rows.txt, tools/core_rows.py; README 4.6): its own rows laid
    out behind the chip's, the decode entries it redirects, the classes it gives another row (R['crow'])"""
    bycls = {}
    for c, k in R['cls'].items():
        bycls.setdefault(k, c)
    end = max(r[1] for r in R['rows'])
    none_t = R['tails'].index(None)
    keys = {k for r in R['rows'] for k in r[3]}
    for eid, key, words, why in CL['rows']:
        if key in keys:
            die(f'core_rows {eid}: the row {key} exists')
        for i, w in enumerate(words):
            x = {f: next(v for v in R['fields'][f] if v in (None, False, 0)) for f in ORDER}
            for f, v in w.items():
                if f not in ORDER or v not in R['fields'][f]:
                    die(f'core_rows {eid}: word {i}: {f} = {v!r} is no value of the micro-ROM\'s fields')
                x[f] = v
            R['wd'][end + i] = x
        R['rows'].append((end, end + len(words), none_t, [key]))
        keys.add(key)
        end += len(words)
    for (b0, b1), (eid, key, why) in CL['dec'].items():
        if (b0, b1) not in R['dec']:
            die(f'core_rows {eid}: the opcode {b0:02X} {b1} is not in the decode')
        if key not in bycls:
            die(f'core_rows {eid}: no class {key}')
        R['dec'][(b0, b1)] = bycls[key]
    R['crow'] = {}
    for key, (eid, rk, why) in CL['cls'].items():
        if key not in bycls or rk not in keys:
            die(f'core_rows {eid}: class {key} or row {rk} unknown')
        R['crow'][key] = rk


def file_names(w):
    x = w['x']
    return [s for s in (x or ()) if s[0] == 'R']


def main(a):
    od = a[0]
    plant = a[a.index('--plant') + 1] if '--plant' in a else None
    R = load()
    CL = core_rows.load()
    # every string has the way out (cpu.md 3.2.2, 7; two-phase.md 5.1 item 4): XCHM and XCHBK get the `xit` the rows
    # give MOVBK, MOVM and the compare strings, behind a complete element (behind the word that writes C back)
    for sig in ('XCHM [+],R8', 'XCHBK [+],[+]'):
        base, end = [(r[0], r[1]) for r in R['rows'] if (2, sig) in r[3]][0]
        p = [a for a in range(base, end) if a not in R['br'] and R['wd'][a]['x'] == ('L', 'RC')
             and R['br'].get(a + 1, ('',))[0] != 'xit'][-1] + 1
        insert_branch(R, p, ('xit', None, -1))
    if plant == 'dbnz':
        insert_gap(R, [r for r in R['rows'] if (3, 'DBNZ saddr,TGT') in r[3]][0][0] + 3)
    if plant == 'rowlen':
        # one word with no field more in ADJ4's row (behind its first word): the function is unchanged, only gate 2's
        # state-count comparison against Table 10.1 sees it (README 4.7)
        insert_gap(R, [r for r in R['rows'] if (1, 'ADJ4 ') in r[3]][0][0] + 1)
    apply_core_rows(R, CL)
    wd, br = R['wd'], R['br']
    rows = sorted(R['rows'])
    bases = {r[0] for r in rows}
    ends = {r[1] for r in rows}
    # rows are contiguous: a row's end is the next row's base (or the marker behind the last row)
    for k in range(1, len(rows)):
        if rows[k][0] != rows[k - 1][1]:
            die(f'rows not contiguous at {rows[k][0]}')
    # ---- the first words: six kinds (two-phase.md 5.1 item 2) ----------------------------------------------------
    fkind = {}
    for base, end, tail, keys in rows:
        if base in br:
            die(f'row {keys[0]}: the first word is a branch word')
        w = wd[base]
        k = KF[w['k']]
        stby = bool(w['stby'])
        rest = {f: v for f, v in w.items() if f not in ('k', 'keep', 'stby') and v not in (None, False, 0)}
        if stby and rest == {'x': ('PC', 'SPC')}:
            rest = {}                        # STBY's PC>SPC: the bus unit's own action on the kind (two-phase.md 8.5)
        if rest:
            die(f'row {keys[0]}: the first word has more than its byte need: {rest}')     # check 4 of section 3
        kk = (k, bool(w['keep']), stby)
        if kk not in FWK:
            die(f'row {keys[0]}: first word {kk} is not one of the six kinds')
        fkind[base] = FWK.index(kk)
    # ---- the strings' way out (cpu.md 3.2.2: "it ends, behind an element, by a branch to its own address; the
    # ordinary entry follows, the pushed PC is the string's address, and the RETI starts it again"): five words the
    # `xit` decisions share, behind the last row: PC - 2 (the string's own address: every string is two bytes) into
    # PC and the branch target, L <- C (the rows' tail L>RC writes C back unchanged; no flag is written), the branch
    # word J, Jf; the row ends there and the request is taken at the next row's start.
    def mkw(**kw):
        w = {f: next(v for v in R['fields'][f] if v in (None, False, 0)) for f in ORDER}
        w.update(kw)
        return w
    XEXIT = max(r[1] for r in rows) + 1
    xw = [mkw(x=('PC', 'TA'), alu=('dec', 'w', False)), mkw(x=('L', 'TA'), alu=('dec', 'w', False), spc=True),
          mkw(x=('L', 'PC')), mkw(x=('RC', 'TA'), alu=('pa', 'b', False), bus='J'), mkw(bus='Jf')]
    for i, w in enumerate(xw):
        for f, v in w.items():
            if v not in R['fields'][f]:
                die(f'exit word {i}: {f} = {v!r} is no value of the field')
        wd[XEXIT + i] = w
    xit_movm = [a for a, (k, c, t) in br.items() if k == 'xit'
                and [r for r in rows if r[0] <= a < r[1]][0][3][0][1].startswith('MOVM')]
    # ---- micro-ROM B: the distinct words; A: per address a word number, a branch number or "end of row" -----------
    words, widx, roma = [], {}, [W_END] * 2048
    for adr, w in sorted(wd.items()):
        if adr in bases:
            continue                         # a first word: its kind is in the class table
        v = uw_of(w)
        if plant == 'uword' and adr == [r for r in R['rows'] if (1, 'INC R8') in r[3]][0][0] + 1:
            v['afn'] = AFN.index('dec')
        p = pack(v)
        if p not in widx:
            widx[p] = len(words)
            words.append(p)
        roma[adr] = widx[p]
    if len(words) > 248:
        die(f'{len(words)} distinct words (at most 248: 249 - 252 the reset words, 254 end, 255 no word)')
    brl = sorted(br)
    if len(brl) > 64:
        die('more than 64 branch entries')
    for j, adr in enumerate(brl):
        roma[adr] = 0x100 | j
    for b in bases | ends:
        roma[b] = W_END
    for adr, (k, c, tg) in br.items():
        if tg in bases and [r for r in rows if r[0] <= adr < r[1]][0][0] == tg:
            die(f'the branch at {adr} turns to its row\'s first word')

    # the branch table: each entry resolved to one decision (two-phase.md 5.1): (condition, the side where it holds,
    # the side where it does not), each side (address, word number, end of row)
    def leaf(s):
        return (s, W_END if s in ends else roma[s], 1 if s in ends else 0)

    def resolve(adr, depth=0):
        """-> ('w', leaf) or ('c', cond, holds, fails) with holds / fails leaves"""
        if depth > 4:
            die(f'branch chain at {adr}')
        if adr not in br:
            return ('w', leaf(adr))
        k, c, tg = br[adr]
        if k == 'xit':                       # a string's way out: a request pending -> the exit words
            if plant == 'xit_movm' and adr in xit_movm:
                return resolve(adr + 1, depth + 1)
            fail = resolve(adr + 1, depth + 1)
            if fail[0] != 'w':
                die(f'xit at {adr}: a decision reads two conditions')
            return ('c', 'xit', leaf(XEXIT), fail[1])
        if k in ('/', 'jmp', 'turn'):
            return resolve(tg, depth + 1)
        if k in ('?', 'if'):
            hold, fail = resolve(adr + 1, depth + 1), resolve(tg, depth + 1)
        elif k == 'exit':
            hold, fail = resolve(tg, depth + 1), resolve(adr + 1, depth + 1)
        else:
            die(f'branch kind {k}')
        if hold[0] != 'w' or fail[0] != 'w':
            die(f'branch at {adr}: a decision reads two conditions')
        return ('c', c, hold[1], fail[1])

    brt, nsucc2 = [], 0
    for adr in brl:
        r = resolve(adr)
        if r[0] == 'w':
            brt.append((0, r[1], r[1]))
        else:
            brt.append((CND.index(r[1]), r[2], r[3]))
            nsucc2 += 1
    for c, h, f in brt:
        for s, wn, e in (h, f):
            if not e and (s in br or wn >= 0x100):
                die(f'branch entry resolves to a branch word at {s}')

    # ---- checks (two-phase.md 3 and 5.1) ---------------------------------------------------------------------------
    def succs(adr):
        """the addresses that can run after the word at adr (None: the row's end)"""
        r = resolve(adr + 1)
        lv = [r[1]] if r[0] == 'w' else [r[2], r[3]]
        return [None if e else s for s, wn, e in lv]

    nwords2 = 0
    for adr, w in wd.items():
        bus = w['bus']
        bk = bus if isinstance(bus, str) or bus is None else bus[0]
        if adr in bases:
            continue
        if len(set(succs(adr))) > 1:
            nwords2 += 1
        if w['ad'] and bk in ('Ra', 'Wa') and isinstance(bus, tuple) and bus[1] == 'AD':
            die(f'word {adr}: a cycle through AD loads AD from its own pass')
        if w['alu'] and w['alu'][2] and w['bit']:
            die(f'word {adr}: flags and a bit operation')
        if len(file_names(w)) > 1:                                                   # check 1
            die(f'word {adr}: two file names')
        if bk == 'Rd' and file_names(w):                                             # check 2
            die(f'word {adr}: an Rd word names a file register')
        if bk == 'Wa':                                                               # check 3
            for s in succs(adr):
                if s is None:
                    row = [r for r in rows if r[0] <= adr < r[1]][0]
                    if R['tails'][row[2]] is not None:
                        die(f'word {adr}: a row ending in Wa has a tail')
                elif file_names(wd[s]):
                    die(f'word {adr}: the word behind a Wa names a file register')
    for t in R['tails']:
        if t is not None and not (t[0] in ('L', 'D') and len(t) == 2 and t[1][0] == 'R'):
            die(f'tail {t}')
    # ---- decode: the page tables (LUTs) and one decode ROM (block RAM) ---------------------------------------------
    dec = R['dec']
    pages = sorted({b0 for b0, b1 in dec if b1 is not None})
    if len(pages) > 32:
        die('more than 32 page bytes')
    pg1 = [(0x20 | pages.index(b0)) if b0 in pages else 0 for b0 in range(256)]
    blocks, bidx, pg2 = [], {}, []
    for pg in pages:
        for hi in range(16):
            blk = tuple(dec.get((pg, hi * 16 + lo), 0x1ff) for lo in range(16))
            if blk not in bidx:
                bidx[blk] = len(blocks)
                blocks.append(blk)
            pg2.append(bidx[blk])
    if 256 + 16 * len(blocks) > 2048 or len(blocks) > 128:
        die(f'{len(blocks)} decode blocks do not fit the decode ROM')
    decr = [0x1ff] * 2048
    for b0 in range(256):
        if b0 not in pages:
            c = dec.get((b0, None))
            decr[b0] = c if c is not None else 0x1ff
    for k, blk in enumerate(blocks):
        for lo in range(16):
            decr[256 + 16 * k + lo] = blk[lo]
    # ---- the class table: base, tail, bytes, first-word kind, prefix, bytes the decode takes ----------------------
    nd = {}
    for (b0, b1), c in dec.items():
        n = 1 if b1 is None else 2
        if nd.setdefault(c, n) != n:
            die(f'class {c} is decoded from one and from two bytes')
    for k, c in R['ent'].items():
        if nd.setdefault(c, 0) != 0:
            die(f'class {c} is an entry class and decoded from opcodes')
    rowof = {}
    for base, end, tail, keys in R['rows']:
        for k in keys:
            rowof[k] = (base, end, tail)
    for k, rk in R['crow'].items():                  # the core's class -> row entries (core_rows.txt)
        rowof[k] = rowof[rk]
    ncls = len(R['cls'])
    prefix_cls = [c for c, v in R['cls'].items() if v == (1, '01 prefix')][0]
    clst = []
    for c in range(512):
        if c in R['cls'] and R['cls'][c] in rowof:
            base, end, tail = rowof[R['cls'][c]]
            clst.append((base, tail, R['cls'][c][0], fkind[base], int(c == prefix_cls), nd.get(c, 1)))
        else:
            clst.append((0, 6, 1, 0, 0, 1))
    # every byte of an instruction is taken from the queue by its row (rows session): the decode removes the opcode's
    # first byte, a word's k (or the first-word kind) the rest, while the class table's byte count only counts them
    # into PC; a row that takes fewer bytes than its class has would leave bytes in the queue behind a PC past them
    for c in range(512):
        if c in R['cls'] and R['cls'][c] in rowof and R['cls'][c][0] >= 2:
            base, end, tail = rowof[R['cls'][c]]
            ks = [FWK[fkind[base]][0]] + [KF[wd[a]['k']] for a in range(base + 1, end) if a in wd and a not in br]
            if max(k for k in ks if k != 7) < R['cls'][c][0]:
                die(f'class {c} {R["cls"][c]}: its row takes at most {max(k for k in ks if k != 7)} bytes')
    tails = []
    for t in R['tails']:
        if t is None:
            tails.append((0, 0, 0))
        else:
            tails.append((1, int(t[0] == 'D'), FSEL.index(t[1])))
    entc = [R['ent'].get(k, 0x1ff) for k in range(16)]
    # ---- write ------------------------------------------------------------------------------------------------------
    os.makedirs(od, exist_ok=True)
    with open(os.path.join(od, 'upd78312_tab_pkg.vhd'), 'w') as out:
        w = out.write
        w(headers.text('--'))
        w('-- The uPD78312 core\'s tables (hdl/upd78312/README.md 1): micro-ROMs A and B, the branch table, the decode, the\n'
          '-- class table and the operand former\'s words. A source of the design (committed), written by\n'
          '-- hdl/upd78312/tools/gen_core.py from build/hdl/ucode_rom.txt (the micro-program, made by make ucode: README 1\n'
          '-- says from what) and hdl/upd78312/core_rows.txt (the core\'s differences). make check-upd78312-pkg requires\n'
          '-- this file to be what the generator gives, byte for byte. Do not edit it: change the sources, then make\n'
          '-- write-chip-pkgs.\n')
        w('library ieee;\nuse ieee.std_logic_1164.all;\nuse ieee.numeric_std.all;\n\npackage upd78312_tab_pkg is\n')
        w(f'  constant UWB : natural := {UWB};\n')
        # array types of registers, here so that the test bench's phase monitor can name them (tools/phasemon.py)
        w('  type lane_t is array (0 to 127) of unsigned(7 downto 0);     -- one byte lane of the register file\n')
        w('  type regs_t is array (0 to 14) of unsigned(7 downto 0);      -- the 15 interrupt control registers\n')
        w('  type mromb_t is array (0 to 4095) of unsigned(7 downto 0);   -- one byte lane of the internal ROM\n')
        w('  type uw_t is record\n')
        for n, b in UWF:
            w(f'    {n} : unsigned({b - 1} downto 0);\n')
        w('  end record;\n')
        w('  function to_uw(v : std_logic_vector(UWB - 1 downto 0)) return uw_t;\n')
        w('  constant UW_NONE : uw_t;\n')
        for nm, lst in (('SRC', SRC), ('FS', FSEL), ('AF', AFN), ('BK', BK), ('BS', BSEL), ('BO', BOP), ('NO', NOP),
                        ('ACK', ACK), ('BR', BRK), ('CN', CND)):
            for i, s in enumerate(lst):
                nm2 = {'j': 'J1', 'jt': 'JT'}.get(s, str(s)).upper().replace("'", '')
                if nm2 in ('NONE', 'FALSE') and i == 0:
                    nm2 = 'NONE'
                elif nm2 == 'TRUE':
                    nm2 = 'PSW'
                elif nm2 == '/':
                    nm2 = 'ELSE'
                elif nm2 == '?':
                    nm2 = 'IF'
                elif nm2 == 'IF':
                    nm2 = 'IFC'
                elif nm2 == '0' and nm == 'NO':
                    nm2 = 'Z0'
                elif nm2 == '7' and nm == 'NO':
                    nm2 = 'S7'
                elif nm2 in ('0', '1') and nm == 'BS':
                    nm2 = 'OP' + nm2
                w(f'  constant {nm}_{nm2} : natural := {i};\n')
        # ---- the tables in the form of two-phase.md 5.1 / 5.2 (style: where the VHDL reads them) ----------------
        tsum = []                    # (name, depth, width, style, where)
        w('  constant W_END : natural := %d;\n  constant W_NONE : natural := %d;\n' % (W_END, W_NONE))
        w('  type roma_t is array (0 to 2047) of unsigned(8 downto 0);\n')
        w('  constant ROMA : roma_t := (' + ', '.join(f'"{v:09b}"' for v in roma) + ');\n')
        tsum.append(('ROMA', 2048, 9, 'block', 'micro-ROM A, read at M into AQ'))
        w('  type romb_t is array (0 to 255) of std_logic_vector(UWB - 1 downto 0);\n')
        # the reset sequence's words at 249 - 252 (upd78312_seq.vhd: ROM B's address "11111" & rsq), 254 end of
        # row, 255 no word (all zero)
        zero = {n: 0 for n, _ in UWF}
        rsqw = [dict(zero, bk=BK.index('Ra'), bsel=BSEL.index('VEC')),
                dict(zero, bk=BK.index('Rd'), src=SRC.index('D'), ld_pc=1, ld_spc=1),
                dict(zero, bk=BK.index('J')), dict(zero, bk=BK.index('Jf'))]
        romb = words + [0] * (256 - len(words))
        for k, v in enumerate(rsqw):
            romb[249 + k] = pack(v)
        w('  constant ROMB : romb_t := (' + ', '.join(f'"{v:0{UWB}b}"' for v in romb) + ');\n')
        tsum.append(('ROMB', 256, UWB, 'block', 'micro-ROM B, read at B into UW'))
        # the branch table: condition | holds: address, word, end | fails: address, word, end
        brtw = 3 + 2 * (11 + 8 + 1)
        w(f'  constant BRTW : natural := {brtw};\n')
        lay = [('C', 3), ('HA', 11), ('HW', 8), ('HE', 1), ('FA', 11), ('FW', 8), ('FE', 1)]
        sh = brtw
        for nm, b in lay:
            sh -= b
            if b == 1:
                w(f'  constant BRT_{nm} : natural := {sh};\n')
            else:
                w(f'  constant BRT_{nm}_L : natural := {sh};\n  constant BRT_{nm}_H : natural := {sh + b - 1};\n')
        bl = []
        for c, h, f in brt + [(0, (0, 0, 0), (0, 0, 0))] * (64 - len(brt)):
            bl.append(f'"{c:03b}{h[0]:011b}{h[1]:08b}{h[2]:01b}{f[0]:011b}{f[1]:08b}{f[2]:01b}"')
        w(f'  type brt_t is array (0 to 63) of unsigned({brtw - 1} downto 0);\n')
        w('  constant BRT : brt_t := (' + ', '.join(bl) + ');\n')
        tsum.append(('BRT', 64, brtw, 'distributed', 'the branch table: ROM B\'s address at B'))
        w('  type pg1_t is array (0 to 255) of unsigned(5 downto 0);   -- page | page number\n')
        w('  constant PG1 : pg1_t := (' + ', '.join(f'"{v:06b}"' for v in pg1) + ');\n')
        tsum.append(('PG1', 256, 6, 'distributed', 'page table 1: the decode ROM\'s address at M'))
        w(f'  type pg2_t is array (0 to {len(pg2) - 1}) of unsigned(6 downto 0);   -- (page, b1 7-4) -> block\n')
        w('  constant PG2 : pg2_t := (' + ', '.join(f'"{v:07b}"' for v in pg2) + ');\n')
        tsum.append(('PG2', len(pg2), 7, 'distributed', 'page table 2: the decode ROM\'s address at M'))
        w('  type decr_t is array (0 to 2047) of unsigned(8 downto 0);   -- b0, or 256 + 16 block + b1 3-0\n')
        w('  constant DECR : decr_t := (' + ', '.join(f'"{v:09b}"' for v in decr) + ');\n')
        tsum.append(('DECR', 2048, 9, 'block', f'the decode ROM ({256 + 16 * len(blocks)} entries used), read at M into DQ'))
        clsw = 11 + 3 + 3 + 3 + 1 + 2
        w(f'  constant CLSW : natural := {clsw};\n')
        lay = [('BASE', 11), ('TAIL', 3), ('NB', 3), ('KIND', 3), ('PRE', 1), ('NDEC', 2)]
        sh = clsw
        for nm, b in lay:
            sh -= b
            w(f'  constant CLS_{nm}_L : natural := {sh};\n  constant CLS_{nm}_H : natural := {sh + b - 1};\n')
        w(f'  type clst_t is array (0 to 511) of unsigned({clsw - 1} downto 0);   -- base | tail | nb | kind | prefix | ndec\n')
        w('  constant CLS : clst_t := (' + ', '.join(f'"{b:011b}{t:03b}{n:03b}{k:03b}{p:01b}{d:02b}"'
                                                    for b, t, n, k, p, d in clst) + ');\n')
        tsum.append(('CLS', 512, clsw, 'block', 'the class table, read at B at a row\'s start'))
        w('  type fwk_t is array (0 to 7) of unsigned(2 downto 0);\n')
        w('  constant FWK_K : fwk_t := (' + ', '.join(f'"{(7 if k == "T" else k):03b}"' for k, kp, sb in FWK)
          + ', "000"' * (8 - len(FWK)) + ');   -- ' + ', '.join(FWK_NAME) + '\n')
        w('  constant FWK_KEEP : std_logic_vector(0 to 7) := "' + ''.join(str(int(kp)) for k, kp, sb in FWK)
          + '0' * (8 - len(FWK)) + '";\n')
        tsum.append(('FWK', 8, 4, 'distributed', 'the first-word kinds: the byte need of a row\'s first word'))
        w('  type tails_t is array (0 to 7) of unsigned(6 downto 0);   -- valid | from D | file name 5\n')
        w('  constant TAILS : tails_t := (' + ', '.join(f'"{v:01b}{d:01b}{f:05b}"' for v, d, f in tails + [(0, 0, 0)] *
                                                         (8 - len(tails))) + ');\n')
        tsum.append(('TAILS', 8, 7, 'distributed', 'the tails, read at B at a row\'s end'))
        w('  type entc_t is array (0 to 15) of unsigned(8 downto 0);\n')
        w('  constant ENTC : entc_t := (' + ', '.join(f'"{v:09b}"' for v in entc) + ');\n')
        tsum.append(('ENTC', 16, 9, 'distributed', 'the entry classes: the class ROMs\' address at B'))
        # the former
        w('  type opr_t is record\n')
        ofields = [('r0', 8), ('r1', 8), ('rb', 8), ('rx', 8), ('rs', 8), ('rt', 8), ('imm', 16), ('tg', 16),
                   ('ma0', 16), ('ma1', 16), ('mab', 16), ('mpp', 16), ('mode', 3), ('bitn', 3), ('binv', 1),
                   ('bsr8', 1), ('o_fn', 3), ('o_cc', 4), ('o_ec', 2), ('o_bf', 3), ('o_pb', 4), ('o_stp', 1),
                   ('o_left', 1), ('o_shin', 2), ('o_shf', 1), ('o_ror', 1), ('o_wide', 1), ('o_ts', 1),
                   ('o_brk', 1), ('o_bsel', 1), ('o_cs', 1), ('o_ms16', 1), ('o_icnt', 1), ('o_rss', 1),
                   ('o_usr', 1), ('o_bpsw', 1),
                   # MOV STBC,#byte / MOV WDM,#byte: the check byte is the complement of the data byte (the former's
                   # comparator, upd78312_seq.vhd; no ROM bit: the address rule 7 is the special form's own)
                   ('o_spw', 1)]
        for n, b in ofields:
            w(f'    {n} : unsigned({b - 1} downto 0);\n')
        w('  end record;\n')
        import io
        tmp = io.StringIO()
        body, percls, tabs = gen_form(R, tmp)
        lay, frmw, frmwords, used = encode_frm(percls, tabs)
        w('  constant OPR_NONE : opr_t;\n')
        w('  -- the operand former\'s control word per class (the rules: gen_core.py RULES; the multiplexers:\n'
          '  -- upd78312_seq.vhd, written by hand)\n')
        w(f'  constant FRMW : natural := {frmw};\n')
        for f, sh, b in lay:
            w(f'  constant FRM_{f.upper()}_L : natural := {sh};\n  constant FRM_{f.upper()}_H : natural := {sh + b - 1};\n')
        w('  type frm_t is array (0 to 511) of std_logic_vector(FRMW - 1 downto 0);\n')
        w('  constant FRM : frm_t := (' + ', '.join(f'"{frmwords.get(c, 0):0{frmw}b}"' for c in range(512)) + ');\n')
        w('  function sx(b : unsigned(7 downto 0)) return unsigned;\n'
          '  function saddr(b : unsigned(7 downto 0); p : std_logic) return unsigned;\n'
          '  function ulist(b : unsigned(7 downto 0)) return unsigned;\n')
        w('end package;\n\npackage body upd78312_tab_pkg is\n')
        w('  function to_uw(v : std_logic_vector(UWB - 1 downto 0)) return uw_t is\n    variable r : uw_t;\n  begin\n')
        sh = 0
        for n, b in UWF:
            w(f'    r.{n} := unsigned(v({sh + b - 1} downto {sh}));\n')
            sh += b
        w('    return r;\n  end function;\n')
        w('  constant UW_NONE : uw_t := to_uw((others => \'0\'));\n')
        w('  function sx(b : unsigned(7 downto 0)) return unsigned is\n  begin\n'
          '    return unsigned(resize(signed(b), 16));\n  end function;\n')
        w('  function saddr(b : unsigned(7 downto 0); p : std_logic) return unsigned is\n'
          '    variable v : unsigned(15 downto 0);\n  begin\n'
          '    v := x"FE" & b;\n    v(8) := not (b(7) or b(6) or b(5)) or p;\n    return v;\n  end function;\n')
        w('  function ulist(b : unsigned(7 downto 0)) return unsigned is\n    variable v : unsigned(15 downto 0);\n'
          '  begin\n    -- the post byte of PUSHU / POPU as it stands: bit 5 is the PSW [DS p.32, "post"; M p.430 - 431]\n'
          '    -- (not moved to bit 8: out of the rows\' byte loop there, the PSW would never be pushed)\n'
          '    v := x"00" & b;\n    return v;\n  end function;\n')
        w('  constant OPR_NONE : opr_t := (' + ', '.join(f'{n} => (others => \'0\')' for n, b in ofields) + ');\n')
        w('end package body;\n')
    tsum.append(('FRM', 512, frmw, 'block', 'the former\'s control word, read at B at a row\'s start'))
    # the layout as laid out here (tools/coverage.py): per row its addresses and keys, per class its row's base
    with open(os.path.join(od, 'upd78312_layout.txt'), 'w') as out:
        out.write('# generated by hdl/upd78312/tools/gen_core.py: row BASE END KEYS (repr) | cls CLASS KEY ROWBASE\n')
        for base, end, tail, keys in sorted(R['rows']):
            out.write(f'row\t{base}\t{end}\t{keys!r}\n')
        out.write(f'xexit\t{XEXIT}\t{XEXIT + len(xw)}\n')
        for c in sorted(R['cls']):
            k = R['cls'][c]
            out.write(f'cls\t{c}\t{k!r}\t{rowof[k][0] if k in rowof else -1}\n')
        for (b0, b1), c in sorted(R['dec'].items(), key=lambda x: (x[0][0], -1 if x[0][1] is None else x[0][1])):
            out.write(f'dec\t{b0:02X}\t{"--" if b1 is None else f"{b1:02X}"}\t{c}\n')
    print(f'gen_core: {len(words)} distinct words of {UWB} bits, {len(brl)} branch entries ({nsucc2} with a condition; '
          f'{nwords2} words with two successors), {ncls} classes, {len(pages)} pages, {len(blocks)} decode blocks, '
          f'{len(body)} distinct operand sets; the former: {frmw} control bits, '
          + ', '.join(f'{f} {len(u)}' for f, u in used.items()) + ' rules')
    print('gen_core: checks passed: at most one file name per word; no Rd word names a file register; no word behind '
          'a Wa names one and no row ending in Wa has a tail; every first word one of the six kinds, without a '
          'transfer; every decision one condition and two successors; at most 64 branch entries, 248 words')
    for nm, d, wd_, st, wh in tsum:
        print(f'  table {nm:6s} {d:5d} x {wd_:3d}  {st:11s}  {wh}')


if __name__ == '__main__':
    main(sys.argv[1:])
