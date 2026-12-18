#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Agilent/Keysight MSO-X 3000 over USBTMC (/dev/usbtmc0), plain SCPI without extra packages: the link to the scope
every capture tool of the CPU's bench uses (cpubus.py); a superproject may add its own bus decoders on top.

The scope hangs on the bench host (benchhost.py). `Scope()` starts `scope.py relay` there over ssh and sends every
write, read and link ioctl through it; `Scope('/dev/usbtmc0')` opens a device of this machine (that is what the relay
does).

  scope.py idn | err [--dev DEV]  the scope's identity / the oldest entry of its error queue
  scope.py relay                  (on the bench host) serve /dev/usbtmc0 on stdin / stdout for Scope() of another machine
"""
import os
import struct
import subprocess
import sys
import time

import numpy as np


class Scope:
    def __init__(self, dev=None):
        """dev = a USBTMC device of this machine; None = the scope of the bench host, through its relay"""
        self.fd = self.relay = None
        if dev is not None:
            self.fd = os.open(dev, os.O_RDWR)
        else:
            import benchhost
            self.relay = subprocess.Popen(benchhost.ssh() + [f'python3 -u {benchhost.DIR}/model/tools/scope.py relay'],
                                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
            if self._answer() != b'ready':
                raise OSError(f'no scope relay on {benchhost.host()} (benchhost.py check)')

    def _take(self, n):
        out = b''
        while len(out) < n:
            chunk = self.relay.stdout.read(n - len(out))
            if not chunk:
                raise OSError('the scope relay ended')
            out += chunk
        return out

    def _answer(self):
        """one answer of the relay: its data, or OSError with the relay's error number"""
        ok, n = struct.unpack('<BI', self._take(5))
        data = self._take(n)
        if not ok:
            raise OSError(int(data), os.strerror(int(data)))
        return data

    def _write(self, data):
        if self.relay is None:
            os.write(self.fd, data)
        else:
            self.relay.stdin.write(b'W' + struct.pack('<I', len(data)) + data)
            self._answer()

    def _read(self):
        if self.relay is None:
            return os.read(self.fd, 1 << 20)
        self.relay.stdin.write(b'R' + struct.pack('<I', 0))
        return self._answer()

    def _ioctl(self, nr):
        if self.relay is None:
            import fcntl
            fcntl.ioctl(self.fd, 91 << 8 | nr)
        else:
            self.relay.stdin.write(b'I' + struct.pack('<I', nr))
            self._answer()

    def clear(self):
        """bring the USBTMC link back after a timeout or a protocol error (the scope then answers every query with
        an empty string): abort the pending transfer, device clear, clear the endpoint halts, *CLS"""
        for nr in (4, 2, 7, 6):                         # USBTMC_IOCTL_ABORT_BULK_IN, CLEAR, CLEAR_IN_HALT, CLEAR_OUT_HALT
            try:
                self._ioctl(nr)
            except OSError:
                pass
        time.sleep(1)
        self.w('*CLS')
        time.sleep(0.5)
        return self.q('*IDN?')

    def w(self, c):
        self._write((c + '\n').encode())

    def rd(self):
        """one answer: a text line, or a definite-length block with the newline the scope sends behind it (a block
        left without its newline makes the next command a "Query INTERRUPTED", error -410)"""
        out = b''
        while True:
            chunk = self._read()
            out += chunk
            if out.startswith(b'#'):
                if len(out) < 2 or len(out) < 2 + int(out[1:2]):
                    continue
                nd = int(out[1:2])
                if len(out) >= 2 + nd + int(out[2:2 + nd]) + 1:
                    return out
            elif not chunk or chunk.endswith(b'\n'):
                return out

    def q(self, c):
        self.w(c)
        return self.rd().decode(errors='replace').strip()

    def block(self, c):
        self.w(c)
        raw = self.rd()
        nd = int(raw[1:2])
        return raw[2 + nd:2 + nd + int(raw[2:2 + nd])]

    def wave(self, src):
        """raw samples of a channel or pod: (uint8 data, x increment, x origin, preamble)"""
        for c in (f':WAVeform:SOURce {src}', ':WAVeform:FORMat BYTE', ':WAVeform:POINts:MODE RAW', ':WAVeform:POINts MAX'):
            self.w(c)
        pre = self.q(':WAVeform:PREamble?').split(',')
        return np.frombuffer(self.block(':WAVeform:DATA?'), np.uint8), float(pre[4]), float(pre[5]), pre


def relay(dev='/dev/usbtmc0'):
    """serve DEV on stdin / stdout. Request: one letter and a 32-bit number (little endian): W n + n bytes = write,
    R 0 = one read, I nr = USBTMC ioctl nr. Answer: a byte (1 = done, 0 = OSError), a 32-bit length, the data (read
    data, or the error number as text). The first answer, unasked, is "ready"."""
    import fcntl
    rd, wr = sys.stdin.buffer, sys.stdout.buffer

    def answer(ok, data=b''):
        wr.write(struct.pack('<BI', ok, len(data)) + data)
        wr.flush()

    def take(n):
        out = b''
        while len(out) < n:
            chunk = rd.read(n - len(out))
            if not chunk:
                raise SystemExit(0)
            out += chunk
        return out
    try:
        fd = os.open(dev, os.O_RDWR)
    except OSError as e:
        answer(0, str(e.errno).encode())
        return
    answer(1, b'ready')
    while True:
        op, n = struct.unpack('<cI', take(5))
        try:
            if op == b'W':
                os.write(fd, take(n))
                answer(1)
            elif op == b'R':
                answer(1, os.read(fd, 1 << 20))
            elif op == b'I':
                fcntl.ioctl(fd, 91 << 8 | n)
                answer(1)
            else:
                raise SystemExit(f'scope.py relay: unknown request {op!r}')
        except OSError as e:
            answer(0, str(e.errno).encode())


def main():
    if sys.argv[1:] == ['relay']:
        return relay()
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['idn', 'err'])
    ap.add_argument('--dev', help='a USBTMC device of this machine (default: the bench host\'s scope)')
    a = ap.parse_args()
    print(Scope(a.dev).q('*IDN?' if a.cmd == 'idn' else ':SYSTem:ERRor?'))


if __name__ == '__main__':
    main()
