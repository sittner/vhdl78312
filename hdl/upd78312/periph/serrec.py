# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replays of the serial part (the expected numbers were written down before the records were taken): the bus records p10t (txstf, TxD on CH4), r3/p10r (rxflags, RxD on D11, TxD on CH4), r2/P24 (sfrseq in
I/O mode, P2 sampled, TxD on CH4), r3/p26_* (rxe, RxD on D11); and the result files P4 - P8 (rxflags without a bus
capture), replayed on the stimulus the bench interface sent, with the opto-coupler's stretch s per call (a board input,
10.1 ... 12.2 states: r3/p10r) and the receiver's sampling instant against the stimulus (delta, 0 ... 2 states: the
input clock's half and the pin's phase)."""
import bisect
import json
import os
import rec
import sim
import serial as S
import ports

TOL = (-0.2, 0.7)       # a TxD edge in the record against the part's state: the first pod / analog sample off the rail


def sfr(base):
    return [c for c in rec.cycles(base) if c[1] == '-' and c[4] == '1111']


def pin_fn(edges, name, start=1):
    ev = sorted((t, 0 if k == 'falls' else 1) for t, k in edges.get(name, []))
    ts = [t for t, _ in ev]

    def f(t):
        i = bisect.bisect_right(ts, t)
        return ev[i - 1][1] if i else start
    return f


def falls(js, name='TxD'):
    return [t for t, k in js['edges'].get(name, []) if k == 'falls']


def edge_ok(rec_t, model_t):
    return TOL[0] <= rec_t - model_t < TOL[1]


# ---- r3/p10r: rxflags with RxD on D11, the monitor's reply on TxD ------------------------------------------------
def p10r_acc(base):
    cy = sfr(base)
    js = rec.meta(base)
    t_rx = falls(js, 'RxD')[0]
    acc, exp = [], []
    t_from = t_rx - 200
    before = [c for c in cy if t_from < c[0] < 0 and c[2] in (0xda, 0xdc)]
    found = [c for c in before if c[2] == 0xdc][-1][0]
    for c in before:
        acc.append((c[0], 'R', c[2], None))
        exp.append((c[0], c[2], 1 if c[0] == found else 0))
    after = [c for c in cy if c[0] > 0 and c[2] in (0x50, 0x53, 0x56, 0x57)]
    scm_vals = iter([0x09, 0x49] + [0xc9, 0x49] * 20)
    i = 0
    while i < len(after):
        c = after[i]
        if c[2] == 0x50:
            if i + 1 < len(after) and after[i + 1][2] == 0x50 and after[i + 1][0] - c[0] <= 4:
                acc.append((after[i + 1][0], 'W', 0x50, next(scm_vals)))   # a bit instruction: the write is the second
                i += 2
                continue
            acc.append((c[0], 'W', 0x50, next(scm_vals)))
        elif c[2] == 0x53:
            acc.append((c[0], 'W', 0x53, 0x30))
        elif c[2] == 0x56:
            acc.append((c[0], 'R', 0x56, None))
        elif c[2] == 0x57:
            acc.append((c[0], 'W', 0x57, 0xfe))
        i += 1
    return acc, exp, js, t_from


def p10r_run(base, h, phi):
    acc, exp, js, t_from = p10r_acc(base)
    fl = sim.Flags()
    ser = S.Serial(fl, scm=0x49, brg=0x30, rxd=pin_fn(js['edges'], 'RxD'), phi=phi, h=h)
    t_end = falls(js)[0] + 10
    out = sim.run([ser, fl], acc, 0, t_end=round(t_end))
    reads = {t0: v for t0, lo, v in out if lo in (0xda, 0xdc)}
    flags_ok = all(((reads[t] >> 7) & 1) == e for t, lo, e in exp)
    tx = [t for t, x in ser.txlog if x == 0]
    return flags_ok, tx, ser, exp, js


# ---- p10t: txstf mode 1 with TxD on CH4 ------------------------------------------------------------------------
def p10t_acc(base):
    cy = sfr(base)
    acc, exp, prev = [], [], None
    for c in cy:
        if c[2] == 0x57 and c[0] > 0:
            acc.append((c[0], 'W', 0x57, 0xfe))
        elif c[2] == 0x53 and c[0] > 0:
            acc.append((c[0], 'W', 0x53, 0x30))         # BRGW (r6/b7a, b7b, b9): the reload
        elif c[2] == 0xdc and c[0] > 0:
            acc.append((c[0], 'W', 0xdc, 0x40))         # SRICW (r6/b9): MOV SRIC,#40H
        elif c[2] == 0xde and c[0] > -40:
            if prev is not None and c[0] - prev < 25 or c[0] < 0:
                acc.append((c[0], 'W', 0xde, 0x40))
                if exp and c[0] > 0:
                    exp[-1] = (exp[-1][0], 1)
            else:
                acc.append((c[0], 'R', 0xde, None))
                exp.append((c[0], 0))
            prev = c[0]
    return acc, exp


def p10t_run(base, h, gen):
    acc, exp = p10t_acc(base)
    js = rec.meta(base)
    fl = sim.Flags()
    ser = S.Serial(fl, scm=0xc9, brg=0x30, gen=gen, h=h)
    t_s = min(t for t, _, _, _ in acc) - 5
    out = sim.run([ser, fl], acc, 0, t_end=max(t for t, _, _, _ in acc) + 2, inputs=[(t_s, ser, 'txd', ())])
    reads = {t0: v for t0, lo, v in out if lo == 0xde}
    polls = [(reads[t] >> 7) & 1 for t, _ in exp]
    tx = [t for t, x in ser.txlog if x == 0]
    return polls == [e for _, e in exp], tx, ser, exp, js


def p10t_gen(base):
    """the generator state at the run's first state (h, count, divider) that puts the first start bit on the record's
    TxD fall: the boundary output B = the fall's state - D_TX, the outputs every 2G = 96 states before it"""
    acc, _ = p10t_acc(base)
    t_s = min(t for t, _, _, _ in acc) - 5
    s = falls(rec.meta(base))[0]
    B = int(s - TOL[0]) - S.D_TX                        # the state whose edge is s (s - state in -0.2 ... +0.7)
    h = B % 2
    N = B - 96 * ((B - t_s) // 96)                      # the first output at or after t_s
    e1 = t_s if (t_s - h) % 2 == 0 else t_s + 1
    cnt = (N - e1) // 2 + 1
    div = 1 if (B - N) % 192 == 0 else 0
    return h, cnt, div


def p10t_fits(base):
    js = rec.meta(base)
    f = falls(js)
    out = []
    for h in (0, 1):
        for div in (0, 1):
            for cnt in range(1, 49):
                ok, tx, ser, exp, _ = p10t_run(base, h, (cnt, div))
                if ok and len(tx) >= len(f) and all(edge_ok(a, b) for a, b in zip(f, tx)):
                    out.append((h, cnt, div))
    return out


# ---- r6/b8, b8b, b8c: txclk, SCC = 01H (sixth part, 14.1) ---------------------------------------------------------
def txclk_acc(base):
    """the STIC writes (in front of the marker) and polls / clear, the BRG write at n = 0 in front of the marker (b8b),
    the SCC and BRG writes and the TXB write behind it; up to the first TxD rise. Also E, the state behind the TM0L read
    (the 6-state edge; None without TMRD)"""
    cy = rec.cycles(base)
    js = rec.meta(base)
    t_end = [t for t, k in js['edges']['TxD'] if k == 'rises'][0] + 5
    acc, exp, prev = [], [], None
    sccs = iter([0x01, 0x00])
    for c in sfr(base):
        if c[0] < -40 or c[0] > t_end:
            continue
        if c[2] == 0x52 and c[0] > 0:
            acc.append((c[0], 'W', 0x52, next(sccs)))
        elif c[2] == 0x53:
            acc.append((c[0], 'W', 0x53, 0x30))
        elif c[2] == 0x57 and c[0] > 0:
            acc.append((c[0], 'W', 0x57, 0xfe))
        elif c[2] == 0xde:
            if c[0] < 0 or prev is not None and c[0] - prev < 25:
                acc.append((c[0], 'W', 0xde, 0x40))
                if exp and c[0] > 0:
                    exp[-1] = (exp[-1][0], 1)
            else:
                acc.append((c[0], 'R', 0xde, None))
                exp.append((c[0], 0))
            prev = c[0]
    i = [k for k, c in enumerate(cy) if c[1] == '-' and c[2] == 0x88 and c[0] > 0]
    E = cy[i[0] + 1][0] if i else None
    return acc, exp, E, t_end


def txclk_run(base, t0, h):
    """(polls as recorded, first fall and rise as recorded, the part's first fall - the BRG write under test)"""
    import clocks
    acc, exp, E, t_end = txclk_acc(base)
    js = rec.meta(base)
    fl = sim.Flags()
    ser = S.Serial(fl, tbc=clocks.TBC(t0), scm=0xc9, scc=0, brg=0x30, h=h, gen=(30, 0))
    t_s = min(t for t, _, _, _ in acc) - 5
    out = sim.run([ser, fl], acc, 0, t_end=round(t_end), inputs=[(t_s, ser, 'txd', ())])
    reads = {t: v for t, lo, v in out if lo == 0xde}
    polls = [(reads[t] >> 7) & 1 for t, _ in exp] == [e for _, e in exp]
    f = falls(js)[0]
    r = [t for t, k in js['edges']['TxD'] if k == 'rises'][0]
    mf = [t for t, x in ser.txlog if x == 0]
    mr = [t for t, x in ser.txlog if x == 1]
    edges = bool(mf) and bool(mr) and edge_ok(f, mf[0]) and edge_ok(r, mr[0])
    bw = [t for t, w, lo, v in acc if lo == 0x53 and t > 0][0]
    return polls and edges, (mf[0] - bw) if mf else None, E


# ---- r7/b10: rxfast, L_RX and SRF's take (sixth part, 14.7) -------------------------------------------------------
def rxfast_windows(base, phis=(0.1, 0.5, 0.9)):
    """{phi: (stop sample, [(the poll before the found one, the found poll, the last STIC write before them)])}: the
    receiver replayed on RxD's edges (CH2) with the input clock's phase h from the program's own TxD start bit (the
    boundary outputs are input clock edges); the polls and STIC writes from the record (every 0xdc cycle in front of
    the marker is a poll, every 0xde one a write)"""
    js = rec.meta(base)
    cy = sfr(base)
    polls = [c[0] for c in cy if c[2] == 0xdc and c[0] < 0]
    wr = [c[0] for c in cy if c[2] == 0xde and c[0] < 0]
    f = falls(js)[0]
    h = (int(f - TOL[0]) - S.D_TX) % 2
    t_rx = falls(js, 'RxD')[0]
    out = {}
    for phi in phis:
        fl = sim.Flags()
        ser = S.Serial(fl, scm=0x49, brg=0x30, rxd=pin_fn(js['edges'], 'RxD'), phi=phi, h=h)
        t0 = int(t_rx) - 60
        for t in range(t0, int(t_rx) + 2200):
            ser.tick(t)
            if ser.rxlog:
                break
        if not ser.rxlog or ser.rxlog[0][1] != 0xfe:
            continue
        stop = ser.rxlog[0][0]
        fd = polls[-1]
        pv = polls[-2]
        out[phi] = (stop, pv, fd, wr)
    return out


def rxfast_L(base, how, Ls=range(0, 30)):
    """the L_RX values that put SRF's visibility after the poll before the found one and not after the found one, for
    some phi: how = 'raised' (seen AGE behind stop + L) or 'scan' (taken at the first s >= stop + L with s - w even, w
    the last STIC write's ALE before s; seen AGE later)"""
    ok = set()
    for phi, (stop, pv, fd, wr) in rxfast_windows(base).items():
        for L in Ls:
            s = stop + L
            if how == 'scan':
                w = max([x for x in wr if x < s], default=None)
                if w is not None and (s - w) % 2:
                    s += 1
            v = s + sim.AGE
            if pv < v <= fd:
                ok.add(L)
    return ok


# ---- r2/P24: I/O mode transmit, P2 sampled -------------------------------------------------------------------
def p24_run(base, h, f1=1):
    w, s, smp, js = rec.sfrseq(base)
    acc = [(t, 'W', a, v) for t, a, v in w] + [(t, 'R', smp, v) for t, v in s]
    fl = sim.Flags()
    ser = S.Serial(fl, scm=0xc9, brg=0x30, h=h)
    po = ports.Ports(f1, {(2, b): 1 for b in range(8)}, serial=ser)
    out = sim.run([ser, po, fl], acc, 0)[-len(s):]
    bad = [(t, v, o[2]) for (t, v), o in zip(s, out) if (o[2] ^ v) & 0x50]
    f = falls(js)
    r = [t for t, k in js['edges']['TxD'] if k == 'rises']
    mf = [t for t, x in ser.txlog if x == 0]
    mr = [t for t, x in ser.txlog if x == 1]
    edges = len(f) == len(mf) and all(edge_ok(a, b) for a, b in zip(f, mf)) and \
        len(r) <= len(mr) and all(edge_ok(a, b) for a, b in zip(r, mr))
    return bad, edges, len(s), ser


# ---- r3/p26_*: rxe ---------------------------------------------------------------------------------------------
def p26_run(base, h, phi):
    js = rec.meta(base)
    cy = sfr(base)
    after = [c for c in cy if c[0] > 0]
    scm = [c for c in after if c[2] == 0x50][:2]
    acc = [(scm[0][0], 'W', 0x50, 0x09), (scm[1][0], 'W', 0x50, 0x49)]
    acc += [(c[0], 'R', 0x56, None) for c in after if c[2] == 0x56]
    fl = sim.Flags()
    ser = S.Serial(fl, scm=0x49, brg=0x30, rxd=pin_fn(js['edges'], 'RxD'), phi=phi, h=h)
    t0 = round(falls(js, 'RxD')[0]) - 50
    sim.run([ser, fl], acc, 0, t_end=round(max(t for t, _ in js['edges']['RxD'])) + 2500,
            inputs=[(t0, ser, 'tick', (t0 - 1,))])
    res = js['result']
    n = res[1]
    want = [(res[4 + 4 * i], res[5 + 4 * i]) for i in range(n)]
    got = [(0xc0 if e else 0x40, v) for t, v, e in ser.rxlog[1:]]
    first = ser.rxlog[0][1] if ser.rxlog else None
    end = ser.rxb
    return first == res[0] and got == want and end == res[14], (first, got, end), (res[0], want, res[14])


BIT = 192            # 31 250 baud at fCLK = 6 MHz
GAP = 2118           # the bench interface: 353 us from start to start (section 9)


def wave(bytes_, s):
    """the RxD pin as the receiver sees it: falling edges at the nominal places, every low run longer by s"""
    ev = []
    for j, b in enumerate(bytes_):
        t0 = j * GAP
        bits = [0] + [b >> i & 1 for i in range(8)] + [1]
        for i, x in enumerate(bits):
            ev.append((t0 + i * BIT, x))
    edges, lv = [], 1
    for t, x in ev:
        if x != lv:
            edges.append((t + (s if x else 0), x))
            lv = x

    ts = [te for te, _ in edges]

    def f(t):
        i = bisect.bisect_right(ts, t)
        return edges[i - 1][1] if i else 1
    return f


def run_rx(scm, brg, stim, read, s, delta):
    fl = sim.Flags()
    ser = S.Serial(fl, scm=scm, brg=brg, rxd=wave(stim, s), phi=delta % 1, h=int(delta) % 2)
    n = len(stim)
    end = (n - 1) * GAP + 46 * brg * 4 + 2000
    entries = []
    k = 0
    for t in range(-50, end):
        ser.tick(t)
        while k < len(ser.rxlog):
            ts, v, err = ser.rxlog[k]
            if v is None:                       # R1's late SEF: an entry of its own
                entries.append((0x80, 0xff))
            else:
                fsef = 0x80 if err else 0
                if read:
                    ser.read(S.RXB, t)
                entries.append((fsef | 0x40, v if read else 0xff))
            k += 1
    return entries, ser.rxb


def rows():
    j = json.load(open(os.path.join(rec.RES, 'bench_2026-11-28.json')))
    for test in ('P4', 'P4b', 'P5', 'P6', 'P7', 'P8'):
        for x in j[test]:
            m, d = x['meta'], x['data']
            n = d[0]
            ent = [(d[3 + 4 * i], d[4 + 4 * i]) for i in range(n)]
            stim = [int(m['stim'][i:i + 2], 16) for i in range(0, len(m['stim']), 2)]
            yield test, m['scm'], m['brg'], stim, m['read'], ent, d[1 + 4 * n] if n else None


SS = [10.1 + 0.3 * i for i in range(8)]          # 10.1 ... 12.2
DD = [0.25 * i for i in range(8)]                 # 0 ... 1.75


def fits(r, first=True):
    """(s, delta) values that give the call's entries and end RXB; first: stop at the first"""
    test, scm, brg, stim, read, ent, end = r
    out = []
    for s in SS:
        for dl in DD:
            e, rxb = run_rx(scm, brg, stim, read, s, dl)
            if e == ent and (end is None or rxb == end):
                out.append((s, dl))
                if first:
                    return out
    return out
