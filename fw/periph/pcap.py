#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Bus captures of the peripheral programs (tests P10, P16, P17 of the peripheral bench rounds),
probe set w18t by default; PCAP_WIRING picks w19rx or w20r (all three below, on model/tools/cpubus.py's w17).

  pcap.py run NAME PAD 'B0 B1 ...' N -o DIR [--stim 'DT HEX'] [--scale S] [--pos P] [--defs K=V,...]
        N captures of NAME built with MARK (the marker write 15H to D1E0H, the scope's trigger) and PAD; each:
        arm, one job through fw/periph/pijob.py (load, parameters, call, stimulus, read the result bytes),
        capture.  DIR/NAME_pPAD_K.npz (raw, never written over), .txt (bus cycles), .json (the result bytes, the
        parameters, the scope's x origin).
  pcap.py show DIR/FILE.npz [FROM TO]   the bus table (times in states from the marker's ALE) and the edges of
        RxD (D11), TxD (CH4: the first sample that leaves the rail) and INTE2 (CH2) on the same axis
  pcap.py selftest                       the edge finder on a made-up record (make check-periph)

TxD's edges on this board take 0.7 / 1 us between the rails (a load of the board, measured 2026-11-28 with the
probe's compensation checked): an edge is the first analog sample more than 0.8 V from the rail it leaves, after at least
2 us on that rail (the one-sample spike at the switching instant is part of the edge).
"""
import argparse
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'model', 'tools'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cpubus as C                                                   # noqa: E402

# w19rx: w17 with D11 = RxD (CPU pin 22) in place of /RESET (no reset check), CH2 = INTE2 (pin 20), CH4 = TxD (pin
# 21, its own ground). The pattern asks for the marker's high address bits as w18t does (A13 A12 A9 A8 = 0101 on
# D15 ... D12; a data-only pattern fires on the monitor's load of the program bytes); D11 = RxD stays X. Not named
# w19: cpubus.py has its own 'w19' (D11 = /RESET, CH2 = INTE2, no TxD). The records of the second round's wiring
# check and of the third part's slot (build/periph/bench/r3) were made with THIS wiring under the name w19
C.WIRINGS['w19rx'] = (dict(astb=10, rd=8, wr=9, amask=0xff, a12=None, pat='0101' + 'XXXX' + '00010101', edge=9,
                                 ndig=16, hi={8: 12, 9: 13, 12: 14, 13: 15}, rxd=11,
                                 analog={1: ('ALE', 10), 2: ('INTE2', None), 3: ('A8', 12), 4: ('TxD', None)}, scale=2e-4))
# w18t, the default: w17 with CH2 = INTE2 (pin 20, where the GPIO17 stimulus is too) and CH4 = TxD (pin 21); D11 =
# /RESET. The trigger also asks for the marker's high address bits (D1xxH: A13 A12 A9 A8 = 0 1 0 1 on D15 ... D12):
# the monitor writes the loaded code's bytes (15H among them) to C0xxH after the scope is armed, and a data-only
# pattern fires on that
C.WIRINGS.setdefault('w18t', dict(astb=10, rd=8, wr=9, amask=0xff, a12=None, pat='0101' + '1XXX' + '00010101', edge=9,
                                  ndig=16, reset=11, hi={8: 12, 9: 13, 12: 14, 13: 15},
                                  analog={1: ('ALE', 10), 2: ('INTE2', None), 3: ('A8', 12), 4: ('TxD', None)}, scale=2e-4))
# w20r: w18t with the GPIO17 stimulus and CH2 on pin 22 (RxD); D11 = /RESET, CH4 = TxD
C.WIRINGS.setdefault('w20r', dict(C.WIRINGS['w18t'], analog={1: ('ALE', 10), 2: ('RxD', None), 3: ('A8', 12),
                                                              4: ('TxD', None)}))
C.W = C.WIRINGS[os.environ.get('PCAP_WIRING', 'w18t')]


marker_ns = C.marker_ns                                              # in cpubus.py
STATE = C.STATE


def rail_edges(y, dt, t0, dev=0.8, settle=2e-6, confirm=2e-6, thr=C.THR):
    """edges of a slow logic line: [(time s, 'falls' / 'rises')]. Between two crossings of `thr` the line is on one
    rail; the edge belonging to a crossing is the first sample before it, at most `confirm` earlier, that leaves the
    rail's level (the median of the `settle` before) by more than `dev` volts in either direction: the switching
    instant shows as a one-sample spike or step, then the slope follows"""
    hi = y > thr
    cr = np.flatnonzero(hi[1:] != hi[:-1]) + 1
    out, last = [], -10 ** 9
    n, m = int(settle / dt), int(confirm / dt)
    for c in cr:
        if c - last < n + m or c < n + m:                     # too close to the last edge: a ripple of the same one
            continue
        lvl = float(np.median(y[c - m - n:c - m]))
        seg = np.abs(y[c - m:c + 1] - lvl) > dev
        i = c - m + int(np.argmax(seg))
        out.append((t0 + i * dt, 'rises' if hi[c] else 'falls'))
        last = c
    return out


def pod_edges(v, xi, xo, bit, minrun=2e-6):
    """edges of a pod channel, short runs (< minrun: the opto-coupler's double crossings) merged: [(time s, kind)]"""
    d = (v >> bit) & 1
    e = np.flatnonzero(d[1:] != d[:-1]) + 1
    keep = []
    for i in e:
        if keep and (i - keep[-1]) * xi < minrun:
            keep.pop()                                         # a pair of crossings closer than minrun: no edge
            continue
        keep.append(i)
    return [(xo + (i - 0.5) * xi, 'rises' if d[i] else 'falls') for i in keep]


def axis(v, xi, xo, an, cyc):
    """the marker's ALE fall in s on the pods' axis (the zero of the bus table) and the pod - analog skew"""
    t0 = marker_ns(cyc)
    al = [(c, bit) for c, (sig, bit) in C.W['analog'].items() if sig == 'ALE' and f'an{c}' in an]
    sk = C.skew(v, xi, xo, an, *al[0])[0] if al else 0.0
    return (None if t0 is None else (t0 - 0.5 * xi * 1e9) * 1e-9), sk


def edges_states(z):
    """{signal: [(states from the marker's ALE, kind)]} for RxD, TxD, INTE2 of a stored capture"""
    v, xi, xo = z['v'], float(z['xi']), float(z['xo'])
    an = {k: z[k] for k in z.files if k.startswith('an')}
    cyc = C.decode(v, xi, xo, an)
    tm, sk = axis(v, xi, xo, an, cyc)
    if tm is None:
        return None, cyc
    out = {'RxD': [((t - tm) * 1e9 / STATE, k) for t, k in pod_edges(v, xi, xo, C.W['rxd'])]} if 'rxd' in C.W else {}
    for c, (sig, bit) in C.W['analog'].items():
        if bit is None and f'an{c}' in an:
            y, axi, axo = C.volts(an, c)
            out[sig] = [((t - sk - tm) * 1e9 / STATE, k) for t, k in rail_edges(y, axi, axo)]
    return out, cyc


def run(a):
    import periph as P
    import benchhost
    os.makedirs(a.o, exist_ok=True)
    code = P.build(a.name, a.pad, mark=True, defs=tuple(tuple(d.split('=')) for d in (a.defs or '').split(',') if d))
    par = [int(x, 16) for x in a.par.split()]
    stim = [[float(a.stim.split()[0]), ' '.join(a.stim.split()[1:])]] if a.stim else []
    nres = {'adsync': 2 + 2 * par[1] if len(par) > 1 else 18, 'rfmcyc': 4, 'txstf': 5, 'txclk': 1, 'rxfast': 1, 'tmtake': 1, 'rxflags': 64,
            'sfrseq': par[2] if len(par) > 2 else 1, 'sfrrot': 3 * par[2] if len(par) > 2 else 3, 'portrmw': 11, 'wdt': 8, 'rxe': 15, 'trg': 14}[a.name]
    benchhost.put(os.path.join(ROOT, 'fw', 'periph', 'pijob.py'), 'itest/')
    m = C.MSO()
    C.setup(m, a.scale, a.pos)
    k = 0
    for _ in range(a.n):
        while os.path.exists(f'{a.o}/{a.name}_p{a.pad}_{k}.npz') or os.path.exists(f'{a.o}/{a.name}_p{a.pad}_{k}.json'):
            k += 1                                  # never over an earlier record: the next free number (W19)
        base = f'{a.o}/{a.name}_p{a.pad}_{k}'
        C.keep(base + '.npz')
        m.w(':SINGle')
        time.sleep(0.3)
        js = json.dumps([dict(code=bytes(code).hex(), par=par, nres=nres, stim=stim, run=a.run)])
        r = benchhost.run('cd ~/itest && python3 pijob.py ' + benchhost.MIDI, input=js, capture_output=True, text=True)
        res = json.loads(r.stdout)[0] if r.returncode == 0 else {'error': r.stderr.strip()}
        cap = C.capture(m)
        if cap is None:                                     # the result bytes are kept all the same (the second round's
            print(f'{base}: no trigger; result {res}', flush=True)    # P21 lost them: the program had no marker)
            json.dump(dict(name=a.name, pad=a.pad, par=par, stim=stim, result=res, edges=None, trigger=False),
                      open(base + '.json', 'w'), indent=1)
            m.w(':STOP')
            continue
        v, xi, xo, an = cap
        np.savez_compressed(base + '.npz', v=v, xi=xi, xo=xo, **an)
        z = np.load(base + '.npz')
        ed, cyc = edges_states(z)
        lines = C.table(cyc, C.hibits(v, xi, xo, an), C.spikes(v, xi, xo, an))
        open(base + '.txt', 'w').write('\n'.join(lines) + '\n')
        json.dump(dict(name=a.name, pad=a.pad, par=par, stim=stim, result=res, edges=ed, xi=xi, xo=xo),
                  open(base + '.json', 'w'), indent=1)
        summ = {s: [f'{t:+.1f} {kind[0]}' for t, kind in e[:4]] for s, e in (ed or {}).items()}
        print(f'{base}: {len(cyc)} cycles, pods {xi * 1e9:.0f} ns; result {res}; edges {summ}', flush=True)


def show(a):
    z = np.load(a.file)
    ed, cyc = edges_states(z)
    lo, hi = (float(a.rng[0]), float(a.rng[1])) if a.rng else (-1e9, 1e9)
    for line in C.table(cyc):
        try:
            t = float(line.split()[0])
        except (ValueError, IndexError):
            continue
        if lo <= t <= hi:
            print(line)
    for s, e in (ed or {}).items():
        print(s, ' '.join(f'{t:+.1f}{kind[0]}' for t, kind in e if lo <= t <= hi))


def uart(ed, bit=192.0):
    """bytes of an 8N1 line from its edges [(states, kind)] (idle high): each start bit's falling edge, then the
    level in the middle of each bit"""
    out, i = [], 0
    level = lambda t: next((k == 'rises' for tt, k in reversed(ed) if tt <= t), True)
    while i < len(ed):
        t0, k = ed[i]
        if k != 'falls':
            i += 1
            continue
        b = sum(level(t0 + (1.5 + j) * bit) << j for j in range(8))
        out.append((t0, b))
        end = t0 + 9.5 * bit
        while i < len(ed) and ed[i][0] < end:
            i += 1
    return out


def leads(a):
    """the leads check of the brief: RxD (D11) and TxD (CH4) decode as 31 250 baud frames, INTE2 (CH2) high"""
    z = np.load(a.file)
    ed, cyc = edges_states(z)
    for s in ('RxD', 'TxD'):
        if s in (ed or {}):
            print(f'{s}: ' + ' '.join(f'{b:02X}@{t:+.0f}' for t, b in uart(ed[s])))
    for c, (sig, bit) in C.W['analog'].items():
        if bit is None and f'an{c}' in z.files:
            y = C.volts(z, c)[0]
            print(f'CH{c} {sig}: {float(y.min()):.2f} ... {float(y.max()):.2f} V, {len((ed or {}).get(sig, []))} edges')
    if 'reset' in C.W:
        d = (z['v'] >> C.W['reset']) & 1
        print(f'D{C.W["reset"]} /RESET: high in {d.mean() * 100:.1f} % of the samples')
    print(f'marker found: {marker_ns(cyc) is not None}; {len(cyc)} cycles')


def selftest():
    dt = 20e-9
    t = np.arange(20000) * dt
    y = np.full(len(t), 5.0)
    i0 = 5000                                               # a slow fall at sample 5000, a slow rise at 15000
    y[i0:] = 0.1 + 4.9 * np.exp(-(t[i0:] - t[i0]) / 0.6e-6)
    y[i0] = 6.5                                             # the switching spike
    i1 = 15000
    y[i1:] = 5.0 - 4.9 * np.exp(-(t[i1:] - t[i1]) / 0.6e-6)
    e = rail_edges(y, dt, 0.0)
    assert [k for _, k in e] == ['falls', 'rises'], e
    assert abs(e[0][0] - i0 * dt) <= 2 * dt, e             # with the spike: the switching sample
    assert 0 <= e[1][0] - i1 * dt <= 8 * dt, e               # a slope without a spike: 0.8 V into it (0.1 us)
    v = np.zeros(4000, np.uint16) | (1 << 11)
    v[1000:3000] &= ~np.uint16(1 << 11)
    v[1001] |= 1 << 11                                      # a double crossing of one sample
    pe = pod_edges(v, 80e-9, 0.0, 11)
    assert [k for _, k in pe] == ['falls', 'rises'], pe
    print('pcap selftest: rail edges with spike and slope, pod double crossings OK')


def main():
    if sys.argv[1:] == ['selftest']:
        return selftest()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    r = sp.add_parser('run')
    r.add_argument('name')
    r.add_argument('pad', type=int)
    r.add_argument('par')
    r.add_argument('n', type=int)
    r.add_argument('-o', required=True)
    r.add_argument('--stim')
    r.add_argument('--defs', help='extra assembly symbols, K=V,K=V')
    r.add_argument('--run', type=float, default=0.5)
    r.add_argument('--scale', type=float, default=2e-4)
    r.add_argument('--pos', type=float, default=-5e-6)
    lp = sp.add_parser('leads')
    lp.add_argument('file')
    s = sp.add_parser('show')
    s.add_argument('file')
    s.add_argument('rng', nargs='*')
    a = ap.parse_args()
    {'run': run, 'show': show, 'leads': leads}[a.cmd](a)


if __name__ == '__main__':
    main()
