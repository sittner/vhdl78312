/* Copyright (C) 2026 Sascha Ittner */
/* SPDX-License-Identifier: GPL-3.0-or-later */
// uPD78312 CPU core: executes MAME-decoded instructions with the semantics from
// NEC's uPD78312A data sheet (the instruction set) and user's manual (registers, interrupts, serial interface).
#include "cpu78k3.h"
#include <cstring>
#include <stdexcept>

namespace upd78k3 {

namespace { struct Fault : std::runtime_error { using std::runtime_error::runtime_error; }; }

enum { F_CY = 0, F_SUB = 1, F_PV = 2, F_UF = 3, F_AC = 4, F_RSS = 5, F_Z = 6, F_S = 7, F_IE = 9 };

static bool parity_even(uint32_t v) { return !__builtin_parity(v & 0xff); }   // P=1 when number of 1s is even

void Cpu::reset() {
	psw = 0;
	pc = rd16(0x0000);
	memset(sfr, 0, sizeof sfr);
	// interrupt control registers reset to 47H (data sheet Table 1; user's manual Table 7-1)
	for (int a = 0xc0; a <= 0xe2; a += 2) sfr[a] = 0x47;
	sfr[0x40] = 0x30;   // MM
	sfr[0x44] = 0x20;   // STBC
	halted = false;
	str_.on = false;
	fault.clear();
}

uint8_t Cpu::peek8(uint16_t a) {
	if (a < 0x2000 && irom_enabled) return irom[a];
	if (a >= 0xfe00) {
		if (a < 0xff00) return iram[a - 0xfe00];
		return sfr[a - 0xff00];
	}
	return ext_peek(a);
}

uint8_t Cpu::rd8(uint16_t a) {
	uint8_t v = rd8_raw(a);
	if (cycle_mode) acc_.push_back({a, v, false});
	if (on_access && !redo_) on_access(a, v, false);
	return v;
}

uint8_t Cpu::rd8_raw(uint16_t a) {
	if (a < 0x2000 && irom_enabled) return irom[a];
	if (a < 0xfe00) { ext_acc_++; return ext_read(a); }
	if (a < 0xff00) return iram[a - 0xfe00];
	switch (a) {
	case 0xfffc: return sp & 0xff;
	case 0xfffd: return sp >> 8;
	case 0xfffe: return psw & 0xff;
	case 0xffff: return psw >> 8;
	}
	if (a >= 0xffb0 && a <= 0xffbf) return ext_read(a);   // external access area
	uint8_t v = sfr[a - 0xff00];
	if (redo_) { auto it = late_over_.find(a); if (it != late_over_.end()) return it->second; }
	if (sfr_read && sfr_read(a, v)) return v;
	return v;
}

void Cpu::wr8(uint16_t a, uint8_t v) {
	if (cycle_mode) acc_.push_back({a, v, true});
	if (on_access && !redo_) on_access(a, v, true);
	if (a < 0x2000 && irom_enabled) return;   // ROM
	if (a < 0xfe00) { ext_acc_++; ext_write(a, v); return; }
	if (a < 0xff00) { iram[a - 0xfe00] = v; return; }
	switch (a) {
	case 0xfffc: sp = (sp & 0xff00) | v; return;
	case 0xfffd: sp = (sp & 0x00ff) | v << 8; return;
	case 0xfffe: psw = (psw & 0xff00) | v; return;
	case 0xffff: psw = (psw & 0x00ff) | (v & 0x72) << 8; return;
	}
	if (a >= 0xffb0 && a <= 0xffbf) { ext_write(a, v); return; }
	if (a >= 0xffc0 && a <= 0xffe3) {            // interrupt control / macro-service registers: the priority scan restarts
		ic_written_ = true;
		if ((v & 0x80) && !(sfr[a - 0xff00] & 0x80)) req_t_[a & 0xff] = bq.t;
	}
	if (sfr_write && sfr_write(a, v)) return;
	sfr[a - 0xff00] = v;
}

const Insn &Cpu::fetch_decode() {
	uint8_t b[8];
	for (int i = 0; i < 8; i++) b[i] = peek8(pc + i);
	uint32_t key = pc;
	auto it = cache_.find(key);
	if (it != cache_.end() && !memcmp(it->second.bytes, b, it->second.len)) return it->second;
	Insn in = decode(pc, b);
	if (!variant_a && b[0] == 0x09 && (b[1] & 0xe8) == 0x80) {
		// plain uPD78312 (variant_a = false): 09 80-97 are not MOVW rp,!addr16 / !addr16,rp (uPD78312A only). Bits 1-0
		// select the 09 Fx byte MOV: 00 MOV A,!addr16, 01 MOV !addr16,A, 10 C <- C - 1 (flags unchanged), 11 nothing;
		// 10 / 11 with the timing of MOV A,!addr16 (chip: fw/itest step 4)
		uint8_t f = b[1] & 3, bb[8];
		memcpy(bb, b, 8);
		bb[1] = f == 1 ? 0xf1 : 0xf0;
		Insn m = decode(pc, bb);
		memcpy(m.bytes, b, 8);
		if (m.ok) classify(m);
		if (f == 2) { m.mn = "DECC"; m.op.clear(); m.text = "DECC (09 " + std::string(1, "0123456789ABCDEF"[b[1] >> 4]) + std::string(1, "0123456789ABCDEF"[b[1] & 15]) + " on the plain uPD78312)"; }
		if (f == 3) { m.mn = "NOP"; m.op.clear(); m.text = "NOP (4-byte, 09 8x / 9x on the plain uPD78312)"; }
		in = std::move(m);
	}
	if (in.ok && in.trow == -2) classify(in);
	return cache_[key] = std::move(in);
}

void Cpu::unsupported(const Insn &in, const std::string &why) {
	char buf[64];
	snprintf(buf, sizeof buf, "%04X: ", in.pc);
	throw Fault(buf + in.text + "  (" + why + ")");
}

// maskable sources in default-priority order: control register, vector, group's first register
// ms: the source has a macro service control register (xxMS at ic + 1)
static const struct { uint8_t ic, grp; uint16_t vec; bool ms; } k_irq[] = {
	{0xc0, 0xc0, 0x1a, true}, {0xc2, 0xc0, 0x1c, false}, {0xc4, 0xc0, 0x1e, true}, {0xc6, 0xc0, 0x20, false},
	{0xc8, 0xc8, 0x04, true}, {0xca, 0xc8, 0x06, true}, {0xcc, 0xc8, 0x08, true},
	{0xce, 0xce, 0x0e, true}, {0xd0, 0xce, 0x10, true}, {0xd2, 0xce, 0x12, true},
	{0xda, 0xda, 0x22, false}, {0xdc, 0xda, 0x24, true}, {0xde, 0xda, 0x26, true},
	{0xe0, 0xe0, 0x28, true}, {0xe2, 0xe0, 0x0c, false},
};

// ---------------- timing (manual 10.1 table, 10.2 estimation) ----------------

namespace {
struct TRow { const char *mn, *ops; int bmin, bmax, st, id, st_nt, id_nt, st_sfr, st_nt_sfr, st_alt, id_alt, st_n, id_n; };
const TRow k_timing[] = {
#include "timing_table.inc"
};
}

void Cpu::classify(Insn &in) {
	// candidate manual notations per operand
	std::vector<std::vector<std::string>> c;
	auto saddr = [](uint32_t a) { return a >= 0xfe20 && a <= 0xff1f; };
	auto sfr_a = [](uint32_t a) { return a >= 0xff00; };
	bool branch = in.mn == "BR" || in.mn == "CALL" || in.mn == "CALLF" || in.mn == "CALLT";
	for (auto &o : in.op) {
		std::vector<std::string> v;
		switch (o.kind) {
		case K::R8:
			if (o.rssdep && o.reg == 1) v = {"A", "r", "r1"};
			else if (o.rssdep && o.reg >= 2) v = {"r2", "r", "r1"};
			else v = o.reg < 8 ? std::vector<std::string>{"r", "r1"} : std::vector<std::string>{"r"};
			break;
		case K::R16:
			if (o.rssdep && o.reg == 0) v = {"AX", "rp", "rp1"};
			else if (o.reg >= 4) v = {"rp", "rp1", "rp2"};
			else v = {"rp", "rp1"};
			break;
		case K::IMM: v = {"#byte", "#word", "n"}; break;
		case K::SP: v = {"SP"}; break;
		case K::RB: v = {"RBn"}; break;
		case K::ALT: v = {"ALT"}; break;
		case K::LIST: v = o.val == 0x100 ? std::vector<std::string>{"PSW", "post"} : std::vector<std::string>{"post"}; break;
		case K::TARGET: v = o.abs ? std::vector<std::string>{"!addr16", "!addr11"} : std::vector<std::string>{"$addr16"}; break;
		case K::MEM:
			if (o.abs) v = {"!addr16"};
			else if (o.val == 0xfffe) v = {"PSWL"};
			else if (o.val == 0xffff) v = {"PSWH"};
			else if (o.val == 0xff44) v = {"STBC", "sfr"};
			else if (o.val == 0xff42) v = {"WDM", "sfr"};
			else {
				if (saddr(o.val)) { v.push_back("saddr"); v.push_back("saddrp"); }
				if (sfr_a(o.val)) { v.push_back("sfr"); v.push_back("sfrp"); }
				if (o.val >= 0xff00 && o.val <= 0xff1f) in.t_sfr = true;
			}
			break;
		case K::IND:
			if (o.im == IM::SADDR_PTR) { v = {in.mn == "CALLT" ? "[addr5]" : "[saddrp]"}; if (o.val >= 0xff00 && o.val <= 0xff1f) in.t_sfr = true; }
			else if (branch || in.mn == "ROR4" || in.mn == "ROL4") v = {"[rp1]"};
			else if (o.im == IM::POSTINC || o.im == IM::POSTDEC) {
				std::string r = o.reg == 6 ? "DE" : o.reg == 7 ? "HL" : "?";
				v = {"[" + r + (o.im == IM::POSTINC ? "+]" : "-]"), "mem"};
			} else v = {"mem"};
			if (o.im != IM::PLAIN && o.im != IM::POSTINC && o.im != IM::POSTDEC && o.im != IM::SADDR_PTR) in.t_alt = true;
			break;
		case K::BIT: {
			std::string p = o.inv ? "/" : "";
			if (o.sub == K::R8) v = {p + (o.rssdep && o.reg == 0 ? "X.bit" : "A.bit")};
			else if (o.val == 0xfffe) { v = {p + "PSWL.bit"}; if (o.bit == 0 && !o.inv) v.insert(v.begin(), "CY"); }
			else if (o.val == 0xffff) v = {p + "PSWH.bit"};
			else {
				if (saddr(o.val)) v.push_back(p + "saddr.bit");
				if (sfr_a(o.val)) v.push_back(p + "sfr.bit");
				if (o.val >= 0xff00 && o.val <= 0xff1f) in.t_sfr = true;
			}
			break;
		}
		default: break;
		}
		c.push_back(v);
	}
	// try all combinations, prefer an exact byte count
	int best = -1;
	std::vector<size_t> idx(c.size(), 0);
	for (;;) {
		std::string key;
		for (size_t i = 0; i < c.size(); i++) { if (c[i].empty()) { key = "\x01"; break; } key += (i ? "," : "") + c[i][idx[i]]; }
		for (int r = 0; r < (int)(sizeof k_timing / sizeof k_timing[0]); r++) {
			const TRow &t = k_timing[r];
			if (in.mn != t.mn || key != t.ops) continue;
			if (in.len < t.bmin || in.len > t.bmax) continue;
			if (best < 0 || (t.bmin == in.len && t.bmax == in.len)) best = r;
		}
		size_t i = 0;
		for (; i < c.size(); i++) { if (++idx[i] < c[i].size()) break; idx[i] = 0; }
		if (i == c.size()) break;
	}
	in.trow = best;
}

int Cpu::insn_states(const Insn &in, bool taken) {
	int st, id;
	bool ext = in.pc >= 0x2000 || !irom_enabled;
	bool iram = in.pc >= 0xfe00 && in.pc < 0xff00;
	if (in.trow < 0) {   // fallback: no table row
		untimed++;
		st = 2 + in.len; id = 0;
	} else {
		const TRow &t = k_timing[in.trow];
		bool cond = t.st_nt >= 0;
		bool tk = !cond || taken;
		st = tk ? t.st : t.st_nt;
		id = tk ? t.id : t.id_nt;
		if (in.t_sfr && t.st_sfr >= 0) st = tk ? t.st_sfr : (t.st_nt_sfr >= 0 ? t.st_nt_sfr : st);
		if (in.t_alt && t.st_alt >= 0) { st = t.st_alt; id = t.id_alt; }
		st += t.st_n * exec_n_;
		id += t.id_n * exec_n_;
	}
	int m = sfr[0x40] >> 4 & 3;
	int basic;
	if (iram) basic = st + 3 * in.len;
	else basic = st + (ext ? 4 + m : 1) * in.len - id;
	return basic < st ? st : basic;
}

void Cpu::request_irq(int ic_addr, int64_t t) {
	int ic = ic_addr & 0xff;
	if (t < 0) t = bq.t;
	// a request raised before the running transfer of its own source clears the flag is cleared with it (8.4)
	if (cycle_mode && ic == ms_ic_ && t < ms_clr_) return;
	if (!(sfr[ic] & 0x80)) req_t_[ic] = t;
	sfr[ic] |= 0x80; halted = false;
}

// A request the scan passed at state v is taken at the end of the instruction (now), or, when the scan passes it
// while the execution unit waits for the next opcode, in that state. Returns the state, or -1: not at this boundary.
// A request the scan has passed at state v is served in place of the next instruction when v is not later than the
// state that instruction would start in (the execution unit free and the opcode in the queue). Returns the state
// the service starts from (the later of v and the end of the instruction before), or -1: the next instruction runs.
// The external interrupt inputs (extint.h). INTM (FF48H): ESNMI bit 0, ES0 bit 2, ES1 bit 4, ES2 bit 6 [M p.179].
void Cpu::set_pin(int n, bool level, double t) { pins_[n].set(level, t); }

void Cpu::run_pins() {
	double now = now_state();
	for (int n = 0; n < 4; n++)
		pins_[n].run(now, [&](int64_t k, bool rising) {
			uint8_t intm = sfr[0x48];
			bool sel;
			if (n < 2) sel = !rising || (intm >> (2 + 2 * n) & 1);        // INTE0 / INTE1: falling, or both edges
			else if (n == 2) sel = rising == (bool)(intm >> 6 & 1);       // INTE2: falling, or rising (ES2)
			else sel = rising == (bool)(intm & 1);                         // NMI: falling, or rising (ESNMI)
			if (sel) pin_req_.push_back({k + (n < 3 ? 2 : 5), n});
		});
	for (size_t i = 0; i < pin_req_.size();) {
		if (pin_req_[i].t > (int64_t)now) { i++; continue; }
		if (pin_req_[i].n < 3) request_irq(0xffc8 + 2 * pin_req_[i].n, pin_req_[i].t);   // EXIF0 - EXIF2
		else if (!nmi_req_) { nmi_req_ = true; nmi_t_ = pin_req_[i].t; halted = false; }
		pin_req_.erase(pin_req_.begin() + i);
	}
}

// the state the next instruction would start in (the execution unit free and the opcode in the queue)
int64_t Cpu::boundary() const { return std::max<int64_t>(bq.t, bq.next_byte_time()); }

// start: the state the sequencer looks in (an instruction boundary, or a string's way out)
int64_t Cpu::scan_time(int64_t v, bool ms, int64_t start) const {
	if (v + (ms ? 0 : 1) > start) return -1;
	return std::max<int64_t>(v, bq.t);
}

// the scan's offer of source ic (level lvl): its first pass of the level that lies REQ_AGE states or more after the
// request was raised (vectored and macro service alike: one flag path, cpu.md 3.6.1, 3.6.3); taken by the sequencer
// that looks in state `start` (scan_time), else -1
int64_t Cpu::scan_offer(int ic, int lvl, bool ms, int64_t start) const {
	if (!cycle_mode) return 0;
	int64_t v = scan_r_ + SCAN_FIRST + SCAN_STEP * lvl, lo = req_t_[ic] + REQ_AGE;   // the first pass late enough after the request
	if (lo > v) v += (lo - v + SCAN_ROUND - 1) / SCAN_ROUND * SCAN_ROUND;
	return scan_time(v, ms, start);
}

void Cpu::step() {
	if (!fault.empty()) return;
	uint64_t irq0 = irq_count;
	ext_acc_ = 0;
	uint64_t t0 = bq.t;
	irq_.kind = 0;
	acc_.clear();
	irq_at_ = 0;
	in_irq_entry = true;
	run_pins();
	// A string between two elements (cpu.md 3.2.2): with a request the sequencer would take now, the way out (a branch
	// to the string's own address; the entry follows at the next step, the RETI starts the string again); else its
	// next element, without a fetch and without a look for a request at an instruction boundary.
	const bool cont = str_.on;
	if (cont) {
		int64_t at = 0;
		bool ms = false;
#ifdef EMU_PLANT_STRING_TO_COMPLETION
		// a planted fault (a test build only): the string runs to its end (the emulator's earlier rule)
		if (false) {
#else
		if (pick_irq(cycle_mode ? (int64_t)bq.t : 0, at, ms) != -1) {
#endif
			in_irq_entry = false;
			str_.on = false;
			pc = cur_->pc;
			if (cycle_mode) { cycle_string_exit(*cur_); last_states = (int)(bq.t - t0); }
			else last_states = STR_EXIT_STATES;
			int div = sfr[0x44] & 0x20 ? 8 : sfr[0x44] & 0x10 ? 4 : 2;
			states += last_states; last_xtal = last_states * div; xtal += last_xtal;
			str_exits++;
			return;
		}
		ms_states_ = 0;
	} else check_irq();
	in_irq_entry = false;
	if (cycle_mode && !cont) {
		int ms_kind = irq_.kind;
		cycle_step_irq();
		if (bq.stuck) { fault = "cycle model stuck in an interrupt entry"; return; }
		// the scan restarts at the transfer's end: its last 5 held states have just started (bq.t is 1 state into them)
		// the request flag is cleared in the first of the 4 states of the channel update
		if (ms_kind == 3) { scan_r_ = bq.t; ms_clr_ = bq.t - 3; }
	}
	int m = sfr[0x40] >> 4 & 3;   // MM.PW: external wait states
	// interrupt entry: 16 states with stack and vectors internal; a stack in external memory adds 8 + 4m
	last_states = (irq_count != irq0 ? 16 + (sp < 0xfe00 ? 8 + 4 * m : 0) : 0) + ms_states_;
	int div = sfr[0x44] & 0x20 ? 8 : sfr[0x44] & 0x10 ? 4 : 2;   // STBC.CK1/CK0: fCLK = fXX/8, /4?, /2
	if (halted) {
		if (cycle_mode) { bq.run({MStep{MStep::EXEC, 4}}, -1); last_states = (int)(bq.t - t0); }
		else last_states += 4;
		cycles++; states += last_states; last_xtal = last_states * div; xtal += last_xtal;
		return;
	}
	const Insn &in = cont ? *cur_ : fetch_decode();
	cur_ = &in;
	if (!cont && on_insn) on_insn(in);
	ext_acc_ = 0;
	exec_n_ = 0;
	taken_ = -1;
	ea_op_ = nullptr;
	acc_.clear();
	bit_addr_ = -1;
	ic_written_ = false;
	// cycle mode: the state before the instruction, for a second run with the values of late-bound reads
	// (filled and read only when late; the arrays are not cleared, this runs for every instruction)
	struct { uint16_t pc = 0, sp = 0, psw = 0; int str_n = 0; uint8_t iram[0x100], sfr[0x100]; } before;
	bool late = cycle_mode && late_read;
	if (late) {
		before.pc = pc; before.sp = sp; before.psw = psw; before.str_n = str_.n;
		memcpy(before.iram, iram, sizeof iram); memcpy(before.sfr, sfr, sizeof sfr);
		bq.tu_log.clear();
	}
	try {
		if (!in.ok) unsupported(in, in.err);
		if (cont) string_element(in);
		else execute(in);
	} catch (Fault &f) {
		fault = f.what();
	}
	bool taken = taken_ >= 0 ? taken_ : pc != (uint16_t)(in.pc + in.len);
	if (cycle_mode && fault.empty()) {
		if (cont) cycle_string_element(in);
		else cycle_step_insn(in, taken);
		if (ic_written_) scan_r_ = bq.t + 1;         // the end of the 3-state write cycle (the next instruction starts 1 state before it)
		last_states = (int)(bq.t - t0);
		if (late) {
			// timer-unit reads: the value at the end of the read cycle; when it is not what the functional model
			// read at the start, the instruction runs again with it (the timing does not depend on the value)
			late_over_.clear();
			bool differs = false;
			for (auto &c : bq.tu_log) {
				if (c.wr || c.addr < 0) continue;
				for (int k = 0; k < c.dbytes; k++) {
					uint16_t a = c.addr + k;
					uint8_t v;
					if (!late_read(a, c.end, v)) continue;
					late_over_[a] = v;
					for (auto &x : acc_) if (!x.wr && x.addr == a && x.data != v) differs = true;
				}
			}
			if (differs) {
				pc = before.pc; sp = before.sp; psw = before.psw; str_.n = before.str_n;
				memcpy(iram, before.iram, sizeof iram); memcpy(sfr, before.sfr, sizeof sfr);
				exec_n_ = 0; taken_ = -1; ea_op_ = nullptr; bit_addr_ = -1; acc_.clear();
				redo_ = true;
				try { if (cont) string_element(in); else execute(in); } catch (Fault &f) { fault = f.what(); }
				redo_ = false;
			}
		}
	} else if (cont) {
		// fast mode: a later element takes what it adds to the manual's estimate for the whole string
		int now = insn_states(in, taken);
		exec_n_ = str_.n - 1;
		last_states += now - insn_states(in, taken) + ext_acc_ * (2 + m);
	} else last_states += insn_states(in, taken) + ext_acc_ * (2 + m);
	states += last_states;
	last_xtal = last_states * div;
	xtal += last_xtal;
	if (!cont) cycles++;
}

// ---------------- operands ----------------

uint16_t Cpu::ea(const Opnd &o, bool word) {
	if (o.kind == K::MEM) return o.val;
	if (o.kind != K::IND) throw Fault("not a memory operand");
	// one address per operand and instruction: XCH A,[DE+] / ADD [DE+],A read and write the same byte and step DE once
	if (&o == ea_op_) return ea_val_;
	ea_op_ = &o;
	ea_val_ = ea_calc(o, word);
	return ea_val_;
}

uint16_t Cpu::ea_calc(const Opnd &o, bool word) {
	uint16_t base = o.base_sp ? sp : (o.reg == 0xff ? 0 : r16(r16idx(o)));
	int idx8 = o.idx_rssdep && rss() ? o.idx + 4 : o.idx;
	int idx16 = o.idx_rssdep && rss() ? o.idx + 2 : o.idx;
	switch (o.im) {
	case IM::PLAIN: return base;
	case IM::POSTINC: set_r16(r16idx(o), base + (word ? 2 : 1)); return base;
	case IM::POSTDEC: set_r16(r16idx(o), base - (word ? 2 : 1)); return base;
	case IM::DISP: return base + o.val;
	case IM::IDX8: return (o.reg == 0xff ? o.val : base) + r8(idx8);
	case IM::IDX16: return base + r16(idx16);
	case IM::SADDR_PTR:   // CALLT table: at 8040H with CCW.TPF = 1 (chip, fw/itest campaign)
		return rd16(o.val < 0x80 && cur_ && cur_->mn == "CALLT" && (sfr[0x4e] & 2) ? 0x8000 + o.val : o.val);
	}
	return 0;
}

uint8_t Cpu::get8(const Opnd &o) {
	switch (o.kind) {
	case K::R8: return r8(r8idx(o));
	case K::IMM: return o.val & 0xff;
	case K::MEM: case K::IND: return rd8(ea(o, false));
	default: throw Fault("bad 8-bit source");
	}
}
void Cpu::put8(const Opnd &o, uint8_t v) {
	switch (o.kind) {
	case K::R8: r8(r8idx(o)) = v; return;
	case K::MEM: case K::IND: wr8(ea(o, false), v); return;
	default: throw Fault("bad 8-bit destination");
	}
}
uint16_t Cpu::get16(const Opnd &o) {
	switch (o.kind) {
	case K::R16: return r16(r16idx(o));
	case K::IMM: return o.val & 0xffff;
	case K::SP: return sp;
	case K::MEM: return rd16(o.val & 0xfffe ? o.val & ~1u & 0xffff : o.val);
	case K::IND: return rd16(ea(o, true));
	default: throw Fault("bad 16-bit source");
	}
}
void Cpu::put16(const Opnd &o, uint16_t v) {
	switch (o.kind) {
	case K::R16: set_r16(r16idx(o), v); return;
	case K::SP: sp = v; return;
	case K::MEM: wr16(o.val & ~1u & 0xffff, v); return;
	case K::IND: wr16(ea(o, true), v); return;
	default: throw Fault("bad 16-bit destination");
	}
}
bool Cpu::getbit(const Opnd &o) {
	if (o.kind != K::BIT) throw Fault("not a bit operand");
	if (o.sub == K::R8) return r8(o.rssdep && rss() ? o.reg + 4 : o.reg) >> o.bit & 1;
	uint8_t v = rd8(o.val);
	bit_addr_ = o.val; bit_val_ = v;
	return v >> o.bit & 1;
}
void Cpu::putbit(const Opnd &o, bool b) {
	if (o.kind != K::BIT) throw Fault("not a bit operand");
	if (o.sub == K::R8) {
		uint8_t &r = r8(o.rssdep && rss() ? o.reg + 4 : o.reg);
		r = b ? r | (1 << o.bit) : r & ~(1 << o.bit);
	} else {
		uint8_t v = bit_addr_ == (int)o.val ? bit_val_ : rd8(o.val);   // one read per instruction (read-modify-write)
		wr8(o.val, b ? v | (1 << o.bit) : v & ~(1 << o.bit));
	}
}

// ---------------- ALU ----------------

uint8_t Cpu::alu8(const std::string &mn, uint8_t a, uint8_t b) {
	unsigned r;
	bool c = flag(F_CY);
	if (mn == "ADD" || mn == "ADDC") {
		unsigned ci = mn == "ADDC" ? c : 0;
		r = a + b + ci;
		flag(F_AC, ((a & 15) + (b & 15) + ci) > 15);
		flag(F_PV, (~(a ^ b) & (a ^ r) & 0x80) != 0);
		flag(F_CY, r > 0xff); flag(F_SUB, false);
	} else if (mn == "SUB" || mn == "SUBC" || mn == "CMP") {
		unsigned ci = mn == "SUBC" ? c : 0;
		r = a - b - ci;
		flag(F_AC, (int)(a & 15) - (int)(b & 15) - (int)ci < 0);
		flag(F_PV, ((a ^ b) & (a ^ r) & 0x80) != 0);
		flag(F_CY, r > 0xff); flag(F_SUB, true);
	} else {
		if (mn == "AND") r = a & b;
		else if (mn == "OR") r = a | b;
		else if (mn == "XOR") r = a ^ b;
		else throw Fault("alu8 " + mn);
		flag(F_PV, parity_even(r)); flag(F_SUB, false);
	}
	r &= 0xff;
	flag(F_Z, r == 0); flag(F_S, r & 0x80);
	return r;
}

uint16_t Cpu::alu16(const std::string &mn, uint16_t a, uint16_t b) {
	unsigned r;
	if (mn == "ADDW") {
		r = a + b;
		flag(F_AC, ((a & 15) + (b & 15)) > 15);   // AC on word ops: bit 3 carry (assumption)
		flag(F_PV, (~(a ^ b) & (a ^ r) & 0x8000) != 0);
		flag(F_CY, r > 0xffff); flag(F_SUB, false);
	} else {   // SUBW / CMPW
		r = a - b;
		flag(F_AC, (int)(a & 15) - (int)(b & 15) < 0);
		flag(F_PV, ((a ^ b) & (a ^ r) & 0x8000) != 0);
		flag(F_CY, r > 0xffff); flag(F_SUB, true);
	}
	r &= 0xffff;
	flag(F_Z, r == 0); flag(F_S, r & 0x8000);
	return r;
}

// ---------------- execute ----------------

static bool is_word_op(const std::string &mn) {
	return mn == "MOVW" || mn == "XCHW" || mn == "ADDW" || mn == "SUBW" || mn == "CMPW";
}

void Cpu::execute(const Insn &in) {
	const std::string &mn = in.mn;
	const auto &op = in.op;
	uint16_t next = in.pc + in.len;
	pc = next;
	auto target = [&](const Opnd &o) -> uint16_t {
		switch (o.kind) {
		case K::TARGET: return o.val;
		case K::R16: return r16(r16idx(o));
		case K::IND: return o.im == IM::SADDR_PTR ? ea(o, true) : rd16(ea(o, true));   // CALLT: the table word is the target
		default: throw Fault("bad branch target");
		}
	};
	auto need = [&](size_t n) { if (op.size() != n) unsupported(in, "operand count"); };

	if (mn == "NOP") return;
	if (mn == "DI") { flag(F_IE, false); return; }
	if (mn == "EI") { flag(F_IE, true); irq_holdoff_ = true; return; }
	if (mn == "MOV") {
		need(2);
		put8(op[0], get8(op[1]));
		return;
	}
	if (mn == "MOVW") {
		need(2);
		put16(op[0], get16(op[1]));
		return;
	}
	if (mn == "XCH") {
		need(2);
		uint8_t b = get8(op[1]), a = get8(op[0]);   // the source is read first (chip: saddr,saddr forms)
		put8(op[0], b); put8(op[1], a);
		return;
	}
	if (mn == "XCHW") {
		need(2);
		uint16_t b = get16(op[1]), a = get16(op[0]);
		put16(op[0], b); put16(op[1], a);
		return;
	}
	if (mn == "ADD" || mn == "ADDC" || mn == "SUB" || mn == "SUBC" || mn == "AND" || mn == "OR" || mn == "XOR") {
		need(2);
		uint8_t b = get8(op[1]), a = get8(op[0]);   // source first
		put8(op[0], alu8(mn, a, b));
		return;
	}
	if (mn == "CMP") { need(2); uint8_t b = get8(op[1]), a = get8(op[0]); alu8(mn, a, b); return; }
	if (mn == "ADDW" || mn == "SUBW") { need(2); uint16_t b = get16(op[1]), a = get16(op[0]); put16(op[0], alu16(mn, a, b)); return; }
	if (mn == "CMPW") { need(2); uint16_t b = get16(op[1]), a = get16(op[0]); alu16(mn, a, b); return; }
	if (mn == "INC" || mn == "DEC") {
		need(1);
		uint8_t a = get8(op[0]);
		uint8_t r = mn == "INC" ? a + 1 : a - 1;
		flag(F_S, r & 0x80); flag(F_Z, r == 0);
		flag(F_AC, mn == "INC" ? (a & 15) == 15 : (a & 15) == 0);
		flag(F_PV, mn == "INC" ? a == 0x7f : a == 0x80);
		flag(F_SUB, mn == "DEC");
		put8(op[0], r);
		return;
	}
	if (mn == "INCW" || mn == "DECW") {
		need(1);
		put16(op[0], get16(op[0]) + (mn == "INCW" ? 1 : -1));
		return;
	}
	if (mn == "MULU") {   // AX <- A * r1
		need(1);
		set_r16(rss() ? 2 : 0, r8(rss() ? 5 : 1) * get8(op[0]));
		return;
	}
	if (mn == "DIVUW") {  // AX <- AX / r1, r1 <- remainder
		need(1);
		uint16_t ax = r16(rss() ? 2 : 0);
		uint8_t d = get8(op[0]);
		// division by zero: result undocumented; quotient all ones, remainder = dividend low byte (assumption)
		set_r16(rss() ? 2 : 0, d ? ax / d : 0xffff);
		put8(op[0], d ? ax % d : ax & 0xff);
		return;
	}
	if (mn == "MULUW") {  // AX (high), rp1 (low) <- AX * rp1; rp1 is written first (chip: rp1 = AX keeps the high word)
		need(1);
		uint32_t p = (uint32_t)r16(rss() ? 2 : 0) * get16(op[0]);
		put16(op[0], p & 0xffff);
		set_r16(rss() ? 2 : 0, p >> 16);
		return;
	}
	if (mn == "DIVUX") {  // AXDE <- AXDE / rp1, rp1 <- remainder
		need(1);
		uint32_t n = (uint32_t)r16(rss() ? 2 : 0) << 16 | r16(6);
		uint16_t d = get16(op[0]);
		// division by zero: undocumented; quotient all ones, remainder = dividend low word (assumption).
		uint32_t q = d ? n / d : 0xffffffffu;
		set_r16(rss() ? 2 : 0, q >> 16); set_r16(6, q & 0xffff);
		put16(op[0], d ? n % d : n & 0xffff);   // remainder written last (rp1 may be DE)
		return;
	}
	if (mn == "ROR" || mn == "ROL" || mn == "RORC" || mn == "ROLC" || mn == "SHR" || mn == "SHL") {
		need(2);
		uint8_t v = get8(op[0]);
		int n = op[1].val;
		exec_n_ = n;
		if (n == 0) return;   // shift / rotate by 0: value and flags unchanged (chip, fw/itest)
		bool c = flag(F_CY);
		for (int i = 0; i < n; i++) {
			bool lo = v & 1, hi = v & 0x80;
			if (mn == "ROR") { v = v >> 1 | lo << 7; c = lo; }
			else if (mn == "ROL") { v = v << 1 | hi; c = hi; }
			else if (mn == "RORC") { v = v >> 1 | c << 7; c = lo; }
			else if (mn == "ROLC") { v = v << 1 | c; c = hi; }
			else if (mn == "SHR") { v >>= 1; c = lo; }
			else { v <<= 1; c = hi; }
		}
		flag(F_CY, c); flag(F_PV, parity_even(v)); flag(F_SUB, false);
		if (mn == "SHR" || mn == "SHL") { flag(F_S, v & 0x80); flag(F_Z, v == 0); flag(F_AC, false); }
		put8(op[0], v);
		return;
	}
	if (mn == "SHRW" || mn == "SHLW") {
		need(2);
		uint16_t v = get16(op[0]);
		int n = op[1].val;
		exec_n_ = n;
		if (n == 0) return;                                    // as SHR / SHL
		bool c = flag(F_CY);
		for (int i = 0; i < n; i++) {
			if (mn == "SHRW") { c = v & 1; v >>= 1; } else { c = v & 0x8000; v <<= 1; }
		}
		flag(F_CY, c); flag(F_PV, parity_even(v)); flag(F_SUB, false);
		flag(F_S, v & 0x8000); flag(F_Z, v == 0); flag(F_AC, false);
		put16(op[0], v);
		return;
	}
	if (mn == "ROR4" || mn == "ROL4") {
		need(1);
		uint16_t a = ea(op[0], false);
		uint8_t m = rd8(a), &acc = r8(rss() ? 5 : 1);
		if (mn == "ROR4") { uint8_t nm = (acc & 15) << 4 | m >> 4; acc = (acc & 0xf0) | (m & 15); wr8(a, nm); }
		else { uint8_t nm = (m & 15) << 4 | (acc & 15); acc = (acc & 0xf0) | m >> 4; wr8(a, nm); }
		return;
	}
	if (mn == "ADJ4") {
		uint8_t &a = r8(rss() ? 5 : 1);
		unsigned v = a, adj = 0;
		bool cy = flag(F_CY);
		if (flag(F_AC) || (v & 15) > 9) adj |= 0x06;
		if (cy || v > 0x99) { adj |= 0x60; cy = true; }
		if (flag(F_SUB)) { flag(F_AC, (v & 15) < (adj & 15)); v -= adj; }
		else { flag(F_AC, (v & 15) + (adj & 15) > 15); v += adj; }
		a = v & 0xff;
		flag(F_CY, cy); flag(F_Z, a == 0); flag(F_S, a & 0x80); flag(F_PV, parity_even(a));
		return;
	}
	// bit manipulation
	if (mn == "MOV1") {
		need(2);
		if (op[0].kind == K::BIT && op[0].val == 0xfffe && op[0].bit == F_CY && op[0].sub == K::MEM) flag(F_CY, getbit(op[1]) ^ op[1].inv);
		else putbit(op[0], flag(F_CY));
		return;
	}
	if (mn == "AND1" || mn == "OR1" || mn == "XOR1") {
		need(2);
		bool b = getbit(op[1]) ^ op[1].inv, c = flag(F_CY);
		flag(F_CY, mn == "AND1" ? c && b : mn == "OR1" ? c || b : c != b);
		return;
	}
	if (mn == "SET1" || mn == "CLR1" || mn == "NOT1") {
		need(1);
		bool b = getbit(op[0]);
		putbit(op[0], mn == "SET1" ? true : mn == "CLR1" ? false : !b);
		return;
	}
	// branches
	if (mn == "BR") { need(1); pc = target(op[0]); return; }
	if (mn == "CALL" || mn == "CALLF" || mn == "CALLT") {
		need(1);
		uint16_t t = target(op[0]);
		push16(next);
		pc = t;
		return;
	}
	if (mn == "RET") { pc = pop16(); return; }
	if (mn == "RETI") {
		pc = pop16();
		psw = pop16() & 0x72ff;
		bool eos = sfr[0x4e] & 1;
		sfr[0x4e] &= ~1;    // CCW.EOS <- 0
		// ISPR: clear highest-priority in-service bit unless EOS was set
		irq_holdoff_ = true;
		// a RETI while NMI is in service is NMI's: it clears NMI's in-service bit, not ISPR; EOS = 1 suppresses both (cpu.md
		// 3.6.4 [O]; no maskable request enters NMI's routine, so the RETI is its own)
		if (!eos && nmi_is_) nmi_is_ = false;
		else if (!eos) { uint8_t &ispr = sfr[0x4a]; for (int i = 0; i < 8; i++) if (ispr >> i & 1) { ispr &= ~(1 << i); break; } }
		return;
	}
	if (mn == "BRK") {
		push16(psw); push16(next);
		flag(F_IE, false);
		pc = rd16(0x003e);   // BRK: always 003EH, CCW.TPF does not move it (manual: PC <- (003EH); chip, fw/itest step 3)
		return;
	}
	if (mn == "PUSH" || mn == "PUSHU" || mn == "POP" || mn == "POPU") {
		// PUSH / POP: RP7 ... RP0 (and PSW alone for PUSH PSW / POP PSW), stack pointer SP.
		// PUSHU / POPU (stack pointer UP): list bit 5 is the PSW, in RP5's place in the order (chip, fw/itest). POPU writes the
		// registers into the bank of the start, the PSW slot also into RP5 there (raw word), and the final UP into the bank of
		// the PSW at the end.
		need(1);
		bool user = mn == "PUSHU" || mn == "POPU";
		uint32_t mask = op[0].val;
		exec_n_ = __builtin_popcount(mask);
		auto slot_bit = [&](int i) { return user && i == 5 ? (mask >> 8 & 1) : (mask >> i & 1); };
		int top = user ? 7 : 8;
		uint16_t psw0 = psw;
		uint16_t ptr = user ? r16(5) : sp;
		auto reg_set = [&](int i, uint16_t v) {   // bank of the start
			uint16_t cur = psw; psw = psw0; set_r16(i, v); psw = cur;
		};
		if (mn[0] == 'P' && mn[1] == 'U') {
			for (int i = top; i >= 0; i--) if (slot_bit(i)) {
				bool is_psw = (user && i == 5) || i == 8;
				ptr -= 2; { uint16_t w = is_psw ? psw : r16(i); wr8(ptr + 1, w >> 8); wr8(ptr, w & 0xff); }   // high byte first
				if (!user) sp = ptr;
			}
			if (user) set_r16(5, ptr);
		} else {
			for (int i = 0; i <= top; i++) if (slot_bit(i)) {
				bool is_psw = (user && i == 5) || i == 8;
				uint16_t v = rd16(ptr);
				ptr += 2;
				if (!user) sp = ptr;
				if (is_psw) { psw = v & 0x72ff; if (user) reg_set(5, v); }
				else reg_set(i, v);
			}
			if (user) set_r16(5, ptr);
		}
		return;
	}
	auto cond = [&](bool c) { need(1); taken_ = c; if (c) pc = op[0].val; };
	bool cy = flag(F_CY), z = flag(F_Z), s = flag(F_S), v = flag(F_PV);
	if (mn == "BC") return cond(cy);
	if (mn == "BNC") return cond(!cy);
	if (mn == "BZ") return cond(z);
	if (mn == "BNZ") return cond(!z);
	if (mn == "BV") return cond(v);
	if (mn == "BNV") return cond(!v);
	if (mn == "BN") return cond(s);
	if (mn == "BP") return cond(!s);
	if (mn == "BGT") return cond(!((v ^ s) || z));
	if (mn == "BGE") return cond(!(v ^ s));
	if (mn == "BLT") return cond(v ^ s);
	if (mn == "BLE") return cond((v ^ s) || z);
	if (mn == "BH") return cond(!(z || cy));
	if (mn == "BNH") return cond(z || cy);
	if (mn == "BT" || mn == "BF" || mn == "BTCLR" || mn == "BFSET") {
		need(2);
		bool b = getbit(op[0]);
		bool take = (mn == "BT" || mn == "BTCLR") ? b : !b;
		taken_ = take;
		if (take) {
			if (mn == "BTCLR") putbit(op[0], false);
			if (mn == "BFSET") putbit(op[0], true);
			pc = op[1].val;
		}
		return;
	}
	if (mn == "DBNZ") {
		need(2);
		uint8_t r = get8(op[0]) - 1;
		put8(op[0], r);
		taken_ = r != 0;
		if (r) pc = op[1].val;
		return;
	}
	// CPU control
	if (mn == "SEL") {
		psw = (psw & ~0x7000) | (op[0].val & 7) << 12;
		flag(F_RSS, op.size() > 1);   // SEL RBn,ALT -> RSS=1
		return;
	}
	if (mn == "SWRS") { flag(F_RSS, !flag(F_RSS)); return; }
	if (mn == "DECC") { r8(rss() ? 6 : 2)--; return; }   // plain uPD78312, 09 8x / 9x with bits 1-0 = 10
	if (mn == "BRKCS") {
		need(1);
		uint16_t old = psw;
		psw = (psw & ~0x7000) | (op[0].val & 7) << 12;
		uint16_t t = r16(2);   // R5:R4
		set_r16(2, next);
		set_r16(3, old);       // R7:R6 <- PSW
		flag(F_RSS, false); flag(F_IE, false);
		pc = t;
		return;
	}
	if (mn == "RETCS") {
		need(1);
		uint16_t ret = r16(2), npsw = r16(3);
		set_r16(2, op[0].val);
		psw = npsw & 0x72ff;
		sfr[0x4e] &= ~1;
		pc = ret;
		return;
	}
	// string instructions: the first element here, the others one per step (string_element)
	if (mn == "MOVM" || mn == "XCHM" || mn == "MOVBK" || mn == "XCHBK" || mn.rfind("CMPM", 0) == 0 || mn.rfind("CMPBK", 0) == 0) {
		need(2);
		str_.n = 0;
		string_element(in);
		return;
	}
	unsupported(in, "not implemented");
}

// One element of a string instruction (MOVM, MOVBK, XCHM, XCHBK, the CMPM and CMPBK strings). str_.on: another element
// follows; the next step decides between it and the way out for a request (cpu.md 3.2.2; step()).
void Cpu::string_element(const Insn &in) {
	const std::string &mn = in.mn;
	const auto &op = in.op;
	uint8_t &c = r8(rss() ? 6 : 2);
	bool block = op[1].kind == K::IND;
	bool cmp = mn.rfind("CMP", 0) == 0;
	ea_op_ = nullptr;                              // the string operands step every element
	uint16_t d = ea(op[0], false);
	uint16_t s = block ? ea(op[1], false) : 0;
	uint8_t &acc = r8(rss() ? 5 : 1);
	uint8_t sv = block ? rd8(s) : acc;
	if (mn == "MOVM" || mn == "MOVBK") wr8(d, sv);
	else if (mn == "XCHM") { uint8_t t = rd8(d); wr8(d, acc); acc = t; }
	else if (mn == "XCHBK") { uint8_t t = rd8(d); wr8(d, sv); wr8(s, t); }
	else alu8("CMP", rd8(d), sv);
	c--;
	str_.n++;
	exec_n_ = str_.n;
	bool ends = false;
	if (cmp) {
		std::string cc = mn.substr(block ? 5 : 4);
		ends = (cc == "E" && !flag(F_Z)) || (cc == "NE" && flag(F_Z)) || (cc == "C" && !flag(F_CY)) || (cc == "NC" && flag(F_CY));
	}
	str_.cond_end = ends;
	str_.on = c != 0 && !ends;
}

// Macro service channel n in internal RAM (manual 5.2): ch4 FEE0, ch5 FEE4, ch6 FEE8, ch7 FEEC, ch0 FEF0 ... ch3 FEFC;
// MSP (16-bit) at +0, MSC at +2, SFRP (low byte of the SFR address) at +3.
static uint16_t ms_channel(int ch) { return 0xfee0 + 4 * (ch ^ 4); }

// One macro-service transfer for source i (chip-checked modes: fw/itest step 5). Returns the states it takes from the
// program (bus traces): SFR read 3, data cycles, 5 states for the channel update.
int Cpu::macro_service(int i) {
	uint8_t &ic = sfr[k_irq[i].ic];
	uint8_t ms = sfr[k_irq[i].ic + 1];
	bool kept = ms & 0x80, word = ms & 0x20, to_mem = ms & 0x10;
	uint16_t ch = ms_channel(ms & 7) - 0xfe00;
	uint16_t msp = iram[ch] | iram[ch + 1] << 8;
	uint16_t sfra = 0xff00 | iram[ch + 3];
	int m = sfr[0x40] >> 4 & 3;
	bool ext = msp < 0xfe00;
	for (int k = 0; k < (word ? 2 : 1); k++) {
		if (to_mem) wr8(msp + k, rd8(sfra + k));
		else wr8(sfra + k, rd8(msp + k));
	}
	if (!kept) msp += word ? 2 : 1;
	iram[ch] = msp & 0xff; iram[ch + 1] = msp >> 8;
	uint8_t msc = iram[ch + 2] - 1;
	iram[ch + 2] = msc;
	if (msc == 0) ic &= ~0x20;          // end of count: ISM cleared, the request flag stays -> vectored / context switch
	else ic &= 0x7f;                    // request served
	// states (bus traces): SFR -> memory: SFR read 3, data write(s) (external 4 + m, internal RAM 2; 2 between the two
	// writes of a 16-bit transfer), channel update 5. Memory -> SFR: data read(s), 1, SFR write 3 (counter unit: on its
	// clock, not modelled), 5.
	int data = ext ? 4 + m : 2;
	if (to_mem) return 3 + data + (word ? 2 + data : 0) + 5;
	return data * (word ? 2 : 1) + 1 + 3 * (word ? 2 : 1) + 5;
}

// The request the sequencer takes when it looks in state `start` (cycle mode; fast mode: any eligible request): -1 none,
// -2 NMI, else the source's index in k_irq; at: the state its service starts from; ms_out: a macro-service transfer.
// NMI (cpu.md 3.6.4): not through the scan, taken with IE = 0 or 1, no ISPR bit, vector 0002H; never nested in itself
// (its in-service bit, cleared by its RETI). At the sequencer from state nmi_t_: taken when that state is not later than
// `start` [O, the emulator's rule]. The watchdog, the other nonmaskable source, is not modelled.
int Cpu::pick_irq(int64_t start, int64_t &at, bool &ms_out) const {
	if (nmi_req_ && !nmi_is_) {
		at = !cycle_mode ? 0 : nmi_t_ <= start ? std::max<int64_t>(nmi_t_, bq.t) : -1;
		if (at >= 0) return -2;
	}
	if (nmi_is_) return -1;                                   // no maskable request enters NMI's routine (3.6.1)
	if (!flag(F_IE)) return -1;
	uint8_t ispr = sfr[0x4a];
	int best = -1, best_lvl = 8;
	for (int i = 0; i < (int)(sizeof k_irq / sizeof k_irq[0]); i++) {
		uint8_t ic = sfr[k_irq[i].ic];
		if (!(ic & 0x80)) continue;                          // no request
		bool ms = (ic & 0x20) && k_irq[i].ms;                 // macro service: the mask does not block it
		if (!ms && (ic & 0x40)) continue;                    // masked
		int lvl = sfr[k_irq[i].grp] & 7;
		int64_t a = scan_offer(k_irq[i].ic, lvl, ms, start);
		if (a < 0) continue;                                 // the priority scan has not passed its level
		if (!ms && (ispr & ((2 << lvl) - 1))) continue;      // same or higher level in service (not for macro service)
		if (lvl < best_lvl) { best = i; best_lvl = lvl; ms_out = ms; at = a; }
	}
	return best;
}

void Cpu::check_irq() {
	ms_states_ = 0;
	if (irq_holdoff_) { irq_holdoff_ = false; return; }
	int64_t at = 0;
	bool best_ms = false;
	int best = pick_irq(boundary(), at, best_ms);
	if (best == -2) {                                         // NMI
		nmi_req_ = false; nmi_is_ = true; halted = false;
		irq_at_ = at;
		irq_.kind = 1; irq_.sp0 = sp; irq_.psw = psw; irq_.pc = pc;
		push16(psw); push16(pc);
		flag(F_IE, false);
		uint16_t vbase = sfr[0x4e] & 2 ? 0x8000 : 0;          // CCW.TPF
		irq_.tpf = vbase != 0; irq_.vec = vbase + 0x0002;
		pc = rd16(vbase + 0x0002);
		irq_.target = pc;
		irq_count++; nmi_count++;
		return;
	}
	if (best < 0) return;
	irq_at_ = at;
	int best_lvl = sfr[k_irq[best].grp] & 7;
	if (best_ms) {                                            // inserted before the next instruction; no PC / PSW save
		irq_.kind = 3;
		ms_states_ = macro_service(best);
		ms_ic_ = k_irq[best].ic & 0xff;
		ms_count++;
		if (!(sfr[k_irq[best].ic] & 0x80)) return;           // MSC not yet 0: HALT stays (manual 6.2)
		halted = false;
		return;
	}
	halted = false;
	flag(F_IE, false);
	sfr[k_irq[best].ic] &= 0x7f;
	sfr[0x4a] |= 1 << best_lvl;
	if (sfr[k_irq[best].ic] & 0x10) {                         // context switch (xxCSE): bank n = the group's level
		uint16_t old = psw | 0x0200;                          // the saved PSW has IE = 1 (it was set to take the request)
		psw = (psw & ~0x7000) | best_lvl << 12;
		uint16_t t = r16(2);
		set_r16(2, pc);
		set_r16(3, old);
		flag(F_RSS, false); flag(F_IE, false);
		pc = t;
		irq_count++;
		irq_.kind = 2; irq_.target = pc;
		return;
	}
	irq_.kind = 1; irq_.sp0 = sp; irq_.psw = psw | 0x0200; irq_.pc = pc;
	push16(psw | 0x0200); push16(pc);
	uint16_t vbase = sfr[0x4e] & 2 ? 0x8000 : 0;          // CCW.TPF
	irq_.tpf = vbase != 0; irq_.vec = vbase + k_irq[best].vec;
	pc = rd16(vbase + k_irq[best].vec);
	irq_.target = pc;
	irq_count++;
}

} // namespace upd78k3
