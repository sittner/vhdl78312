#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The bench captures the checks read, as one archive in git (fw/captures/README.md).

  captures.py unpack PATH...   for every PATH (as a make target's NEED_ line names it) that is missing in the work
                               tree: its set from fw/captures/captures.tar.xz. A set that is there is never touched
  captures.py pack ASSETS      writes the archive again from the full capture sets under the folder ASSETS: the files
                               of fw/captures/files.txt, of a .npz only the arrays its line names"""
import io
import os
import shutil
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from cpuroot import WORK  # noqa: E402  the inputs' place: the work tree (model/tools/cpuroot.py)

DIR = os.path.join(HERE, '..', '..', 'fw', 'captures')
ARCHIVE, FILES = os.path.join(DIR, 'captures.tar.xz'), os.path.join(DIR, 'files.txt')
SETS = ('cpubus_bench_2026-11-17', 'cpubus_bench_2026-11-26b', 'captures/2026-11-28/periph')


def unpack(paths):
    assets = os.path.join(WORK, 'assets')
    want = [s for s in SETS if os.path.join('assets', s) in [os.path.normpath(p) for p in paths]
            and not os.path.lexists(os.path.join(assets, s))]
    if not want or not os.path.exists(ARCHIVE):
        return
    os.makedirs(assets, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix='.unpack-', dir=assets)        # complete or not there: moved into place at the end
    try:
        with tarfile.open(ARCHIVE) as t:
            t.extractall(tmp, [m for m in t if any(m.name.startswith(s + '/') for s in want)], filter='data')
        for s in want:
            dst = os.path.join(assets, s)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            try:
                os.rename(os.path.join(tmp, s), dst)
            except OSError:
                if not os.path.isdir(dst):                       # (else another make of the same tree was first)
                    raise
            print(f'captures: assets/{s} unpacked from fw/captures/captures.tar.xz (the files the checks read)', flush=True)
    finally:
        shutil.rmtree(tmp)


def pack(assets):
    import numpy as np
    with tarfile.open(ARCHIVE, 'w:xz', preset=9, format=tarfile.USTAR_FORMAT) as t:
        for ln in open(FILES):
            if not ln.strip() or ln.startswith('#'):
                continue
            name, *keep = ln.split()
            src = os.path.join(assets, name)
            if keep:
                z, b = np.load(src), io.BytesIO()
                np.savez(b, **{k: z[k] for k in keep[0].split(',')})     # (stored: xz packs it better than deflate)
                data = b.getvalue()
            else:
                data = open(src, 'rb').read()
            i = tarfile.TarInfo(name)
            i.size, i.mode = len(data), 0o644
            t.addfile(i, io.BytesIO(data))


if __name__ == '__main__':
    if sys.argv[1:2] == ['unpack']:
        unpack(sys.argv[2:])
    elif sys.argv[1:2] == ['pack'] and len(sys.argv) == 3:
        pack(sys.argv[2])
    else:
        sys.exit(__doc__)
