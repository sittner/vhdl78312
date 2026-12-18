/* Copyright (C) 2026 Sascha Ittner */
/* SPDX-License-Identifier: GPL-3.0-or-later */
// uPD78312 (78K/III) CPU core. See docs/upd78312/*.md for the spec this follows.
#pragma once
#include "decode.h"
#include "busq.h"
#include "extint.h"
#include <cstdint>
#include <functional>
#include <string>
#include <unordered_map>

namespace upd78k3 {

class Cpu {
public:
	// External bus (everything outside FE00-FFFF). peek must not have side effects.
	std::function<uint8_t(uint16_t)> ext_read, ext_peek;
	std::function<void(uint16_t, uint8_t)> ext_write;
	// SFR hooks: called for FF00-FFFF except PSW/SP. Return true if handled.
	std::function<bool(uint16_t, uint8_t &)> sfr_read;
	std::function<bool(uint16_t, uint8_t)> sfr_write;
	// Cycle mode: the value an SFR of the timer unit returns when its read cycle ends in state t_end (the functional
	// model reads at the start of the instruction; step() runs the instruction again when the value differs).
	std::function<bool(uint16_t, int64_t t_end, uint8_t &)> late_read;
	// Internal mask ROM (0000-1FFF) when EA is high.
	uint8_t irom[0x2000] = {};
	bool irom_enabled = true;
	bool variant_a = false;     // true: uPD78312A / 78310A (09 80-97 = MOVW rp,!addr16); false: plain uPD78312

	uint16_t pc = 0, sp = 0, psw = 0;
	uint8_t iram[0x100] = {};   // FE00-FEFF, register banks at FE80-FEFF
	uint8_t sfr[0x100] = {};    // FF00-FFFF backing store for plain SFRs
	uint64_t cycles = 0;        // instruction count
	uint64_t states = 0;        // fCLK states (manual 10.2 model, see step())
	uint64_t xtal = 0;          // crystal (fXX) cycles: states x 2/4/8 per STBC.CK
	int last_states = 0;        // states used by the last step()
	int last_xtal = 0;          // crystal cycles used by the last step()
	uint64_t untimed = 0;       // instructions without a timing-table row (fallback used)
	bool halted = false;
	std::string fault;          // set on illegal/unsupported instruction

	void reset();
	void step();                // one instruction (and interrupt check)
	// set the request flag of an interrupt control register (e.g. 0xFFDE = STIC); t = the state it is raised in
	// (cycle mode; -1: now)
	void request_irq(int ic_addr, int64_t t = -1);
	// The external interrupt inputs (extint.h: the noise remover and INTM's edge selection; cpu.md 6.9, 3.6.4):
	// 0 = INTE0 (P2.1), 1 = INTE1 (P2.2), 2 = INTE2 (P2.3), 3 = NMI (P2.0). set_pin: the pin's level from state t on, on
	// the count of now_state() (fractional; a time before the last change of the pin is taken at that change's time and
	// counted in pin_reordered). The pins are sampled at the start of every step up to its state; a request whose state
	// lies behind that is raised at the first step that starts at or after it. A device raises an external request only
	// through its pin, never with request_irq.
	void set_pin(int n, bool level, double t);
	bool pin(int n) const { return pins_[n].level; }
	double now_state() const { return cycle_mode ? (double)bq.t : (double)states; }
	uint64_t pin_reordered() const { uint64_t r = 0; for (auto &p : pins_) r += p.reordered; return r; }
	uint64_t nmi_count = 0;     // NMI entries
	int64_t req_time(int ic_addr) const { return req_t_[ic_addr & 0xff]; }   // the state the request flag was raised for
	bool nmi_in_service() const { return nmi_is_; }
	uint64_t irq_count = 0;
	uint64_t ms_count = 0;      // macro-service transfers
	uint64_t str_exits = 0;     // string instructions left for a request between two elements (cpu.md 3.2.2)
	bool string_between() const { return str_.on; }   // the next step continues a string (no new instruction)
	// the states of a string's way out: its branch word and the branch's second state (the machine's J, Jf; cycle
	// mode: behind them the entry, cycle_string_exit)
	static constexpr int STR_EXIT_STATES = 2;

	// memory (CPU view)
	uint8_t rd8(uint16_t a);
	uint8_t rd8_raw(uint16_t a);
	void wr8(uint16_t a, uint8_t v);
	uint16_t rd16(uint16_t a) { return rd8(a) | rd8(a + 1) << 8; }
	void wr16(uint16_t a, uint16_t v) { wr8(a, v & 0xff); wr8(a + 1, v >> 8); }
	uint8_t peek8(uint16_t a);

	// registers
	int rbs() const { return (psw >> 12) & 7; }
	bool rss() const { return psw & 0x20; }
	uint16_t bank_base() const { return 0x80 + (7 - rbs()) * 16; }   // offset into iram
	uint8_t &r8(int n) { return iram[bank_base() + n]; }
	uint16_t r16(int n) { return iram[bank_base() + 2 * n] | iram[bank_base() + 2 * n + 1] << 8; }
	void set_r16(int n, uint16_t v) { iram[bank_base() + 2 * n] = v & 0xff; iram[bank_base() + 2 * n + 1] = v >> 8; }

	// timing-table row of a decoded instruction (fills in.trow, t_sfr, t_alt); used by the HDL decoder check
	void classify_timing(Insn &in) { classify(in); }

	// Cycle mode (cpu78k3_cycle.cpp): the states of each step come from the state-by-state bus / queue model (busq.h)
	// with micro-programs fitted on the chip's bus traces instead of the manual's estimate; bq reports every
	// bus cycle through bq.on_cycle. Off: the manual's section 10.2 estimate (insn_states), as before.
	bool cycle_mode = false;
	BusQ bq;
	void cycle_init();                                  // after reset(), when cycle_mode is set
	std::unordered_map<std::string, uint64_t> unmeasured;   // cycle mode: classes run with timing that is not chip-measured
	uint64_t log_mismatch = 0;                          // cycle mode: instructions whose accesses did not fit their micro-program

	// data access hook (a system emulator's watch of the data accesses): every read and write the CPU makes that is not an instruction fetch, with the
	// address, the value and the direction; in_irq_entry: the access belongs to an interrupt entry (the pushes of PSW
	// and PC, the read of the vector) and not to the current instruction. Not called for the second run of an
	// instruction in cycle mode.
	std::function<void(uint16_t, uint8_t, bool)> on_access;
	bool in_irq_entry = false;
	bool has_current() const { return cur_ != nullptr; }
	// trace hook: called before each instruction
	std::function<void(const Insn &)> on_insn;
	const Insn &current() const { return *cur_; }

private:
	std::unordered_map<uint32_t, Insn> cache_;
	const Insn *cur_ = nullptr;
	bool irq_holdoff_ = false;   // one instruction after EI / RETI before the next interrupt
	int exec_n_ = 0;             // n for the timing formula (shift count, registers, string iterations)
	int taken_ = -1;             // conditional branch: 1 taken, 0 not (-1: from the PC; a taken branch to the next instruction is taken)
	int ext_acc_ = 0;            // external data accesses by the current instruction
	const Opnd *ea_op_ = nullptr; // operand whose address was computed in this instruction (post-inc/dec once)
	uint16_t ea_val_ = 0;
	void classify(Insn &in);
	int insn_states(const Insn &in, bool taken);
	const Insn &fetch_decode();
	void execute(const Insn &in);
	void check_irq();
	// String instructions run one element per step (cpu.md 3.2.2, "A string instruction is not suspended"): between two
	// elements the next step either leaves for a request the sequencer would take in that state (a branch to the
	// string's own address; the entry follows, the pushed PC is the string's address, the RETI starts it again with the
	// registers as left) or runs the next element. on: an element follows (cur_ is the string); n: elements done since
	// the instruction started (its loop count, for the timing); cond_end: the last element ended a compare string on
	// its condition.
	struct { bool on = false, cond_end = false; int n = 0; } str_;
	void string_element(const Insn &in);
	void cycle_string_element(const Insn &in);
	void cycle_string_exit(const Insn &in);
	bool str_cyc_cont_ = false;   // cycle_step_insn builds a string's later element
	ExtIntPin pins_[4];
	struct PinReq { int64_t t; int n; };
	std::vector<PinReq> pin_req_;   // requests of the inputs not yet raised (their state is behind the step's start)
	bool nmi_req_ = false, nmi_is_ = false;   // NMI's request at the sequencer (from state nmi_t_), NMI in service
	int64_t nmi_t_ = 0;
	void run_pins();
	int macro_service(int i);
	int ms_states_ = 0;         // states of a macro-service transfer before the current instruction
	void push16(uint16_t v) { sp -= 2; wr8(sp + 1, v >> 8); wr8(sp, v & 0xff); }   // high byte first, as the chip
	// cycle mode
	struct Acc { uint16_t addr; uint8_t data; bool wr; };
	std::vector<Acc> acc_;       // memory accesses of the current step, in order (rd8 / wr8)
	struct IrqInfo { int kind = 0; uint16_t vec = 0, target = 0, sp0 = 0, psw = 0, pc = 0; bool tpf = false; } irq_;   // kind: 1 vectored, 2 context switch, 3 macro service
	// Priority scan in cycle mode (captured 2026-11-17, sets q13b / q13c; spec 8.2). The scan restarts at state R when an
	// interrupt control or macro-service register is written (R = the end of the write cycle) and when a macro-service
	// transfer ends. It passes priority level L at R + 2 + 2 L, and again every 16 states.
	//   A request the scan has passed is served in place of the next instruction if the pass is not later than the
	//   state that instruction would start in (vectored: earlier than).
	//   The pass has to lie 4 states or more after the request, vectored and macro service alike [B: macro service,
	//   q13b / q13c; vectored: the strings' way out, q27 21, 22; four captures of a mask-ROM set not part of this repository] (the way from the timer's underflow into
	//   the flag the scan reads [H]; a level is not open after the counter has passed it, cpu.md 3.6.1). A request of
	//   the source whose transfer is running, raised before the transfer clears the request flag (first state of the
	//   channel update), is cleared with it: lost [B].
	int64_t scan_r_ = -(int64_t(1) << 60);
	static constexpr int SCAN_FIRST = 2, SCAN_STEP = 2, SCAN_ROUND = 16, REQ_AGE = 4;
	int ms_ic_ = -1; int64_t ms_clr_ = 0;                               // the source of the last transfer, the state its request flag was cleared in
	int64_t scan_time(int64_t v, bool ms, int64_t start) const;         // the state a request passed at v is taken, or -1
	int64_t irq_at_ = 0;                                                // the state the accepted request is served from
	int64_t req_t_[0x100] = {};
	bool ic_written_ = false;
	int64_t boundary() const;
	int64_t scan_offer(int ic, int lvl, bool ms, int64_t start) const;
	int pick_irq(int64_t start, int64_t &at, bool &ms) const;
	std::unordered_map<uint16_t, uint8_t> late_over_;   // second run of an instruction: values of late-bound reads
	bool redo_ = false;
	int bit_addr_ = -1; uint8_t bit_val_ = 0;   // byte read by getbit in this instruction (putbit does not read it again)
	void cycle_step_irq();
	void cycle_step_insn(const Insn &in, bool taken);
	void note(const char *what) { unmeasured[what]++; }
	uint16_t pop16() { uint16_t v = rd16(sp); sp += 2; return v; }
	// operand helpers
	int r8idx(const Opnd &o) const { return o.rssdep && rss() ? o.reg + 4 : o.reg; }
	int r16idx(const Opnd &o) const { return o.rssdep && rss() ? o.reg + 2 : o.reg; }
	uint16_t ea(const Opnd &o, bool word);
	uint16_t ea_calc(const Opnd &o, bool word);
	uint8_t get8(const Opnd &o);
	void put8(const Opnd &o, uint8_t v);
	uint16_t get16(const Opnd &o);
	void put16(const Opnd &o, uint16_t v);
	bool getbit(const Opnd &o);
	void putbit(const Opnd &o, bool v);
	void flag(int bit, bool v) { psw = v ? psw | (1 << bit) : psw & ~(1 << bit); }
	bool flag(int bit) const { return psw >> bit & 1; }
	uint8_t alu8(const std::string &mn, uint8_t a, uint8_t b);
	uint16_t alu16(const std::string &mn, uint16_t a, uint16_t b);
	[[noreturn]] void unsupported(const Insn &in, const std::string &why);
};

} // namespace upd78k3
