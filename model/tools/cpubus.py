#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""uPD78312 external bus on the MSO-X 3014A logic pods: one capture per instruction-test block (fw/itest trace tests).

Probe sets (--wiring):
  w14 (captures of 2026-11-14): D0-D4 = AD0-AD4 (multiplexed address / data, at the CPU), D5 = A12, D6 = ASTB, D7 = /RD, D8 = /WR
  w15 (captures of 2026-11-15; the default): D0-D7 = AD0-AD7, D8 = /RD, D9 = /WR, D10 = ASTB (ALE); no A12, so reads are not split
      into fetch / data (kind 'F' for every read)
  w16 (captures of 2026-11-16): w15 + D11 = the CPU's /RESET pin (pin 52). Ordinary captures trigger on the marker as w15 and the
      probe check requires D11 high throughout; `reset` captures trigger on the rising edge of D11 (reset release)
  w17 (captures of 2026-11-26): w16 + D12 = A8 (CPU pin 43), D13 = A9 (44), D14 = A12 (47), D15 = A13 (48), CH1 = ALE (pin 55,
      analog), CH3 = A8 (pin 43, analog). 200 us / div: with an analog channel on the scope gives the pods an eighth
      of the analog sample rate (125 000 points against 1 000 000), i.e. 16 ns for the pods and 2 ns analog over
      -206 us ... 1.8 ms around the marker. The analog records are stored with the capture (an1, an3 and their
      scaling), the skew between each analog channel and its pod channel is measured per capture, and the probe
      check also ties D12-D15 to the high address byte (known for every fetch found in the test image or the monitor
      image, and for the marker write) and CH1 / CH3 to D10 / D12.
TTL thresholds (1.4 V).
A capture is never written over an existing one (chip results are kept): choose another -o.
Trigger: the trace snippets write the marker 15H to D1E0H before their block; w14: A12 = 1, AD0-4 = 10101 with /WR
rising; w15: AD0-7 = 15H with /WR rising.

Bus cycle = ASTB falling edge: address bits = AD0-4 and A12 just before the edge; a read (/RD low) or write (/WR low)
in the cycle gives the data bits at the strobe's rising edge. A read with A12 = 0 is an instruction fetch here (code at
C000-CFFF), A12 = 1 is data (D000-DFFF). Times in CPU states (fCLK 6 MHz: 166.67 ns) from the marker write's ASTB.

  cpubus.py setup                          channels, thresholds, trigger, time base
  cpubus.py run trbatches.json [--first K] [--count N] -o DIR   load each test through the monitor (bench host),
                                           arm, call, capture; DIR/test_K.npz (raw) and DIR/test_K.txt (bus cycles)
  cpubus.py decode DIR/test_K.npz          print the bus cycles of a stored capture
  cpubus.py check trbatches.json K DIR/test_K.npz   probe-channel identity of a stored capture (also printed by run)
  cpubus.py selftest                       the parts that need no bench, on a made-up record (make check-cpubus)
  cpubus.py retable DIR --wiring w17       write DIR/test_K.txt again from the raw records DIR/test_K.npz (which stay as
                                           they are), e.g. after the table got a new column
  cpubus.py where -o DIR [--wiring w17] [--scale S]   what the CPU does right now, with nothing sent to it: one
                                           capture triggered on any ALE edge (or forced, when there is none: a
                                           stopped CPU), stored as DIR/where_K.npz / .txt; prints the addresses the
                                           cycles go to, most frequent first. For a monitor that no longer answers:
                                           look before the reload.
  cpubus.py nmi trbatches.json K N -o DIR  wiring w18: test K of a set whose code waits in a loop until an NMI handler
                                           writes the marker; N captures: load, arm, call (not waited for), one
                                           falling edge on NMI through the bench host's GPIO (benchhost.nmi_pulse),
                                           capture: DIR/nmi_K_j.npz / .txt with the NMI pin's analog record (CH2)
  cpubus.py nmi trbatches.json K N -o DIR --turns A:B [--gap US] [--sure US]   wiring w19 (CH2 and the stimulus on
                                           CPU pin 20, INTE2): the pin is held LOW (benchhost.pin_hold) from before the
                                           load; in place of the NMI edge one HIGH pulse of T turns of gpiopulse's loop
                                           (T drawn from A ... B per capture, seeded by the capture's number), then GAP us
                                           later one of SURE us (it ends a test whose short pulse made no request). The
                                           host's line (the turns) goes into the .chk file; the width is CH2's
  cpubus.py cold N -o DIR [--fclk HZ]      wiring w16 trigger: N power-on resets taken by hand: arms on the rising
                                           edge of /RESET and waits (10 min) for each; DIR/cold_K.npz / .txt
  cpubus.py reset image.bin N -o DIR [--fclk HZ]    wiring w16: N resets through the EPROM emulator (it loads image.bin,
                                           which holds /RESET low, and releases it), each captured from the rising edge
                                           of /RESET: DIR/reset_K.npz and DIR/reset_K.txt (bus cycles, times in states of
                                           1 / fclk from that edge; default 1.5 MHz = fXX/8 after reset). Load the monitor
                                           again afterwards. (A reset without a load is not possible with this emulator:
                                           after its controller restarts, :EMUON alone does not bring the CPU up.)
"""
import argparse
import json
import os
import subprocess
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import benchhost
from scope import Scope as MSO

STATE = 1e9 / 6e6                 # ns per CPU state at fCLK = 6 MHz
MIDI = benchhost.MIDI            # scope, EPROM emulator and MIDI are on the bench host (benchhost.py)
WIRINGS = {
    # astb, rd, wr bit; address / data bits (mask); a12 bit or None; trigger pattern D15..D0 and edge channel
    'w14': dict(astb=6, rd=7, wr=8, amask=0x1f, a12=5, pat='X' * 7 + 'XXX' + '1' + '10101', edge=8, ndig=9),
    'w15': dict(astb=10, rd=8, wr=9, amask=0xff, a12=None, pat='X' * 8 + '00010101', edge=9, ndig=11),
    'w16': dict(astb=10, rd=8, wr=9, amask=0xff, a12=None, pat='X' * 4 + '1XXX' + '00010101', edge=9, ndig=12, reset=11),
    # hi: address bit -> pod channel; analog: scope channel -> (signal, the pod channel that carries the same pin)
    'w17': dict(astb=10, rd=8, wr=9, amask=0xff, a12=None, pat='X' * 4 + '1XXX' + '00010101', edge=9, ndig=16, reset=11,
                hi={8: 12, 9: 13, 12: 14, 13: 15}, analog={1: ('ALE', 10), 3: ('A8', 12)}, scale=2e-4),
    # w18 (captures of 2026-11-26): w17 + CH2 = NMI (CPU pin 17, analog only; no pod carries it). For `nmi` captures
    'w18': dict(astb=10, rd=8, wr=9, amask=0xff, a12=None, pat='X' * 4 + '1XXX' + '00010101', edge=9, ndig=16, reset=11,
                hi={8: 12, 9: 13, 12: 14, 13: 15}, analog={1: ('ALE', 10), 2: ('NMI', None), 3: ('A8', 12)}, scale=2e-4),
    # w19 (captures of 2026-11-28): w18 with the stimulus and CH2 on CPU pin 20 (INTE2) in place of pin 17. `nmi --turns`
    'w19': dict(astb=10, rd=8, wr=9, amask=0xff, a12=None, pat='X' * 4 + '1XXX' + '00010101', edge=9, ndig=16, reset=11,
                hi={8: 12, 9: 13, 12: 14, 13: 15}, analog={1: ('ALE', 10), 2: ('INTE2', None), 3: ('A8', 12)}, scale=2e-4),
}
THR = 1.4                         # V: the pods' TTL threshold, used for the analog channels too
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from cpuroot import WORK  # noqa: E402  build/: the work tree (model/tools/cpuroot.py)
MONITOR = os.path.join(WORK, 'build', 'remon', 'remon.bin')
W = WIRINGS['w15']


def setup(m, scale=None, pos=None):
    """pos: the time base position in s (default -5e-6: the trigger 5 us behind the first division; -5.6e-3 at 700
    us / div puts it 6.3 ms into a window of 7 ms)"""
    scale = W.get('scale', 1e-3) if scale is None else scale
    for i in range(16):
        m.w(f':DIGital{i}:DISPlay {"ON" if i < W["ndig"] else "OFF"}')
    for c in (1, 2, 3, 4):
        if c in W.get('analog', {}):                # 0 ... 5 V logic: 1 V / div around 2.5 V, full bandwidth
            for x in ('DISPlay ON', 'COUPling DC', 'BWLimit OFF', 'SCALe 1', 'OFFSet 2.5'):
                m.w(f':CHANnel{c}:{x}')
        else:
            m.w(f':CHANnel{c}:DISPlay OFF')
    for c in (':ACQuire:TYPE NORMal', ':POD1:THReshold TTL', ':POD2:THReshold TTL', ':TRIGger:SWEep NORMal', ':TRIGger:MODE PATTern', ':TRIGger:PATTern:FORMat ASCii',
              # Ch4..Ch1, D15..D0 (marker data), edge /WR rising
              ':TRIGger:PATTern "XXXX' + W['pat'] + f'",DIGital{W["edge"]},POSitive',
              f':TIMebase:SCALe {scale}', ':TIMebase:REFerence LEFT', f':TIMebase:POSition {-5e-6 if pos is None else pos}'):
        m.w(c)
    time.sleep(0.3)


def capture(m, timeout=10.0):
    end = time.time() + timeout
    while int(m.q(':OPERegister:CONDition?')) & 8:
        if time.time() > end:
            return None
        time.sleep(0.1)
    p1, xi, xo, _ = m.wave('POD1')
    time.sleep(0.2)
    p2, _, _, _ = m.wave('POD2')
    an = {}
    for c in W.get('analog', {}):                   # the analog records: raw bytes and what turns them into volts
        time.sleep(0.2)
        m.w(':WAVeform:UNSigned 1')
        d, axi, axo, pre = m.wave(f'CHANnel{c}')
        an[f'an{c}'] = d
        an[f'an{c}_pre'] = np.array([axi, axo, float(pre[7]), float(pre[8]), float(pre[9])])   # x step, x origin, y step, y origin, y reference
    return p1.astype(np.uint16) | (p2.astype(np.uint16) << 8), xi, xo, an


def volts(z, c):
    """(volts, x step s, x origin s) of the analog channel c of a stored capture (np.load), None if it has none"""
    if f'an{c}' not in z:
        return None
    axi, axo, yi, yo, yr = [float(x) for x in z[f'an{c}_pre']]
    return (z[f'an{c}'].astype(np.float32) - yr) * yi + yo, axi, axo


def skew(v, xi, xo, an, c, bit):
    """the analog channel c against the pod channel `bit` that carries the same pin: (skew s = pod edge time - analog
    crossing of THR, number of edges used, share of the pod samples equal to the analog level at the same time
    after the skew is taken out). A pod edge seen at sample k lies between k - 1 and k: counted at k - 0.5."""
    y, axi, axo = volts(an, c)
    hi = y > THR
    ae = np.flatnonzero(hi[1:] != hi[:-1]) + 1
    d = (v >> bit) & 1
    pe = np.flatnonzero(d[1:] != d[:-1]) + 1
    if not len(ae) or not len(pe):
        return 0.0, 0, 0.0
    at = axo + (ae - 0.5) * axi
    pt = xo + (pe - 0.5) * xi
    j = np.clip(np.searchsorted(at, pt), 1, len(at) - 1)
    near = np.where(np.abs(at[j] - pt) < np.abs(at[j - 1] - pt), j, j - 1)
    diff = pt - at[near]
    ok = (np.abs(diff) < 100e-9) & (hi[ae[near]] == (d[pe] == 1))      # the same edge direction, within 100 ns
    if not ok.any():
        return 0.0, 0, 0.0
    sk = float(np.median(diff[ok]))
    k = np.clip(np.round((xo + np.arange(len(v)) * xi - sk - axo) / axi).astype(np.int64), 0, len(y) - 1)
    return sk, int(ok.sum()), float(np.mean(hi[k] == (d == 1)))


COARSE = 0.2                      # pods that sample slower than this many states do not show ALE's low time between
#                                   two cycles two states apart (q36: 80 ns in a window of 7 ms, the pulse of a
#                                   2-state internal cycle ran into the next one's)


def ale_edges(v, xi, xo, an=None):
    """ALE's falling edges: (pod sample index, time in ns, ns ALE was high before it, pod samples to go back for the
    address). From the pod channel; from the analog record of ALE (an = the capture's analog records, the channel
    the wiring names 'ALE') when the pods are COARSE and there is one: its edges are moved by the pod - analog
    skew onto the pods' time axis"""
    astb = ((v >> W['astb']) & 1).astype(np.int8)
    ch = [c for c, (name, _) in W.get('analog', {}).items() if name == 'ALE']
    if an is not None and ch and f'an{ch[0]}' in an and xi * 1e9 > COARSE * STATE:
        axi, axo, yi, yo, yr = [float(x) for x in an[f'an{ch[0]}_pre']]
        hi = ((np.asarray(an[f'an{ch[0]}']).astype(np.float32) - yr) * yi + yo > THR).astype(np.int8)
        d = np.diff(hi)
        fall, rise = np.flatnonzero(d == -1) + 1, np.flatnonzero(d == 1) + 1
        k = np.searchsorted(rise, fall) - 1
        high = np.where(k >= 0, fall - rise[np.maximum(k, 0)], 1 << 30) * axi * 1e9
        pf = np.flatnonzero(np.diff(astb) == -1) + 1            # the skew: each pod edge against the nearest analog one
        tp, ta = xo + (pf - 0.5) * xi, axo + fall * axi
        j = np.clip(np.searchsorted(ta, tp), 1, len(ta) - 1)
        near = np.where(np.abs(ta[j] - tp) < np.abs(ta[j - 1] - tp), ta[j], ta[j - 1])
        sk = float(np.median([x for x in tp - near if abs(x) < 2 * xi] or [0.0]))
        t = ta + sk
        idx = np.clip(np.ceil((t - xo) / xi).astype(int), 1, len(v) - 1)   # the first pod sample behind the edge
        return idx, t * 1e9, high, 1
    d = np.diff(astb)
    fall, rise = np.flatnonzero(d == -1) + 1, np.flatnonzero(d == 1) + 1
    k = np.searchsorted(rise, fall) - 1
    high = np.where(k >= 0, fall - rise[np.maximum(k, 0)], 1 << 30) * xi * 1e9
    return fall, xo * 1e9 + fall * xi * 1e9, high, 2


def spikes(v, xi, xo=0.0, an=None):
    """per bus cycle (as decode()): True if ALE was high for less than 0.4 state before this falling edge: not a
    cycle but a switching spike in front of the next cycle's ALE"""
    return [bool(h < 0.4 * STATE) for h in ale_edges(v, xi, xo, an)[2]]


def hibits(v, xi=0.0, xo=0.0, an=None):
    """per bus cycle (as decode()): the probed high address bits just before ALE falls, {address bit: level}"""
    fall, _, _, back = ale_edges(v, xi, xo, an) if an is not None else (
        np.flatnonzero((((v >> W['astb']) & 1)[:-1] == 1) & (((v >> W['astb']) & 1)[1:] == 0)) + 1, None, None, 2)
    return [{b: int(v[max(i - back, 0)] >> ch & 1) for b, ch in W.get('hi', {}).items()} for i in fall]


def decode(v, xi, xo, an=None):
    """bus cycles: (t_ns, kind, a12, addr, data); addr / data = the probed AD bits, a12 = None if not probed.
    an: the capture's analog records (see ale_edges())"""
    rd = (v >> W['rd']) & 1
    wr = (v >> W['wr']) & 1
    am = W['amask']
    fall, tns, _, back = ale_edges(v, xi, xo, an)
    out = []
    for k, i in enumerate(fall):
        j_end = max(fall[k + 1], i + 1) if k + 1 < len(fall) else len(v)
        pre = v[max(i - back, 0)]
        a5 = int(pre & am)
        a12 = None if W['a12'] is None else int(pre >> W['a12'] & 1)
        kind, data = '-', None
        seg_rd = np.flatnonzero(rd[i:j_end] == 0)
        seg_wr = np.flatnonzero(wr[i:j_end] == 0)
        if len(seg_wr):
            kind = 'W'
            data = int(v[i + seg_wr[-1]] & am)
        elif len(seg_rd):
            kind = 'R' if a12 == 1 else 'F'
            data = int(v[i + seg_rd[-1]] & am)
        out.append((float(tns[k]), kind, a12, a5, data))
    return out


def check_hi(v, cyc, img, base=0xc000):
    """the probed high address bits (wiring with 'hi') against addresses that are known: every run of 4 or more
    fetches at consecutive low address bytes whose data bytes occur at exactly one place of the test image (at base)
    or of the monitor image (at its own addresses), and the marker write to D1E0H. Per address bit: cycles in
    which the channel reads the expected level / cycles, and how many of them expect 1 and 0 (a line is tied only
    if both levels were seen). Returns (ok, text)."""
    hb = hibits(v)
    mem = {base + k: b for k, b in enumerate(img)}
    try:
        mon = open(MONITOR, 'rb').read()
        mem.update({a: mon[a] for a in range(0x2000, 0x8000) if mon[a] != 0xff})
    except OSError:
        mon = None
    index = {}
    for a in mem:                                           # 4 data bytes -> the addresses where they stand
        if all(a + j in mem for j in range(4)):
            index.setdefault((a & 0xff,) + tuple(mem[a + j] for j in range(4)), []).append(a)
    stat = {b: [0, 0, 0, 0] for b in W['hi']}                # agree, cycles, expected 1, expected 0

    def count(k, addr):
        for b in W['hi']:
            want = addr >> b & 1
            stat[b][0] += hb[k][b] == want
            stat[b][1] += 1
            stat[b][2 + (not want)] += 1
    k = 0
    while k + 3 < len(cyc):
        run = [cyc[k + j] for j in range(4)]
        if all(c[1] in 'FR' and c[4] is not None for c in run) and all(run[j][3] == (run[0][3] + j) & 0xff for j in range(4)):
            cand = index.get((run[0][3],) + tuple(c[4] for c in run), [])
            if len(cand) == 1:
                a = cand[0]
                j = 0
                while k + j < len(cyc) and cyc[k + j][1] in 'FR' and cyc[k + j][3] == (a + j) & 0xff and mem.get(a + j) == cyc[k + j][4]:
                    count(k + j, a + j)
                    j += 1
                k += j
                continue
        k += 1
    for k, (t, kind, a12, a, d) in enumerate(cyc):
        if kind == 'W' and a == 0xe0 and d == 0x15:
            count(k, 0xd1e0)
        # the pushes of a call (the tests run with SP = D130H, one call deep or two): two writes back to back at
        # D12FH / D12EH or D12DH / D12CH. With the marker these are the cycles that show A12 = 1.
        if kind == 'W' and a in (0x2f, 0x2d) and k + 1 < len(cyc) and cyc[k + 1][1] == 'W' and cyc[k + 1][3] == a - 1:
            count(k, 0xd100 | a)
            count(k + 1, 0xd100 | a - 1)
    ok = all(n >= 30 and g / n > 0.97 and one >= 3 and zero >= 3 for g, n, one, zero in stat.values())
    text = ', '.join(f'A{b} (D{W["hi"][b]}) {g} / {n} (1: {one}, 0: {zero})' for b, (g, n, one, zero) in sorted(stat.items()))
    return ok, f'high address bits at known addresses{"" if mon else " (no monitor image: build/remon/remon.bin)"}: {text}'


def check(v, cyc, img, base=0xc000, an=None, xi=None, xo=None):
    """Identity of the probe channels of one capture (bench rule: verify what a channel carries before reading it):
    - no two channels carry the same signal (sample-by-sample equality);
    - the bytes read at consecutive addresses are the bytes of the loaded image at those addresses, bit by bit
      (this ties every AD line, /RD and ASTB to the program that ran);
    - the marker write (15H to D1E0H) is there (/WR).
    Returns (ok, text)."""
    am = W['amask']
    nums = [b for b in range(W['ndig']) if b != W.get('reset')]   # /RESET is constant in an ordinary capture: checked by itself below
    ch = {b: (v >> b) & 1 for b in nums}
    worst = max((float(np.mean(ch[i] == ch[j])), i, j) for i in nums for j in nums if i < j)
    nbits = bin(am).count('1')
    hit = tot = 0
    bit_ok = [0] * nbits
    prev = None
    t0 = next((t for t, kind, a12, a, d in cyc if kind == 'W' and a == 0xe0 & am and d == 0x15 & am), None)
    mark = t0 is not None
    for t, kind, a12, a, d in cyc:
        # the image runs from its call (about 1300 states before the marker) to shortly after the test block
        if mark and -1200 * STATE < t - t0 < 100 * STATE and kind in 'FR' and d is not None:
            if prev is not None and a == (prev + 1) & am:        # a run of fetches
                cand = [k for k in range(len(img)) if (base + k) & am == a]
                if cand:
                    best = min(cand, key=lambda k: bin((img[k] ^ d) & am).count('1'))
                    tot += 1
                    hit += (img[best] & am) == d
                    for b in range(nbits):
                        bit_ok[b] += not ((img[best] ^ d) >> b & 1)
            prev = a
        else:
            prev = None
    frac = hit / tot if tot else 0.0
    wb = min(bit_ok) / tot if tot else 0.0
    ok = worst[0] < 0.97 and tot >= 30 and frac > 0.85 and wb > 0.88 and mark   # a wrong or swapped line gives about 50 % on its bit
    rst = ''
    if 'reset' in W:                               # /RESET: high in every ordinary capture (the program runs)
        high = float(np.mean((v >> W['reset']) & 1))
        ok = ok and high == 1.0
        rst = f', /RESET (D{W["reset"]}) high {100 * high:.1f} %'
    if 'hi' in W:                                  # the high address bits: the level a known address must give
        hok, htext = check_hi(v, cyc, img, base)
        ok = ok and hok
        rst += '; ' + htext
    for c, (sig, bit) in W.get('analog', {}).items() if an is not None else ():
        if f'an{c}' not in an:
            ok = False
            rst += f'; CH{c} ({sig}): no analog record'
            continue
        if bit is None:                             # a pin no pod carries (NMI): its levels and edges, for the record
            y, axi, axo = volts(an, c)
            hi = y > THR
            ed = np.flatnonzero(hi[1:] != hi[:-1]) + 1
            pe = pin_edges(v, xi, xo, an, cyc) if xi is not None else None
            rst += (f'; CH{c} ({sig}): {float(y.min()):.1f} ... {float(y.max()):.1f} V, {len(ed)} crossings of {THR} V'
                    + (f', the first at {(axo + ed[0] * axi) * 1e6:+.2f} us from the trigger' if len(ed) else '')
                    + (f' = {pe[0][0]:+.2f} states from the marker\'s ALE' if pe else ''))
            continue
        sk, n, eq = skew(v, xi, xo, an, c, bit)     # the analog channel is the pin of its pod channel
        ok = ok and n >= 30 and eq > 0.97
        rst += f'; CH{c} ({sig}) = D{bit} in {100 * eq:.1f} % of the samples, skew pod - analog {sk * 1e9:+.1f} ns over {n} edges'
    return ok, (f'probe check {"OK" if ok else "FAILED"}: {tot} sequential reads, {100 * frac:.1f} % = image bytes, worst data bit '
                f'{100 * wb:.1f} %, most alike channels D{worst[1]} / D{worst[2]} {100 * worst[0]:.1f} % equal, marker write '
                f'{"found" if mark else "MISSING"}{rst}')


def setup_reset(m, scale=1e-3):
    """trigger on the rising edge of /RESET, 0.5 ms before it on screen"""
    for i in range(16):
        m.w(f':DIGital{i}:DISPlay {"ON" if i < W["ndig"] else "OFF"}')
    for c in (1, 2, 3, 4):
        m.w(f':CHANnel{c}:DISPlay OFF')
    for c in (':POD1:THReshold TTL', ':POD2:THReshold TTL', ':TRIGger:SWEep NORMal', ':TRIGger:MODE EDGE',
              f':TRIGger:EDGE:SOURce DIGital{W["reset"]}', ':TRIGger:EDGE:SLOPe POSitive',
              f':TIMebase:SCALe {scale}', ':TIMebase:REFerence LEFT', ':TIMebase:POSition -5e-4'):
        m.w(c)
    time.sleep(0.3)


def reset_table(v, xi, xo, state_ns):
    """(lines, verdict): the bus cycles after the rising edge of /RESET, times in states from that edge; the check of
    what the /RESET channel carries: low before the edge with no ALE, high after it, one edge"""
    rst = (v >> W['reset']) & 1
    astb = (v >> W['astb']) & 1
    edges = np.flatnonzero(rst[1:] != rst[:-1]) + 1
    rise = [int(e) for e in edges if rst[e] == 1]
    if not rise:
        return [], 'probe check FAILED: no rising edge of /RESET in the capture'
    i0 = rise[0]
    ale = np.flatnonzero((astb[:-1] == 1) & (astb[1:] == 0)) + 1
    before = int((ale < i0).sum())
    ok = len(edges) == 1 and rst[:i0].mean() == 0.0 and rst[i0:].mean() == 1.0 and before == 0 and len(ale) > 50
    verdict = (f'probe check {"OK" if ok else "FAILED"}: /RESET (D{W["reset"]}) low for the {i0 * xi * 1e3:.2f} ms before its edge, '
               f'{len(edges)} edge(s), {before} ALE pulses while low, {len(ale)} after')
    t_edge = xo * 1e9 + i0 * xi * 1e9
    lines, prev = [], None
    for t, kind, a12, a, d in decode(v, xi, xo):
        st = (t - t_edge) / state_ns
        dst = '' if prev is None else f'{(t - prev) / state_ns:5.2f}'
        lines.append(f'{st:8.2f} {dst:>5s}  {kind} A0-7={a:02X}' + (f' D0-7={d:02X}' if d is not None else ''))
        prev = t
    return lines, verdict


def marker_ns(cyc):
    """the time of the marker write's cycle (its ALE's falling edge: the zero of table()), None if there is none"""
    for t, kind, a12, a5, d in cyc:
        if kind == 'W' and a12 in (1, None) and a5 == (0x00 if W['amask'] == 0x1f else 0xe0) and d == 0x15:
            return t
    return None


def pin_edges(v, xi, xo, an, cyc=None, thr=THR, smooth=0):
    """the crossings of THR on the analog channel that no pod carries (w18: the NMI pin, or whatever CH2 is clipped
    to), in STATES FROM THE MARKER WRITE'S ALE (the zero of the cycle table), on the pods' time axis: the pod -
    analog skew measured on ALE is taken out. [(states, 'falls' / 'rises')]; None without such a channel or marker.
    (The scope's own time, which the .chk line also gives, counts from the trigger: the END of the marker's /WR,
    1.9 + m states behind the marker's ALE with m wait states: taken for the time from the marker, it puts a release
    m states late and NMI_PIN 1.9 states too long)"""
    ch = [c for c, (sig, bit) in W.get('analog', {}).items() if bit is None and f'an{c}' in an]
    al = [(c, bit) for c, (sig, bit) in W.get('analog', {}).items() if sig == 'ALE' and f'an{c}' in an]
    t0 = marker_ns(cyc if cyc is not None else decode(v, xi, xo, an))
    if not ch or t0 is None:
        return None
    sk = skew(v, xi, xo, an, *al[0])[0] if al else 0.0
    y, axi, axo = volts(an, ch[0])
    if smooth:                                      # (thr, smooth: the INTE2 pin's slow RC rise has ringing on it; a
        k = max(1, int(round(smooth / axi)))        # crossing of another level, averaged over `smooth` s)
        y = np.convolve(y, np.ones(k) / k, 'same')
    hi = y > thr
    ed = np.flatnonzero(hi[1:] != hi[:-1]) + 1
    # (a pod edge seen at sample k lies between k - 1 and k and the table counts it at k: half a pod sample back)
    tm = (t0 - 0.5 * xi * 1e9) * 1e-9 - sk          # the marker's ALE fall on the analog channels' time axis ...
    if al:                                          # ... and to the analog record's own crossing of THR (the pods
        ya, aaxi, aaxo = volts(an, al[0][0])        # sample every 16 ns, a tenth of a state; the analog record 2 ns)
        ha = ya > THR
        fa = aaxo + (np.flatnonzero(ha[:-1] & ~ha[1:]) + 0.5) * aaxi
        if len(fa):
            near = fa[np.argmin(np.abs(fa - tm))]
            if abs(near - tm) < 2 * xi:
                tm = near
    return [((axo + (e - 0.5) * axi - tm) * 1e9 / STATE, 'rises' if hi[e] else 'falls') for e in ed]


def table(cyc, hb=None, sp=None):
    """hb = hibits(v): the probed high address bits are added to each line (A13 A12 A9 A8 as one bit each);
    sp = spikes(v, xi): the word "spike" is added to the line of an ALE pulse that is too short for a cycle"""
    t0 = None
    for t, kind, a12, a5, d in cyc:
        if kind == 'W' and a12 in (1, None) and a5 == (0x00 if W['amask'] == 0x1f else 0xe0) and d == 0x15:
            t0 = t
            break
    if t0 is None:
        t0 = cyc[0][0] if cyc else 0
    lines, prev = [], None
    for k, (t, kind, a12, a5, d) in enumerate(cyc):
        st = (t - t0) / STATE
        dst = '' if prev is None else f'{(t - prev) / STATE:5.2f}'
        if a12 is None:
            lines.append(f'{st:8.2f} {dst:>5s}  {kind} A0-7={a5:02X}' + (f' D0-7={d:02X}' if d is not None else '')
                         + (' A' + ','.join(str(b) for b in sorted(hb[k], reverse=True)) + '='
                            + ''.join(str(hb[k][b]) for b in sorted(hb[k], reverse=True)) if hb and hb[k] else '')
                         + (' spike' if sp and sp[k] else ''))
        else:
            lines.append(f'{st:8.2f} {dst:>5s}  {kind} A12={a12} A0-4={a5:02X}' + (f' D0-4={d:02X}' if d is not None else ''))
        prev = t
    return lines


def where_summary(v, xi, xo):
    """(table lines, summary lines) of a free capture: the cycles, and where they go"""
    cyc = decode(v, xi, xo)
    hb = hibits(v) if 'hi' in W else None
    lines = table(cyc, hb, spikes(v, xi) if 'hi' in W else None)
    if not cyc:
        lv = ' '.join(f'D{i}={100 * float(((v >> i) & 1).mean()):.0f}%' for i in range(W['ndig']))
        hi = [float(((v >> i) & 1).mean()) for i in range(W['ndig'])]
        rst = W.get('reset')
        if max(hi) == 0.0:
            what = ('every probed line is low, /RD and /WR too: the test board has no supply (with power on and /RESET low '
                    'AD0-AD7, /RD and /WR read high: reset captures of 2026-11-17)')
        elif rst is not None and hi[rst] == 0.0:
            what = '/RESET is low with the supply on: the CPU is held in reset (the regulator, or the EPROM emulator loading)'
        else:
            what = 'the CPU makes no bus cycle with /RESET high: HALT / STOP, or code in internal memory without a cycle'
        return lines, [f'no ALE edge in {len(v) * xi * 1e3:.2f} ms: {what}. Share of high samples per channel: {lv}']
    from collections import Counter
    c = Counter()
    for k, (t, kind, a12, a5, d) in enumerate(cyc):
        h = ''.join(str(hb[k][b]) for b in sorted(hb[k], reverse=True)) if hb and hb[k] else '?'
        c[(kind, h, a5)] += 1
    span = (cyc[-1][0] - cyc[0][0]) / STATE
    out = [f'{len(cyc)} cycles in {span:.0f} states ({span / max(len(cyc) - 1, 1):.2f} states per cycle); {len(c)} different '
           f'(kind, A13 A12 A9 A8, A0-7):']
    out += [f'  {n:6d} x {kind} A13,12,9,8={h} A0-7={a:02X}' for (kind, h, a), n in c.most_common(40)]
    return lines, out


def where(a):
    if not a.o:
        raise SystemExit('where: give -o DIR (the capture is stored there as where_<k>.npz / .txt)')
    m = MSO()
    os.makedirs(a.o, exist_ok=True)
    k = 0
    while os.path.exists(f'{a.o}/where_{k}.npz'):
        k += 1
    setup(m, a.scale)
    for c in (':TRIGger:MODE EDGE', f':TRIGger:EDGE:SOURce DIGital{W["astb"]}', ':TRIGger:EDGE:SLOPe NEGative',
              ':TRIGger:SWEep AUTO', ':RUN'):
        m.w(c)
    time.sleep(1.0)
    m.w(':STOP')
    time.sleep(0.3)
    r = capture(m)
    if r is None:
        raise SystemExit('where: the scope did not stop')
    v, xi, xo, an = r
    np.savez_compressed(f'{a.o}/where_{k}.npz', v=v, xi=xi, xo=xo, **an)
    lines, summ = where_summary(v, xi, xo)
    open(f'{a.o}/where_{k}.txt', 'w').write('\n'.join(summ + [''] + lines) + '\n')
    print(f'{a.o}/where_{k}: sample {xi * 1e9:.2f} ns, {len(v)} samples')
    print('\n'.join(summ))
    m.w(':TRIGger:SWEep NORMal')


def keep(path):
    """chip results are never written over: stop if the capture exists"""
    if os.path.exists(path):
        raise SystemExit(f'{path} exists: chip results are not written over; choose another -o')


def selftest():
    """the parts that need no bench, on a made-up record (`make check-cpubus`): a spike is told from a cycle by its
    width, the skew between the pod record and the analog record is found, a stored capture is not written over"""
    import tempfile
    global W
    W = WIRINGS['w17']
    n, xi = 4000, 16e-9
    astb = np.zeros(n, np.uint16)
    for k in range(100, n - 100, 80):                  # regular ALE pulses of 10 samples (160 ns)
        astb[k:k + 10] = 1
    astb[330:332] = 1                                  # a spike of 2 samples in front of the pulse at 340
    v = (astb << W['astb']) | 0x0b00                   # /RD, /WR, /RESET high
    sp = spikes(v, xi)
    falls = np.flatnonzero((astb[:-1] == 1) & (astb[1:] == 0)) + 1
    assert [int(f) for f, s in zip(falls, sp) if s] == [332], 'spikes(): the 2-sample pulse and only it'
    axi, shift = 2e-9, 30e-9                           # the analog record: the same signal, 30 ns later, 0 / 5 V
    t = np.arange(n * 8) * axi
    idx = np.clip(((t - shift) / xi).astype(int), 0, n - 1)
    raw = np.where((t >= shift) & (astb[idx] == 1), 200, 40).astype(np.uint8)
    an = {'an1': raw, 'an1_pre': np.array([axi, 0.0, 5.0 / 160, 0.0, 40.0])}
    sk, edges, eq = skew(v, xi, 0.0, an, 1, W['astb'])
    assert abs(sk + shift) < xi and edges > 80 and eq > 0.97, f'skew(): {sk * 1e9:.1f} ns over {edges} edges, {eq:.3f} equal'
    with tempfile.TemporaryDirectory() as d:
        keep(d + '/test_0.npz')                        # not there: goes on
        np.savez(d + '/test_0.npz', v=v)
        try:
            keep(d + '/test_0.npz')
        except SystemExit:
            pass
        else:
            raise AssertionError('keep(): an existing capture must stop the run')
    print('cpubus selftest: spikes, skew, capture guard OK')


def main():
    if sys.argv[1:] == ['selftest']:
        return selftest()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['setup', 'run', 'decode', 'check', 'reset', 'retable', 'where', 'nmi', 'cold'])
    ap.add_argument('args', nargs='*')
    ap.add_argument('-o')
    ap.add_argument('--first', type=int, default=0)
    ap.add_argument('--count', type=int, default=1000000)
    ap.add_argument('--wiring', choices=sorted(WIRINGS), default='w15')
    ap.add_argument('--scale', type=float, help='time base in s / div (default: the wiring\'s; 1 ms, w17 200 us)')
    ap.add_argument('--pos', type=float, help='nmi: time base position in s (default -5e-6; see setup())')
    ap.add_argument('--turns', help='nmi: A:B, a HIGH pulse on INTE2 of A ... B turns of gpiopulse (wiring w19)')
    ap.add_argument('--gap', type=float, default=30.0, help='nmi --turns: us from the short pulse to the long one')
    ap.add_argument('--sure', type=float, default=8.0, help='nmi --turns: the long pulse in us (0: none)')
    ap.add_argument('--fclk', type=float, default=1.5e6, help='reset: CPU clock after reset (states per second)')
    ap.add_argument('--port', default=benchhost.EPROM_PORT, help='reset: the EPROM emulator (on the bench host)')
    a = ap.parse_args()
    global W
    W = WIRINGS[a.wiring]
    if a.cmd == 'decode':
        z = np.load(a.args[0])
        print('\n'.join(table(decode(z['v'], float(z['xi']), float(z['xo'])), hibits(z['v']) if 'hi' in W else None,
                              spikes(z['v'], float(z['xi'])) if 'hi' in W else None)))
        return
    if a.cmd == 'retable':                         # cpubus.py retable DIR: the cycle tables again from the raw records
        import glob
        for f in sorted(glob.glob(os.path.join(a.args[0], 'test_*.npz')) + glob.glob(os.path.join(a.args[0], 'nmi_*.npz'))):
            z = np.load(f)
            v, xi, xo = z['v'], float(z['xi']), float(z['xo'])
            an = {k: z[k] for k in z.files if k.startswith('an')}
            lines = table(decode(v, xi, xo, an), hibits(v, xi, xo, an) if 'hi' in W else None,
                          spikes(v, xi, xo, an) if 'hi' in W else None)
            open(f[:-4] + '.txt', 'w').write('\n'.join(lines) + '\n')
        return
    if a.cmd == 'check':                           # cpubus.py check batches.json K DIR/test_K.npz
        j = json.load(open(a.args[0]))
        img = next(img for s, n, img in j['batches'] if s == int(a.args[1]))
        z = np.load(a.args[2])
        print(check(z['v'], decode(z['v'], float(z['xi']), float(z['xo'])), bytes.fromhex(img), an=z,
                    xi=float(z['xi']), xo=float(z['xo']))[1])
        return
    if a.cmd == 'reset':                           # cpubus.py reset image.bin N -o DIR
        W = WIRINGS['w16']
        m = MSO()
        os.makedirs(a.o, exist_ok=True)
        setup_reset(m)
        bad = 0
        for k in range(int(a.args[1])):
            # /RESET also rises once when the emulator's controller restarts (the port opens), before the load: the
            # scope is armed after that, while the image is being sent
            ld = benchhost.eprom_start(a.args[0], a.port)
            time.sleep(10)                         # (the load takes about 12 s; /RESET is quiet and low by now)
            m.w(':SINGle')
            out = ld.communicate(timeout=120)[0]
            if 'Finished' not in out:
                print(f'reset {k}: the loader failed: {out.strip().splitlines()[-1] if out.strip() else "no output"}')
                m.w(':STOP')
                bad += 1
                continue
            r = capture(m)
            if r is None:
                print(f'reset {k}: no trigger')
                m.w(':STOP')
                bad += 1
                continue
            v, xi, xo, an = r
            keep(f'{a.o}/reset_{k}.npz')
            np.savez_compressed(f'{a.o}/reset_{k}.npz', v=v, xi=xi, xo=xo, **an)
            lines, verdict = reset_table(v, xi, xo, 1e9 / a.fclk)
            open(f'{a.o}/reset_{k}.txt', 'w').write('\n'.join(lines) + '\n')
            open(f'{a.o}/reset_{k}.chk', 'w').write(verdict + '\n')
            print(f'reset {k}: {len(lines)} bus cycles, sample {xi * 1e9:.2f} ns; {verdict}', flush=True)
            bad += 'FAILED' in verdict
        if bad:
            print(f'{bad} captures FAILED the probe check: do not interpret them')
        return
    if a.cmd == 'where':
        return where(a)
    if a.cmd == 'cold':
        W = WIRINGS['w16']
        m = MSO()
        os.makedirs(a.o, exist_ok=True)
        setup_reset(m)
        for k in range(int(a.args[0])):
            keep(f'{a.o}/cold_{k}.npz')
            m.w(':SINGle')
            print(f'cold {k}: armed on the rising edge of /RESET; switch the test board off (10 s or more) and on', flush=True)
            r = capture(m, timeout=600)
            if r is None:
                print(f'cold {k}: no trigger in 10 minutes')
                m.w(':STOP')
                return
            v, xi, xo, an = r
            np.savez_compressed(f'{a.o}/cold_{k}.npz', v=v, xi=xi, xo=xo, **an)
            lines, verdict = reset_table(v, xi, xo, 1e9 / a.fclk)
            open(f'{a.o}/cold_{k}.txt', 'w').write('\n'.join(lines) + '\n')
            open(f'{a.o}/cold_{k}.chk', 'w').write(verdict + '\n')
            print(f'cold {k}: {len(lines)} bus cycles, sample {xi * 1e9:.2f} ns; {verdict}', flush=True)
        return
    if a.cmd == 'nmi':
        W = WIRINGS['w19' if a.turns else 'w18']
        if a.turns:
            import random
            lo, hi = (int(x) for x in a.turns.split(':'))
            benchhost.pin_hold()
        j = json.load(open(a.args[0]))
        k, n = int(a.args[1]), int(a.args[2])
        img = next(img for s, _, img in j['batches'] if s == k)
        m = MSO()
        os.makedirs(a.o, exist_ok=True)
        setup(m, a.scale, a.pos)
        for c in ('DISPlay ON', 'COUPling DC', 'BWLimit OFF', 'SCALe 1', 'OFFSet 2.5'):
            m.w(f':CHANnel2:{c}')
        for i in range(n):
            keep(f'{a.o}/nmi_{k}_{i}.npz')
            subprocess.run(benchhost.ssh() + [f'cd ~/itest && python3 itest.py load {os.path.basename(a.args[0])} --first {k} --dev {MIDI}'],
                           check=True, capture_output=True)
            m.w(':SINGle')
            time.sleep(0.3)
            call = subprocess.Popen(benchhost.ssh() + [f'cd ~/itest && python3 remon.py --dev {MIDI} --timeout 6 call 0xC000'],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            time.sleep(1.0 + 0.137 * i)                  # (the code is in its loop; the edge falls where it falls)
            host = ''
            if a.turns:
                host = benchhost.pin_pulse(random.Random(1000 * k + i).randint(lo, hi), a.gap, a.sure)
            else:
                benchhost.nmi_pulse(1.0)
            back = call.communicate(timeout=20)[0].strip()
            r = capture(m)
            if r is None:
                print(f'nmi {k} / {i}: no trigger (the call: {back})')
                m.w(':STOP')
                continue
            v, xi, xo, an = r
            np.savez_compressed(f'{a.o}/nmi_{k}_{i}.npz', v=v, xi=xi, xo=xo, **an)
            cyc = decode(v, xi, xo, an)
            open(f'{a.o}/nmi_{k}_{i}.txt', 'w').write('\n'.join(table(cyc, hibits(v, xi, xo, an), spikes(v, xi, xo, an))) + '\n')
            ok, verdict = check(v, cyc, bytes.fromhex(img), an=an, xi=xi, xo=xo)
            open(f'{a.o}/nmi_{k}_{i}.chk', 'w').write(verdict + '\n' + (f'pulse: {host}\n' if host else ''))
            print(f'nmi {k} / {i}: {len(cyc)} bus cycles; the call: {back}; {host}; {verdict}', flush=True)
        if a.turns:
            benchhost.pin_release()
        return
    m = MSO()
    if a.cmd == 'setup':
        setup(m)
        print(m.q(':SYSTem:ERRor?'))
        return
    j = json.load(open(a.args[0]))
    os.makedirs(a.o, exist_ok=True)
    setup(m, a.scale)
    bad = 0
    for s, n, img in j['batches']:
        if not a.first <= s < a.first + a.count:
            continue
        keep(f'{a.o}/test_{s}.npz')                         # before anything is sent to the chip
        subprocess.run(benchhost.ssh() + [f'cd ~/itest && python3 itest.py load {os.path.basename(a.args[0])} --first {s} --dev {MIDI}'],
                       check=True, capture_output=True)
        for attempt in range(3):                        # a USB timeout of the scope: clear the link, take the test again
            try:
                m.w(':SINGle')
                time.sleep(0.3)
                subprocess.run(benchhost.ssh() + [f'cd ~/itest && python3 remon.py --dev {MIDI} call 0xC000'], check=True,
                               capture_output=True)
                r = capture(m)
                break
            except (OSError, ValueError) as e:
                print(f'test {s}: scope link error ({e}); cleared: {m.clear()}', flush=True)
                setup(m, a.scale)
                subprocess.run(benchhost.ssh() + [f'cd ~/itest && python3 itest.py load {os.path.basename(a.args[0])} --first {s} --dev {MIDI}'],
                               check=True, capture_output=True)
        else:
            raise SystemExit(f'test {s}: the scope link does not come back')
        if r is None:
            print(f'test {s}: no trigger')
            m.w(':STOP')
            continue
        v, xi, xo, an = r
        np.savez_compressed(f'{a.o}/test_{s}.npz', v=v, xi=xi, xo=xo, **an)
        cyc = decode(v, xi, xo)
        lines = table(cyc, hibits(v) if 'hi' in W else None, spikes(v, xi) if 'hi' in W else None)
        open(f'{a.o}/test_{s}.txt', 'w').write('\n'.join(lines) + '\n')
        ok, verdict = check(v, cyc, bytes.fromhex(img), an=an, xi=xi, xo=xo)
        open(f'{a.o}/test_{s}.chk', 'w').write(verdict + '\n')
        print(f'test {s}: {len(lines)} bus cycles, sample {xi * 1e9:.2f} ns; {verdict}', flush=True)
        if not ok:
            bad += 1
    if bad:
        print(f'{bad} captures FAILED the probe check: do not interpret them')


if __name__ == '__main__':
    main()
