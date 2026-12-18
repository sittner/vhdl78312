#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Group 3 of the third part (the NMI round): one program per call with one NMI pulse from the bench host (GPIO17 ->
BC548 -> NMI, pin 17: the CPU session's NMI pinning, CH2 on pin 17), captured.  NOT FOR THE PINNING w19 / w18t (the
stimulus is on pin 20 there): the run refuses unless NMIRUN_PIN17=1 says the stimulus and CH2 are on pin 17.

  nmirun.py wdnmi WDMV N        WDM.PRC against NMI (wdnmi.asm; WDMV 80H / 90H); scope on the marker, 10 ms window
  nmirun.py stopnmi WDMV N      STOP released by NMI (stopnmi.asm; WDMV 80H / 00H / 02H): STOP NEEDS THE USER'S WORD
                                PER RUN; scope on CH2's falling edge, 50 ms window (2 ms in front of the edge)
  nmirun.py check               the leads check (W17): monitor idle, scope on CH2's falling edge, one pulse: CH2 must
                                show the edge and the bus the NMI entry (a fetch from the RAM slot CF00H: A13 A12 A9 A8
                                = 0011, low byte 00) within a few hundred states behind it
Records: build/periph/bench/g3/<name>_<WDMV>_K.{npz,txt,json}; the json has the log entries and, for stopnmi, the
states from the NMI edge (CH2's 1.4 V crossing) to the first ALE behind it."""
import json, os, subprocess, sys, time
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import periph as P
import pcap
C = pcap.C
import benchhost


def check():
    out = 'build/periph/bench/g3'
    os.makedirs(out, exist_ok=True)
    print(benchhost.nmi_init())
    m = C.MSO()
    C.setup(m, 2e-4, -5e-4)
    for c in (':TRIGger:MODE EDGE', ':TRIGger:EDGE:SOURce CHANnel2', ':TRIGger:EDGE:SLOPe NEGative', ':TRIGger:EDGE:LEVel 1.4'):
        m.w(c)
    m.w(':SINGle')
    time.sleep(0.5)
    benchhost.nmi_pulse(1.0)
    cap = C.capture(m)
    if cap is None:
        sys.exit('check: no falling edge on CH2: the stimulus or CH2 is not on the pin the pulse drives')
    v, xi, xo, an = cap
    k = 0
    while os.path.exists(f'{out}/check_{k}.npz'):
        k += 1
    np.savez_compressed(f'{out}/check_{k}.npz', v=v, xi=xi, xo=xo, **an)
    cyc = C.decode(v, xi, xo, an)
    hb = C.hibits(v, xi, xo, an)
    lines = C.table(cyc, hb)
    open(f'{out}/check_{k}.txt', 'w').write('\n'.join(lines) + '\n')
    y, axi, axo = C.volts(an, 2)
    fe = np.flatnonzero((y[:-1] > C.THR) & (y[1:] <= C.THR))
    te = (axo + (fe[0] + 0.5) * axi) * 1e9
    hit = [l for l in lines if 'A0-7=00 ' in l and 'A13,12,9,8=0011' in l and ' F ' in l]
    print(f'CH2 falls at {te / 1e3:+.2f} us from the trigger; fetches of CF00H in the record: {len(hit)}')
    for l in hit[:2]:
        print('  ' + l)
    print('leads check: ' + ('OK' if hit else 'NO NMI ENTRY SEEN'))


def main():
    if sys.argv[1:] == ['check']:
        return check()
    name, wdmv, n = sys.argv[1], int(sys.argv[2], 16), int(sys.argv[3])
    if os.environ.get('NMIRUN_PIN17') != '1':
        sys.exit('nmirun: the stimulus and CH2 must be on NMI (pin 17); set NMIRUN_PIN17=1 once they are')
    out = 'build/periph/bench/g3'
    os.makedirs(out, exist_ok=True)
    code = P.build(name, 0, mark=True, defs=(('WDMV', wdmv),))
    nres = 25
    benchhost.put(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pijob.py'), 'itest/')
    print(benchhost.nmi_init())
    m = C.MSO()
    if name == 'stopnmi':
        C.setup(m, 5e-3, -2e-3)
        for c in (':TRIGger:MODE EDGE', ':TRIGger:EDGE:SOURce CHANnel2', ':TRIGger:EDGE:SLOPe NEGative',
                  ':TRIGger:EDGE:LEVel 1.4'):
            m.w(c)
    elif name == 'nmiwd':                                      # the marker is long before the pulse: no capture
        m = None
    else:
        C.setup(m, 1e-3, -1e-3)
    k = 0
    for _ in range(n):
        while os.path.exists(f'{out}/{name}_{wdmv:02X}_{k}.npz') or os.path.exists(f'{out}/{name}_{wdmv:02X}_{k}.json'):
            k += 1
        base = f'{out}/{name}_{wdmv:02X}_{k}'
        if m is not None:
            m.w(':SINGle')
            time.sleep(0.3)
        js = json.dumps([dict(code=bytes(code).hex(), par=[], nres=nres, stim=[], run=5.0)])
        job = subprocess.Popen(benchhost.SSH + ['cd ~/itest && python3 pijob.py ' + benchhost.MIDI], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        job.stdin.write(js)
        job.stdin.close()
        time.sleep(1.2)
        benchhost.nmi_pulse(1.0)
        res = json.loads(job.stdout.read() or '[{"error": "no output"}]')[0]
        log = [] if not isinstance(res, list) else [(res[1 + 3 * i], res[2 + 3 * i] << 8 | res[3 + 3 * i]) for i in range(min(res[0], 8))]
        cap = C.capture(m) if m is not None else None
        rec = dict(name=name, wdmv=wdmv, result=res, log=log)
        if cap is not None:
            v, xi, xo, an = cap
            np.savez_compressed(base + '.npz', v=v, xi=xi, xo=xo, **an)
            z = np.load(base + '.npz')
            cyc = C.decode(v, xi, xo, an)
            open(base + '.txt', 'w').write('\n'.join(C.table(cyc, C.hibits(v, xi, xo, an))) + '\n')
            if name == 'stopnmi':                               # the NMI edge and the cycles around it, in states
                y, axi, axo = C.volts(z, 2)
                fe = np.flatnonzero((y[:-1] > C.THR) & (y[1:] <= C.THR))
                te = axo + (fe[0] + 0.5) * axi if len(fe) else None
                ts = [t * 1e-9 for t, *_ in cyc]
                before = [t for t in ts if te is not None and t < te]
                after = [t for t in ts if te is not None and t > te]
                rec.update(edge_s=te, last_before_states=(te - before[-1]) * 6e6 if before else None,
                           first_after_states=(after[0] - te) * 6e6 if after else None)
        json.dump(rec, open(base + '.json', 'w'), indent=1)
        print(base, rec.get('first_after_states'), log, flush=True)
        if cap is None and m is not None:
            m.w(':STOP')


if __name__ == '__main__':
    main()
