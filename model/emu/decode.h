/* Copyright (C) 2026 Sascha Ittner */
/* SPDX-License-Identifier: GPL-3.0-or-later */
// uPD78312 instruction decoder: MAME's disassembler text -> compact operand form.
// Decoding is delegated to MAME's upd78312_disassembler, so instruction lengths and
// operand fields match it exactly; this file only parses its (regular) output.
#pragma once
#include <cstdint>
#include <string>
#include <vector>

namespace upd78k3 {

enum class K : uint8_t {
	NONE,
	R8,      // reg: 0..15 physical, or rssdep (X/A/C/B -> 0..3, +4 if RSS)
	R16,     // reg: 0..7 physical (RP0..RP3, VP, UP, DE, HL), or rssdep (AX/BC -> 0..1, +2 if RSS)
	IMM,     // val (#n, or a bare shift/rotate count / bit number)
	MEM,     // val = address (saddr, sfr, !abs as data operand, named SFR, named PSW bit base)
	SP,      // the SP register
	TARGET,  // val = branch target (!abs, $rel)
	IND,     // [rp] [rp+] [rp-] [rp+disp] [rp+r8] [rp+rp] disp[rp] disp[r8] [SP+disp] [saddr-pointer]
	BIT,     // bit of: sub = R8 (reg) or MEM (val); bit; inv = '/'
	LIST,    // PUSH/POP register list: val = bitmask, bit0..7 = RP0..HL; bit 8 = PSW
	RB,      // register bank number (SEL RBn, BRKCS RBn)
	STBC, WDM, // protected special registers (MOV STBC,#n / MOV WDM,#n)
	ALT,     // SEL RBn,ALT
};

enum class IM : uint8_t { PLAIN, POSTINC, POSTDEC, DISP, IDX8, IDX16, SADDR_PTR };

struct Opnd {
	K kind = K::NONE;
	uint8_t reg = 0;      // R8/R16 index, or base rp for IND
	bool rssdep = false;  // R8/R16: register depends on PSW.RSS (X/A/C/B, AX/BC)
	uint32_t val = 0;     // IMM/MEM/TARGET/BIT address, IND displacement or pointer address, LIST mask
	IM im = IM::PLAIN;    // IND mode
	uint8_t idx = 0;      // IND index register (R8/R16 index)
	bool idx_rssdep = false;
	bool base_sp = false; // IND base is SP
	uint8_t bit = 0;      // BIT number
	bool inv = false;     // BIT inverted ('/')
	K sub = K::NONE;      // BIT: R8 or MEM
	bool word = false;    // MEM: known 16-bit SFR name (sfrp)
	bool abs = false;     // MEM/TARGET written as !addr
};

struct Insn {
	uint16_t pc = 0;
	uint8_t len = 0;
	uint8_t bytes[8] = {};
	std::string text;     // MAME disassembly
	std::string mn;       // mnemonic
	std::vector<Opnd> op;
	bool ok = false;      // parsed and supported
	std::string err;
	// timing (filled by the CPU on first execution): row in timing_table.inc, variants
	int trow = -2;        // -2 = not classified yet, -1 = no row found
	bool t_sfr = false;   // saddr operand in FF00-FF1F (SFR-area state count)
	bool t_alt = false;   // mem operand in base/index/base-index mode
	// the cycle mode's mnemonic number and flags (cpu78k3_cycle.cpp, filled on the first execution in cycle mode)
	mutable int16_t cyc_mn = -1;
	mutable uint8_t cyc_fl = 0;
};

// Decode the instruction at pc from up to 8 bytes b[0..7] (bytes beyond the instruction are ignored).
Insn decode(uint16_t pc, const uint8_t *b);

// Address of a named SFR / PSW bit base, or -1.
int sfr_addr(const std::string &name, bool *word = nullptr);

} // namespace upd78k3
