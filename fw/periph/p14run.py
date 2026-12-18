#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""P14 on the test board: arm the scope on the marker (written right behind the found EXIF2), run `trg` + MARK through
pijob in the background, give one pulse on pin 20 (benchhost.nmi_pulse: GPIO17 -> BC548; the user moved it to pin 20),
capture.  build/periph/bench/p14/trg_K.npz / .txt / .json.  Usage: p14run.py N [ADM TMC0]"""
import json, os, subprocess, sys, time
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import periph as P
import pcap
C = pcap.C
import benchhost


def main():
    n = int(sys.argv[1])
    adm, tmc = (int(sys.argv[2], 16), int(sys.argv[3], 16)) if len(sys.argv) > 3 else (0xd3, 0x02)
    out = os.environ.get('P14OUT', 'build/periph/bench/p14')
    os.makedirs(out, exist_ok=True)
    code = P.build('trg', 0, mark=True)
    benchhost.put(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pijob.py'), 'itest/')
    print(benchhost.nmi_init())
    m = C.MSO()
    C.setup(m, 2e-4, -1.5e-3)                  # the edge comes before the marker: open the window in front of it
    k = 0
    for _ in range(n):
        while os.path.exists(f'{out}/trg_{k}.npz'):
            k += 1
        m.w(':SINGle')
        time.sleep(0.3)
        js = json.dumps([dict(code=bytes(code).hex(), par=[adm, tmc], nres=14, stim=[], run=3.0)])
        job = subprocess.Popen(benchhost.SSH + ['cd ~/itest && python3 pijob.py ' + benchhost.MIDI], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        job.stdin.write(js)
        job.stdin.close()
        time.sleep(1.2)                         # load and call done; the routine waits up to about 2 s
        benchhost.nmi_pulse(1.0)
        res = json.loads(job.stdout.read())[0]
        cap = C.capture(m)
        if cap is None:
            print(f'trg {k}: no trigger; result {res}')
            m.w(':STOP')
            continue
        v, xi, xo, an = cap
        np.savez_compressed(f'{out}/trg_{k}.npz', v=v, xi=xi, xo=xo, **an)
        z = np.load(f'{out}/trg_{k}.npz')
        ed, cyc = pcap.edges_states(z)
        open(f'{out}/trg_{k}.txt', 'w').write('\n'.join(C.table(cyc, C.hibits(v, xi, xo, an), C.spikes(v, xi, xo, an))) + '\n')
        json.dump(dict(adm=adm, tmc=tmc, result=res, edges=ed), open(f'{out}/trg_{k}.json', 'w'), indent=1)
        print(f'trg {k}: result {res}; INTE2 edges {[(round(t, 1), s[0]) for t, s in ed.get("INTE2", [])][:4]}', flush=True)


if __name__ == '__main__':
    main()
