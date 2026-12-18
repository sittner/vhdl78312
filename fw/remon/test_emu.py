#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Test of the monitor image (build/remon/remon.bin) in the system emulator ($SYS_EMU, model/tools/cpuroot.py): every
command, the error replies, the mask ROM dump against the image the emulator runs (the test ROM, fw/irom-test), the emulator
session. The poke handshakes need the test board's devices: a superproject tests them with its own emulator's
devices."""
import os
import sys
import tempfile
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import remon as R

fails = 0


def check(name, ok, info=''):
    global fails
    fails += not ok
    print(f'{"ok  " if ok else "FAIL"} {name}{" " + info if info else ""}')


def raw(reqs, extra=()):
    return R.Emulator(extra=extra).xfer(reqs)


img = open(R.IMAGE, 'rb').read()
irom = open(R.IROM, 'rb').read()
emu = R.Emulator()
mon = R.Monitor(emu)
check('ping', mon.ping() == 3)
check('hello message at reset', emu.hello == (0x40, b'\x03'))
rom = mon.read(0, 0x2000)
check('mask ROM dump', rom == irom, f'CRC {zlib.crc32(rom):08x}')
check('EPROM read-back 2000-23FF', mon.read(0x2000, 0x400) == img[0x2000:0x2400])
check('read of 256 bytes in one message', R.Emulator().xfer([R.q_read(0x2100, 0)])[0][1][2:] == img[0x2100:0x2200])
# code in the work RAM: MOV A,#5AH / MOV X,#0A5H / RET
r = raw([R.q_write(0xc000, bytes.fromhex('b95ab8a556')), R.q_read(0xc000, 5), R.q_call(0xc000)])
check('write + read back', r[0] == (0x42, b'\x05') and r[1][1][2:] == bytes.fromhex('b95ab8a556'))
check('call', r[2] == (0x44, b'\x5a\xa5'), f'A={r[2][1][0]:02X} X={r[2][1][1]:02X}')
# errors
bad = bytearray(R.q_read(0, 1)); bad[5] ^= 1
r = raw([R.q_write(0x8000, b'\x00'), R.q_poke([(0xbfff, 0)]), bytes(bad), R.encode(0x55), R.encode(R.READ, [0, 0]), R.encode(R.PING)])
check('write to the bank window refused', r[0] == (R.NAK, b'\x03') and r[1] == (R.NAK, b'\x03'))
check('bad checksum', r[2] == (R.NAK, b'\x01'))
check('unknown command', r[3] == (R.NAK, b'\x02'))
check('wrong length', r[4] == (R.NAK, b'\x04'))
check('alive after the errors', r[5] == (0x40, b'\x03'))
# the emulator session (remon.py --emu-session): state carries from one command line to the next, queued requests
# are run in front of the next command, the CLI's output is the device's
import subprocess
with tempfile.TemporaryDirectory() as d:
    ses = d + '/s'
    cli = lambda *a: subprocess.run([sys.executable, R.__file__, '--emu', '--emu-session', ses, *a], capture_output=True, text=True)
    r1 = cli('write', '0xC000', 'B9', '5A', 'B8', 'A5', '56')
    r2 = cli('--emu-queue', 'write', '0xC005', '11', '22')
    r3 = cli('read', '0xC000', '7')
    r4 = cli('call', '0xC000')
    check('session: a write, a queued write and a read in three command lines',
          r1.returncode == r2.returncode == r3.returncode == 0 and r3.stdout.strip() == 'C000: B9 5A B8 A5 56 11 22', repr(r3.stdout + r3.stderr))
    check('session: call after them', r4.stdout.strip() == 'A=5A X=A5', repr(r4.stdout + r4.stderr))
    check('session: the history holds every request once', len(open(ses).read().split('\n')) - 1 == 4)
    cli('--emu-queue', 'write', '0x8000', '00')
    r5 = cli('ping')
    check('session: a refused request in the history fails the next command', r5.returncode != 0 and 'history was refused' in r5.stderr, repr(r5.stderr))
print('all passed' if not fails else f'{fails} FAILED')
sys.exit(1 if fails else 0)
