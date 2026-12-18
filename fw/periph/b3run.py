#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""B3 of the fourth bench round: G-1 / G-2 and
repeated TRG calls. The stimulus (GPIO17 -> BC548) and CH2 on pin 20 (INTE2). `trg` + MARK (ADM = D3H, TMC0 = 02H; its
wait loop also tests ADIC.7: result +13 = 1 if ADF came before EXIF2). The pin is held low (`benchhost.pin_hold`) before
the call; about 1.2 s after it one HIGH pulse of TURNS turns of gpiopulse's loop (too short for the remover by q54's
boundary of 41 ... 45 turns then; a turn measured 2026-11-28 evening took about 61 ns by the host's counter, so 2 ... 8), GAP us later the sure pulse (8 us) whose falling edge sets EXIF2 and the marker. G-2 (the
converter's trigger in front of the remover): the short pulse restarts the converter, ADF comes about 120 states later,
+13 = 1. G-1: +13 = 0. The scope window holds both pulses (GAP = 1000 us). Ends with the pin released (high, idle).
  b3run.py TURNS N        records build/periph/bench/b3/trg_tTURNS_K.{npz,txt,json}"""
import json, os, subprocess, sys, time
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import periph as P
import pcap
C = pcap.C
import benchhost


def main():
    turns, n = int(sys.argv[1]), int(sys.argv[2])
    out = os.environ.get('B3OUT', 'build/periph/bench/b3')
    os.makedirs(out, exist_ok=True)
    code = P.build('trg', 0, mark=True)
    benchhost.put(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pijob.py'), 'itest/')
    m = C.MSO()
    C.setup(m, 2e-4, -1.5e-3)                  # the window from about -1.67 ms to +0.13 ms around the marker (p14run's)
    k = 0
    try:
        for _ in range(n):
            while os.path.exists(f'{out}/trg_t{turns}_{k}.npz') or os.path.exists(f'{out}/trg_t{turns}_{k}.json'):
                k += 1
            print(benchhost.pin_hold())
            m.w(':SINGle')
            time.sleep(0.3)
            js = json.dumps([dict(code=bytes(code).hex(), par=[0xd3, 0x02], nres=14, stim=[], run=3.0)])
            job = subprocess.Popen(benchhost.SSH + ['cd ~/itest && python3 pijob.py ' + benchhost.MIDI], stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            job.stdin.write(js)
            job.stdin.close()
            time.sleep(1.2)
            line = benchhost.pin_pulse(turns, 1000.0, 8.0)
            res = json.loads(job.stdout.read())[0]
            cap = C.capture(m)
            base = f'{out}/trg_t{turns}_{k}'
            if cap is None:
                print(f'{base}: no trigger; result {res}; {line}')
                json.dump(dict(turns=turns, result=res, gp=line, edges=None), open(base + '.json', 'w'), indent=1)
                m.w(':STOP')
                continue
            v, xi, xo, an = cap
            np.savez_compressed(base + '.npz', v=v, xi=xi, xo=xo, **an)
            z = np.load(base + '.npz')
            ed, cyc = pcap.edges_states(z)
            open(base + '.txt', 'w').write('\n'.join(C.table(cyc, C.hibits(v, xi, xo, an), C.spikes(v, xi, xo, an))) + '\n')
            json.dump(dict(adm=0xd3, tmc=0x02, turns=turns, result=res, gp=line, edges=ed), open(base + '.json', 'w'), indent=1)
            print(f'{base}: result {res}; gp {line}; INTE2 {[(round(t, 1), s[0]) for t, s in (ed or {}).get("INTE2", [])][:6]}',
                  flush=True)
    finally:
        print(benchhost.pin_release())
        print(benchhost.nmi_init())


if __name__ == '__main__':
    main()
