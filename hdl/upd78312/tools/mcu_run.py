#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The peripherals' gates (hdl/upd78312/README.md 2.12), on the benches tools/build_periph.sh compiled into
build/hdl/periph:

  mcu_run.py units [--mo]      tb_serial, tb_ports, tb_timers (and tb_adc once), with the manual-only functions off and on (both by default;
                               --mo / --no-mo one): each bench's checks and its phase monitor
  mcu_run.py prog              tb_mcu with tb/mcu_prog.asm (build/hdl/periph/mcu_prog.bin): the read-back block
                               and the echo through the SRF interrupt, against the manual's values below
  mcu_run.py timers            tb_mcu with tb/mcu_timers.asm (build/hdl/periph/mcu_timers.bin): the timer side's
                               requests through their vectors, the pins NMI / INTE0 / INTE2 moved by the test bench
  mcu_run.py remon             tb_mcu with the unmodified monitor image build/remon/remon.bin (fw/remon): the hello
                               at reset, then ping, read (the EPROM, the internal mask ROM), write and read of the
                               work RAM, each reply byte for byte against fw/remon/README.md's protocol

Every expectation is computed here from the documents (pages named), never from a run. The last line is the verdict
("units: PASS", "prog: PASS", "remon: PASS"); exit 1 on a failure. GHDL = the simulator (default ghdl, mcode)."""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK, irom  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)
W = os.path.join(WORK, 'build', 'hdl', 'periph')
GHDL = os.environ.get('GHDL', 'ghdl')
sys.path.insert(0, HERE)


def run(tb, gen, tag):
    log = os.path.join(W, tag + '.log')
    for f in (log, log + '.phases'):
        if os.path.exists(f):
            os.remove(f)
    t0 = time.time()
    p = subprocess.run([GHDL, '-r', '--std=08', '-frelaxed', tb, f'-gLOG={log}'] + [f'-g{k}={v}' for k, v in gen],
                       cwd=W, capture_output=True, text=True, timeout=1200)
    dt = time.time() - t0
    out = open(log).read() if os.path.exists(log) else ''
    if p.returncode != 0 and 'simulation stopped' not in p.stderr:
        sys.stderr.write(p.stderr[-2000:])
    return out, dt


def phases(tag):
    import phasemon
    return phasemon.report(os.path.join(W, tag + '.log.phases'), quiet=True)


def units(args):
    mos = [False, True]
    if '--mo' in args:
        mos = [True]
    if '--no-mo' in args:
        mos = [False]
    bad = 0
    for tb in ('tb_serial', 'tb_ports', 'tb_timers', 'tb_adc'):
        for mo in (mos[:1] if tb == 'tb_adc' else mos):         # the converter has no manual-only part
            tag = f'{tb}_{"mo" if mo else "chip"}'
            out, dt = run(tb, [('MO', 'true' if mo else 'false')], tag)
            last = [ln for ln in out.split('\n') if ln.startswith(tb + ':')]
            fails = [ln for ln in out.split('\n') if ln.startswith('FAIL')]
            for f in fails:
                print('  ' + f)
            ok = bool(last) and not fails
            print(f'{tag}: {last[0] if last else "no summary line"} ({dt:.0f} s)')
            if phases(tag) != 0:
                ok = False
            bad += 0 if ok else 1
    print('units: PASS' if bad == 0 else f'units: FAIL ({bad} runs)')
    return 1 if bad else 0


def image_hex(binf, tag):
    data = open(binf, 'rb').read()
    data = data + bytes(65536 - len(data)) if len(data) < 65536 else data[:65536]
    hexf = os.path.join(W, tag + '.hex')
    open(hexf, 'w').write(''.join('%02X\n' % b for b in data))
    return hexf, data


def parse(out):
    rx = []
    pins = None
    end = None
    for ln in out.split('\n'):
        p = ln.split()
        if not p:
            continue
        if p[0] in ('R', 'X'):
            rx.append((p[0], int(p[1]), int(p[2], 16)))
        elif p[0] == 'PINS':
            pins = [int(x, 16) for x in p[1:]]
        elif p[0] == 'END':
            end = (int(p[1]), p[2])
    return rx, pins, end


def compare(name, rx, exp, notes):
    """rx: the received frames; exp: the expected bytes (None = not judged); notes: one per expected byte"""
    bad = 0
    for i, e in enumerate(exp):
        if i >= len(rx):
            print(f'  {name}: byte {i}: missing, expected {e:02X} ({notes[i]})')
            bad += 1
            continue
        k, t, b = rx[i]
        ok = k == 'R' and (e is None or b == e)
        if not ok:
            print(f'  {name}: byte {i} at {t}: {k} {b:02X}, expected {"--" if e is None else "%02X" % e} ({notes[i]})')
            bad += 1
    if len(rx) > len(exp):
        print(f'  {name}: {len(rx) - len(exp)} bytes more than expected')
        bad += 1
    return bad


def prog(args):
    binf = os.path.join(W, 'mcu_prog.bin')
    hexf, img = image_hex(binf, 'prog')
    # the read-back block (tb/mcu_prog.asm's rbtab, then P1, P0, the 16-bit read of PM0 / PM1)
    exp = [
        (0xC9, 'SCM = 49H, then SET1 SCM.7 [M p.151]'),
        (0x00, 'SCC [M p.153]'),
        (0x30, 'BRG [M p.74]'),
        (0x10, 'PM0 [M p.86]'),
        (0x00, 'PM1'),
        (0xCF, 'PM2 = CFH, bits 3 - 0 read 1 [M p.86]'),
        (0x4F, 'PM3 = 40H, bits 3 - 0 read 1 [M p.86; cpu.md 6.6]'),
        (0xFF, 'PMC2 [M p.88]'),
        (0x0F, 'PMC3 = 0FH [M p.89]'),
        (0x02, 'RTPC = 02H, bits 7 - 4 read 0 [M p.142]'),
        (0xC0, 'P0L: the pair P0H & P0L, P0L 0 after power-on (Table 4-13; cpu.md 6.6)'),
        (0xC0, 'P0H: the same pair'),
        (None, 'P2: P20 - 23 the pins (1, pulled up by the bench), P24 PMC = 1 PM = 0 the internal TxD (mid-frame: not judged), '
               'P25 PM = 0 the latch (0), P26 PM = 1 the /SCK pin (1, high in the asynchronous mode), P27 PM = 1 the '
               '/CTS pin (0) [Table 4-3]: x1x0 1111 with bit 4 free'),
        (0xE0, 'P3: P30 - 33 the pins (ground), P34 / P35 / P37 the latch 0 / 1 / 1, P36 the pin (high) [Table 4-4]'),
        (0xFF, 'TxB is write-only: FFH (cpu.md 8 item 25)'),
        (0xFF, 'FF18H: no register (cpu.md 8 item 25; FF10H is CPT0 since the timer side)'),
        (0x51, 'P1 after SET1 P1.0 with P1.4 - 7 inputs at the bench\'s 5H: the latches took the pins (cpu.md 6.6), '
               'then all output'),
        (0x28, 'P0: P0H real-time: the latch (Table 4-13), P0L port mode, output: the latch'),
        (0x00, 'MOVW AX,FF20H: A = PM1 (the byte at FF21H, README 1.4)'),
        (0x10, 'X = PM0'),
    ]
    echo = [0x10, 0x7F, 0xFF, 0x00]
    script = os.path.join(W, 'prog_rx.txt')
    lines = [f'{len(exp) + 2 * i} {b:02X}' for i, b in enumerate(echo)]
    open(script, 'w').write('\n'.join(lines) + '\n')
    for b in echo:
        exp.append(((b + 1) & 0xFF, f'the echo of {b:02X} + 1 through the SRF interrupt (vector 0024H, [M p.163])'))
        exp.append((0x00, 'SEF clear: RxB was read before the next load, no overrun (cpu.md 6.8; the core\'s p_re)'))
    nrx = len(exp)
    out, dt = run('tb_mcu', [('IMG', hexf), ('RXF', script), ('NRX', nrx), ('NST', 1500000), ('GAP', 1000)], 'prog')
    rx, pins, end = parse(out)
    bad = compare('prog', rx, [e for e, _ in exp], [n for _, n in exp])
    if len(rx) > 12 and rx[12][0] == 'R' and (rx[12][2] & 0xEF) != 0x4F:
        print(f'  prog: P2 = {rx[12][2]:02X}, expected 4FH or 5FH (Table 4-3)')
        bad += 1
    # the pins at the end [M p.80 - 92]: P0 drives 28H on every bit but P0.4 (PM0 = 10H); P1 all output 51H;
    # P2: P24 TxD and P26 /SCK driven (control mode, buffer on), P25 / P27 inputs; P3: P34, P35, P37 drive the latch
    if pins is None:
        print('  prog: no PINS line')
        bad += 1
    else:
        want = [(0x28, 0xEF, 0xEF), (0x51, 0xFF, 0xFF), (0x50, 0x50, 0x50), (0xA0, 0xB0, 0xB0)]
        for i, (o, oe, m) in enumerate(want):
            if pins[2 * i + 1] != oe or (pins[2 * i] & m) != (o & m):
                print(f'  prog: P{i} out {pins[2 * i]:02X} oe {pins[2 * i + 1]:02X}, expected out {o:02X} oe {oe:02X}')
                bad += 1
    if phases('prog') != 0:
        bad += 1
    print(f'prog: {len(exp) - min(bad, len(exp))} / {len(exp)} bytes as expected, pins checked; '
          f'{end[0] if end else "?"} crystal periods ({dt:.0f} s simulation)')
    print('prog: PASS' if bad == 0 else 'prog: FAIL')
    return 1 if bad else 0


def timers(args):
    """tb_mcu with tb/mcu_timers.asm (build/hdl/periph/mcu_timers.bin): the timer side's requests through their vectors
    and the pins the test bench moves (README 2.12)"""
    binf = os.path.join(W, 'mcu_timers.bin')
    hexf, img = image_hex(binf, 'timers')
    pins = os.path.join(W, 'timers_pins.txt')
    # (state, port, bit, level): P21 = INTE0, P20 = NMI, P23 = INTE2 (pulled up as on the test board, docs/upd78312/test-board.md)
    open(pins, 'w').write('\n'.join(f'{t} {p_} {b_} {v}' for t, p_, b_, v in (
        (20000, 2, 1, 0), (21000, 2, 1, 1), (50000, 2, 0, 0), (56000, 2, 0, 1), (65000, 2, 3, 0), (66000, 2, 3, 1)))
        + '\n')
    exp = [
        (0x05, 'TMF2 through vector 0012H, five periods of timer 1 (interval, MD1 = 99) [M p.133, p.136]'),
        (0x80, 'TMF1 set with TMF2 by TM1\'s borrow in interval mode (Figure 4-41 (a) [M p.137])'),
        (0x80, 'P3 bit 7 = TO1 (PMC3.7, PM3.7 = 0: the internal signal [M p.92]) after five toggles from inactive low '
               '(ALV = 1) [M p.134; cpu.md 6.3]'),
        (0x01, 'EXIF0 through vector 0004H: P21\'s fall with ES0 = 0, its rise none [M p.179]'),
        (0x01, 'NMI through vector 0002H on its rising edge (ESNMI = 1), the fall none [M p.179]'),
        (0x01, 'TRG: INTE2\'s rising edge (ES2 = 1) started timer 0, TMF0 through vector 000EH [M p.131, p.133]'),
        (0x80, 'EXIF2 set by the same edge (EXIC2 masked) [M p.180]'),
        (0x01, 'CRF00 through vector 001AH: UDC0 up to CR00 = 50 [M p.107, Table 4-10 p.119]'),
        (0x01, 'the watchdog\'s request through vector 000AH: RUN written again within 16 counts [M p.177]'),
        (0x03, 'TBF through vector 000CH, three falls of TBC9 (TBM = 00H) [M p.174 - 175]'),
        (0x5A, 'the end'),
    ]
    script = os.path.join(W, 'timers_rx.txt')
    open(script, 'w').write('-1 no messages\n')
    out, dt = run('tb_mcu', [('IMG', hexf), ('RXF', script), ('PINF', pins), ('NRX', len(exp)), ('NST', 200000)],
                  'timers')
    rx, pins_end, end = parse(out)
    bad = compare('timers', rx, [e for e, _ in exp], [n for _, n in exp])
    # b4 comes behind P20's rise (state 56000 = 112000 crystal periods), not behind its fall (50000)
    if len(rx) > 4 and rx[4][1] < 112000:
        print(f'  timers: byte 4 at {rx[4][1]}: in front of P20\'s rise (112000 crystal periods): NMI on the fall')
        bad += 1
    if pins_end is None:
        print('  timers: no PINS line')
        bad += 1
    elif pins_end[7] & 0x80 != 0x80 or pins_end[6] & 0x80 != 0x80:
        print(f'  timers: P37 out {pins_end[6]:02X} oe {pins_end[7]:02X}, expected TO1 high, the buffer on [M p.89]')
        bad += 1
    if phases('timers') != 0:
        bad += 1
    print(f'timers: {len(exp) - min(bad, len(exp))} / {len(exp)} bytes as expected, P37 checked; '
          f'{end[0] if end else "?"} crystal periods ({dt:.0f} s simulation)')
    print('timers: PASS' if bad == 0 else 'timers: FAIL')
    return 1 if bad else 0


def msg(cmd, payload):
    """fw/remon/README.md "Protocol": F0 7D 4D <cmd> <bytes as nibble pairs, high nibble first> F7; the last byte a
    checksum: the payload bytes sum to 0 (mod 256)"""
    pl = list(payload) + [(-sum(payload)) & 0xFF]
    out = [0xF0, 0x7D, 0x4D, cmd]
    for b in pl:
        out += [b >> 4, b & 15]
    return out + [0xF7]


def remon(args):
    binf = os.path.join(WORK, 'build', 'remon', 'remon.bin')
    hexf, img = image_hex(binf, 'remon')
    rom = open(irom(), 'rb').read()
    ver = None
    for ln in open(os.path.join(ROOT, 'fw', 'remon', 'remon.asm')):
        if ln.startswith('MONVER'):
            ver = int(ln.split()[2].rstrip('h'), 16)
    # the conversation: (host message, expected reply, what it shows)
    conv = [
        (None, msg(0x40, [ver]), 'the hello at reset: a ping reply (fw/remon/README.md "Protocol")'),
        (msg(0x00, []), msg(0x40, [ver]), 'ping'),
        (msg(0x01, [0x20, 0x00, 4]), msg(0x41, [0x20, 0x00] + list(img[0x2000:0x2004])), 'read 2000H: the EPROM'),
        (msg(0x01, [0x00, 0x00, 6]), msg(0x41, [0x00, 0x00] + list(rom[0:6])),
         'read 0000H: the internal mask ROM (/EA high: the P0.4 net pulled up)'),
        (msg(0x02, [0xC0, 0x00, 0xA5, 0x5A, 0x3C]), msg(0x42, [3]), 'write C000H: the work RAM'),
        (msg(0x01, [0xC0, 0x00, 3]), msg(0x41, [0xC0, 0x00, 0xA5, 0x5A, 0x3C]), 'read C000H back'),
    ]
    script = os.path.join(W, 'remon_rx.txt')
    lines, exp, notes = [], [], []
    for host, reply, what in conv:
        if host is not None:
            lines.append(f'{len(exp)} ' + ' '.join('%02X' % b for b in host))
        exp += reply
        notes += [what] * len(reply)
    open(script, 'w').write('\n'.join(lines) + '\n')
    out, dt = run('tb_mcu', [('IMG', hexf), ('RXF', script), ('NRX', len(exp)), ('NST', 6000000), ('GAP', 3000)],
                  'remon')
    rx, pins, end = parse(out)
    bad = compare('remon', rx, exp, notes)
    for i, (host, reply, what) in enumerate(conv):
        print(f'  {what}: {len(reply)} bytes')
    if phases('remon') != 0:
        bad += 1
    print(f'remon: {len(exp) - min(bad, len(exp))} / {len(exp)} reply bytes as expected; '
          f'{end[0] if end else "?"} crystal periods ({dt:.0f} s simulation)')
    print('remon: PASS' if bad == 0 else 'remon: FAIL')
    return 1 if bad else 0


if __name__ == '__main__':
    a = sys.argv[1:]
    sys.exit({'units': units, 'prog': prog, 'timers': timers, 'remon': remon}[a[0]](a[1:]))
