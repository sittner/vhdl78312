/* Copyright (C) 2026 Sascha Ittner */
/* SPDX-License-Identifier: GPL-3.0-or-later */
// The µPD78312's serial transmitter and its baud rate generator, for the system emulator: the chip's account of
// docs/upd78312/cpu.md 6.8 and hdl/upd78312/README.md 9.1 - 9.4 ([M] = the user's manual, PDF pages), event driven.
//
// Times are CPU states on the emulator's grid (an integer = the start of that state; a bus cycle that starts in state t
// has its ALE at t). A write to SCM / SCC / BRG / TxB acts in its cycle's state 1 (t + 1: the CPU machine's IntCtl.WR,
// the core's write instant ALE + 0.5 on this grid); the caller passes that instant.
//
//   clock      the selector (n = SCC.PRS: fCLK every state at n = 0, else the fall of the time base tap TBC(n-1)) and a
//              divider by two give the input clock [M p.153, p.155]; the transmission generator counts G = BRG input clocks
//              (G = 0 counts 256 [O]) and its divider alternates a "boundary" and a "middle" output: one bit = 2^(n+2) G
//              states [M p.154 - 156]. A BRG write reloads the generator and clears both dividers; the time base runs on;
//              the first output behind the write is a boundary [C: check-periph-parts A30 b, B8].
//   transfer   TxB -> shift register at a middle output when TxB is full, the transmitter enabled and the shift register
//              idle or in its last bit (back to back: the middle of the stop bit); the frame's first bit begins at the next
//              boundary [M p.158 - 159; C: A30].
//   STF        set STF_DELAY = 6 states behind that middle output [C: A30]; and in the state behind the enable's rise with
//              TxB empty (TXRDY set, or /CTS falling) [M p.158 (i)].
//   enable     asynchronous (SCM.MD0 = 1): TXRDY and /CTS low; I/O interface mode: TXE [M p.149 - 150]. /CTS is the pin in
//              control mode (PMC2.7 = 1) and inactive (high) in port mode [O: the manual, "the serial communication
//              interface cannot be implemented" in port mode, M p.149].
//   frame      asynchronous: start bit, CL = 7 / 8 data bits LSB first, the parity bit with PEN (EP = 1 even), SL = 1 / 2
//              stop bits: the 16 formats of SCM [M p.149, p.158]; I/O mode: eight bits MSB first, /SCK low in a bit's
//              first half [M p.161 - 162; C: A35].
//   pin        TxD (and /SCK) TXD_DELAY = 3 states behind the generator's output on this grid (the core's 3.5 behind
//              its S: README 9.3; the measured total, the start bit at the BRG write's ALE + 4.0 ... 4.2 + 2G k states
//              [C: A30 b], is the write instant + 3 + the outputs).
// The time base phase (n >= 1): TBC(k) falls at the states s with (s + tbc_phase) mod 2^(k+1) = 0 (a system emulator's
// fCLK / 128 divider phase is TBC6's).
// Not here: the receiver (the system emulator's, byte level), macro service, the I/O mode's reception.
#pragma once
#include <cstdint>
#include <functional>

class SerTx {
public:
	static constexpr int STF_DELAY = 6, TXD_DELAY = 3;
	int tbc_phase = 0;
	std::function<void(int64_t when)> stf;                    // STF's set (the state it is raised in)
	std::function<void(uint8_t byte)> sent;                   // a byte moved into the shift register (the bits it sends)
	std::function<void(int64_t t, int txd, int sck)> pin;     // TxD / /SCK at the pins from state t on
	uint64_t moves = 0;

	// /RESET at state t: SCM, SCC, BRG 00H, TxB empty, the dividers cleared, the generator's count 0 (256 input clocks)
	void reset(int64_t t) {
		scm = prs = brg = 0; cts = true; txb_f = tld = false; tpos = 0;
		A = t; idv = 0; rem = 256; tdv = 0; en_old = false; due = t;
	}
	// the generator's outputs up to the state t (included)
	void run(int64_t t) { if (t >= due) advance(t, true); }
	// a write of SCM (50), SCC (52), BRG (53) or TxB (57) acting in state w
	void write(int64_t w, int reg, uint8_t v) {
		advance(w, reg != 0x53);          // an output in the write's state: before the write (S order); BRG's write suppresses it
		due = w;                          // the next output: computed again by the next run()
		switch (reg) {
		case 0x50: scm = v; enable_edge(w); break;
		case 0x52: prs = v & 7; break;
		case 0x53: brg = v; A = w; idv = 0; rem = v ? v : 256; tdv = 0; break;
		case 0x57:
			txb = v; txb_f = true;
#ifdef SER_PLANT_AT_ONCE
			// planted fault (model/tools/emuserial.py; never a product option): the emulator's earlier rule, TxB into
			// the shift register at once when it is idle, STF at that instant, no wait for the generator's middle output
			if (en() && tpos == 0 && !tld) { tsr = txb; txb_f = false; tld = true; moves++; if (sent) sent(txb); if (stf) stf(w); }
#endif
			break;
		}
	}
	// the /CTS input as the unit sees it (the pin in control mode, else high), from state w on
	void set_cts(int64_t w, bool level) { advance(w, true); due = w; cts = level; enable_edge(w); }
	bool txb_full() const { return txb_f; }
	bool pending(int64_t t) const { return t >= due; }      // an output due by state t

private:
	uint8_t scm = 0, prs = 0, brg = 0, txb = 0, tsr = 0;
	bool cts = true, txb_f = false, tld = false, tpar = false, en_old = false;
	int tpos = 0;                         // the bit in hand: 0 idle, 1 the first bit
	// the generator at the state A: the input clock divider idv, the input clocks left to the next output rem (1 ... 256),
	// its divider tdv (0: the next output is a boundary)
	int64_t A = 0;
	int idv = 0, rem = 256, tdv = 0;
	int64_t due = 0;                      // the state of the next output (run() before it has nothing to do)

	bool async() const { return scm & 1; }
	bool en() const { return async() ? (scm & 0x80) && !cts : (scm & 0x80); }
	void enable_edge(int64_t w) {
		bool e = en();
		if (e && !en_old && !txb_f && stf) stf(w + 1);
		en_old = e;
	}
	int64_t q() const { return prs ? (int64_t)1 << prs : 1; }        // the selector's period
	int64_t next_sel(int64_t t) const {                              // the first selector pulse after state t
		const int64_t p = q();
		int64_t s = t + 1;
		if (p > 1) s += ((-(s + tbc_phase)) % p + p) % p;
		return s;
	}
	void advance(int64_t to, bool incl) {
		for (;;) {
			const int64_t p1 = next_sel(A), p = q();
			const int64_t T = p1 + p * ((idv ? 0 : 1) + 2 * (int64_t)(rem - 1));   // the input clock that is the next output
			if (T < to || (incl && T == to)) {
				A = T; idv = 0; rem = brg ? brg : 256;
				output(T, tdv == 0);
				tdv ^= 1;
				continue;
			}
			due = T;
			if (to > A) {                                            // part of the way: count the selector pulses in (A, to]
				const int64_t m = p1 > to ? 0 : (to - p1) / p + 1;
				const int64_t ics = idv ? (m + 1) / 2 : m / 2;
				rem -= (int)ics; idv ^= (int)(m & 1); A = to;
			}
			return;
		}
	}
	void output(int64_t T, bool boundary) {
		const int rpp = 9 + ((scm >> 3) & 1);                       // the parity bit's position (start = 1): 2 + 7 / 8
		const int rstop = rpp + ((scm >> 5) & 1);                   // the (first) stop bit's position
		const int tlast = async() ? rstop + ((scm >> 2) & 1) : 8;   // the last bit
		if (boundary) {
			const int np = tld ? 1 : (tpos == 0 || tpos == tlast) ? 0 : tpos + 1;
			tpos = np; tld = false;
			int txd = 1, sck = 1;
			if (async()) {
				if (np == 1) { txd = 0; tpar = !(scm & 0x10); }        // start bit; parity: EP = 1 even
				else if (np > 1 && np < rpp) { txd = tsr & 1; tsr = (uint8_t)(0x80 | tsr >> 1); tpar ^= txd; }
				else if (np == rpp && (scm & 0x20)) txd = tpar;       // the parity bit
			} else if (np) { txd = tsr >> 7 & 1; tsr = (uint8_t)(tsr << 1 | 1); sck = 0; }
			txd_now = txd;
			if (pin) pin(T + TXD_DELAY, txd, sck);
		} else {
			if (pin && !async()) pin(T + TXD_DELAY, txd_now, 1);           // /SCK rises at the middle (I/O mode)
			if (txb_f && en() && !tld && (tpos == 0 || tpos == tlast)) {
				tsr = txb; txb_f = false; tld = true; moves++;
				if (sent) sent(async() && !(scm & 8) ? (uint8_t)(txb & 0x7f) : txb);
				if (stf) stf(T + STF_DELAY);
			}
		}
	}
	int txd_now = 1;
};
