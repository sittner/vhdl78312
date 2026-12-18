# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Part 7: the serial interface (circuit rows: 3.2 c T3-free (corrected
in 13: the bit clock is reloaded by a write of BRG), 3.2 d R2, 3.13 c I-1 / I-2; the I/O reception is [M] only).

The clock (Figure 4-50, PDF 155; 3.2 b): a selector of fCLK (n = 0) and the time base counter's taps TBC0 ... TBC6
(n = 1 ... 7), a divider by two behind it: the baud rate generator's input clock, fCLK / 2^(n+1). Its edges: for
n = 0 every second state, at the half `h`; for n >= 1 every second fall of TBC(n-1), the divider's half `h`. **A write
of BRG clears the divider** (13.2: the residue of A30 b is one value in eleven calls, whose BRG writes fall at random
parity against a free divider: the monitor's wait loop is 45 states), so behind a BRG write h is fixed (the first edge
two states behind the write's acting state); before it, h is a record's unknown. The time base tap itself is never
cleared (n >= 1: only the divider).

Two 8-bit generators, both loaded from BRG (G): each counts input clock edges and gives an output every G of them
(2G states at n = 0), and a divider by two behind each gives the shift clock (one bit = 4G states).
- **The transmission generator runs free, and a write of BRG reloads it and clears its divider** (13.2: the TxD edges
  of r3/p10r (10 records, G = 30H) and r2/P24 (G = 20H) lie at the BRG write's ALE + 4.1 + 5 x 2G states; no other
  write of the window gives one residue in both). Its outputs alternate: the "boundary" output (a bit begins: TxD
  takes the next bit; in I/O mode /SCK falls) and the "middle" output (in I/O mode /SCK rises; **the transfer TxB ->
  shift register is made here**, 3.2 c T3). The first output behind the reload is a boundary one (r3/p10r: the
  reply's start bit five outputs behind the BRG write; r2/P24: the first bit five outputs behind it).
- **The transfer** is made at a middle output when TxB is full, the transmitter enabled (TXRDY = 1 and /CTS low: the
  board has /CTS at ground; in I/O mode TXE = 1) and the shift register free: idle, or in its last bit (back to back
  the next transfer falls in the middle of the stop bit: 13.2, p10t's second STF windows). TxB empties and STF is
  raised L_STF = 6 states behind that output; **STIC takes it on the interrupt controller's scan phase**: at the first
  state s >= that with s - w even, w the ALE of the last write to any interrupt control register (the shared scan
  counter, cleared by such a write and counting every 2 states: m2.IntCtl), so a read sees it 7 or 8 states behind the
  output (14.1: B4's 7 deciding calls, r6/b7a, b7b 16 each, r6/b9 16 with an SRIC write: 55 / 55). A frame is start, CL + 7 data bits LSB first,
  the parity bit if PEN, one or two stop bits (SL); TxD idles high. I/O mode: eight bits MSB first, no start / stop
  bits, /SCK low in the first half of each bit and high otherwise (I-1, I-2).
- TxD (and /SCK) change D_TX states behind the generator's output (the pipeline to the pin, fitted on
  r3/p10r/rxflags_p0_0 with r2/P24, the records whose BRG write pins the grid: their TxD edges at the write's ALE +
  4.1 + 5 x 2G); the ports' read of P2.4 / P2.6 takes the same signal (r2/P24, read in state F1 = 1).
- **The receiver** samples RxD at every input clock edge (13.2: the receiver's own asymmetry is the input clock: -1
  ... +1 states, r3/p10r). While idle and RXE = 1 **a low sample starts a frame** (a level, not an edge: P5's restart
  behind a bad stop bit, P26 r4's start inside a low run); the reception generator is loaded then. G input clocks
  later the start check: high -> idle again (the generator stopped); low -> data bit k G (2k + 3) input clocks
  behind the start, i.e. (4k + 6) G states at n = 0; the parity bit and the stop bit follow at the same pitch. **At
  the stop sample** (R2) the shift register goes to RXB, SRF is set, and SEF with it when the stop bit is low, the
  parity is wrong (odd = data and parity bit together, P7) or RXB is still full (overrun: the new byte kept, P6);
  raised L_RX + rx_j = 3 or 4 states behind the sample and taken on the scan's phase (r7/b10: seen 5 or 6 states
  behind it; rx_j a record unknown, W35). "Full" lasts until RXB is read (P6).
  The receiver is idle from the stop sample on: the next input clock can start a frame (P5). Only one stop bit is
  sampled whatever SL is (r7/b11: byte 2's start where SL = 1's second stop bit stands, no SEF, both bytes taken). **RXE = 0 drops a running frame at once** (no flag, RXB kept,
  P26 r1, r2) and holds the receiver idle.
- **The I/O mode's reception** is coded from the manual only [M: PDF 161 - 163] and marked so: no record checks it
  (/CTS is at ground on this board: 3.13 c).

States are the CPU's; an output or a sample "at t" acts at the start of state t, as the other parts' clock edges.
"""
import sim

D_TX = 3            # F3 / 13: the pin follows the generator's output this many states later (r3/p10r + r2/P24)
L_STF = 6           # F3: the transmitter raises STF 6 states behind the middle output; STIC takes it on the scan's
#                     2-state phase (sim.Flags.taken, 14.1: 55 deciding calls), so a read sees it from 7 or 8 states on
STF_TAKE = 'scan'   # 14.1: 'scan' = on the phase of the last write to any interrupt control register (the shared scan
#                     counter); the refuted alternatives: 'stic' (STIC's own write sets it: fails r6/b9), 0 / 1 (a fixed
#                     extra state: fails B4 and r6/b7a both ways)
DIV_CLEAR_N1 = True  # 14.1 (r6/b8b): a write of BRG clears the input clock's divider at n >= 1 too; the refuted
#                     alternative (the divider runs on at n >= 1, the code until the sixth part)
TAP_RESTART = False  # the refuted alternative (r6/b8c): the write restarts the time base tap's phase as well
L_RX = 3            # 14.7 (r7/b10, 48 calls): SRF / SEF raised 3 + rx_j states behind the stop sample, taken on the
#                     scan's phase (sim.Flags): a read sees them 5 or 6 states behind it; rx_j in {0, 1} is a record
#                     unknown (cause not found: not the scan's parity, not RxD's edge fraction; W35)
LEVEL_START = True  # the refuted alternative: only a falling edge (a high sample, then a low one) starts a frame
MID_TRANSFER = True  # the refuted alternative: back to back, the transfer at the end of the stop bit, not its middle
RXE_DROP = True     # the refuted alternative: RXE = 0 pauses the frame and RXE = 1 resumes it
R1 = False          # the refuted reading R1: RXB and SRF at the last character bit, SEF a bit later at the stop sample
OVR_KEEP_OLD = False  # the refuted alternative: an overrun keeps the old byte
START_CHECK = True  # the refuted alternative: no start check (a low sample commits the frame)
BRG_RELOAD = True   # the refuted alternative: the transmission generator is never reloaded by a write of BRG
DIV_CLEAR = True    # the refuted alternative: a write of BRG leaves the input clock's divider running
STOP2_SAMPLED = False  # the refuted alternative (r7/b11): with SL = 1 the second stop bit is sampled too (low -> SEF)

SCM, SCC, BRG, RXB, TXB = 0x50, 0x52, 0x53, 0x56, 0x57
SEIC, SRIC, STIC = 0xffda, 0xffdc, 0xffde


class Serial:
    def __init__(self, flags, tbc=None, h=0, scm=0xc9, scc=0, brg=0x30, gen=None, rxd=None, phi=0.5, rx_j=0):
        """gen: the transmission generator's state at the run's first state (count left to the next output, the
        divider: 0 = the next output is a middle one), a record's unknown when no BRG write is in the window.
        h: the input clock divider's phase at the run's first state (a record's unknown until a BRG write clears it):
        n = 0, the input clock's edges at the states t with (t - h) even; n >= 1, at the falls of TBC(n-1) with
        (t0 + t - 2^n h) mod 2^(n+1) = 0.
        rxd(t): the RxD pin's level at time t (states, float); the receiver samples it at t + phi in state t."""
        self.fl, self.tbc, self.h = flags, tbc, h
        self.rx_j = rx_j                # SRF's one-state jitter (r7/b10; W35)
        self.dv = None                  # the input clock's divider (a flip-flop toggled by each selected source tick;
        #                                 an input clock edge where it goes 1 -> 0); None until the first tick
        self.scm, self.scc, self.brg = scm, scc, brg
        g = brg or 256
        self.cnt, self.div = gen if gen is not None else (g, 0)
        self.txb_full = False
        self.txb = 0
        self.bits = []                  # bits still to be put out, the one on the pin first
        self.shifting = False
        self.out_tx, self.out_sck = 1, 1
        self.pin_q = []                 # (state, txd, sck): the pin changes, D_TX behind the output
        self.txd_v, self.sck_v = 1, 1
        self.txlog = []                 # (state, txd) changes at the pin
        self.scklog = []
        self.stf_log = []               # the states STIC took STF in
        self.tr_log = []                # the transfers' middle outputs
        # receiver
        self.rxd = rxd or (lambda t: 1)
        self.phi = phi
        self.rx = None                  # None idle, else dict(cnt, k, bits)
        self.rxb, self.full = 0, False
        self.rx_last = 1
        self.rxlog = []                 # (state of the stop sample, byte, sef)
        self.rgen = 0
        # I/O reception [M]
        self.io_cnt = 0

    # ---- the frame --------------------------------------------------------------------------------------------
    def owns(self, lo):
        return lo in (SCM, SCC, BRG, RXB, TXB)

    def when(self, lo, w, t0, n):
        return (t0 + (sim.WR if w == 'W' else sim.WR), False)

    def g(self):
        return self.brg or 256

    def io(self):
        return self.scm & 3 == 0

    def write(self, lo, v, t):
        if lo == SCM:
            old = self.scm
            self.scm = v
            if not v & 0x40 and RXE_DROP:
                self.rx = None                          # RXE = 0: the running frame is dropped (P26 r1, r2)
            if self.io() and v & 0x0c == 0x0c:
                self.io_cnt = 8                         # [M] TSK = 1 with RSCK = 1: eight shift clocks
            if not old & 0x80 and v & 0x80 and not self.txb_full:
                self.fl.raised(STIC, t)                 # [M: PDF 158 (i)]; P9 mode 0: STF at the first poll
        elif lo == SCC:
            self.scc = v & 7
        elif lo == BRG:
            self.brg = v
            if BRG_RELOAD:
                self.cnt, self.div = self.g(), 1         # the first output behind the reload begins a bit
            if DIV_CLEAR and (DIV_CLEAR_N1 or not self.scc & 7):
                self.dv = 0                             # the input clock's divider cleared (n = 0: A30 b; n >= 1: B8b)
            if TAP_RESTART and self.scc & 7:            # (refuted, B8c) the tap's phase restarted by the write
                self.tbc.t0 = (1 << (self.scc & 7)) - t
        elif lo == TXB:
            self.txb = v
            self.txb_full = True
        elif lo == RXB:
            pass                                        # read only

    def read(self, lo, t):
        if lo == RXB:
            self.full = False
            return self.rxb
        if lo == SCM:
            return self.scm
        if lo == SCC:
            return self.scc
        if lo == BRG:
            return self.brg
        return 0xff

    def edge(self, t):
        """the baud rate generator's input clock has an edge at the start of state t: the selected source ticks
        (fCLK every state at n = 0, TBC(n-1)'s fall at n >= 1: Figure 4-50) toggle the divider, an edge where it
        goes 1 -> 0. Its first state comes from h (the record's unknown) until a BRG write clears it"""
        n = self.scc & 7
        if n == 0:
            tick = True
        else:
            tick = self.tbc.fall(n - 1, t)
        if not tick:
            return False
        if self.dv is None:                             # the record's unknown phase h, as the edge formula gives it
            k = 1 << n
            e = (t - self.h) % 2 == 0 if n == 0 else (self.tbc.t0 + t - self.h * k) % (2 * k) == 0
            self.dv = 1 if e else 0
        self.dv ^= 1
        return self.dv == 0

    # ---- the transmitter -----------------------------------------------------------------------------------------
    def enabled(self):
        return bool(self.scm & 0x80)                    # TXRDY (asynchronous) / TXE (I/O); /CTS at ground

    def frame(self, v):
        if self.io():
            return [v >> (7 - i) & 1 for i in range(8)]
        cl = 8 if self.scm & 8 else 7
        d = [v >> i & 1 for i in range(cl)]
        f = [0] + d
        if self.scm & 0x20:
            ones = sum(d)
            f.append((ones + (0 if self.scm & 0x10 else 1)) & 1)    # EP = 1 even, 0 odd (P7)
        return f + [1] * (2 if self.scm & 4 else 1)

    def _output(self, t):
        mid = self.div == 0
        self.div ^= 1
        if mid:
            last = len(self.bits) <= 1
            if self.txb_full and self.enabled() and (not self.shifting or (last and MID_TRANSFER)):
                self.next_frame = self.frame(self.txb)
                self.txb_full = False
                self.tr_log.append(t)
                self.stf_log.append(self.fl.taken(STIC, t + L_STF, STF_TAKE))
            if self.io() and self.shifting:
                self.out_sck = 1
        else:
            if self.bits:
                self.bits.pop(0)
            if not self.bits:
                self.shifting = False
                nf = getattr(self, 'next_frame', None)
                if nf is None and not MID_TRANSFER and self.txb_full and self.enabled():
                    nf = self.frame(self.txb)            # the refuted alternative: transfer at the bit's end
                    self.txb_full = False
                    self.stf_log.append(self.fl.taken(STIC, t + L_STF, STF_TAKE))
                if nf is not None:
                    self.bits, self.next_frame, self.shifting = nf, None, True
            if self.bits:
                self.out_tx = self.bits[0]
                if self.io():
                    self.out_sck = 0
            else:
                self.out_tx = 1
                self.out_sck = 1
        self.pin_q.append((t + D_TX, self.out_tx, self.out_sck))

    def txd(self):
        return self.txd_v

    def sck(self):
        return self.sck_v if self.io() else 1           # "In asynchronous mode the SCK pin is fixed high" [M: PDF 147]

    # ---- the receiver ----------------------------------------------------------------------------------------------
    def _rx_bits(self):
        return (8 if self.scm & 8 else 7) + (1 if self.scm & 0x20 else 0)

    def _sample(self, t):
        x = self.rxd(t + self.phi)
        if not self.scm & 0x40 or self.io():
            self.rx_last = x
            return                                      # (with RXE_DROP False the frame waits here: paused)
        if self.rx is None:
            if not x and (LEVEL_START or self.rx_last):
                self.rx = dict(cnt=self.g(), k=-1, bits=[])
            self.rx_last = x
            return
        self.rx_last = x
        r = self.rx
        r['cnt'] -= 1
        if r['cnt']:
            return
        r['cnt'] = 2 * self.g()
        if r['k'] < 0:
            if x and START_CHECK:
                self.rx = None                          # not a start bit: the generator stopped
            else:
                r['k'] = 0
            return
        nb = self._rx_bits()
        if r['k'] < nb:
            r['bits'].append(x)
            r['k'] += 1
            if R1 and r['k'] == nb:                     # the refuted reading: RXB and SRF at the last bit
                d = r['bits']
                cl = 8 if self.scm & 8 else 7
                self.rxb, self.full = sum(b << i for i, b in enumerate(d[:cl])), True
                self.fl.raised(SRIC, t + L_RX)
                self.rxlog.append((t, self.rxb, False))
            return
        if R1:
            if not x:
                self.fl.raised(SEIC, t + L_RX)
                self.rxlog.append((t, None, True))
            self.rx = None
            return
        if STOP2_SAMPLED and self.scm & 4 and 's1' not in r:
            r['s1'] = x                                 # (refuted) the first stop sample kept, the second one awaited
            return
        if 's1' in r:
            x = x and r['s1']
        d = r['bits']
        cl = 8 if self.scm & 8 else 7
        v = sum(b << i for i, b in enumerate(d[:cl]))
        err = not x
        if self.scm & 0x20:
            err |= (sum(d[:cl]) + d[cl] + (0 if self.scm & 0x10 else 1)) & 1 == 1
        err |= self.full
        if not (OVR_KEEP_OLD and self.full):
            self.rxb = v
        self.full = True
        self.fl.raised(SRIC, t + L_RX + self.rx_j)
        if err:
            self.fl.raised(SEIC, t + L_RX + self.rx_j)
        self.rxlog.append((t, self.rxb, err))
        self.rx = None

    def tick(self, t):
        while self.pin_q and self.pin_q[0][0] <= t:
            _, a, b = self.pin_q.pop(0)
            if a != self.txd_v:
                self.txlog.append((t, a))
            if b != self.sck_v:
                self.scklog.append((t, b))
            self.txd_v, self.sck_v = a, b
        if not self.edge(t):
            return
        self.cnt -= 1
        if self.cnt <= 0:
            self.cnt = self.g()
            self._output(t)
        self._sample(t)
