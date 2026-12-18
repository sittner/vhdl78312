/* Copyright (C) 2026 Sascha Ittner */
/* SPDX-License-Identifier: GPL-3.0-or-later */
// The uPD78312's external interrupt inputs INTE0 - INTE2 and NMI: the digital noise remover and the edge detector
// ([M p.178 - 179] 4.7; docs/upd78312/cpu.md 6.9 and 3.6.4). Used by the CPU (cpu78k3.h), and alone by the unit test
// model/tools/extint/extint_test.cpp.
//
// The circuit, as the chip has it on INTE2 [C: q54, cpu.md 6.9] and as the core gives every input (cpu.md 7,
// hdl/upd78312/rtl/upd78312_extint.vhd for INTE0 - 2, upd78312_ic.vhd for NMI; open-questions.md 10):
//   - the pin is sampled once per state, at H (state k is [k, k + 1) on the CPU's state count; its sample is taken at
//     k + H, H = 0.5: a level that changes exactly at k + H is seen by that sample);
//   - a filtered level takes the sampled level when two samples in a row agree (the "deciding" sample is the second);
//   - an edge of the filtered level that INTM selects is a request: INTE0 / INTE1 the falling edge, or both edges with
//     ES0 / ES1 = 1; INTE2 the falling edge, or the rising edge with ES2 = 1; NMI the falling edge, or the rising edge
//     with ESNMI = 1 (INTM: ESNMI bit 0, ES0 bit 2, ES1 bit 4, ES2 bit 6 [M p.179, Figure 4-65]). A change of INTM selects
//     edges, it makes none (the edge detector looks at the filtered level, not at INTM);
//   - INTE0 - 2: the request flag (EXIF0 - 2) is set in the second state behind the deciding sample's state: from state
//     k + 2 for a deciding sample in state k (q54: EXIF2 0.625 ... 1.625 states behind the sample, m2.INTE_PIN; the
//     core's derivation, hdl/upd78312/README.md 12.3);
//   - NMI: the request is at the sequencer from state k + 5 for a deciding sample in state k: with the sample at H that
//     state begins 5.5 ... 6.5 states behind the pin's edge, inside the measured 5.45 ... 6.45 (m2.NMI_PIN = 6.45 states
//     from the edge to the first state the request is at the sequencer, "that state begins NMI_PIN - 1 ... NMI_PIN
//     states behind the edge" [C: q29, q47, q47b]). The pin's analog delay is not modelled (cpu.md 8 item 20).
// Initial state (reset): pins high, samples and filtered levels high (the test board pulls NMI and INTE2 up; its devices
// on INTE0 and INTE1 hold them high while nothing is pending: docs/upd78312/test-board.md).
#pragma once
#include <cstdint>
#include <cmath>
#include <algorithm>
#include <deque>

namespace upd78k3 {

struct ExtIntPin {
	static constexpr double H = 0.5;          // the sampling instant inside a state
	bool level = true;                        // the pin's level as last set (a port read)
	struct Ev { double t; bool v; };
	std::deque<Ev> ev;                        // level changes not yet sampled, in time order
	double last_t = -1e300;                   // the time of the last change (changes must not go back in time)
	// changes given with a time before the last one: taken at the last one's time. In a system emulator that couples
	// the CPU to a device by whole instructions, an instruction that runs past the device's next step applies its write
	// before that step is computed, so a pin's rise caused by the write (at its cycle) can come before the device's
	// next fall of the pin in the emulator's order while lying after it in time; the fall then follows the rise, as
	// the emulator's order of events has it
	uint64_t reordered = 0;
	bool z = true, f = true;                  // the last sample, the filtered level
	int64_t k = 0;                            // the next sample is state k's (at k + H); state 0 = the reset's end

	// the pin's level from time t on (states, fractional)
	void set(bool v, double t) {
		if (v == level) return;
		if (t < last_t) { t = last_t; reordered++; }
		last_t = t;
		ev.push_back({t, v});
		level = v;
	}
	// every sample with k + H <= now: calls edge(k_deciding, rising) for each change of the filtered level (the caller
	// selects by INTM and adds the delay). Between changes the pin is constant, so the samples are skipped in bulk.
	template <class F> void run(double now, F edge) {
		while (k + H <= now) {
			// the pin's level at sample k
			while (!ev.empty() && ev.front().t <= k + H) { cur_ = ev.front().v; ev.pop_front(); }
			bool s = cur_;
#ifdef EXTINT_PLANT_ONE_SAMPLE
			if (s != f) { f = s; edge(k, s); }   // the planted fault of check-emu-extint (a test build only): one sample decides
#else
			if (s == z && s != f) { f = s; edge(k, s); }
#endif
			z = s;
			// constant from here to the next change (or to now): once z == f nothing happens; skip to the sample before
			// the next change
			if (z == f) {
				double until = ev.empty() ? now : std::min(now, ev.front().t);
				int64_t last = (int64_t)std::floor(until - H);   // the last sample at or before `until`
				if (!ev.empty() && last + H >= ev.front().t) last--;   // that sample sees the change: do not skip it
				k = std::max(k + 1, last + 1);
			} else k++;
		}
	}
private:
	bool cur_ = true;                         // the level at the last sample taken
};

} // namespace upd78k3
