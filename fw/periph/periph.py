#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The peripheral test programs of the peripheral bench rounds: assemble, try in the emulator, print
the monitor commands for the bench.

  periph.py try [NAME ...]        every program (or the named ones) in the system emulator ($SYS_EMU) --cycle through the monitor image;
                                  prints what the emulator's model answers.  A try-out shows that the program runs and
                                  returns to the monitor, nothing about the chip.  Programs the model cannot run are
                                  listed as "not tried" with the reason.
  periph.py cmds NAME [PAD=n] B0 B1 ...   the remon.py lines for the bench: load, parameters, call, read
  (bench(jobs): the same jobs on the test board through fw/periph/pijob.py on the bench host; the
   run of 2026-11-28 is fw/periph/results/bench_2026-11-28.json)

Programs (fw/periph/NAME.asm, code at C000, parameters at C0F0, results from D100):
  adsync adrewrite rxflags txstf tmphase rfmcyc;  adconv is fw/remon/prog/adconv.asm (model/tools/adbench.py).
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK, sys_emu  # noqa: E402  build/ and the inputs: the work tree; the system emulator (model/tools/cpuroot.py)
sys.path.insert(0, os.path.join(ROOT, 'fw', 'remon'))
import remon as R                                                   # read only: the monitor's message format

OUT = os.path.join(WORK, 'build', 'periph')
sys.path.insert(0, os.path.join(ROOT, 'model', 'tools'))
from aslbin import ASL, P2BIN, INC, need as need_asl                # noqa: E402  (the vendored ASL; no fallback)


def build(name, pad=0, mark=False, defs=()):
    """assemble fw/periph/NAME.asm with PAD = pad (and MARK defined: the bus-trace marker write for a scope capture); the code bytes (C000 ...), checked against MAME's disassembler"""
    need_asl('fw/periph')
    os.makedirs(OUT, exist_ok=True)
    base = os.path.join(OUT, f'{name}_pad{pad}' + ('_mark' if mark else '') + ''.join(f'_{k}{v}' for k, v in defs))
    src = os.path.join(ROOT, 'fw', 'periph', name + '.asm')
    for cmd in ([ASL, '-q', '-L', '-D', f'PAD={pad}' + (',MARK=1' if mark else '') + ''.join(f',{k}={v}' for k, v in defs), '-i', INC, '-olist', base + '.lst', '-o', base + '.p', src],
                [P2BIN, '-q', base + '.p', base + '_full.bin', '-r', '$0-$ffff', '-l', '0'],
                [sys.executable, os.path.join(ROOT, 'model', 'tools', 'aslcheck.py'), base + '_full.bin', base + '.lst'],
                [P2BIN, '-q', base + '.p', base + '.bin', '-r', '$c000-$c0ef', '-l', '0']):
        r = subprocess.run(cmd, cwd=WORK, capture_output=True, text=True)
        if r.returncode or 'rror' in r.stdout + r.stderr or 'ehler' in r.stdout + r.stderr:
            sys.exit(f'{name} PAD={pad}: {" ".join(cmd[:1])}: {(r.stdout + r.stderr).strip()}')
    code = open(base + '.bin', 'rb').read().rstrip(b'\0')
    if len(code) > 0xf0:
        sys.exit(f'{name}: {len(code)} bytes, the parameters are at C0F0')
    return code


def emu(code, par, nres, stim=(), run=0.05, extra=('--cycle',), binary=None):
    """load, set the parameters, call, send the stimulus (seconds after the call request, hex text) while the routine
    runs, read nres bytes from D100 (binary: another emulator than $SYS_EMU, e.g. a plant build).  Returns the bytes."""
    reqs = [R.q_write(0xc000 + i, code[i:i + 64]) for i in range(0, len(code), 64)]
    reqs += [R.q_write(0xc0f0, bytes(par))]
    t, lines = 0.5, []

    def put(r, more=0.0):
        nonlocal t
        lines.append(f'{t:.6f} ' + ' '.join(f'{b:02X}' for b in r))
        n, x = R.reply_len(r)
        t += (len(r) + n) * 320e-6 + x + more + 0.005
    for r in reqs:
        put(r)
    tc = t + 15 * 320e-6                                    # the call request has been received
    put(R.q_call(0xc000), run)
    for dt, hx in stim:
        lines.append(f'{tc + dt:.6f} {hx}')
    for i in range(0, nres, 64):
        put(R.q_read(0xd100 + i, min(64, nres - i)))
    with tempfile.TemporaryDirectory() as d:
        open(d + '/in.txt', 'w').write('\n'.join(sorted(lines, key=lambda s: float(s.split()[0]))) + '\n')
        res = subprocess.run([binary or sys_emu(), '--irom', R.IROM, '--eprom', R.IMAGE, '--seconds', f'{t + 0.1:.3f}',
                              '--midi-in', d + '/in.txt', '--midi-out', d + '/out.bin', *extra], cwd=WORK, capture_output=True, text=True)
        if 'FAULT' in res.stderr:
            raise R.MonError('emulator: ' + res.stderr[res.stderr.find('FAULT'):].splitlines()[0])
        got = [R.decode(m) for m in R.messages(open(d + '/out.bin', 'rb').read())]
    data = [b for g in got if g and g[0] == 0x41 for b in g[1][2:]]
    if len(data) != nres:
        raise R.MonError(f'{len(data)} result bytes for {nres}: the routine did not return to the monitor?')
    return data


def bench(jobs):
    """the same jobs on the test board: [(code, par, nres, stim, run)] -> the result bytes per job (or an error text)"""
    import json
    sys.path.insert(0, os.path.join(ROOT, 'model', 'tools'))
    import benchhost
    benchhost.put(os.path.join(ROOT, 'fw', 'periph', 'pijob.py'), 'itest/')
    js = json.dumps([dict(code=bytes(c).hex(), par=list(p), nres=n, stim=[list(x) for x in st], run=r) for c, p, n, st, r in jobs])
    r = benchhost.run('cd ~/itest && python3 pijob.py ' + benchhost.MIDI, input=js, capture_output=True, text=True)
    if r.returncode:
        sys.exit('pijob: ' + r.stderr.strip())
    return json.loads(r.stdout)


def hx(v):
    return ' '.join(f'{b:02X}' for b in v)


# ---- the try-outs ----------------------------------------------------------------------------------------------------------
def try_adsync():
    for adm in (0x13, 0x03):
        row = []
        for pad in range(8):
            d = emu(build('adsync', pad), [adm, 8], 18, extra=('--cycle', '--an', '1=162'))
            row.append(''.join(str(d[3 + 2 * i]) for i in range(8)) + f'/{d[2]:02X}')
        print(f'  adsync ADM {adm:02X}, PAD 0 ... 7, polls of 8 conversions / first result: ' + ' '.join(row))
    print('  model: the conversion starts with the write and has no clock of its own; the counts move with PAD only as the'
          ' poll grid moves')


def try_adrewrite():
    for second, what in ((0x95, 'restart'), (0x15, 'stop')):
        row = []
        for dd in (2, 6, 9, 10, 11, 12, 14, 20):
            d = emu(build('adrewrite'), [0x13, 0x15, second, dd], 5, extra=('--cycle', '--an', '1=162', '--an', '2=44'))
            row.append(f'D={dd}: {hx(d)}')
        print(f'  adrewrite, second write = {second:02X} ({what}): A | ADIC ADCR | polls ADCR:  ' + ';  '.join(row))


RX = [  # (label, SCM, BRG, read RXB, stimulus, the model can do it)
    ('8N1, one byte', 0x49, 0x30, 1, [(0.020, '55')], True),
    ('8N1, two bytes, RXB not read (overrun)', 0x49, 0x30, 0, [(0.020, 'A5 5A')], True),
    ('8N1, a byte with its stop bit low (the emulator\'s script form 55!)', 0x49, 0x30, 1, [(0.020, '55!')], True),
    ('7N1, 55H: bit 7 = 0 is the stop bit (framing error)', 0x41, 0x30, 1, [(0.020, '55')], False),
    ('7N1, D5H: bit 7 = 1 is the stop bit', 0x41, 0x30, 1, [(0.020, 'D5')], False),
    ('8 bits, odd parity: 01H, the stop bit read as the parity bit', 0x69, 0x30, 1, [(0.020, '01')], False),
    ('8 bits, even parity: 01H', 0x79, 0x30, 1, [(0.020, '01')], False),
    ('8N2, two bytes back to back', 0x4d, 0x30, 1, [(0.020, 'A5 5A')], False),
    ('8N1 at BRG = 96 (half the rate), FFH: is the start bit still seen?', 0x49, 0x60, 1, [(0.020, 'FF')], False),
    ('8N1 at BRG = 52, 00H: the sampling comb against the end of the byte', 0x49, 0x34, 1, [(0.020, '00')], False),
]


def rx_show(d):
    n = d[0]
    ent = [f'turn {d[1 + 4 * i] | d[2 + 4 * i] << 8}: {"SEF " if d[3 + 4 * i] & 0x80 else ""}{"SRF " if d[3 + 4 * i] & 0x40 else ""}RXB {d[4 + 4 * i]:02X}' for i in range(n)]
    return f'{n} entries: ' + '; '.join(ent) + f'; RXB at the end {d[1 + 4 * n]:02X}'


def try_rxflags():
    code = build('rxflags')
    for label, scm, brg, rd, stim, can in RX:
        d = emu(code, [scm, brg, rd, 4], 18, stim=stim, run=0.5)
        print(f'  rxflags {label}: {rx_show(d)}' + ('' if can else '   [the model has 8N1 at any BRG only: this answer says nothing]'))


def try_txstf():
    for pad in (0, 3):
        d = emu(build('txstf', pad), [0, 0xfe], 1)
        print(f'  txstf mode 0, PAD {pad}: {d[0]} poll(s) from SET1 SCM.7 to STF')
        d = emu(build('txstf', pad), [1, 0xfe], 5, run=0.06)
        print(f'  txstf mode 1, PAD {pad}: {d[0]} poll(s) from the write of TXB to STF; then {d[1] | d[2] << 8} and {d[3] | d[4] << 8} turns to the next two')
    print('  model: the transfer to the shift register is made in the step of the write; a frame is 40 x BRG states')


def try_tmphase():
    row = []
    for pad in range(8):
        d = emu(build('tmphase', pad), [0, 1], 16)
        w = [d[i] << 8 | d[i + 1] for i in range(0, 16, 2)]
        row.append('/'.join(f'{w[i] - w[i + 1]:+d}' for i in range(0, 8, 2)))
    print('  tmphase mode 0, PAD 0 ... 7, TM0 - TM1 in the four pairs: ' + ' '.join(row))
    print('  tmphase mode 1: NOT TRIED: the emulator has no time base counter and never sets TBF; the program would wait for ever')


def try_rfmcyc():
    d = emu(build('rfmcyc'), [0x10], 4, run=0.08)
    a, b = 0xffff - (d[0] << 8 | d[1]), 0xffff - (d[2] << 8 | d[3])
    print(f'  rfmcyc RFM = 10H: {a} timer clocks with RFM = 00H, {b} with 10H ({(b - a) * 100 / a:+.1f} %)')
    print('  model: RFM is a byte of store; no refresh cycle exists in the emulator')


# ---- the second round: sfrseq jobs (bench file P18 - P24) --------------------------------------
# Every address a sfrseq job may write, with a check of the value: anything else is refused before the job is built.
# Not in the list on purpose: P0 (FF00), PM0 (FF20), MM (FF40), WDM (FF42), STBC (FF44), INTM, the ports P1 - P5.
SEQ_OK = {
    **{a: None for a in range(0xff08, 0xff20)},               # CR00 ... CR11, CPT0 / CPT1, PWM0 / PWM1, UDC0 / UDC1
    0xff70: None, 0xff72: None, 0xff74: None, 0xff7a: None,    # CUIM, UDCC0, CRC, UDCC1
    **{a: None for a in range(0xffc0, 0xffc8)},               # CRIC00 ... CRIC11, CRMS (left as they are: masked)
    0xff60: None, 0xff64: None, 0xff66: None,                  # FRCC, CPTM, PWMM
    **{a: None for a in range(0xff88, 0xff90)}, 0xff80: None, 0xff82: None,   # TM0 / MD0 / TM1 / MD1, TMC0, TMC1
    **{a: None for a in range(0xffce, 0xffd4)},               # TMIC0 ... TMMS2
    0xff38: lambda v: not v & 0x02,                            # RTPC: P0HM = 0 (P0H stays the bank select)
    0xff3a: lambda v: v & 0x08,                                # P0L buffer: bit 3 = 1 (P0.3 stays at its idle level)
    0xff3b: lambda v: v == 0x28,                               # P0H buffer:
                                                               # only 28H = P0's own latch under the monitor, so no pin
                                                               # changes wherever the write lands (buffer, P0L, latch)
    0xff33: lambda v: not v & 0x40,                            # PMC3: P3.6 never in control mode (TO0 against the board's driver)
    0xff23: lambda v: v & 0x40,                                # PM3: P3.6 stays an input
    0xff22: lambda v: v & 0x80 and not v & 0x30,               # PM2: /CTS (P2.7) stays an input; TxD / RxD as the monitor
    0xff50: lambda v: not (v & 0x03 == 0 and v & 0x04),        # SCM: in I/O interface mode RSCK = 0 (the CTS driver off)
    0xff52: None, 0xff53: None, 0xff57: None,                  # SCC, BRG, TXB
    0xffda: None, 0xffdc: None, 0xffde: None,                  # SEIC, SRIC, STIC
    0xff46: None, 0xffe2: None,                                # TBM, TBIC
}
# P23 d (RTPC = 09H, BYTE with P0LM only) is run only after P23d0 has shown the P0H buffer's nibble equal to P0's own
# high nibble under the monitor (2: P0 = 28H): if BYTE = 1 transferred P0H in spite of P0HM = 0 [Table 4-13 says it
# does not, PDF 143], the bank select would not change


def seq(pre, sample, n, post):
    """the sfrseq parameter bytes for: writes `pre` [(addr, value)], n samples of `sample`, writes `post`"""
    for a, v in pre + post:
        if a not in SEQ_OK or (SEQ_OK[a] and not SEQ_OK[a](v)):
            sys.exit(f'sfrseq: a write of {v:02X}H to {a:04X}H is not allowed')
    if not 1 <= n <= 240 or not 0xff00 <= sample <= 0xffff:
        sys.exit('sfrseq: 1 ... 240 samples of an SFR')
    par = [len(pre), sample & 0xff, n, len(post)]
    for a, v in pre + post:
        par += [a & 0xff, v]
    return par


UDCC1, CR10L, CR10H, CR11L, CR11H, UDC1L, UDC1H = 0xff7a, 0xff0c, 0xff0d, 0xff0e, 0xff0f, 0xff1e, 0xff1f
SEQS = {  # name: (pre, sample, n, post); the bench file's test for each
    'P18a udc1 up, internal clock (the sample period from the count)':
        ([(UDCC1, 0x00), (UDC1L, 0x00), (UDC1H, 0x00), (UDCC1, 0x80)], UDC1L, 48, [(UDCC1, 0x00)]),
    'P18b udc1 modulo up, CR11 = 5':
        ([(UDCC1, 0x00), (0xff74, 0x00), (CR11L, 5), (CR11H, 0), (UDC1L, 0), (UDC1H, 0), (UDCC1, 0x81)], UDC1L, 48,
         [(UDCC1, 0x00)]),
    'P18c udc1 modulo down, CR11 = 5, from 3':
        ([(UDCC1, 0x00), (0xff74, 0x00), (CR11L, 5), (CR11H, 0), (UDC1L, 3), (UDC1H, 0), (UDCC1, 0x91)], UDC1L, 48,
         [(UDCC1, 0x00)]),
    'P18d udc1 up, CR10 = 80H: the count':
        ([(UDCC1, 0x00), (0xff74, 0x00), (CR10L, 0x80), (CR10H, 0), (0xffc4, 0x47), (UDC1L, 0), (UDC1H, 0), (UDCC1, 0x80)],
         UDC1L, 48, [(UDCC1, 0x00), (0xffc4, 0x47)]),
    'P18e udc1 up, CR10 = 80H: CRIC10 (CRF10 against the count)':
        ([(UDCC1, 0x00), (0xff74, 0x00), (CR10L, 0x80), (CR10H, 0), (0xffc4, 0x47), (UDC1L, 0), (UDC1H, 0), (UDCC1, 0x80)],
         0xffc4, 48, [(UDCC1, 0x00), (0xffc4, 0x47)]),
    'P18f udc0 modulo up, CR01 = 5 (the other channel, and UDCC0 at FF72H)':
        ([(0xff72, 0x00), (0xff74, 0x00), (0xff0a, 5), (0xff0b, 0), (0xff1c, 0), (0xff1d, 0), (0xff72, 0x81)], 0xff1c, 48,
         [(0xff72, 0x00)]),
    'P18g capture unit: CPT0 on UDC0\'s count clock (CS = 1)':
        ([(0xff72, 0x00), (0xff60, 0x00), (0xff64, 0x09), (0xff72, 0x80)], 0xff10, 48, [(0xff72, 0x00), (0xff64, 0x00)]),
    'P18h capture unit: CPT0 on UDC0\'s count clock with CS = 0':
        ([(0xff72, 0x00), (0xff60, 0x00), (0xff64, 0x09)], 0xff10, 48, [(0xff64, 0x00)]),
    'P19a one-shot: MD0 = 5 at fCLK/12, TMC0 sampled (MS0 = bit 5)':
        ([(0xff80, 0x00), (0xffd0, 0x47), (0xff80, 0x01), (0xff8b, 0x00), (0xff8a, 0x05)], 0xff80, 48,
         [(0xff80, 0x00), (0xffd0, 0x47)]),
    'P19b one-shot: MD0 = 5 at fCLK/12, TMIC1 sampled (TMF1)':
        ([(0xff80, 0x00), (0xffd0, 0x47), (0xff80, 0x01), (0xff8b, 0x00), (0xff8a, 0x05)], 0xffd0, 48,
         [(0xff80, 0x00), (0xffd0, 0x47)]),
    'P19c interval: TM0 = 0000H before the start (NOTE 2), TMIC0 sampled':
        ([(0xff80, 0x00), (0xffce, 0x47), (0xff88, 0x00), (0xff89, 0x00), (0xff8a, 0x40), (0xff8b, 0x00), (0xff80, 0x80)],
         0xffce, 48, [(0xff80, 0x00), (0xffce, 0x47)]),
    'P19d interval: a write of TM0L = 10H while counting from MD0 = FFFFH, TM0L sampled':
        ([(0xff80, 0x00), (0xff8a, 0xff), (0xff8b, 0xff), (0xff80, 0x80), (0xff88, 0x10)], 0xff88, 48, [(0xff80, 0x00)]),
    'P22a PWM0: 8-bit, PWM0 = 40H, active high, P3 sampled (bit 4 = the internal PWM signal)':
        ([(0xff66, 0x00), (0xff14, 0x40), (0xff15, 0x00), (0xff60, 0x03), (0xff33, 0x1f), (0xff66, 0x02)], 0xff03, 200,
         [(0xff66, 0x00), (0xff33, 0x0f), (0xff60, 0x00)]),
    'P22b TO1: MD1 = 3 at fCLK/6, ENTO1, ALV = 1, P3 sampled (bit 7)':
        ([(0xff82, 0x00), (0xffd2, 0x47), (0xff8e, 0x03), (0xff8f, 0x00), (0xff33, 0x8f), (0xff82, 0x8c)], 0xff03, 200,
         [(0xff82, 0x00), (0xff33, 0x0f), (0xffd2, 0x47)]),
    'P22c CLR1 from TO1: UDC1 up with ENCLR, UDC1L sampled':
        ([(0xff82, 0x00), (0xff8e, 0x03), (0xff8f, 0x00), (0xff33, 0x8f), (UDCC1, 0x00), (UDC1L, 0), (UDC1H, 0),
          (0xff82, 0x8c), (UDCC1, 0x84)], UDC1L, 200, [(UDCC1, 0x00), (0xff82, 0x00), (0xff33, 0x0f)]),
    'P23a real-time port: P0L = 0FH on TMF0 (MD0 = 10H, fCLK/6), P0 sampled':
        ([(0xff80, 0x00), (0xff3a, 0x0f), (0xff8a, 0x10), (0xff8b, 0x00), (0xff38, 0x01), (0xff80, 0x80)], 0xff00, 48,
         [(0xff80, 0x00), (0xff38, 0x08)]),
    'P23b real-time port: P0L = 08H on TMF0 (the LEDs off again), TMIC0 sampled':
        ([(0xff80, 0x00), (0xffce, 0x47), (0xff3a, 0x08), (0xff8a, 0x10), (0xff8b, 0x00), (0xff38, 0x01), (0xff80, 0x80)],
         0xffce, 48, [(0xff80, 0x00), (0xff38, 0x08), (0xffce, 0x47)]),
    'P24 I/O interface mode, transmit: BRG = 20H, SCC = 0, TXB = A5H, P2 sampled (bit 6 /SCK, bit 4 TxD)':
        ([(0xff50, 0x00), (0xff52, 0x00), (0xff53, 0x20), (0xff22, 0x8f), (0xffde, 0x40), (0xff50, 0x80), (0xff57, 0xa5)],
         0xff02, 240, [(0xff50, 0x00), (0xff22, 0xcf), (0xff52, 0x00), (0xff53, 0x30), (0xff50, 0x49), (0xffde, 0x40)]),
    # ---- third part, group 1 (bench file "Third round"; predictions committed before any run) ----
    'P18i1 udc1 modulo up, CR11 = 80H: a write of UDC1L = 80H (the terminal value) while counting':
        ([(UDCC1, 0x00), (0xff74, 0x00), (CR11L, 0x80), (CR11H, 0), (UDC1L, 0), (UDC1H, 0), (UDCC1, 0x81), (UDC1L, 0x80)],
         UDC1L, 48, [(UDCC1, 0x00)]),
    'P18i2 udc1 modulo up, CR11 = 80H: a write of UDC1L = 60H while counting (does a write reach the counter?)':
        ([(UDCC1, 0x00), (0xff74, 0x00), (CR11L, 0x80), (CR11H, 0), (UDC1L, 0), (UDC1H, 0), (UDCC1, 0x81), (UDC1L, 0x60)],
         UDC1L, 48, [(UDCC1, 0x00)]),
    'P18i3 udc1 modulo down, CR11 = 80H, from 40H: a write of UDC1L = 00H (the terminal value) while counting':
        ([(UDCC1, 0x00), (0xff74, 0x00), (CR11L, 0x80), (CR11H, 0), (UDC1L, 0x40), (UDC1H, 0), (UDCC1, 0x91), (UDC1L, 0x00)],
         UDC1L, 48, [(UDCC1, 0x00)]),
    'P18i4 udc1 modulo down, CR11 = 80H, from 40H: a write of UDC1L = 20H while counting':
        ([(UDCC1, 0x00), (0xff74, 0x00), (CR11L, 0x80), (CR11H, 0), (UDC1L, 0x40), (UDC1H, 0), (UDCC1, 0x91), (UDC1L, 0x20)],
         UDC1L, 48, [(UDCC1, 0x00)]),
    'P19e1 one-shot, TCLK0 = 1, MCLK0 = 0: TM0 started from 00FFH, TM0L sampled (its clock)':
        ([(0xff80, 0x00), (0xff89, 0x00), (0xff88, 0xff), (0xff80, 0x41), (0xff88, 0xff)], 0xff88, 240, [(0xff80, 0x00)]),
    'P19e2 one-shot, TCLK0 = 0, MCLK0 = 1: TM0 started from 00FFH, TM0L sampled':
        ([(0xff80, 0x00), (0xff89, 0x00), (0xff88, 0xff), (0xff80, 0x11), (0xff88, 0xff)], 0xff88, 240, [(0xff80, 0x00)]),
    'P19e3 one-shot, TCLK0 = 1, MCLK0 = 0: MD0 started from 00FFH, MD0L sampled (MD0 as the counter)':
        ([(0xff80, 0x00), (0xff8b, 0x00), (0xff8a, 0xff), (0xff80, 0x41), (0xff8a, 0xff)], 0xff8a, 240, [(0xff80, 0x00)]),
    **{f'P19f{n:02X} one-shot, MD0 = 00{n:02X}H (written in interval mode, then MD0L again in one-shot mode), TMC0 sampled':
        ([(0xff80, 0x00), (0xffd0, 0x47), (0xff8b, 0x00), (0xff8a, n), (0xff80, 0x01), (0xff8a, n)], 0xff80, 48,
         [(0xff80, 0x00), (0xffd0, 0x47)]) for n in range(0x40, 0x4b)},
    'P19fm one-shot, MD0 = 0040H as P19f40, MD0L sampled (the counter\'s steps)':
        ([(0xff80, 0x00), (0xffd0, 0x47), (0xff8b, 0x00), (0xff8a, 0x40), (0xff80, 0x01), (0xff8a, 0x40)], 0xff8a, 48,
         [(0xff80, 0x00), (0xffd0, 0x47)]),
    'P19h interval start with TM0 = 1234H, MD0 = 0040H: TS set, TM0L sampled (T-2 preset at the first clock / T-3 none)':
        ([(0xff80, 0x00), (0xff8a, 0x40), (0xff8b, 0x00), (0xff88, 0x34), (0xff89, 0x12), (0xff80, 0x80)], 0xff88, 48,
         [(0xff80, 0x00)]),
    'P22d1 CR10 captures UDC1 on CLR1 (TO1, MD1 = 3): CRC.CM10, UDC1 up without ENCLR, CR10L sampled':
        ([(0xff82, 0x00), (0xff8e, 0x03), (0xff8f, 0x00), (0xff33, 0x8f), (UDCC1, 0x00), (0xff74, 0x10), (UDC1L, 0), (UDC1H, 0),
          (0xff82, 0x8c), (UDCC1, 0x80)], CR10L, 200, [(UDCC1, 0x00), (0xff82, 0x00), (0xff33, 0x0f), (0xff74, 0x00)]),
    'P22d2 CR10 captures UDC1 on CLR1 with ENCLR: the value before the clear, CR10L sampled':
        ([(0xff82, 0x00), (0xff8e, 0x03), (0xff8f, 0x00), (0xff33, 0x8f), (UDCC1, 0x00), (0xff74, 0x10), (UDC1L, 0), (UDC1H, 0),
          (0xff82, 0x8c), (UDCC1, 0x84)], CR10L, 200, [(UDCC1, 0x00), (0xff82, 0x00), (0xff33, 0x0f), (0xff74, 0x00)]),
    **{f'P22e{v:02X} PWM0 = {v:02X}H as P22a, P3 sampled (width {v} states?)':
        ([(0xff66, 0x00), (0xff14, v), (0xff15, 0x00), (0xff60, 0x03), (0xff33, 0x1f), (0xff66, 0x02)], 0xff03, 200,
         [(0xff66, 0x00), (0xff33, 0x0f), (0xff60, 0x00)]) for v in (0x3f, 0x41)},
    'P22er race: PWM0 = 0108H running, then PWM0H = 00H, PWM0L = F8H (half-new 0008H if a tap edge falls between), P3 sampled':
        ([(0xff66, 0x00), (0xff14, 0x08), (0xff15, 0x01), (0xff60, 0x03), (0xff33, 0x1f), (0xff66, 0x02), (0xff15, 0x00),
          (0xff14, 0xf8)], 0xff03, 200, [(0xff66, 0x00), (0xff33, 0x0f), (0xff60, 0x00)]),
    'P22eh PWM0 = 0110H with 8-bit precision, P3 sampled (100 % by W-1?)':
        ([(0xff66, 0x00), (0xff14, 0x10), (0xff15, 0x01), (0xff60, 0x03), (0xff33, 0x1f), (0xff66, 0x02)], 0xff03, 200,
         [(0xff66, 0x00), (0xff33, 0x0f), (0xff60, 0x00)]),
    'P22ep PWM0 = 0040H running, PWM0L sampled (the register or the counter?)':
        ([(0xff66, 0x00), (0xff14, 0x40), (0xff15, 0x00), (0xff60, 0x03), (0xff66, 0x02)], 0xff14, 48,
         [(0xff66, 0x00), (0xff60, 0x00)]),
    'P23c1 real-time port: P0L = 0FH, MD0 = 05H, start, then P0L = 08H with TMF0 left set, P0 sampled (R-1: 8, R-2: F)':
        ([(0xff80, 0x00), (0xffce, 0x47), (0xff3a, 0x0f), (0xff8a, 0x05), (0xff8b, 0x00), (0xff38, 0x01), (0xff80, 0x80),
          (0xff3a, 0x08)], 0xff00, 48, [(0xff80, 0x00), (0xff38, 0x08), (0xffce, 0x47)]),
    'P23c2 the same with TMF0 cleared behind the P0L write (control: 8 under both)':
        ([(0xff80, 0x00), (0xffce, 0x47), (0xff3a, 0x0f), (0xff8a, 0x05), (0xff8b, 0x00), (0xff38, 0x01), (0xff80, 0x80),
          (0xff3a, 0x08), (0xffce, 0x47)], 0xff00, 48, [(0xff80, 0x00), (0xff38, 0x08), (0xffce, 0x47)]),
    'P23d0 the buffer pair read (FF3AH: high nibble = P0H buffer, low = P0L), RTPC = 08H: the gate for d1 / d2':
        ([(0xff38, 0x08)], 0xff3a, 8, []),
    'P23d0b the pair read through FF3BH (P0H), RTPC = 08H (which nibble is which: written behind P23d0\'s 80H)':
        ([(0xff38, 0x08)], 0xff3b, 8, []),
    'P23p0 P0 read with RTPC = 08H (the latch under the monitor: 28H, read 38H with P0.4 an input at its pull-up)':
        ([(0xff38, 0x08)], 0xff00, 8, []),
    'P23ph the P0H buffer written 28H with RTPC = 01H (P0HM = 0: a buffer write only [Table 4-13]), FF3BH and P0 sampled':
        ([(0xff38, 0x01), (0xff3b, 0x28), (0xff38, 0x08)], 0xff3b, 8, []),
    'P23pp P0 after the P0H write (unchanged: 38H)':
        ([], 0xff00, 8, []),
    'P23q1 P0L buffer = 0BH written (RTPC = 08H), FF3AH sampled':
        ([(0xff38, 0x08), (0xff3a, 0x0b)], 0xff3a, 8, []),
    'P23q2 no write, FF3BH sampled':
        ([], 0xff3b, 8, []),
    'P23q3 P0H buffer = 28H written (RTPC = 01H, then 08H), FF3AH sampled':
        ([(0xff38, 0x01), (0xff3b, 0x28), (0xff38, 0x08)], 0xff3a, 8, []),
    'P23q4 P0L buffer = 0BH written with RTPC = 01H (P0LM), then 08H, FF3AH sampled':
        ([(0xff38, 0x01), (0xff3a, 0x0b), (0xff38, 0x08)], 0xff3a, 8, []),
    'P23d1 RTPC = 09H (BYTE, P0LM only), P0L = 0FH, timer 1 interval (TMF1), P0 sampled':
        ([(0xff80, 0x00), (0xff82, 0x00), (0xff38, 0x08), (0xff3a, 0x0f), (0xff8e, 0x05), (0xff8f, 0x00), (0xff38, 0x09),
          (0xff82, 0x80)], 0xff00, 48, [(0xff82, 0x00), (0xff38, 0x08), (0xffd0, 0x47), (0xffd2, 0x47)]),
    'P23d2 RTPC = 09H, P0L = 0FH, timer 0 interval only (TMF0), P0 sampled':
        ([(0xff80, 0x00), (0xff82, 0x00), (0xff38, 0x08), (0xff3a, 0x0f), (0xff8a, 0x05), (0xff8b, 0x00), (0xff38, 0x09),
          (0xff80, 0x80)], 0xff00, 48, [(0xff80, 0x00), (0xff38, 0x08), (0xffce, 0x47)]),
    'P23off P0L = 08H on TMF0 (the LEDs off again), as P23b, P0 sampled':
        ([(0xff80, 0x00), (0xffce, 0x47), (0xff3a, 0x08), (0xff8a, 0x10), (0xff8b, 0x00), (0xff38, 0x01), (0xff80, 0x80)],
         0xff00, 48, [(0xff80, 0x00), (0xff38, 0x08), (0xffce, 0x47)]),
    'P25w capture unit stopped (CPTM = 00H): a write of CPT0 = A55AH, CPT0L sampled':
        ([(0xff64, 0x00), (0xff10, 0x5a), (0xff11, 0xa5)], 0xff10, 16, []),
    'P25o1 FRCC sampled, no write (OVF set since the last write?)':
        ([], 0xff60, 16, []),
    'P25o2 FRCC = 00H written, FRCC sampled (OVF cleared by the write)':
        ([(0xff60, 0x00)], 0xff60, 16, []),
    'P25o3 FRCC = 80H written, FRCC sampled (does a write of 1 set OVF?)':
        ([(0xff60, 0x80)], 0xff60, 16, [(0xff60, 0x00)]),
    # ---- fourth part, bench items (bench file "Fourth round", predictions committed before) --------
    **{f'B2e{v:02X} udc0 up, CR00 = {v:02X}H: CRIC00 (CRF00 against the count; P18e on channel 0)':
        ([(0xff72, 0x00), (0xff74, 0x00), (0xff08, v), (0xff09, 0), (0xffc0, 0x47), (0xff1c, 0), (0xff1d, 0), (0xff72, 0x80)],
         0xffc0, 16, [(0xff72, 0x00), (0xffc0, 0x47)]) for v in (0x82, 0x83)},
    # ---- fifth part, bench item B5 (bench file "Fifth round", predictions committed before) -------
    **{f'B5c01{v:02X} udc0 up, CR01 = {v:02X}H: CRIC01 (CRF01 against the count: channel 0, the other register)':
        ([(0xff72, 0x00), (0xff74, 0x00), (0xff0a, v), (0xff0b, 0), (0xffc2, 0x47), (0xff1c, 0), (0xff1d, 0), (0xff72, 0x80)],
         0xffc2, 16, [(0xff72, 0x00), (0xffc2, 0x47)]) for v in (0x82, 0x83)},
    **{f'B5c11{v:02X} udc1 up, CR11 = {v:02X}H: CRIC11 (CRF11 against the count: channel 1, the other register)':
        ([(0xff7a, 0x00), (0xff74, 0x00), (0xff0e, v), (0xff0f, 0), (0xffc6, 0x47), (0xff1e, 0), (0xff1f, 0), (0xff7a, 0x80)],
         0xffc6, 16, [(0xff7a, 0x00), (0xffc6, 0x47)]) for v in (0x82, 0x83)},
}
# B1 (sfrrot.asm): TO1 as P22 c (MD1 = 3, fCLK/6, ENTO1, ALV = 1), UDC1 up with ENCLR; three samples a turn
B1_PRE = [(0xff82, 0x00), (0xff8e, 0x03), (0xff8f, 0x00), (0xff33, 0x8f), (0xff7a, 0x00), (0xff1e, 0),
          (0xff1f, 0), (0xff82, 0x8c), (0xff7a, 0x84)]
B1_POST = [(0xff7a, 0x00), (0xff82, 0x00), (0xff33, 0x0f)]


def try_sfrseq():
    code = build('sfrseq')
    for name, (pre, smp, n, post) in SEQS.items():
        d = emu(code, seq(pre, smp, n, post), n, run=0.05)
        print(f'  sfrseq {name}: ' + ' '.join(f'{b:02X}' for b in d[:48]) + (' ...' if n > 48 else ''))
    print('  model: count unit UDC1 up only, no capture unit, no one-shot, no PWM, no TO, no real-time port, no I/O mode,'
          ' P2 / P3 / P0 read back as stored: every row but P18a / P18e is the model\'s store, not an answer')


def try_portrmw():
    for op in range(4):
        d = emu(build('portrmw'), [op, 0x00], 11)
        print(f'  portrmw op {op}: ' + ' '.join(f'{b:02X}' for b in d) + '   [the model reads every port as stored]')


def try_wdt():
    d = emu(build('wdt', defs=(('WDMV', 0x80),)), [0x80, 0, 0], 8, run=0.8)
    print(f'  wdt WDM = 80H: ' + ' '.join(f'{b:02X}' for b in d) + '   [the model has no watchdog: the handler never runs]')


def try_rxe():
    d = emu(build('rxe'), [25, 0, 1, 0], 15, stim=[(0.02, 'C0 55')], run=0.5)
    print('  rxe D1 = 25, D2 = 1, C0H 55H: ' + hx(d) + '   [the model delivers bytes whole: RXE in a frame says nothing]')


def try_group3():
    for name, v in (('wdnmi', 0x80), ('wdnmi', 0x90), ('nmiwd', 0x80), ('nmiwd', 0x90), ('stopnmi', 0x80), ('stopnmi', 0x02)):
        build(name, defs=(('WDMV', v),))
        build(name, defs=(('WDMV', v),), mark=True)
    print('  wdnmi, nmiwd, stopnmi: assembled and checked (aslcheck); NOT TRIED: the emulator has no watchdog and no STOP')


TRY = {'rxe': try_rxe, 'group3': try_group3, 'sfrseq': try_sfrseq, 'portrmw': try_portrmw, 'wdt': try_wdt, 'rfmcyc': try_rfmcyc, 'adsync': try_adsync, 'adrewrite': try_adrewrite, 'rxflags': try_rxflags, 'txstf': try_txstf, 'tmphase': try_tmphase}


def main():
    a = sys.argv[1:]
    if a and a[0] == 'try':
        for n in a[1:] or TRY:
            print(n)
            TRY[n]()
        print('periph: all programs assembled and checked (aslcheck); try-outs done')
    elif len(a) >= 2 and a[0] == 'cmds':
        pad = 0
        if len(a) > 2 and a[2].startswith('PAD='):
            pad = int(a.pop(2)[4:])
        code = build(a[1], pad)
        for i in range(0, len(code), 64):
            print(f'python3 remon.py --dev $MIDI write 0x{0xc000 + i:04X} {hx(code[i:i + 64])}')
        if a[2:]:
            print(f'python3 remon.py --dev $MIDI write 0xC0F0 {" ".join(a[2:])}')
        print('python3 remon.py --dev $MIDI call 0xC000\npython3 remon.py --dev $MIDI read 0xD100 64')
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main()
