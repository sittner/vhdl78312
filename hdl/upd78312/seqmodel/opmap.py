#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Opcode map against the timing classes of the manual's state table (uPD78312A manual 10.1, build/emu/timing_table.inc).

  opmap.py [build/hdl/decode_ref.txt build/emu/timing_table.inc]

For each opcode page (unprefixed first byte; second byte of the prefixes) the opcodes are grouped by timing class
(states, idle states and their variants, without the mnemonic). For each class the smallest set of opcode cubes (bit
patterns with don't-care positions; undefined opcodes are don't-care) is found. Few cubes per class = the class is
selected by opcode bit fields, as a micro-ROM entry address taken from opcode bits would do.
"""
import itertools
import re
import sys
from collections import defaultdict

ref = sys.argv[1] if len(sys.argv) > 1 else 'build/hdl/decode_ref.txt'
tab = sys.argv[2] if len(sys.argv) > 2 else 'build/emu/timing_table.inc'

rows = []
for line in open(tab):
    if line.startswith('{'):
        m = re.match(r'\{"([^"]*)", "([^"]*)", (.*)\},?$', line.strip())
        rows.append((m.group(1), m.group(2), tuple(int(x) for x in m.group(3).split(','))))

# opcode -> rows (one per b1/b2 variant)
by = defaultdict(set)
mn_of = defaultdict(set)
for line in open(ref):
    if '|' not in line:
        continue
    a, b = line.split('|')
    p = a.split()
    row = int(b.split()[0])
    by[(p[0], p[1])].add(row)
    mn_of[(p[0], p[1])].add(p[5])

first = defaultdict(set)
for (b0, b1), r in by.items():
    first[b0] |= r
pages = {'--': {}}
for b0 in sorted(first):
    mns = set().union(*(mn_of[(b0, b1)] for b1 in {k[1] for k in by if k[0] == b0}))
    if len(mns) > 2 and int(b0, 16) < 0x10:      # a prefix page: the second byte selects the operation
        pages[b0] = {int(b1, 16): by[(b0, b1)] for (x, b1) in by if x == b0}
    else:
        pages['--'][int(b0, 16)] = first[b0]


def tclass(rs):
    # timing class: the state / idle numbers of the rows, without mnemonic and operand text
    return tuple(sorted({rows[r][2][2:] for r in rs}))


def cubes(on, dc):
    """minimal cube cover of the on-set (ints 0-255) with don't-cares (Quine-McCluskey + exact cover for small sets)"""
    terms = {(m, 0) for m in on | dc}            # (value, mask of don't-care bits)
    primes = set()
    while terms:
        nxt = set()
        used = set()
        tl = list(terms)
        for (v1, m1), (v2, m2) in itertools.combinations(tl, 2):
            if m1 == m2:
                d = v1 ^ v2
                if d and d & (d - 1) == 0:
                    nxt.add((v1 & ~d, m1 | d))
                    used.add((v1, m1))
                    used.add((v2, m2))
        primes |= terms - used
        terms = nxt
    primes = [p for p in primes if any((x & ~p[1]) == p[0] for x in on)]
    cov = lambda p: {x for x in on if (x & ~p[1]) == p[0]}
    # greedy, then try to improve by exhaustive search for small covers
    left, chosen = set(on), []
    while left:
        p = max(primes, key=lambda p: len(cov(p) & left))
        chosen.append(p)
        left -= cov(p)
    for k in range(1, len(chosen)):
        if k > 4:
            break
        for combo in itertools.combinations(primes, k):
            if set().union(*(cov(p) for p in combo)) == on:
                return list(combo)
    return chosen


def fmt(p):
    v, m = p
    return ''.join('x' if m >> b & 1 else str(v >> b & 1) for b in range(7, -1, -1))


total_cls = total_cubes = 0
for pg, ops in pages.items():
    cls = defaultdict(set)
    for op, rs in ops.items():
        cls[tclass(rs)].add(op)
    defined = set(ops)
    dc = set(range(256)) - defined
    print(f'== page {pg}: {len(defined)} opcodes, {len(cls)} timing classes')
    for c, on in sorted(cls.items(), key=lambda kv: min(kv[1])):
        cv = cubes(on, dc)
        total_cls += 1
        total_cubes += len(cv)
        mns = sorted({rows[r][0] + ' ' + rows[r][1] for op in on for r in ops[op]})
        print(f'  {len(on):3d} ops {len(cv):2d} cubes  {" ".join(fmt(p) for p in cv)[:60]:60s}  {"; ".join(mns)[:90]}')
print(f'total: {total_cls} classes, {total_cubes} cubes')
