#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The structure check (make check-hdl-cpu-writers), on hdl/upd78312/rtl/*.vhd (with the tables package, which holds no process):
  1. per entity, every signal assigned inside a clocked process (rising_edge) and the number of assignment
     statements for it (sites); a register with more than one site is listed;
  2. no `mod`, `rem` or `/` on a signal;
  3. no `case` on a whole opcode byte (the instruction latch il0 - il3, the queue bytes qb*, b0 - b3; a field of one,
     such as the operand former's `case b1(6 downto 4)` for a register number, is the former's rule, not a decode);
  4. no reference to the CPU machine (hdl/upd78312/machine, cpudump, .wire) in rtl, tb, tools or the Makefile's
     section of this core.
Prints the counts; exit 1 if 2, 3 or 4 fail (1 is reported: README 6).

  writers.py [--list]
"""
import glob
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
RTL = os.path.join(ROOT, 'hdl', 'upd78312', 'rtl')


def strip(s):
    return '\n'.join(ln.split('--')[0] for ln in s.split('\n'))


def clocked_sites(text):
    sites = {}
    for m in re.finditer(r'process\s*\(([^)]*)\)(.*?)end\s+process', text, re.S | re.I):
        body = m.group(2)
        if 'rising_edge' not in body:
            continue
        for a in re.finditer(r'(\b[a-z_][a-z0-9_]*)(\([^;<]*?\))?\s*<=', body, re.I):
            nm = a.group(1).lower()
            sites[nm] = sites.get(nm, 0) + 1
    return sites


def main(a):
    bad = 0
    multi = []
    total = 0
    for f in sorted(glob.glob(os.path.join(RTL, '*.vhd'))):
        t = strip(open(f).read())
        s = clocked_sites(t)
        total += len(s)
        for nm, n in sorted(s.items()):
            if n > 1:
                multi.append((os.path.basename(f), nm, n))
        if re.search(r'\b(mod|rem)\b', t, re.I) or re.search(r'[a-z0-9_)]\s*/\s*[a-z0-9_(]', t, re.I):
            print(f'writers: {os.path.basename(f)}: mod / rem / division')
            bad += 1
        if re.search(r'case\s+(to_integer\s*\(\s*)?(il[0-3]|qb[0-2]|b[0-3])(\s*\(\s*7\s+downto\s+0\s*\))?\s*\)?\s+is\b', t, re.I):
            print(f'writers: {os.path.basename(f)}: case on an opcode byte')
            bad += 1
    refs = []
    for d in ('rtl', 'tb', 'tools', 'syn'):
        for f in glob.glob(os.path.join(ROOT, 'hdl', 'upd78312', d, '*')):
            if os.path.basename(f) == 'writers.py' or os.path.isdir(f):
                continue
            if os.path.basename(f) == 'dec78k3dump.cpp':
                continue    # the emulator's decoder dump: no input of this core (its Makefile section is left out
                            # below for the same reason); its header names the machine as one reader of the dump
            t = open(f, errors='replace').read()
            if re.search(r'upd78312/machine|cpudump|\.wire\b|import m[123]\b', t):
                refs.append(os.path.relpath(f, ROOT))
    mk = open(os.path.join(ROOT, 'mk', 'cpu.mk')).read()     # the CPU repository's part of the Makefile
    i = mk.index('# ---- uPD78312 core designed from the documents')
    sec = mk[i:mk.index('# ---- uPD78312: the decoder dump', i)]   # (this core's sections: its tables, gates, synthesis)
    if re.search(r'machine|cpudump|\.wire', sec):
        refs.append('mk/cpu.mk (this core\'s section)')
    for r in refs:
        print(f'writers: reference to the machine: {r}')
    bad += len(refs)
    print(f'writers: {total} registers in clocked processes, {len(multi)} with more than one assignment site')
    if '--list' in a:
        for f, nm, n in multi:
            print(f'  {f}: {nm} ({n})')
    print(f'writers: mod / rem / division, case on an opcode, machine references: {"none" if not bad else bad}')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
