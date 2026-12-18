#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Gate 4 (hdl/upd78312/README.md 2.6; the rules: 4.1): the wide cycles to external memory and /EA low.
Programs made from the manual, run on the joined core from /RESET with /EA held low (tb_core.vhd's EAL): the vector
table, the CALLT table and the program are in the external image (tools/gate1.py's simulator).

Groups and their verdicts (results by the manual; the bus cycles by README 4.1):
  RESET    /EA low: the reset vector at 0000H / 0001H (two byte reads, low byte first) leads to the program; the
           state of J (the first prefetch's address cycle) is printed against the manual's 41 [M p.221], not judged.
  WORD     at the wait-state counts m = 3 (MM = 30H after /RESET, then 37H), 0, 1, 2 and with /EA high: MOVW AX,sfrp,
           MOVW sfrp,AX, MOVW sfrp,#word, XCHW AX,sfrp, ADDW sfrp,#word on the external access area FFB0H - FFBFH
           ("The external memory space can be accessed by SFR addressing" [M p.75]): the results; every word access
           is two byte cycles, the even address first, the odd one next with no cycle between, each 4 + m states
           (a refresh between them adds its 3); a write puts the low byte at the even address.
  REFRESH  sixteen word reads with refresh every 16 states: every result right, and at least one refresh between
           the two byte cycles of a word.
  VECTOR   /EA low: a vectored interrupt (EXIF0, vector 0004H), CALLT (table word 0042H), BRK (003EH): each lands
           once; the vector / table bytes read in order (printed: the states they take).
  EA       /EA switched at run time (the stimulus at FD90H): EXIF0 with /EA high goes through the internal ROM's
           vector, with /EA low again through the external table.

  gate4.py [--xp N] [--results FILE]      (build first: tools/build_core.sh; --results: every check, one line each, for diff)
Verdict line: "gate4: N / M checks pass".
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.append(os.path.join(ROOT, 'model', 'tools'))
from cpuroot import WORK, irom  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)
sys.path.insert(0, HERE)
import capcmp  # noqa: E402
import gate1  # noqa: E402

W = os.path.join(WORK, 'build', 'hdl', 'cpu3')
ASLINC = os.path.join(ROOT, 'asm', 'asl-current', 'include')     # (in git: the vendored assembler's names)
IROM = irom()                    # the internal ROM image: the test ROM (model/tools/cpuroot.py)
LOG0 = 0xD900
NST = 30000

prog, checks = [], []
addr = [0xD000]
pre = {}                      # external image bytes preset (address -> byte)
words = []                    # (group, desc, even address, kind 'R'/'W', m, value or None)


def L(*x):
    prog.extend(x)


def store(group, desc, want):
    a = addr[0]
    L(f'        mov     !0{a:04x}h,a')
    checks.append((group, desc, a, want & 0xff))
    addr[0] += 1


def logmark(v):
    L('        sel     rb1', f'        mov     a,#0{v:02x}h', '        mov     [hl+],a', '        sel     rb0')


def wait(n):
    L(f'        mov     b,#0{n:02x}h', f'w{len(prog)}:   dbnz    b,$w{len(prog)}')


def word_block(tag, m, base):
    """the five word instructions on FFB0H + base ... (README 4.1); results to the store area"""
    g = 'WORD'
    a0 = 0xFFB0 + base
    v = [(0x34 + base) & 0xff, (0x12 + base) & 0xff]
    for k, b in enumerate(v + [0, 0, 0, 0, 0x11, 0x22, 0xff, 0x10]):      # the area's bytes, by byte writes
        L(f'        mov     0{a0 + k:04x}h,#0{b:02x}h')
    L(f'        movw    ax,0{a0:04x}h')
    store(g, f'{tag}: MOVW AX,{a0:04X}H: A', v[1])
    L('        mov     a,x')
    store(g, f'{tag}: MOVW AX,{a0:04X}H: X', v[0])
    words.append((g, f'{tag}: MOVW AX,{a0:04X}H', a0, 'R', m, v[0] | v[1] << 8))
    w = 0x5678 + base
    L(f'        movw    ax,#0{w:04x}h', f'        movw    0{a0 + 2:04x}h,ax')
    words.append((g, f'{tag}: MOVW {a0 + 2:04X}H,AX', a0 + 2, 'W', m, w))
    w2 = 0x9abc + base
    L(f'        movw    0{a0 + 4:04x}h,#0{w2:04x}h')
    words.append((g, f'{tag}: MOVW {a0 + 4:04X}H,#word', a0 + 4, 'W', m, w2))
    L('        movw    ax,#3344h', f'        xchw    ax,0{a0 + 6:04x}h')
    store(g, f'{tag}: XCHW AX,{a0 + 6:04X}H: A', 0x22)
    L('        mov     a,x')
    store(g, f'{tag}: XCHW AX,{a0 + 6:04X}H: X', 0x11)
    words.append((g, f'{tag}: XCHW (read)', a0 + 6, 'R', m, 0x2211))
    words.append((g, f'{tag}: XCHW (write)', a0 + 6, 'W', m, 0x3344))
    L(f'        addw    0{a0 + 8:04x}h,#0101h')
    words.append((g, f'{tag}: ADDW (read)', a0 + 8, 'R', m, 0x10ff))
    words.append((g, f'{tag}: ADDW (write)', a0 + 8, 'W', m, 0x1200))


def build_program():
    rom = open(IROM, 'rb').read()
    rvec = rom[4] | rom[5] << 8                                     # EXIF0 through the internal ROM (/EA high)
    L('        cpu     78310', '        page    0', '        include "reg78310.inc"',
      '        org     0000h', '        db      (start) & 0ffh, (start) >> 8',
      '        org     0004h', '        db      (hx4) & 0ffh, (hx4) >> 8',
      '        org     003eh', '        db      (hbrk) & 0ffh, (hbrk) >> 8',
      '        org     0042h', '        db      (ct1) & 0ffh, (ct1) >> 8',
      '        org     2000h', '        br      !start',
      f'        org     0{rvec:04x}h', '        br      !hx4r',
      '        org     2100h',
      'start:  movw    sp,#0dfffh', '        sel     rb1', f'        movw    hl,#0{LOG0:04x}h', '        sel     rb0')
    logmark(0x01)                                                   # RESET: the program is reached
    # ---- WORD at m = 3 (MM = 30H from /RESET), then 37H, 07H, 17H, 27H ------------------------------------------
    word_block('m3 reset', 3, 0)
    for mm, m in ((0x37, 3), (0x07, 0), (0x17, 1), (0x27, 2)):
        L(f'        mov     mm,#0{mm:02x}h')
        word_block(f'MM {mm:02X}H', m, 0)
    L('        mov     mm,#37h')
    # ---- REFRESH: sixteen word reads with refresh every 16 states (m = 3) --------------------------------------
    L('        mov     0ffbah,#0a5h', '        mov     0ffbbh,#05ah', '        mov     rfm,#10h')
    for k in range(16):
        L(f'        movw    ax,0ffbah')
        words.append(('REFRESH', f'read {k}', 0xFFBA, 'R', 3, 0x5aa5))
        store('REFRESH', f'read {k}: A', 0x5a)
        L('        mov     a,x')
        store('REFRESH', f'read {k}: X', 0xa5)
        if k % 3 == 1:
            L('        nop')
    L('        mov     rfm,#00h')
    # ---- VECTOR: EXIF0, CALLT, BRK through the external tables -------------------------------------------------
    logmark(0xA1)
    L('        mov     eic0,#03h', '        ei', '        mov     a,#2', '        mov     !0fd84h,a')
    wait(60)
    L('        di')
    logmark(0xA2)
    L('        callt   [0042h]')
    logmark(0xA3)
    L('        brk')
    logmark(0xA4)
    # ---- EA: /EA high, EXIF0 through the internal ROM's vector; /EA low again, through the external table -------
    L('        mov     a,#1', '        mov     !0fd90h,a')
    word_block('/EA high', 3, 0)
    L('        ei', '        mov     a,#2', '        mov     !0fd84h,a')
    wait(60)
    L('        di', '        mov     a,#0', '        mov     !0fd90h,a')
    logmark(0xA5)
    L('        ei', '        mov     a,#2', '        mov     !0fd84h,a')
    wait(60)
    L('        di')
    logmark(0xEE)
    L('        mov     !0fd91h,a', 'fin:    br      fin')         # the test bench ends the run (README 2.6)
    # handlers
    L('hx4:    sel     rb1', '        push    ax', '        mov     a,#14h', '        mov     [hl+],a', '        pop     ax',
      '        sel     rb0', '        reti')
    L('hx4r:   sel     rb1', '        push    ax', '        mov     a,#15h', '        mov     [hl+],a', '        pop     ax',
      '        sel     rb0', '        reti')
    L('ct1:    sel     rb1', '        mov     a,#31h', '        mov     [hl+],a', '        sel     rb0', '        ret')
    L('hbrk:   sel     rb1', '        mov     a,#3eh', '        mov     [hl+],a', '        sel     rb0',
      '        set1    ccw.0', '        reti')
    L('        end')


def main(a):
    gate1.results_arg(a)
    build_program()
    asm = os.path.join(W, 'gate4.asm')
    open(asm, 'w').write('\n'.join(prog) + '\n')
    lst = os.path.join(W, 'gate4.lst')
    r = subprocess.run([gate1.ASL, '-q', '-L', '-i', ASLINC, '-olist', lst, '-o', os.path.join(W, 'gate4.p'), asm],
                       capture_output=True, text=True)
    if r.returncode:
        sys.exit('gate4: asl: ' + r.stdout[-3000:] + r.stderr[-2000:])
    binf = os.path.join(W, 'gate4.bin')
    subprocess.run([gate1.P2BIN, '-q', os.path.join(W, 'gate4.p'), binf, '-r', '$0-$ffff', '-l', '0'], check=True)
    img = bytearray(open(binf, 'rb').read())
    for ad, v in pre.items():
        img[ad] = v
    open(binf, 'wb').write(img)
    lab = {}
    for ln in open(lst, errors='replace'):
        mm = re.match(r'\s*\d+/\s*([0-9A-F]+) :.*?\s(\w+):\s', ln)
        if mm:
            lab[mm.group(2).lower()] = int(mm.group(1), 16)
    gate1.XP = int(a[a.index('--xp') + 1]) if '--xp' in a else 1
    log, dt = gate1.simulate(binf, NST, 'gate4', ('-gEAL=true',))
    cyc, rf, rfm = capcmp.sim_log(log)
    # the raw order of cycles and refresh starts (a refresh between two byte cycles)
    raw = []
    for ln in open(log):
        p = ln.split()
        if p[0] == 'end':
            break
        if p[1] in ('-', 'R', 'W'):
            raw.append(('C', p[1], int(p[5], 16) << 8 | int(p[7], 16), None if p[3] == '--' else int(p[3], 16),
                        int(p[4])))
        elif p[1] == 'F':
            raw.append(('F', '-', 0, None, int(p[4])))
    raw.sort(key=lambda x: (x[4], x[0] == 'C'))                     # in states (a cycle's line is its marker's)
    res = {}

    def judge(g, ok, desc):
        res.setdefault(g, [0, 0])
        res[g][0] += 1
        res[g][1] += bool(ok)
        gate1.result(g, 'pass' if ok else 'FAIL', desc)
        if not ok:
            print(f'    {g}: {desc}: FAIL')
    mem = {}
    for x in raw:
        if x[0] == 'C' and x[1] == 'W':
            mem[x[2]] = x[3]
    for g, desc, ad, want in checks:
        got = mem.get(ad)
        judge(g, got == want, f'{desc}: got {None if got is None else "%02x" % got}, want {want:02x}')
    # the log of marks and handlers
    lg, ad = [], LOG0
    while ad in mem:
        lg.append(mem[ad])
        ad += 1
    print('  log: ' + ' '.join('%02X' % x for x in lg))
    # RESET
    judge('RESET', lg[:1] == [0x01], 'the program reached from the reset vector at 0000H')
    rv = [x for x in raw if x[0] == 'C'][:4]
    judge('RESET', [(x[1], x[2]) for x in rv[:2]] == [('R', 0x0000), ('R', 0x0001)] and
          rv[0][3] == lab['start'] & 0xff and rv[1][3] == lab['start'] >> 8,
          f'the vector read as two byte cycles 0000H, 0001H: {rv[:2]}')
    first = next((x for x in raw if x[0] == 'C' and x[2] == lab['start']), None)
    if first:
        print(f'  RESET: the vector bytes\' markers in states {rv[0][4]}, {rv[1][4]}; the first prefetch '
              f'({lab["start"]:04X}H) marker in state {first[4]}: J in state {first[4] - 2} '
              f'(manual: 41 with the vector in external memory, 11 in the internal ROM) [printed, not judged]')
    # WORD and REFRESH: every word access as two byte cycles, even then odd, back to back (or a refresh between)
    def nxt(i):
        """the next cycle behind raw[i] and whether a refresh lies between"""
        j, rfb = i + 1, False
        while j < len(raw) and raw[j][0] == 'F':
            rfb, j = True, j + 1
        return (j, rfb) if j < len(raw) else (None, rfb)
    pos = 0
    between = 0
    for g, desc, a0, kind, m, val in words:
        # the word's two cycles: the even address, the odd one next (in program order, from the last match on)
        idx = None
        for i in range(pos, len(raw)):
            if raw[i][0] == 'C' and raw[i][1] == kind and raw[i][2] == a0:
                j, rfb = nxt(i)
                if j is not None and raw[j][1] == kind and raw[j][2] == a0 + 1:
                    idx = i
                    break
        if idx is None:
            judge(g, False, f'{desc}: no {kind} cycles {a0:04X}H, {a0 + 1:04X}H back to back')
            continue
        nx = raw[j]
        pos = j + 1
        got = raw[idx][3] | nx[3] << 8
        dist = nx[4] - raw[idx][4]
        ok = got == val and dist == 4 + m + (3 if rfb else 0)
        between += rfb
        judge(g, ok, f'{desc}: {kind} {a0:04X}H then {a0 + 1:04X}H: {raw[idx]} {nx} (want {val:04X}, '
                     f'{4 + m} states apart{" + 3 (refresh)" if rfb else ""})')
    print(f'  REFRESH: a refresh between the two byte cycles of {between} word accesses')
    judge('REFRESH', between >= 1, 'a refresh between the two byte cycles of a word at least once')
    # VECTOR and EA
    sec, cur = {}, None
    for x in lg:
        if x in (0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0xEE):
            cur = x
            sec[cur] = []
        elif cur is not None:
            sec[cur].append(x)
    judge('VECTOR', sec.get(0xA1) == [0x14], f'EXIF0 through the external vector 0004H: {sec.get(0xA1)}')
    judge('VECTOR', sec.get(0xA2) == [0x31], f'CALLT [0042H] through the external table: {sec.get(0xA2)}')
    judge('VECTOR', sec.get(0xA3) == [0x3E], f'BRK through the external vector 003EH: {sec.get(0xA3)}')
    judge('EA', sec.get(0xA4) == [0x15], f'/EA high: EXIF0 through the internal ROM\'s vector: {sec.get(0xA4)}')
    judge('EA', sec.get(0xA5) == [0x14], f'/EA low again: EXIF0 through the external vector: {sec.get(0xA5)}')
    for nm, a0 in (('EXIF0', 0x0004), ('CALLT', 0x0042), ('BRK', 0x003E)):
        rr = [x for x in raw if x[0] == 'C' and x[2] in (a0, a0 + 1)]
        if len(rr) >= 2:
            print(f'  {nm}: the table bytes {a0:04X}H / {a0 + 1:04X}H: markers in states {rr[0][4]}, {rr[1][4]} '
                  f'(kinds {rr[0][1]} {rr[1][1]})')
    for g, (n, ok) in res.items():
        print(f'  {g}: {ok} / {n}')
    tot, okc = sum(n for n, _ in res.values()), sum(ok for _, ok in res.values())
    print(f'gate4: {okc} / {tot} checks pass ({dt:.0f} s simulation)')
    return 0 if okc == tot else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
