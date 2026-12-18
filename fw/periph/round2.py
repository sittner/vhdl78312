#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The second round's sfrseq jobs on the test board as bus captures: `round2.py PREFIX [N]` runs every job of
periph.SEQS whose name starts with PREFIX (e.g. P18, P22a) N times (default 1) through pcap.run, into
build/periph/bench/r2/<job id>/.  The parameters are checked by periph.seq (the whitelist) before anything is sent."""
import argparse
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import periph as P
import pcap


def main():
    pre, n = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 1
    for name, (a, smp, k, b) in P.SEQS.items():
        if not name.startswith(pre):
            continue
        par = P.seq(a, smp, k, b)
        jid = name.split()[0]
        ns = argparse.Namespace(name='sfrseq', pad=0, par=' '.join(f'{x:02X}' for x in par), n=n,
                                o=f'build/periph/bench/{os.environ.get("ROUND", "r2")}/{jid}', stim=None, run=0.1, scale=2e-4, pos=-5e-6)
        print(name, flush=True)
        pcap.run(ns)


if __name__ == '__main__':
    main()
