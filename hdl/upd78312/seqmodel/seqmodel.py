#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Cycle-level model of the uPD78312's bus unit and prefetch queue: the reference for the state-level sequencer in VHDL.
See hdl/upd78312/seqmodel/README.md.

Structure (from the bus traces):
  * bus unit: one cycle at a time. Fetch / external read / external write = 4 states (+ m wait states); internal
    accesses (SFR, saddr) are cycles too, with their own lengths. Requests of the execution unit have priority over
    prefetch; prefetch runs whenever the queue has room.
  * queue: QSIZE bytes. The execution unit takes a byte when its micro-program needs it (opcode bytes at decode,
    operand bytes when used), so a byte that stays in the queue during a long operation blocks prefetch.
  * execution unit: per instruction a micro-program of steps:
      ('take', n)          take n bytes from the queue (waits for them)
      ('exec', k)          k states of internal work
      ('bus', kind, len)   a data cycle (R / W external, I internal) of len states; waits for the bus
      ('branch',)          taken branch: flush the queue, fetch from the target (the next copy in the tests)
    The instruction ends when its program ends; the next one starts in the next state.

  seqmodel.py check [results/busan_2026-11-14.txt]   model period against the measured period per form
"""
import re
import sys

QSIZE = 2
FETCH = 4
PCLK = 3              # peripheral-bus clock in states: ('bus', 'P', len) cycles start on a multiple of PCLK
PHASE = 0
LAT = 0               # states from a fetched byte's arrival to its use when the execution unit waited for it
SYNC_HOLDS_BUS = True # the bus unit waits for the peripheral clock (no prefetch while waiting)


class Model:
    def __init__(self, programs, length):
        self.programs = programs          # list of micro-programs, one per instruction in program order
        self.length = length              # bytes per instruction

    def run(self, ncopies=8):
        """steady-state simulation of ncopies consecutive instructions; returns the first-fetch time of each copy"""
        t = 0
        bus_free = 0                       # state when the bus is free
        slots = [0] * QSIZE                # times when queue slots become free
        queue = []                         # times when queued bytes became available
        fetch_addr = 0                     # byte index of the next fetch
        consumed = 0                       # bytes taken by the execution unit
        first_fetch = {}
        self.fetches = []
        self.data = []
        total = ncopies * self.length

        def prefetch_until(limit):
            nonlocal bus_free, fetch_addr
            while slots and fetch_addr < total + 8:
                start = max(bus_free, min(slots))
                if start + FETCH > limit:
                    break
                slots.remove(min(slots))
                if fetch_addr % self.length == 0:
                    first_fetch[fetch_addr // self.length] = start
                self.fetches.append((start, fetch_addr))
                queue.append(start + FETCH)
                bus_free = start + FETCH
                fetch_addr += 1

        def take():
            nonlocal t, consumed
            guard = 0
            while not queue:
                prefetch_until(max(bus_free, min(slots) if slots else bus_free) + FETCH)
                guard += 1
                if guard > 50:
                    raise RuntimeError('program takes more bytes than available')
            prefetch_until(t)
            avail = queue.pop(0)
            t = max(t, avail + (LAT if avail > t else 0))
            slots.append(t)
            consumed += 1

        for k in range(ncopies):
            for step in self.programs[k]:
                op = step[0]
                if op == 'bus' and step[1] in ('PR', 'PW'):   # counter unit: >= len states, ends on the counter
                    # clock (period PCLK); a write ends 2 states after the phase a read ends on (phase test 2026-11-15)
                    prefetch_until(t)
                    start = max(t, bus_free)
                    end = start + step[2]
                    end += (PHASE + (2 if step[1] == 'PW' else 0) - end) % PCLK
                    self.data.append((start, 'I'))
                    bus_free = t = end
                    continue
                if op == 'take':
                    for _ in range(step[1]):
                        take()
                elif op == 'exec':
                    prefetch_until(t + step[1])
                    t += step[1]
                elif op == 'bus':
                    prefetch_until(t)
                    start = max(t, bus_free)
                    if step[1] == 'P':           # peripheral bus: wait for its clock edge
                        start = start + (PHASE - start) % PCLK
                        if SYNC_HOLDS_BUS:
                            bus_free = start
                        else:
                            prefetch_until(start)
                            start = max(start, bus_free)
                            start = start + (PHASE - start) % PCLK
                    self.data.append((start, 'I' if step[1] == 'P' else step[1]))
                    bus_free = start + step[2]
                    t = bus_free
                elif op == 'branch':             # taken: drop the queue, refetch from the next instruction
                    prefetch_until(t)
                    slots.extend([t] * len(queue))
                    queue.clear()
                    fetch_addr = consumed
                    bus_free = max(bus_free, t + 1)
            prefetch_until(t)
        prefetch_until(t + 60)
        return [first_fetch[k] for k in sorted(first_fetch) if k < ncopies]


def period(programs, length):
    m = Model([programs] * 9, length)
    ff = m.run(9)
    per = [ff[k + 1] - ff[k] for k in range(3, 7)]
    t4 = ff[4]
    ev = [(t, f'F{a - 4 * length:+d}') for t, a in m.fetches] + [(t, k) for t, k in m.data]
    pat = [f'{t - t4:.0f}{k}' for t, k in sorted(ev) if t4 <= t < ff[5]]
    return sum(per) / len(per), pat


def measured_pattern(text):
    """busan pattern without the addresses of data cycles (I0A -> I)"""
    out = []
    for x in text.split():
        if x.startswith('('):
            break
        m = re.match(r'(\d+)([FRWI])(.*)', x)
        out.append(m.group(1) + m.group(2) + (m.group(3) if m.group(2) == 'F' else ''))
    return out


# ---- micro-programs per form (the first classes; fitted against the traces) -------------------------------------------
BRANCHES = {'BNZ', 'BZ', 'BNC', 'BC', 'BNV', 'BV', 'BP', 'BN', 'BLT', 'BGE', 'BLE', 'BGT', 'BNH', 'BH', 'BF', 'BT', 'BFSET',
            'BTCLR', 'DBNZ', 'BR'}


def program(b, mn, taken=False):
    n = len(b)
    if mn in BRANCHES and (b[0] in range(0x80, 0x88) or b[0] in (0x02, 0x03, 0x07, 0x14, 0x32, 0x33)):
        # relative branches with register / PSW conditions: fetch-bound when not taken; taken: 8 states, then the queue is
        # dropped and refetched one state later
        return ([('take', n), ('exec', 8), ('branch',)] if taken else [('take', n)]), n
    if mn == 'CALL' and b[0] == 0x28:
        # CALL !addr16: the return address is pushed before the target bytes are taken
        return [('take', 1), ('bus', 'W', 4), ('bus', 'W', 4), ('take', 2), ('exec', 4), ('branch',)], n
    if mn in ('NOP', 'ADJ4', 'SWRS', 'DI', 'EI') or (mn in ('INC', 'DEC') and n == 1):
        return [('take', 1)], n
    if mn in ('SET1', 'CLR1', 'NOT1') and n == 1:      # CY
        return [('take', 1)], n
    if mn in ('MOV1', 'AND1', 'OR1', 'XOR1', 'SET1', 'CLR1', 'NOT1', 'SEL', 'INCW', 'DECW') and n == 2 and b[0] in (2, 3, 5):
        return [('take', 2)], n
    if mn in ('MULU', 'DIVUW', 'MULUW', 'DIVUX'):
        work = {'MULU': 17, 'DIVUW': 25, 'MULUW': 26, 'DIVUX': 48}[mn]   # internal work after the opcode byte
        return [('take', 1), ('exec', work), ('take', 1)], n
    return None, n


import json
import os
FITTED = {k: [tuple(x) for x in v] for k, v in
          json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fitted.json'))).items()}


def check(path):
    rows = 0
    for line in open(path).read().splitlines()[1:]:
        m = re.match(r'(.{34}) +([\d.na]+) +([\d.na]+) +([\d.?]+)\s+(.*)', line)
        if not m or m.group(4) == '?':
            continue
        form = m.group(1).strip()
        parts = form.split()
        mn = parts[-1]
        b = [int(x, 16) if re.fullmatch(r'[0-9A-F]{2}', x) else 0 for x in parts[:-1] if x != 'T' or True]
        if 'T' in parts:
            b = b + [0]
        mpat0 = [x for x in m.group(5).split() if 'F' in x and not x.startswith('(')]
        taken = len(mpat0) > len(b)
        prog, n = program(b, mn, taken)
        if prog is None and form in FITTED:            # per-form programs from fit.py, until the rules per mode are derived
            prog, n = FITTED[form], len(b)
        if prog is None:
            continue
        p, pat = period(prog, n)
        meas = float(m.group(4))
        mpat = measured_pattern(m.group(5))
        rows += 1
        ok = abs(p - meas) < 0.5 and pat == mpat
        print(f'{form:34s} measured {meas:6.2f} {" ".join(mpat):24s} model {p:6.2f} {" ".join(pat):24s}{"" if ok else "  <-- differs"}')
    print(f'{rows} forms modelled')


if __name__ == '__main__':
    if sys.argv[1:2] == ['check']:
        check(sys.argv[2] if len(sys.argv) > 2 else 'fw/itest/results/busan_2026-11-14.txt')
