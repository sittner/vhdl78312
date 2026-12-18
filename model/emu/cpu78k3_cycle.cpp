/* Copyright (C) 2026 Sascha Ittner */
/* SPDX-License-Identifier: GPL-3.0-or-later */
// uPD78312 cycle mode: the micro-program of every executed instruction, interrupt entry and macro-service transfer for
// the state-by-state bus / queue model (busq.h). This is the C++ form of hdl/upd78312/seqmodel/rules2.py program(),
// with the real addresses and data of the accesses the functional model made (Cpu::acc_), so it runs any program.
// Specification: hdl/upd78312/seqmodel (derived from the chip's bus traces). Classes whose timing is not measured on the chip
// are counted in Cpu::unmeasured (note()).
#include "cpu78k3.h"
#include <cstring>
#include <cstdlib>

namespace upd78k3 {

namespace {

enum MT { EXT, RAM, CNT, TMR, PSWT, SFRT, ROMT, XSFR };

struct PB {                                    // micro-program under construction
	std::vector<MStep> s;
	void op(MStep::Op o, int n = 0) { MStep m; m.op = o; m.n = n; s.push_back(m); }
	void take(int n) { op(MStep::TAKE, n); }
	void peek(int n) { op(MStep::PEEK, n); }
	void stake(int n) { op(MStep::TAKE, n); s.back().serial = true; }   // waiting bytes one per state
	void speek(int n) { op(MStep::PEEK, n); s.back().serial = true; }
	void exec(int k) { op(MStep::EXEC, k); }
	void until(int k) { op(MStep::UNTIL, k); }       // not before k states after the opcode was taken
	void release() { op(MStep::RELEASE); }
	void stop() { op(MStep::STOP); }
	void branch(uint16_t target, int extra = 1) { MStep m; m.op = MStep::BRANCH; m.n = extra; m.addr = target; s.push_back(m); }
	MStep &bus(BK k, int len, bool gap = false, int addr = -1, int data = -1, bool wr = false, int dbytes = 1) {
		MStep m; m.op = MStep::BUS; m.kind = k; m.n = len; m.gap = gap; m.addr = addr; m.data = data; m.wr = wr; m.dbytes = dbytes;
		s.push_back(m);
		return s.back();
	}
	void held(int k) { bus(BK::X, k); }
};

// the mnemonics this file tells apart, as numbers: computed once per decoded instruction (Insn::cyc_mn), so the
// micro-program builder compares integers, not strings (for the cycle mode's run time)
#define CYC_MNEMONICS(X) X(ADD) X(ADDC) X(ADDW) X(AND) X(AND1) X(BC) X(BF) X(BFSET) X(BGE) X(BGT) X(BH) X(BLE) X(BLT) X(BN) X(BNC) X(BNH) X(BNV) X(BNZ) X(BP) X(BR) X(BRK) X(BRKCS) X(BT) X(BTCLR) X(BV) X(BZ) X(CALL) X(CALLF) X(CALLT) X(CLR1) X(CMP) X(CMPBK) X(CMPM) X(CMPW) X(DBNZ) X(DECW) X(DIVUW) X(DIVUX) X(INCW) X(MOV) X(MOV1) X(MOVBK) X(MOVM) X(MOVW) X(MULU) X(MULUW) X(NOT1) X(OR) X(OR1) X(RET) X(RETCS) X(RETI) X(ROL) X(ROLC) X(ROR) X(RORC) X(SEL) X(SET1) X(SHL) X(SHLW) X(SHR) X(SHRW) X(SUB) X(SUBC) X(SUBW) X(XCH) X(XCHBK) X(XCHM) X(XCHW) X(XOR) X(XOR1)
enum CycMn : int16_t { M_OTHER = 0,
#define CYC_ENUM(x) M_##x,
	CYC_MNEMONICS(CYC_ENUM)
#undef CYC_ENUM
};
// flags of the mnemonic (Insn::cyc_fl): the prefixes the string forms use (CMPBKE, CMPMNE, ... ; CMP*)
enum { F_CMPBK = 1, F_CMPM = 2, F_CMP = 4 };
int16_t cyc_mn_of(const std::string &mn) {
	static const char *const names[] = {
#define CYC_NAME(x) #x,
		CYC_MNEMONICS(CYC_NAME)
#undef CYC_NAME
	};
	for (size_t i = 0; i < sizeof names / sizeof names[0]; i++) if (mn == names[i]) return (int16_t)(i + 1);
	return M_OTHER;
}
uint8_t cyc_fl_of(const std::string &mn) {
	return (mn.rfind("CMPBK", 0) == 0 ? F_CMPBK : 0) | (mn.rfind("CMPM", 0) == 0 ? F_CMPM : 0) | (mn.rfind("CMP", 0) == 0 ? F_CMP : 0);
}
bool in(int m, std::initializer_list<int> l) {
	for (int x : l) if (m == x) return true;
	return false;
}

}   // namespace

void Cpu::cycle_init() {
	bq.reset(pc);
	bq.m = sfr[0x40] >> 4 & 3;
	bq.fetch_region = [this](uint16_t a) { return a < 0x2000 && irom_enabled ? 1 : a >= 0xfe00 && a < 0xff00 ? 2 : 0; };
	bq.peek = [this](uint16_t a) { return peek8(a); };
}

// memory type of a data address
static MT memtype(const Cpu &c, uint16_t a) {
	if (a >= 0xfffe) return PSWT;
	if ((a >= 0xff08 && a <= 0xff0f) || (a >= 0xff1c && a <= 0xff1f) || (a >= 0xff78 && a <= 0xff7b)) return CNT;   // counter unit: CR00-CR11, UDC0 / UDC1, UDCC0 / UDCC1 (bench: UDCC1 write 4 states)
	if (a >= 0xff80 && a <= 0xff8f) return TMR;                                     // timer unit: TMC0 / TMC1, TM0, MD0, TM1, MD1
	if (a >= 0xfe00 && a <= 0xfeff) return RAM;
	if (a >= 0xffb0 && a <= 0xffbf) return XSFR;
	if (a >= 0xff00) return SFRT;
	if (a < 0x2000 && c.irom_enabled) return ROMT;
	return EXT;
}

// Interrupt entry, context switch and macro service: sequences between two instructions (check_irq() ran before).
void Cpu::cycle_step_irq() {
	if (!irq_.kind) return;
	// one data cycle for an explicit access
	auto data = [&](PB &p, uint16_t a, int v, bool wr, int dbytes = 1) {
		switch (memtype(*this, a)) {
		case EXT: p.bus(wr ? BK::W : BK::R, 4, false, a, v, wr, dbytes); break;
		case XSFR: p.bus(wr ? BK::W : BK::R, 5, false, a, v, wr, dbytes); note("external SFR area"); break;
		case RAM: p.bus(BK::I, 2, false, a, v, wr, dbytes); break;
		case CNT: p.bus(wr ? BK::PW : BK::PR, 3, false, a, v, wr, dbytes); break;
		case TMR: p.bus(wr ? BK::TW : BK::TR, a == 0xff80 || a == 0xff82 ? 3 : 5, false, a, v, wr, dbytes); break;   // TMCn 3, MDn / TMn 5
		default: p.bus(BK::I, 3, false, a, v, wr, dbytes); break;
		}
		if (wr && a == 0xff40) p.s.back().set_m = v >> 4 & 3;     // MM: the new wait count applies after this cycle
	};
	if (irq_.kind == 3) {
		// macro service (8.4): SFR -> memory: SFR read, write(s) (2 held states between the two of a word); memory ->
		// SFR: read(s), 1 held, SFR write. The channel is not on the bus.
		// Head (measured 2026-11-17 with shifts of different lengths and NOP / ADD / MULU streams before the transfer): 1 state
		// after the request is found (or after the instruction before has ended), 1 state for which it needs the bus
		// (held, no ALE: asked for in the state a fetch ends, the next fetch goes first), 2 states.
		PB p;
		p.exec((int)(std::max<int64_t>(irq_at_, bq.t) - bq.t) + 1);
		p.held(1); p.exec(2);
		size_t n = acc_.size();                 // R, W [, R, W]
		bool word = n >= 4;
		if (n >= 2) {
			bool to_mem = acc_[0].addr >= 0xff00;
			if (to_mem) {
				data(p, acc_[0].addr, word ? acc_[0].data | acc_[2].data << 8 : acc_[0].data, false, word ? 2 : 1);
				data(p, acc_[1].addr, acc_[1].data, true);
				if (word) { p.held(2); data(p, acc_[3].addr, acc_[3].data, true); }
			} else {
				data(p, acc_[0].addr, acc_[0].data, false);
				if (word) { data(p, acc_[2].addr, acc_[2].data, false); note("macro service memory -> SFR, 16-bit"); }
				p.held(1);
				data(p, acc_[1].addr, word ? acc_[1].data | acc_[3].data << 8 : acc_[1].data, true, word ? 2 : 1);
			}
			if (memtype(*this, acc_[to_mem ? 1 : 0].addr) != EXT && memtype(*this, acc_[to_mem ? 1 : 0].addr) != RAM)
				note("macro service memory side not external / internal RAM");
		}
		// 4 states for the channel update (pointer, counter): the bus is free, a prefetch runs when the queue has room
		// (measured 2026-11-17; what looks like 5 held states is a full queue: the instruction behind the transfer has not
		// started, and the fetch after it comes 1 state after it takes its opcode)
		p.exec(4);
		bq.run(p.s, -1);
		acc_.clear();
		return;
	}
	if (irq_.kind == 2) {
		// context-switch interrupt: not measured; as BRKCS (PC / PSW into the bank registers, not on the bus)
		note("context-switch interrupt");
		PB p;
		p.stop(); p.exec(1); p.exec(10); p.branch(irq_.target);
		bq.run(p.s, -1);
		acc_.clear();
		return;
	}
	// vectored entry (8.1)
	uint16_t s0 = irq_.sp0;
	bool internal_vec = memtype(*this, irq_.vec) == ROMT;
	if (memtype(*this, s0 - 1) != EXT) note("stack not in external memory");
	if (internal_vec) {
		// vector from the internal ROM (one 16-bit word, 3 states), PSW pushed high byte first, 2 states, the target
		// fetch, return address pushed after it
		PB p;
		if (irq_at_ > (int64_t)bq.t) p.exec((int)(irq_at_ - bq.t));
		p.stop(); p.held(1);
		p.bus(BK::I, 3, false, irq_.vec, irq_.target, false, 2);
		data(p, s0 - 1, irq_.psw >> 8, true); data(p, s0 - 2, irq_.psw & 0xff, true);
		p.exec(2); p.branch(irq_.target);
		data(p, s0 - 3, irq_.pc >> 8, true); data(p, s0 - 4, irq_.pc & 0xff, true);
		bq.run(p.s, -1);
	} else {
		// vector through the queue (TPF = 1: 8000H + n), like CALLT's table: a branch to the entry, low byte, PSW push,
		// high byte, 1 state, branch to the target, PC push
		if (!irq_.tpf) note("interrupt vector in external memory with TPF = 0");
		PB p;
		p.stop(); p.exec(1); p.branch(irq_.vec);
		bq.run(p.s, -1);
		PB q;
		q.take(1);
		data(q, s0 - 1, irq_.psw >> 8, true); data(q, s0 - 2, irq_.psw & 0xff, true);
		q.take(1); q.exec(1); q.branch(irq_.target);
		data(q, s0 - 3, irq_.pc >> 8, true); data(q, s0 - 4, irq_.pc & 0xff, true);
		bq.run(q.s, irq_.vec);
	}
	acc_.clear();
}

// The micro-program of the instruction just executed (pc is already the next instruction's address).
void Cpu::cycle_step_insn(const Insn &ins, bool taken_in) {
	if (ins.cyc_mn < 0) { ins.cyc_mn = cyc_mn_of(ins.mn); ins.cyc_fl = cyc_fl_of(ins.mn); }
	const int m = ins.cyc_mn, mfl = ins.cyc_fl;
	bool taken = taken_in || m == M_BR;          // BR to the next instruction is a taken branch too
	const uint8_t *b = ins.bytes;
	const int n = ins.len;
	const auto &ops = ins.op;
	static thread_local PB p;                    // one buffer for every instruction: no heap allocation per step
	p.s.clear();
	size_t li = 0;                              // next entry of the access log
	bool bad = false;
	bool psw_sfr = b[0] == 0x01 || b[0] == 0x08;   // PSW through the sfr address: 2-state cycles


	// A data cycle for the next logged access. word: an internal cycle moves both bytes at once (two log entries).
	// want_wr: the direction the micro-program expects. Returns the memory type.
	auto data = [&](bool want_wr, bool gap = false, bool word = false, int ext_len = 4) -> MT {
		if (li >= acc_.size() || acc_[li].wr != want_wr) { bad = true; p.bus(want_wr ? BK::W : BK::R, ext_len, gap, -1, -1, want_wr); return EXT; }
		Acc a = acc_[li++];
		MT mt = memtype(*this, a.addr);
		int v = a.data, nb = 1;
		bool pair = word && li < acc_.size() && acc_[li].wr == want_wr && acc_[li].addr == (uint16_t)(a.addr + 1);
		if (pair && mt != EXT && mt != XSFR) { v |= acc_[li++].data << 8; nb = 2; pair = false; }
		switch (mt) {
		case EXT: p.bus(want_wr ? BK::W : BK::R, ext_len, gap, a.addr, v, want_wr); break;
		case XSFR: p.bus(want_wr ? BK::W : BK::R, ext_len + 1, gap, a.addr, v, want_wr); note("external SFR area"); break;
		case RAM: p.bus(BK::I, 2, gap, a.addr, v, want_wr, nb); break;
		case CNT: p.bus(want_wr ? BK::PW : BK::PR, 3, gap, a.addr, v, want_wr, nb); break;
		case PSWT: p.bus(BK::I, psw_sfr ? 2 : 1, gap, a.addr, v, want_wr, nb); break;
		case TMR:                                // 5 states or more, ends on the 6-state timer clock (chip traces: TM0 reads,
			p.bus(want_wr ? BK::TW : BK::TR, a.addr == 0xff80 || a.addr == 0xff82 ? 3 : 5, gap, a.addr, v, want_wr, nb);   // MD0 writes); TMCn: 3 or more (bench)
			break;
		case SFRT:
			p.bus(BK::I, 3, gap, a.addr, v, want_wr, nb);
			note("SFR access in an instruction (3 states assumed)");
			break;
		case ROMT:                               // 2 states (chip: the harness stores through HL = 0000H)
			p.bus(BK::I, 2, gap, a.addr, v, want_wr, nb);
			if (!want_wr) note("data read from the internal ROM");
			break;
		}
		if (want_wr && a.addr == 0xff40) p.s.back().set_m = a.data >> 4 & 3;   // MM: the new wait count applies after this cycle
		if (pair) {                              // a word in external memory: a second cycle
			Acc a2 = acc_[li++];
			p.bus(want_wr ? BK::W : BK::R, mt == XSFR ? ext_len + 1 : ext_len, false, a2.addr, a2.data, want_wr);
			note("16-bit access to external memory");
		}
		return mt;
	};
	auto rd = [&](bool gap = false, bool word = false) { return data(false, gap, word); };
	auto wr = [&](bool gap = false, bool word = false) { return data(true, gap, word); };
	// Code in internal RAM (captured 2026-11-17, sets q6 / q6b / q6c; spec 3.5): the bus unit fetches on request only, so
	// the classes show their own times. `ask`: the request for the rest of the instruction comes one state after the
	// opcode (register,#immediate and bit forms; the others ask with the opcode). `ntake`: the bytes the program
	// takes (the rest is kept in the queue for the data cycle).
	const bool ram = ins.pc >= 0xfe00 && ins.pc < 0xff00;
	// Code that is not behind 4-state external fetches (internal RAM, mask ROM) runs at the execution unit's speed:
	// the register forms show their execution times there (bench captures of the same instructions in internal RAM and
	// in the mask ROM; the latter ran the measured chip's ROM code, their records are not part of this repository)
	const bool fast = ram || (ins.pc < 0x2000 && irom_enabled);
	int ask = 0, ntake = n, skip = 0, keep_ofs = 0;
	auto finish = [&](int op_addr) {
		for (size_t i = li; i < acc_.size(); i++)        // an external access without a bus cycle
			if (memtype(*this, acc_[i].addr) == EXT) bad = true;
		if (bad) log_mismatch++;
		// code in internal RAM: the next instruction does not start before a read has ended (bench: MOV A,saddr ; RET,
		// MOV A,sfr ; RET with both opcodes in the queue), as after a register-indirect read in external code
		if (ram && !p.s.empty() && p.s.back().op == MStep::BUS && !p.s.back().wr && p.s.back().kind != BK::X) p.take(0);
		bq.run(p.s, op_addr, n, ask, ntake, skip, keep_ofs);
	};
	const uint16_t target = pc;

	// ---- stack, calls, returns, control --------------------------------------------------------------------------
	if (b[0] == 0x35 || b[0] == 0x37) {
		// PUSH / PUSHU list: the opcode's slot is freed, 2 states, the list byte, 6 states; the list is scanned from
		// bit 7 down, 4 states per bit, a set bit adds W, 1, W; the scan stops after the last set bit; 1 state
		// (code in internal RAM: the list byte is asked for when it is wanted, 2 states after the opcode; the scan
		// starts 8 states after the opcode and 5 after a list byte that comes late)
		if (ram) { ask = 2; p.take(1); p.release(); p.exec(2); p.take(1); p.exec(5); p.until(8); }
		else { p.take(1); p.release(); p.exec(2); p.take(1); p.exec(6); }
		for (int bit = 7; bit >= 0 && (b[1] & ((2 << bit) - 1)); bit--) {
			if (b[1] >> bit & 1) { wr(); p.exec(1); wr(); p.exec(3); }
			else p.exec(4);
		}
		p.exec(1);
		return finish(ins.pc);
	}
	if (b[0] == 0x34 || b[0] == 0x36) {
		// POP / POPU list: the opcode's slot is freed, 1 state, the list byte, 5 states; the list
		// is scanned from bit 0 up, 4 states per bit, a set bit is R, 1, R, 4; the scan stops after the last set
		// bit; 2 states
		// (code in internal RAM: 2 states to the list byte, the scan 7 states after the opcode and 4 after a late byte)
		if (ram) { ask = 2; p.take(1); p.release(); p.exec(2); p.take(1); p.exec(4); p.until(7); }
		else { p.take(1); p.release(); p.exec(1); p.take(1); p.exec(5); }
		for (int bit = 0; bit < 8 && (b[1] >> bit); bit++) {
			if (b[1] >> bit & 1) { rd(); p.exec(1); rd(); p.exec(4); }
			else p.exec(4);
		}
		p.exec(2);
		return finish(ins.pc);
	}
	if (b[0] == 0x4a || b[0] == 0x4b) {
		// DI / EI: 5 states of execution (1 more when the opcode has just come in), the opcode's slot freed at the
		// start. Fetches take 4, so in a run the queue fills after 8 of them and every further cycle waits (8.3).
		p.take(1); p.op(MStep::FRESH, 1); p.release(); p.exec(5);
		finish(ins.pc);
		// EI's bit operation (the row's second state) clears the scan counter three states behind it, in the row's
		// last state (cpu.md 3.6.2); the scan's R lies 2 states behind the clear (see RETI)
		if (b[0] == 0x4b) scan_r_ = (int64_t)bq.t + 1;
		return;
	}
	if (m == M_CALLT) {
		// a branch to the table entry; the table word comes through the queue (two fetches, a third is dropped);
		// 1 state, branch to the target, the pushes
		uint16_t tab = (sfr[0x4e] & 2 ? 0x8000 : 0) + (ops.empty() ? 0 : ops[0].val);
		p.take(1); p.exec(1); p.branch(tab);
		bq.run(p.s, ins.pc);
		p.s.clear();
		li = 2;                                  // the table word was read by the functional model
		if (memtype(*this, tab) == ROMT) note("CALLT table in the internal ROM");
		p.take(2); p.exec(1); p.branch(target);
		wr(); wr();
		return finish(tab);
	}
	if (m == M_BRKCS) { p.take(2); p.release(); p.exec(10); p.branch(target); return finish(ins.pc); }
	if (m == M_RETCS) { p.take(3); p.exec(1); p.branch(target); p.held(1); return finish(ins.pc); }
	if (m == M_BR && b[0] == 0x2c) {
		// 4 states from the opcode, and 1 after the address is complete (code in internal RAM; in external code the
		// branch waits for the prefetch in progress anyway)
		if (ram) { p.take(3); p.exec(1); p.until(4); } else { p.take(3); p.exec(4); }
		p.branch(target);
		return finish(ins.pc);
	}
	if (b[0] == 0x49) { p.take(1); p.release(); p.exec(2); wr(); wr(); return finish(ins.pc); }      // PUSH PSW (bench: slot freed, 2 states)
	if (b[0] == 0x48) {                              // POP PSW (internal RAM: 1 state before the pops and 1 after them)
		p.take(1);
		if (ram) p.exec(1);
		rd(); rd();
		if (ram) p.exec(1);
		return finish(ins.pc);
	}
	// RET: the opcode's slot freed (bench: a prefetch after the pops when the queue was full), 1 state, R, R, 1 state
	if (m == M_RET) { p.take(1); p.release(); p.exec(1); rd(); rd(); p.exec(1); p.branch(target); return finish(ins.pc); }
	if (m == M_RETI) {
		// after the branch the next instruction starts 4 states later than after RET (bench, code in internal RAM;
		// behind an external target fetch this does not show). [H] the interrupt controller looks at the restored state
		p.take(1); p.release(); p.exec(1); rd(); rd(); p.exec(1); rd(); rd(); p.held(1); p.branch(target); p.exec(5);
		finish(ins.pc);
		// IE set by the restored PSW clears the scan counter three states behind the held state (cpu.md 3.6.2); the
		// held state is the 6th state before the program's end; the scan's R lies 2 states behind the clear (as for a
		// write to an interrupt control register: the clear in its cycle's second state, R at the cycle's end)
		if (psw >> 9 & 1) scan_r_ = (int64_t)bq.t - 6 + 3 + 2;   // (PSW bit 9: IE)
		return;
	}
	if (m == M_BRK) {
		// 1-state decode, then the interrupt entry with the vector at 003EH. Log: PSW push, PC push, vector read.
		p.take(1); p.exec(1); p.stop(); p.exec(1);
		if (acc_.size() >= 6) {
			if (memtype(*this, acc_[4].addr) != ROMT) note("BRK vector in external memory");
			p.bus(BK::I, 3, false, acc_[4].addr, target, false, 2);
			wr(); wr();
			p.exec(2); p.branch(target);
			wr(); wr();
			li = 6;
		} else bad = true;
		return finish(ins.pc);
	}
	if (m == M_CALLF) {                             // bench: slot freed, 2 states (internal RAM: the bytes one per state, then 2)
		if (ram) p.stake(2); else p.take(2);
		p.release(); p.exec(2); p.branch(target); wr(); wr();
		return finish(ins.pc);
	}
	bool str_block = m == M_MOVBK || m == M_XCHBK || (mfl & F_CMPBK);
	bool str_mem = m == M_MOVM || m == M_XCHM || (mfl & F_CMPM);
	if (str_block || str_mem) {
		// One element per step (Cpu::string_element): the first with the instruction's head, a later one from the
		// state the way out was decided in (cycle_string_element). tail: the states between two elements' cycles;
		// end: the states behind the last element's cycle; look: the states from the element's last cycle to the
		// decision between the next element and the way out for a request: the rows' `xit` behind the element's
		// count written back, two states in front of the next element's first cycle (cpu.md 3.2.2; the machine's XIT,
		// hdl/upd78312/machine/m3.py, in place of the two words in front of the next element; q27 21, 22 and four captures of a set that also runs the measured chip's mask-ROM
		// code, not part of this repository)
		const int tail = m == M_XCHM ? 6 : 5, look = tail - 2;
		int end = m == M_XCHM ? 3 : 2;
		const bool first = !str_cyc_cont_;
		// (code in internal RAM: the second byte one state after the first, then 3 states)
		if (!first) p.exec(tail - 1 - look);
		else if (ram) { p.stake(2); p.release(); p.exec(3); }
		else { p.take(2); p.release(); p.exec(1); }
		size_t first_cycle = p.s.size();
		if (m == M_MOVM) wr();
		else if (m == M_XCHM) { rd(); wr(); }
		else if (m == M_MOVBK) { rd(); p.exec(1); wr(); }
		else if (m == M_XCHBK) { rd(); p.exec(1); rd(); wr(); p.exec(1); wr(); }
		else if (str_mem) rd();              // CMPM*
		else { rd(); p.exec(1); rd(); }      // CMPBK*
		// the next element's first cycle is asked for in the last of the states between the elements: when a fetch
		// ends in the state it can start, the cycle goes first (bench: XCHM at m = 2, where the 6 states between
		// two elements are one fetch)
		if (!first && first_cycle < p.s.size() && p.s[first_cycle].op == MStep::BUS) p.s[first_cycle].pre = true;
		if (str_.on) p.exec(look);
		else {
			// a compare string that ends on its condition after the 2nd or a later element ends 1 state earlier (bench:
			// CMPM* / CMPBK* after 2, 3, 4 elements; after 1 element and on the count: as the others)
			if ((mfl & F_CMP) && str_.n >= 2 && str_.cond_end && r8(rss() ? 6 : 2) != 0) end--;
			p.exec(end);
		}
		return finish(first ? ins.pc : -1);
	}
	static const int k_branches[] = {M_BNZ, M_BZ, M_BNC, M_BC, M_BNV, M_BV, M_BP, M_BN, M_BLT, M_BGE, M_BLE, M_BGT, M_BNH, M_BH, M_BF, M_BT, M_BFSET, M_BTCLR, M_DBNZ, M_BR};
	bool is_branch = false;
	for (auto x : k_branches) if (m == x) is_branch = true;
	if (is_branch && ((b[0] >= 0x80 && b[0] <= 0x87) || b[0] == 0x02 || b[0] == 0x03 || b[0] == 0x07 || b[0] == 0x14 || b[0] == 0x32 || b[0] == 0x33)) {
		// relative branches: taken: target ready 5 states after the last byte
		// (code in internal RAM: the bytes one per state, then 4 states taken, 2 not taken; behind an external fetch
		// that is the same 5, a byte that has just come in costs 1)
		if (ram) {
			bool dbnz_r = b[0] == 0x32 || b[0] == 0x33;     // DBNZ r: 1 state more taken, 2 more not taken (bench)
			if (!(b[0] >= 0x80 && b[0] <= 0x87) && b[0] != 0x14 && !dbnz_r) note("relative branch on a bit in internal RAM");
			p.stake(n);
			if (taken) { p.exec(dbnz_r ? 5 : 4); p.branch(target); } else p.exec(dbnz_r ? 4 : 2);
			return finish(ins.pc);
		}
		p.take(n);
		if (taken) { p.exec(5); p.branch(target); }
		return finish(ins.pc);
	}
	if (m == M_CALL && b[0] == 0x28) {
		if (ram) { p.take(3); p.exec(2); p.until(4); } else { p.take(3); p.exec(4); }   // internal RAM: 2 states after the address (BR: 1)
		p.branch(target); wr(); wr();
		return finish(ins.pc);
	}
	if (m == M_BR || m == M_CALL) {
		// BR / CALL rp1 and [rp1]: not measured. Register: as the absolute forms; indirect: the target word is read first.
		note("BR / CALL through a register");
		p.take(n);
		bool ind = !ops.empty() && ops[0].kind == K::IND;
		if (ind) { p.exec(1); rd(); rd(); p.exec(1); } else p.exec(4);
		p.branch(target);
		if (m == M_CALL) { wr(); wr(); }
		return finish(ins.pc);
	}
	// one-byte instructions without a bus cycle: 3 states of execution, the opcode's slot freed at the start
	// (bench: NOP 3; the others 4 or less). Hidden behind the next fetch unless the bytes wait in the queue.
	if (n == 1 && in(m, {M_SET1, M_CLR1, M_NOT1})) { p.take(1); p.release(); p.exec(3); return finish(ins.pc); }     // CY
	const bool xch = m == M_XCH || m == M_XCHW;
	if (b[0] == 0x0b && b[1] == 0xfc) {
		// MOVW SP,#word: a 4-byte immediate form: the immediate stays in the queue, so no fetch starts when its last
		// byte has come in; 1 state, then the 2-state cycle (measured 2026-11-17 after reset and in 7 captures of
		// q16; the 2-byte MOVW SP,AX below takes all its bytes, so a prefetch can start there)
		keep_ofs = 1; ntake = 2;
		p.stake(1); p.stake(1); p.speek(2); p.op(MStep::FRESH, 1);
		p.bus(BK::I, 2, true, 0xfffc, sp, true, 2);
		return finish(ins.pc);
	}
	if (b[0] == 0x13 && b[1] == 0xfc) {                         // MOVW SP,AX
		p.take(n); p.exec(1); p.bus(BK::I, 2, true, 0xfffc, sp, true, 2);   // 1 state, then a 2-state cycle with the write gap
		return finish(ins.pc);
	}
	if (b[0] == 0x11 && b[1] == 0xfc) {                         // MOVW AX,SP: 1 state (a prefetch slips in), 2-state cycle
		p.take(n); p.exec(1); p.bus(BK::I, 2, false, 0xfffc, sp, false, 2);
		return finish(ins.pc);
	}
	if (m == M_MOV1 && b[0] == 0x02 && b[1] >= 0x10 && b[1] < 0x20) {   // MOV1 PSW bit,CY: one 1-state cycle
		p.take(2); p.bus(BK::I, 1, false, b[1] & 8 ? 0xffff : 0xfffe, -1, true);
		return finish(ins.pc);
	}
	if (n == 2 && (b[0] == 2 || b[0] == 3 || b[0] == 5) && in(m, {M_MOV1, M_AND1, M_OR1, M_XOR1, M_SET1, M_CLR1, M_NOT1, M_SEL, M_INCW, M_DECW})) {
		// CY / PSW bits, SEL, INCW / DECW SP: fetch-bound. In internal RAM: the bytes one per state, then 3 states
		// (bench: SEL RBn 4 states)
		if (fast) { p.stake(2); p.exec(3); if (m != M_SEL) note("02 / 03 / 05 page register form in internal RAM / ROM (as SEL)"); }
		else p.take(2);
		return finish(ins.pc);
	}
	if (in(m, {M_MULU, M_DIVUW, M_MULUW, M_DIVUX})) {          // the opcode's slot is freed at decode
		int k = m == M_MULU ? 17 : m == M_DIVUW ? 25 : m == M_MULUW ? 26 : 48;
		// internal RAM: the second byte one state after the first, then k - 1 (the same when both wait; 1 less when
		// the second byte comes late: bench MULU ; NOP)
		if (fast) { p.stake(2); p.release(); p.exec(k - 1); }
		else { p.take(2); p.release(); p.exec(k); }
		return finish(ins.pc);
	}
	if (in(m, {M_RORC, M_ROR, M_SHR, M_SHRW, M_ROLC, M_ROL, M_SHL, M_SHLW})) {
		int c = (b[1] >> 3) & 7;
		// 4 + 3c states in all (bench, internal RAM / ROM: c = 1, 3, 4): the second byte one state after the first,
		// then 3 + 3c. A count byte that has just come in costs 1 state more (FRESH; bench q13c:
		// shifts before a macro-service transfer); that is the 4 + 3c per copy of the timer measurements (c > 1; c = 1
		// is fetch-bound). The earlier form (4 + 3c from the opcode, the count byte last) was wrong when the opcode
		// waits in the queue and the count byte comes late.
		// The opcode's slot is free from the first byte on (bench: the fetch behind a shift that follows a transfer).
		// In the mask ROM the count byte is there with the opcode: no extra state (bench: SHRW rp,1; SHLW AX,4; records with
		// code in the measured chip's mask ROM, not part of this repository).
		p.stake(1); p.release(); p.stake(1);
		if (!fast || ram) p.op(MStep::FRESH, 1);
		p.exec(3 + 3 * c);
		return finish(ins.pc);
	}

	if (b[0] == 0x09 && (b[1] == 0x44 || b[1] == 0x42)) {      // MOV STBC / WDM,#byte (4 bytes): not measured
		note("MOV STBC / WDM,#byte");
		p.take(4);
		if (li < acc_.size() && acc_[li].wr) wr(true);
		return finish(ins.pc);
	}

	// ---- forms with a memory operand (rules2.access) -------------------------------------------------------------
	auto is_mem = [](const Opnd &o) { return o.kind == K::MEM || o.kind == K::IND || (o.kind == K::BIT && o.sub == K::MEM); };
	auto is_cy = [](const Opnd &o) { return o.kind == K::BIT && o.sub == K::MEM && o.val == 0xfffe && o.bit == 0 && !o.inv; };
	bool bitop = in(m, {M_MOV1, M_AND1, M_OR1, M_XOR1});
	bool mov1_to = m == M_MOV1 && ops.size() > 1 && is_cy(ops[1]);     // MOV1 x,CY
	struct { int v[8]; size_t k = 0; void push_back(int x) { if (k < 8) v[k++] = x; } bool empty() const { return !k; }
	         size_t size() const { return k; } int operator[](size_t i) const { return v[i]; } } mem;   // the memory operands (at most 4)
	for (size_t i = 0; i < ops.size(); i++) {
		if (!is_mem(ops[i])) continue;
		if (bitop && is_cy(ops[i]) && !(mov1_to && i == 0)) continue;
		mem.push_back(i);
	}
	if (mem.empty()) {
		bool has_imm = false;
		for (auto &x : ops) if (x.kind == K::IMM) has_imm = true;
		bool w16 = in(m, {M_ADDW, M_SUBW, M_CMPW});
		if (fast && n > 1 && has_imm) {
			// register,#immediate (bench: ALU A,#byte, MOV r,#byte, MOVW rp,#word, ADDW AX,#word): opcode, 2 states,
			// the operand (both bytes of a word together; asked for one state after the opcode), 1 state (word ALU: 2).
			// 3 states in all (ADDW 4); 1 (2) after an operand that comes late
			bool measured = (b[0] >= 0xa8 && b[0] <= 0xaf) || (b[0] >= 0xb8 && b[0] <= 0xbf) || (b[0] >= 0x60 && b[0] <= 0x67) || (b[0] >= 0x2d && b[0] <= 0x2f);
			if (!measured) note("register,#immediate form outside the measured groups in internal RAM / ROM");
			ask = 1;
			p.stake(1); p.exec(2); p.take(n - 1); p.exec(w16 ? 2 : 1);
			return finish(ins.pc);
		}
		if (fast && n > 1) {
			// register,register, 2 bytes (bench): the second byte one state after the first, then 2 states (MOV, ALU,
			// MOVW), 3 (XCH; ADDW / SUBW / CMPW), 4 (XCHW): 3, 4, 5 states in all
			bool measured = b[0] == 0x24 || b[0] == 0x25 || (b[0] >= 0x88 && b[0] <= 0x8f);
			if (!measured || n != 2) note("register form outside the measured groups in internal RAM / ROM");
			bool word = false;
			for (auto &x : ops) if (x.kind == K::R16) word = true;
			// the opcode's slot is free once the second byte is taken (bench: in the mask ROM the fetches go on
			// during XCHW / ADDW rp,rp)
			p.stake(n); p.release(); p.exec(m == M_XCHW ? 4 : (xch || (word && w16)) ? 3 : 2);
			return finish(ins.pc);
		}
		p.take(n);
		// one-byte register instructions: 3 states; XCH A,r 4 (bench: in internal RAM and in the mask ROM; behind an
		// external fetch 4 or less)
		if (n == 1) { p.release(); p.exec(xch ? 4 : 3); }
		return finish(ins.pc);
	}
	const Opnd &o = ops[mem[0]];
	bool first = mem[0] == 0;
	bool ind = o.kind == K::IND;
	bool o_ptr = ind && o.im == IM::SADDR_PTR;
	static const int k_ro[] = {M_CMP, M_CMPW, M_MOV1, M_AND1, M_OR1, M_XOR1, M_BT, M_BF};
	static const int k_alu[] = {M_ADD, M_ADDC, M_SUB, M_SUBC, M_AND, M_XOR, M_OR, M_CMP, M_ADDW, M_SUBW, M_CMPW};
	bool ro = false, alu = false;
	for (auto x : k_ro) if (m == x) ro = true;
	for (auto x : k_alu) if (m == x) alu = true;
	enum { A_R, A_W, A_RMW } acc;
	if (xch || (mov1_to && first)) acc = A_RMW;
	else if (ro || !first) acc = A_R;
	else if (m == M_MOV || m == M_MOVW) acc = A_W;
	else acc = A_RMW;
	bool word = in(m, {M_MOVW, M_ADDW, M_SUBW, M_CMPW, M_XCHW, M_INCW, M_DECW});
	bool imm = false;
	for (auto &x : ops) if (x.kind == K::IMM) imm = true;
	int nimm = imm ? (in(m, {M_MOVW, M_ADDW, M_SUBW, M_CMPW, M_XCHW}) ? 2 : 1) : 0;
	const Opnd *src = nullptr;                   // saddr,saddr: the second memory operand (read first)
	for (size_t i = 1; i < mem.size(); i++) if (ops[mem[i]].kind == K::MEM) { src = &ops[mem[i]]; break; }
	bool wide = (o.kind == K::MEM && n == 4 && b[0] == 0x09) || (ind && n == 4 && b[0] == 0x0a);
	bool bt08 = in(m, {M_BT, M_BF, M_BTCLR, M_BFSET}) && b[0] == 0x08;
	bool bt70 = m == M_BT && b[0] >= 0x70 && b[0] <= 0x77;
	bool dbnz = m == M_DBNZ;
	// static memory type of the operand, as the rules classify it (an indirect operand counts as external)
	MT smt = ind ? EXT : memtype(*this, o.val);
	// store through a register-indirect mode: W3 + I1; the 1-byte forms (MOV [DE+],A ...): 1 held state, W4
	// (campaign captures: no ALE besides the write; timer: 9 states)
	bool store_ind = smt == EXT && ind && acc == A_W && n != 1;
	bool store_ind1 = smt == EXT && ind && acc == A_W && n == 1;
	int hold = nimm + (wide ? 2 : 0);            // bytes kept in the queue until the data cycles are done
	if (hold > 2) { hold = 2; note("more than 2 bytes held in the queue"); }   // the queue has 2 bytes beyond the opcode
	// The first data cycle is asked for when the last byte is taken: bytes that wait in the queue go one per state, a
	// byte that has just come in costs 1 state. Then the address states of the class (bench, with the bytes waiting
	// in the queue after MULU; behind a fetch most of them are hidden): immediate forms 0; a store 1; bit operands 1;
	// register-indirect 1-byte forms 2, the other register-indirect modes 1; 16-bit address / displacement 1 (stores 2,
	// fitted on periods).
	bool bitmem = in(m, {M_MOV1, M_AND1, M_OR1, M_XOR1, M_SET1, M_CLR1, M_NOT1, M_BT, M_BF, M_BTCLR, M_BFSET});
	int extra = wide ? (store_ind ? 2 : 1) : imm ? 0 : (ind && !o_ptr) ? (n == 1 ? 2 : 1) : (bitmem || (acc == A_W && !src)) ? 1 : 0;
	// Register-indirect and bit forms free their opcode's slot at the start (bench: a prefetch starts at once).
	bool rel = ((ind && !o_ptr) || bitmem) && !wide;   // (not the forms that keep a 16-bit displacement in the queue)
	ntake = n - ((bt08 || bt70) ? 0 : hold);
	// An instruction of 4 or more bytes frees its first byte's slot when it is taken; the queue slot that lasts to the
	// instruction's end is the one of its second byte (bench: DI x 12 ; MOV A,!addr16 and MOVBK ; MOVW sfrp,#word:
	// with a full queue the fetch of the 4th byte starts 1 state after the first is taken)
	if (n >= 4) keep_ofs = n - 3;
	bool ram_bt70 = false;
	if (ram && !dbnz && !(bt08 && b[0] != 0x08)) {
		// Code in internal RAM (bench q6 / q6b / q6c): the opcode, then (one state later at the earliest) the other
		// bytes together, then the address states of the class.
		//   01 prefix: a step of 3 states of its own, then the instruction behind it
		//   08 page: the second byte one state after the first; then as the others
		if (b[0] == 0x01) { skip = 1; p.take(1); p.exec(3); }
		else if (b[0] == 0x08) { skip = 1; p.stake(1); }
		int nn = n - skip;                       // bytes from the opcode on
		int keep = (bt08 || bt70) ? 1 : hold;    // not taken with the others: kept for the data cycle; a displacement
		p.stake(1);
		if (rel) p.release();
		if (bt70) {
			// BT saddr.bit,$addr: the address byte is asked for one state after the opcode; the read not before 2
			// states after the opcode; taken: the branch 5 states after the read starts; not taken: the end 4 after
			ask = 1; ram_bt70 = true;
			p.exec(1); p.take(1); p.until(2);
		} else if (bt08) {
			note("BT / BF through the 08 page in internal RAM");
			p.exec(1); p.take(nn - 2); p.exec(1);
		} else if (ind && !o_ptr && !wide) {
			// register-indirect: 1-byte forms 3 states; 2-byte forms (16 page): the second byte, 2 states; with a
			// displacement byte (06 page): both bytes together, 3 states. A store 1 state more.
			if (nn == 1) p.exec(3);
			else { p.exec(1); p.take(nn - 1); p.exec(nn == 2 ? 2 : 3); }
			if (acc != A_R && nn > 1) { p.exec(1); if (nn == 2 || acc != A_W) note("register-indirect store / read-modify-write in internal RAM"); }
		} else if (wide) {
			// 16-bit address: the address bytes together, 1 state (and the state a byte that has just come in costs);
			// indexed (0A page): 2 states, a store 3
			p.exec(1); p.take(nn - 1 - hold); p.peek(hold); p.op(MStep::FRESH, 1);
			p.exec(!ind ? 1 : acc == A_R ? 2 : 3);
			if (ind && acc == A_RMW) note("read-modify-write through a 16-bit displacement in internal RAM");
		} else if (bitmem) {
			// bit operand (SET1 / CLR1 saddr.bit): the address byte is asked for one state after the opcode, the read
			// not before 2 states after the opcode. Through the 08 page (MOV1 CY,saddr.bit): 1 state after the address
			if (skip) { p.exec(1); p.take(nn - 1 - keep); if (keep) p.peek(keep); p.exec(1); }
			else { ask = 1; p.exec(1); p.take(nn - 1 - keep); if (keep) p.peek(keep); p.until(2); }
			if (!skip && !(b[0] >= 0xa0 && b[0] <= 0xa7) && !(b[0] >= 0xb0 && b[0] <= 0xb7)) note("bit form outside the measured groups in internal RAM");
		} else {
			// saddr / sfr operands, with or without an immediate: a store 1 state after the address
			p.exec(1);
			if (nn - 1 - keep > 0) p.take(nn - 1 - keep);
			if (keep) p.peek(keep);
			if (acc == A_W && !src && !imm) p.exec(1);
			if (o_ptr) note("[saddrp] operand in internal RAM");
		}
	} else if (dbnz) { p.take(n - 1); p.exec(1); }
	else {
		int first_n = (bt08 || bt70) ? n - 1 : n - hold;
		p.stake(1);
		if (rel) p.release();
		if (first_n > 1) p.stake(first_n - 1);
		if (!(bt08 || bt70) && hold) p.speek(hold);
		p.op(MStep::FRESH, 1);
		if (extra) p.exec(extra);
	}

	size_t c0 = p.s.size();                      // first data cycle (gets the gap of immediate forms)
	if (o_ptr) rd(false, true);                  // [saddrp]: the pointer is read from internal RAM first
	MT srct = EXT;
	if (src) srct = rd(false, word);             // the source is read first
	bool cmp_first = (m == M_CMP || m == M_CMPW) && first && acc == A_R;
	bool wrote = true, bt_sfr = false;
	switch (acc) {
	case A_R: {
		// bit test of an sfr (08 forms; chip: monitor loop BT STIC.7): one 3-state cycle, not right after a fetch
		bt_sfr = bt08 && li < acc_.size() && memtype(*this, acc_[li].addr) == SFRT;
		MT mt = rd(bt_sfr, word);
		if (cmp_first && mt == EXT) p.bus(BK::I, 1);             // the compare after a memory-first read
		// code in internal RAM: an ALU operation on data from external memory, and a bit moved to CY through the 08
		// page, take 1 state after the read (bench: ADD A,[DE+]; MOV1 CY,saddr.bit)
		else if (ram && !bt08 && !bt70 && ((alu && mt == EXT) || (bitop && skip))) p.exec(1);
		break;
	}
	case A_W:
		if (store_ind && li < acc_.size() && memtype(*this, acc_[li].addr) == EXT) {
			data(true, true, word, 4);           // (the ALE pulse in its last state is off the grid: no cycle)
		} else if (store_ind1 && li < acc_.size() && (ram || memtype(*this, acc_[li].addr) == EXT)) {
			p.held(1);                           // (in internal RAM code also with the target in internal RAM: bench)
			wr(false, word);
		} else {                                 // stores: not in the state right after a fetch (the direct PSW forms have no gap)
			bool psw = li < acc_.size() && memtype(*this, acc_[li].addr) == PSWT;
			wr(!psw, word);
		}
		break;
	case A_RMW: {
		MT mt = rd(false, word);
		if (mt == EXT && alu) p.exec(1);         // ALU with a memory destination: a prefetch slips in
		wrote = li < acc_.size() && acc_[li].wr;
		// CMP has no write-back; BTCLR / BFSET write only when taken (not measured for the not-taken case)
		if (wrote) wr(mt == EXT || mt == CNT || mt == XSFR, word);
		else if (!(m == M_BTCLR || m == M_BFSET)) bad = true;
		break;
	}
	}
	if (src && xch) wr(true, word);              // an exchange writes the source back too
	if (src && srct != RAM && srct != CNT) note("saddr,saddr source not internal RAM / counter unit");
	if (ind && li > 0 && memtype(*this, acc_[li - 1].addr) != EXT) note("register-indirect access to internal memory");
	if (c0 < p.s.size() && p.s[c0].op == MStep::BUS && imm) p.s[c0].gap = true;   // the first cycle of immediate forms waits too
	if (bt08) {
		// bit test of saddr / sfr (08 forms): one 1-state cycle after the read, then the displacement; taken: 4 states
		if (!bt_sfr) p.bus(BK::I, 1);
		p.take(1);
		if (taken) { p.exec(4); p.branch(target); }
		if (m == M_BTCLR || m == M_BFSET) note("BTCLR / BFSET saddr / sfr");
	} else if (ram_bt70) {
		for (size_t i = c0; i < p.s.size(); i++) if (p.s[i].op == MStep::BUS) p.s[i].async = true;
		p.take(1); p.exec(taken ? 5 : 4);
		if (taken) p.branch(target);
	} else if (bt70) {
		// taken: the displacement is taken and the target computed (8 states) while the read runs (bench: with the
		// bytes waiting in the queue the target fetch comes 7 states after the read starts)
		if (taken) { for (size_t i = c0; i < p.s.size(); i++) if (p.s[i].op == MStep::BUS) p.s[i].async = true; }
		p.take(1);
		if (taken) { p.exec(8); p.branch(target); }
	} else if (dbnz) {
		note("DBNZ saddr");
		p.take(1);
		if (taken) { p.exec(8); p.branch(target); }
	}
	// a read through a register-indirect mode: the instruction ends when the read ends (bench: MULU ; MOV A,[HL] ; NOP),
	// not one state after it has started as the others
	if (ind && !o_ptr && acc == A_R && !bt08 && !bt70 && !dbnz && !cmp_first && !p.s.empty() && p.s.back().op == MStep::BUS)
		p.take(0);
	finish(ins.pc);
}

// A string's later element: the string's micro-program from the state its way out was decided in (the instruction's
// opcode is not fetched again).
void Cpu::cycle_string_element(const Insn &ins) {
	str_cyc_cont_ = true;
	cycle_step_insn(ins, false);
	str_cyc_cont_ = false;
}

// A string's way out for a request (cpu.md 3.2.2, the rows' `xit`): in the decision state the branch to the string's
// own address (its target fetch on the bus one state later, as any branch's) and its two states (the machine's J, Jf),
// in place of the words to the next element; the entry (or transfer) follows at the next step and drops the fetch's
// byte (q27 21, 22 and four captures of a mask-ROM set not part of this repository: the fetch at the string's address, the entry's first cycle behind it).
void Cpu::cycle_string_exit(const Insn &ins) {
	PB p;
	p.branch(ins.pc);
	p.exec(STR_EXIT_STATES);
	bq.run(p.s, -1);
}

}   // namespace upd78k3
