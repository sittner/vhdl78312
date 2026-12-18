/* Copyright (C) 2026 Sascha Ittner */
/* SPDX-License-Identifier: GPL-3.0-or-later */
// Minimal shim replacing MAME's emu.h so the uPD78K disassemblers build standalone.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstdarg>
#include <ostream>
#include <string>
#include <vector>

typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;
typedef int8_t s8; typedef int16_t s16; typedef int32_t s32;
typedef u32 offs_t;

template <typename T> constexpr bool BIT(T x, int n) { return (x >> n) & 1; }

namespace util {
inline std::string string_format(const char *fmt, ...) {
	char buf[512]; va_list ap; va_start(ap, fmt); vsnprintf(buf, sizeof buf, fmt, ap); va_end(ap); return buf;
}
inline std::string string_format(const char *fmt, const std::string &s) { return string_format(fmt, s.c_str()); }
template <typename... A> inline void stream_format(std::ostream &os, const char *fmt, A... a);
inline const char *fmtarg(const std::string &s) { return s.c_str(); }
template <typename T> inline T fmtarg(T v) { return v; }
template <typename... A> inline void stream_format(std::ostream &os, const char *fmt, A... a) {
	char buf[512]; snprintf(buf, sizeof buf, fmt, fmtarg(a)...); os << buf;
}

class disasm_interface {
public:
	enum : u32 { LENGTHMASK = 0x0000ffff, FLAGS_MASK = 0xf0000000,
		STEP_OUT = 0x20000000, STEP_OVER = 0x10000000, STEP_COND = 0x40000000,
		SUPPORTED = 0x80000000 };
	class data_buffer {
	public:
		const std::vector<u8> *mem; offs_t base;
		u8 r8(offs_t pc) const { offs_t i = pc - base; return i < mem->size() ? (*mem)[i] : 0xff; }
		u16 r16(offs_t pc) const { return r8(pc) | (r8(pc + 1) << 8); }
	};
	virtual ~disasm_interface() = default;
	virtual u32 opcode_alignment() const = 0;
	virtual offs_t disassemble(std::ostream &stream, offs_t pc, const data_buffer &opcodes, const data_buffer &params) = 0;
};
}
