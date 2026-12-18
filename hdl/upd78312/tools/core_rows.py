#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The core's deliberate differences from the chip's rows (hdl/upd78312/README.md 4.6; docs/upd78312/cpu.md 7): the one
place between the micro-program (build/hdl/ucode_rom.txt: the chip's rows, `make ucode`) and the core's tables
(tools/gen_core.py). A row of the micro-program describes the chip; where the core differs on purpose, the difference
is an entry of hdl/upd78312/core_rows.txt, applied here, never an edit of the chip's row and never a special case in
the hand-written RTL. Read by tools/gen_core.py (the tables) and tools/coverage.py (which class runs which row).

The file: one entry per line, fields separated by ' | ':
  ID | row   | KEY    | WORDS  | REASON    a row of the core's own, laid out behind the chip's rows. KEY: a Python
                                           literal (bytes, signature); WORDS: a list of micro-words, each a dict over
                                           the micro-ROM's fields (gen_core.ORDER; {} = a word with no field)
  ID | class | KEY    | ROWKEY | REASON    the class KEY runs the row ROWKEY in the core (a class without a row of
                                           the chip's, or one whose chip row the core does not run)
  ID | dec   | B0 B1  | KEY    | REASON    the opcode B0 B1 (hex) decodes to the class KEY
REASON names the item of cpu.md 7 (or the README's difference) the entry carries out.

  core_rows.py list     print the entries
"""
import ast
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.environ.get('CORE_ROWS') or os.path.join(HERE, '..', 'core_rows.txt')   # (CORE_ROWS: another file, for a before / after)


def load(path=FILE):
    """-> dict(rows=[(id, key, words, reason)], cls={key: (id, rowkey, reason)}, dec={(b0, b1): (id, key, reason)})"""
    out = dict(rows=[], cls={}, dec={})
    ids = set()
    for n, ln in enumerate(open(path), 1):
        if not ln.strip() or ln.startswith('#'):
            continue
        p = [x.strip() for x in ln.rstrip('\n').split(' | ')]
        if len(p) != 5:
            sys.exit(f'core_rows: {path}:{n}: five fields expected, got {len(p)}')
        eid, kind, a, b, why = p
        ids.add(eid)
        if not why:
            sys.exit(f'core_rows: {path}:{n}: an entry without its reason')
        if kind == 'row':
            words = ast.literal_eval(b)
            if not words or not all(isinstance(w, dict) for w in words):
                sys.exit(f'core_rows: {path}:{n}: WORDS must be a list of dicts')
            out['rows'].append((eid, ast.literal_eval(a), words, why))
        elif kind == 'class':
            out['cls'][ast.literal_eval(a)] = (eid, ast.literal_eval(b), why)
        elif kind == 'dec':
            b0, b1 = a.split()
            k = (int(b0, 16), None if b1 == '--' else int(b1, 16))
            if k in out['dec']:
                sys.exit(f'core_rows: {path}:{n}: opcode {a} twice')
            out['dec'][k] = (eid, ast.literal_eval(b), why)
        else:
            sys.exit(f'core_rows: {path}:{n}: kind {kind!r}')
    return out


if __name__ == '__main__':
    if sys.argv[1:2] == ['list']:
        o = load()
        for eid, key, words, why in o['rows']:
            print(f'{eid} row {key}: {len(words)} words ({why})')
        for key, (eid, rk, why) in o['cls'].items():
            print(f'{eid} class {key} runs row {rk} ({why})')
        for (b0, b1), (eid, key, why) in sorted(o['dec'].items(), key=lambda x: (x[0][0], x[0][1] or 0)):
            print(f'{eid} dec {b0:02X} {"--" if b1 is None else f"{b1:02X}"} -> {key}')
    else:
        sys.exit(__doc__)
