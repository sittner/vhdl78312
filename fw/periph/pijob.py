#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Runs on the bench host beside remon.py (~/itest): a list of jobs from stdin as JSON, the results to stdout as JSON.
One job: {"code": hex, "par": [bytes], "nres": n, "stim": [[seconds after the call request, hex bytes]], "run": seconds}
= load the code at C000 (only when it differs from the job before), parameters to C0F0, call C000, send the stimulus
bytes raw while the routine runs, wait for the call's reply, read nres bytes from D100.  (fw/periph/periph.py bench)"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import remon as R

dev = R.Device(sys.argv[1] if len(sys.argv) > 1 else '/dev/snd/midiC1D0')
mon = R.Monitor(dev)
last = None
out = []
for job in json.load(sys.stdin):
    try:
        code = bytes.fromhex(job['code'])
        if code != last:
            mon.write(0xc000, code)
            last = code
        mon.write(0xc0f0, bytes(job['par']))
        t0 = time.time()
        os.write(dev.fd, R.q_call(0xc000))
        for dt, hx in sorted(job.get('stim', [])):
            time.sleep(max(0.0, t0 + dt - time.time()))
            if hx.startswith('gpio'):                   # sixth part, B11: the GPIO17 stimulus (rxgap L1 H L2, us)
                import subprocess
                subprocess.run([os.path.join(os.path.dirname(os.path.abspath(__file__)), 'rxgap')] + hx.split()[1:],
                               capture_output=True)
            else:
                os.write(dev.fd, bytes.fromhex(hx))
        d = dev.read_msg(job.get('run', 0.05) + 2.0)
        if d is None or d[0] != R.CALL + 0x40:
            raise R.MonError(f'no reply to the call ({d})')
        out.append(list(mon.read(0xd100, job['nres'])))
    except Exception as e:                                  # the monitor may need a moment (stray stimulus bytes)
        out.append({'error': str(e)})
        time.sleep(1.0)
        dev.buf = b''
        last = None
print(json.dumps(out))
