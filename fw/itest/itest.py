#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Instruction tests for the uPD78312: generated test records that run the same instruction forms on the emulator, the
VHDL core and the real chip (fw/itest/README.md).

  itest.py gen     [--seed S] [--per K] -o tests.json        generate the tests
  itest.py eprom   tests.json [--first I] [--count N] -o img  EPROM image (boots through the internal ROM's reset path into 2000H)
  itest.py pack    tests.json -o batches.json                 assemble the RAM batches (for a host without ASL)
  itest.py run     tests.json|batches.json --emu | --dev DEV | --serial PORT -o res.json   batches through the monitor,
                                                              results read back (--serial: the FPGA board, 31 250 baud)
  itest.py compare res_a.json res_b.json                      field-by-field differences

The generator takes every opcode form from the emulator's decoder (build/hdl/decode_ref.txt), finds out which byte is
which operand by decoding the form with marker bytes, and fills the operands so that every memory access stays in the
test areas: saddr FE30-FE4F, RAM D100-D13F, CR00 / CR01 (FF08-FF0B), PSWL. Registers and flags are random; pointer
registers, displacements and the stack are set up to hit the areas. Excluded: CALLF / CALLT / BRK (targets in the mask
ROM), MOV STBC / WDM, BRKCS to banks other than 7, illegal opcodes.
"""
import argparse
import json
import os
import random
import re
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)
sys.path.insert(0, os.path.join(ROOT, 'fw', 'remon'))
DUMP = os.path.join(WORK, 'build', 'hdl', 'dec78k3dump')
REF = os.path.join(WORK, 'build', 'hdl', 'decode_ref.txt')
sys.path.insert(0, os.path.join(ROOT, 'model', 'tools'))

SAREA, RAREA = 0xfe30, 0xd100
RES_SIZE = 120
RAM_CODE, RAM_DATA, RAM_RESULTS, RAM_BATCH = 0xc000, 0xc100, 0xd200, 27
RAM_BATCH_TIMING = 12
PAT_LEN = 320

# opcodes whose second byte selects the operation or registers: one key per (b0, b1)
PREFIX = {0x01, 0x02, 0x03, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0a, 0x15, 0x16, 0x17}
REGBYTE = {0x24, 0x25, 0x30, 0x31, 0x34, 0x35, 0x36, 0x37} | set(range(0x88, 0x90))
EXCLUDE_MN = {'CALLF', 'CALLT', 'BRK'}
EXTRA_KEYS = [(0x0b, 0xfc), (0x11, 0xfc), (0x13, 0xfc)]       # MOVW SP,#word / AX,SP / SP,AX
WRITES_SP = {(0x0b, 0xfc), (0x13, 0xfc)}


def decode(lines):
    """emulator decoder on byte lists -> [(len, mnemonic, [operands])]"""
    out = subprocess.run([DUMP, '--stdin'], input=''.join(' '.join(f'{b:02X}' for b in l) + '\n' for l in lines),
                         capture_output=True, text=True, check=True).stdout.splitlines()
    res = []
    for l in out:
        f = l.split()
        res.append((int(f[0]), f[1], f[2:]))
    return res


def keys():
    seen = {}
    for l in open(REF):
        f = l.split()
        if f[2] != '20' or f[5] == 'ILLEGAL':
            continue
        b0, b1 = int(f[0], 16), int(f[1], 16)
        if f[5] in EXCLUDE_MN or (b0 == 0x09 and b1 in (0x42, 0x44)):
            continue
        if b0 == 0x09 and 0x80 <= b1 <= 0x97:   # MOVW rp,!abs / !abs,rp: only on the uPD78310A/312A (the chip runs something else)
            continue
        if f[5] == 'BRKCS' and (b1 & 7) != 7:
            continue
        if b0 in PREFIX or b0 in REGBYTE:
            seen[(b0, b1)] = f[5]
        else:
            seen.setdefault((b0,), f[5])
    for k in EXTRA_KEYS:
        seen[k] = 'MOVW'
    return seen


MARK = [None, 0x31, 0x33, 0x35, 0x37, 0x39]


def s8(v):
    return v - 256 if v >= 128 else v


def roles_of(key, length, ops):
    """which byte position is which operand field, from a decode with marker bytes"""
    first = len(key)
    roles = {}

    def word(p):
        return MARK[p + 1] << 8 | MARK[p] if p + 1 < 6 else None

    for i, o in enumerate(ops):
        nums = [int(x, 16) for x in re.findall(r'[0-9A-F]+', o.split(':', 1)[1])] if ':' in o else []
        kind = o.split(':')[0].lstrip('/')
        for p in range(first, length):
            m = MARK[p]
            if kind in ('MEM', 'BIT') and nums:
                a = nums[0] if kind == 'MEM' else (nums[0] if not o.startswith('BIT:R8') else None)
                if a in (0xfe00 | m, 0xff00 | m):
                    roles[p] = ('sfr' if a >> 8 == 0xff else 'saddr', i)
                elif a == word(p):
                    roles[p] = ('a16', i); roles[p + 1] = ('hi', i)
            elif kind == 'IMM' and nums:
                if nums[0] == m:
                    roles[p] = ('i8', i)
                elif nums[0] == word(p):
                    roles[p] = ('i16', i); roles[p + 1] = ('hi', i)
            elif kind == 'TGT' and nums:
                if nums[0] == (0x1000 + length + s8(m)) & 0xffff and (length - 1 == p):
                    roles[p] = ('rel', i)
                elif nums[0] == word(p):
                    roles[p] = ('abs', i); roles[p + 1] = ('hi', i)
            elif kind == 'IND':
                f = o.split(':')
                disp = int(f[3], 16)
                if f[1] == 'S' and disp in (0xfe00 | m, 0xff00 | m):
                    roles[p] = ('sptr', i)
                elif disp == m and f[1] in ('D', 'X8'):
                    roles[p] = ('d8', i)
                elif disp == word(p) and f[1] in ('D', 'X8'):
                    roles[p] = ('d16', i); roles[p + 1] = ('hi', i)
    missing = [p for p in range(first, length) if p not in roles]
    return roles, missing


class Gen:
    def __init__(self, seed):
        self.rng = random.Random(seed)

    def r16(self, lo, hi, even=False):
        v = self.rng.randint(lo, hi)
        return v & ~1 if even else v


def phys16(reg, psw):
    n = int(reg.rstrip('r'), 16)
    if reg.endswith('r') and psw & 0x20:
        n += 2
    return n


def phys8(reg, psw):
    n = int(reg.rstrip('r'), 16)
    if reg.endswith('r') and psw & 0x20:
        n += 4
    return n


def make_test(key, mn, info, g, idx):
    """one test: instruction bytes (ints or ('T',) for the target word), registers, PSW, SP, fixups"""
    rng = g.rng
    length, roles = info
    b = list(key) + [0] * (length - len(key))
    target = ('T',)
    regs = [rng.randrange(256) for _ in range(16)]
    psw = rng.randrange(256) | 0x7000
    sp = 0xd130
    fix = []
    word_op = mn in ('MOVW', 'XCHW', 'ADDW', 'SUBW', 'CMPW', 'INCW', 'DECW')
    abs_pos = None
    for p, (r, i) in sorted(roles.items()):
        if r == 'saddr':
            b[p] = rng.choice([rng.randrange(0x30, 0x4f, 2 if word_op else 1)] * 7 + [rng.choice([0x08, 0x0a])] * 2)
        elif r == 'sfr':
            b[p] = rng.choice([0x08, 0x0a] * 4 + [0xfe])
            if word_op and b[p] == 0xfe:
                b[p] = 0x08
        elif r == 'a16':
            v = g.r16(RAREA, RAREA + 0x3e, word_op)
            b[p], b[p + 1] = v & 255, v >> 8
        elif r == 'i8':
            b[p] = rng.randrange(256)
        elif r == 'i16':
            v = rng.randrange(65536)
            if tuple(key) in WRITES_SP:
                v = g.r16(0xd110, 0xd130, True)
            b[p], b[p + 1] = v & 255, v >> 8
        elif r == 'rel':
            b[p] = 3
        elif r == 'abs':
            abs_pos = p
        elif r == 'sptr':
            b[p] = rng.randrange(0x30, 0x4d, 2)
        elif r == 'd8':
            b[p] = rng.randrange(256)
        elif r == 'd16':
            v = rng.randrange(65536)
            b[p], b[p + 1] = v & 255, v >> 8
    # decode the concrete instruction to set up registers for its operands
    _, dmn, ops = decode([[x if isinstance(x, int) else 0 for x in b] + [0] * 4])[0]
    for o in ops:
        f = o.split(':')
        if f[0] == 'IND':
            mode, base, disp, ix = f[1], f[2], int(f[3], 16), f[4]
            t = g.r16(0xd110, 0xd12a, True)            # below D12C-D12F: the RETI entry pushes PC and PSW there
            if dmn in ('MOVM', 'XCHM', 'MOVBK', 'XCHBK') or dmn.startswith('CMPM') or dmn.startswith('CMPBK'):
                t = g.r16(0xd118, 0xd128)
            if mode == 'S':
                fix.append((disp, target if dmn in ('BR', 'CALL') else t))
                continue
            if dmn in ('BR', 'CALL'):                      # [rp]: the target word lives in the RAM area
                fix.append((t, target))
            if mode == 'X8' and base == 'N':
                n = rng.randrange(0, 0x20)
                regs[phys8(ix, psw)] = n
                d = (t - n) & 0xffff
                pos = [p for p, (r, i) in roles.items() if r == 'd16'][0]
                b[pos], b[pos + 1] = d & 255, d >> 8
                continue
            off = 0
            if mode == 'X8':
                off = rng.randrange(0, 0x20)
                regs[phys8(ix, psw)] = off
            elif mode == 'X16':
                off = rng.randrange(0, 0x40)
                k = phys16(ix, psw)
                regs[2 * k], regs[2 * k + 1] = off & 255, off >> 8
            elif mode == 'D':
                off = disp
            bv = (t - off) & 0xffff
            if base == 'SP':
                sp = bv
            else:
                k = phys16(base, psw)
                regs[2 * k], regs[2 * k + 1] = bv & 255, bv >> 8
        elif f[0] == 'R16' and dmn in ('BR', 'CALL'):
            k = phys16(f[1], psw)
            regs[2 * k] = regs[2 * k + 1] = None             # the target address
            regs[2 * k] = target
    if dmn in ('MOVM', 'XCHM', 'MOVBK', 'XCHBK') or dmn.startswith('CMPM') or dmn.startswith('CMPBK'):
        regs[phys8('2r', psw)] = rng.randint(1, 6)          # C: iterations
    if tuple(key) == (0x13, 0xfc):                           # MOVW SP,AX
        v = g.r16(0xd110, 0xd130, True)
        k = phys16('0r', psw)
        regs[2 * k], regs[2 * k + 1] = v & 255, v >> 8
    if dmn in ('POP', 'POPU', 'RET', 'RETI'):
        sp = 0xd110
    if dmn in ('PUSHU', 'POPU'):
        v = 0xd130 if dmn == 'PUSHU' else 0xd110
        regs[10], regs[11] = v & 255, v >> 8
    if dmn == 'RET':
        fix.append((sp, target))
    if dmn == 'RETI':
        fix.append((sp, target))
        fix.append((sp + 2, rng.randrange(256) | (rng.randint(1, 7) << 12)))
    if dmn in ('RETCS', 'BRKCS'):
        regs[4] = target
        regs[5] = None
        v = rng.randrange(256) | (rng.randint(1, 7) << 12)
        regs[6], regs[7] = v & 255, v >> 8
    if abs_pos is not None:
        b[abs_pos] = target
        b[abs_pos + 1] = None
    return {'key': list(key), 'mn': dmn, 'bytes': b, 'regs': regs, 'psw': psw, 'sp': sp, 'fix': fix,
            'p1': g.rng.randrange(0, PAT_LEN - 32), 'p2': g.rng.randrange(0, PAT_LEN - 64)}


TIMING_SKIP = {'MOVM', 'XCHM', 'MOVBK', 'XCHBK', 'CMPME', 'CMPMNE', 'CMPMNC', 'CMPMC', 'CMPBKE', 'CMPBKNE', 'CMPBKNC',
               'CMPBKC', 'PUSH', 'POP', 'PUSHU', 'POPU', 'RET', 'RETI', 'RETCS', 'BRKCS'}


def timing_tests(tests, n=32):
    """timing variants: one test per form, the instruction n times between two TM0 reads (RSS = 0, every target is the
    next copy, post-increment / -decrement pointers start where n steps stay in the RAM area, FE4C-FE4F kept free)"""
    import copy
    out, seen = [], set()
    base = {'key': [0], 'mn': 'NOP', 'bytes': [0x00], 'regs': [0] * 16, 'psw': 0x7000, 'sp': 0xd130, 'fix': [], 'p1': 0, 'p2': 0}
    out.append(dict(base, block=0))                       # the two reads alone
    for t in tests:
        k = tuple(t['key'])
        if k in seen or t['mn'] in TIMING_SKIP:
            continue
        if t['mn'] in ('BR', 'CALL') and any(x in (['T'], ('T',)) for x in t['regs']) or \
                t['mn'] in ('BR', 'CALL') and t['fix']:
            continue                                         # targets through registers / memory: not repeatable
        b = [x for x in t['bytes'] if isinstance(x, int)]
        ops = decode([b + [0] * 6])[0][2]
        if any(o.startswith('MEM:FE4') and int(o[4:], 16) >= 0xfe4c for o in ops) or \
                any(o.startswith('BIT:FE4') and int(o[4:8], 16) >= 0xfe4c for o in ops):
            continue
        u = copy.deepcopy(t)
        u['psw'] &= ~0x20
        for o in decode([[x if isinstance(x, int) else 0 for x in u['bytes']] + [0] * 6])[0][2]:
            f = o.split(':')
            if f[0] == 'IND' and f[1] in ('+', '-') and f[2] != 'SP':
                kk = int(f[2].rstrip('r'), 16)
                v = 0xd108 if f[1] == '+' else 0xd138
                u['regs'][2 * kk], u['regs'][2 * kk + 1] = v & 255, v >> 8
        if any(o.startswith('TGT:') for o in ops) and not any(x in (['T'], ('T',)) for x in u['bytes']):
            u['bytes'][len(b) - 1] = 0                       # relative target: the next copy (the displacement is the last byte)
        if t['mn'] == 'DBNZ':
            for o in ops:
                if o.startswith('R8:'):
                    u['regs'][int(o[3:].rstrip('r'), 16)] = 0x80
        u['block'] = n
        out.append(u)
        seen.add(k)
    return out


def generate(seed, per):
    g = Gen(seed)
    ks = keys()
    order = sorted(ks)
    probes = [list(k) + MARK[len(k):] for k in order]
    dec = decode(probes)
    infos = {}
    skipped = []
    for k, (length, mn, ops) in zip(order, dec):
        roles, missing = roles_of(k, length, ops)
        if missing:
            skipped.append((k, mn, ops, missing))
            continue
        infos[k] = (length, roles)
    tests = []
    # big register-field families: a sample of the second bytes
    fam = {}
    for k in infos:
        if k[0] in REGBYTE:
            fam.setdefault(k[0], []).append(k)
    sample = set(k for k in infos if k[0] not in REGBYTE)
    for b0, lst in fam.items():
        sample |= set(g.rng.sample(lst, min(len(lst), 24)))
    for k in sorted(sample):
        for j in range(per):
            tests.append(make_test(k, ks[k], infos[k], g, len(tests)))
    for k, mn, ops, missing in skipped:
        print(f'skipped {" ".join(f"{x:02X}" for x in k)} {mn} {ops}: bytes {missing} not identified', file=sys.stderr)
    return tests, g.rng.randbytes(PAT_LEN)


# ---- assembly ---------------------------------------------------------------------------------------------------------
def asm_batch(tests, pat, mode, path):
    o = ['        cpu     78310', '        page    0', '        include "reg78310.inc"',
         f'TIMING  equ     {1 if any("block" in t for t in tests) else 0}']
    if mode == 'eprom':
        o += [f'NTESTS  equ     {len(tests)}', 'RESULTS equ     0d200h', 'ADVANCE equ     0',
              '        org     2000h', '        br      !boot', '        org     2010h',
              'boot:   di', '        movw    sp,#0dfffh', '        mov     mm,#07h', '        mov     rfm,#00h',
              '        mov     stbc,#00h', '        call    !run', 'idle:   br      idle', '        org     2040h']
    else:
        o += [f'NTESTS  equ     {len(tests)}', f'RESULTS equ     0{RAM_RESULTS:04X}h', 'ADVANCE equ     1',
              f'        org     0{RAM_CODE:04X}h']
    if any(t.get('trace') for t in tests):                # no data with the marker's low bits (10101) written before it
        pat = bytes(b ^ 1 if b & 0x1f == 0x15 else b for b in pat)
    o += ['        include "harness.inc"', 'hend:']
    o += ['pat:'] + [f'        db      {", ".join(f"0{x:02X}h" for x in pat[i:i + 16])}' for i in range(0, len(pat), 16)]
    o.append('RECORDS:')

    def items(seq, i):
        out = []
        j = 0
        while j < len(seq):
            x = seq[j]
            if x == ['T'] or x == ('T',):
                out.append(f'        dw      t{i}')
                j += 2
            else:
                out.append(f'        db      0{x:02X}h')
                j += 1
        return out

    for i, t in enumerate(tests):
        o += items(t['regs'], i)
        fix = list(t['fix']) + [(0, 0)] * (2 - len(t['fix']))
        w = [t['psw'], t['sp'], f'pat+{t["p1"]}', f'pat+{t["p2"]}', f's{i}']
        for a, v in fix:
            w += [a, f't{i}' if v in (['T'], ('T',)) else v]
        o.append('        dw      ' + ', '.join(str(x) if isinstance(x, str) else f'0{x:04X}h' for x in w))
    for i, t in enumerate(tests):
        o.append(f's{i}:')
        if 'code' in t:                                    # custom snippet (fw/itest/campaign.py): asm lines, {i} = test index;
            o += ['        ' + x.format(i=i) if not x.endswith(':') else x.format(i=i) for x in t['code']]
            o.append(f't{i}:    br      !done')          # it ends at t{i}
            continue
        if 'block' in t:                                   # timing: TM0, the instruction n times, TM0
            mm = t.get('mm')
            if mm is not None:                             # wait states for the block: MM before the first TM0 read
                o += [f'        db      05h, 0aeh, 2bh, 40h, 0{mm:02X}h, 05h, 0afh']
            if t.get('trace'):                             # bus trace: marker write (data 15H to D1E0H) as the scope trigger
                o += ['        db      05h, 0aeh, 0b9h, 15h, 09h, 0f1h, 0e0h, 0d1h, 11h, 88h, 1ah, 4ch, 05h, 0afh']
            else:
                o += ['        db      05h, 0aeh, 11h, 88h, 1ah, 4ch, 05h, 0afh']
            for k in range(t['block']):
                o += [x.replace(f't{i}', f't{i}_{k}') for x in items(t['bytes'], i)]
                o.append(f't{i}_{k}:')
            o += ['        db      05h, 0aeh, 11h, 88h, 1ah, 4eh']
            if mm is not None:
                o += ['        db      2bh, 40h, 07h']             # MM back to the monitor's 07H (still in bank 6)
            o += [f't{i}:    br      !done']
            continue
        o += items(t['bytes'], i)
        o += ['        db      3ah, 4fh, 55h', f't{i}:    br      !done']
    o.append('dend:')
    if mode == 'ram':
        o += ['        if      dend > 0cf00h', '        error   "batch too large (the monitor\'s RAM jump tables start at CF00H)"', '        endif']
    else:
        o += ['        if      dend > 8000h', '        error   "image too large"', '        endif']
    open(path, 'w').write('\n'.join(o) + '\n')


def assemble(asm, out_bin, lo, hi):
    d = os.path.dirname(asm)
    p = asm[:-4] + '.p'
    lst = asm[:-4] + '.lst'
    # (imported here: `load` / `run` on the bench host work from packed batches, without ASL and without model/tools)
    from aslbin import ASL, P2BIN, INC as ASLINC, need as need_asl      # the vendored ASL; no fallback
    need_asl('itest')
    r = subprocess.run([ASL, '-q', '-L', '-i', f'{ASLINC}:{os.path.dirname(__file__)}', '-olist', lst, '-o', p, asm],
                       capture_output=True, text=True)
    if r.returncode or not os.path.exists(p):
        sys.exit('ASL failed:\n' + r.stdout + r.stderr)
    subprocess.run([P2BIN, '-q', p, out_bin, '-r', f'${lo:x}-${hi:x}', '-l', '0'], check=True)
    return open(out_bin, 'rb').read()


# ---- running through the monitor --------------------------------------------------------------------------------------
def pack(tests, pat):
    """RAM batches, assembled: [(first test, number of tests, image)]"""
    out = []
    with tempfile.TemporaryDirectory() as d:
        step = 1 if any(t.get('trace') for t in tests) else RAM_BATCH_TIMING if any('block' in t for t in tests) else RAM_BATCH
        for start in range(0, len(tests), step):
            batch = tests[start:start + step]
            asm_batch(batch, pat, 'ram', d + '/b.asm')
            img = assemble(d + '/b.asm', d + '/b.bin', RAM_CODE, 0xcfff).rstrip(b'\x00')
            out.append((start, len(batch), img))
    return out


def run_batches(batches, transport_factory, log=print, save=None):
    """write each batch to the work RAM, call it, read the result blocks back (one transfer per batch); save(results)
    after every batch, so a run that stops can be resumed with --first"""
    import remon as R
    results = []
    for start, nt, img in batches:
        reqs = [R.q_write(RAM_CODE + a, img[a:a + 64]) for a in range(0, len(img), 64)]
        reqs.append(R.q_call(RAM_CODE))
        n = nt * RES_SIZE
        reqs += [R.q_read(RAM_RESULTS + a, min(128, n - a)) for a in range(0, n, 128)]
        rep = transport_factory().xfer(reqs)
        data = b''.join(p[2:] for cmd, p in rep if cmd == R.READ + 0x40)
        if len(data) != n:
            sys.exit(f'batch at {start}: {len(data)} result bytes, expected {n}')
        results += [data[i * RES_SIZE:(i + 1) * RES_SIZE].hex() for i in range(nt)]
        if save:
            save(results)
        log(f'{start + nt} tests')
    return results


class SerialDevice:
    """the monitor on a serial port at 31 250 baud (an FPGA build of the core behind a USB serial adapter), with pyserial; the same
    requests and replies as remon.Device. A read returns as soon as a byte is there (no fixed poll timeout)."""

    def __init__(self, port, timeout=2.0):
        import serial
        self.s = serial.Serial(port, 31250, timeout=0.5)
        self.timeout, self.buf = timeout, b''

    def read_msg(self, timeout):
        import time
        import remon as R
        end = time.time() + timeout
        while True:
            for m in R.messages(self.buf):
                self.buf = self.buf[self.buf.find(m) + len(m):]
                d = R.decode(m)
                if d:
                    return d
            left = end - time.time()
            if left <= 0:
                return None
            self.s.timeout = left
            self.buf += self.s.read(max(1, self.s.in_waiting))

    def xfer(self, reqs):
        import remon as R
        out = []
        for r in reqs:
            self.s.write(r)
            n, extra = R.reply_len(r)
            d = self.read_msg(self.timeout + extra + (len(r) + n) * 320e-6)
            if d is None:
                raise R.MonError('no reply on the serial port (31 250 baud; is the bitstream with the monitor loaded?)')
            out.append(d)
        return out


FIELDS = [('regs', 0, 16), ('psw', 16, 2), ('sp', 18, 2), ('saddr', 20, 32), ('ram', 52, 64), ('sfr', 116, 4)]


def describe(t):
    return ' '.join(x if isinstance(x, str) else ('T' if x in (['T'], ('T',)) else '' if x is None else f'{x:02X}')
                    for x in t['bytes']).strip() + f'  {t["mn"]}'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd')
    ap.add_argument('args', nargs='*')
    ap.add_argument('-o')
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--per', type=int, default=2)
    ap.add_argument('--first', type=int, default=0)
    ap.add_argument('--count', type=int, default=1000000)
    ap.add_argument('--emu', action='store_true')
    ap.add_argument('--dev')
    ap.add_argument('--serial', help='the monitor on a serial port at 31 250 baud (the FPGA board), e.g. /dev/ttyUSB0')
    a = ap.parse_args()
    if a.cmd == 'gen':
        tests, pat = generate(a.seed, a.per)
        json.dump({'pat': pat.hex(), 'tests': tests}, open(a.o, 'w'))
        print(f'{len(tests)} tests, {len(set(t["mn"] for t in tests))} mnemonics')
    elif a.cmd == 'tgen':                          # timing tests from a test set
        j = json.load(open(a.args[0]))
        tt = timing_tests(j['tests'])
        json.dump({'pat': j['pat'], 'tests': tt}, open(a.o, 'w'))
        print(f'{len(tt)} timing tests')
    elif a.cmd == 'eprom':
        j = json.load(open(a.args[0]))
        tests = j['tests'][a.first:a.first + a.count]
        if len(tests) > 255:
            sys.exit('at most 255 tests per image (byte counter)')
        asm = a.o[:-4] + '.asm'
        asm_batch(tests, bytes.fromhex(j['pat']), 'eprom', asm)
        img = assemble(asm, a.o, 0, 0xffff)
        print(f'{a.o}: {len(tests)} tests')
    elif a.cmd == 'pack':
        j = json.load(open(a.args[0]))
        tests = j['tests'][a.first:a.first + a.count]
        b = pack(tests, bytes.fromhex(j['pat']))
        json.dump({'batches': [(a.first + s, n, img.hex()) for s, n, img in b]}, open(a.o, 'w'))
        print(f'{a.o}: {len(b)} batches, {len(tests)} tests')
    elif a.cmd == 'run':                           # tests (assembles here) or packed batches (no assembler needed)
        import remon as R
        j = json.load(open(a.args[0]))
        if 'batches' in j:
            batches = [(s, n, bytes.fromhex(img)) for s, n, img in j['batches']]
            batches = [b for b in batches if a.first <= b[0] < a.first + a.count]
        else:
            batches = [(a.first + s, n, img) for s, n, img in pack(j['tests'][a.first:a.first + a.count], bytes.fromhex(j['pat']))]
        if a.emu:
            fac = lambda: R.Emulator()
        elif a.serial:
            dev = SerialDevice(a.serial)
            fac = lambda: dev
        else:
            dev = R.Device(a.dev)
            fac = lambda: dev
        first = batches[0][0]
        print(f'batch at test {first} first', flush=True)
        run_batches(batches, fac, log=lambda m: print(m, flush=True),
                    save=lambda res: json.dump({'first': first, 'results': res}, open(a.o, 'w')))
    elif a.cmd == 'load':                          # write the batch that starts at --first, without calling it
        import remon as R
        j = json.load(open(a.args[0]))
        b = [(s_, n, bytes.fromhex(img)) for s_, n, img in j['batches'] if s_ == a.first][0]
        img = b[2]
        reqs = [R.q_write(RAM_CODE + x, img[x:x + 64]) for x in range(0, len(img), 64)]
        R.Device(a.dev).xfer(reqs)
        print(f'batch {a.first}: {len(img)} bytes at {RAM_CODE:04X}')
    elif a.cmd == 'tracegen':                      # bus-trace tests: per mnemonic one form that differs in timing, one that agrees
        import re
        j = json.load(open(a.args[0]))
        diff = set()
        for l in open(a.args[1]):
            m = re.match(r'(.*?)\s{2,}\S+\s+-?[\d.]+\s+-?[\d.]+\s+[+-]', l)
            if m:
                diff.add(m.group(1).strip())
        pick, seen = [j['tests'][0]], set()
        for t in j['tests'][1:]:
            d = describe(t).rsplit('  ', 1)[0].strip()
            k = (t['mn'], d in diff)
            if k not in seen:
                seen.add(k)
                pick.append(t)
        out = []
        for t in pick:
            u = dict(t, trace=True, block=max(t['block'], 4) if t['block'] else 0)
            u['block'] = 8 if t['block'] else 0
            out.append(u)
        json.dump({'pat': j['pat'], 'tests': out}, open(a.o, 'w'))
        print(f'{len(out)} trace tests')
    elif a.cmd == 'merge':                         # result files of a resumed run -> one file from test 0
        res = []
        for fn in a.args:
            j = json.load(open(fn))
            res = res[:j['first']] + j['results']
        json.dump({'first': 0, 'results': res}, open(a.o, 'w'))
        print(f'{len(res)} results')
    elif a.cmd == 'tcompare':                      # timing: states per instruction, emulator against chip
        tests = json.load(open(a.args[2]))['tests']
        ra, rb = json.load(open(a.args[0]))['results'], json.load(open(a.args[1]))['results']

        def ticks(r):
            b = bytes.fromhex(r)
            return ((b[20 + 0x1c] | b[20 + 0x1d] << 8) - (b[20 + 0x1e] | b[20 + 0x1f] << 8)) & 0xffff
        base_a, base_b = ticks(ra[0]), ticks(rb[0])
        print(f'baseline (two TM0 reads): {base_a * 6} / {base_b * 6} states')
        rows = []
        for i in range(1, len(tests)):
            t = tests[i]
            n = t['block']
            sa = (ticks(ra[i]) - base_a) * 6 / n
            sb = (ticks(rb[i]) - base_b) * 6 / n
            rows.append((t, sa, sb))
        bad = [(t, x, y) for t, x, y in rows if abs(x - y) >= 0.5]
        for t, x, y in bad:
            print(f'{describe(t):40s} {x:6.2f} {y:6.2f}  {y - x:+.2f}')
        print(f'{len(rows) - len(bad)} / {len(rows)} forms agree within half a state per instruction '
              f'(columns: emulator, chip, difference; resolution 6 / 32 states)')
        sys.exit(1 if bad or not rows else 0)        # a difference, or nothing compared, fails
    elif a.cmd == 'compare':
        ja, jb = json.load(open(a.args[0])), json.load(open(a.args[1]))
        tests = json.load(open(a.args[2]))['tests'] if len(a.args) > 2 else None
        bad = 0
        for i, (x, y) in enumerate(zip(ja['results'], jb['results'])):
            if x == y:
                continue
            bad += 1
            bx, by = bytes.fromhex(x), bytes.fromhex(y)
            k = ja['first'] + i
            head = describe(tests[k]) if tests else ''
            diffs = [f'{n}: {bx[o:o + l].hex()} / {by[o:o + l].hex()}' for n, o, l in FIELDS if bx[o:o + l] != by[o:o + l]]
            print(f'test {k} {head}: ' + '; '.join(diffs))
        print(f'{len(ja["results"]) - bad} / {len(ja["results"])} tests agree')
        sys.exit(bad != 0)


if __name__ == '__main__':
    main()
