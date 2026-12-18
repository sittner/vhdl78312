#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""uPD78312, acceptance of a request: the survey of the stored captures. NOT the machine: this tool reads from each capture where the chip took a request and puts
beside it what the machine (m1.py, rows only) says about the states around it. Nothing here is used by m1 / m2.

Per capture with a request, in states from the marker write:
  raise   the state in which the request is raised: the end of the write cycle that sets the flag (a software
          request), or the timer's underflow (the edge of the 6-state timer clock MD0 + 1 periods behind the end of
          the TMC0 write cycle, and every MD0 + 1 periods after it)
  clear   the last event before the acceptance that clears the scan counter by the manual (PDF 186): the end of a
          write cycle to an interrupt control or macro service control register, EI's bit operation, a return's
          state with the bus held
  free    the first state in which the execution unit has no instruction (the instruction before has ended)
  held    the state with the bus held (the entry's A, read from the capture: the state before the vector cycle; a
          transfer: the state the fetch grid slips by)
  first cycle  the vector cycle / the transfer's first cycle on the pins

  acc.py table SET [SET ...]      the table
  acc.py survey SET[:i,j] ...     the same per entry from the machine with the interrupt controller (m2.py), with
                                  the verdict of `m2.py bus` on the capture
  acc.py result SET TABLE         the captures of a set against the table `predict` wrote before they were taken
  acc.py predict SET [FIRST LAST] the machine's prediction for a set that is not taken yet (a Markdown table);
                                  the columns: SETVARS[SET], else VARIANTS; the observable: observed()
  acc.py select CANDSET OUT.json  before a set is designed: the candidates (bench.py: q30cand, q31cand) in which the
                                  open readings (SELSETS / SELVARS) give another observable than the base. A reading
                                  whose column never differs cannot be decided by such tests
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
import m1                                                       # noqa: E402

IC = {0xc0: 'CRIC00', 0xc2: 'CRIC01', 0xc4: 'CRIC10', 0xc6: 'CRIC11', 0xc8: 'EXIC0', 0xca: 'EXIC1', 0xcc: 'EXIC2',
      0xce: 'TMIC0', 0xd0: 'TMIC1', 0xd2: 'TMIC2', 0xda: 'SEIC', 0xdc: 'SRIC', 0xde: 'STIC', 0xe0: 'ADIC', 0xe2: 'TBIC'}
MS = {a + 1: n[:2] + 'MS' + n[4:] for a, n in IC.items()}       # the macro service control registers (odd addresses)
ROWS_OUT = []


def hook(setname, i, t, t0, want, got, stop, log, ok):
    name = t['mn']
    tr = list(m1.TRACE)
    bl = list(m1.BUSLOG)
    cyc = {s: (k, a) for s, k, a in got}
    ev = []                                             # (state, kind, text)
    for s, w, nm, idx, row in bl:
        if w == 'W' and s in cyc and cyc[s][0] == 'I' and ('sfr' in nm):
            a = cyc[s][1]
            if a in IC or a in MS:
                ev.append((s + 3, 'clear', f'{IC.get(a) or MS.get(a)} written, cycle {s - t0}..{s + 2 - t0}'))
            if a == 0x80:
                ev.append((s, 'tmc0', ''))
    for s, nm, idx, tok in tr:
        if nm == 'EI ' and idx == 1:
            ev.append((s + 1, 'clear', f'EI bit operation in {s - t0}'))
        if nm == 'RETI ' and tok.startswith('A'):
            ev.append((s + 1, 'clear', f'RETI held state {s - t0}'))
        if nm == 'RETCS addr16' and tok.startswith('A'):
            ev.append((s + 1, 'clear', f'RETCS held state {s - t0}'))
    # the rows' first and last states
    first = {}
    last = {}
    for s, nm, idx, tok in tr:
        first.setdefault((nm, s - idx), s)
    starts = [s for s, nm in log]
    ents = [(s, nm) for s, nm in log if nm in ('INT', 'INT TPF')]
    for s, nm in ents:
        words = [(x, tok) for x, n2, idx, tok in tr if n2 == nm and x >= s]
        a_st = next((x for x, tok in words if tok.startswith('A')), None)
        a_last = None
        for x, tok in words:                            # the A word's last state (it waits for the bus)
            if tok.startswith('A'):
                a_last = x
            elif a_last is not None:
                break
        prev = [x for x, n2, idx, tok in tr if x < s]
        free = (max(prev) + 1) if prev else s
        cl = [e for e in ev if e[1] == 'clear' and e[0] <= a_last]
        ROWS_OUT.append(dict(set=setname, i=i, name=name, ok=ok, kind=nm, free=free - t0, first=s - t0,
                             held=a_last - t0, clear=(cl[-1][0] - t0, cl[-1][2]) if cl else None,
                             tmc0=[e[0] - t0 for e in ev if e[1] == 'tmc0']))


def table(sets):
    m1.TRACE, m1.BUSLOG, m1.HOOK = [], [], hook
    import contextlib
    import io
    for s in sets:
        with contextlib.redirect_stdout(io.StringIO()):
            (m1.check_iram if s.startswith('iram:') else m1.check)(s.split(':')[-1], False)
    print('set test  kind     ok  clear  free  first  held   held-clear  name / the clear')
    for r in ROWS_OUT:
        c = r['clear']
        print(f"{r['set']:5s} {r['i']:3d}  {r['kind']:8s} {'ok ' if r['ok'] else 'DIF'} {c[0] if c else '-':>5} {r['free']:5d} "
              f"{r['first']:5d} {r['held']:5d}   {r['held'] - c[0] if c else '-':>5}      {r['name'][:40]:40s} {c[1] if c else ''}")


VARIANTS = (('base', {}), ('RET=2', {'RET': 2}), ('RET=4', {'RET': 4}), ('UF=-1', {'UF': -1}), ('UF=-5', {'UF': -5}),
            ('ge', {'MATCH': 'ge'}))
# (no column IDLE=1, "one state more for a request found while the unit waits for an opcode": m2.ENT says where such
# a request is taken)
# the columns of a set's prediction table (default: VARIANTS, the columns of q28)
SETVARS = {
    'q31': (('base', {}), ('CUF=-1', {'CUF': -1}), ('CUF=-3', {'CUF': -3}), ('MSISPR', {'MSISPR': True}),
            ('MSIE=0', {'MSIE': False}), ('MSCLEAR=0', {'MSCLEAR': False})),
    'q30': (('base', {}), ('UF=-2', {'UF': -2}), ('UF=-4', {'UF': -4}), ('CLR=3 SEQ=1', {'CLR': 3, 'SEQ': 1}),
            ('CLR=3 SEQ=1 UF=-2', {'CLR': 3, 'SEQ': 1, 'UF': -2}), ('AGE=1 UF=-4', {'AGE': 1, 'UF': -4}),
            ('RD=0', {'RD': 0}), ('RD=2', {'RD': 2}), ('HOLD=4', {'HOLD': 4})),
    # (q30's columns as its prediction was written: the parameters have other values since, HOLD is gone. The
    # stored table build/itest/bq/q30_predicted.md is the record; `acc.py predict q30` no longer reproduces it)
}
SETVARS['q34'] = (('base', {}), ('TMC_LONG=0', {'TMC_LONG': 0}), ('RETCLR=ispr', {'RETCLR': 'ispr'}))
# The standby sets' tables as written before the captures are build/itest/bq/q35 ... q39_predicted.md: the record.
# Their columns were readings that the sets refuted and that are gone from m2 (q35: HDI=flag, HISPR=0; q37:
# BLK=once, BLK=hold; q38: TOP=four, TOP=7; q39: RETCLR=ispr): `acc.py predict` gives the columns that are left
SETVARS['q35'] = (('base', {}), ('HV=0', {'HV': 0}), ('HV=2', {'HV': 2}), ('ENT=any', {'ENT': 'any'}))
SETVARS['q37'] = SETVARS['q38'] = (('base', {}),)
# (q39's table as written: build/itest/bq/q39_predicted.md; RETCS's fitted clear is gone)
GAPS = {'q35', 'q37', 'q38', 'q40', 'q40cand', 'q45', 'q46', 'q49'}                      # sets whose observable has every cycle that follows 16 states or more without one
#                                     (the first cycle behind a standby): H<low address>@state
# q40 (the returns against the scan counter, HALT behind the return as the means of measurement): its table as written is
# build/itest/bq/q40_predicted.md; the columns were readings the set refuted and that are gone from m2 / m3 (RETCS's
# fitted clear, RETCS_RST, RETCNT = keep / clear); what is left as numbers: RSTLAT, RETHOLD, RETCMP
SETVARS['q39'] = SETVARS['q40'] = SETVARS['q40cand'] = (('base', {}), ('RSTLAT=0', {'RSTLAT': 0}), ('RSTLAT=2', {'RSTLAT': 2}), ('RETCMP=0', {'RETCMP': False}),
                                       ('RETHOLD=2', {'RETHOLD': 2}), ('RETCLR=ispr', {'RETCLR': 'ispr'}))
SETVARS['q45'] = SETVARS['q46'] = (('base', {}), ('HV=0', {'HV': 0}), ('ENT=any', {'ENT': 'any'}))
# (q42's table as written: build/itest/bq/q42_predicted.md; its columns PSWRD=word / last / next / psw were readings
# the set refuted and are gone from m3.psw_read)
SETVARS['q42'] = (('base', {}),)
# The last bench round. q49: HM = the reading "a release that resets the HLT F/F waits m states";
# q51: the readings of the PSW's word read and of a byte read of FFFFH (m3.PSW_HI, PSWH_I, PSWH_X)
SETVARS['q49'] = (('base', {}), ('HV=0', {'HV': 0}), ('HV=2', {'HV': 2}))      # (as written: + HM=1, refuted and gone)
SETVARS['q51'] = (('base', {}), ('PSW_HI=pre', {'PSW_HI': 'pre'}), ('PSW_HI=next', {'PSW_HI': 'next'}), ('PSW_HI=nexthi', {'PSW_HI': 'nexthi'}),
                  ('PSW_HI=pswh', {'PSW_HI': 'pswh'}), ('PSW_HI=same', {'PSW_HI': 'same'}), ('PSWH_I=00', {'PSWH_I': '00'}),
                  ('PSWH_I=pswh', {'PSWH_I': 'pswh'}), ('PSWH_I=last', {'PSWH_I': 'last'}), ('PSWH_X=next', {'PSWH_X': 'next'}),
                  ('PSWH_X=pswh', {'PSWH_X': 'pswh'}))
SETVARS['q52'] = (('base', {}), ('PSW_HI=tgt', {'PSW_HI': 'tgt'}), ('PSW_HI=pre', {'PSW_HI': 'pre'}), ('PSW_XHI=tgt', {'PSW_XHI': 'tgt'}),
                  ('PSW_XHI=00', {'PSW_XHI': '00'}))
SETVARS['q53'] = (('base', {}), ('PSW_HI=tgt3', {'PSW_HI': 'tgt3'}), ('PSW_HI=tgt', {'PSW_HI': 'tgt'}),
                  ('PSW_XHI=tgt', {'PSW_XHI': 'tgt'}))
# q55 (INTE2 session): the three PSW rules on what q51 - q53 left (the stack byte moved, targets beyond
# FE18H, an entry, PUSHU / POPU, a word read of external RAM, a string)
SETVARS['q55'] = (('base', {}), ('PSW_HI=dl', {'PSW_HI': 'dl'}), ('PSW_HI=tgt', {'PSW_HI': 'tgt'}), ('PSW_XHI=pre', {'PSW_XHI': 'pre'}))
# q56 (the session behind the INTE2 session): the AD rule on loads and stores through [rp] (m3.DL_SRC)
SETVARS['q56'] = (('base', {}), ('DL_SRC=pins', {'DL_SRC': 'pins'}), ('DL_SRC=writes', {'DL_SRC': 'writes'}),
                  ('DL_SRC=reads', {'DL_SRC': 'reads'}), ('PSW_XHI=pre', {'PSW_XHI': 'pre'}), ('PSW_HI=dl', {'PSW_HI': 'dl'}))
# q57 (the bench slot on w17): the latch behind a load, one input at a time
SETVARS['q57'] = (('base', {}), ('DL_SRC=writes', {'DL_SRC': 'writes'}), ('DL_SRC=pins', {'DL_SRC': 'pins'}),
                  ('PSW_XHI=pre', {'PSW_XHI': 'pre'}))
# q58 (behind q57): the latch as a function of one input at a time, and the stop rule's set
# (the readings' own columns are in that table, from the first evaluation of the stored readings)
SETVARS['q58'] = (('base', {}), ('DL_SRC=writes', {'DL_SRC': 'writes'}))
RESREG = {'q51', 'q52', 'q53', 'q55', 'q56', 'q56r', 'q57', 'q58'}                    # sets whose observable has X and A as the harness copies them to the result block
#                                     (the first run of writes at the low addresses 00H, 01H, 02H behind the marker)


def resreg(cyc):
    w = [c for c in cyc if c[1] == 'W']
    for a, b, c in zip(w, w[1:], w[2:]):
        if (a[2] & 0xff, b[2] & 0xff, c[2] & 0xff) == (0, 1, 2):
            return 'AX=' + ''.join('??' if x[3] is None else f'{x[3]:02X}' for x in (b, a))
    return 'AX=--'


SELVARS = (('UF=-2', {'UF': -2}), ('UF=-4', {'UF': -4}), ('CLR=3 SEQ=1', {'CLR': 3, 'SEQ': 1}))
SELSETS = {'q31cand': (('CUF=-1', {'CUF': -1}), ('CUF=-3', {'CUF': -3}), ('CUF=0', {'CUF': 0}))}


def select(setname, out):
    """the candidates of a set (bench.py: q30cand) in which the open readings SELVARS give another observable than
    the base: their indices, as JSON, for the generator of the set that is captured"""
    import json
    tests = json.load(open(os.path.join(m1.WORK, 'build', 'itest', 'bq', setname + '_trace.json')))['tests']
    keep, seen = [], {}
    for i, t in enumerate(tests):
        base = observed(setname, i, {}, timed=True)
        cols = tuple(observed(setname, i, v, timed=True) != base for _, v in SELSETS.get(setname, SELVARS))
        if any(cols[1:]):                               # UF=-4 or the split: every such test
            keep.append(i)
        elif cols[0] and seen.get(t['mn'].split(',')[1], 0) < 6:   # UF=-2 only: six per level
            seen[t['mn'].split(',')[1]] = seen.get(t['mn'].split(',')[1], 0) + 1
            keep.append(i)
        print(i, t['mn'], base, cols, flush=True)
    json.dump(keep, open(out, 'w'))
    print(f'{len(keep)} of {len(tests)} candidates kept -> {out}')

SFRWATCH = (0x40, 0x0a)             # the SFRs the transfers of q31 use (MM, CR01): their cycles are in its observable
STORETIME = {'q31', 'q34', 'q35', 'q37', 'q38', 'q39', 'q40', 'q40cand', 'q45', 'q46', 'q49'}          # sets whose observable has the state of every store, too
TIMED = {'q30', 'q31', 'q34', 'q35', 'q37', 'q38', 'q39', 'q40', 'q40cand', 'q45', 'q46', 'q49'}                     # sets whose observable has the state of every vector cycle (from the marker write)
STORES = (0xf0, 0xf1)               # result bytes a test stores at D1F0H / D1F1H: part of the observable
SETSTORES = {'q34': tuple(range(0xe8, 0xf0)) + tuple(range(0xf0, 0xfd)), 'q35': (0xf1, 0xf2, 0x08, 0x09), 'q37': (0xf1, 0xf2), 'q38': (0xf1, 0xf2), 'q40': (0xf1, 0xf2), 'q40cand': (0xf1, 0xf2), 'q45': (0xf1, 0xf2, 0x08, 0x09), 'q46': (0xf1, 0xf2), 'q49': (0xf2,)}   # (q34 F: the banks, D1E8H ... D1FCH)
WSEQ = {'q42', 'q43', 'q44', 'q44w', 'q51', 'q52', 'q53', 'q55'}      # sets whose observable is every write cycle behind the marker (the calls' pushes, the
#                                     stores, the harness's copy of the result block): their number, the state of
#                                     the tenth, and a check sum over (state, low address, data); 'Wx' = a datum
#                                     the machine does not know
ZERO = {'q34', 'q44', 'q44w'}                      # sets whose observable has every data cycle at a low address 00 (the store to 0000H:
#                                     ZI = internal, ZW = external with /WR), with its state


@m1.functools.lru_cache(maxsize=None)
def _batches(setname):
    import json
    return json.load(open(os.path.join(m1.WORK, 'build', 'itest', 'bq', setname + '_trace_b.json')))['batches']


def position(setname, i):
    """q40: where a test's return falls on the scan counter, from the machine's run: (the return's state with the
    bus held - the first state the counter shows 0 behind the handler's last write to a control register) mod 16,
    and the same for the return row's first word. None: the run has no return behind such a write"""
    import m2
    import m3                                                   # noqa: F401
    b = [x for x in _batches(setname) if x[0] <= i < x[0] + x[1]][0]
    m2.TRACE, m2.BUSLOG = [], []
    try:
        M = m2.batch(bytes.fromhex(b[2]), 0, tmax=60000)
        tr = list(m2.TRACE)
    finally:
        m2.TRACE = m2.BUSLOG = None
    mk = [c[0] for c in M.out if c[1] == 'W' and c[2] == 0xe0 and c[3] == 0x15]
    held = [s for s, nm, idx, tok in tr if nm in ('RETI ', 'RETCS addr16') and tok.startswith('A') and mk and s > mk[0]]
    if not held:
        return None
    cl = [s for s, w in M.ic.log if w.startswith('clear: write') and mk[0] < s < held[0]]
    return (held[0] - cl[-1] - m2.IntCtl.CLR) % 16 if cl else None


def select40(setname, out):
    """q40cand: per return, level, group and probe level the candidates whose return falls on another state of the
    counter (position()): the first candidate of every position, as JSON for bench.py's q40"""
    import json
    from multiprocessing import Pool
    tests = json.load(open(os.path.join(m1.WORK, 'build', 'itest', 'bq', setname + '_trace.json')))['tests']
    with Pool() as p:
        pos = p.starmap(position, [(setname, i) for i in range(len(tests))], chunksize=8)
    seen, keep = {}, []
    for i, t in enumerate(tests):
        key = (t['mn'].split(':')[0], t['mn'].split(' at level ')[1][0])
        if pos[i] is not None and pos[i] not in seen.setdefault(key, set()):
            seen[key].add(pos[i])
            keep.append(i)
    for key, v in seen.items():
        print(f'{key[0]:40s} probe level {key[1]}: {len(v):2d} positions of 16: {" ".join(map(str, sorted(v)))}')
    json.dump(keep, open(out, 'w'))
    print(f'{len(keep)} of {len(tests)} candidates kept -> {out}')


def wseq(cyc, upto=2600):
    """the write cycles of a test (states from the marker, up to `upto`) as one word"""
    import zlib
    w = [(c[0], c[2] & 0xff, c[3]) for c in cyc if c[1] == 'W' and 0 < c[0] < upto]
    if any(d is None for _, _, d in w):
        return f'W{len(w)}@{w[min(9, len(w) - 1)][0]}:x' + ','.join(str(k) for k, x in enumerate(w) if x[2] is None)[:24]
    return f'W{len(w)}@{w[min(9, len(w) - 1)][0] if w else 0}:{zlib.crc32(repr(w).encode()) & 0xffff:04X}'


def observed(setname, i, var, phase=0, timed=None):
    """what the machine says test i of a set shows, under a variant of the controller's parameters: per entry the
    low byte of the pushed return address (with @state of the vector cycle from the marker write, for the sets in
    TIMED), then the bytes stored at D1F0H / D1F1H; or the error the machine stops with"""
    import json
    import m2
    import m3
    base = os.path.join(m1.WORK, 'build', 'itest', 'bq')
    b = [x for x in _batches(setname) if x[0] <= i < x[0] + x[1]][0]
    names = [k for k in dir(m2.IntCtl) if k.isupper()]
    keep = {k: getattr(m2.IntCtl, k) for k in names}
    keep_mod = {k: getattr(m2, k) for k in var if k not in keep and hasattr(m2, k)}
    keep_m3 = {k: getattr(m3, k) for k in var if k not in keep and k not in keep_mod and hasattr(m3, k)}
    for k, v in var.items():
        if k in keep_mod:
            setattr(m2, k, v)
        elif k in keep_m3:
            setattr(m3, k, v)
        elif k not in keep:
            raise SystemExit(f'no parameter {k} in m2.IntCtl')
        else:
            setattr(m2.IntCtl, k, v)
    try:
        M = m2.batch(bytes.fromhex(b[2]), phase, tmax=60000)
    finally:
        for k, v in keep_m3.items():
            setattr(m3, k, v)
        for k, v in keep.items():
            setattr(m2.IntCtl, k, v)
        for k, v in keep_mod.items():
            setattr(m2, k, v)
    mk = [c[0] for c in M.out if c[1] == 'W' and c[2] == 0xe0 and c[3] == 0x15]
    if not mk:
        return 'no marker: ' + str(M.err)
    timed = setname in TIMED if timed is None else timed
    out = []
    for s, name, vec in M.entries:
        if s < mk[0] or name == 'INT CS':               # (a context-switch entry pushes nothing: its handler's store)
            continue
        w = [c for c in M.out if c[0] > s and c[1] == 'W'][:4]     # PSWH, PSWL, PCH, PCL
        v = [c for c in M.out if c[0] > s and c[1] == 'I'][:1]     # the vector cycle
        out.append((f'{w[3][3]:02X}' if len(w) == 4 and w[3][3] is not None else '??') +
                   (f'@{v[0][0] - mk[0]}' if timed and v else ''))
    if setname in STORETIME:                            # a transfer's SFR cycle: the state it starts in
        out += [f'S{c[2]:02X}@{c[0] - mk[0]}' for c in M.out if c[0] > mk[0] and c[1] == 'I' and c[2] in SFRWATCH]
    if setname in ZERO:
        out += [f'Z{c[1]}@{c[0] - mk[0]}' for c in M.out if c[0] > mk[0] and c[1] in 'IW' and c[2] == 0]
    if setname in WSEQ:
        out.append(wseq([(c[0] - mk[0],) + tuple(c[1:]) for c in M.out if c[0] > mk[0]]))
    if setname in RESREG:
        out.append(resreg([c for c in M.out if c[0] > mk[0]]))
    if setname in GAPS:
        after = [c for c in M.out if c[0] >= mk[0]]
        out += [f'H{b[2]:02X}@{b[0] - mk[0]}' for a, b in zip(after, after[1:]) if b[0] - a[0] >= 20 and b[0] - mk[0] < 1500]
    for c in M.out:
        if c[0] > mk[0] and c[1] == 'W' and c[2] in SETSTORES.get(setname, STORES):
            out.append(f'{c[2]:02X}=' + ('??' if c[3] is None else f'{c[3]:02X}') +
                       (f'@{c[0] - mk[0]}' if setname in STORETIME else ''))
    return ' '.join(out) + (f' ({M.err})' if M.err else '')


pushed = observed


def predict(setname, first=0, last=10 ** 6):
    """what the machine says a set will show, before it is taken: per test the observable (observed()), under the
    base parameters and under each variant that is still open; '=' = as the base. A test in which a column differs
    decides that parameter."""
    import json
    tests = json.load(open(os.path.join(m1.WORK, 'build', 'itest', 'bq', setname + '_trace.json')))['tests']
    var = SETVARS.get(setname, VARIANTS)
    print('| test | what is run | base | ' + ' | '.join(n for n, _ in var[1:]) + ' | phases |')
    print('|---|---|---|' + '---|' * (len(var)))
    for i, t in enumerate(tests):
        if not first <= i <= last:
            continue
        base = observed(setname, i, {})
        ph = {observed(setname, i, {}, p) for p in (1, 2, 3, 4, 5)} | {base}
        cols = [observed(setname, i, v) for _, v in var[1:]]
        print(f'| {i} | {t["mn"]} | {base} | ' + ' | '.join('=' if c == base else c for c in cols) +
              f' | {"all six the same" if len(ph) == 1 else str(len(ph)) + " different"} |', flush=True)


def survey(sets):
    """the survey of the stored captures, from the machine: per capture and entry the state that raises the request, the event
    that cleared the scan counter before it, the counter's match, the entry's first word (all in states from the
    marker write, as the machine with the interrupt controller has them), and whether the capture agrees with that
    run in every cycle (m2.py bus). SET or SET:i,j"""
    import contextlib
    import io
    import json
    import m2
    import m3                                                   # noqa: F401
    print('| capture | test | raised (source) | clear before | match | first word | agrees |')
    print('|---|---|---|---|---|---|---|')
    for spec in sets:
        setname, only = spec.split(':')[0], ([int(x) for x in spec.split(':')[1].split(',')] if ':' in spec else None)
        base = os.path.join(m1.WORK, 'build', 'itest', 'bq')
        js = os.path.join(base, setname + '_trace')
        if setname in m1.OLD:
            js = os.path.join(m1.WORK, 'build', 'itest', m1.OLD[setname][0])
        tests = json.load(open(js + '.json'))['tests']
        batches = json.load(open(js + '_b.json'))['batches']
        for i, t in enumerate(tests):
            if only is not None and i not in only:
                continue
            with contextlib.redirect_stdout(io.StringIO()):
                g, n = m2.bus(setname, False, [i])
            if not n:
                continue
            M = m2.batch(bytes.fromhex([b for b in batches if b[0] <= i < b[0] + b[1]][0][2]), 0, tmax=60000)
            mk = [c[0] for c in M.out if c[1] == 'W' and c[2] == 0xe0 and c[3] == 0x15]
            if not mk:
                continue
            tm, lg = mk[0], M.ic.log
            ents = [(s, nm) for s, nm, _ in M.entries if s > tm]
            for k, (s, nm) in enumerate(ents[:3]):
                ma = [e for e in lg if e[0] <= s and e[1].startswith('match')][-1]
                fl = [e for e in lg if e[0] <= ma[0] and e[1].startswith('flag')]
                cl = [e for e in lg if e[0] <= ma[0] and e[1].startswith('clear')]
                f = (f'{fl[-1][0] - tm} ({"write" if "write" in fl[-1][1] else "timer"})') if fl else '-'
                c = f'{cl[-1][0] - tm} ({cl[-1][1][7:]})' if cl else '-'
                print(f'| {setname} {i}{"" if k == 0 else " (entry " + str(k + 1) + ")"} | {t["mn"][:44]} | {f} | {c} | '
                      f'{ma[0] - tm} ({ma[1].split("at ")[-1]}) | {s - tm} ({nm}) | {"yes" if g else "**no**"} |', flush=True)


def chip_observed(setname, i, timed=None):
    """the observable of observed(), from a capture: per entry (a vector cycle = an address cycle at a vector's
    address with four stack writes to falling addresses behind it, the first 3 states later) the low byte of the
    pushed return address, with the vector cycle's state for the sets in TIMED; then the bytes stored at D1F0H /
    D1F1H (external write cycles behind the marker)"""
    path = os.path.join(m1.WORK, 'build', 'itest', 'bq', setname, f'test_{i}.txt')
    if not os.path.exists(path):
        return None
    cyc = [c for c in m1.no_pulses(m1.chip(path)) if c[0] > 0]
    vecs = {v for _, _, v, _ in __import__('m2').SOURCES}
    timed = setname in TIMED if timed is None else timed
    out = []
    for j, c in enumerate(cyc):
        if c[1] == 'I' and c[2] in vecs:
            w = [x for x in cyc[j + 1:j + 8] if x[1] == 'W'][:4]
            if len(w) == 4 and all(w[k][2] == (w[0][2] - k) & 0xff for k in range(4)) and w[0][0] - c[0] == 3:
                out.append(f'{w[3][3]:02X}' + (f'@{c[0]}' if timed else ''))
    if setname in STORETIME:
        out += [f'S{c[2]:02X}@{c[0]}' for c in cyc if c[1] == 'I' and c[2] in SFRWATCH]
    if setname in ZERO:
        out += [f'Z{c[1]}@{c[0]}' for c in cyc if c[1] in 'IW' and c[2] == 0]
    if setname in WSEQ:
        out.append(wseq(cyc))
    if setname in RESREG:
        out.append(resreg(cyc))
    if setname in GAPS:
        after = [(0, 'W', 0xe0, 0x15)] + cyc
        out += [f'H{b[2]:02X}@{b[0]}' for a, b in zip(after, after[1:]) if b[0] - a[0] >= 20 and b[0] < 1500]
    for c in cyc:
        if setname in SETSTORES and c[0] > 1500:        # (behind the test: the monitor's own stack writes at xxFBH / xxFCH)
            break
        if c[1] == 'W' and c[2] in SETSTORES.get(setname, STORES):
            out.append(f'{c[2]:02X}={c[3]:02X}' + (f'@{c[0]}' if setname in STORETIME else ''))
    return ' '.join(out)


chip_pushed = chip_observed


def result(setname, table_path):
    """a set that was predicted (acc.py predict > table) against its captures: per test which columns the chip's
    bytes are, and per column the number of tests it gets right"""
    cols, score, n = None, {}, 0
    for l in open(table_path):
        f = [x.strip() for x in l.strip().strip('|').split('|')]
        if f[0] == 'test':
            cols = ['base'] + f[3:-1]
            continue
        if not f[0].isdigit() or cols is None:
            continue
        i, base = int(f[0]), f[2]
        pred = [base] + [base if x == '=' else x for x in f[3:-1]]
        chip = chip_observed(setname, i)
        if chip is None:
            continue
        n += 1
        if setname in WSEQ:
            # the capture goes on behind the batch's end (the monitor's own writes), the machine's run does not: the
            # number of writes and the check sum over all of them cannot be compared; the state of the tenth write
            # can (and the registers of RESREG). `m2.py bus SET NAME=value` compares every cycle with its data
            norm = lambda x: re.sub(r'W\d+@(\d+):\S+', r'W@\1', x)
            chip, pred = norm(chip), [norm(x) for x in pred]
        hit = [c for c, p in zip(cols, pred) if p == chip]
        for c in hit:
            score[c] = score.get(c, 0) + 1
        if 'base' not in hit:
            print(f'{setname} {i:3d} {f[1][:50]:50s} chip {chip or "(no entry)"}; base {base or "(no entry)"}; as: {", ".join(hit) or "no column"}')
    print(f'{setname}: {n} captures; tests whose pushed return addresses are a column\'s: ' +
          ', '.join(f'{c} {score.get(c, 0)}' for c in cols))


if __name__ == '__main__':
    if sys.argv[1:2] == ['result']:
        result(sys.argv[2], sys.argv[3])
    elif sys.argv[1:2] == ['select']:
        (select40 if sys.argv[2] == 'q40cand' else select)(sys.argv[2], sys.argv[3])
    elif sys.argv[1:2] == ['survey']:
        survey(sys.argv[2:])
    elif sys.argv[1:2] == ['predict']:
        predict(sys.argv[2], *[int(x) for x in sys.argv[3:5]])
    elif sys.argv[1:2] == ['table']:
        table(sys.argv[2:])
    else:
        sys.exit(__doc__)
