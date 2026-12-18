/* Copyright (C) 2026 Sascha Ittner */
/* SPDX-License-Identifier: GPL-3.0-or-later */
// The emulator's external interrupt inputs (model/emu/extint.h, Cpu::set_pin / run_pins; docs/upd78312/cpu.md 6.9, 3.6.4)
// on their own. make check-emu-extint.
//
//   extint_test rules        the CPU (fast mode and cycle mode) running NOPs from the internal ROM with pulses on its pins:
//                            for INTE0 every pulse width from 0.25 to 3 states at 8 phases: a request exactly when two
//                            samples in a row (one per state, at H) see the pulse, its flag raised for the state two behind
//                            the deciding sample; INTM's edge selection (INTE0 / INTE1 falling or both, INTE2 falling or
//                            rising, NMI falling or rising), a change of INTM makes no edge; NMI taken with IE = 0 through
//                            vector 0002H, 5 states behind its deciding sample, not nested in itself, its RETI clears its
//                            in-service bit
//   extint_test q54 FILE     the q54 captures' pulses on INTE2 (FILE from q54pulses.py: the pulse's edges at 1.4 V in
//                            states from the marker's ALE, made or not) through the remover, the emulator's sampling
//                            instants placed on the measured ones (m2.INTE_PHI = 0.875 states from the marker's ALE; the
//                            emulator samples at k + 0.5 of its own count): made / not made against the capture. The CPU
//                            machine's rule gives 204 of 205 (the one: its pulse falls 2 ns, one analog sample, before the
//                            second sampling edge; cpu.md 8 item 23); this check requires the same, and that capture
#include "cpu78k3.h"
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <initializer_list>
#include <vector>

using namespace upd78k3;

static int fails = 0;
static void check(bool ok, const char *what, double a = 0, double b = 0) {
	if (!ok) { fails++; if (fails <= 20) printf("  FAIL %s (%g, %g)\n", what, a, b); }
}

struct Rig {
	Cpu c;
	explicit Rig(bool cycle) {
		c.ext_read = [](uint16_t) { return (uint8_t)0xff; };
		c.ext_peek = [](uint16_t) { return (uint8_t)0xff; };
		c.ext_write = [](uint16_t, uint8_t) {};
		memset(c.irom, 0x00, sizeof c.irom);          // NOP
		auto vec = [&](int v, uint16_t t) { c.irom[v] = t & 0xff; c.irom[v + 1] = t >> 8; };
		// NOPs from 0100H (wrapped back at 1E00H), the routines behind them
		vec(0x00, 0x0100); vec(0x02, 0x1f00); vec(0x04, 0x1f10); vec(0x06, 0x1f10); vec(0x08, 0x1f10);
		c.irom[0x1f08] = 0x57;                                    // NMI: 8 NOPs, RETI
		c.irom[0x1f10] = 0x57;                                    // RETI
		c.reset();
		c.sp = 0xfe80;                                            // the stack in the internal RAM
		c.cycle_mode = cycle;
		if (cycle) c.cycle_init();
	}
	void run_to(double t) {
		while (c.now_state() < t) {
			c.step();
			if (!c.fault.empty()) { printf("CPU fault: %s (irq %llu nmi %llu)\n", c.fault.c_str(), (unsigned long long)c.irq_count, (unsigned long long)c.nmi_count); exit(2); }
			if (c.pc >= 0x1e00 && c.pc < 0x1f00) c.pc = 0x0100;
		}
	}
};

static const char *PIN[4] = {"INTE0", "INTE1", "INTE2", "NMI"};

// a low pulse (high pulse with high = true) on pin n at a, width w; returns the state the flag was raised for or -1
static int64_t pulse(Rig &r, int n, double a, double w, bool high) {
	int ic = 0xc8 + 2 * n;
	r.c.set_pin(n, high, a);
	r.c.set_pin(n, !high, a + w);
	r.run_to(a + w + 12);
	bool got = r.c.sfr[ic] & 0x80;
	int64_t t = got ? r.c.req_time(0xff00 | ic) : -1;
	r.c.sfr[ic] &= 0x7f;
	return t;
}

static void rules(bool cycle) {
	const char *mode = cycle ? "cycle" : "fast";
	int n0 = fails, cases = 0;
	{   // INTE0, falling edge: widths and phases
		Rig r(cycle);
		double t = 50;
		for (int wq = 1; wq <= 12; wq++) for (int ph = 0; ph < 8; ph++) {
			double a = t + ph / 8.0, w = wq / 4.0;
			// low samples: k + 0.5 in [a, a + w); the request needs two in a row; the flag from the deciding one's state + 2
			int64_t k1 = (int64_t)std::ceil(a - 0.5), last = (int64_t)std::ceil(a + w - 0.5) - 1;
			int64_t want = last - k1 + 1 >= 2 ? k1 + 1 + 2 : -1;
			int64_t got = pulse(r, 0, a, w, false);
			check(got == want, "INTE0 falling: flag state", a, w);
			if (got != want) printf("    %s: low pulse at %.3f, %.2f states: flag state %lld, expected %lld\n", mode, a, w, (long long)got, (long long)want);
			cases++;
			t = std::ceil(r.c.now_state()) + 3;
		}
	}
	{   // INTM's edge selection
		Rig r(cycle);
		double t = 50;
		auto edge = [&](int n, bool high, std::initializer_list<int> want_rel, const char *what) {   // the requests' states from k1
			double a = t + 8.25;
			int ic = 0xc8 + 2 * n;
			r.c.set_pin(n, !high, t);                             // the level before the pulse, settled, its flag cleared
			r.run_to(a - 1); r.c.sfr[ic] &= 0x7f;
			r.c.set_pin(n, high, a); r.c.set_pin(n, !high, a + 4);
			// every request, its flag cleared at each step as it is seen: the list of their states from k1
			std::vector<int> got;
			while (r.c.now_state() < a + 4 + 12) {
				r.c.step();
				if (r.c.sfr[ic] & 0x80) { got.push_back((int)(r.c.req_time(0xff00 | ic) - (int64_t)std::ceil(a - 0.5))); r.c.sfr[ic] &= 0x7f; }
			}
			std::vector<int> want;
			for (int k : want_rel) want.push_back(k);
			check(got == want, what, a, got.empty() ? -1 : got[0]);
			cases++;
			t = std::ceil(r.c.now_state()) + 3;
		};
		// a pulse of 4 states from a (from the opposite level, settled): first sample k1, its leading edge decides at k1 + 1
		// (flag k1 + 3), its trailing edge at k1 + 5 (flag k1 + 7)
		r.c.sfr[0x48] = 0x00;
		edge(0, false, {3}, "INTE0 falling: the leading (falling) edge of a low pulse");
		edge(0, true, {7}, "INTE0 falling: the trailing (falling) edge of a high pulse");
		edge(1, true, {7}, "INTE1 falling: the trailing edge of a high pulse");
		edge(1, false, {3}, "INTE1 falling: a low pulse");
		edge(2, false, {3}, "INTE2 falling: a low pulse");
		edge(2, true, {7}, "INTE2 falling: the trailing edge of a high pulse");
		r.c.sfr[0x48] = 0x14;                                     // ES0 = ES1 = 1: both edges
		edge(0, false, {3, 7}, "INTE0 both edges: a low pulse makes two requests");
		edge(1, true, {3, 7}, "INTE1 both edges: a high pulse makes two requests");
		r.c.sfr[0x48] = 0x40;                                     // ES2 = 1: rising
		edge(2, false, {7}, "INTE2 rising: a low pulse at its trailing edge");
		edge(2, true, {3}, "INTE2 rising: a high pulse at its leading edge");
		// a change of INTM selects, it makes no edge: INTE2 held low with ES2 = 0 (its fall requested), ES2 set: nothing
		r.c.sfr[0x48] = 0x00;
		double a = t + 0.25;
		r.c.set_pin(2, false, a); r.run_to(a + 8); r.c.sfr[0xcc] &= 0x7f;
		r.c.sfr[0x48] = 0x40; r.run_to(a + 20);
		check(!(r.c.sfr[0xcc] & 0x80), "INTM changed with the pin low: no request");
		r.c.set_pin(2, true, r.c.now_state() + 0.25); r.run_to(r.c.now_state() + 10);
		check(r.c.sfr[0xcc] & 0x80, "INTE2 rising: the rise behind the INTM change requests");
		cases += 2;
	}
	{   // NMI: IE = 0, a low pulse of 3 states (falling edge, ESNMI = 0)
		Rig r(cycle);
		r.run_to(50);
		double a = 60.25;
		r.c.set_pin(3, false, a); r.c.set_pin(3, true, a + 3);
		int64_t k1 = (int64_t)std::ceil(a - 0.5), want = k1 + 1 + 5;
		int64_t entered = -1;
		while (r.c.now_state() < a + 80) {
			int64_t s0 = (int64_t)r.c.now_state();
			uint64_t n = r.c.nmi_count;
			r.c.step();
			if (r.c.nmi_count != n && entered < 0) entered = s0;
		}
		check(r.c.nmi_count == 1, "NMI: one entry with IE = 0", (double)r.c.nmi_count);
		check(entered >= want && entered < want + 4, "NMI: entered at the first boundary from 5 states behind the deciding sample", (double)entered, (double)want);
		check(!r.c.nmi_in_service(), "NMI: its RETI cleared the in-service bit");
		check(r.c.sfr[0x4a] == 0, "NMI: no ISPR bit");
		// not nested: a second pulse while its routine runs is taken behind the RETI
		uint64_t n0n = r.c.nmi_count;
		r.c.set_pin(3, false, r.c.now_state() + 0.25); r.c.set_pin(3, true, r.c.now_state() + 3.25);
		bool nested = false;
		while (r.c.now_state() < a + 200) {
			bool in = r.c.nmi_in_service(); uint64_t n = r.c.nmi_count;
			r.c.step();
			if (in && r.c.nmi_count != n) nested = true;
			if (r.c.nmi_count == n0n + 1 && !nested && r.c.pc >= 0x1f00 && r.c.pc < 0x1f08) {
				// inside the routine of the second NMI: a third pulse now must wait for the RETI
				r.c.set_pin(3, false, r.c.now_state() + 0.25); r.c.set_pin(3, true, r.c.now_state() + 3.25);
				n0n = 1000;   // once
			}
		}
		check(!nested, "NMI: never entered while NMI is in service");
		check(r.c.nmi_count == 3, "NMI: the pulse during the routine taken behind its RETI", (double)r.c.nmi_count);
		cases += 6;
	}
	printf("rules (%s mode): %d cases, %d failed\n", mode, cases, fails - n0);
}

static void q54(const char *fn) {
	FILE *f = fopen(fn, "r");
	if (!f) { printf("q54: cannot open %s\n", fn); fails++; return; }
	char line[512];
	int n = 0, agree = 0;
	std::vector<std::string> wrong;
	const double PHI = 0.875;          // m2.INTE_PHI: the sampling instant, states from the marker's ALE
	while (fgets(line, sizeof line, f)) {
		if (line[0] == '#') continue;
		char name[256], ra[32], fa[32]; int made;
		if (sscanf(line, "%255s %31s %31s %d", name, ra, fa, &made) != 4) continue;
		bool req = false;
		if (strcmp(ra, "-")) {
			// the emulator's count: capture time + OFF puts capture k + PHI on emulator k' + H
			const double OFF = 10000 + ExtIntPin::H - PHI;
			ExtIntPin p;
			p.set(false, 0);                                    // held low from before the load
			p.run(atof(ra) + OFF - 20, [](int64_t, bool) {});
			p.set(true, atof(ra) + OFF);
			p.set(false, atof(fa) + OFF);
			p.run(atof(fa) + OFF + 10, [&](int64_t, bool rising) { if (rising) req = true; });   // INTM = 40H: ES2 = 1
		}
		n++;
		if (req == (bool)made) agree++; else wrong.push_back(name);
	}
	fclose(f);
	printf("q54: %d captures, the remover agrees with %d (made / not made)", n, agree);
	for (auto &w : wrong) printf("; differs: %s", w.c_str());
	printf("\n");
	bool ok = n == 205 && wrong.size() == 1 && wrong[0].find("nmi_1_14") != std::string::npos;
	check(ok, "q54: 204 of 205, the one the machine's rule gets wrong too (nmi_1_14)");
}

int main(int argc, char **argv) {
	if (argc >= 2 && !strcmp(argv[1], "rules")) { rules(false); rules(true); }
	else if (argc >= 3 && !strcmp(argv[1], "q54")) q54(argv[2]);
	else { fprintf(stderr, "usage: extint_test rules | q54 FILE\n"); return 2; }
	printf("extint_test %s: %s\n", argv[1], fails ? "FAIL" : "PASS");
	return fails ? 1 : 0;
}
