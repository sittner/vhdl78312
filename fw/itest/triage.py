#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Triage of two instruction-test runs of the same packed batches (fw/itest/README.md, "FPGA against the chip").

The test identity comes from the batch images themselves (not from a tests.json, which may have been regenerated
since the pack): harness, pattern table, 34-byte records, snippets, in the layout of fw/itest/itest.py asm_batch and
harness.inc.

  triage.py decode  BATCHES [-o tests.json]       per test: the instruction bytes and their disassembly, registers,
                                                  PSW, SP, the saddr / RAM / CR00-CR01 start values, the fixups
  triage.py show    BATCHES I [I ...] [--res NAME=FILE ...]   one test's set-up and the result blocks of the given runs
  triage.py compare BATCHES A B [--res NAME=FILE ...] [--keep-sfr]
                                                  the tests whose result blocks differ between run A and run B (the
                                                  CR00 / CR01 field is ignored unless --keep-sfr), each with its class
                                                  (below) and, for every --res run, whether it equals A or B
  triage.py sim     BATCHES -o res_sim.json [--first I --count N] [--quick] [--work DIR]
                                                  the batches on the chip as built (GHDL, fw/itest/tb_itest.vhd);
                                                  --quick: only the batches with a test of QUICK's mnemonics (the
                                                  classes the manual cannot judge: bank switches, PSW slots, stack
                                                  forms; 14 batches, check-hdl-cpu-quick)
  triage.py gate    BATCHES RUN [REF] [--exceptions FILE] [--quick]   the run against the chip's results (REF,
                                                  default build/itest/res_dev.json of the main checkout): exactly the
                                                  batches' tests (3 710; --quick: exactly the quick form's subset, the
                                                  batches `sim --quick` runs) in the run and the reference, a missing or
                                                  an extra test fails; every block equal, CR00 / CR01 included, but the
                                                  tests of the exception list (fw/itest/exceptions.txt: test, class, the
                                                  core's exact differing bytes FIELDbyte:CORE/CHIP, the reason), each of
                                                  which must differ in exactly its pinned bytes (an extra byte, another
                                                  value, or equal to the chip fails); "itest gate: PASS" or FAIL, exit 1
                                                  on a failure
  triage.py gate-selftest BATCHES [REF]           the gate's own planted faults on the reference itself: the pinned
                                                  results (must pass), an undocumented difference, one more changed byte
                                                  in a listed test, another value at a pinned byte, a listed test equal,
                                                  a one-result run judged against three, the quick form with a test
                                                  missing or one too many (each must fail)
  triage.py emu     BATCHES -o res.json [--cr-ff] [--first I --count N]
                                                  the batches on the system emulator through the monitor (a calculator);
                                                  --cr-ff: the harness loads CR00 / CR01 with FFH instead of the RAM
                                                  pattern's first four bytes (what a design without the timer unit reads)

Classes (by the instruction's operands, from the disassembly; the first that applies):
  cr       an operand at FF08H - FF0BH (CR00 / CR01): the timer unit is not in the design (reads FFH, writes lost)
  psw01    a read of FFFEH / FFFFH through the 01 prefix by a form with a register destination: the core returns the PSW, the chip does not (cpu.md 7,
           open-questions.md 6)
  undef09  09 80H - 09 97H: a four-byte no-operation in the core (core_rows.txt C1, open-questions.md 9)
  other    everything else
Paths: ITEST_DUMP (dec78k3dump), ITEST_REMON (the monitor image) default to this checkout's build/; SYS_EMU the system
emulator (model/tools/cpuroot.py); GHDL
(ghdl-gcc is several times faster than mcode); ITEST_RTL: another copy of hdl/upd78312/rtl (a trial fix)."""
import argparse
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK, irom  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'fw', 'remon'))
import itest  # noqa: E402

DUMP = os.environ.get('ITEST_DUMP', os.path.join(WORK, 'build', 'hdl', 'dec78k3dump'))
REMON = os.environ.get('ITEST_REMON', os.path.join(WORK, 'build', 'remon', 'remon.bin'))
GHDL = os.environ.get('GHDL', 'ghdl')
HARNESS_LEN = 0xb2          # harness.inc assembled (C000H - C0B1H); the pattern table follows, then the records
REC = 34
CR_LO, CR_HI = 0xff08, 0xff0b


# ---- the images -------------------------------------------------------------------------------------------------------
def decode(path):
    """the tests of a packed batch file, in order: dicts (see the module text)"""
    batches = json.load(open(path))['batches']
    harness = pat = None
    tests = []
    for start, n, hx in batches:
        img = bytes.fromhex(hx)
        h, p = img[:HARNESS_LEN], img[HARNESS_LEN:HARNESS_LEN + itest.PAT_LEN]
        k = h.find(bytes([0x3a, 0x2a]))                     # MOV NLEFT,#NTESTS: the one byte that differs
        if k < 0 or h[k + 2] != n:
            sys.exit(f'batch {start}: no MOV NLEFT,#{n} in the harness')
        h = h[:k + 2] + h[k + 3:]
        if harness is None:
            harness, pat = h, p
        if (h, p) != (harness, pat):
            sys.exit(f'batch {start}: harness or pattern table differs from the first batch')
        recs = HARNESS_LEN + itest.PAT_LEN
        pat_a = itest.RAM_CODE + HARNESS_LEN

        def w(r, k):
            return r[k] | r[k + 1] << 8
        rr = [img[recs + REC * i:recs + REC * (i + 1)] for i in range(n)]
        snip = [w(r, 24) for r in rr] + [itest.RAM_CODE + len(img)]
        if snip[0] != itest.RAM_CODE + recs + REC * n:
            sys.exit(f'batch {start}: the first snippet is not behind the records')
        done = None
        for i, r in enumerate(rr):
            code = img[snip[i] - itest.RAM_CODE:snip[i + 1] - itest.RAM_CODE]
            tail = code[-6:]
            if tail[:4] != bytes([0x3a, 0x4f, 0x55, 0x2c]) or (done is not None and w(tail, 4) != done):
                sys.exit(f'test {start + i}: the snippet does not end in MOV 0FE4FH,#55H ; BR !done')
            done = w(tail, 4)
            p1, p2 = w(r, 20) - pat_a, w(r, 22) - pat_a
            ram = p[p2:p2 + 64]
            fix = [(w(r, 26 + 4 * k), w(r, 28 + 4 * k)) for k in range(2)]
            tests.append({'index': start + i, 'batch': start, 'bytes': code[:-6].hex(), 'addr': snip[i],
                          'target': snip[i + 1] - 3, 'regs': r[:16].hex(), 'psw': w(r, 16), 'sp': w(r, 18),
                          'p1': p1, 'p2': p2, 'saddr': p[p1:p1 + 32].hex(), 'ram': ram.hex(), 'cr': ram[:4].hex(),
                          'fix': [f for f in fix if f[0]]})
    # the instruction(s) of each snippet up to the marker: a test packed with an older decoder can hold two (the
    # first one's length was wrong then: 08 80 - 08 97 were taken for BF / BT, fw/itest/README.md finding 2)
    for t in tests:
        t['ins'] = []
    todo = [(t, 0) for t in tests]
    while todo:
        dis = disasm([bytes.fromhex(t['bytes'])[o:] + bytes([0x3a, 0x4f, 0x55, 0, 0, 0]) for t, o in todo])
        nxt = []
        for (t, o), (ln, mn, ops) in zip(todo, dis):
            t['ins'].append((o, ln, mn, ops))
            if o + ln < len(t['bytes']) // 2:
                nxt.append((t, o + ln))
        todo = nxt
    for t in tests:
        o, ln, t['mn'], t['ops'] = t['ins'][0]
        t['split'] = len(t['ins']) > 1 or ln != len(t['bytes']) // 2       # not one instruction ending at the marker
    return tests


def disasm(seqs):
    out = subprocess.run([DUMP, '--stdin'], input=''.join(' '.join('%02X' % b for b in s) + '\n' for s in seqs),
                         capture_output=True, text=True, check=True).stdout.splitlines()
    return [(int(f[0]), f[1], f[2:]) for f in (x.split() for x in out)]


def addrs(t):
    """the memory addresses of the instruction's MEM / BIT operands (word operands: both bytes)"""
    out = []
    for _, _, mn, ops in t['ins']:
        for o in ops:
            k, _, v = o.partition(':')
            if k in ('MEM', 'BIT') and not v.startswith('R'):
                try:
                    a = int(v.lstrip('/')[:4], 16)
                except ValueError:
                    continue
                out += [a, a + 1] if mn.endswith('W') and k == 'MEM' else [a]
    return out


def klass(t):
    b = bytes.fromhex(t['bytes'])
    a = addrs(t)
    if any(CR_LO <= x <= CR_HI for x in a):
        return 'cr'
    if b[0] == 0x01 and t['ops'][0].startswith('R') and any(x in (0xfffe, 0xffff) for x in a):
        return 'psw01'
    if b[0] == 0x09 and 0x80 <= b[1] <= 0x97:
        return 'undef09'
    return 'other'


def text(t):
    return f'{t["bytes"].upper():12s} ' + ' ; '.join(f'{mn} {",".join(ops)}' for _, _, mn, ops in t['ins'])


# ---- result blocks ----------------------------------------------------------------------------------------------------
def results(path):
    j = json.load(open(path))
    idx = j.get('index') or [j['first'] + i for i in range(len(j['results']))]     # (index: a run of chosen batches)
    return {k: bytes.fromhex(r) for k, r in zip(idx, j['results'])}


def diff(x, y, keep_sfr=False):
    out = []
    for n, o, ln in itest.FIELDS:
        if n == 'sfr' and not keep_sfr:
            continue
        for k in range(ln):
            if x[o + k] != y[o + k]:
                out.append((n, k, x[o + k], y[o + k]))
    return out


def fmt_diff(d):
    return ' '.join(f'{n}{k}:{a:02x}/{b:02x}' for n, k, a, b in d)


def block(r):
    return ' '.join(f'{n}={r[o:o + ln].hex()}' for n, o, ln in itest.FIELDS)


# ---- the gate (the chip's stored function tests as a gate of the core) ------------------------------------------------
def chip_path(p):
    """'chip:NAME' = the chip's function-test data NAME: the packed tests as they ran on the chip and the chip's
    results, stored in results/chip_2026-11-14 (so that a make recipe names them the same in every checkout)"""
    if not p.startswith('chip:'):
        return p
    return os.path.join(HERE, 'results', 'chip_2026-11-14', p[5:])


REF = os.environ.get('ITEST_REF', 'chip:res_dev.json')
EXC = os.path.join(HERE, 'exceptions.txt')


def exceptions(path):
    """{test: (class, {(field, byte, core, chip), ...}, reason)} from the list (one line per test: INDEX CLASS DIFFS
    REASON; DIFFS a comma list of FIELDbyte:CORE/CHIP, e.g. regs1:48/35 = the byte 1 of the field regs is 48H in the
    core and 35H on the chip, every other byte of the block equal; '#' comments). The list pins the core's exact
    result: a field name alone (an older form of the list) is refused"""
    out = {}
    lens = {n: ln for n, _, ln in itest.FIELDS}
    for ln in open(path):
        ln = ln.split('#', 1)[0].strip() if not ln.lstrip().startswith('#') else ''
        if not ln:
            continue
        i, c, f, why = ln.split(None, 3)
        pins = set()
        for p in f.split(','):
            try:
                fld = next(n for n in lens if p.startswith(n) and p[len(n):len(n) + 1].isdigit())
                k, vals = p[len(fld):].split(':')
                a, b = vals.split('/')
                pins.add((fld, int(k), int(a, 16), int(b, 16)))
                if not 0 <= int(k) < lens[fld]:
                    raise ValueError
            except (StopIteration, ValueError):
                sys.exit(f'{path}: a bad difference "{p}" (FIELDbyte:CORE/CHIP, e.g. regs1:48/35; a field name alone '
                         f'is an older form of the list): {ln}')
        if not why.strip():
            sys.exit(f'{path}: a reason is required: {ln}')
        out[int(i)] = (c, pins, why.strip())
    return out


def fmt_pins(p):
    return ','.join(f'{n}{k}:{a:02x}/{b:02x}' for n, k, a, b in sorted(p))


def quick_set(tests):
    """the quick form's tests: every test of the batches that hold a test of QUICK's mnemonics (what `sim --quick`
    runs)"""
    qb = {t['batch'] for t in tests if t['mn'] in QUICK}
    return {t['index'] for t in tests if t['batch'] in qb}


def gate_judge(tests, run, ref, exc, want):
    """(failures, equal, excepted) over the test set `want` (the batches' 3 710, or the quick form's subset): a test of
    `want` missing from the run or the reference, a test in the run outside `want`, an unlisted difference, a listed test
    whose difference is not exactly its pinned one (an extra byte, another value) or that equals the chip: each fails"""
    fails, eq, ex = [], 0, 0
    for i in sorted(want - set(run)):
        fails.append(f'{i:5d} missing from the run (an incomplete run)')
    for i in sorted(set(run) - want):
        fails.append(f'{i:5d} in the run but not in the set the gate judges')
    for i in sorted(want - set(ref)):
        fails.append(f'{i:5d} missing from the chip\'s results')
    for i in sorted(want & set(run) & set(ref)):
        d = diff(run[i], ref[i], keep_sfr=True)
        if i in exc:
            c, pins, why = exc[i]
            if not d:
                fails.append(f'{i:5d} listed ({c}: {why}) but equal: the list is not exact')
            elif set(d) == pins:
                ex += 1
            else:
                fails.append(f'{i:5d} listed ({c}) but not its pinned result: got {fmt_pins(d)}, pinned {fmt_pins(pins)}')
        elif d:
            fails.append(f'{i:5d} {klass(tests[i]):8s} {text(tests[i]):40s} {fmt_diff(d)}')
        else:
            eq += 1
    return fails, eq, ex


def gate(batches, run_f, ref_f, exc_f, quick=False):
    tests = decode(batches)
    run, ref, exc = results(run_f), results(ref_f), exceptions(exc_f)
    want = quick_set(tests) if quick else {t['index'] for t in tests}
    form = (f'the quick form: {len({t["batch"] for t in tests if t["index"] in want})} batches, {len(want)} tests'
            if quick else f'the full set: {len(want)} tests')
    fails, eq, ex = gate_judge(tests, run, ref, exc, want)
    for f in fails:
        print(f'  FAIL {f}')
    print(f'itest gate: {eq} equal, {ex} on the exception list ({os.path.relpath(exc_f, ROOT)}), {len(fails)} failing, '
          f'of {len(want)} tests ({form}; run {run_f} with {len(run)}, the chip {ref_f}; CR00 / CR01 compared)')
    ok = not fails and want and eq + ex == len(want)
    print('itest gate: PASS' if ok else 'itest gate: FAIL')
    return 0 if ok else 1


def gate_selftest(batches, ref_f, exc_f):
    """the gate's planted faults on the reference itself (no simulation): the run = the chip's results with every listed
    test set to its pinned core bytes"""
    tests = decode(batches)
    ref, exc = results(ref_f), exceptions(exc_f)
    every = {t['index'] for t in tests}
    off = {n: o for n, o, _ in itest.FIELDS}
    free = next(i for i in sorted(ref) if i not in exc)
    lst = next(i for i in sorted(ref) if i in exc)
    base = dict(ref)
    for i, (c, pins, _) in exc.items():
        b = bytearray(ref[i])
        for n, k, a, chip in pins:
            if b[off[n] + k] != chip:
                print(f'itest gate selftest: test {i}: the chip\'s byte {n}{k} is {b[off[n] + k]:02x}, the list says '
                      f'{chip:02x}: WRONG')
                return 1
            b[off[n] + k] = a
        base[i] = bytes(b)

    def flip(r, i, pos):
        r = dict(r)
        b = bytearray(r[i])
        b[pos] ^= 0x01
        r[i] = bytes(b)
        return r
    n0, k0, _, _ = sorted(exc[lst][1])[0]
    flen = {n: ln for n, _, ln in itest.FIELDS}[n0]
    pinned = {off[n] + k for n, k, *_ in exc[lst][1]}
    other = next(off[n0] + (k0 + j) % flen for j in range(1, flen) if off[n0] + (k0 + j) % flen not in pinned)
    three = set(sorted(every)[:3])
    q = quick_set(tests)
    cases = [('the core\'s pinned results, all else equal (the full set)', base, every, True),
             (f'an undocumented difference (test {free}, regs byte 0)', flip(base, free, off['regs']), every, False),
             (f'a listed test (test {lst}) with one more changed byte in the same field ({n0}{other - off[n0]})',
              flip(base, lst, other),
              every, False),
             (f'a listed test (test {lst}) with another value at its pinned byte ({n0}{k0})',
              flip(base, lst, off[n0] + k0), every, False),
             (f'a listed test (test {lst}) equal to the chip', {**base, lst: ref[lst]}, every, False),
             ('a run of one result judged against three', {min(three): base[min(three)]}, three, False),
             (f'the quick form: one of its {len(q)} tests missing', {i: base[i] for i in sorted(q)[1:]}, q, False),
             ('the quick form: one test more than its batches', {i: base[i] for i in q | {free if free not in q else
                                                                                       min(every - q)}}, q, False),
             ('the quick form complete', {i: base[i] for i in q}, q, True)]
    ok = True
    for what, run, want_set, want in cases:
        fails, eq, ex = gate_judge(tests, run, ref, exc, want_set)
        got = not fails and eq + ex == len(want_set)
        ok &= got == want
        print(f'itest gate selftest: {what}: {"pass" if got else "fail"} (want {"pass" if want else "fail"}): '
              f'{"ok" if got == want else "WRONG"}')
    print('itest gate selftest: ' + ('PASS' if ok else 'FAIL'))
    return 0 if ok else 1


# the quick form's mnemonics: the bank, the PSW as a list slot or popped, the stack forms
QUICK = {'POPU', 'PUSHU', 'POP', 'PUSH', 'RETI', 'RETCS', 'BRKCS', 'SEL', 'SWRS'}


# ---- runs ---------------------------------------------------------------------------------------------------------------
def select(batches, first, count):
    return [b for b in batches if first <= b[0] < first + count]


def cr_ff(img):
    """the batch with the harness's CR00 / CR01 load taken from four FFH bytes behind the image"""
    old = bytes([0x67, 0x00, 0xd1, 0x65, 0x08, 0xff, 0xba, 0x04])       # MOVW HL,#RAREA ; MOVW DE,#0FF08H ; MOV C,#4
    k = img.find(old)
    if k < 0 or img.find(old, k + 1) >= 0:
        sys.exit('the CR00 / CR01 load is not where harness.inc has it')
    a = itest.RAM_CODE + len(img)
    if a + 4 > 0xcf00:
        sys.exit('no room for the FFH bytes below CF00H')
    return img[:k] + bytes([0x67, a & 255, a >> 8]) + img[k + 3:] + b'\xff' * 4


def emu(batches, out, ff):
    import remon as R
    bs = [(s, n, cr_ff(img) if ff else img) for s, n, img in batches]
    itest.run_batches(bs, lambda: R.Emulator(image=REMON), log=lambda m: print(m, flush=True),
                      save=lambda res: json.dump({'first': bs[0][0], 'results': res}, open(out, 'w')))


# the monitor image's patch for the simulation (fw/remon/remon.asm v3, build/remon/remon.lst): its init runs as on the
# test board, then CALL !C000H instead of CALL !lcdcold (215BH), and MOV !E000H,A (the test bench's stop) instead of the
# command loop (215EH), then BR $
PATCH = {0x215b: bytes([0x28, 0x10, 0x24]), 0x215e: bytes([0x2c, 0x4d, 0x22])}
PATCHED = {0x215b: bytes([0x28, 0x00, 0xc0]), 0x215e: bytes([0x09, 0xf1, 0x00, 0xe0, 0x14, 0xfe])}


def sim_build(work):
    """the core (its tables: the committed rtl/upd78312_tab_pkg.vhd), the mask ROM and tb_itest compiled into work
    (GHDL mcode, as tools/build_periph.sh)"""
    c3 = os.path.join(work, 'c3')
    os.makedirs(c3, exist_ok=True)
    t = os.path.join(ROOT, 'hdl', 'upd78312', 'tools')
    subprocess.run([sys.executable, os.path.join(t, 'gen_maskrom.py'),
                    irom(),
                    os.path.join(c3, 'upd78312_maskrom_pkg.vhd')], check=True, capture_output=True)
    d = os.environ.get('ITEST_RTL', os.path.join(ROOT, 'hdl', 'upd78312', 'rtl'))     # another RTL directory: a trial
    src = [os.path.join(d, 'upd78312_tab_pkg.vhd'), os.path.join(c3, 'upd78312_maskrom_pkg.vhd')] + \
        [os.path.join(d, f'upd78312_{x}.vhd') for x in ('dp', 'seq', 'biu', 'ic', 'sys', 'core', 'periph_pkg',
                                                         'serial', 'ports', 'mcu', 'extint', 'tbase', 'timer',
                                                         'count', 'adc', 'chip')] + [os.path.join(HERE, 'tb_itest.vhd')]
    for f in ('work-obj08.cf',):
        if os.path.exists(os.path.join(work, f)):
            os.remove(os.path.join(work, f))
    subprocess.run([GHDL, '-a', '--std=08', '-frelaxed'] + src, cwd=work, check=True, capture_output=True)
    subprocess.run([GHDL, '-e', '--std=08', '-frelaxed', 'tb_itest'], cwd=work, check=True, capture_output=True)


def sim(batches, out, work):
    sim_build(work)
    mon = bytearray(open(REMON, 'rb').read())
    for a, b in PATCH.items():
        if mon[a:a + len(b)] != b:
            sys.exit(f'{REMON}: not the monitor v3 this patch is for (at {a:04X})')
    for a, b in PATCHED.items():
        mon[a:a + len(b)] = b
    res, idx = [], []
    for s, n, img in batches:
        m = bytearray(mon[:itest.RAM_CODE]) + bytes(0x10000 - itest.RAM_CODE)
        m[itest.RAM_CODE:itest.RAM_CODE + len(img)] = img
        hexf, dumpf = os.path.join(work, 'img.hex'), os.path.join(work, 'ram.hex')
        open(hexf, 'w').write(''.join('%02X\n' % b for b in m))
        if os.path.exists(dumpf):
            os.remove(dumpf)
        subprocess.run([GHDL, '-r', '--std=08', '-frelaxed', 'tb_itest', f'-gIMG={hexf}', f'-gDUMP={dumpf}'],
                       cwd=work, check=True, capture_output=True)
        lines = open(dumpf).read().split('\n')
        if lines[0x2000].split()[-1] == 'nst':
            sys.exit(f'batch {s}: the run did not reach its end')
        ram = bytes(int(x, 16) for x in lines[:0x2000])
        o = itest.RAM_RESULTS - itest.RAM_CODE
        res += [ram[o + i * itest.RES_SIZE:o + (i + 1) * itest.RES_SIZE].hex() for i in range(n)]
        idx += list(range(s, s + n))
        json.dump({'first': batches[0][0], 'index': idx, 'results': res}, open(out, 'w'))
        print(f'{s + n} tests ({lines[0x2000]})', flush=True)


# ---- main ---------------------------------------------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=('decode', 'show', 'compare', 'sim', 'emu', 'gate', 'gate-selftest'))
    ap.add_argument('--exceptions', default=EXC)
    ap.add_argument('args', nargs='*')
    ap.add_argument('-o')
    ap.add_argument('--res', action='append', default=[])
    ap.add_argument('--keep-sfr', action='store_true')
    ap.add_argument('--cr-ff', action='store_true')
    ap.add_argument('--first', type=int, default=0)
    ap.add_argument('--count', type=int, default=1000000)
    ap.add_argument('--quick', action='store_true')
    ap.add_argument('--work', default=os.path.join(WORK, 'build', 'itest', 'sim'))
    a = ap.parse_args()
    a.args = [chip_path(x) for x in a.args]
    if a.cmd == 'gate':
        return gate(a.args[0], a.args[1], a.args[2] if len(a.args) > 2 else chip_path(REF), a.exceptions, a.quick)
    if a.cmd == 'gate-selftest':
        return gate_selftest(a.args[0], a.args[1] if len(a.args) > 1 else chip_path(REF), a.exceptions)
    tests = decode(a.args[0])
    if a.cmd == 'decode':
        for t in tests:
            t['class'] = klass(t)
        if a.o:
            json.dump(tests, open(a.o, 'w'), indent=0)
        else:
            for t in tests:
                print(f'{t["index"]:5d} {text(t)}  [{t["class"]}]')
        return
    if a.cmd in ('sim', 'emu'):
        bs = [(s, n, bytes.fromhex(img)) for s, n, img in json.load(open(a.args[0]))['batches']]
        bs = select(bs, a.first, a.count)
        if a.quick:
            qb = {t['batch'] for t in decode(a.args[0]) if t['mn'] in QUICK}
            bs = [b for b in bs if b[0] in qb]
        if a.cmd == 'sim':
            os.makedirs(a.work, exist_ok=True)
            sim(bs, a.o, a.work)
        else:
            emu(bs, a.o, a.cr_ff)
        return
    runs = [tuple(x.split('=', 1)) for x in a.res]
    runs = [(n, results(f)) for n, f in runs]
    if a.cmd == 'show':
        for i in map(int, a.args[1:]):
            t = tests[i]
            print(f'test {i} (batch {t["batch"]}, at {t["addr"]:04X}, target {t["target"]:04X}): {text(t)}  [{klass(t)}]')
            print(f'  regs {t["regs"]}  psw {t["psw"]:04X}  sp {t["sp"]:04X}  fix ' +
                  ' '.join(f'{x:04X}={y:04X}' for x, y in t['fix']))
            print(f'  saddr {t["saddr"]}\n  ram   {t["ram"]}')
            for n, r in runs:
                if i in r:
                    print(f'  {n:6s} {block(r[i])}')
        return
    ra, rb = results(a.args[1]), results(a.args[2])
    count, rows = {}, []
    for i in sorted(set(ra) & set(rb)):
        d = diff(ra[i], rb[i], a.keep_sfr)
        if not d:
            continue
        t = tests[i]
        c = klass(t)
        count[c] = count.get(c, 0) + 1
        tag = []
        for n, r in runs:
            if i in r:
                tag.append(f'{n}=' + ('A' if not diff(r[i], ra[i], a.keep_sfr) else
                                      'B' if not diff(r[i], rb[i], a.keep_sfr) else '-'))
        rows.append(f'{i:5d} {c:8s} {text(t):40s} {fmt_diff(d)}' + (f'  [{" ".join(tag)}]' if tag else ''))
    print('\n'.join(rows))
    n = len(set(ra) & set(rb))
    print(f'{n - len(rows)} / {n} tests equal (A = {a.args[1]}, B = {a.args[2]}; fields: A / B'
          f'{"" if a.keep_sfr else "; CR00 / CR01 ignored"}); not compared: {len(set(ra) - set(rb))} only in A, '
          f'{len(set(rb) - set(ra))} only in B, {len(set(tests_by := {t["index"] for t in tests}) - set(ra) - set(rb))} '
          f'of the batches\' {len(tests_by)} in neither')
    for c in ('cr', 'psw01', 'undef09', 'other'):
        print(f'  {c:8s} {count.get(c, 0)}')


if __name__ == '__main__':
    sys.exit(main())
