/* Copyright (C) 2026 Sascha Ittner */
/* SPDX-License-Identifier: GPL-3.0-or-later */
// Reference dump of the instruction decoder (build/hdl/decode_ref.txt): read by the instruction tests' generator
// (fw/itest/itest.py), the micro-program tables (hdl/upd78312/machine/ucode.py) and the CPU machines (m1.py, read by m2).
// For every opcode byte pair b0 b1 and five values of b2 (SFR area, saddr, SP, PSWL, PSWH) it prints what the emulator's decoder
// (MAME's disassembler, model/emu/decode.cpp) and timing classification (cpu78k3.cpp) make of it,
// in a canonical text form, one line per form:
//   b0 b1 b2 b3 len mnemonic operand... | trow tsfr talt
// Operands (fields in hex, rssdep registers carry a trailing 'r'):
//   R8:n R16:n IMM:v MEM:a SP TGT:a LIST:m RB:n ALT STBC WDM
//   IND:mode:base:disp:idx    mode P+ - D X8 X16 S, base = register / SP / N (none), idx = register or -
//   BIT:R8:n.b BIT:a.b        (a leading '/' marks an inverted bit)
// Relative targets are given for pc = 1000H.
#include "cpu78k3.h"
#include "decode.h"
#include <cstdio>
#include <string>
#include <cstdlib>

using namespace upd78k3;

static std::string hx(unsigned v) { char b[16]; snprintf(b, sizeof b, "%X", v); return b; }
static std::string reg(unsigned n, bool rss) { return hx(n) + (rss ? "r" : ""); }

static std::string opnd(const Opnd &o) {
	switch (o.kind) {
	case K::R8: return "R8:" + reg(o.reg, o.rssdep);
	case K::R16: return "R16:" + reg(o.reg, o.rssdep);
	case K::IMM: return "IMM:" + hx(o.val & 0xffff);
	case K::MEM: return "MEM:" + hx(o.val);
	case K::SP: return "SP";
	case K::TARGET: return "TGT:" + hx(o.val);
	case K::LIST: return "LIST:" + hx(o.val);
	case K::RB: return "RB:" + hx(o.val);
	case K::ALT: return "ALT";
	case K::STBC: return "STBC";
	case K::WDM: return "WDM";
	case K::BIT:
		return std::string("BIT:") + (o.inv ? "/" : "") + (o.sub == K::R8 ? "R8:" + reg(o.reg, o.rssdep) : hx(o.val)) + "." + hx(o.bit);
	case K::IND: {
		static const char *m[] = {"P", "+", "-", "D", "X8", "X16", "S"};
		std::string base = o.im == IM::SADDR_PTR ? "N" : o.base_sp ? "SP" : o.reg == 0xff ? "N" : reg(o.reg, o.rssdep);
		std::string idx = (o.im == IM::IDX8 || o.im == IM::IDX16) ? reg(o.idx, o.idx_rssdep) : "-";
		unsigned disp = (o.im == IM::DISP || o.im == IM::SADDR_PTR || (o.im == IM::IDX8 && o.reg == 0xff)) ? o.val : 0;
		return std::string("IND:") + m[(int)o.im] + ":" + base + ":" + hx(disp) + ":" + idx;
	}
	default: return "?";
	}
}

int main(int argc, char **argv) {
	Cpu cpu;
	if (argc > 1 && std::string(argv[1]) == "--stdin") {   // one instruction per line: up to 8 hex bytes; decoded at pc 1000H
		char line[256];
		while (fgets(line, sizeof line, stdin)) {
			uint8_t b[8] = {};
			int n = 0;
			for (char *p = line; n < 8;) { char *e; long v = strtol(p, &e, 16); if (e == p) break; b[n++] = v; p = e; }
			Insn in = decode(0x1000, b);
			if (!in.ok) { printf("%d ILLEGAL\n", in.len); continue; }
			printf("%d %s", in.len, in.mn.c_str());
			for (auto &o : in.op) printf(" %s", opnd(o).c_str());
			printf("\n");
		}
		fflush(stdout);
		return 0;
	}
	static const uint8_t b2s[] = {0x10, 0x20, 0xfc, 0xfe, 0xff};
	for (int b0 = 0; b0 < 256; b0++)
		for (int b1 = 0; b1 < 256; b1++)
			for (uint8_t b2 : b2s) {
				uint8_t b[8] = {(uint8_t)b0, (uint8_t)b1, b2, 0x34, 0x12, 0x56, 0x78, 0x9a};
				if (b0 == 0x09 && (b1 == 0x42 || b1 == 0x44)) b[3] = ~b2;   // MOV WDM / STBC,#byte: inverted copy first
				Insn in = decode(0x1000, b);
				printf("%02X %02X %02X %02X ", b0, b1, b2, b[3]);
				if (!in.ok) { printf("%d ILLEGAL\n", in.len); continue; }
				cpu.classify_timing(in);
				printf("%d %s", in.len, in.mn.c_str());
				for (auto &o : in.op) printf(" %s", opnd(o).c_str());
				printf(" | %d %d %d\n", in.trow, in.t_sfr, in.t_alt);
			}
}
