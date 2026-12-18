#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Host side of the monitor (fw/remon/remon.asm, README.md) on the test board (docs/upd78312/test-board.md). Standard
library only.

  remon.py --dev DEV ping
  remon.py --dev DEV read 0xE000 16 [-o file]
  remon.py --dev DEV write 0xC000 B9 5A B8 A5 56        consecutive addresses
  remon.py --dev DEV poke F007=90 F000=01 F001=23       single writes, in order, with the handshakes of the test board's
                                                        devices at F000-F007 and F800-F804 (README.md, "Protocol")
  remon.py --dev DEV call 0xC000                        code in the work RAM; prints A and X after its RET
  remon.py --dev DEV dump-irom -o irom.bin              the CPU's internal mask ROM (0000-1FFF), CRC check against the
                                                        image CPU_IROM (model/tools/cpuroot.py) when it is there
  remon.py --emu ...                                    the same against the system emulator ($SYS_EMU,
                                                        model/tools/cpuroot.py) running the monitor image
  remon.py --emu --emu-session FILE ...                 a session: every call replays FILE's requests from reset in front of
                                                        its own and appends its own to FILE (state carries over as on the
                                                        test board); --emu-queue appends without running (a set-up prefix)

Message: F0 7D 4D cmd <nibble pairs> F7 (a MIDI system-exclusive frame, 31 250 baud); the bytes of a message
(payload + checksum) sum to 0 mod 256. DEV is a raw MIDI device of the host (e.g. /dev/snd/midiC1D0)."""
import argparse
import os
import select
import subprocess
import sys
import tempfile
import time
import zlib

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK, sys_emu  # noqa: E402  build/ and the inputs: the work tree; the system emulator (model/tools/cpuroot.py)
IMAGE = os.path.join(WORK, 'build', 'remon', 'remon.bin')
IROM = os.environ.get('CPU_IROM') or os.path.join(WORK, 'build', 'irom-test', 'irom.bin')   # cpuroot.irom()'s place
PING, READ, WRITE, POKE, CALL, NAK = 0, 1, 2, 3, 4, 0x7e
ERRORS = {1: 'checksum', 2: 'unknown command', 3: 'protected address (8000-BFFF)', 4: 'length'}


class MonError(Exception):
    pass


def encode(cmd, payload=b''):
    body = bytes(payload) + bytes([-sum(payload) & 0xff])
    out = bytearray([0xf0, 0x7d, 0x4d, cmd])
    for b in body:
        out += bytes([b >> 4, b & 15])
    return bytes(out + b'\xf7')


def decode(msg):
    """(cmd, payload) of one message F0 .. F7, or None if it is not a valid monitor message"""
    if len(msg) < 7 or msg[:3] != b'\xf0\x7d\x4d' or msg[-1] != 0xf7 or (len(msg) - 5) % 2 or any(n > 15 for n in msg[4:-1]):
        return None
    body = bytes(msg[i] << 4 | msg[i + 1] for i in range(4, len(msg) - 1, 2))
    if sum(body) & 0xff:
        return None
    return msg[3], body[:-1]


def messages(data):
    i = 0
    while True:
        s = data.find(b'\xf0', i)
        e = data.find(b'\xf7', s) if s >= 0 else -1
        if e < 0:
            return
        yield data[s:e + 1]
        i = e + 1


# ---- requests --------------------------------------------------------------------------------------------------------------
def q_read(addr, n):
    return encode(READ, [addr >> 8, addr & 255, n & 255])


def q_write(addr, data):
    return encode(WRITE, [addr >> 8, addr & 255, *data])


def q_poke(pairs):
    p = []
    for a, v in pairs:
        p += [a >> 8, a & 255, v]
    return encode(POKE, p)


def q_call(addr):
    return encode(CALL, [addr >> 8, addr & 255])


def reply_len(req):
    """upper bound of the reply's length in MIDI bytes, and extra time in seconds (handshakes), for scheduling"""
    cmd, p = decode(req) or (None, b'')
    if cmd == READ and len(p) == 3:
        return 12 + 2 * (p[2] or 256), 0.0
    if cmd == POKE and len(p) % 3 == 0:
        return 16, 0.004 * sum(1 for i in range(0, len(p), 3) if p[i] == 0xf8 and p[i + 1] == 0x04)
    if cmd == CALL:
        return 16, 0.05            # the called code runs (instruction tests: about 20 ms per batch); the monitor does not listen
    return 16, 0.0


# ---- transports ------------------------------------------------------------------------------------------------------------
class Device:
    """raw MIDI device (e.g. /dev/snd/midiC1D0): request, then wait for the reply"""

    def __init__(self, path, timeout=2.0):
        self.fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
        self.timeout = timeout
        self.buf = b''

    def read_msg(self, timeout):
        end = time.time() + timeout
        while True:
            for m in messages(self.buf):
                self.buf = self.buf[self.buf.find(m) + len(m):]
                d = decode(m)
                if d:
                    return d
            left = end - time.time()
            if left <= 0 or not select.select([self.fd], [], [], left)[0]:
                return None
            self.buf += os.read(self.fd, 4096)

    def xfer(self, reqs):
        out = []
        for r in reqs:
            os.write(self.fd, r)
            n, extra = reply_len(r)
            d = self.read_msg(self.timeout + extra + (len(r) + n) * 320e-6)
            if d is None:
                raise MonError('no reply (is the monitor image in the EPROM socket, TxD -> interface IN and interface OUT -> RxD?)')
            out.append(d)
        return out


class Emulator:
    """the system emulator ($SYS_EMU, model/tools/cpuroot.py) with the monitor image: all requests of one call are
    scheduled in one run"""

    def __init__(self, image=IMAGE, extra=(), session=None, queue=False):
        # session: a file of earlier requests (one hex line each), replayed from reset in front of every xfer; the
        # requests of a successful xfer are appended (queue: appended only, nothing run, the replies faked as empty)
        self.session, self.queue = session, queue
        # SYS_EMU_ARGS: extra emulator options for every run (e.g. --cycle: state-by-state bus timing)
        self.image, self.extra, self.hello = image, list(extra) + os.environ.get('SYS_EMU_ARGS', '').split(), None
        self.call_time = None   # seconds a called routine may run (default: reply_len's 0.05 s); a caller may set it

    def xfer(self, reqs):
        hist = []
        if self.session and os.path.exists(self.session):
            for line in open(self.session):           # request hex [the call time it ran with]
                f = line.split()
                if f:
                    hist.append((bytes.fromhex(f[0]), float(f[1]) if len(f) > 1 else None))
        if self.queue:
            self._append(reqs)
            return [(decode(r)[0] + 0x40, bytes(8)) for r in reqs]
        got = self._run(hist + [(r, self.call_time) for r in reqs])
        for i, (cmd, p) in enumerate(got[:len(hist)]):
            if cmd == NAK:
                raise MonError(f'emulator session: request {i} of the history was refused')
        self._append(reqs)
        return got[len(hist):]

    def _append(self, reqs):
        if self.session:
            with open(self.session, 'a') as f:
                for r in reqs:
                    f.write(r.hex() + ('' if self.call_time is None else f' {self.call_time:g}') + '\n')

    def _run(self, reqs):
        with tempfile.TemporaryDirectory() as d:
            t, lines = 0.5, []
            for r, ct in reqs:
                lines.append(f'{t:.6f} ' + ' '.join(f'{b:02X}' for b in r))
                n, extra = reply_len(r)
                if ct is not None and (decode(r) or (None,))[0] == CALL:
                    extra = ct
                t += (len(r) + n) * 320e-6 + extra + 0.005
            self.sched = [float(x.split()[0]) for x in lines]         # the emulated second each request is sent at
            open(d + '/in.txt', 'w').write('\n'.join(lines) + '\n')
            res = subprocess.run([sys_emu(), '--irom', IROM, '--eprom', self.image, '--seconds', f'{t + 0.1:.3f}',
                                  '--midi-in', d + '/in.txt', '--midi-out', d + '/out.bin', *self.extra],
                                 cwd=WORK, capture_output=True, text=True)
            if 'FAULT' in res.stderr:
                raise MonError('emulator: ' + res.stderr[res.stderr.find('FAULT'):].splitlines()[0])
            got = [decode(m) for m in messages(open(d + '/out.bin', 'rb').read())]
        if not got or got[0] is None or got[0][0] != PING + 0x40:
            raise MonError('emulator: no hello message from the monitor')
        self.hello = got[0]
        if len(got) - 1 != len(reqs) or None in got:
            raise MonError(f'emulator: {len(got) - 1} valid replies for {len(reqs)} requests')
        return got[1:]


# ---- monitor ---------------------------------------------------------------------------------------------------------------
class Monitor:
    def __init__(self, transport):
        self.t = transport

    def _check(self, replies, want):
        for cmd, p in replies:
            if cmd == NAK:
                raise MonError('monitor refused: ' + ERRORS.get(p[0], f'error {p[0]}'))
            if cmd != want + 0x40:
                raise MonError(f'unexpected reply {cmd:02X}')
        return replies

    def ping(self):
        return self._check(self.t.xfer([encode(PING)]), PING)[0][1][0]

    def read(self, addr, n, block=64):
        reqs = [q_read(a, min(block, addr + n - a)) for a in range(addr, addr + n, block)]
        out = b''
        for (cmd, p), a in zip(self._check(self.t.xfer(reqs), READ), range(addr, addr + n, block)):
            if p[0] << 8 | p[1] != a:
                raise MonError('read reply for another address')
            out += p[2:]
        return out

    def write(self, addr, data, block=64):
        reqs = [q_write(a, data[a - addr:a - addr + block]) for a in range(addr, addr + len(data), block)]
        self._check(self.t.xfer(reqs), WRITE)

    def poke(self, pairs, block=20):
        """[(addr, value)] in order. Returns (timeouts, resends, last F9BF) summed / last over the list. A group of writes that
        ends at F804 (one transfer of the test board's serial device port) is never split over two messages; it starts at
        F800, so a message may end before one."""
        reqs, cur = [], []
        for a, v in pairs:
            if len(cur) >= block and a == 0xf800:     # a new word starts: a run of F800 writes never grows one message
                reqs.append(q_poke(cur)); cur = []
            cur.append((a, v))
            if len(cur) >= block and a not in (0xf800, 0xf801, 0xf802, 0xf803):
                reqs.append(q_poke(cur)); cur = []
        if cur:
            reqs.append(q_poke(cur))
        tmo = res = last = 0
        for cmd, p in self._check(self.t.xfer(reqs), POKE):
            tmo += p[1]; res += p[2]; last = p[3]
        return tmo, res, last

    def call(self, addr):
        p = self._check(self.t.xfer([q_call(addr)]), CALL)[0][1]
        return p[0], p[1]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--dev', help='raw MIDI device')
    ap.add_argument('--emu', action='store_true', help='run against the system emulator ($SYS_EMU) with the monitor image')
    ap.add_argument('--emu-arg', action='append', default=[], help='extra emulator option (e.g. --emu-arg=--cycle)')
    ap.add_argument('--emu-session', help='with --emu: replay this file\'s requests first, append this command\'s')
    ap.add_argument('--emu-queue', action='store_true', help='with --emu-session: append the requests only, run nothing')
    ap.add_argument('--emu-call-time', type=float, help='with --emu: seconds a called routine may run')
    ap.add_argument('cmd', choices=['ping', 'read', 'write', 'poke', 'call', 'dump-irom'])
    ap.add_argument('args', nargs='*')
    ap.add_argument('-o', '--out')
    ap.add_argument('--timeout', type=float, default=2.0, help='seconds to wait for a reply (long-running call)')
    a = ap.parse_args()
    if not a.emu and not a.dev:
        ap.error('--dev or --emu')
    if a.emu:
        em = Emulator(extra=a.emu_arg, session=a.emu_session, queue=a.emu_queue)
        em.call_time = a.emu_call_time
        mon = Monitor(em)
    else:
        mon = Monitor(Device(a.dev, a.timeout))
    num = lambda s: int(s, 0)
    try:
        if a.cmd == 'ping':
            print(f'monitor version {mon.ping()}')
        elif a.cmd == 'read':
            addr, n = num(a.args[0]), num(a.args[1])
            d = mon.read(addr, n)
            if a.out:
                open(a.out, 'wb').write(d)
            else:
                for i in range(0, len(d), 16):
                    print(f'{addr + i:04X}: ' + ' '.join(f'{b:02X}' for b in d[i:i + 16]))
        elif a.cmd == 'write':
            mon.write(num(a.args[0]), bytes(int(x, 16) for x in a.args[1:]))
        elif a.cmd == 'poke':
            tmo, res, last = mon.poke([(int(x.split('=')[0], 16), int(x.split('=')[1], 16)) for x in a.args])
            print(f'handshake timeouts {tmo}, resend requests {res}, last F9BF {last:02X}')
        elif a.cmd == 'call':
            ra, rx = mon.call(num(a.args[0]))
            print(f'A={ra:02X} X={rx:02X}')
        elif a.cmd == 'dump-irom':
            d = mon.read(0, 0x2000)
            crc = zlib.crc32(d)
            ref = zlib.crc32(open(IROM, 'rb').read()) if os.path.exists(IROM) else None
            print(f'internal ROM: CRC32 {crc:08x}; the image {IROM}: '
                  + ('absent' if ref is None else f'{ref:08x}, ' + ('MATCH' if crc == ref else 'DIFFERENT')))
            chk = mon.read(0x2000, 0x400)                    # transfer check against the monitor image itself
            if os.path.exists(IMAGE):
                print('transfer check 2000-23FF against the monitor image:', 'ok' if chk == open(IMAGE, 'rb').read()[0x2000:0x2400] else 'MISMATCH')
            if a.out:
                open(a.out, 'wb').write(d)
                print('wrote', a.out)
    except MonError as e:
        sys.exit(f'error: {e}')


if __name__ == '__main__':
    main()
