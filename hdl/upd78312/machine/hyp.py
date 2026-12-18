#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""uPD78312 machine: test a hypothesis about a row on the stored chip data.

A hypothesis predicts rows. This tool runs a predicted row in place of the one in m1.ROWS on every timer form and
every capture that contains the signature (the same data `m2.py pin` uses) and prints both scores. Nothing is
changed in m1.py: a row that fits better is a finding to report, not something this tool adopts.

  hyp.py try "N SIGNATURE" 'ROW' ['ROW' ...]    e.g.  hyp.py try "1 PUSH LIST" '- B W - W'   (single quotes: rows
                                                  contain $k; a row that does not start a cycle before its bytes)
  hyp.py where "N SIGNATURE"                      the capture sets / tests and timer forms that contain it
  hyp.py find "N SIGNATURE" 'TEMPLATE' SET:i,j ... [--ai K]
                                                  the rows of a template that agree with the captures named (for a
                                                  signature without a row), e.g.  find "2 BR [P]" 'P * R R * J' iram:q22:5,20
  hyp.py alt N 'SIG' AI 'SLOT SLOT ...' SET:i,j ...  rows from alternatives per slot ('a|b', '_' = nothing, '.' joins
                                                  words), for forms `find` cannot write: an entry (N = 0), a word with
                                                  A or '!'. e.g.  alt 0 INT sp '_|-|-.- A V! - W - W -.-|-.-.- J W - W' q13:0,1,15
  hyp.py before SET [SET ...] [--addr]            (iram:SET) for every bus word of the rows (R, W, B, J): is there an
                                                  extra ALE pulse 1, 2, 3 states before it? (fetches on request are
                                                  not counted here: `m1.py pulses` shows those by word);
                                                  --addr: split by the low address byte of the word's cycle
"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import m1                                                       # noqa: E402
import m2                                                       # noqa: E402
import m3                                                       # noqa: E402,F401  (the field rows: lists and strings run from them only)


def key_of(s):
    n, _, sig = s.partition(' ')
    key = (int(n), sig if (int(n), sig) in m1.ROWS else sig + ' ')
    if key not in m1.ROWS:
        sys.exit(f'no row "{s}" in m1.ROWS; e.g. {[f"{k[0]} {k[1]}" for k in m1.ROWS if sig.split()[0] in k[1]][:6]}')
    return key


def data_of(key):
    """(timer kinds, their batches, capture sets, {set: tests}) that contain the row"""
    n, sig = key
    index = m2.capture_index()
    base = m2.timing(quiet=True)
    starts = [b[0] for b in m2.load('tbatches.json')]
    kinds = [kd for kd in base if kd.split(' mm=')[0].replace('01+', '') == f'{n} {sig}']
    tnum = [i for kd in kinds for _, _, i in base[kd]]
    bsel = {max(s for s in starts if s <= i) for i in tnum}
    csets = sorted(s for s, names in index.items() if f'{n} {sig}' in names)
    return kinds, tnum, bsel, csets, {s: set(index[s][f'{n} {sig}']) for s in csets}


def score(key, row=None):
    """(timer forms that agree, of; captures that agree, of; the captures that miss) with `row` in place of the row"""
    kinds, tnum, bsel, csets, ctests = data_of(key)
    row0 = m1.ROWS[key]
    if row is not None:
        m1.ROWS[key] = (row.split(), row0[1])
    try:
        try:
            r = m2.timing(only=bsel, quiet=True) if bsel else {}
        except IndexError:                              # the row uses a byte before it is taken: no timer form agrees
            r = {}
        tg = sum(1 for kd in kinds for g, w, _ in r.get(kd, []) if g == w)
        cg = ct = 0
        miss = []
        for s in csets:
            for i in sorted(ctests[s]):
                try:
                    g, t = m2.quiet(m1.check_iram if s.startswith('iram:') else m1.check, s.split(':')[-1], 0, {i})
                except IndexError:                      # the row starts a cycle before its address bytes are taken
                    g, t = 0, 1
                cg, ct = cg + g, ct + t
                if t and not g:
                    miss.append(f'{s}/{i}')
    finally:
        m1.ROWS[key] = row0
    return tg, len(tnum), cg, ct, miss


def try_rows(key, rows):
    for r in rows:                                      # a row typed in double quotes loses its "$k" to the shell
        ks = [m1.word(t)[1] for t in r.split() if t not in '?/*']
        if key[0] > 1 and max(ks, default=0) != key[0]:
            sys.exit(f'row "{r}": its byte latches reach byte {max(ks, default=0)}, the instruction has {key[0]} bytes '
                     f"(use single quotes: '-$2 R')")
    print(f'{key[0]} {key[1]}')
    for r in [None] + rows:
        tg, tn, cg, ct, miss = score(key, r)
        name = ' '.join(m1.ROWS[key][0]) + '   (the row)' if r is None else r
        print(f'  {name:34s} timer {tg} / {tn}   captures {cg} / {ct}' + (f'   miss: {" ".join(miss[:12])}' if miss else ''),
              flush=True)


def where(key):
    kinds, tnum, bsel, csets, ctests = data_of(key)
    print(f'{key[0]} {key[1]}: row {" ".join(m1.ROWS[key][0])}; timer forms {len(tnum)} ({", ".join(kinds)})')
    for s in csets:
        tests = m1.tests_of(os.path.join(m1.WORK, 'build', 'itest', 'bq', s.split(":")[-1] + '_trace.json')) \
            if s.split(':')[-1] not in m1.OLD else None
        for i in sorted(ctests[s]):
            print(f'  {s:10s} {i:4d}  {tests[i]["mn"] if tests else ""}')


def before(sets, by_addr=False):
    """the extra ALE pulses against the bus words: for each bus word that starts in state t (the first bus word of
    its row, or a later one), the pulses in t - 3 ... t - 1. Only captures that agree in every cycle (m1.pulses_of
    is called for those only). by_addr: the counts split by the low address byte of the word's cycle (for B and J:
    of the cycle that follows). The pulse is switching noise in front of its own cycle's ALE (the
    captures of 2026-11-26): its presence follows the address, not the row."""
    hits = {}                                           # (row, word index, token) -> [instances, {offset: pulses}]
    orig = m1.pulses_of

    def collect(setname, i, path, lo, hi, real):
        words = {}
        for s, name, idx, tok in m1.TRACE:
            words.setdefault(s, (name, idx, tok))
        cycles = {(s, a) for s, k, a in real}
        pulses = set()
        for tau, k, a, d in m1.chip(path, exact=True):
            if k in 'IP' and lo <= tau < hi and not ((round(tau), a) in cycles and abs(tau - round(tau)) < 0.2):
                pulses.add(int((tau + 0.05) // 1))
        last = {}
        for s in sorted(words):                         # the last state of each word instance
            if words.get(s + 1) != words[s]:
                last[s] = words[s]
        starts = []
        for s, (name, idx, tok) in last.items():
            kind = m1.word(tok)[0]
            if kind == 'B':
                starts.append((s, name, idx, tok))
            elif kind == 'J':
                starts.append((s - 1, name, idx, tok))
            elif kind in 'RW':                          # the cycle's start: the first state of the word's last run
                n = 0
                while words.get(s - n - 1) == (name, idx, tok):
                    n += 1
                st = [c for c, k, a in real if s - n <= c <= s]
                starts.append((st[-1] if st else s, name, idx, tok))
        for t, name, idx, tok in starts:
            row = [k for k in m1.ROWS if k[1] == name]
            toks = [m1.word(x)[0] for x in (m1.ROWS[row[0]][0] if row else [])]
            first = 'first' if not row or not any(x in 'BRWJ' for x in toks[:idx]) or name.split()[0] in ('PUSH', 'POP') else 'later'
            adr = ''
            if by_addr:
                nxt = [a for c, k, a in real if c >= t]
                adr = f'{nxt[0]:02X}' if nxt else '--'
            h = hits.setdefault((name, m1.word(tok)[0], first, adr), [0, {1: 0, 2: 0, 3: 0}])
            h[0] += 1
            for off in (1, 2, 3):
                h[1][off] += (t - off) in pulses

    m1.pulses_of = collect
    m1.PULSES, m1.TRACE = {}, []
    for s in sets:
        m2.quiet(m1.check_iram if s.startswith('iram:') else m1.check, s.split(':')[-1], 0)
    m1.pulses_of, m1.PULSES, m1.TRACE = orig, None, None
    print(f'{"row":24s} word   which  {"addr " if by_addr else ""}  instances   pulse 1 / 2 / 3 states before')
    for (name, kind, first, adr), (n, h) in sorted(hits.items()):
        print(f'{name:24s} {kind:5s}  {first:6s} {adr:4s} {n:5d}       {h[1]:4d} {h[2]:4d} {h[3]:4d}')


def find(sig, template, where, max_idle=4):
    """rows for a signature from captures: every row the template allows is run on the tests named, and those that
    agree with all of them are printed (several rows = the captures do not pin the row; none = the template is
    wrong). Template: bus words (R W B J ? /) as in a row, P = the first word(s) with the byte latches (every way of
    latching the instruction's bytes in the first two words), * = 0 ... max_idle words without a bus word."""
    import itertools
    n, _, name = sig.partition(' ')
    key = (int(n), name if not name.endswith(' ') else name)
    n = int(n)
    pre = ['-'] if n == 1 else [f'-${n}', f'- -${n}'] + ([f'-$2 -${n}', f'-^{n} -${n}', f'-^{n} -', f'-$2 - -${n}'] if n > 2 else [])
    slots = [pre if t == 'P' else [' '.join('-' * k) for k in range(max_idle + 1)] if t == '*' else [t] for t in template.split()]
    tests = []
    for w in where:
        s, _, ids = w.rpartition(':')
        tests.append((s, {int(x) for x in ids.split(',')}))
    old = m1.ROWS.get(key)
    ai = old[1] if old else None
    good, best = [], (0, None)
    total = 0
    for combo in itertools.product(*slots):
        row = ' '.join(x for x in combo if x)
        m1.ROWS[key] = (row.split(), AI.get(sig, ai))
        g = t = 0
        m1.LASTLOG.clear()
        try:
            for s, ids in tests:
                gg, tt = m2.quiet(m1.check_iram if s.startswith('iram:') else m1.check, s.split(':')[-1], 0, ids)
                g, t = g + gg, t + tt
        except (IndexError, ValueError):
            continue
        total = max(total, t)
        if t and g == t:
            good.append((sum(m1.LASTLOG.values()), row))   # how far the machine got: a row that stops it early agrees too
        if g > best[0]:
            best = (g, row)
    if old:
        m1.ROWS[key] = old
    else:
        m1.ROWS.pop(key, None)
    far = max((n for n, _ in good), default=0)
    good = [r for n, r in good if n == far]
    print(f'{sig}: {len(good)} row(s) agree with all {total} captures ({far} instructions run)'
          + ('' if good else f'; best {best[0]} / {total}: {best[1]}'))
    for r in good[:8]:
        print('   ', r)
    if len(good) > 8:
        print(f'    ... and {len(good) - 8} more: the captures do not pin the row')
    return good


def alt(n, sig, ai, template, where):
    """rows from a template with alternatives per slot (for the forms `find` cannot
    write: an entry has no bytes, a slot can be A or a word with '!'). Slots are separated by spaces; a slot
    'a|b|c' is a choice, '_' nothing, '.' joins the words of one choice: '- _|-|-.- A|A! V!'. Every row is run on
    the captures named; those that agree with all and get furthest are printed."""
    import itertools
    tests = [(w.rpartition(':')[0], {int(x) for x in w.rpartition(':')[2].split(',')}) for w in where]
    slots = [[('' if a == '_' else a.replace('.', ' ')) for a in sl.split('|')] for sl in template.split()]
    key = (n, sig)
    old = m1.ROWS.get(key)
    good, best = [], (-1, 0, None, 0)
    for combo in itertools.product(*slots):
        row = ' '.join(x for x in combo if x)
        m1.ROWS[key] = (row.split(), ai)
        g = t = 0
        m1.LASTLOG.clear()
        try:
            for s, ids in tests:
                gg, tt = m2.quiet(m1.check_iram if s.startswith('iram:') else m1.check, s.split(':')[-1], 0, ids)
                g, t = g + gg, t + tt
        except (IndexError, ValueError):
            continue
        far = sum(m1.LASTLOG.values())
        if t and g == t:
            good.append((far, row))
        if (g, far) > best[:2]:
            best = (g, far, row, t)
    if old:
        m1.ROWS[key] = old
    else:
        m1.ROWS.pop(key, None)
    far = max((f for f, _ in good), default=0)
    good = [r for f, r in good if f == far]
    print(f'{sig}: {len(good)} row(s) agree with all captures ({far} rows run); best {best[0]} / {best[3]}: {best[2]}')
    for r in good[:40]:
        print('   ', r)
    return good


AI = {}                                                 # find: which instruction byte is a cycle's low address


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['find'] and len(a) >= 4:
        if '--ai' in a:                                 # e.g. --ai 1  or  --ai 1,2,2  or  --ai sp
            k = a.index('--ai')
            v = a[k + 1]
            AI[a[1]] = v if not v[0].isdigit() else int(v) if ',' not in v else tuple(int(x) for x in v.split(','))
            del a[k:k + 2]
        find(a[1], a[2], a[3:])
    elif a[:1] == ['alt'] and len(a) >= 6:
        alt(int(a[1]), a[2], None if a[3] == 'None' else a[3], a[4], a[5:])
    elif a[:1] == ['try'] and len(a) >= 3:
        try_rows(key_of(a[1]), a[2:])
    elif a[:1] == ['where'] and len(a) == 2:
        where(key_of(a[1]))
    elif a[:1] == ['before'] and len(a) >= 2:
        before([x for x in a[1:] if x != '--addr'], '--addr' in a)
    else:
        print(__doc__)
