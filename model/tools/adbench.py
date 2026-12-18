#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The A/D converter on the test board (docs/upd78312/test-board.md), through the monitor (fw/remon/prog/adconv.asm).

  adbench.py fw ADM [N]      N samples (default 64), each: stop, start, a fixed delay, read ADCR (mode 0 of adconv.asm)
  adbench.py seq ADM [N]     one start, N conversions: result and number of polls of ADF per conversion
  adbench.py all [-o FILE]   every input with FR = 1 and FR = 0, both ways; JSON to FILE
  --emu                      against the system emulator ($SYS_EMU, model/tools/cpuroot.py) with the monitor image
                             instead of the test board (ADBENCH_EMU_ARGS: the emulator's options, e.g. the inputs' values)

ADM (hex) without CS: 13H = AN1, FR = 1, select mode, 15H = AN2; FR is bit 4 (11H / 15H -> 01H / 05H ... see NEC's
Figure 4-58).  The monitor EPROM (build/remon/remon.bin) must be loaded in the EPROM emulator.
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import benchhost

PROG = os.path.join(WORK, 'build', 'remon', 'adconv.bin')
EMU = False


def remon(args):
    """one remon.py command; its output"""
    if EMU:
        r = subprocess.run([sys.executable, os.path.join(ROOT, 'fw', 'remon', 'remon.py'), '--emu', *args.split()],
                           capture_output=True, text=True)
    else:
        r = benchhost.run(f'cd ~/itest && python3 remon.py --dev {benchhost.MIDI} {args}', capture_output=True, text=True)
    if r.returncode:
        sys.exit(f'remon {args.split()[0]}: {(r.stdout + r.stderr).strip()}')
    return r.stdout


def hexbytes(text):
    """the data bytes of a `read` output (lines "ADDR: xx xx ...")"""
    out = []
    for line in text.splitlines():
        if ':' in line:
            out += [int(x, 16) for x in line.split(':', 1)[1].split()[:16] if len(x) == 2]
    return out


def load():
    if not EMU:
        code = open(PROG, 'rb').read().rstrip(b'\0')
        remon('write 0xC000 ' + ' '.join(f'{b:02X}' for b in code))


def run_emu(adm, n, mode, k):
    """the emulator keeps no state between two runs: program, parameters, call and read in one"""
    sys.path.insert(0, os.path.join(ROOT, 'fw', 'remon'))
    import remon as R
    code = open(PROG, 'rb').read().rstrip(b'\0')
    reqs = [R.q_write(0xc000 + i, code[i:i + 64]) for i in range(0, len(code), 64)]
    reqs += [R.q_write(0xc0f0, bytes([adm, n, mode])), R.q_call(0xc000)]
    reqs += [R.q_read(0xd100 + i, min(64, k - i)) for i in range(0, k, 64)]
    rep = R.Emulator(extra=os.environ.get('ADBENCH_EMU_ARGS', '').split()).xfer(reqs)
    return [b for cmd, p in rep if cmd == 0x41 for b in p[2:]]


def run(adm, n, mode):
    k = n * (2 if mode else 1)
    if EMU:
        d = run_emu(adm, n, mode, k)
    else:
        remon(f'write 0xC0F0 {adm:02X} {n:02X} {mode:02X}')
        remon('call 0xC000')
        d = hexbytes(remon(f'read 0xD100 {k}'))[:k]
    return d if not mode else list(zip(d[0::2], d[1::2]))


def stat(v):
    return f'min {min(v):02X} max {max(v):02X} mean {sum(v) / len(v):.2f} ({len(v)} values)'


def main():
    global EMU
    a = sys.argv[1:]
    if '--emu' in a:
        EMU = True
        a.remove('--emu')
    out = None
    if '-o' in a:
        out = a[a.index('-o') + 1]
        del a[a.index('-o'):a.index('-o') + 2]
    if not a or a[0] not in ('fw', 'seq', 'all'):
        sys.exit(__doc__)
    load()
    if a[0] == 'all':
        res = {}
        for ch in range(4):
            for fr in (1, 0):
                adm = 0x01 | ch << 1 | fr << 4
                f = run(adm, 64, 0)
                s = run(adm, 64, 1)
                res[f'{adm:02X}'] = dict(input=ch, fr=fr, fw=f, seq=s)
                print(f'ADM {adm:02X}  AN{ch} FR={fr}  start and delay: {stat(f)}')
                print(f'                     per conversion:    {stat([r for r, _ in s])}; polls: first {s[0][1]}, '
                      f'then min {min(p for _, p in s[1:])} max {max(p for _, p in s[1:])}')
        if out:
            json.dump(res, open(out, 'w'), indent=1)
        return
    adm = int(a[1], 16)
    n = int(a[2]) if len(a) > 2 else 64
    d = run(adm, n, a[0] == 'seq')
    print(' '.join(f'{x:02X}' for x in d) if a[0] == 'fw' else ' '.join(f'{r:02X}/{p}' for r, p in d))


if __name__ == '__main__':
    main()
