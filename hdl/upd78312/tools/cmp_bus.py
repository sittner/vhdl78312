#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Emulator cycle mode against the chip's bus captures.

The trace tests of fw/itest (step 2-5, campaign, phase: RAM batches loaded through the monitor and called) run in the
emulator with --bus-trace; the bus cycles after the marker write (15H to D1E0H) are compared one by one with the
capture of the same test on the real uPD78312 (model/tools/cpubus.py text; probe set w15: AD0-AD7, /RD, /WR, ALE, or
the older w14: AD0-AD4, A12, where only the low 5 address / data bits are compared).
Compared per cycle: the state it starts in, its kind (read / write / internal = ALE only), the low address byte, and the
data byte of reads and writes.

  cmp_bus.py SET [SET ...] [-v] [--first I] [--count N] [--phase P] [--jobs J]
  cmp_bus.py SET ... --expect FILE               pass when exactly the traces of FILE differ, each with its numbers
                                                 (make check-cycle-bus: cmp_bus_known.txt; a new, a changed or a
                                                 now-agreeing trace fails); --write-expect FILE writes the list
  cmp_bus.py --show SET N LO HI [--phase P]     side by side: emulator instructions, emulator cycles, chip lines
      SET = s2 s3 s4 s5 camp irq phase (build/itest/<dir>/..._trace_b.json and its trace/ directory)

The window runs from the call of the batch to the end of the capture (harness, marker, test block, result code). The
two cycle lists are aligned by kind and address; a cycle agrees when its distance to the previous cycle and the data
of a write are the same. Every disagreement is listed (-v) with the emulator instructions running at that time, and
summarised by instruction class.

Not on the probes: held states (emulator kind X). Dropped from the captures: ALE pulses with an undriven bus (AD = FFH,
a waiting counter-unit access) and the second ALE half a state into a PSW access through its sfr address.
The phase of the counter- / timer-unit clock chain at the marker is not known: phases 0-5 are tried (the first one
without a difference is taken, else the best).
"""
import argparse
import json
import os
import re
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)
sys.path.insert(0, os.path.join(ROOT, 'fw', 'remon'))
sys.path.insert(0, os.path.join(ROOT, 'fw', 'itest'))

SETS = {
    's2': ('build/itest/s2/s2_trace', 'build/itest/s2/trace'),
    's3': ('build/itest/s3/s3_trace', 'build/itest/s3/trace'),
    's4': ('build/itest/s4/s4_trace', 'build/itest/s4/trace'),
    's5': ('build/itest/s5/s5_trace', 'build/itest/s5/trace'),
    'camp': ('build/itest/camp/c_trace', 'build/itest/camp/trace'),
    'irq': ('build/itest/camp/c_irqtr', 'build/itest/camp/irqtrace'),
    'phase': ('build/itest/phase/p_trace', 'build/itest/phase/trace'),
}
# bench requests (fw/itest/bench.py): build/itest/bq/<set>_trace*.json, captures in <set>/; a set name not above is
# taken as one of these (a superproject's own bench sets too)
for _s in ('q1', 'q1b', 'qx', 'q4', 'q7b', 'q13', 'q6', 'q11', 'q12', 'q7', 'q8', 'q9', 'q10',
           'q6b', 'q6c', 'q13b', 'q13c', 'q13d', 'q5c', 'q14', 'q14b', 'q15', 'q16'):   # this line: the overnight sets (captures of 2026-11-17)
    SETS[_s] = (f'build/itest/bq/{_s}_trace', f'build/itest/bq/{_s}')


def set_paths(s):
    return SETS.get(s) or (f'build/itest/bq/{s}_trace', f'build/itest/bq/{s}')
MARK_ADDR, MARK_DATA = 0xd1e0, 0x15
PHASES = [0, 1, 2, 3, 4, 5]        # clock phases tried per capture (--clk-phase: the counter unit sees it mod 3; the
                                   # last three matter only for the first timer-unit access of a capture)


def chip_cycles(path):
    """([(state, kind, a, d)], index of the marker write, address / data mask); kind F (read), W, I (ALE only).
    Probe set w15 (AD0-AD7; mask FFH) or w14 (AD0-AD4 and A12; mask 1FH, A12 is not compared).
    The capture's time base drifts against the CPU clock (a quarter state within a few thousand states), so the state
    grid is tracked along the capture: the offset follows the cycles that lie on the grid."""
    raw, mask = [], 0xff
    for l in open(path):
        m = re.match(r'\s*(-?[\d.]+)\s+(?:[\d.]+\s+)?([FRW\-]) A0-7=([0-9A-F]{2})(?: D0-7=([0-9A-F]{2}))?', l)
        if not m:
            m = re.match(r'\s*(-?[\d.]+)\s+(?:[\d.]+\s+)?([FRW\-]) A12=[01] A0-4=([0-9A-F]{2})(?: D0-4=([0-9A-F]{2}))?', l)
            if not m:
                continue
            mask = 0x1f
        raw.append((float(m.group(1)), m.group(2), int(m.group(3), 16), m.group(4)))
    k0 = min(range(len(raw)), key=lambda k: abs(raw[k][0])) if raw else None
    if k0 is None or abs(raw[k0][0]) > 0.3:
        return None

    def walk(seq):
        out, off = [], 0.0
        for t, k, a, d in seq:
            frac = (t - off) - round(t - off)
            if k == '-' and ((a == 0xff and mask == 0xff) or abs(frac) > 0.15):
                continue                         # ALE pulses that are no cycles: an undriven bus (a waiting counter-unit
                                                 # access), or off the state grid (the second clock phase: half a state
                                                 # into a PSW-through-sfr cycle, after a read or write with the bus in
                                                 # transition)
            out.append((round(t - off), 'I' if k == '-' else 'F' if k in 'FR' else 'W', a, int(d, 16) if d else None))
            off += 0.25 * frac
        return out
    fwd = walk(raw[k0:])
    back = walk(raw[k0 - 1::-1]) if k0 > 0 else []
    return back[::-1] + fwd, len(back), mask


def emu_cycles(path, mask=0xff):
    """[(state, kind, a, d)] from the first marker write on; address and data cut to the probes (mask)"""
    rows = []
    for l in open(path):
        f = l.split()
        if f[1] in 'Xq':                         # held states and sequential internal-ROM fetches: no ALE
            continue
        rows.append((int(f[0]), f[1], None if f[3] == '----' else int(f[3], 16), None if f[4] == '--' else int(f[4], 16)))
    i0 = next((i for i, r in enumerate(rows) if r[1] == 'W' and r[2] == MARK_ADDR and r[3] == MARK_DATA), None)
    if i0 is None:
        return None
    t0 = rows[i0][0]
    out = []
    for t, k, a, d in rows:
        kind = 'F' if k in 'FR' else 'W' if k == 'W' else 'I'
        out.append((t - t0, kind, None if a is None else a & mask, d & mask if kind != 'I' and d is not None else None))
    return out, i0, t0


def same(c, e):
    """a chip and an emulator cycle agree: 2 = fully, 1 = except the data of a read (memory the emulator does not
    have: RAM left by earlier tests, bytes behind the image), 0 = not"""
    if not (c[0] == e[0] and c[1] == e[1] and (e[2] is None or c[2] == e[2])):
        return 0
    if c[3] is None or e[3] is None or c[3] == e[3]:
        return 2
    return 1 if c[1] == 'F' else 0


def align(chip, emu, look=16, need=6):
    """Align the two cycle lists by kind and address, walking forward; after a difference the next place where
    `need` cycles agree again within `look` cycles on either side is taken. Then the spacing inside the aligned runs
    is checked. Returns (agree, sites): agree = chip cycles whose kind, address, write data and distance to the
    previous cycle are the emulator's; sites = [(chip index or None, emulator index or None, what)]."""
    ct = [(c[1], c[2]) for c in chip]
    et = [(e[1], e[2]) for e in emu]

    def resync(i, j, lim):
        best = None
        for tot in range(0, 2 * lim + 1):
            for di in range(max(0, tot - lim), min(lim, tot) + 1):
                dj = tot - di
                if i + di + need <= len(ct) and j + dj + need <= len(et) and ct[i + di:i + di + need] == et[j + dj:j + dj + need]:
                    return di, dj
        return best
    agree, sites = 0, []
    unknown = []                         # (chip, emulator) data of the last reads of memory the emulator does not have
    r = resync(0, 0, 80)
    if r is None:
        return 0, [(0, 0, 'no common start')], 0, 0
    i, j = r
    i0 = i
    prev = None
    while i < len(ct) and j < len(et):
        if ct[i] != et[j]:
            r = resync(i, j, look)
            if r is None:
                if len(ct) - i <= look + need or len(et) - j <= look + need:
                    break                        # the end of the window
                sites.append((i, j, 'alignment lost: chip ' + ' '.join(fmt(c) for c in chip[i:i + 6]) + ' | emulator ' + ' '.join(fmt(e) for e in emu[j:j + 6])))
                break
            di, dj = r
            sites.append((i, j, 'chip ' + (' '.join(fmt(c) for c in chip[i:i + di][:6]) or '-') + ' | emulator ' + (' '.join(fmt(e) for e in emu[j:j + dj][:6]) or '-')))
            i, j, prev = i + di, j + dj, None
            continue
        c, e = chip[i], emu[j]
        ok = True
        if prev is not None:
            dc, de = c[0] - chip[prev[0]][0], e[0] - emu[prev[1]][0]
            if dc != de:
                ok = False
                sites.append((i, j, f'spacing chip {dc} emulator {de} before {fmt(c)}'))
        if c[1] == 'F' and c[3] is not None and e[3] is not None and c[3] != e[3]:
            unknown = (unknown + [(c[3], e[3])])[-8:]
        # a write that only moves such a byte (strings, exchanges) is no difference
        if c[1] == 'W' and e[3] is not None and c[3] != e[3] and (c[3], e[3]) not in unknown:
            ok = False
            sites.append((i, j, f'write data chip {fmt(c)} emulator {fmt(e)}'))
        agree += ok
        prev = (i, j)
        i, j = i + 1, j + 1
    return agree, sites, i0, i


def fmt(r):
    return f'{r[0]}{r[1]}:{"--" if r[2] is None else f"{r[2]:02X}"}' + ('' if r[3] is None else f'={r[3]:02X}')


def run_emu(img, phase, out, extra=()):
    import remon as R
    reqs = [R.q_write(0xc000 + a, img[a:a + 64]) for a in range(0, len(img), 64)] + [R.q_call(0xc000)]
    R.Emulator(extra=['--bus-trace', out, '--trace', out + '.tr', '--clk-phase', str(phase), *extra]).xfer(reqs)


def insn_times(path, t0):
    """[(state relative to the marker, pc, text)] of the emulator's instruction trace"""
    out = []
    for l in open(path):
        out.append((int(l.rsplit('ST=', 1)[1]) - t0, int(l[11:15], 16), ' '.join(l[16:44].split())))
    return out


def insn_class(text):
    """mnemonic and operand shapes, for the summary (numbers replaced)"""
    t = re.sub(r'\$?!?[0-9][0-9A-F]*H\b', 'n', text)
    return re.sub(r'#n|#[0-9A-F]+H?', '#', t)


def emu_raw(path, t0):
    """every emulator bus cycle, held states included: [(state relative to the marker, kind, text)]"""
    out = []
    for l in open(path):
        f = l.split()
        out.append((int(f[0]) - t0, f[1], f'{f[1]}{f[2] if f[1] in "IX" else ""} {f[3]}={f[4]} len {f[5]}'))
    return out


def chip_raw(path):
    """every line of the capture (ALE pulses that are no cycles included): [(time in states, text)]"""
    out = []
    for l in open(path):
        m = re.match(r'\s*(-?[\d.]+)\s+(?:[\d.]+\s+)?(.*)', l)
        if m:
            out.append((float(m.group(1)), ' '.join(m.group(2).split())))
    return out


def compare(job):
    """one capture against the emulator; job = (set, first test, test name, image hex, phases, extra emulator options).
    Returns (set, start, name, error or None, agree, cycles, sites as [(emulator time, previous, current, what)], phase)"""
    s, start, name, img, phases, extra = job
    import bisect
    base, tdir = set_paths(s)
    chip = chip_cycles(f'{tdir}/test_{start}.txt')
    if not chip:
        return s, start, name, 'no capture with a marker', 0, 0, [], None
    best = None
    with tempfile.TemporaryDirectory() as d:
        for ph in phases:
            try:
                run_emu(bytes.fromhex(img), ph, d + '/bus.txt', extra)
            except Exception as e:                    # noqa: BLE001
                best = best or (-1, None, ([], [], []), None, str(e), 0)
                continue
            emu = emu_cycles(d + '/bus.txt', chip[2])
            if emu is None:
                best = best or (-1, None, ([], [], []), None, 'no marker write in the emulator trace', 0)
                continue
            el, ei, t0 = emu
            ins = insn_times(d + '/bus.txt.tr', t0)
            # the window: from the call of the batch (first instruction at C000H) to the end of the capture
            lo = next((t for t, pc, _ in ins if pc == 0xc000), el[ei][0]) + 8
            # ... or to the return into the monitor (its serial wait loops depend on the UART timing)
            hi = next((t for t, pc, _ in ins if t > 0 and not 0xc000 <= pc < 0xd000 and not pc < 0x2000 and not 0xfe00 <= pc), 10 ** 9) - 8
            cw = [c for c in chip[0] if lo <= c[0] <= hi]
            ew = [e for e in el if lo - 40 <= e[0] <= min(hi, cw[-1][0]) + 40]
            cw = cw[:len(cw) - 4]        # the last cycles lie at the edge of the two windows
            agree, sites, first, walked = align(cw, ew)
            if len(cw) - walked <= 6:    # the emulator's window ended a few cycles before the chip's
                cw = cw[:walked]
            ncmp = len(cw) - first       # chip cycles compared
            if best is None or best[4] or (len(sites), ncmp - agree) < (len(best[1]), best[5] - best[0]):
                best = (agree, sites, (cw, ew, ins), ph, None, ncmp)
            if not sites:
                break
    agree, sites, ctx, ph, err, ncmp = best
    if err:
        return s, start, name, 'emulator: ' + err, 0, 0, [], None
    cw, ew, ins = ctx
    times = [t for t, _, _ in ins]
    out = []
    for ci, ej, what in sites:
        if ej is None:
            ej = next((j for j, e in enumerate(ew) if ci is not None and e[0] >= cw[ci][0]), len(ew) - 1)
        k = bisect.bisect_right(times, ew[ej][0]) - 1
        out.append((ew[ej][0], ins[k - 1][2] if k >= 1 else '?', ins[k][2] if k >= 0 else '?', what))
    return s, start, name, None, agree, ncmp, out, ph


def show(s, start, lo, hi, phase, extra):
    """side by side between the states lo and hi (relative to the marker write): the emulator's instructions (the state
    each one ends in), its bus cycles (held states included) and the chip's capture lines"""
    base, tdir = set_paths(s)
    batches = json.load(open(base + '_b.json'))['batches']
    img = next(img for st, nt, img in batches if st == start)
    chip = chip_raw(f'{tdir}/test_{start}.txt')
    with tempfile.TemporaryDirectory() as d:
        run_emu(bytes.fromhex(img), phase, d + '/bus.txt', extra)
        el, ei, t0 = emu_cycles(d + '/bus.txt')
        ins = insn_times(d + '/bus.txt.tr', t0)
        er = emu_raw(d + '/bus.txt', t0)
    rows = {}
    for t, pc, text in ins:
        if lo <= t <= hi:
            rows.setdefault(t, [[], [], []])[0].append(f'{pc:04X} {text}')
    for t, k, text in er:
        if lo <= t <= hi:
            rows.setdefault(t, [[], [], []])[1].append(text)
    for t, text in chip:
        if lo <= t <= hi:
            rows.setdefault(round(t), [[], [], []])[2].append(f'{t:9.2f} {text}')
    print(f'{"state":>7s}  {"emulator: instruction ends":34s} {"emulator: bus cycle":26s} chip')
    for t in sorted(rows):
        a, b, c = rows[t]
        for n in range(max(len(a), len(b), len(c))):
            print(f'{t if n == 0 else "":>7}  {a[n] if n < len(a) else "":34s} {b[n] if n < len(b) else "":26s} {c[n] if n < len(c) else ""}')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('sets', nargs='*')
    ap.add_argument('-v', action='store_true', help='list every difference with the instructions there')
    ap.add_argument('--top', type=int, default=40)
    ap.add_argument('--first', type=int, default=0)
    ap.add_argument('--count', type=int, default=10 ** 6)
    ap.add_argument('--phase', type=int, help='clock phase of the counter / timer units, 0-5 (default: all are tried)')
    ap.add_argument('--jobs', type=int, default=os.cpu_count() or 1, help='captures compared in parallel')
    ap.add_argument('--phase-cache', metavar='FILE', help='JSON file with the clock phase of every capture that agreed in every '
                    'cycle: read to try that phase only, written after the run (a capture that differs is dropped from it '
                    'and searched over all phases next time). For repeated runs while rules are changed')
    ap.add_argument('--expect', metavar='FILE', help='the list of the traces known to differ (set, test, agreeing cycles, '
                    'compared cycles, sites): the run passes when exactly these differ, each with these numbers; '
                    'FILE,FILE...: the lists together')
    ap.add_argument('--write-expect', metavar='FILE', help='write that list from this run (after a change of the emulator '
                    'that was looked at trace by trace)')
    ap.add_argument('--show', nargs=4, metavar=('SET', 'N', 'LO', 'HI'),
                    help='side-by-side view of capture N of SET between the states LO and HI (relative to the marker)')
    a = ap.parse_args()
    os.chdir(WORK)
    import collections
    extra = []
    if a.show:
        show(a.show[0], int(a.show[1]), int(a.show[2]), int(a.show[3]), a.phase or 0, extra)
        return
    jobs = []
    cache = {}
    if a.phase_cache and os.path.exists(a.phase_cache):
        cache = json.load(open(a.phase_cache))
    for s in a.sets:
        base, tdir = set_paths(s)
        tests = json.load(open(base + '.json'))['tests']
        batches = json.load(open(base + '_b.json'))['batches']
        for start, nt, img in batches:
            if a.first <= start < a.first + a.count and os.path.exists(f'{tdir}/test_{start}.txt'):
                ph = [a.phase] if a.phase is not None else [cache[f'{s}/{start}']] if f'{s}/{start}' in cache else PHASES
                jobs.append((s, start, tests[start]['mn'], img, ph, extra))
    total = full = cyc_ok = cyc_all = 0
    differ, failed = {}, []             # (set, test) -> (agree, cycles, sites, name); traces that did not run
    summary = collections.Counter()
    example = {}
    if a.jobs > 1 and len(jobs) > 1:
        import multiprocessing
        with multiprocessing.Pool(a.jobs) as pool:
            results = pool.map(compare, jobs, chunksize=1)
    else:
        results = [compare(j) for j in jobs]
    for s, start, name, err, agree, ncyc, sites, ph in results:
        if a.phase_cache and ph is not None and not err:
            if not sites:
                cache[f'{s}/{start}'] = ph           # only a phase with which the capture agrees is kept
            else:
                cache.pop(f'{s}/{start}', None)
        if err:
            print(f'{s} {start:3d} {name:32s} {err}')
            total += not err.startswith('no capture')
            if not err.startswith('no capture'):
                failed.append(f'{s} {start}')
            continue
        total += 1
        full += not sites
        cyc_ok += agree
        cyc_all += ncyc
        if sites:
            differ[(s, start)] = (agree, ncyc, len(sites), name)
        print(f'{s} {start:3d} {name:32s} {agree:5d} / {ncyc:5d} cycles agree, {len(sites):3d} sites' + (f'  (clock phase {ph})' if a.phase is None else ''))
        for t, prv, cur, what in sites:
            key = insn_class(prv) + '  ;  ' + insn_class(cur)
            summary[key] += 1
            example.setdefault(key, f'{s} {start} at {t}: {what}')
            if a.v:
                print(f'      {t:6d}  {prv:26s}; {cur:26s} {what}')
    if a.phase_cache:
        json.dump(cache, open(a.phase_cache, 'w'))
    print(f'{full} / {total} traces agree in every cycle; {cyc_ok} / {cyc_all} bus cycles agree')
    if summary:
        print('disagreements by the emulator instructions running there (previous ; current):')
        for key, n in summary.most_common(a.top):
            print(f'  {n:4d}  {key:60s} e.g. {example[key]}')
    if a.write_expect:
        with open(a.write_expect, 'w') as f:
            f.write('# cmp_bus.py --expect: the traces known to differ from the chip (docs/checks.md, check-cycle-bus)\n'
                    '# set test agreeing-cycles compared-cycles sites  ; the test\n')
            for (s, start), (agree, ncyc, ns, name) in differ.items():
                f.write(f'{s} {start} {agree} {ncyc} {ns}  ; {name}\n')
        print(f'cmp_bus: {len(differ)} differing traces written to {a.write_expect}')
    # the verdict (docs/checks.md: a runner that finds a difference exits non-zero; a comparison over nothing fails)
    if not total:
        print('cmp_bus: FAIL: no capture compared')
        return 1
    if a.expect:
        # every set of the list has to be in the run: a list checked against a part of the captures says nothing
        known = {}
        for l in (x for fn in a.expect.split(',') for x in open(fn)):
            f = l.split(';')[0].split()
            if f and not f[0].startswith('#'):
                known[(f[0], int(f[1]))] = tuple(int(x) for x in f[2:5])
        bad = [f'{t}: did not run' for t in failed]
        for k in sorted(set(known) | set(differ)):
            if k[0] not in a.sets or not a.first <= k[1] < a.first + a.count:
                bad.append(f'{k[0]} {k[1]}: in the list, not in this run')
            elif k not in known:
                bad.append(f'{k[0]} {k[1]}: differs, not in the list ({differ[k][0]} / {differ[k][1]} cycles, {differ[k][2]} sites)')
            elif k not in differ:
                bad.append(f'{k[0]} {k[1]}: in the list, agrees now (take it out of the list)')
            elif differ[k][:3] != known[k]:
                bad.append(f'{k[0]} {k[1]}: differs in another way: {differ[k][0]} / {differ[k][1]} cycles, {differ[k][2]} sites; '
                           f'the list has {known[k][0]} / {known[k][1]}, {known[k][2]}')
        for b in bad:
            print('cmp_bus: ' + b)
        if bad:
            print(f'cmp_bus: FAIL: {len(bad)} traces are not as the list of known differences says')
            return 1
        print(f'cmp_bus: PASS: {full} of {total} traces agree; the other {len(known)} differ as listed')
        return 0
    if full != total:
        print(f'cmp_bus: FAIL: {total - full} of {total} traces differ (or did not run)')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
