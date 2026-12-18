/* Copyright (C) 2026 Sascha Ittner */
/* SPDX-License-Identifier: GPL-3.0-or-later */
// uPD78312 decoder: parse MAME's disassembly text into operands (see decode.h).
#include "decode.h"
#include "emu.h"
#include "upd78k3d.h"
#include <cctype>
#include <cstring>
#include <map>
#include <sstream>

namespace upd78k3 {

namespace {

struct SfrName { const char *name; uint16_t addr; int size; };
const SfrName k_sfr[] = {
#include "sfr_names.inc"
};

// PSW bit names (MAME s_psw_bits): PSWL = FFFE, PSWH = FFFF (data sheet Fig. 2)
const struct { const char *name; uint16_t addr; uint8_t bit; } k_pswbit[] = {
	{"CY", 0xfffe, 0}, {"SUB", 0xfffe, 1}, {"P/V", 0xfffe, 2}, {"UF", 0xfffe, 3},
	{"AC", 0xfffe, 4}, {"RSS", 0xfffe, 5}, {"Z", 0xfffe, 6}, {"S", 0xfffe, 7},
	{"IE", 0xffff, 1}, {"RBS0", 0xffff, 4}, {"RBS1", 0xffff, 5}, {"RBS2", 0xffff, 6},
};

const std::map<std::string, std::pair<int, bool>> k_r8 = {   // name -> (index, rssdep)
	{"X", {0, true}}, {"A", {1, true}}, {"C", {2, true}}, {"B", {3, true}},
	{"R0", {0, false}}, {"R1", {1, false}}, {"R2", {2, false}}, {"R3", {3, false}},
	{"R4", {4, false}}, {"R5", {5, false}}, {"R6", {6, false}}, {"R7", {7, false}},
	{"VPL", {8, false}}, {"VPH", {9, false}}, {"UPL", {10, false}}, {"UPH", {11, false}},
	{"E", {12, false}}, {"D", {13, false}}, {"L", {14, false}}, {"H", {15, false}},
};
const std::map<std::string, std::pair<int, bool>> k_r16 = {
	{"AX", {0, true}}, {"BC", {1, true}},
	{"RP0", {0, false}}, {"RP1", {1, false}}, {"RP2", {2, false}}, {"RP3", {3, false}},
	{"VP", {4, false}}, {"UP", {5, false}}, {"DE", {6, false}}, {"HL", {7, false}},
};

bool parse_num(const std::string &s, uint32_t &v, bool *hex = nullptr) {
	if (s.empty()) return false;
	size_t i = 0;
	bool neg = false;
	if (s[0] == '-') { neg = true; i = 1; }
	if (i >= s.size() || !isdigit((unsigned char)s[i])) return false;
	bool h = s.back() == 'H';
	std::string d = s.substr(i, s.size() - i - (h ? 1 : 0));
	for (char c : d) if (!(h ? isxdigit((unsigned char)c) : isdigit((unsigned char)c))) return false;
	v = (uint32_t)strtoul(d.c_str(), nullptr, h ? 16 : 10);
	if (neg) v = (uint32_t)(-(int32_t)v);
	if (hex) *hex = h;
	return true;
}

bool is_branch(const std::string &mn) {
	return mn == "BR" || mn == "CALL" || mn == "CALLF" || mn == "CALLT";
}

// operand that is a memory location or register usable as a bit base
bool parse_bitbase(const std::string &s, Opnd &o) {
	uint32_t v;
	auto r = k_r8.find(s);
	if (r != k_r8.end()) { o.sub = K::R8; o.reg = r->second.first; o.rssdep = r->second.second; return true; }
	if (parse_num(s, v)) { o.sub = K::MEM; o.val = v & 0xffff; return true; }
	int a = sfr_addr(s);
	if (a >= 0) { o.sub = K::MEM; o.val = a; return true; }
	return false;
}

bool parse_ind(const std::string &in, Opnd &o) {
	// in = contents of [...]
	o.kind = K::IND;
	uint32_t v;
	auto set_base = [&](const std::string &b) {
		if (b == "SP") { o.base_sp = true; return true; }
		auto r = k_r16.find(b);
		if (r == k_r16.end()) return false;
		o.reg = r->second.first; o.rssdep = r->second.second;
		return true;
	};
	if (in.size() > 1 && in.back() == '+' && set_base(in.substr(0, in.size() - 1))) { o.im = IM::POSTINC; return true; }
	if (in.size() > 1 && in.back() == '-' && set_base(in.substr(0, in.size() - 1))) { o.im = IM::POSTDEC; return true; }
	size_t p = in.find('+');
	if (p != std::string::npos) {
		std::string b = in.substr(0, p), x = in.substr(p + 1);
		if (!set_base(b)) return false;
		if (parse_num(x, v)) { o.im = IM::DISP; o.val = v & 0xffff; return true; }
		auto r8 = k_r8.find(x);
		if (r8 != k_r8.end()) { o.im = IM::IDX8; o.idx = r8->second.first; o.idx_rssdep = r8->second.second; return true; }
		auto r16 = k_r16.find(x);
		if (r16 != k_r16.end()) { o.im = IM::IDX16; o.idx = r16->second.first; o.idx_rssdep = r16->second.second; return true; }
		return false;
	}
	if (set_base(in)) { o.im = IM::PLAIN; return true; }
	// [saddr] / [named word SFR]: 16-bit pointer stored at that address
	bool w;
	int a;
	if (parse_num(in, v)) { o.im = IM::SADDR_PTR; o.val = v & 0xffff; return true; }
	if ((a = sfr_addr(in, &w)) >= 0) { o.im = IM::SADDR_PTR; o.val = a; return true; }
	return false;
}

bool parse_operand(const std::string &mn, const std::string &s, Opnd &o, std::string &err) {
	uint32_t v;
	bool hex;
	if (s.empty()) { err = "empty operand"; return false; }
	if (s[0] == '#') {
		if (!parse_num(s.substr(1), v)) { err = "bad immediate " + s; return false; }
		o.kind = K::IMM; o.val = v; return true;
	}
	if (s[0] == '!') {
		if (!parse_num(s.substr(1), v)) { err = "bad address " + s; return false; }
		o.kind = is_branch(mn) ? K::TARGET : K::MEM; o.val = v & 0xffff; o.abs = true; return true;
	}
	if (s[0] == '$') {
		if (!parse_num(s.substr(1), v)) { err = "bad target " + s; return false; }
		o.kind = K::TARGET; o.val = v & 0xffff; return true;
	}
	if (s[0] == '[' && s.back() == ']') {
		if (!parse_ind(s.substr(1, s.size() - 2), o)) { err = "bad indirect " + s; return false; }
		return true;
	}
	// disp[rp] / disp[r8]
	size_t lb = s.find('[');
	if (lb != std::string::npos && lb > 0 && s.back() == ']') {
		if (!parse_num(s.substr(0, lb), v)) { err = "bad displacement " + s; return false; }
		std::string r = s.substr(lb + 1, s.size() - lb - 2);
		o.kind = K::IND; o.val = v & 0xffff;
		auto r16 = k_r16.find(r);
		if (r16 != k_r16.end()) { o.im = IM::DISP; o.reg = r16->second.first; o.rssdep = r16->second.second; return true; }
		auto r8 = k_r8.find(r);
		if (r8 != k_r8.end()) {   // address = disp + r8 (no base register)
			o.im = IM::IDX8; o.base_sp = false; o.reg = 0xff; o.idx = r8->second.first; o.idx_rssdep = r8->second.second;
			return true;
		}
		err = "bad index " + s; return false;
	}
	// bit operands: [/]base.bit or a PSW flag name
	std::string t = s;
	bool inv = false;
	if (t[0] == '/') { inv = true; t = t.substr(1); }
	for (auto &pb : k_pswbit)
		if (t == pb.name) { o.kind = K::BIT; o.sub = K::MEM; o.val = pb.addr; o.bit = pb.bit; o.inv = inv; return true; }
	size_t dot = t.rfind('.');
	if (dot != std::string::npos && dot + 2 == t.size() && isdigit((unsigned char)t[dot + 1])) {
		o.kind = K::BIT; o.bit = t[dot + 1] - '0'; o.inv = inv;
		if (!parse_bitbase(t.substr(0, dot), o)) { err = "bad bit base " + s; return false; }
		return true;
	}
	if (inv) { err = "bad inverted operand " + s; return false; }
	auto r8 = k_r8.find(s);
	if (r8 != k_r8.end()) { o.kind = K::R8; o.reg = r8->second.first; o.rssdep = r8->second.second; return true; }
	auto r16 = k_r16.find(s);
	if (r16 != k_r16.end()) { o.kind = K::R16; o.reg = r16->second.first; o.rssdep = r16->second.second; return true; }
	if (s == "SP") { o.kind = K::SP; return true; }
	if (s == "ALT") { o.kind = K::ALT; return true; }
	if (s.size() == 3 && s[0] == 'R' && s[1] == 'B' && isdigit((unsigned char)s[2])) { o.kind = K::RB; o.val = s[2] - '0'; return true; }
	if (parse_num(s, v, &hex)) {
		if (hex) { o.kind = K::MEM; o.val = v & 0xffff; }
		else { o.kind = K::IMM; o.val = v; }       // shift counts etc.
		return true;
	}
	bool w = false;
	int a = sfr_addr(s, &w);
	if (a >= 0) { o.kind = K::MEM; o.val = a; o.word = w; return true; }
	err = "unknown operand " + s;
	return false;
}

} // namespace

int sfr_addr(const std::string &name, bool *word) {
	if (name == "PSW" || name == "PSWL") { if (word) *word = name == "PSW"; return 0xfffe; }
	if (name == "PSWH") { if (word) *word = false; return 0xffff; }
	for (auto &e : k_sfr)
		if (name == e.name) { if (word) *word = e.size == 2; return e.addr; }
	return -1;
}

Insn decode(uint16_t pc, const uint8_t *b) {
	Insn in;
	in.pc = pc;
	std::vector<u8> mem(b, b + 8);
	upd78312_disassembler d;
	util::disasm_interface::data_buffer buf{&mem, pc};
	std::ostringstream ss;
	u32 r = static_cast<util::disasm_interface &>(d).disassemble(ss, pc, buf, buf);
	in.len = r & 0xffff;
	memcpy(in.bytes, b, 8);
	in.text = ss.str();
	std::string t = in.text;
	size_t sp = t.find(' ');
	in.mn = t.substr(0, sp);
	std::string ops = sp == std::string::npos ? "" : t.substr(t.find_first_not_of(' ', sp));
	if (sp == std::string::npos || t.find_first_not_of(' ', sp) == std::string::npos) ops.clear();
	if (in.mn == "DB" || !(r & util::disasm_interface::SUPPORTED)) { in.err = "illegal opcode"; return in; }
	std::vector<std::string> parts;
	if (!ops.empty()) {
		std::string cur;
		int depth = 0;
		for (char c : ops) {
			if (c == '[') depth++;
			if (c == ']') depth--;
			if (c == ',' && depth == 0) { parts.push_back(cur); cur.clear(); } else if (c != ' ') cur += c;
		}
		parts.push_back(cur);
	}
	if (in.mn == "PUSH" || in.mn == "POP" || in.mn == "PUSHU" || in.mn == "POPU") {
		Opnd o; o.kind = K::LIST;
		for (auto &p : parts) {
			auto r16 = k_r16.find(p);
			if (p == "PSW") o.val |= 0x100;
			else if (r16 != k_r16.end() && !r16->second.second) o.val |= 1u << r16->second.first;
			else if (r16 != k_r16.end()) o.val |= 1u << r16->second.first;   // AX/BC in lists: assume RP0/RP1
			else { in.err = "bad register list " + p; return in; }
		}
		in.op.push_back(o);
		in.ok = true;
		return in;
	}
	for (auto &p : parts) {
		Opnd o;
		if (!parse_operand(in.mn, p, o, in.err)) return in;
		in.op.push_back(o);
	}
	in.ok = true;
	return in;
}

} // namespace upd78k3
