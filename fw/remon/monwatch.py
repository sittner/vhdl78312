#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Watch the monitor EPROM on the test board: ping every PERIOD seconds and log every byte that arrives without a request
(a hello message between two pings = the CPU went through reset; anything else = the monitor ran off). Stops at the
first ping without a reply and does NOT reload the monitor, so that the state can be looked at (cpubus.py where).
Runs on the bench host beside remon.py (standard library only):

  python3 monwatch.py --dev /dev/snd/midiC1D0 [--period 60] [--max 3000] >> monwatch.log

Each line: seconds since the start, wall clock, what happened. The MIDI device is opened once and kept open (as an
idle bench has it closed, a second run with --reopen opens it for every ping, to tell the two apart).
"""
import argparse
import os
import select
import sys
import time

import remon


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--dev', required=True)
    ap.add_argument('--period', type=float, default=60)
    ap.add_argument('--max', type=float, default=3000, help='stop after this many seconds')
    ap.add_argument('--reopen', action='store_true', help='open the device for every ping, closed in between')
    a = ap.parse_args()
    t0 = time.time()

    def log(s):
        print(f'{time.time() - t0:8.1f} {time.strftime("%H:%M:%S")} {s}', flush=True)

    fd = None if a.reopen else os.open(a.dev, os.O_RDWR | os.O_NONBLOCK)
    log(f'start period={a.period} reopen={a.reopen}')
    while time.time() - t0 < a.max:
        if a.reopen:
            fd = os.open(a.dev, os.O_RDWR | os.O_NONBLOCK)
        os.write(fd, remon.encode(remon.PING))
        buf, end = b'', time.time() + 2.0
        while time.time() < end and not list(remon.messages(buf)):
            if select.select([fd], [], [], end - time.time())[0]:
                buf += os.read(fd, 4096)
        ms = [remon.decode(m) for m in remon.messages(buf)]
        if not ms or ms[0] is None or ms[0][0] != remon.PING + 0x40:
            log('NO REPLY to ping; received: ' + (buf.hex(' ') or 'nothing'))
            return 1
        log('ping ok' + (f'; extra bytes {buf.hex(" ")}' if len(list(remon.messages(buf))) != 1 else ''))
        # between two pings: everything that arrives is unsolicited
        end = time.time() + a.period
        while a.reopen is False and time.time() < end:
            if select.select([fd], [], [], end - time.time())[0]:
                b = os.read(fd, 4096)
                log('UNSOLICITED: ' + b.hex(' '))
        if a.reopen:
            os.close(fd)
            time.sleep(a.period)
    log('end of watch, still answering')
    return 0


if __name__ == '__main__':
    sys.exit(main())
