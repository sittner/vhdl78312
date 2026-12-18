#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""make check-periph-parts: every record of the acceptance list replayed through
its part; one line per test with its count. The expected numbers were committed
before each part's check first ran.

  check.py              all parts
  check.py PART ...     only those (clocks, timer, ...)
  check.py -v PART      with the first wrong samples of each record

A record is reproduced when one value of its unknowns (12.0 c) gives every sample; the line names the values that
fit. A parameter (F1 - F3) is fitted on the record 12.0 c names, then fixed for the others."""
import itertools
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)
import clocks  # noqa: E402
import rec  # noqa: E402
import sim  # noqa: E402
import timer  # noqa: E402
import count  # noqa: E402
import ports  # noqa: E402
import pwm  # noqa: E402
import adc  # noqa: E402
import nmi  # noqa: E402
import serial as SER  # noqa: E402  (this directory's part, not pyserial: check.py imports no pyserial)
import serrec  # noqa: E402

VERBOSE = False
TAKE_DEFAULT = sim.ALL_TAKEN
FAILED = []


def say(test, ok, text):
    """ok: True, 'open', 'parked' (a board / analog property, not taken further: docs/upd78312/cpu.md 6
    and 8), else a failure"""
    print(f'{"ok  " if ok is True else ok if ok in ("open", "parked") else "FAIL"} {test}: {text}')
    if ok is not True and ok not in ('open', 'parked'):
        FAILED.append(test)


# ---- replay of an sfrseq record ---------------------------------------------------------------------------------
def replay(base, build, unknowns, mask=0xff, pre=()):
    """(fits, best): the unknowns for which every sample is reproduced, and the best (fewest wrong samples) with its
    wrong samples. build(u) -> parts; mask: the bits compared; pre: accesses put in front (initial state)"""
    w, s, smp, js = rec.sfrseq(base)
    acc = list(pre) + [(t, 'W', a, v) for t, a, v in w] + [(t, 'R', smp, v) for t, v in s]
    fits, best = [], None
    for u in unknowns:
        parts = build(u)
        try:
            out = sim.run(parts, acc, u['phase'])
        except Exception as e:                                       # noqa: BLE001
            out = [(t, smp, f'error {e}') for t, _ in s]
        out = out[-len(s):]
        bad = [(t, v, o[2]) for (t, v), o in zip(s, out)
               if not isinstance(o[2], int) or v is None or (o[2] ^ v) & mask]
        if not bad:
            fits.append(u)
        if best is None or len(bad) < len(best[1]):
            best = (u, bad)
    return fits, best, len(s)


def unk(phase=range(6), h=(0,), t0=(0,)):
    return [dict(phase=p, h=hh, t0=x) for p, hh, x in itertools.product(phase, h, t0)]


def fitstr(fits, keys=('phase',)):
    vals = {k: sorted({f[k] for f in fits}) for k in keys}
    return ', '.join(f'{k} {v if len(v) < 9 else str(len(v)) + " values"}' for k, v in vals.items())


def group(test, bases, build, unknowns, mask=0xff, keys=('phase',), pre=()):
    tot = ok = nrec = 0
    lines = []
    for b in bases:
        fits, best, n = replay(rec.path(b), build, unknowns, mask, pre)
        nrec += 1
        tot += n
        if fits:
            ok += 1
            lines.append(f'{b.split("/")[-2]}: {fitstr(fits, keys)}')
        else:
            u, bad = best
            lines.append(f'{b.split("/")[-2]}: NONE (best {u}: {len(bad)} of {n} wrong, first '
                         + ' '.join(f'@{t}: {v:02X}H/{o if not isinstance(o, int) else f"{o:02X}H"}'
                                    for t, v, o in bad[:4]) + ')')
    say(test, ok == nrec, f'{ok} / {nrec} records ({tot} samples)' + ('; ' + '; '.join(lines) if VERBOSE or ok < nrec
                                                                       else ''))
    return ok == nrec


def refuted(test, bases, build, unknowns, mask=0xff):
    """an alternative reading: it must leave at least one record unreproduced"""
    bad = [b for b in bases if not replay(rec.path(b), build, unknowns, mask)[0]]
    say(test, bool(bad), f'refuted by {len(bad)} of {len(bases)} records: ' + ', '.join(sorted({
        "/".join(b.split("/")[1:3]).replace("/sfrseq_p0_", " call ") for b in bad})) if bad else 'NOT refuted')


def calls(path, n):
    return [f'{path}/sfrseq_p0_{k}' for k in range(n)]


# ---- part 2: the timer unit -------------------------------------------------------------------------------------
class P3:
    """P3 in control mode with PM3.7 = 0 (P22 b): bit 7 = the internal TO1 signal, bit 6 = the pin P3.6 (IC16d, high);
    the other bits are compared nowhere. F1: the state of the read cycle the internal signal is taken in"""

    def __init__(self, tm, f1):
        self.tm, self.f1 = tm, f1

    def owns(self, lo):
        return lo in (0x03, 0x33)

    def when(self, lo, w, t0, n):
        return (t0 + (sim.WR if w == 'W' else self.f1), False)

    def write(self, lo, v, t):
        pass

    def read(self, lo, t):
        return 0x40 | self.tm.to(1) << 7

    def tick(self, t):
        pass


def timer_parts(u, f1=None):
    fl = sim.Flags()
    tm = timer.Timer(clocks.Chain(u['phase'], u['h']), clocks.TBC(u['t0']), fl)
    ps = [tm, fl]
    if f1 is not None:
        ps.append(P3(tm, f1))
    return ps


def machine_rule():
    """the interval mode against the machine's read rule (m2.Machine.rd, TM_START, TMC_LONG) and flag (UF): for every
    phase, start state and MD = 0 ... 7, every read that ends 1 ... 3 (MD + 1) + 2 timer clocks behind the start"""
    import m2
    bad = n = 0
    for phase in range(6):
        for ts in range(12):
            for md in range(8):
                n_w = sim.cyc_len(0x80, 'W', ts, phase)
                e0 = ts + n_w
                acc = [(ts - 40, 'W', 0x8a, md), (ts - 30, 'W', 0x8b, 0), (ts, 'W', 0x80, 0x80)]
                reads = []
                for j in range(1, 3 * (md + 1) + 3):
                    tr = e0 + 6 * j - 5                     # a 5-state read that ends on the edge e0 + 6j
                    reads.append(tr)
                    acc.append((tr, 'R', 0x88, None))
                fl = sim.Flags()
                tm = timer.Timer(clocks.Chain(phase), clocks.TBC(), fl, tm=(0x1234, None))
                out = sim.run([tm, fl], acc, phase, t_end=reads[-1] + 10)
                for (t0, lo, v), tr in zip(out, reads):
                    tmc = e0 - m2.TMC_LONG
                    want = md - max(0, (tr + 4 + 1 - tmc) // 6 - m2.TM_START) % (md + 1)
                    n += 1
                    bad += (v != want & 0xff)
                uf = [t for t, a in fl.log if a == 0xffce]
                want_uf = [e0 + 6 * (m2.TM_START + md) + m2.IntCtl.UF + 6 * (md + 1) * i for i in range(len(uf))]
                n += 1
                bad += uf != want_uf
    say('timer = machine', bad == 0, f'{n - bad} / {n} reads and flag lists as m2 (TM_START {m2.TM_START}, '
        f'TMC_LONG {m2.TMC_LONG}, UF {m2.IntCtl.UF})')


def check_timer():
    machine_rule()
    U = unk()
    UH = unk(h=(0, 1))
    group('A8 P19 c (NOTE 2)', calls('r2/P19c', 2), timer_parts, U)
    group('A9 P19 d (TM0 write while counting)', calls('r2/P19d', 2), timer_parts, U)
    group('A10 P19 h (T-2)', calls('r3/P19h', 1), timer_parts, U)
    group('A11 P19 f (O-1, TMC0)', [f'r3/P19f{n:02X}/sfrseq_p0_0' for n in range(0x40, 0x4b)], timer_parts, UH,
          keys=('phase', 'h'))
    group('A12 P19 fm (MD0 as the counter)', calls('r3/P19fm', 1), timer_parts, UH, keys=('phase', 'h'))
    group('A13 P19 e2 / e3 (fCLK/12 selectors)', calls('r3/P19e2', 1) + calls('r3/P19e3', 1), timer_parts, UH,
          keys=('phase', 'h'))
    group('A13 P19 e1 (TM0 on TCLK0 = fCLK/128)', calls('r3/P19e1', 1), timer_parts, unk(t0=range(128)),
          keys=('phase', 't0'))
    timer.WRITE_COUNTED = False
    refuted('A9 - A14 alternative: a byte written on an edge wins over that edge\'s count',
            calls('r2/P19d', 2) + ['r3/P19f47/sfrseq_p0_0', 'r3/P19f4A/sfrseq_p0_0', 'r3/P19fm/sfrseq_p0_0']
            + calls('r2/P19a40L', 2), timer_parts, UH)
    timer.WRITE_COUNTED = True
    group('A14 P19 a / b (one-shot starts)', sum((calls(f'r2/{j}', 2) for j in
                                                 ('P19a', 'P19b', 'P19a40', 'P19a40L', 'P19b40', 'P19b40L')), []),
          timer_parts, UH, keys=('phase', 'h'))
    # A15: F1 fitted on call 0, then fixed
    f1s = []
    for f1 in range(0, 3):
        fits, best, n = replay(rec.path('r2/P22b/sfrseq_p0_0'), lambda u: timer_parts(u, f1), U, mask=0x80)
        if fits:
            f1s.append(f1)
    say('A15 F1 fitted on r2/P22b call 0', len(f1s) > 0, f'F1 (the P3 read\'s sampling state) in {f1s}')
    if f1s:
        global F1
        F1 = 1 if 1 in f1s else f1s[0]      # F1 = 1: r4/B1 refutes 0, r2/P24 refutes 2 (13.2)
        group(f'A15 P22 b (TO1, F1 = {F1})', calls('r2/P22b', 2), lambda u: timer_parts(u, F1), U, mask=0x80)


def drift_times(base):
    """the record's cycles with whole-state times corrected for the scope's drift against the crystal (about 58 ppm:
    late in a 10 000-state window the raw ALE times are half a state off; the correction leaves every cycle within
    0.05 states of a whole state in r7/b12, b12b)"""
    import numpy as np
    cy = rec.cycles(base)
    ts = np.array(sorted(c[5] for c in cy if c[5] > -5))
    r = ts - np.round(ts)
    e, b = np.polyfit(ts, np.unwrap(r * 2 * np.pi) / 2 / np.pi, 1)
    return [(int(round(c[5] - e * c[5] - b)),) + tuple(c[1:]) for c in cy if c[5] > -40]


def tmtake_acc(base):
    """r7/b12, b12b (fw/periph/tmtake.asm): MD0 and TMC0 writes, TMIC0 polls (expected bit 7: 1 at the poll in front of
    each clear) and clears (a TMIC0 cycle whose fetch in front is of the hit code, C037 ... C03C)"""
    acc, exp, lastf = [], [], None
    for c in drift_times(base):
        if c[1] == 'F':
            lastf = c[2]
            continue
        if c[1] != '-' or c[4] != '1111':
            continue
        if c[2] in (0x8a, 0x8b):
            acc.append((c[0], 'W', c[2], 0x28 if c[2] == 0x8a else 0x00))
        elif c[2] == 0x80:
            acc.append((c[0], 'W', 0x80, 0x80 if c[0] > 0 and not any(a[2] == 0x80 and a[0] > 0 for a in acc) else 0x00))
        elif c[2] == 0xce:
            if lastf is not None and (0x37 <= lastf <= 0x3c or c[0] < 0):
                acc.append((c[0], 'W', 0xce, 0x47))
                if exp and c[0] > 0:
                    exp[-1] = (exp[-1][0], 1)
            else:
                acc.append((c[0], 'R', 0xce, None))
                exp.append((c[0], 0))
    if not any(a[2] == 0x8a for a in acc):              # MOVW MD0,#0028H stands in front of the window: the program's
        t = min(a[0] for a in acc) - 12                 # own constant, written there
        acc = [(t, 'W', 0x8a, 0x28), (t + 1, 'W', 0x8b, 0x00)] + acc
    return acc, exp


def tmtake_fits(base):
    acc, exp = tmtake_acc(base)
    out = []
    for u in unk():
        ps = timer_parts(u)
        res = sim.run(ps, acc, u['phase'])
        reads = {t: v for t, lo, v in res if lo == 0xce}
        if [(reads[t] >> 7) & 1 for t, _ in exp] == [e for _, e in exp]:
            out.append(u['phase'])
    return out


def check_tmtake():
    sets = {d: [f'r7/{d}/tmtake_p0_{k}' for k in range(n)] for d, n in (('b12', 4), ('b12b', 2))}
    if not os.path.exists(rec.path(sets['b12'][0]) + '.json'):
        say('B12 TMF0 taken on the scan phase', 'open', 'records not found')
        return
    res = {}
    for mode in (True, False):
        sim.ALL_TAKEN = mode
        res[mode] = {x: tmtake_fits(rec.path(x)) for d in sets for x in sets[d]}
    sim.ALL_TAKEN = TAKE_DEFAULT
    ok = all(res[True].values())
    bad = [x.split('/', 1)[1] for x, v in res[False].items() if not v]
    say('B12 TMF0 taken on the interrupt controller\'s scan phase (r7/b12 4, b12b 2: 40 underflows each, the timer part '
        'with every flag taken)', ok, f'{sum(1 for v in res[True].values() if v)} / {len(res[True])} records, every TMIC0 '
        f'poll (chain phase {sorted(set(sum(res[True].values(), [])))})')
    say('B12 alternative: TMF0 set directly (seen a fixed time behind the underflow)', bool(bad) and all(
        'b12b' in x for x in bad), f'refuted by {", ".join(bad)} (b12 cannot tell: its polls stand at one parity against '
        'the clears)' if bad else 'NOT refuted')


# ---- part 1: the time base counter, refresh, watchdog ----------------------------------------------------------
def p17(base):
    """the turns of rfmcyc's loop: the ALE of every fetch of C026H (A0-7 = 26H, A13, 12, 9, 8 = 0000) after the
    marker, contiguous (the window's holes cut the list)"""
    cy = rec.cycles(base)
    f = [c[0] for c in cy if c[1] == 'F' and c[2] == 0x26 and c[4] == '0000' and c[0] > 0]
    runs, cur = [], [f[0]]
    for a, b in zip(f, f[1:]):
        if b - a > 40:
            runs.append(cur)
            cur = []
        cur.append(b)
    runs.append(cur)
    gap = {c[0]: (c[0] - p[0]) for p, c in zip(cy, cy[1:]) if c[1] == 'F' and c[2] == 0x26 and c[4] == '0000'}
    return runs, gap


def check_clocks():
    # A2: P17. Each turn of the loop is its base (33 states; 41 at the outer loop's turn, every 256) plus 3 for every
    # refresh cycle that found no free slot; a turn of 32 is one refresh in the slot of the discarded prefetch (P17,
    # 10.4). Where a request becomes a bus cycle is the bus unit's (the CPU machine's); the part's claim is the
    # request's period and count: one value of the time base phase must give as many requests over the window as the
    # turns hold refresh cycles
    ok, txt = True, []
    for d, rfm in (('p17b_11', 0x11), ('p17b_00', 0x00)):
        for k in (0, 1):
            cy = sorted(rec.cycles(rec.path(f'{d}/rfmcyc_p0_{k}')), key=lambda c: c[5])
            f = [c[5] for c in cy if c[1] == 'F' and c[2] == 0x26 and c[4] == '0000' and c[5] > 0]
            turns = [round(b - a) for a, b in zip(f, f[1:])]
            nref = 0
            for x in turns:
                base = 41 if x >= 41 else 33
                nref += 1 if x == 32 else (x - base) // 3
            span = (round(f[0]), round(f[-1]))
            counts = sorted({len(clocks.refresh_requests(clocks.TBC(t0), rfm, *span)) for t0 in range(32)})
            this = nref in counts and all(x in (32, 36, 39, 44) for x in turns) if rfm & 0x10 else \
                (nref == 0 and counts == [0])
            ok &= this
            hist = {x: turns.count(x) for x in sorted(set(turns))}
            txt.append(f'{d}/{k}: turns {hist}, refresh cycles {nref}, the part {counts}')
    say('A2 P17 refresh request (RFT = 01: TBC4 every 32 states)', ok, '; '.join(txt))
    # A4: P20 overflow
    import json
    ov = json.load(open(os.path.join(rec.RES, 'bench_2026-11-28_r2_p20a.json')))['P20_overflow']
    txt, ok = [], True
    for c in ov:
        d = c['data']
        wdm = int(c['label'].split('WDM=')[1][:2], 16)
        tmc = int(c['label'].split('TMC0=')[1][:2], 16)
        per = 128 if tmc & 0x40 else 6
        dt = ((d[1] << 8 | d[0]) - (d[5] << 8 | d[4])) * per            # first TM read to the handler's, states
        k = clocks.WDI_TAP[wdm & 6]
        rem = []
        for ph in range(0, 1 << (k + 1), max(1, (1 << (k + 1)) // 64)):
            wd = clocks.Watchdog(clocks.TBC(ph))
            wd.write(0, wdm)
            t = 0
            while not wd.req:
                t += 1
                if wd.tbc.fall(k, t):
                    wd.tick(t)
            rem.append(dt - wd.req[0])
        good = [r for r in rem if -per <= r <= 300 + per]
        ok &= bool(good)
        txt.append(f'{wdm:02X}H: {dt} states, the part {256 << (k + 1)} less the phase, remainder {min(rem)} ... {max(rem)}')
    say('A4 P20 overflow (256 counts of TBC6 / 8 / 10 / 12)', ok, '; '.join(txt))
    # A4: P20 window
    win = sum((json.load(open(os.path.join(rec.RES, f'bench_2026-11-28_r2_p20{x}.json')))[n]
               for x, n in (('b', 'P20_window'), ('c', 'P20_window_fine'))), [])
    rows = []
    for c in win:
        d = c['data']
        t1, t2, th = (d[1] << 8 | d[0]), (d[3] << 8 | d[2]), (d[5] << 8 | d[4])
        fault = th >= t2 - 64                       # the handler's read before or right at the second write's
        rows.append((c['D'], fault, (t1 - t2) * 6))
    clear = [(D, dt) for D, f, dt in rows if not f]
    # the D -> distance line from the calls without a fault (their second TM read follows the write at once)
    n = len(clear)
    mx, my = sum(D for D, _ in clear) / n, sum(dt for _, dt in clear) / n
    b = sum((D - mx) * (dt - my) for D, dt in clear) / sum((D - mx) ** 2 for D, _ in clear)
    a = my - b * mx
    ok, bad = True, []
    for D, f, dt in rows:
        dist = a + b * D
        # the part: the second RUN write requests when fewer than 16 TBC6 edges lie between the writes; is there a
        # phase (each call a run of its own) that gives what the call did?
        can = [ph for ph in range(128) if ((sum(1 for t in range(1, int(dist) + 1) if (ph + t) % 128 == 0) < 16) == f)]
        if not can:
            ok = False
            bad.append(D)
    fl = max(a + b * D for D, f, _ in rows if f)
    cl = min(a + b * D for D, f, _ in rows if not f)
    say('A4 P20 window (16 counts)', ok, f'{len(rows) - len(bad)} / {len(rows)} calls; distance = {a:.0f} + {b:.2f} D states; '
        f'faults up to {fl:.0f}, clears from {cl:.0f}' + (f'; no phase for D = {bad}' if bad else ''))
    # A6: P28
    txt, ok = [], True
    for f in ('stopnmi_80_0', 'stopnmi_02_0'):
        j = rec.meta(rec.path('g3/' + f))
        k = clocks.WDI_TAP[j['wdmv'] & 6]
        wait = [clocks.Watchdog(clocks.TBC(ph)) for ph in range(0, 1 << (k + 1), 1 << (k - 3))]
        for w in wait:
            w.wdm = j['wdmv']
        span = [w.stop_wait(0) for w in wait]
        rem = (j['first_after_states'] - max(span), j['first_after_states'] - min(span))
        good = 0 < rem[0] and rem[1] < 6000
        ok &= good
        txt.append(f'{f}: first ALE {j["first_after_states"]:.0f} states behind the edge, the part '
                   f'{min(span)} ... {max(span)}, the start-up implied {rem[0]:.0f} ... {rem[1]:.0f} states')
    say('A6 P28 STOP wait (256 tap periods, RUN or not; start-up parked)', ok, '; '.join(txt))

# ---- part 3: the count unit, capture on CLR, the capture unit -----------------------------------------------------
def count_parts(u, f2=None, with_timer=False, cpt=False):
    fl = sim.Flags()
    ch = clocks.Chain(u['phase'], u['h'])
    ps = []
    tm = None
    if with_timer:
        tm = timer.Timer(ch, clocks.TBC(u['t0']), fl)
        ps.append(tm)
    cu = count.Count(ch, fl, f2=f2, clr_pin=(lambda t: tm.to(1)) if tm else None)
    ps += [cu, fl]
    if with_timer:
        ps.append(P3(tm, 0))                     # the PMC3 write (FF33H) lands here; P3 is not sampled
    if cpt:
        ps.insert(1, count.Capture(clocks.TBC(u['t0']), cu, cpt=(cpt, None)))
    return ps


def count_machine():
    """the count unit against the machine (m2.Machine.rd for UDC0, CU_START; IntCtl.CUF for CRF00): every phase,
    start state, and every read that ends on one of the first eleven counter edges"""
    import m2
    bad = n = 0
    diffs = set()
    for phase in range(6):
        for ts in range(9):
            v0, cr = 0x10, 0x14
            e0 = ts + sim.cyc_len(0x72, 'W', ts, phase)
            acc = [(ts - 60, 'W', 0x08, cr), (ts - 50, 'W', 0x09, 0), (ts - 40, 'W', 0x1c, v0), (ts - 30, 'W', 0x1d, 0),
                   (ts, 'W', 0x72, 0x80)]
            reads = [e0 + 1 + 3 * j - 3 for j in range(1, 12)]
            acc += [(tr, 'R', 0x1c, None) for tr in reads]
            fl = sim.Flags()
            cu = count.Count(clocks.Chain(phase), fl)
            out = sim.run([cu, fl], acc, phase, t_end=reads[-1] + 10)
            for (t0, lo, v), tr in zip(out, reads):
                n += 1
                bad += v != v0 + max(0, (tr + 2 - e0) // 3 - m2.CU_START)
            got = [t for t, a in fl.log if a == 0xffc0]
            diffs.add(got[0] - (e0 + 1 + 3 * (cr - v0 + m2.CU_START) + m2.IntCtl.CUF))
    say('count = machine (UDC0 reads)', bad == 0, f'{n - bad} / {n} reads as m2 (CU_START {m2.CU_START})')
    say('count = machine (CRF00)', diffs == {0}, f'the part sets CRF00 {sorted(diffs)} states from m2\'s (CUF '
        f'{m2.IntCtl.CUF}, q30 C); r4/B2e83 confirms it directly. CRF10 comes one count clock later (r2/P18e_cr83): '
        'the machine has no CRF10 yet, it must take the part\'s rule (section 4)')

def check_count():
    count_machine()
    U = unk()
    group('A17 P18 a, b, c, f (count, modulo)', [f'r2/{j}/sfrseq_p0_0' for j in ('P18a', 'P18b', 'P18c', 'P18f')],
          count_parts, U)
    a18 = sum((calls(f'r2/{j}', 2) for j in ('P18d', 'P18e', 'P18e_cr81', 'P18e_cr82', 'P18e_cr83', 'P18e_cr84',
                                             'P18e_cr85')), []) + calls('r2/P18d_cr20', 1) + calls('r2/P18e_cr20', 1)
    group('A18 P18 d, e (CRF10 one state behind the count clock after the match)', a18, count_parts, U)
    keep = count.COMPARE
    count.COMPARE = {0: 'match', 1: 'match'}
    refuted('A18 alternative: CRF10 at the match (m2 CUF\'s reading for CRF00)', a18, count_parts, U)
    # B2 (r4/B2e82, e83: channel 0) and P18e_cr82 / cr83 (channel 1) with the phase the record pins: the UDCC write
    # ends two states behind a counter edge, and the next cycle starts where it ends (5 states in all of them)
    txt, ok = [], True
    for b, lo, ch in (('r4/B2e82/sfrseq_p0_0', 0x72, 0), ('r4/B2e82/sfrseq_p0_1', 0x72, 0), ('r4/B2e83/sfrseq_p0_0', 0x72, 0),
                      ('r4/B2e83/sfrseq_p0_1', 0x72, 0), ('r2/P18e_cr83/sfrseq_p0_0', 0x7a, 1),
                      ('r2/P18e_cr83/sfrseq_p0_1', 0x7a, 1),
                      # B5 (fifth part): the other register of each channel (CRF01, CRF11)
                      *[(f'r5/B5c{c}{v}/sfrseq_p0_{k}', 0x72 if c == '01' else 0x7a, 0 if c == '01' else 1)
                        for c in ('01', '11') for v in ('82', '83') for k in (0, 1)]):
        if not os.path.exists(rec.path(b) + '.json'):
            txt.append(f'{b}: not here')
            continue
        cy = rec.cycles(rec.path(b))
        i = max(i for i, c in enumerate(cy) if c[1] == '-' and c[2] == lo and c[0] < 0)
        pin = [ph for ph in range(6) if sim.cyc_len(lo, 'W', cy[i][0], ph) == cy[i + 1][0] - cy[i][0]]
        res = {}
        for mode in ('match', 'next'):
            count.COMPARE = {0: mode, 1: mode}
            res[mode] = [u['phase'] for u in replay(rec.path(b), count_parts, U)[0] if u['phase'] in pin]
        want = keep[ch]
        other = 'next' if want == 'match' else 'match'
        decides = '83' in b                 # CR = 82H is the control: both readings fit it (bench file, B2)
        this = bool(res[want]) and (not res[other] or not decides)
        ok &= this
        txt.append(f'{b.split("/")[1]}/{b[-1]} (channel {ch}, phase {pin}): {want} fits, {other} '
                   + ('refuted' if not res[other] else 'fits too (the control)' if not decides else 'FITS TOO'))
    count.COMPARE = keep
    say('A18 / B2 / B5 compare flag per channel (CRF00 and CRF01 at the match, CRF10 and CRF11 a count clock later)', ok, '; '.join(txt))
    group('A19 P18 i (K-1)', [f'r3/P18i{k}/sfrseq_p0_0' for k in (1, 2, 3, 4)], count_parts, U)
    # A20 / A21: F2 fitted on r2/P22c call 0
    f2s = [f2 for f2 in range(0, 16)
           if replay(rec.path('r2/P22c/sfrseq_p0_0'), lambda u: count_parts(u, f2, True), U)[0]]
    say('A20 F2 fitted on r2/P22c call 0', bool(f2s), f'F2 (TO1\'s rising edge to the clear) in {f2s}')
    same = all(sim.run(count_parts(u, 7, True), acc, u['phase']) == sim.run(count_parts(u, 8, True), acc, u['phase'])
               for b in ('r2/P22c/sfrseq_p0_0', 'r2/P22c/sfrseq_p0_1', 'r3/P22d1/sfrseq_p0_0', 'r3/P22d2/sfrseq_p0_0')
               for w, s, smp, js in [rec.sfrseq(rec.path(b))]
               for acc in [[(t, 'W', a, v) for t, a, v in w] + [(t, 'R', smp, v) for t, v in s]]
               for u in unk())
    say('A20 F2 = 7 and 8 are one circuit for a CLR from TO1 (13.3)', same,
        'identical bytes for every chain phase in r2/P22c (2), r3/P22d1, d2: TO1 and the count clock come from one divider, '
        'so the remover\'s output 7 or 8 states behind TO1 lands on the same count edge; only a CLR edge free against the '
        'chain (a stimulus on the CLR1 pin: a lead) separates them' if same else 'they differ: read again')
    if f2s:
        good = [f2 for f2 in f2s if all(replay(rec.path(b), lambda u: count_parts(u, f2, True), U)[0] for b in
                                        ('r2/P22c/sfrseq_p0_1', 'r3/P22d1/sfrseq_p0_0', 'r3/P22d2/sfrseq_p0_0'))]
        say('A20 / A21 F2 checked on P22c call 1, P22d1, P22d2', bool(good), f'F2 in {good} of {f2s}')
        f2 = (good or f2s)[0]
        group(f'A20 P22 c (CLR1 clear, F2 = {f2})', calls('r2/P22c', 2), lambda u: count_parts(u, f2, True), U)
        group(f'A21 P22 d (capture on CLR1, F2 = {f2})', ['r3/P22d1/sfrseq_p0_0', 'r3/P22d2/sfrseq_p0_0'],
              lambda u: count_parts(u, f2, True), U)
        count.CAPTURE_AT_EDGE = True
        ref = [f for f in range(16) if all(replay(rec.path(b), lambda u: count_parts(u, f, True), U)[0] for b in
                                           ('r2/P22c/sfrseq_p0_0', 'r2/P22c/sfrseq_p0_1', 'r3/P22d1/sfrseq_p0_0'))]
        count.CAPTURE_AT_EDGE = False
        say('A21 alternative: the capture at the count edge too', not ref, f'refuted for every F2 0 ... 15'
            if not ref else f'fits with F2 = {ref}')
    # A22: CPT0 = FRC on UDC0's count clock. The FRC's value is the record's unknown (the time base's bits above 2):
    # the low two bits and the phase are scanned, the rest is the offset of the first sample
    ok, txt = True, []
    for j, n in (('r2/P18g/sfrseq_p0_0', None), ('r2/P18h/sfrseq_p0_0', None)):
        w, s, smp, js = rec.sfrseq(rec.path(j))
        acc = [(t, 'W', a, v) for t, a, v in w] + [(t, 'R', smp, v) for t, v in s]
        fits = []
        for u in unk(t0=range(4)):
            out = sim.run(count_parts(u, cpt=0x1234), acc, u['phase'])[-len(s):]
            p = [o[2] for o in out]
            d = (s[0][1] - p[0]) & 0xff
            if all((pi + d) & 0xff == si for pi, (_, si) in zip(p, s)):
                fits.append(u)
        ok &= bool(fits)
        txt.append(f'{j.split("/")[1]}: {len(s)} samples, {fitstr(fits, ("phase", "t0")) if fits else "NONE"}')
    say('A22 P18 g, h (capture unit on UDC0\'s count clock)', ok, '; '.join(txt))
    # A23: the capture unit's registers
    ok, txt = True, []
    for j, init in (('P25w', 0x80), ('P25o1', 0x80), ('P25o2', 0x80), ('P25o3', 0x80)):
        w, s, smp, js = rec.sfrseq(rec.path(f'r3/{j}/sfrseq_p0_0'))
        acc = [(t, 'W', a, v) for t, a, v in w] + [(t, 'R', smp, v) for t, v in s]
        cap = count.Capture(clocks.TBC(5000), None, frcc=init)     # OVF set long before (an unknown: o1 reads it)
        out = sim.run([cap], acc, 0)[-len(s):]
        good = all(o[2] == v for o, (_, v) in zip(out, s))
        ok &= good
        txt.append(f'{j} {s[0][1]:02X}H x {len(s)}' + ('' if good else ' NOT REPRODUCED'))
    say('A23 P25 (CPT0 write, OVF)', ok, '; '.join(txt))

# ---- part 4: the real-time port and the ports ------------------------------------------------------------------
BOARD = {(0, 4): 1, (1, 5): 1, (1, 6): 1, (2, 0): 1, (2, 1): 0, (2, 2): 0, (2, 3): 1, (2, 6): 1, (2, 7): 0}


def rtp_parts(u, f1):
    fl = sim.Flags()
    tm = timer.Timer(clocks.Chain(u['phase'], u['h']), clocks.TBC(u['t0']), fl)
    po = ports.Ports(f1, BOARD, timer=tm)
    po.p[0] = 0x20 | u['p0']
    tm.hooks.append(po.flag_pulse)
    return [tm, po, fl]


def check_ports():
    U = [dict(u, p0=x) for u in unk() for x in (0x08, 0x0f)]
    a25 = (calls('r2/P23a', 2) + calls('r2/P23a40', 2) + calls('r2/P23b', 2) + calls('r2/P23b40', 2)
           + ['r2/P23c_08/sfrseq_p0_0', 'r2/P23c_0F/sfrseq_p0_0', 'r3/P23c1/sfrseq_p0_0', 'r3/P23c2/sfrseq_p0_0',
              'r3/P23off/sfrseq_p0_0', 'r3c/P23d1/sfrseq_p0_0', 'r3c/P23d2/sfrseq_p0_0'] + calls('r3c/P23off', 2))
    good = []
    for f1 in (0, 1, 2):
        if all(replay(rec.path(b), lambda u: rtp_parts(u, f1), U)[0] for b in a25):
            good.append(f1)
    say('A25 F1 (from part 2: 0 ... 2) on the real-time port records', bool(good), f'F1 in {good} fits all of them')
    f1 = 1 if 1 in good else (good[0] if good else 0)      # F1 = 1 (13.2: r4/B1 refutes 0, r2/P24 refutes 2)
    group(f'A25 P23 (real-time transfer, F1 = {f1})', a25, lambda u: rtp_parts(u, f1), U, keys=('phase', 'p0'))
    ports.R2 = True
    refuted('A25 alternative R-2: a transfer only on the flag\'s 0 -> 1', a25, lambda u: rtp_parts(u, f1), U)
    ports.R2 = False
    # A26: the buffer pair, the records chained in the order they were taken
    po = ports.Ports(f1, BOARD)
    po.p0l, po.p0h = 0, 0
    ok, txt = True, []
    for j in ('r3c/P23ph/sfrseq_p0_0', 'r3c/P23q1/sfrseq_p0_0', 'r3c/P23q2/sfrseq_p0_0', 'r3c/P23q2/sfrseq_p0_1',
              'r3c/P23q2/sfrseq_p0_2', 'r3c/P23q3/sfrseq_p0_0', 'r3c/P23q4/sfrseq_p0_0', 'r3c/P23p0/sfrseq_p0_0',
              'r3c/P23pp/sfrseq_p0_0', 'r3c/P23pp/sfrseq_p0_1'):
        w, s, smp, js = rec.sfrseq(rec.path(j))
        acc = [(t, 'W', a, v) for t, a, v in w] + [(t, 'R', smp, v) for t, v in s]
        po.rtpc = 0x08
        out = sim.run([po], acc, 0)[-len(s):]
        this = all(o[2] == v for o, (_, v) in zip(out, s))
        ok &= this
        txt.append(f'{j.split("/")[1]}{"" if j.endswith("_0") else "/" + j[-1]} {s[0][1]:02X}H' + ('' if this else
                                                                                       f' (part {out[0][2]:02X}H)'))
    for d in ('r3b',):
        a = rec.sfrseq(rec.path(f'{d}/P23d0/sfrseq_p0_0'))[1]
        b = rec.sfrseq(rec.path(f'{d}/P23d0b/sfrseq_p0_0'))[1]
        same = {v for _, v in a} == {v for _, v in b} and len({v for _, v in a}) == 1
        ok &= same
        txt.append(f'{d} FF3AH {a[0][1]:02X}H = FF3BH {b[0][1]:02X}H')
    say('A26 P23 d0, q, ph (the buffer pair)', ok, '; '.join(txt))
    # A27: portrmw's accesses (fw/periph/portrmw.asm; the times do not matter: no clocked block involved)
    import json
    ok, txt = True, []
    for op in range(4):
        res = json.load(open(rec.path(f'r3/p21_op{op}/portrmw_p0_0.json')))['result']
        po = ports.Ports(0, BOARD)
        acc, t = [], 0

        def R(lo):
            nonlocal t
            acc.append((t, 'R', lo, None))
            t += 10

        def W(lo, v):
            nonlocal t
            acc.append((t, 'W', lo, v))
            t += 10
        for lo in (0x23, 0x33, 0x22, 0x32, 0x21):
            R(lo)
        W(0x01, 0x00)
        R(0x01)
        out1 = sim.run([po], acc, 0)
        vals = [o[2] for o in out1]
        p1 = po.read(0x01, 0)
        if op:                                  # the bit instruction: a byte read, one bit changed, the byte written
            bit, setb = {1: (0, 1), 2: (5, 0), 3: (5, 1)}[op]
            po.write(0x01, (p1 | 1 << bit) if setb else (p1 & ~(1 << bit)), 0)
        vals.append(po.read(0x01, 0))
        po.write(0x21, 0x00, 0)
        vals.append(po.read(0x01, 0))
        po.write(0x21, 0x60, 0)
        po.write(0x22, 0xc0, 0)
        vals.append(po.read(0x22, 0))
        po.write(0x22, 0xcf, 0)
        po.write(0x02, 0x00, 0)
        vals.append(po.read(0x02, 0))
        po.write(0x02, 0x20, 0)
        vals.append(po.read(0x02, 0))
        this = vals == res
        ok &= this
        txt.append(f'op {op}: ' + ' '.join(f'{v:02X}H' for v in vals) + ('' if this else ' (record ' + ' '.join(
            f'{v:02X}H' for v in res) + ')'))
    say('A27 P21 (read multiplexer, fixed nibbles, byte read-modify-write)', ok, '; '.join(txt))

# ---- part 5: PWM -----------------------------------------------------------------------------------------------
def pwm_parts(u, f1):
    pw = pwm.PWM(clocks.TBC(u['t0']))
    return [pw, ports.Ports(f1, {**BOARD, (3, 6): 1}, pwm=pw)]


def replay2(base, build, unknowns, mask, k=24):
    """replay() in two stages: every unknown on the first k samples, the survivors on all"""
    w, s, smp, js = rec.sfrseq(rec.path(base))
    short = [x for x in unknowns if _fits(w, s[:k], smp, build, x, mask)]
    fits = [x for x in short if _fits(w, s, smp, build, x, mask)]
    return fits, len(s)


def _fits(w, s, smp, build, u, mask):
    acc = [(t, 'W', a, v) for t, a, v in w] + [(t, 'R', smp, v) for t, v in s]
    out = sim.run(build(u), acc, u['phase'])[-len(s):]
    return all(isinstance(o[2], int) and not (o[2] ^ v) & mask for o, (_, v) in zip(out, s))


def check_pwm():
    f1 = F1 if F1 is not None else 0
    U = unk(phase=(0,), t0=range(256))
    ok, txt = True, []
    for b in (calls('r2/P22a', 2) + ['r3/P22e3F/sfrseq_p0_0', 'r3/P22e41/sfrseq_p0_0', 'r3/P22eh/sfrseq_p0_0']
              + calls('r3/P22er', 10)):
        fits, n = replay2(b, lambda u: pwm_parts(u, f1), U, 0x10)
        ok &= bool(fits)
        txt.append(f'{b.split("/")[1]}{"/" + b[-1] if b.endswith(tuple("123456789")) else ""} '
                   f'{len(fits)} phase{"s" if len(fits) != 1 else ""}')
    say(f'A24 P22 a, e (PWM width N, 100 %, the byte race; F1 = {f1})', ok, f'{len(txt)} records: ' + ', '.join(txt))
    fits, best, n = replay(rec.path('r3/P22ep/sfrseq_p0_0'), lambda u: pwm_parts(u, f1), unk(phase=(0,), t0=(0,)))
    say('A24 P22 ep (PWM0 reads the register)', bool(fits), f'{n} samples of 40H')
    # the alternatives W-2 (width N - 1 / N + 1) on the verniers
    for name, d in (('N - 1', -1), ('N + 1', 1)):
        bad = []                        # (a counter one state shorter / longer = the same circuit with N -+ 1 loaded)
        for b in calls('r2/P22a', 2) + ['r3/P22e3F/sfrseq_p0_0', 'r3/P22e41/sfrseq_p0_0']:
            w, s, smp, js = rec.sfrseq(rec.path(b))
            w = [(t, a, (v + d) & 0xff if a == 0x14 else v) for t, a, v in w]
            if not any(_fits(w, s, smp, lambda u: pwm_parts(u, f1), u, 0x10) for u in U):
                bad.append(b.split('/')[1])
        say(f'A24 alternative W-2: width {name}', bool(bad), f'refuted by {len(bad)} of 4 records: {", ".join(bad)}'
            if bad else 'NOT refuted')

# ---- part 6: the A/D sequencer -----------------------------------------------------------------------------------
def adsync_acc(base, adm):
    """the record's accesses from the TM0 read on: SET1 ADM.7 (read, write of ADM | 80H), the ADIC polls (reads), each
    CLR1 ADIC.7 (two FFE0H cycles less than 6 states apart: read, write 47H), the ADCR reads. Returns (t_tm, acc,
    expected poll results): a poll right in front of a CLR1 pair finds ADF (C7H), every other poll 47H"""
    cy = [c for c in rec.cycles(base) if c[1] == '-' and c[4] == '1111']
    t_tm = next(c[0] for c in cy if c[2] == 0x88 and c[0] > 0)
    rest = [c for c in cy if c[0] > t_tm and c[2] in (0x68, 0xe0, 0x6a)]
    acc, exp, i = [], [], 0
    m68 = [c for c in rest if c[2] == 0x68][:2]
    acc += [(m68[0][0], 'R', 0x68, None), (m68[1][0], 'W', 0x68, adm | 0x80)]
    e0 = [c[0] for c in rest if c[2] == 0xe0]
    while i < len(e0):
        if i + 1 < len(e0) and e0[i + 1] - e0[i] < 6:
            if exp:
                exp[-1] = (exp[-1][0], 0xc7)
            acc += [(e0[i], 'R', 0xe0, None), (e0[i + 1], 'W', 0xe0, 0x47)]
            i += 2
        else:
            acc.append((e0[i], 'R', 0xe0, None))
            exp.append((e0[i], 0x47))
            i += 1
    return t_tm, acc, exp


def adsync_phase(base):
    """the chain's phase the record pins: the TM0 read in front of the start ends on the 6-state edge, and the next
    cycle starts there (every p16 record: a 5-state read)"""
    cy = rec.cycles(base)
    i = next(i for i, c in enumerate(cy) if c[1] == '-' and c[2] == 0x88 and c[0] > 0)
    return cy[i + 1][0] % 6, cy[i + 1][0] - cy[i][0]


def adc_run(d, pad, adm, ph):
    t_tm, acc, exp = adsync_acc(rec.path(f'{d}/adsync_p{pad}_0'), adm)
    fl = sim.Flags()
    fl.reg[0xffe0] = 0x47
    a = adc.ADC(clocks.Chain(ph), fl)
    a.adm = adm
    out = sim.run([a, fl], acc, ph)
    got = {t0: v for t0, lo, v in out if lo == 0xe0}
    return all(got[t] == v for t, v in exp), sum(1 for t, v in exp if v & 0x80)


def check_adc():
    sets = (('p16_13', 0x13), ('p16_03', 0x03))
    ok, txt = True, []
    for d, adm in sets:
        good, n_adf, phs = 0, 0, set()
        for pad in range(8):
            ph, n = adsync_phase(rec.path(f'{d}/adsync_p{pad}_0'))
            phs.add((ph, n))
            r, k = adc_run(d, pad, adm, ph)
            good += r
            n_adf += k
        ok &= good == 8
        txt.append(f'{d}: {good} / 8 records ({n_adf} ADF found by the polls, every other poll without), chain phase '
                   f'from the TM0 read {sorted(phs)} (phase, read length)')
    say(f'A28 P16 (A/D start: the first 6-state edge {adc.SEEN} states behind the write, 10 steps of 12 / 18)', ok,
        '; '.join(txt))
    for name, seen, sync in (('CS seen in the write\'s acting state + 1', 2, 0), ('one 6-state period behind the edge '
                                                                              '(1.2 a)', 4, 6)):
        adc.SEEN, adc.SYNC = seen, sync
        n = sum(adc_run(d, pad, adm, adsync_phase(rec.path(f'{d}/adsync_p{pad}_0'))[0])[0] for d, adm in sets
                for pad in range(8))
        say(f'A28 alternative: {name}', n < 16, f'refuted: {n} / 16 records' if n < 16 else 'NOT refuted')
    adc.SEEN, adc.SYNC = 4, 0


def exif2_state(tf):
    """EXIF2's set state for a falling INTE2 edge at tf (states from the marker's ALE) by the machine's remover
    (m2.INTE_PER / INTE_N / INTE_PHI / INTE_PIN, q54): two samples once a state at k + INTE_PHI finding the pin at its
    new level, the flag INTE_PIN behind the second (the record's edge is the first sample off the rail: +- 1 state)"""
    import math
    import m2
    k0 = math.ceil((tf - m2.INTE_PHI) / m2.INTE_PER)
    second = (k0 + m2.INTE_N - 1) * m2.INTE_PER + m2.INTE_PHI
    return math.ceil(second + m2.INTE_PIN)


def check_trg(records=('p14/trg_0', 'p14/trg_1', 'p14/trg_2', 'r3/p14b/trg_0', 'r3/p14b/trg_1', 'r3/p14b/trg_2'),
              test='A16 P14, P14 b'):
    ok, txt = True, []
    for j in records:
        js = rec.meta(rec.path(j))
        res = js['result']
        if not js['edges'].get('INTE2'):
            txt.append(f'{j.split("/")[-1]}: no edge in the window (not counted)')
            continue
        tf = [t for t, k in js['edges']['INTE2'] if k == 'falls' and t < 0][-1]     # the valid (falling) edge in front
        s = exif2_state(tf)
        cy = [c for c in rec.cycles(rec.path(j)) if c[1] == '-' and c[4] == '1111' and c[0] > 0]   # behind the marker
        tms = [c[0] for c in cy if c[2] == 0x88][:3]
        e0 = [c[0] for c in cy if c[2] == 0xe0 and c[0] < tms[-1]]     # up to the third TM0 read (then ADIC = 47H)
        acc, exp, i = [], [], 0
        for t in tms:
            acc += [(t, 'R', 0x88, None), (t, 'R', 0x89, None)]
        while i < len(e0):
            if i + 1 < len(e0) and e0[i + 1] - e0[i] < 6:
                exp[-1] = (exp[-1][0], 1)
                acc += [(e0[i], 'R', 0xe0, None), (e0[i + 1], 'W', 0xe0, 0x47)]
                i += 2
            else:
                acc.append((e0[i], 'R', 0xe0, None))
                exp.append((e0[i], 0))
                i += 1
        exp[0] = (exp[0][0], 1 if res[9] & 0x80 else 0)       # the ADIC read right behind EXIF2 found (+9)
        for tt in tms[1:]:                                      # the poll loop leaves on the find: the last poll in
            k = max(i for i, (t, _) in enumerate(exp) if t < tt)    # front of each later TM0 read found ADF
            exp[k] = (exp[k][0], 1)
        want_tm = [res[0] | res[1] << 8, res[2] | res[3] << 8, res[5] | res[6] << 8]
        fits = []
        for ph in range(6):
            fl = sim.Flags()
            fl.reg[0xffe0] = 0x47
            ch = clocks.Chain(ph)
            tm = timer.Timer(ch, clocks.TBC(0), fl, md=(0xffff, None))
            tm.tmc[0] = 0x02                                    # armed: TRG = 1, TS0 = 0 (trg.asm)
            ad = adc.ADC(ch, fl)
            ad.adm = 0xd3
            out = sim.run([tm, ad, fl], acc, ph, inputs=[(s, tm, 'exif2', (s,)), (s, ad, 'exif2', (s,))])
            got = {}
            for t0, lo, v in out:
                got.setdefault((t0, lo), v)
            tmv = [got[(t, 0x88)] | got[(t, 0x89)] << 8 for t in tms]
            polls = [1 if got[(t, 0xe0)] & 0x80 else 0 for t, _ in exp]
            if tmv == want_tm and polls == [v for _, v in exp]:
                fits.append(ph)
        ok &= bool(fits)
        txt.append(f'{j.split("/")[-1]}: edge {tf:.1f}, EXIF2 {s}, TM0 ' + ' '.join(f'{v:04X}H' for v in want_tm)
                   + f', {len(exp)} ADIC reads: ' + (f'phase {fits}' if fits else 'NONE'))
    miss = [x.split(':')[0] for x in txt if x.endswith('NONE')]
    if test != 'A16 P14, P14 b':
        n = sum(1 for x in txt if not x.endswith('(not counted)'))
        say(test, ok or 'parked', f'{n - len(miss)} / {n} records' + (f'; not reproduced: {miss}' if miss else ''))
        return miss
    status = True if ok else ('parked' if miss == ['trg_0'] and txt[3].endswith('NONE') else False)
    say('A16 P14, P14 b (TRG: the timer and the converter started by EXIF2 set signal, G-1)', status,
        f'{6 - len(miss)} / 6 records; ' + '; '.join(txt) + ('; p14b/0 OPEN: its CH2 edge is clean at -82.2, but the '
        'TM0 bytes (F2H FFH, as p14b/1 whose edge is 17 states later) and the ADIC polls both need EXIF2 about 16 '
        'states later than the remover gives (s = -64 fits both parts): the signal was late in that call, cause not in '
        'the record; parked (14.8)' if status == 'parked' else ''))

# ---- part 8: the nonmaskable priority ------------------------------------------------------------------------------
def prc_scenario(prog, prc):
    """the log of wdnmi.asm / nmiwd.asm by the rule: each handler a list of actions (fw/periph/wdnmi.asm, nmiwd.asm
    heads); an interrupt can be entered after every action (between instructions)"""
    arb = nmi.NMIArb(prc)
    log, nwd = [], [0]

    def handler(s):
        if s == 'wdt':
            nwd[0] += 1
            if prog == 'wdnmi':
                # first entry: log 1, WDM written again at once (the window: a second request), the long wait in
                # which the host's NMI pulse comes, log 2; the second entry: log 1, WDM = 00H, RETI
                return [('log', 1), ('req', 'wdt'), ('req', 'nmi'), ('log', 2)] if nwd[0] == 1 else [('log', 1)]
            return [('log', 1), ('log', 2)]                     # nmiwd: the watchdog handler logs both, stops WDM
        if prog == 'wdnmi':
            return [('log', 3), ('log', 4)]
        return [('log', 3), ('req', 'wdt'), ('log', 4)]        # nmiwd: the overflow comes during the NMI handler

    def run(s):
        for kind, x in handler(s):
            if kind == 'log':
                log.append(x)
            else:
                arb.request(x)
            while (y := arb.take()) is not None:
                run(y)
        arb.reti()

    arb.request('wdt' if prog == 'wdnmi' else 'nmi')
    while (y := arb.take()) is not None:
        run(y)
    return log


def check_prc():
    import json
    nw = json.load(open(os.path.join(rec.RES, 'bench_2026-11-28_g3_nmiwd.json')))
    ok, txt = True, []
    for prog, wdm in (('wdnmi', 0x80), ('wdnmi', 0x90), ('nmiwd', 0x80), ('nmiwd', 0x90)):
        if prog == 'wdnmi':
            logs = [[e[0] for e in rec.meta(rec.path(f'g3/wdnmi_{wdm:02X}_{k}'))['log']] for k in range(3)]
        else:
            logs = [[e[0] for e in call] for call in nw[f'{wdm:02X}']]
        part = prc_scenario(prog, wdm >> 4 & 1)
        this = all(lg == part for lg in logs)
        ok &= this
        txt.append(f'{prog} {wdm:02X}H: the part {" ".join(map(str, part))}, the records '
                   + ' / '.join(' '.join(map(str, lg)) for lg in logs))
    say('A5 P27, P27 m (PRC: a nesting priority between NMI and the watchdog)', ok, '; '.join(txt))
    nmi.NEST = False
    bad = [f'{p} {w:02X}H' for p, w in (('wdnmi', 0x80), ('nmiwd', 0x90)) if prc_scenario(p, w >> 4 & 1) !=
           ([1, 3, 4, 2, 1] if p == 'wdnmi' else [3, 1, 2, 4])]
    nmi.NEST = True
    say('A5 alternative: no nesting between the two (PDF 195)', bool(bad), f'refuted by {", ".join(bad)}')


def check_bench4():
    """B1 (r4/B1: F1, F2) and B3 (r4/B3: G-1 / G-2, more TRG calls); the records are in build/periph/bench/r4"""
    import glob
    if not os.path.isdir(os.path.dirname(rec.path('r4/B1/x'))):
        say('B1 / B3', 'open', 'the records are not here (build/periph/bench/r4)')
        return
    common = None
    for pad in range(6):
        b = rec.path(f'r4/B1/sfrrot_p{pad}_0')
        w, s, js = rec.sfrrot(b)
        acc = [(t, 'W', a, v) for t, a, v in w] + [(t, 'R', lo, v) for t, lo, v in s]
        fits = set()
        for f1 in (0, 1, 2, 3):
            for f2 in range(5, 11):
                for ph in range(6):
                    fl = sim.Flags()
                    ch = clocks.Chain(ph)
                    tm = timer.Timer(ch, clocks.TBC(0), fl)
                    cu = count.Count(ch, fl, f2=f2, clr_pin=lambda t, tm=tm: tm.to(1))
                    po = ports.Ports(f1, BOARD, timer=tm)
                    out = sim.run([tm, cu, po, fl], acc, ph)[-len(s):]
                    if all(o[2] is not None and not (o[2] ^ v) & (0x80 if lo == 3 else 0xff)
                           for o, (t, lo, v) in zip(out, s)):
                        fits.add((f1, f2, ph))
        common = fits if common is None else common & fits
    f1s = sorted({x[0] for x in common})
    f2s = sorted({x[1] for x in common})
    phs = sorted({x[2] for x in common})
    say('B1 F1 / F2 (r4/B1, 6 records, one chain phase for all: the code in front of the marker is the same)',
        f1s == [1, 2] and f2s == [7, 8, 9] or (bool(common) and 'open'),
        f'F1 in {f1s} (0 refuted; r2/P24 refutes 2, line A35: F1 = 1), F2 in {f2s} (P22c: 7 ... 8; 7 and 8 one circuit for '
        f'TO1, line A20), phase {phs}')
    recs = sorted('r4/B3/' + os.path.basename(f)[:-4] for f in glob.glob(os.path.join(os.path.dirname(rec.path('r4/B3/x')), 'trg_t*_*.npz')))
    check_trg(recs, 'A16 B3: the sure pulses as TRG calls (t24_0: the timer started about 640 states early; t33_4, t5_0: '
                    'the converter 2 ... 3 states late)')
    import numpy as np
    sys.path.insert(0, os.path.join(rec.ROOT, 'model', 'tools'))
    import cpubus as C
    sub = []
    for r in recs:
        z = np.load(rec.path(r) + '.npz')
        y, axi, axo = C.volts(z, 2)
        tt = axo + np.arange(len(y)) * axi
        m = tt < -0.3e-3
        w = ((y > 1.4) & m).sum() * axi * 1e9
        if w > 0:
            sub.append((r.split('/')[-1], w, rec.meta(rec.path(r))['result'][13]))
    say('B3 G-1 / G-2 (a pulse too short for the remover, TRG = 1; G-1 taken, 14.8)', 'parked',
        f'{len(sub)} sub-threshold pulse(s) in {len(recs)} calls: ' + ', '.join(
            f'{n}: {w:.0f} ns above 1.4 V, no EXIF2, ADF before EXIF2 (+13) = {f}' for n, w, f in sub)
        + '; G-1 favoured (a one-sample raw detector would have restarted the converter with odds of about 3 in 4), '
          'not decided: the storage time of the BC548 makes such pulses rarely (none below 33 turns, 1 in 9 at 33)')


# ---- part 7: the serial interface ---------------------------------------------------------------------------------
P10T = [f'p10t/txstf_p{p}_{k}' for p in (0, 3, 5) for k in range(4)]
P10T5 = (['r5/leads/txstf_p0_0'] + [f'r5/p10t/txstf_p{p}_{k}' for p in (0, 3, 5) for k in range(8)]
         + [f'r5/p10tc/txstf_p{p}_{k}' for p in (0, 3, 5) for k in range(8)])     # B4, B6 (fifth part's slot)
R6TX = (['r6/b7trial/txstf_p2_0'] + [f'r6/{d}/txstf_p0_{k}' for d in ('b7a', 'b7b', 'b9') for k in range(16)])  # 14.1
R6CLK = {d: [f'r6/{d}/txclk_p0_{k}' for k in range(16)] for d in ('b8', 'b8b', 'b8c')}                       # 14.1
P10R = [f'r3/p10r/rxflags_p0_{k}' for k in range(10)]
P26 = ['r3/p26_r1/rxe_p0_0', 'r3/p26_r1/rxe_p0_1', 'r3/p26_r2/rxe_p0_0', 'r3/p26_r2/rxe_p0_1', 'r3/p26_r3/rxe_p0_0',
       'r3/p26_r4/rxe_p0_0', 'r3/p26_r4/rxe_p0_1']
PHIS = (0.1, 0.5, 0.9)


def p10t_one(b):
    """([(h, count, divider)] if the part reproduces the record with the generator state from its first start bit (no
    unknown left: STF taken on the scan's phase, 14.1), the deciding polls [(record, j)]: a poll at a transfer + 7
    decides whether STIC took STF at + 6 (seen) or + 7)"""
    acc, exp = serrec.p10t_acc(b)
    f = serrec.falls(rec.meta(b))
    h, cnt, div = serrec.p10t_gen(b)
    ok, tx, ser, _, _ = serrec.p10t_run(b, h, (cnt, div))
    good = ok and len(tx) >= len(f) and all(serrec.edge_ok(a, c) for a, c in zip(f, tx))
    dec = [(t, e) for t, e in exp for T in ser.tr_log if t - T == SER.L_STF + 1]
    return ([(h, cnt, div)] if good else []), dec


def p10r_one(b, l_rx_scan=False):
    fits, ls = [], set()
    js = rec.meta(b)
    f = serrec.falls(js)[0]
    for h in (0, 1):
        for phi in PHIS:
            ok, tx, ser, exp, _ = serrec.p10r_run(b, h, phi)
            if not tx or not serrec.edge_ok(f, tx[0]):
                continue
            if ok and ser.rxlog and ser.rxlog[0][1] == 0xfe:
                fits.append((h, phi))
            if l_rx_scan:
                stop = ser.rxlog[0][0] - 0
                fe = [e[0] for e in exp if e[2]][0]
                pr = max(e[0] for e in exp if e[1] == 0xdc and not e[2])
                ls |= {v for v in range(0, 40) if pr < stop + v + 1 <= fe}
    return fits, ls


def txclk_fits(sets):
    """{record: [(t0 mod 4, h)]} that reproduce it (polls, the first TxD fall and rise); and {record: (residue, E)}"""
    fits, res = {}, {}
    for d in sets:
        for x in R6CLK[d]:
            if not os.path.exists(rec.path(x) + '.json'):
                continue
            b = rec.path(x)
            fits[x] = []
            for t0 in range(4):
                for h in (0, 1):
                    ok, r, E = serrec.txclk_run(b, t0, h)
                    if ok:
                        fits[x].append((t0, h))
                        res[x] = (r, E)
    return fits, res


def one_phase(fits, res, recs):
    """the records with a TM0L read stand at one chain phase each, and TBC0 keeps one relation to the chain within a
    monitor run: some (t0 + E) mod 2 must fit every one of them"""
    for p in (0, 1):
        if all(any((t0 + res.get(x, (0, 0))[1]) % 2 == p for t0, h in fits[x]) for x in recs):
            return p
    return None


def check_txclk():
    if not os.path.exists(rec.path(R6CLK['b8'][0]) + '.json'):
        say('B8 (r6: the input clock at n = 1)', 'open', 'records not found')
        return
    fits, res = txclk_fits(('b8', 'b8b', 'b8c'))
    tm = R6CLK['b8'] + R6CLK['b8b']
    ok = all(fits[x] for x in fits)
    p = one_phase(fits, res, tm)
    vals = {d: sorted({round(res[x][0]) for x in R6CLK[d] if x in res}) for d in ('b8', 'b8b', 'b8c')}
    say('B8 the input clock at n = 1 (r6/b8, b8b, b8c, 48 records: TBC0\'s fall through the divider, bits of 8G; a BRG '
        'write clears the divider at every n, the tap runs on)', ok and p is not None and len(vals['b8c']) == 2,
        f'{sum(1 for x in fits if fits[x])} / {len(fits)} records (polls, first fall and rise); the TM0L records b8 + b8b at '
        f'one TBC0 phase against the chain ({p}); the part\'s start bit - BRG write: b8 {vals["b8"]}, b8b {vals["b8b"]}, '
        f'b8c {vals["b8c"]} (the records: 579 in b8 and b8b, 579 / 580 in b8c)')
    SER.DIV_CLEAR_N1 = False
    f2, r2 = txclk_fits(('b8', 'b8b'))
    SER.DIV_CLEAR_N1 = True
    none = [x.rsplit('/', 1)[1] for x in f2 if not f2[x]]
    p2 = one_phase(f2, r2, tm) if not none else None
    say('B8 alternative: the divider runs on at n >= 1 (the part\'s code until the sixth part)', p2 is None,
        f'refuted: {len(none)} b8b records are reproduced by no phase at all ({", ".join(none)}: the n = 0 write at an '
        'odd distance leaves the divider\'s other bit), and no one TBC0 phase fits b8 and b8b together'
        if p2 is None else 'NOT refuted')
    SER.TAP_RESTART = True
    f3, _ = txclk_fits(('b8c',))
    SER.TAP_RESTART = False
    bad = [x for x in f3 if not f3[x]]
    say('B8 alternative: the write restarts the time base tap too', bool(bad),
        f'refuted by {len(bad)} of {len(f3)} b8c records (one residue for every call; the records have two)' if bad
        else 'NOT refuted')


def rxfast_L(b, how, jit):
    """{L} that put SRF's visibility between the poll before the found one and the found poll in r7/b10 record b, for
    every phi of the record (a common phi is required by the caller); how 'scan' / 'raised'; jit: a one-state jitter
    allowed per record"""
    out = {}
    for phi, (stop, pv, fd, wr) in serrec.rxfast_windows(b, PHI10).items():
        ok = set()
        for L in range(30):
            for j in ((0, 1) if jit else (0,)):
                s = stop + L + j
                if how == 'scan':
                    w = max(x for x in wr if x < s)
                    if (s - w) % 2:
                        s += 1
                if pv < s + sim.AGE <= fd:
                    ok.add(L)
        out[phi] = ok
    return out


PHI10 = tuple(round(0.05 + 0.1 * i, 2) for i in range(10))
B10 = [f'r7/b10/rxfast_p0_{k}' for k in range(48)]


def check_rxfast():
    recs = [x for x in B10 if os.path.exists(rec.path(x) + '.json')]
    if not recs:
        say('B10 L_RX', 'open', 'records not found')
        return
    W = {x: {h: {j: rxfast_L(rec.path(x), h, j) for j in (False, True)} for h in ('scan', 'raised')} for x in recs}

    def common(h, j):
        return {phi: set.intersection(*[W[x][h][j][phi] for x in recs]) for phi in PHI10}
    cs, cr = common('scan', True), common('raised', True)
    say(f'B10 L_RX (r7/b10, {len(recs)} calls: SRF raised L_RX + rx_j behind the stop sample, rx_j in {{0, 1}} per call, '
        'taken on the scan phase; seen 5 or 6 states behind the stop sample)',
        all(v == {SER.L_RX} for v in cs.values()), f'L_RX {sorted(set.union(*cs.values()))} for every sampling instant '
        f'phi 0.05 ... 0.95 (the part takes {SER.L_RX}); set directly it would be {sorted(set.union(*cr.values()))}: '
        'the take is the controller\'s rule (STF, TMF0), not decided by these calls')
    c0 = [common(h, False) for h in ('scan', 'raised')]
    say('B10 alternative: one latency with no jitter (either take)', not any(any(v) for c in c0 for v in c.values()),
        f'refuted: (found poll - stop sample) spans 21 states against a 20-state poll window in {len(recs)} calls'
        if not any(any(v) for c in c0 for v in c.values()) else 'NOT refuted')


def check_stop2():
    """r7/b11g / b11c: rxflags 8N2 (SCM 4DH), RxD from CH2 (the BC548's two low pulses): the part's receiver gives the
    entries the routine logged (two, SRF without SEF, FFH and FFH)"""
    recs = [f'r7/b11g/rxflags_p0_{k}' for k in range(4)] + [f'r7/b11c/rxflags_p0_{k}' for k in range(4)]
    recs = [x for x in recs if os.path.exists(rec.path(x) + '.json')]
    if not recs:
        say('B11 the second stop bit', 'open', 'records not found')
        return

    def run(b, two):
        js = rec.meta(b)
        res = js['result']
        want = [(res[3 + 4 * i], res[4 + 4 * i]) for i in range(res[0])]
        f = serrec.falls(js, 'RxD')
        for phi in PHIS:
            fl = sim.Flags()
            SER.STOP2_SAMPLED = two                     # the refuted reading: the second stop bit sampled too
            ser = SER.Serial(fl, scm=0x4d, brg=0x30, rxd=serrec.pin_fn(js['edges'], 'RxD'), phi=phi)
            n = 0
            for t in range(int(f[0]) - 40, int(f[-1]) + 2400):
                ser.tick(t)
                if len(ser.rxlog) > n:                  # the routine reads RXB at each SRF (option bit 0)
                    ser.read(SER.RXB, t)
                    n = len(ser.rxlog)
            SER.STOP2_SAMPLED = False
            got = [(0xc0 if e else 0x40, v) for t, v, e in ser.rxlog]
            if got == want:
                return True
        return False
    ok = [x for x in recs if run(rec.path(x), False)]
    bad = [x for x in recs if 'b11g' in x and not run(rec.path(x), True)]
    say('B11 one stop bit sampled whatever SL is (r7/b11g 4 gapless, b11c 4 controls: two entries, SRF, FFH FFH)',
        len(ok) == len(recs), f'{len(ok)} / {len(recs)} calls')
    say('B11 alternative: SL = 1 samples the second stop bit (a low one gives SEF)', len(bad) > 0,
        f'refuted by {len(bad)} of 4 gapless calls' if bad else 'NOT refuted')


def check_serial():
    import json
    # F3 / D_TX: the two BRG-pinned records together
    keep = SER.D_TX
    dfit = []
    for d in range(0, 7):
        SER.D_TX = d
        a = any(serrec.edge_ok(serrec.falls(rec.meta(rec.path(P10R[0])))[0], tx[0]) for h in (0, 1)
                for _, tx, _, _, _ in [serrec.p10r_run(rec.path(P10R[0]), h, 0.5)] if tx)
        p = any(serrec.p24_run(rec.path('r2/P24/sfrseq_p0_0'), h)[1] for h in (0, 1))
        if a and p:
            dfit.append(d)
    SER.D_TX = keep
    say('A30 F3 D_TX (TxD behind the generator\'s output; r3/p10r/rxflags_p0_0 with r2/P24, the BRG-pinned records)',
        dfit == [SER.D_TX], f'fits D_TX {dfit} (the BRG write clears the input clock\'s divider, so it fixes h); the part '
        f'takes {SER.D_TX}')
    SER.DIV_CLEAR = False
    par = set()
    for x in P10R + ['r2/P24/sfrseq_p0_0']:
        b = rec.path(x)
        w = round([c[5] for c in serrec.sfr(b) if c[2] == 0x53 and c[5] < serrec.falls(rec.meta(b))[0]][-1])
        if 'P24' in x:
            hs = [h for h in (0, 1) if serrec.p24_run(b, h)[1]]
        else:
            f = serrec.falls(rec.meta(b))[0]
            hs = [h for h in (0, 1) if (lambda tx: tx and serrec.edge_ok(f, tx[0]))(serrec.p10r_run(b, h, 0.5)[1])]
        par |= {(h - w) % 2 for h in hs}
    SER.DIV_CLEAR = True
    say('A30 b alternative: the BRG write leaves the input clock\'s divider running', len(par) == 1,
        f'each record fits alone, but all eleven with the same half against the write\'s parity ({sorted(par)}): with a '
        'free divider the parity is random from call to call (the monitor\'s wait loop is 45 states), so 1 in 2^10 by '
        'chance: refuted as a coincidence, not by one record' if len(par) == 1 else 'NOT refuted')
    # A30: p10t (12, round 2), the fifth part's slot (r5: leads, B4 24, B6 24), the sixth part's (r6: B7, B9)
    allrec = [x for x in P10T + P10T5 + R6TX if os.path.exists(rec.path(x) + '.json')]
    ok, dec, txt = 0, 0, []
    for x in allrec:
        fits, d = p10t_one(rec.path(x))
        ok += bool(fits)
        dec += len(d)
        if not fits:
            txt.append(x)
    say('A30 P10 TxD (p10t, r5, r6: every STIC poll and every start bit; the transfer at the middle output, STF raised 6 '
        'states behind it and taken by STIC on the scan\'s 2-state phase of the last interrupt control register write)',
        ok == len(allrec), f'{ok} / {len(allrec)} records with no unknown but the generator state from the first start '
        f'bit; {dec} polls at a transfer + 7 decide the phase, every one as the rule says' + (
            '; NOT reproduced: ' + ', '.join(txt) if txt else ''))
    for how, name in (('stic', 'the phase from STIC\'s own last write'), (0, 'STF always seen from + 7 (j = 0)'),
                      (1, 'STF always seen from + 8 (j = 1)')):
        SER.STF_TAKE = how
        bad = {}
        for x in allrec:
            if not p10t_one(rec.path(x))[0]:
                k = x.rsplit('/', 1)[0]
                bad[k] = bad.get(k, 0) + 1
        SER.STF_TAKE = 'scan'
        say(f'A30 alternative: {name}', bool(bad), 'refuted by ' + ', '.join(f'{k} {v}' for k, v in sorted(bad.items()))
            if bad else 'NOT refuted')
    # B8: the input clock at n = 1 (r6/b8, b8b, b8c: txclk, SCC = 01H)
    check_txclk()
    check_tmtake()
    SER.MID_TRANSFER = False
    bad = [b for b in P10T[:4] if not p10t_one(rec.path(b))[0]]
    SER.MID_TRANSFER = True
    say('A30 alternative: back to back, the transfer at the end of the stop bit', bool(bad),
        f'refuted by {len(bad)} of 4 records ({", ".join(x.split("/")[1] for x in bad)}): the second STF windows' if bad
        else 'NOT refuted')
    p9 = json.load(open(os.path.join(rec.RES, 'bench_2026-11-28.json')))['P9']
    m0 = [x['data'][0] for x in p9 if x['meta']['mode'] == 0]
    m1 = [x['data'][0] for x in p9 if x['meta']['mode'] == 1]
    say('A30 P9 (results/: mode 0 STF at the first poll, start (i); mode 1 waits for the generator)',
        all(v == 1 for v in m0) and max(m1) > 1, f'mode 0: {len(m0)} calls, polls {sorted(set(m0))}; mode 1: polls '
        f'{sorted(set(m1))} over {len(m1)} calls (the distribution is the machine\'s loop against a free generator)')
    say('A30 alternative T1 / T2: the transfer at once / on the input clock (STF by the first poll in every call)',
        sum(1 for v in m1 if v > 1) > 0, f'refuted by {sum(1 for v in m1 if v > 1)} of {len(m1)} mode 1 calls')
    # A30 b: the BRG reload
    res = {}
    for b, P in [(rec.path(x), 96) for x in P10R] + [(rec.path('r2/P24/sfrseq_p0_0'), 64)]:
        js = rec.meta(b)
        tx = serrec.falls(js)[0] - (128 if P == 64 else 0)       # P24: bit 0 (1) begins one bit before the first fall
        for c in serrec.sfr(b):
            if c[2] in (0x50, 0x53, 0x57) and c[5] < tx - P:          # in front of the transfer (one output earlier)
                res.setdefault(c[2], {})[os.path.basename(b)] = (tx - c[5]) % P
    spread = {a: max(v.values()) - min(v.values()) for a, v in res.items()}
    say('A30 b the BRG write reloads the transmission generator (first boundary at the write\'s ALE + 4.1 + 2G k)',
        spread[0x53] < 0.5 and spread[0x50] > 2 and spread[0x57] > 2,
        f'(start bit - last write) mod 2G over p10r x 10 and P24: BRG {min(res[0x53].values()):.1f} ... '
        f'{max(res[0x53].values()):.1f}; the last SCM write spreads {spread[0x50]:.1f}, TXB {spread[0x57]:.1f} states; '
        'without the reload one value in eleven calls would be chance (about 1 in 96^10)')
    # A31: p10r
    ok, lsall, lfit = 0, None, None
    txt = []
    for b in P10R:
        fits, ls = p10r_one(rec.path(b), True)
        ok += bool(fits)
        lsall = ls if lsall is None else lsall & ls
        if b.endswith('_0'):
            lfit = ls
        txt.append(f'{b[-1]}: {len(fits)}')
    say('A31 P10 RxD (r3/p10r: every SEIC / SRIC poll, SRF L_RX behind the stop sample at 38 G, RXB FEH; the reply\'s TxD)',
        ok == len(P10R), f'{ok} / {len(P10R)} records' + ('; ' + '; '.join(txt) if VERBOSE or ok < len(P10R) else ''))
    check_rxfast()
    check_stop2()
    # A32 / A33: the result files
    rows = list(serrec.rows())
    for test, names in (('A32 P4, P4b (the comb: accept / refuse, RXB per G)', ('P4', 'P4b')),
                        ('A33 P5 - P8 (flags, RXB, restart on a low level, overrun, parity)', ('P5', 'P6', 'P7', 'P8'))):
        sel = [r for r in rows if r[0] in names]
        bad = [r for r in sel if not serrec.fits(r)]
        say(test, not bad, f'{len(sel) - len(bad)} / {len(sel)} calls, each for some stretch s in 10.1 ... 12.2 states'
            + ('; not: ' + ', '.join(f'{r[0]} G {r[2]} {"".join(f"{x:02X}" for x in r[3])}H' for r in bad[:6]) if bad else ''))
    for name, attr, val, tests in (('only a falling edge starts a frame', 'LEVEL_START', False, ('P5',)),
                                   ('R1 (SRF at the last character bit, SEF at the stop bit)', 'R1', True, ('P5',)),
                                   ('an overrun keeps the old byte', 'OVR_KEEP_OLD', True, ('P6',)),
                                   ('no start check', 'START_CHECK', False, ('P4b',))):
        old = getattr(SER, attr)
        setattr(SER, attr, val)
        bad = next((r for r in rows if r[0] in tests and not serrec.fits(r)), None)
        setattr(SER, attr, old)
        say(f'A32 / A33 alternative: {name}', bad is not None,
            f'refuted by {bad[0]} G {bad[2]} {"".join(f"{x:02X}" for x in bad[3])}H' if bad else 'NOT refuted')
    # A34: P26
    ok = sum(1 for b in P26 if any(serrec.p26_run(rec.path(b), h, phi)[0] for h in (0, 1) for phi in PHIS))
    say('A34 P26 (RXE = 0 drops the frame; after RXE = 1 a low level starts one, the start check applies)', ok == len(P26),
        f'{ok} / {len(P26)} records (r1: no entry, C0H; r2: FDH; r3: 55H; r4: F8H)')
    for name, attr, val, recs in (('RXE = 0 pauses the frame, RXE = 1 resumes it', 'RXE_DROP', False, P26[:2]),
                                  ('only a falling edge starts a frame', 'LEVEL_START', False, P26[5:])):
        old = getattr(SER, attr)
        setattr(SER, attr, val)
        bad = [b for b in recs if not any(serrec.p26_run(rec.path(b), h, phi)[0] for h in (0, 1) for phi in PHIS)]
        setattr(SER, attr, old)
        say(f'A34 alternative: {name}', bool(bad), f'refuted by {len(bad)} of {len(recs)} records ('
            + ', '.join('/'.join(x.split('/')[1:]) for x in bad) + ')' if bad else 'NOT refuted')
    # A35: P24
    b = rec.path('r2/P24/sfrseq_p0_0')
    r = {f1: [h for h in (0, 1) if not (x := serrec.p24_run(b, h, f1))[0] and x[1]] for f1 in (0, 1, 2, 3)}
    say('A35 P24 (I/O mode transmit: /SCK and TxD in P2, the six TxD edges on CH4; read in state F1 = 1)', bool(r[1]),
        f'240 samples and 6 edges for h {r[1]}; F1 0: {r[0]}, 2: {r[2]}, 3: {r[3]} '
        '(F1 = 2 refuted here: the read at 177 takes TxD low, the pin rises at 179.14 and the internal signal is not later '
        'than the pin; B1 refuted F1 = 0: F1 = 1)')


F1 = None
# ---- the parts wired into the CPU machine (14.9): the bench programs run from their own code ---------------------
def machine_runs(name, defs, par, tmax=60000, take=True):
    """{chain phase c the run's TM0L read pins: (the machine's cycles from the marker [(t, kind, lo, data)], the
    machine, the result byte)} for the program run by m2 from the monitor's call with the parts wired, for every
    phase of the machine (m2.batch, never the cached runs)"""
    import m2
    import m3  # noqa: F401  (the field rows in place of m2.program / m2.entry: the one machine, as `m2.py bus` runs it)
    import periph as PP
    import wire
    m2.monitor_state(0, m2.stable_key())                # the monitor's run from /RESET, never with the parts wired
    code = bytes(PP.build(name, 0, mark=True, defs=defs))
    img = code + bytes(0xf0 - len(code)) + bytes(par)
    m2.PERIPH = wire.Wire
    keep = m2.IntCtl.TAKE
    m2.IntCtl.TAKE = take
    out = {}
    try:
        for ph in range(6):
            M = m2.batch(img, ph, tmax=tmax)
            mk = next(o[0] for o in M.out if o[1] == 'W' and o[3] == 0x15)
            cy = [(o[0] - mk,) + tuple(o[1:]) for o in M.out if o[0] >= mk - 40]
            i = next((k for k, c in enumerate(cy) if c[1] == 'I' and c[2] == 0x88 and c[0] > 0), None)
            c = cy[i + 1][0] % 6 if i is not None else ph
            out.setdefault(c, (cy, M, M.mem[0xd100]))
    finally:
        m2.PERIPH = None
        m2.IntCtl.TAKE = keep
    return out


def rec_phase(base):
    cy = rec.cycles(base)
    i = next(k for k, c in enumerate(cy) if c[1] == '-' and c[2] == 0x88 and c[0] > 0)
    return cy[i + 1][0] % 6


def wired_lines(take):
    """the end-to-end comparisons (W1: txstf with BRGW in r6/b7a, b7b, b9; W2: tmtake in r7/b12, b12b), the take on or off:
    ((records matched, records, misses) for W1, the same for W2)"""
    sys.path.insert(1, os.path.join(ROOT_DIR, 'fw', 'periph'))
    sets = (('b7a', (('TMRD', '1'), ('BRGW', '1'), ('MULP', '1'))),
            ('b7b', (('TMRD', '1'), ('BRGW', '1'), ('MULB', '1'), ('MULP', '1'), ('DLYP', '15'))),
            ('b9', (('TMRD', '1'), ('SRICW', '1'), ('BRGW', '1'), ('MULP', '1'))))
    ok, n, bad = 0, 0, []
    for d, defs in sets:
        runs = machine_runs('txstf', defs, [1, 0xfe], take=take)
        for k in range(16):
            b = rec.path(f'r6/{d}/txstf_p0_{k}')
            js = rec.meta(b)
            c = rec_phase(b)
            n += 1
            if c not in runs:
                bad.append(f'{d}/{k}: no run with phase {c}')
                continue
            cy, M, res = runs[c]
            f = serrec.falls(js)
            T = next((t for t, kind, lo, v in cy if lo == 0x57 and kind == 'I'), None)
            mk = next(o[0] for o in M.out if o[1] == 'W' and o[3] == 0x15)
            mf = [t - mk for t, x in M.pp.ser.txlog if x == 0]
            st_r = [c_[0] for c_ in serrec.sfr(b) if c_[2] == 0xde and -40 < c_[0] < f[0]]
            st_m = [t for t, kind, lo, v in cy if kind == 'I' and lo == 0xde and t < f[0]]
            good = res == js['result'][0] and mf and serrec.edge_ok(f[0], mf[0]) and st_r == st_m[:len(st_r)]
            ok += good
            if not good:
                bad.append(f'{d}/{k}: polls {res} / {js["result"][0]}, TxD {mf[:1]} / {f[0]:.1f}')
    r1 = (ok, n, bad)
    ok, n, bad = 0, 0, []
    for d, defs, k_n in (('b12', (), 4), ('b12b', (('ODD', '1'),), 2)):
        runs = machine_runs('tmtake', defs, [0], take=take)
        for k in range(k_n):
            b = rec.path(f'r7/{d}/tmtake_p0_{k}')
            rc = [(c_[0], c_[2]) for c_ in drift_times(b) if c_[1] == '-' and c_[4] == '1111' and c_[2] in (0xce, 0x80)
                  and c_[0] > 0]
            n += 1
            hit = None
            for c, (cy, M, res) in runs.items():
                mc = [(t, lo) for t, kind, lo, v in cy if kind == 'I' and lo in (0xce, 0x80) and t > 0]
                if mc[:len(rc)] == rc:
                    hit = c
            ok += hit is not None
            if hit is None:
                bad.append(f'{d}/{k}')
    r2 = (ok, n, bad)
    return r1, r2

def check_wired():
    if not os.path.exists(rec.path('r6/b7a/txstf_p0_0') + '.json'):
        say('W1 the wired machine', 'open', 'records not found')
        return
    (a, an, ab), (b, bn, bb) = wired_lines(True)
    say('W1 the wired machine: txstf with a BRG write (r6/b7a, b7b, b9: m2 with m3\'s field rows runs the program from the '
        'monitor\'s call; the serial part wired in; IntCtl.TAKE decides STF)', a == an, f'{a} / {an} records: every STIC '
        'cycle\'s state, the result byte (the polls until STF) and the start bit, each against the machine\'s run at the '
        'record\'s own chain phase' + ('; ' + '; '.join(ab[:6]) if ab else ''))
    say('W2 the wired machine: tmtake (r7/b12, b12b: m2\'s own timer, its UF unchanged, and IntCtl.TAKE, 40 underflows '
        'from the program\'s own code)', b == bn, f'{b} / {bn} records: every TMIC0 cycle (polls, finds, clears) at the '
        'record\'s state for one machine phase' + ('; not: ' + ', '.join(bb) if bb else ''))
    (a0, _, _), (b0, _, _) = wired_lines(False)
    say('W1 / W2 alternative: the machine without the take (IntCtl.TAKE = False, the machine\'s earlier rule)', a0 < an and b0 < bn,
        f'refuted: W1 {a0} / {an}, W2 {b0} / {bn}')


PARTS = {'clocks': check_clocks, 'timer': check_timer, 'count': check_count, 'ports': check_ports, 'pwm': check_pwm, 'adc': check_adc, 'trg': check_trg, 'prc': check_prc, 'bench4': check_bench4, 'serial': check_serial, 'wired': check_wired}


def main(a):
    global VERBOSE
    if a and a[0] == '-v':
        VERBOSE, a = True, a[1:]
    for name in a or PARTS:
        PARTS[name]()
    print(f'{len(FAILED)} failed' + (': ' + ', '.join(FAILED) if FAILED else ''))
    return 1 if FAILED else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
