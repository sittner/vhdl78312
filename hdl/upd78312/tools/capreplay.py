#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replays stored chip captures of the peripherals' bench on the joined chip (hdl/upd78312/README.md 2.15): the program
the bench ran (fw/periph/*.asm, assembled here with MARK and the record's defines, at C000H as the monitor loaded it,
its parameter bytes at C0F0H from the record's .json) is called from a boot stub with the monitor's settings (MM =
07H, RFM = 00H, STBC = 00H: fw/remon/remon.asm), tb_mcu logs every bus cycle (generic CAP) and the cycles behind the
marker write (W D1E0H = 15H) are compared with the record's, one by one: the kind (a fetch and a read are one kind),
the address's low byte, the data byte (not for a fetch of a byte the program does not define: the bench's memory held
whatever was there), and the time in states from the marker (the record's ALE times corrected for the scope's drift,
as hdl/upd78312/periph/check.py's drift_times does it, and rounded). The record's clock chain phase is not known: the
stub's prologue moves the program against the chain, one run per prologue until a run reproduces every record of the
image, six chain phases were tried, or four prologues in a row gave no new phase (a program whose unit cycles align it
to the chain reaches one phase only; the phase is read from the run's log at the marker); a record passes when one
run reproduces every cycle up to the program's return (the first fetch outside C000H - C0FFH). Nothing here reads
the Python models: the expectation is the record.

  capreplay.py run [SET ...] [--list]   the sets (default: the gate's, GATE): b12 (r7/b12, tmtake.asm, 4 records),
                                        b12b (r7/b12b, ODD, 2), adsync (p16_13 / p16_03, adsync.asm, 16: A28; ADCR's
                                        values free, FREE), sfrseq-gate (the sfrseq records the gate takes,
                                        SFRSEQ_GATE), sfrseq (every sfrseq record of r2 - r5), sfrseq:DIR (the sfrseq
                                        records of one directory, e.g. sfrseq:r2/P18a); --list prints every record's
                                        verdict; a record not reproduced prints its first difference and whether its
                                        cycles' kind, address and time alone agree
  capreplay.py units [SET ...]          B12 / B12b on the timer and the controller alone (tb_trep)

The last line is the verdict ("capreplay: PASS"); exit 1 on a failure."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)
W = os.path.join(WORK, 'build', 'hdl', 'periph')
REC = os.path.join(WORK, 'assets', 'captures', '2026-11-28', 'periph')
ASLD = os.path.join(ROOT, 'asm', 'asl-current')
GHDL = os.environ.get('GHDL', 'ghdl')
sys.path.insert(0, HERE)

SETS = {
    'b12': ('tmtake.asm', [], [f'r7/b12/tmtake_p0_{k}' for k in range(4)],
            'TMF0 taken on the scan phase, MD0 = 0028H: the period 246 states, 40 underflows polled by TMIC0 (B12)'),
    'b12b': ('tmtake.asm', ['ODD'], [f'r7/b12b/tmtake_p0_{k}' for k in range(2)],
             'the same with an odd delay behind every other clear (B12b: the scan phase decides)'),
    'adsync': ('adsync.asm', [], [f'p16_{m}/adsync_p{k}_0' for m in ('13', '03') for k in range(8)],
               'the A/D start behind the TM0 read, PAD 0 - 7, 8 conversions polled by ADIC, FR = 1 / 0 (A28 P16)'),
}
# per program: the record's defines from its .json (adsync.asm: PAD, the ROR count between the TM0 read and the start)
REC_DEFS = {'adsync.asm': lambda js: [f'PAD={js["pad"]}']}
# per program: the cycles whose data byte the replay cannot know (adsync.asm: ADCR's reads hold the bench's battery
# voltage on AN1, and the program's store of it, the next write): the cycle is compared in its kind, address and time
FREE = {'adsync.asm': lambda rc: (rc[1] in ('R', '-') and rc[2] == 0x6a and rc[4] == '1111') or
                                 (rc[2] == 0x00 and rc[4] == '0101')}
# per program: byte sequences of the record's program that the core runs otherwise than the chip by decision, each
# replaced by an instruction with the chip's cycles. None today: adsync.asm's 09 90 00 D1 (MOVW !0D100H,AX of the
# uPD78312A) is A <- (D100H) on the uPD78312 and runs so in the core (docs/upd78312/generic-audit.md row 1)
SUBST = {}
# per program: a data read outside C0xxH that the scope's decoder records as a fetch ('F') and that is not the
# program's return (adsync.asm's bytes 09 90 00 D1 read D100H on the uPD78312: cpu.md chapter 7 item 32); record()
# ends at the first other fetch outside C0xxH (the return's stack read)
NOT_END = {'adsync.asm': lambda c: c[2] == 0x00 and c[4] == '0101'}


def sfrseq_records(sub=None):
    """the sfrseq records (fw/periph/sfrseq.asm: a write list, samples of one SFR, a second list; the lists in the
    record's .json parameters), every directory of r2 - r5 or the one named"""
    import glob
    out = []
    for d in (['r2', 'r3', 'r3b', 'r3c', 'r4', 'r5'] if sub is None else [sub]):
        for t in sorted(glob.glob(os.path.join(REC, d, '**', 'sfrseq_p*_*.txt'), recursive=True)):
            out.append(os.path.relpath(t, REC)[:-4])
    return out


# the sfrseq records the gate replays (README 2.15): every one whose cycles and data the joined chip reproduces. The
# other 54 reproduce every cycle's kind, address and state too but sample something the replay cannot know: pin levels
# (P0 / P2 / P3 on the test board, tb_mcu's pin model differs: workaround 15; P22's PWM outputs, not built), a
# register an earlier run on the board left (P0L / P0H in P23d / P23q, CPT0 in P18h, FRCC's OVF in P25o1), the time
# base's absolute count (P18g, P22ep, P19e1 - 3), the one-shot's fCLK / 12 phase (P19f41, P19f44)
SFRSEQ_GATE = """
    r2/P18a r2/P18b r2/P18c r2/P18d r2/P18d_cr20 r2/P18e r2/P18e_cr20 r2/P18e_cr81 r2/P18e_cr82 r2/P18e_cr83
    r2/P18e_cr84 r2/P18e_cr85 r2/P18f r2/P19a r2/P19a40 r2/P19a40L r2/P19b r2/P19b40 r2/P19b40L r2/P19c r2/P19d
    r2/P22c r2/P23b r2/P23b40 r3c/P23ph r3/P18i1 r3/P18i2 r3/P18i3 r3/P18i4 r3/P19f40 r3/P19f42 r3/P19f43
    r3/P19f45 r3/P19f46 r3/P19f47 r3/P19f48 r3/P19f49 r3/P19f4A r3/P19fm r3/P19h r3/P22d1 r3/P22d2 r3/P25o2
    r3/P25o3 r3/P25w r4/B2e82 r4/B2e83 r5/B5c0182 r5/B5c0183 r5/B5c1182 r5/B5c1183
""".split()


def set_of(name):
    """(program, defines, records, what) of a set name"""
    if name in SETS:
        return SETS[name]
    if name == 'sfrseq-gate':
        return ('sfrseq.asm', [], [r for d in SFRSEQ_GATE for r in sfrseq_records(d)],
                'sfrseq: the records the gate replays (SFRSEQ_GATE)')
    if name == 'sfrseq' or name.startswith('sfrseq:'):
        sub = name.split(':', 1)[1] if ':' in name else None
        return ('sfrseq.asm', [], sfrseq_records(sub), 'sfrseq: SFR writes, samples of one SFR, writes (P18 - P25, B2, B5)')
    sys.exit(f'capreplay: no set {name}')


# the prologues: delays in front of the call that move the program against the chain (their phases are measured)
PRO = [[], ['nop'], ['nop', 'nop'], ['xch a,x'], ['nop', 'xch a,x'], ['xch a,x', 'xch a,x'], ['nop', 'nop', 'nop'],
       ['mov a,#0'], ['nop', 'mov a,#0'], ['xch a,x', 'mov a,#0'], ['nop', 'nop', 'xch a,x'],
       ['nop', 'nop', 'mov a,#0']]


def asl(src, out, defs):
    p = out[:-4] + '.p'
    cmd = [os.path.join(ASLD, 'asl'), '-q', '-L', '-i', os.path.join(ASLD, 'include'), '-olist', out[:-4] + '.lst',
           '-o', p] + sum((['-D', d] for d in defs), []) + [src]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode or not os.path.exists(p):
        sys.exit(f'capreplay: the assembler failed on {src}: {r.stdout[-500:]} {r.stderr[-500:]}')
    subprocess.run([os.path.join(ASLD, 'p2bin'), '-q', p, out, '-r', '$0-$ffff', '-l', '0'], check=True)
    return open(out, 'rb').read()


def image(prog, defs, pro, tag, par=()):
    """the program at C000H (its parameter bytes from C0F0H on), the boot stub at 2000H (behind the mask ROM's reset
    code, BR !2000H). TM0 / TM1 are undefined after /RESET [M p.134] and what ran under the monitor before had left them at some
    value: the stub writes FFFFH, a value other than 0000H (a start with TM = 0000H borrows at once, NOTE 2 [M p.134];
    with any other value the start presets MD, so every nonzero value gives the same run). Returns the hex file and the
    set of addresses the program and its parameters define (the listing's bytes)"""
    pb = asl(os.path.join(ROOT, 'fw', 'periph', prog), os.path.join(W, f'{tag}_prog.bin'), ['MARK'] + defs)
    pb0 = pb
    for old, new in SUBST.get(prog, []):
        if pb[0xc000:0xd000].count(old) != 1:
            sys.exit(f'capreplay: {prog}: the substituted bytes {old.hex()} are not in the program once')
        pb = pb[:0xc000] + pb[0xc000:0xd000].replace(old, new) + pb[0xd000:]
    changed = {a for a in range(0xc000, 0xd000) if pb[a] != pb0[a]}     # the record fetched the original bytes
    stub = os.path.join(W, f'{tag}_boot.asm')
    lines = ['        cpu     78310', '        page    0', '        include "reg78310.inc"', '        org     2000h',
             '        br      !start', '        org     2100h', 'start:  di', '        movw    sp,#0dfffh',
             '        mov     mm,#07h', '        mov     rfm,#00h', '        mov     stbc,#00h',
             '        movw    TM0,#0ffffh', '        movw    TM1,#0ffffh'] + \
            [f'        {x}' for x in pro] + ['        call    !0c000h', 'stop:   br      stop']
    open(stub, 'w').write('\n'.join(lines) + '\n')
    bb = asl(stub, os.path.join(W, f'{tag}_boot.bin'), [])
    img = bytearray(65536)
    img[0x2000:0x2200] = bb[0x2000:0x2200]
    img[0xc000:0xd000] = pb[0xc000:0xd000]
    defined = set(listed(os.path.join(W, f'{tag}_prog.lst'))) - changed
    for k, v in enumerate(par):
        img[0xc0f0 + k] = v
        defined.add(0xc0f0 + k)
    hexf = os.path.join(W, f'{tag}.hex')
    open(hexf, 'w').write(''.join('%02X\n' % b for b in img))
    return hexf, defined


def listed(lst):
    """the addresses the assembler's listing gives bytes for"""
    import re
    for ln in open(lst, errors='replace'):
        m = re.match(r'\s*\d+/\s*([0-9A-F]{4}) :((?: [0-9A-F]{2})+)\s', ln)
        if m:
            a = int(m.group(1), 16)
            for k in range(len(m.group(2).split())):
                yield a + k


def simulate(hexf, tag, nst=60000):
    cap = os.path.join(W, f'{tag}.cap')
    log = os.path.join(W, f'{tag}.log')
    for f in (cap, log, log + '.phases'):
        if os.path.exists(f):
            os.remove(f)
    rxf = os.path.join(W, 'cap_rx.txt')
    open(rxf, 'w').write('-1 no messages\n')
    subprocess.run([GHDL, '-r', '--std=08', '-frelaxed', 'tb_mcu', f'-gIMG={hexf}', f'-gLOG={log}', f'-gCAP={cap}',
                    f'-gRXF={rxf}', f'-gNST={nst}', '-gNRX=1000'], cwd=W, capture_output=True, text=True, timeout=1200)
    import phasemon
    if phasemon.report(log + '.phases', quiet=True):
        sys.exit(f'capreplay: the phase monitor of {tag} failed')
    out = []
    for ln in open(cap):
        p = ln.split()
        out.append((int(p[0]), p[1], int(p[2], 16), None if p[3] == '--' else int(p[3], 16), int(p[4])))
    return out


def sim_window(cyc):
    """the cycles behind the marker write, times from it, to the program's return; the chain's count at the marker"""
    m = [i for i, c in enumerate(cyc) if c[1] == 'W' and c[2] == 0xe0 and c[3] == 0x15]
    if not m:
        return None, None
    t0, ch = cyc[m[0]][0], cyc[m[0]][4]
    return [(c[0] - t0, c[1], c[2], c[3]) for c in cyc[m[0] + 1:]], ch


def record(base, not_end=None):
    """the record's cycles behind the marker: (t, kind, lo, data, hi), t drift-corrected and rounded, to the program's
    return (the first fetch whose high address bits are not C0xxH's, but a cycle not_end names)"""
    import numpy as np
    raw = []
    for s in open(base + '.txt'):
        f = s.split()
        if len(f) < 3 or 'spike' in f:
            continue
        try:
            t = float(f[0])
        except ValueError:
            continue
        k = [x for x in f if x in ('F', 'R', 'W', '-')]
        kv = {x.split('=')[0]: x.split('=')[1] for x in f if '=' in x}
        if not k or 'A0-7' not in kv:
            continue
        raw.append((t, k[0], int(kv['A0-7'], 16), int(kv['D0-7'], 16) if 'D0-7' in kv else None,
                    kv.get('A13,12,9,8')))
    raw.sort()
    ts = np.array([c[0] for c in raw if c[0] > -5])
    r = ts - np.round(ts)
    e, b = np.polyfit(ts, np.unwrap(r * 2 * np.pi) / 2 / np.pi, 1)
    cyc = [(int(round(c[0] - e * c[0] - b)),) + c[1:] for c in raw]
    mk = [i for i, c in enumerate(cyc) if c[1] == 'W' and c[2] == 0xe0 and c[3] == 0x15 and abs(c[0]) < 2]
    if not mk:
        sys.exit(f'capreplay: {base}: no marker')
    out = []
    for c in cyc[mk[0] + 1:]:
        if c[1] == 'F' and c[4] != '0000' and not (not_end is not None and not_end(c)):
            break
        out.append(c)
    return out


def compare(rec, sim, defined=None, data=True, free=None):
    """[(index, what)] of the differences; the count compared. A fetch's data byte is compared only where the program
    defines it (defined: the addresses, C0xxH; None: every byte); data = False: no data byte (the cycles' kind,
    address and time only: what the bus unit decides); free(record cycle): a cycle whose data byte the replay cannot
    know, and the write behind it (the program's store of that byte), compared without their data"""
    bad = []
    skip = False
    for i, rc in enumerate(rec):
        if i >= len(sim):
            bad.append((i, f'record cycle {rc[:4]}: the run has no cycle'))
            break
        sc = sim[i]
        rk = 'R' if rc[1] in ('F', 'R') else rc[1]
        dcmp = data and rc[3] is not None and sc[3] is not None and \
            not (rc[1] == 'F' and defined is not None and 0xc000 + rc[2] not in defined)
        if free is not None and free(rc):
            dcmp, skip = False, True
        elif skip and rc[1] == 'W':
            dcmp, skip = False, False
        if (rk, rc[2]) != (sc[1], sc[2]) or (dcmp and rc[3] != sc[3]) or rc[0] != sc[0]:
            bad.append((i, f'record {rc[0]} {rc[1]} {rc[2]:02X} {"--" if rc[3] is None else "%02X" % rc[3]}, '
                           f'run {sc[0]} {sc[1]} {sc[2]:02X} {"--" if sc[3] is None else "%02X" % sc[3]}'))
            if len(bad) > 3:
                break
    return bad, len(rec)


GATE = ['b12', 'b12b', 'adsync', 'sfrseq-gate']   # the sets the full set replays (README 2.15; the quick tier: b12, b12b)


def run(args):
    """every record of the sets: one image per (program, defines, parameters), its runs over the prologues"""
    import json
    lst = '--list' in args
    sets = [a for a in args if a != '--list'] or GATE
    bad_sets = 0
    for name in sets:
        prog, defs, recs, what = set_of(name)
        print(f'{name}: {what} ({len(recs)} records)')
        groups = {}
        for base in recs:
            jf = os.path.join(REC, base + '.json')
            js = json.load(open(jf)) if os.path.exists(jf) else {}
            par = tuple(js.get('par', [])) if prog != 'tmtake.asm' else ()
            rdefs = tuple(REC_DEFS[prog](js)) if prog in REC_DEFS else ()
            groups.setdefault((par, rdefs), []).append(base)
        npass = 0
        for gi, ((par, rdefs), bases) in enumerate(groups.items()):
            recd = {b: record(os.path.join(REC, b), NOT_END.get(prog)) for b in bases}
            fits = {b: [] for b in bases}
            tfit = {b: [] for b in bases}            # the cycles' kind, address and time without the data
            best = {b: None for b in bases}
            seen = set()
            stale = 0                    # prologues in a row that gave no new chain phase (a program that aligns
            for k, pro in enumerate(PRO):  # itself to the chain, a unit cycle in front of the marker: one phase only)
                if stale == 4:
                    break
                tag = f'cap_{name.replace(":", "_").replace("/", "_")}_{gi}_{k}'
                hexf, defined = image(prog, defs + list(rdefs), pro, tag, par)
                sim, ch = sim_window(simulate(hexf, tag))
                if sim is None or ch in seen:
                    stale += 1
                    continue
                seen.add(ch)
                stale = 0
                for b in bases:
                    bad, n = compare(recd[b], sim, defined, free=FREE.get(prog))
                    if not compare(recd[b], sim, defined, data=False)[0]:
                        tfit[b].append(ch)
                    if not bad:
                        fits[b].append(ch)
                    elif best[b] is None or bad[0][0] > best[b][1][0][0]:
                        best[b] = (ch, bad)
                if all(fits.values()) or len(seen) == 6:
                    break
            for b in bases:
                ok = bool(fits[b])
                npass += ok
                if lst or not ok or name in GATE:
                    print(f'  {b}: {len(recd[b])} cycles to the return; ' +
                          (f'reproduced at chain phase {fits[b]}' if ok else
                           'NOT reproduced; ' + ('no run reached the marker' if best[b] is None else
                           f'the furthest run (phase {best[b][0]}) differs from cycle {best[b][1][0][0]}: ' +
                           '; '.join(w for _, w in best[b][1][:3])) +
                           (f'; every cycle\'s kind, address and time as the record at phase {tfit[b]}' if tfit[b]
                            else '; the cycles\' times differ too')))
        print(f'  {name}: {npass} / {len(recs)} records reproduced')
        bad_sets += len(recs) - npass
    print('capreplay: PASS' if bad_sets == 0 else f'capreplay: FAIL ({bad_sets} records)')
    return 1 if bad_sets else 0


OFF = 1500                 # tb_trep's state of the record's time 0 (the marker's ALE)


def record_all(base):
    """every cycle of the record (t drift-corrected and rounded), from the window's start"""
    import numpy as np
    raw = []
    for s in open(base + '.txt'):
        f = s.split()
        if len(f) < 3 or 'spike' in f:
            continue
        try:
            t = float(f[0])
        except ValueError:
            continue
        k = [x for x in f if x in ('F', 'R', 'W', '-')]
        kv = {x.split('=')[0]: x.split('=')[1] for x in f if '=' in x}
        if not k or 'A0-7' not in kv:
            continue
        raw.append((t, k[0], int(kv['A0-7'], 16), int(kv['D0-7'], 16) if 'D0-7' in kv else None,
                    kv.get('A13,12,9,8')))
    raw.sort()
    ts = np.array([c[0] for c in raw if c[0] > -5])
    r = ts - np.round(ts)
    e, b = np.polyfit(ts, np.unwrap(r * 2 * np.pi) / 2 / np.pi, 1)
    return [(int(round(c[0] - e * c[0] - b)),) + c[1:] for c in raw]


def trep_script(base, tag):
    """the record's SFR cycles of tmtake.asm as tb_trep's script (the program's listing gives each cycle's kind:
    MOVW MD0,#0028H (one 16-bit write at FF8AH), MOV TMC0,#00H / #80H, MOV TMIC0,#47H (a TMIC0 cycle behind a fetch of
    the hit code C037H - C03CH, or in front of the marker), BT TMIC0.7 (every other TMIC0 cycle: a read)); the
    expected bit 7 of each read: 1 for the read in front of each clear behind the marker, else 0 (check.py's
    tmtake_acc reading of the same program); the phase the TMC0 write's length gives (its cycle ends on a 6-state
    edge: the next cycle's T1 is that edge's state)"""
    lastf, scr, exp = None, ['100 W 136 65535 1'], []     # TM0 = FFFFH: not 0000H (image()'s docstring)
    raw = record_all(base)
    first80 = True
    ph = None
    for i, c in enumerate(raw):
        t, k, lo, d, hi = c
        if k == 'F':
            lastf = lo
            continue
        if k != '-' or hi != '1111':
            continue
        st = t + OFF
        if lo == 0x8a:
            scr.append(f'{st} W {lo} {0x0028} 1')
        elif lo == 0x80:
            v = 0x80 if t > 0 and first80 else 0x00
            if t > 0 and first80:
                first80 = False
                nxt = raw[i + 1][0] + OFF                # the next cycle's ALE: its T1 is one state earlier
                ph = (5 - (nxt - 2)) % 6               # the 6-state edge at the S that ends state nxt - 2
            scr.append(f'{st} W {lo} {v}')
        elif lo == 0xce:
            if t < 0 or (lastf is not None and 0x37 <= lastf <= 0x3c):
                scr.append(f'{st} W {lo} {0x47}')
                if exp and t > 0:
                    exp[-1] = (exp[-1][0], 1)
            else:
                scr.append(f'{st} R {lo}')
                exp.append((st, 0))
    f = os.path.join(W, f'{tag}.scr')
    open(f, 'w').write('\n'.join(scr) + '\n')
    return f, [e for e in exp if e[0] > OFF], ph


def units(args):
    """the B12 records' SFR cycles at their own states on the timer unit and the controller (tb_trep), the chain's
    phase swept: every TMIC0 poll's bit 7 as the record has it"""
    bad = 0
    for name in (args or ['b12', 'b12b']):
        prog, defs, recs, what = SETS[name]
        print(f'{name} (units): {what}')
        for base in recs:
            tag = 'trep_' + base.replace('/', '_')
            scr, exp, ph = trep_script(os.path.join(REC, base), tag)
            fits = []
            for phase in range(6):
                log = os.path.join(W, f'{tag}_{phase}.log')
                if os.path.exists(log):
                    os.remove(log)                         # never judge an earlier run's log
                r = subprocess.run([GHDL, '-r', '--std=08', '-frelaxed', 'tb_trep', f'-gSCR={scr}', f'-gLOG={log}',
                                    f'-gPHASE={phase}'], cwd=W, capture_output=True, text=True, timeout=600)
                if r.returncode:
                    sys.exit(f'capreplay units: tb_trep {base} phase {phase} exit {r.returncode}: {r.stderr.strip()[-300:]}')
                got = {int(p[1]): int(p[3]) >> 7 for p in (ln.split() for ln in open(log)) if p and p[0] == 'R'}
                miss = [(t, e, got.get(t)) for t, e in exp if got.get(t) != e]
                if not miss:
                    fits.append(phase)
            ok = ph in fits
            print(f'  {base}: {len(exp)} polls, {sum(e for _, e in exp)} finds; the TMC0 write\'s length gives chain '
                  f'phase {ph}; every poll as the record at phases {fits}: {"ok" if ok else "FAIL"}')
            bad += 0 if ok else 1
    print('capreplay units: PASS' if bad == 0 else f'capreplay units: FAIL ({bad} records)')
    return 1 if bad else 0


if __name__ == '__main__':
    a = sys.argv[1:]
    if not a or a[0] not in ('run', 'units'):
        sys.exit(__doc__)
    sys.exit({'run': run, 'units': units}[a[0]](a[1:]))
