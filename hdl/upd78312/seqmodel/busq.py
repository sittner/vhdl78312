#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""State-by-state model of the uPD78312 bus unit, prefetch queue and execution unit (replaces the look-ahead model of
seqmodel.Model for cycle positions; see README "Queue rules").

Each state t:
  1. the bus unit completes a cycle ending at t (a fetched byte enters the queue at t);
  2. the execution unit runs its micro-program as far as it can at t;
  3. if the bus is idle: a pending data request starts (data before prefetch); otherwise a fetch starts when the
     queue has room. The bus unit does not look ahead: a fetch that can start, starts.

Micro-program steps:
  ('peek', q)               wait until the next q instruction bytes have arrived (they stay in the queue)
  ('take', q)               peek q, then free every byte peeked so far (their queue slots become free)
  ('stake', q) / ('speek', q)   as take / peek, but bytes that wait in the queue are taken one per state
  ('exec', k)               k states of internal work
  ('bus', kind, len[, gap]) data cycle: R / W external, I internal, PR / PW counter unit (>= len states, ends on the
                            counter clock: PR on phase 0, PW on phase 2 of PCLK), X internal without ALE; gap = 1: not in the state right
                            after a fetch ends
  ('release',)              free the opcode's queue slot now (HOLD_OP)
  ('fresh', k)              k states if the byte taken last came in in this state (it was not waiting in the queue)
  ('stop',)                 flush the queue and stop prefetching until the next branch (interrupt entry)
  ('branch'[, extra[, back]]) taken branch: flush the queue (a fetch in progress completes, its byte is dropped);
                            the target fetch starts 1 state after the bus is free
  ('until', k)              not before k states after the opcode was taken
  ('meta', {...})           first step, code in internal RAM: ask (the request for the rest of the instruction comes
                            that many states after the opcode), ntake (bytes the program takes; the rest is kept for
                            the data cycle), skip (bytes before the opcode that run as a step of their own)

Code in internal RAM (Sim(..., iram=True); captured 2026-11-17, model/emu/busq.h has the same): the bus unit does not
prefetch. A fetch (3 states, ALE only) starts one state after the execution unit asks for bytes that are not in the
queue: the next opcode once the instruction before is finished (a read has delivered its data), or the rest of the
instruction once its opcode is taken. The burst goes on while the need lasts; the bus unit sees its end one state late,
so one more byte is fetched when the queue has room. The execution unit stands still during these cycles. A branch
target gets a 2-state cycle with its address that delivers nothing.
Bus kinds 'IW' (internal write) and 'IR' (internal read) are reported as 'I'; they tell the direction, which decides
when the next fetch may start.
"""
QSIZE = 3             # bytes, including the opcode of the executing instruction (manual 10.2)
FETCH = 4
PCLK = 3
HOLD_OP = True        # the opcode keeps its queue slot until the instruction ends (or ('release',))
LASTBUS_OVERLAP = True   # the next instruction's decode overlaps the last bus cycle of the instruction
LASTEXT_RULE = True   # the target fetch's extra state only after an external cycle
IROM_FETCH = 2        # internal-ROM fetch (CALLF into the mask ROM, step 3)
FREE_LATE = True      # a queue slot the execution unit frees is seen by the bus unit one state later (a byte
                      # that arrives and is used in the same state never counts)
FREE_AT_CYCLE = True  # operand bytes kept in the queue are freed when the first data cycle starts
M = 0                 # wait states of external cycles (MM register): fetches and R / W take 4 + M


class Sim:
    def __init__(self, programs, length, qsize=None, irom=None, iram=False):
        self.irom = irom or [False] * len(programs)    # instruction fetched from the internal ROM (2-state cycles)
        self.iram = iram                               # the whole stream runs in internal RAM
        self.programs = programs
        self.lengths = list(length) if isinstance(length, (list, tuple)) else [length] * len(programs)
        self.length = self.lengths[0]
        self.qsize = QSIZE if qsize is None else qsize

    def run(self, ncopies, tmax=5000):
        starts = [0]
        for ln in self.lengths:
            starts.append(starts[-1] + ln)
        total = starts[ncopies]
        L = self.length
        self.starts = starts
        queue = []                   # [addr, arrival] of fetched bytes not yet freed
        fetch_addr = 0
        ptr = 0                      # next instruction byte the execution unit looks at
        bus_end = 0
        bus_kind = None              # 'F' or 'D'
        bus_addr = None
        last_fetch_end = -10
        block_until = 0
        req = None                   # pending data request (kind, len, gap)
        force = False                # after a taken branch the target fetch goes before data requests
        eu_wait = 0                  # execution unit busy until
        eu_bus = False               # waiting for its data cycle to end
        k, pc = 0, 0
        rem = None                   # bytes still to take / peek in the current step
        region = bool(self.irom[0]) if self.irom else False   # internal ROM region of the fetch address
        drop_below = 0               # fetched bytes below this address are dropped (early refetch after RETCS)
        qlim = None                  # prefetch limit of the executing instruction (('qlimit', n))
        cur_early = False            # the data cycle in progress released the execution unit at its start
        last_ext = True              # the last bus cycle was external (address setup needed before the next one)
        fresh = False                # the byte taken last came in in the state it was taken
        waiting = False              # the execution unit waits for a byte
        req_t = -1                   # the state the pending request was made in
        last_take = -1               # the state the last byte was taken in
        # code in internal RAM
        ram = self.iram
        need_prev = False            # the execution unit asked for bytes in the state before
        bus_ram = bus_wr = gate_now = bus_tgt = False
        gate_from, t_op = -1, -1
        op_taken = blocked_bytes = False
        blocked_last = 0
        meta = {}
        self.fetches, self.data, first = [], [], {}
        self.quiet = set()           # sequential internal-ROM fetches (no ALE)
        t = 0
        while t < tmax and k < ncopies:
            # 1. bus completion
            arrived = None
            if bus_kind is not None and bus_end == t:
                if bus_kind == 'F':
                    if bus_addr is not None and bus_addr >= drop_below:
                        queue.append([bus_addr, t])
                        arrived = bus_addr
                    last_fetch_end = t
                else:
                    if not cur_early:
                        eu_bus = False
                bus_kind = None
            snap = len(queue)            # the queue as the bus unit sees it in this state
            was_waiting, waiting = waiting, False   # the execution unit was waiting for a byte when this state began
            if ram and bus_kind is None and need_prev and req is None and not force and t >= block_until:
                # a fetch in internal RAM: it starts before the execution unit's step, which then does not run. Bytes
                # the instruction takes go to the execution unit that waits for them and hold no slot.
                lo = starts[k] + meta.get('skip', 0) + 1 if k < ncopies else 0
                n_take = meta.get('ntake', self.lengths[k] if k < ncopies else 1) - 1 - meta.get('skip', 0) if not meta.get('keep_ofs') else 0
                fill = sum(1 for q in queue if not (lo <= q[0] < lo + n_take))
                if fill < self.qsize:
                    self.fetches.append((t, fetch_addr))
                    self.data.append((t, 'f'))
                    bus_kind, bus_end, bus_addr = 'F', t + 3, fetch_addr
                    bus_ram, gate_from, gate_now, bus_tgt, last_ext = True, t, True, False, False
                    fetch_addr += 1
            gated = ram and bus_kind == 'F' and bus_ram and (gate_from < t or gate_now)
            if gated and eu_wait >= t:
                eu_wait += 1                       # its exec states do not run either
            # 2. execution unit
            while k < ncopies and not eu_bus and t >= eu_wait and not gated:
                prog = self.programs[k]
                if pc == 0 and prog and prog[0][0] == 'meta':
                    meta = prog[0][1]
                    op_taken = False
                    pc = 1
                elif pc == 0:
                    meta, op_taken = {}, False
                if pc >= len(prog):
                    queue = [q for q in queue if q[0] >= ptr]      # the opcode's slot is freed at the end
                    qlim = None
                    k, pc = k + 1, 0
                    meta, op_taken = {}, False
                    continue
                blocked_bytes = False
                st = prog[pc]
                op = st[0]
                if op in ('peek', 'take', 'speek', 'stake'):
                    serial, op = op[0] == 's', op[-4:]
                    if rem is None:
                        rem = st[1]
                    have = {a for a, arr in queue if arr <= t}
                    pause = False
                    while rem and ptr in have:   # one byte at a time, as the bytes arrive
                        if serial and last_take == t:
                            eu_wait, pause = t + 1, True
                            break
                        fresh = arrived == ptr
                        if ptr == starts[k] + meta.get('skip', 0):
                            op_taken, t_op = True, t
                        ptr += 1
                        rem -= 1
                        last_take = t
                        if op == 'take':
                            queue = [q for q in queue if q[0] >= ptr or (HOLD_OP and q[0] == starts[k] + meta.get('keep_ofs', 0))]
                    if pause:
                        break
                    if rem:
                        waiting = True
                        blocked_bytes, blocked_last = True, ptr + rem - 1
                        break
                    if op == 'take':
                        queue = [q for q in queue if q[0] >= ptr or (HOLD_OP and q[0] == starts[k] + meta.get('keep_ofs', 0))]
                    rem = None
                    pc += 1
                elif op == 'exec':
                    eu_wait = t + st[1]
                    pc += 1
                elif op == 'fresh':
                    if fresh:
                        eu_wait = t + st[1]
                    pc += 1
                elif op == 'until':
                    eu_wait = max(t, t_op + st[1])
                    pc += 1
                elif op == 'bus':
                    if req is not None:               # a request of the previous instruction has not started yet
                        break
                    # the last bus cycle of an instruction: the next instruction's decode overlaps it (LASTBUS_OVERLAP);
                    # the execution unit goes on once the cycle has started
                    early = LASTBUS_OVERLAP and pc == len(prog) - 1
                    req = (st[1], st[2], st[3] if len(st) > 3 else 0, early)
                    req_t = t
                    eu_bus = not (len(st) > 4 and st[4] == 'async')   # async: the execution unit does not wait for it
                    pc += 1
                elif op == 'stop':                    # interrupt entry: flush the queue, no prefetch until the branch
                    queue = []
                    snap, arrived = 0, None
                    if bus_kind == 'F':
                        bus_addr = None
                    block_until = 10 ** 9
                    force = False                     # a target fetch that has not started yet is dropped too
                    pc += 1
                elif op == 'qlimit':                  # prefetch at most st[1] bytes beyond this instruction
                    qlim = st[1]
                    pc += 1
                elif op == 'release':                 # the micro-program frees the opcode's slot early
                    queue = [q for q in queue if q[0] >= ptr]
                    pc += 1
                elif op == 'branch':
                    queue = []
                    snap, arrived = 0, None
                    if bus_kind == 'F':
                        bus_addr = None      # the fetch in progress is discarded
                    fetch_addr = ptr - (st[2] if len(st) > 2 else 0)   # st[2]: fetching starts that many bytes early
                    drop_below = ptr                                     # (RETCS); those bytes are dropped
                    # the target fetch: 1 state after the bus is free (external address setup); no extra state for an
                    # internal-ROM target or with st[1] = 0 (CALLT: the target comes from the data bus)
                    nk = k + 1
                    extra = 0 if (nk < len(self.irom) and self.irom[nk]) else (st[1] if len(st) > 1 else 1)
                    if bus_kind is not None:
                        block_until = max(t + extra, bus_end + (extra if (last_ext or not LASTEXT_RULE) else 0))
                    else:
                        block_until = t + extra
                    region = nk < len(self.irom) and self.irom[nk]
                    force = True
                    if ram:
                        block_until = t
                    pc += 1
            # 3. arbitration
            if FREE_LATE:
                vis = snap - (1 if arrived is not None and was_waiting and all(q[0] != arrived for q in queue) else 0)
            else:
                vis = len(queue)
            can_fetch = ((vis < self.qsize and (qlim is None or fetch_addr < ptr + qlim)) or force) \
                and fetch_addr < total + 2 * L and t >= block_until
            # a request made in the very state a fetch ends does not stop the next fetch when the queue has room
            # (not when the execution unit had been waiting for that byte)
            data = req is not None and not force and not (req_t == t and last_fetch_end == t and can_fetch and not was_waiting and not ram)
            if bus_kind is None:
                if data:
                    kind, ln, gap, early = req
                    if not (gap and t == last_fetch_end):     # not in the state right after a fetch
                        end = t + ln + (M if kind in ('R', 'W') else 0)
                        if kind in ('PR', 'PW'):
                            end += ((2 if kind == 'PW' else 0) - end) % PCLK
                        if kind != 'X':                      # X: holds the bus, no ALE (internal register)
                            self.data.append((t, 'I' if kind in ('PR', 'PW', 'IR', 'IW') else kind))
                        bus_kind, bus_end, req = 'D', end, None
                        bus_wr = kind in ('W', 'PW', 'IW')
                        last_ext = kind in ('R', 'W')
                        if FREE_AT_CYCLE:                    # the bytes kept for this cycle (address, immediate) leave the queue
                            queue = [q for q in queue if q[0] >= ptr or (HOLD_OP and q[0] == starts[k] + meta.get('keep_ofs', 0))]
                        cur_early = early
                        if early:                             # 1 state before an external write ends (bench)
                            eu_bus = False
                            eu_wait = max(end - 1, t + 1) if kind in ('W', 'IW') else t + 1
                elif ram:
                    if force and t >= block_until:           # a branch target: a 2-state cycle that delivers nothing
                        self.data.append((t, 'f'))
                        bus_kind, bus_end, bus_addr = 'F', t + 2, None
                        bus_ram, gate_from, gate_now, bus_tgt, last_ext, force = True, t, False, True, False, False
                elif ((vis < self.qsize and (qlim is None or fetch_addr < ptr + qlim)) or force) \
                        and fetch_addr < total + 2 * L and t >= block_until:
                    internal = region          # sequential fetches stay in the region of the last branch target
                    self.fetches.append((t, fetch_addr))
                    if internal and force:
                        self.data.append((t, 'IF'))           # internal-ROM fetch as a branch target: an ALE cycle on the
                                                              # bus; the sequential ones are not on the bus (bench)
                    elif internal:
                        self.quiet.add(t)
                    bus_kind, bus_end, bus_addr = 'F', t + (IROM_FETCH if internal else FETCH + M), fetch_addr
                    last_ext = not internal
                    fetch_addr += 1
                    force = False
            if ram:
                # the need for bytes as the bus unit sees it in the next state: the opcode when the execution unit waits
                # for it (1 byte); with the opcode taken, the rest of the instruction (from `ask` states after it). Not
                # while a read is running or asked for, nor during a target cycle.
                have = {q[0] for q in queue}
                need = False
                if k < ncopies:
                    last = starts[k] + self.lengths[k] - 1
                    if op_taken and self.lengths[k] - meta.get('skip', 0) > 1:
                        need = last not in have and last >= ptr and t >= t_op + meta.get('ask', 0)
                    else:
                        need = blocked_bytes and (blocked_last if op_taken else ptr) not in have
                rd_busy = (bus_kind == 'D' and not bus_wr and bus_end > t) or (req is not None and req[0] in ('R', 'IR', 'I', 'PR')) \
                    or (bus_kind == 'F' and bus_tgt and bus_end > t)
                need_prev = need and not rd_busy
            t += 1
        # first fetch of each copy: the last fetch of its first byte (a branch refetches)
        ff = {}
        idx = {a: i for i, a in enumerate(starts)}
        for tt, a in self.fetches:
            if a in idx:
                ff[idx[a]] = tt
        return [ff[i] for i in sorted(ff) if i < ncopies]


def period(prog, length, ncopies=10):
    s = Sim([prog] * ncopies, length)
    ff = s.run(ncopies)
    per = [ff[i + 1] - ff[i] for i in range(4, 8)]
    t4, t5 = ff[4], ff[5]
    ev = [(t, f'F{a - 4 * length:+d}') for t, a in s.fetches] + [(t, kd) for t, kd in s.data]
    pat = [f'{t - t4}{kd}' for t, kd in sorted(ev) if t4 <= t < t5]
    return sum(per) / len(per), pat


def period_multi(unit, lens, ncopies=10, irom=None):
    """a copy of several instructions (programs unit, byte lengths lens); period and pattern of copy 4 as period()"""
    u = len(unit)
    s = Sim(list(unit) * ncopies, list(lens) * ncopies, irom=list(irom) * ncopies if irom else None)
    ff = s.run(u * ncopies)
    cs = [ff[i * u] for i in range(ncopies) if i * u < len(ff)]
    per = [cs[i + 1] - cs[i] for i in range(4, min(8, len(cs) - 1))]
    L = sum(lens)
    t4, t5 = cs[4], cs[5]
    ifetch = {t for t, kd in s.data if kd == 'IF'}
    ev = [(t, f'F{a - 4 * L:+d}') for t, a in s.fetches if t not in ifetch and t not in s.quiet] + [(t, 'I' if kd == 'IF' else kd) for t, kd in s.data]
    pat = [f'{t - t4}{kd}' for t, kd in sorted(ev) if t4 <= t < t5]
    return sum(per) / len(per), pat
