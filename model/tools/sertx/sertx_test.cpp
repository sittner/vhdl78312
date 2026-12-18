/* Copyright (C) 2026 Sascha Ittner */
/* SPDX-License-Identifier: GPL-3.0-or-later */
// make check-emu-serial (part): the emulator's transmitter (model/emu/sertx.h) in every frame format of SCM against the
// manual's frame [M p.149, p.158 - 159, p.161 - 162]: the 16 asynchronous formats (CL 7 / 8 data bits LSB first, PEN with EP
// even / odd, SL 1 / 2 stop bits) and the I/O interface mode (eight bits MSB first, /SCK low in a bit's first half, data
// taken at its rise). Each format sends three bytes back to back (TxB written 2 states behind each STF); the pins are
// decoded by a receiver written here from the manual's frame, not from sertx.h: start bit low, the bits in the middle of
// their cells, the parity, the stop bits high, and the next start bit right behind the last stop bit (back to back).
// Also: the first start bit after the BRG write at the write + 3 + 6G (the third output; README 9.3's table), the frame
// at G = 0 counting 256, and STF's 6 states behind the transfer's middle output.
#include <cstdio>
#include <vector>
#include "../../emu/sertx.h"

struct Ev { int64_t t; int txd, sck; };

static int fails = 0;
static void expect(bool ok, const char *what, int fmt) {
	if (!ok) { fails++; printf("FAIL format %02X: %s\n", fmt, what); }
}

// one run: SCM = scm, BRG = g, three bytes; returns the pin events and the STF sets
static void run(uint8_t scm, int g, const uint8_t *bytes, int nb, std::vector<Ev> &ev, std::vector<int64_t> &stf,
                int64_t &w_brg) {
	SerTx tx;
	tx.reset(0);
	std::vector<int64_t> due;
	tx.stf = [&](int64_t t) { due.push_back(t); stf.push_back(t); };
	int last_t = 1, last_s = 1;
	tx.pin = [&](int64_t t, int txd, int sck) { if (txd != last_t || sck != last_s) ev.push_back({t, txd, sck}); last_t = txd; last_s = sck; };
	tx.set_cts(5, false);
	tx.write(7, 0x52, 0);
	w_brg = 9;
	tx.write(w_brg, 0x53, (uint8_t)g);
	tx.write(11, 0x50, scm);                 // TXRDY / TXE with TxB empty: STF in the state behind
	int sent = 0;
	for (int64_t t = 12; t < 200000 && (sent < nb || tx.txb_full() || t < 200000); t++) {
		tx.run(t);
		bool fire = false;
		for (auto it = due.begin(); it != due.end();) { if (*it <= t) { fire = true; it = due.erase(it); } else ++it; }
		if (fire && sent < nb) tx.write(t + 2, 0x57, bytes[sent++]);
		if (sent == nb && !tx.txb_full() && t > 20000 + 4 * 256 * 16 * 12) break;
	}
	tx.run(400000);
}

int main() {
	const uint8_t bytes[3] = {0xA5, 0x3C, 0xF0};
	int formats = 0;
	for (int f = 0; f < 16; f++) {                       // bit 0 CL, 1 SL, 2 EP, 3 PEN
		const int cl = f & 1 ? 8 : 7, sl = f & 2 ? 2 : 1, ep = (f >> 2) & 1, pen = (f >> 3) & 1;
		const uint8_t scm = (uint8_t)(0x81 | (f & 1) << 3 | (f >> 1 & 1) << 2 | ep << 4 | pen << 5);
		const int g = 4, bit = 4 * g;
		std::vector<Ev> ev; std::vector<int64_t> stf; int64_t wb;
		run(scm, g, bytes, 3, ev, stf, wb);
		auto level = [&](int64_t t) { int v = 1; for (auto &e : ev) { if (e.t > t) break; v = e.txd; } return v; };
		std::vector<int64_t> starts;
		int64_t t = 0;
		const int nbits = 1 + cl + pen + sl;
		for (int k = 0; k < 3; k++) {
			int64_t s = -1;
			for (auto &e : ev) if (e.t > t && e.txd == 0) { s = e.t; break; }
			if (s < 0) { expect(false, "a start bit missing", scm); break; }
			starts.push_back(s);
			expect(level(s + bit / 2) == 0, "start bit", scm);
			int v = 0, ones = 0;
			for (int i = 0; i < cl; i++) { int b = level(s + bit / 2 + bit * (1 + i)); v |= b << i; ones += b; }
			expect(v == (bytes[k] & (cl == 8 ? 0xff : 0x7f)), "data bits", scm);
			if (pen) { int p = level(s + bit / 2 + bit * (1 + cl)); expect(((ones + p) & 1) == (ep ? 0 : 1), "parity bit", scm); }
			for (int i = 0; i < sl; i++) expect(level(s + bit / 2 + bit * (1 + cl + pen + i)) == 1, "stop bit", scm);
			t = s + bit * (nbits - 1) + bit / 2;
		}
		if (starts.size() == 3) {
			expect(starts[1] - starts[0] == nbits * bit && starts[2] - starts[1] == nbits * bit, "back to back (the frame's length)", scm);
			expect(starts[0] == wb + SerTx::TXD_DELAY + 6 * g, "first start bit at the BRG write + 3 + 6G", scm);
		}
		// STF: the set in the state behind the enable (TxB empty), then 6 states behind each transfer's middle output, which
		// lies half a bit before the frame's start bit (the boundary output = the start bit - 3)
		expect(stf.size() >= 4 && stf[0] == 12, "STF behind the enable", scm);
		for (size_t k = 0; k < starts.size() && k + 1 < stf.size(); k++)
			expect(stf[k + 1] == starts[k] - SerTx::TXD_DELAY - 2 * g + SerTx::STF_DELAY, "STF 6 states behind the middle output", scm);
		formats++;
	}
	{   // I/O interface mode: MSB first, /SCK low in the bit's first half, the data taken at /SCK's rise
		std::vector<Ev> ev; std::vector<int64_t> stf; int64_t wb;
		const int g = 4;
		run(0x80, g, bytes, 3, ev, stf, wb);
		std::vector<int> bits;
		int sck = 1, txd = 1;
		for (auto &e : ev) { if (sck == 0 && e.sck == 1) bits.push_back(txd); sck = e.sck; txd = e.txd; }
		bool ok = bits.size() == 24;
		for (int k = 0; ok && k < 3; k++) {
			int v = 0;
			for (int i = 0; i < 8; i++) v = v << 1 | bits[8 * k + i];
			ok = v == bytes[k];
		}
		expect(ok, "I/O mode: eight bits MSB first at /SCK's rise", 0x80);
		formats++;
	}
	{   // G = 0 counts 256: the first start bit at the write + 3 + 6 x 256
		std::vector<Ev> ev; std::vector<int64_t> stf; int64_t wb;
		run(0xC9, 0, bytes, 1, ev, stf, wb);
		int64_t s = -1;
		for (auto &e : ev) if (e.txd == 0) { s = e.t; break; }
		expect(s == wb + SerTx::TXD_DELAY + 6 * 256, "G = 0 counts 256", 0xC9);
	}
	printf("%s: %d formats (16 asynchronous, I/O mode) and G = 0%s\n", fails ? "FAIL" : "ok", formats,
	       fails ? "" : ": every frame as the manual's, back to back, STF 6 states behind the middle output");
	return fails ? 1 : 0;
}
