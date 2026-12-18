#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The structural test of the register rewrite of the CPU machine:
`make check-machine-structure`.

For each block (the bus unit, the interrupt controller, the sequencer) the code that implements it must be a class
whose state is declared in one table, STATE = {name: width in bits}, and whose rules are next-state logic:
  T  no time: the block does not use a state number (no name `t`, no attribute `.t`, no stored value compared with
     the time, no `t + n` argument). A register-level block does not need the time at all.
  Q  nothing is removed from or inserted into a list (queue, word list, event list) except in the block's clocked
     rule, the method `clock` (no .pop / .insert / .remove / .append / .extend / .clear / del / slice assignment
     elsewhere)
  D  every attribute the block assigns (self.X = ...) is declared in STATE with its width (or in WIRES: a connection
     to another block or a diagnostic log, no state of its own); a block that is a
     function, not a class, has no such table and fails D
  S  no decision from a mnemonic or a signature string: no comparison,
     `in`, subscript or `.get()` with an instruction's `.sig` / `.mn`, no `.startswith` / `.split` / ... on it. Error
     texts (f-strings) and calls that only hand the name on (the logs) are not decisions. S also holds in the driver
     and the functions the blocks call (DRIVER), which are not register classes. S also finds a
     read of the decoder reference's operand list (an attribute `.op`): every operand comes from the instruction
     latch through the operand former's generated table (m3.Datapath.formed); the decoder's list is read only by the
     cross-check (m3.opcheck) and the table's generator, outside the blocks and the driver
A block passes when all four hold. `structure.py selftest` plants three unlike violations into each block that passes
(a one-state look-ahead `have(k, t + 1)`; a retroactive pop of the queue outside the clocked rule; a decision from a
mnemonic) and requires each to be found, and the string decision into each DRIVER function.

  structure.py [check]      every block, a line each; exit 1 if one fails
  structure.py selftest     the planted violations must fail
  structure.py table        the declared registers of the blocks that pass, with widths and the sum
  structure.py dumpfmt      the per-state dump's fields with their widths (m2.py dump), from the STATE tables
"""
import ast
import inspect
import os
import sys
import textwrap

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# (block, module, the name of the class or function that implements it). The rewrite changes these names as each
# block becomes a register class; until then they name today's code, which must fail.
BLOCKS = [('bus unit', 'm2', 'Bus'), ('interrupt controller', 'm2', 'IntCtl'), ('sequencer', 'm3', 'Seq'),
          ('datapath', 'm3', 'Datapath')]
# the driver and the functions the blocks call that are not register classes: rule S only
DRIVER = [('m2', 'run'), ('m2', 'entry_insn'), ('m3', 'program'), ('m3', 'entry'), ('m3', 'psw_read'),
          ('m3', '_psw_read'), ('m3', 'dl_loads')]
NAMES = {'sig', 'mn'}
STROPS = {'startswith', 'endswith', 'split', 'rsplit', 'replace', 'find', 'index', 'count', 'strip', 'lower', 'upper',
          'get'}
LISTOPS = {'pop', 'insert', 'remove', 'append', 'extend', 'clear', 'popleft', 'appendleft'}
TIME = {'t', 'tm', 'tmax'}


def target(mod, name):
    import m2                                                   # noqa: F401
    import m3                                                   # noqa: F401
    return getattr(sys.modules[mod], name)


def _names(node):
    """does the expression hold an instruction's mnemonic / signature (an attribute .sig / .mn), outside f-strings"""
    if isinstance(node, ast.JoinedStr):
        return False
    if isinstance(node, ast.Attribute) and node.attr in NAMES:
        return True
    return any(_names(c) for c in ast.iter_child_nodes(node))


def strings(tree):
    """rule S: the decisions from a mnemonic or a signature string in a parsed source, and the reads of the decoder's
    operand list (`.op`)"""
    out = []
    for n in ast.walk(tree):
        ln = getattr(n, 'lineno', 0)
        if isinstance(n, ast.Attribute) and n.attr == 'op' and isinstance(n.ctx, ast.Load):
            out.append(f'S: line {ln}: the decoder\'s operand list (.op), not the operand former')
        if isinstance(n, ast.Compare) and _names(n):
            out.append(f'S: line {ln}: a comparison with a mnemonic / signature')
        elif isinstance(n, ast.Subscript) and _names(n.slice):
            out.append(f'S: line {ln}: a table keyed on a mnemonic / signature')
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in STROPS and \
                (_names(n.func.value) or (n.func.attr == 'get' and any(_names(a) for a in n.args))):
            out.append(f'S: line {ln}: .{n.func.attr}() on a mnemonic / signature')
    return out


def faults(src, kind):
    """the violations in the source of one block (kind: 'class' or 'function')"""
    tree = ast.parse(textwrap.dedent(src))
    out = strings(tree)
    top = tree.body[0]
    state = None
    if isinstance(top, ast.ClassDef):
        for n in top.body:
            if isinstance(n, ast.Assign) and any(isinstance(x, ast.Name) and x.id == 'STATE' for x in n.targets):
                try:
                    state = ast.literal_eval(n.value)
                except ValueError:
                    out.append('D: STATE is not a literal table')
    else:
        out.append('D: a function, not a class with a declared STATE table')
    wires = ()
    if isinstance(top, ast.ClassDef):
        for n in top.body:
            if isinstance(n, ast.Assign) and any(isinstance(x, ast.Name) and x.id == 'WIRES' for x in n.targets):
                wires = ast.literal_eval(n.value)
    if isinstance(top, ast.ClassDef) and state is None:
        out.append('D: no STATE table')

    def walk(node, method):
        for ch in ast.iter_child_nodes(node):
            m = ch.name if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef)) and isinstance(node, ast.ClassDef) \
                else method
            ln = getattr(ch, 'lineno', 0)
            if isinstance(ch, ast.Name) and ch.id in TIME:
                out.append(f'T: line {ln}: the time `{ch.id}`')
            if isinstance(ch, ast.arg) and ch.arg in TIME:
                out.append(f'T: line {ln}: a time argument `{ch.arg}`')
            if isinstance(ch, ast.Attribute) and ch.attr in TIME:
                out.append(f'T: line {ln}: the time `.{ch.attr}`')
            if m != 'clock':
                if isinstance(ch, ast.Call) and isinstance(ch.func, ast.Attribute) and ch.func.attr in LISTOPS:
                    out.append(f'Q: line {ln}: .{ch.func.attr}() outside the clocked rule')
                if isinstance(ch, ast.Delete):
                    out.append(f'Q: line {ln}: del outside the clocked rule')
                if isinstance(ch, ast.Assign) and any(isinstance(x, ast.Subscript) and isinstance(x.slice, ast.Slice)
                                                      for x in ch.targets):
                    out.append(f'Q: line {ln}: a slice assignment outside the clocked rule')
            if state is not None and isinstance(ch, (ast.Assign, ast.AugAssign)):
                state_or_wires = set(state) | set(wires)
                tg = ch.targets if isinstance(ch, ast.Assign) else [ch.target]
                for x in tg:
                    for y in ([x] if not isinstance(x, ast.Tuple) else x.elts):
                        if isinstance(y, ast.Attribute) and isinstance(y.value, ast.Name) and y.value.id == 'self' \
                                and y.attr not in state_or_wires:
                            out.append(f'D: line {ln}: self.{y.attr} is not declared in STATE')
            walk(ch, m)
    walk(top, None)
    return out


def check(verbose=True):
    bad = 0
    for blk, mod, name in BLOCKS:
        obj = target(mod, name)
        f = faults(inspect.getsource(obj), 'class' if inspect.isclass(obj) else 'function')
        bad += bool(f)
        if verbose:
            kinds = sorted({x[0] for x in f})
            print(f'{blk:21s} {mod}.{name:12s} {"ok  " if not f else "FAIL"}'
                  + (f' {len(f)} violations ({", ".join(kinds)}): ' + '; '.join(f[:3]) if f else ''))
    print(f'structure: {len(BLOCKS) - bad} / {len(BLOCKS)} blocks are register classes')
    dbad = 0
    for mod, name in DRIVER:
        f = strings(ast.parse(textwrap.dedent(inspect.getsource(target(mod, name)))))
        dbad += bool(f)
        if verbose and f:
            print(f'driver {mod}.{name:12s} FAIL {len(f)} violations: ' + '; '.join(f[:3]))
    print(f'structure: {len(DRIVER) - dbad} / {len(DRIVER)} driver functions take no decision from a string')
    return bad + dbad


PLANTS = (('a one-state look-ahead', '    def plant(self, k, t):\n        return self.have(k, t + 1)\n'),
          ('a retroactive pop', '    def plant(self):\n        self.queue.pop()\n'),
          ('a decision from a mnemonic', "    def plant(self):\n        return self.I.mn in ('EI', 'DI')\n"),
          ('the decoder\'s operand list', "    def plant(self):\n        return self.I.op[0][1]\n"))
DPLANT = "    if I.sig.startswith('MS '):\n        pass\n"      # (into a driver function's body)
DPLANT_OP = "    x = [o for o in I.op if o[0] == 'IND']\n"     # (the decoder's operands)


def selftest():
    found = n = 0
    for blk, mod, name in BLOCKS:
        obj = target(mod, name)
        if not inspect.isclass(obj):
            continue
        src = textwrap.dedent(inspect.getsource(obj))
        if faults(src, 'class'):
            continue
        for what, code in PLANTS:
            n += 1
            f = faults(src.rstrip() + '\n\n' + code, 'class')
            found += bool(f)
            print(f'{blk:21s} planted {what:24s} {"found" if f else "NOT FOUND"}: {f[:1]}')
    # and on a class written here, so that the self-test has something to plant into before any block passes
    base = 'class X:\n    STATE = {"q": 3}\n\n    def clock(self):\n        self.q = 0\n'
    for what, code in PLANTS:
        n += 1
        f = faults(base + '\n' + code, 'class')
        found += bool(f)
        print(f'{"(a register class)":21s} planted {what:24s} {"found" if f else "NOT FOUND"}: {f[:1]}')
    for mod, name in DRIVER:
        src = textwrap.dedent(inspect.getsource(target(mod, name)))
        if strings(ast.parse(src)):
            continue
        for what, code in (('a decision from a signature', DPLANT), ('the decoder\'s operand list', DPLANT_OP)):
            n += 1
            f = strings(ast.parse(src.rstrip() + '\n' + code))
            found += bool(f)
            print(f'{"driver " + mod + "." + name:21s} planted {what:24s} {"found" if f else "NOT FOUND"}: {f[:1]}')
    ok = not faults(base, 'class')
    print(f'selftest: {found} / {n} planted violations found; the clean class {"passes" if ok else "FAILS"}')
    return 0 if found == n and ok else 1


def table():
    tot = 0
    for blk, mod, name in BLOCKS:
        obj = target(mod, name)
        if not inspect.isclass(obj) or not hasattr(obj, 'STATE'):
            print(f'{blk}: not a register class')
            continue
        s = sum(obj.STATE.values())
        tot += s
        print(f'{blk} ({mod}.{name}): {s} bits')
        for k, v in obj.STATE.items():  # (WIRES are connections, no bits)
            print(f'  {k:10s} {v:3d}')
    print(f'total: {tot} bits')


if __name__ == '__main__':
    a = sys.argv[1:] or ['check']
    if a[0] == 'selftest':
        sys.exit(selftest())
    if a[0] == 'table':
        table()
        sys.exit(0)
    if a[0] == 'dumpfmt':                       # the dump's fields, generated from the STATE tables (m2.dump_format)
        fmt = target('m2', 'dump_format')()
        for nm, bits, dig in fmt:
            print(f'  {nm:14s} {bits:3d} bits {dig:2d} digits')
        print(f'dumpfmt: {len(fmt)} fields, {sum(b for _, b, _ in fmt[1:-4])} register bits, '
              f'{sum(d for _, _, d in fmt) + len(fmt)} bytes a line (with the separators and the newline)')
        sys.exit(0)
    sys.exit(1 if check() else 0)
