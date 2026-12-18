# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The peripheral parts wired into the CPU machine (`m2.PERIPH`).

The machine (`hdl/upd78312/machine/m2.py`) has its own timer unit, the count unit's CRF00 and the interrupt
controller (`IntCtl`, with the take on the scan phase since the sixth part: `IntCtl.TAKE`). This wiring adds the parts
the machine has none of and that need no board pin: the serial interface (`serial.py`), the A/D sequencer (`adc.py`)
and PWM (`pwm.py`). Not wired, each with its reason: the timer and the count unit (the machine's own; `check.py`'s
machine_rule shows the two agree), the ports and the real-time port (they read board pins a batch does not have), the
capture unit (it counts on the count unit's clock, the machine's), the watchdog (NMI arbitration is `IntCtl`'s).

How it runs, the same order as `sim.run` (the frame the parts were checked in):
- a machine write cycle (`Machine.wr`, called in the cycle's first state, its ALE) to an address a part owns is queued
  for the state the part's `when` names (a write: the cycle's second state);
- once per machine state, in front of the controller's step (`run`): the queued writes that act on a unit clock edge,
  every part's `tick`, then the other queued writes of that state;
- a machine read (`Machine.rd`, called in the state the cycle ends) takes the part's value with the acting state the
  part's `when` names (one state earlier or the same: no part changes a register between the two);
- a part's request goes to `IntCtl.raised` (which takes it on the scan phase); TxD and /SCK are in the serial part's
  logs (`Wire.ser.txlog`).
The parts start as the monitor leaves them (SCM = C9H, SCC = 00H, BRG = 30H; ADM = 00H; PWM stopped). The time base
counter's position is not known in a batch (TBC t0 = 0, said so); the chain's phase is the machine's (`M.phase`, the
convention of `m1.unit_cycle` that the parts' checks use too).
"""
import heapq
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import clocks  # noqa: E402
import serial as SER  # noqa: E402  (this directory's part)
import adc  # noqa: E402
import pwm  # noqa: E402


class FlagsM:
    """the parts' flag interface on the machine's interrupt controller"""

    def __init__(self, M):
        self.M = M
        self.reg = M.mem                                # (timer.py reads reg.get: not wired)
        self.later = []                                 # (state, register): a part's set that its own latency puts
        #                                                 into a later state (L_STF, L_RX): the part's pipeline,
        #                                                 delivered to the controller in that state (deliver())

    def raised(self, a, t):
        if t > self.M.t:
            self.later.append((t, a))
        else:
            sys.modules[type(self.M).__module__]._raise_at(self.M, a, t, self.M.t)

    def deliver(self, t):
        for x in sorted(x for x in self.later if x[0] <= t):
            self.later.remove(x)
            sys.modules[type(self.M).__module__]._raise_at(self.M, x[1], x[0], t)

    def taken(self, a, t, how='scan'):
        """the serial part's STF: the controller takes it (IntCtl.TAKE); returns the state the flag is in (the scan's
        phase in state t, counted on from this state's)"""
        ic = self.M.ic
        s = t + 1 if ic.TAKE and ic.phase() ^ ((t - self.M.t) & 1) == 0 else t
        self.raised(a, t)
        return s


class Wire:
    def __init__(self, M, rxd=None, adc_value=None):
        self.M = M
        self.fl = FlagsM(M)
        self.chain = clocks.Chain(M.phase, 0)
        self.tbc = clocks.TBC(0)
        self.ser = SER.Serial(self.fl, tbc=self.tbc, scm=0xc9, scc=0, brg=0x30, rxd=rxd)
        self.adc = adc.ADC(self.chain, self.fl, value=adc_value or (lambda ch, t: 0xa2))
        self.pwm = pwm.PWM(self.tbc)
        self.parts = [self.ser, self.adc, self.pwm]
        self.ev = []                                    # heap: (state, 0 pre / 1 after, seq, part, lo, value)
        self.n = 0
        self.t_done = None

    def part(self, x):
        if x >> 8 != 0xff:
            return None
        return next((p for p in self.parts if p.owns(x & 0xff)), None)

    def owns(self, x):
        return self.part(x) is not None

    def write(self, x, v, t0, n):
        p = self.part(x)
        ts, pre = p.when(x & 0xff, 'W', t0, n)
        heapq.heappush(self.ev, (ts, 0 if pre else 1, self.n, p, x & 0xff, v))
        self.n += 1

    def read(self, x, t0, n):
        p = self.part(x)
        ts, _ = p.when(x & 0xff, 'R', t0, n)
        v = p.read(x & 0xff, ts)
        return 0 if v is None else v & 0xff

    def tick(self, t):
        if self.t_done is not None and t <= self.t_done:
            return
        self.t_done = t
        while self.ev and self.ev[0][0] <= t and self.ev[0][1] == 0:
            _, _, _, p, lo, v = heapq.heappop(self.ev)
            p.write(lo, v, t)
        for p in self.parts:
            p.tick(t)
        while self.ev and self.ev[0][0] <= t:
            _, _, _, p, lo, v = heapq.heappop(self.ev)
            p.write(lo, v, t)
        self.fl.deliver(t)
