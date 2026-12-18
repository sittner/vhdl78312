/* Copyright (C) 2026 Sascha Ittner */
/* SPDX-License-Identifier: GPL-3.0-or-later */
// The emulator's late-bound reads of the timer unit (Cpu::late_read, model/emu/cpu78k3.h) on their own: in cycle mode an
// instruction that read another value than the register has at the end of the read cycle runs a second time, from the
// state before it. make check-emu-lateread.
//
// sfr_read gives the first value, late_read the late one. Per instruction the result must be the one of the late value
// alone; a register, the carry or the SP left over from the first run gives another. (Not seen here: the restore of the PC,
// which execute() sets itself, and of the string's element count.)
#include "cpu78k3.h"
#include <cstdio>
#include <cstring>
#include <initializer_list>

using namespace upd78k3;

static int fails = 0, cases = 0;
static void check(int got, int want, const char *mode, const char *what) {
	cases++;
	if (got != want) { fails++; printf("  FAIL %s: %s: %XH, expected %XH\n", mode, what, got, want); }
}

struct Result { int a, x, cy, pc, sp, reads, late, de, hl, c, m1; };

// one instruction at 0100H that reads TM0L (FF88H): A = 20H, CY = 0 before it
static Result run(std::initializer_list<int> code, bool cycle, uint8_t first, uint8_t late, bool answers, uint16_t sp = 0xfe80,
                  int steps = 1) {
	Cpu c;
	Result r = {};
	c.ext_read = [](uint16_t) { return (uint8_t)0xff; };
	c.ext_peek = [](uint16_t) { return (uint8_t)0xff; };
	c.ext_write = [](uint16_t, uint8_t) {};
	c.sfr_read = [&](uint16_t a, uint8_t &v) { if (a != 0xff88) return false; v = first; return true; };
	c.late_read = [&](uint16_t a, int64_t, uint8_t &v) { if (a != 0xff88) return false; r.late++; v = late; return answers; };
	c.on_access = [&](uint16_t a, uint8_t, bool wr) { if (a == 0xff88 && !wr) r.reads++; };
	memset(c.irom, 0x00, sizeof c.irom);                      // NOP
	c.irom[0] = 0x00; c.irom[1] = 0x01;
	int i = 0x100;
	for (int b : code) c.irom[i++] = b;
	c.reset();
	c.sp = sp;
	c.cycle_mode = cycle;
	if (cycle) c.cycle_init();
	c.r8(1) = 0x20;                                           // A (RSS = 0)
	c.psw &= ~1;
	c.r8(2) = 2;                                              // C: two elements of a string
	c.set_r16(6, 0xfe20); c.set_r16(7, 0xff87);               // DE, HL (the second element reads TM0L)
	while (steps--) c.step();
	if (!c.fault.empty()) { printf("  FAIL CPU fault: %s\n", c.fault.c_str()); fails++; }
	r.a = c.r8(1); r.x = c.r8(0); r.c = c.r8(2); r.de = c.r16(6); r.hl = c.r16(7); r.m1 = c.iram[0x21]; r.cy = c.psw & 1; r.pc = c.pc; r.sp = c.sp;
	return r;
}

int main() {
	const std::initializer_list<int> addc = {0x01, 0x99, 0x88}, bt = {0x08, 0xbb, 0x88, 0x10},   // ADDC A,TM0L; BT TM0L.3,$0114H
	                                 pop = {0x34, 0x01}, movbk = {0x15, 0x20};                    // POP AX; MOVBK [DE+],[HL+]
	struct { const char *name; bool cycle, answers; } modes[] = {
		{"cycle mode, late value", true, true}, {"cycle mode, no late value", true, false}, {"fast mode", false, true}};
	for (auto &m : modes) {
		bool late = m.cycle && m.answers;
		// F0H sets the carry, 01H does not: 20H + 01H = 21H; 22H = the first run's carry, 12H = its A
		Result r = run(addc, m.cycle, 0xf0, 0x01, m.answers);
		check(r.a, late ? 0x21 : 0x10, m.name, "ADDC: A");
		check(r.cy, late ? 0 : 1, m.name, "ADDC: CY");
		check(r.pc, 0x103, m.name, "ADDC: PC");
		check(r.sp, 0xfe80, m.name, "ADDC: SP");
		check(r.reads, 1, m.name, "ADDC: reads reported to on_access");
		check(r.late, m.cycle ? 1 : 0, m.name, "ADDC: late_read calls");
		r = run(bt, m.cycle, 0x08, 0x00, m.answers);             // the first value branches, the late one does not
		check(r.pc, late ? 0x104 : 0x114, m.name, "BT, bit 1 then 0: PC");
		r = run(bt, m.cycle, 0x00, 0x08, m.answers);             // and the other way round
		check(r.pc, late ? 0x114 : 0x104, m.name, "BT, bit 0 then 1: PC");
		r = run(pop, m.cycle, 0x11, 0x22, m.answers, 0xff88);    // the stack pointer on TM0: stepped once, not twice
		check(r.x, late ? 0x22 : 0x11, m.name, "POP: X");
		check(r.sp, 0xff8a, m.name, "POP: SP");
		r = run(movbk, m.cycle, 0x11, 0x22, m.answers, 0xfe80, 2);   // the late value in a string's second element
		check(r.m1, late ? 0x22 : 0x11, m.name, "MOVBK: the second byte");
		check(r.de, 0xfe22, m.name, "MOVBK: DE");
		check(r.hl, 0xff89, m.name, "MOVBK: HL");
		check(r.c, 0, m.name, "MOVBK: C");
	}
	printf("lateread_test: %d cases, %d failed: %s\n", cases, fails, fails ? "FAIL" : "PASS");
	return fails ? 1 : 0;
}
