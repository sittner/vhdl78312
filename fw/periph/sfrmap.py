#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The manual's SFR table (fw/periph/sfr_manual.tsv, transcribed from the page images PDF 72 ... 77) against the
project's three other lists of the same thing:

  a transcript of the manual's register summary      (written for the emulator, kept outside this repository: its
                                                     place is $SFR_REGISTERS_MD, a Markdown file whose section 4 is the
                                                     table; without it that comparison says SKIP, the others run)
  build/emu/sfr_names.inc                    (the emulator's name table, generated from MAME's disassembler)
  asm/asl-current/include/reg78310.inc       (the assembler's names)

and which SFR bytes the emulator's machine gives special treatment (model/emu/cpu78k3*.cpp and the system emulator's
sources, SYS_EMU_SRC: a space-separated list of files relative to the work tree, which a superproject's Makefile sets:
a `case`, a compare with the address, or sfr[0x..]) as opposed to plain backing store.  Prints every difference; exit
status 1 if an address, a width or a reset value differs.

  sfrmap.py [--table]      --table: the whole map as a markdown table
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)
REGISTERS_MD = os.environ.get('SFR_REGISTERS_MD', '')            # the transcript (docstring); '' = none


def manual():
    out = []
    for line in open(os.path.join(ROOT, 'fw', 'periph', 'sfr_manual.tsv')):
        if line.startswith('#') or not line.strip():
            continue
        a, sym, acc, word, reset, pdf, name = line.rstrip('\n').split('\t')
        out.append(dict(addr=int(a, 16), sym=sym, acc=acc, word=word == 'w', reset=reset, pdf=int(pdf), name=name))
    return out


def registers_md():
    """address -> (symbol, r/w, 16-bit, reset) from the table of section 4; None without the transcript"""
    if not REGISTERS_MD or not os.path.exists(REGISTERS_MD):
        return None
    out = {}
    for line in open(REGISTERS_MD):
        m = re.match(r'\| (FF[0-9A-F]{2})H(?:/FF[0-9A-F]{2}H)? \| (\w+)[^|]*\| [^|]*\| ([^|]*)\| (Yes|No) \| ([^|]*)\|', line)
        if m:
            out[int(m.group(1), 16)] = (m.group(2), m.group(3).strip(), m.group(4) == 'Yes', m.group(5).strip())
    return out


def emu_names():
    fn = os.path.join(WORK, 'build', 'emu', 'sfr_names.inc')
    b, w = {}, {}
    if os.path.exists(fn):
        for m in re.finditer(r'\{"(\w+)", 0x([0-9A-F]{4}), (\d)\}', open(fn).read()):
            (b if m.group(3) == '1' else w)[int(m.group(2), 16)] = m.group(1)
    return b, w


def asl_names():
    fn = os.path.join(ROOT, 'asm', 'asl-current', 'include', 'reg78310.inc')
    out = {}
    for line in open(fn, errors='replace'):
        m = re.match(r'\s*(\w+)\s+(?:equ|sfr|sfrb|label)\s+0?([0-9a-fA-F]{4})h', line, re.I)
        if m and m.group(2).lower().startswith('ff'):
            out.setdefault(int(m.group(2), 16), []).append(m.group(1))
    return out


def emu_special():
    """SFR low bytes that the emulator's code names (not just stores)"""
    s = set()
    files = [os.path.join(ROOT, 'model', 'emu', f) for f in ('cpu78k3.cpp', 'cpu78k3_cycle.cpp')]
    for f in files + os.environ.get('SYS_EMU_SRC', '').split():
        t = open(f if os.path.isabs(f) else os.path.join(WORK, f)).read()
        s |= {int(x, 16) for x in re.findall(r'sfr\[0x([0-9a-fA-F]{2})\]', t)}
        s |= {int(x, 16) for x in re.findall(r'sfr16\(0x([0-9a-fA-F]{2})\)', t)}
        s |= {int(x, 16) for x in re.findall(r'0xff([0-9a-fA-F]{2})\b', t)}
        for blk in re.findall(r'bool sfr_(?:read|write)\(.*?\n\t\}', t, re.S):
            s |= {int(x, 16) for x in re.findall(r'case 0x([0-9a-fA-F]{2})', blk)}
            s |= {int(x, 16) for x in re.findall(r'== 0x([0-9a-fA-F]{2})\)', blk)}
    return s


def resetval(r):
    r = r.lower()
    if r.startswith('undef'):
        return 'undef'
    m = re.match(r'([0-9a-fx]{2})h', r)
    return m.group(1).upper().replace('X', 'x') if m else r


def main():
    man, reg, (eb, ew), asl, spec = manual(), registers_md(), emu_names(), asl_names(), emu_special()
    if reg is None:
        print('SKIP sfrmap.py (its part: the summary\'s table): needs a transcript of the manual\'s register summary '
              + (REGISTERS_MD if REGISTERS_MD else '(SFR_REGISTERS_MD is not set)'))
    bad = 0
    seen = set()
    rows = []
    for r in man:
        a = r['addr']
        seen.add(a)
        notes = []
        g = reg.get(a) if reg is not None else None
        if reg is None:
            pass
        elif not g:
            notes.append('not in the summary'); bad += 1
        else:
            if g[0].upper() != r['sym'].upper():
                notes.append(f'the summary calls it {g[0]}')
            if g[2] != r['word']:
                notes.append('the summary: other width'); bad += 1
            if resetval(g[3]) != r['reset']:
                notes.append(f'the summary: reset {g[3]}'); bad += 1
            acc = 'RW' if g[1].startswith('R/W') else g[1][:1]
            if acc != r['acc'].rstrip('*?'):
                notes.append(f'the summary: access {g[1]}'); bad += 1
        en = ew.get(a) if r['word'] else eb.get(a)
        if not en:
            lo = eb.get(a)
            notes.append('no name in the emulator' + (f' as a word (bytes: {lo})' if lo else ''))
        elif en.upper() != r['sym'].upper():
            notes.append(f'emulator name {en}')
        if r['word'] and (a not in eb or a + 1 not in eb):
            notes.append('emulator: no byte names')
        if not any(n.upper() in (r['sym'].upper(), r['sym'].upper() + 'L') for n in asl.get(a, [])):
            notes.append('assembler: ' + ('/'.join(asl[a]) if a in asl else 'no name'))
        sp = (a & 0xff) in spec or (r['word'] and ((a + 1) & 0xff) in spec)
        rows.append((r, 'code' if sp else 'store', notes))
    for a in sorted(set(reg or {}) - seen):
        if not (0xffb0 <= a <= 0xffbf):
            print(f'the summary has {a:04X}H {reg[a][0]}, the manual\'s table has no such row'); bad += 1
    extra = sorted(x for x in set(eb) | set(ew) if x not in seen and x + 0 not in {r["addr"] + 1 for r in man if r["word"]})
    if '--table' in sys.argv:
        print('| Address | Symbol | R/W | Word | Reset | PDF | Emulator | Differences |')
        print('|---|---|---|---|---|---|---|---|')
        for r, sp, notes in rows:
            print(f'| {r["addr"]:04X}H | {r["sym"]} | {r["acc"]} | {"w" if r["word"] else "-"} | {r["reset"]} | {r["pdf"]} | {sp} | {"; ".join(notes)} |')
    else:
        for r, sp, notes in rows:
            if notes:
                print(f'{r["addr"]:04X}H {r["sym"]:7s} ' + '; '.join(notes))
    names = ", ".join(f"{x:04X}H {eb.get(x) or ew.get(x)}" for x in extra)
    print(f'{len(man)} rows of the manual; names the emulator has outside the manual\'s table: {names or "none"}')
    print(f'emulator: {sum(1 for r, sp, n in rows if sp == "code")} SFRs named in code, {sum(1 for r, sp, n in rows if sp == "store")} plain store')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
