/* Copyright (C) 2026 Sascha Ittner */
/* SPDX-License-Identifier: GPL-3.0-or-later */
// dasm78k3: dump uPD78312 disassembly for every address of a 64 KiB image.
// Output: one line per address: ADDR LEN FLAGS TEXT (hex, tab separated).
// Usage: dasm78k3 image.bin [base_hex]
#include "mame/emu.h"
#include "mame/upd78k3d.h"
#include <fstream>
#include <iostream>
#include <sstream>
#include <iterator>

int main(int argc, char **argv) {
	if (argc < 2) { fprintf(stderr, "usage: %s image.bin [base_hex]\n", argv[0]); return 1; }
	std::ifstream f(argv[1], std::ios::binary);
	std::vector<u8> mem((std::istreambuf_iterator<char>(f)), {});
	offs_t base = argc > 2 ? strtoul(argv[2], nullptr, 16) : 0;
	upd78312_disassembler d;
	util::disasm_interface::data_buffer buf{&mem, base};
	for (size_t i = 0; i < mem.size(); i++) {
		std::ostringstream s;
		offs_t pc = base + i;
		u32 r = static_cast<util::disasm_interface &>(d).disassemble(s, pc, buf, buf);
		printf("%04X\t%u\t%X\t%s\n", pc, r & 0xffff, r >> 28, s.str().c_str());
	}
}
