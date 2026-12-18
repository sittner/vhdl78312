<!-- Copyright (C) 2026 Sascha Ittner -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# MAME µPD78K disassembler (vendored)

Files `mame/upd78k*.{cpp,h}` are from https://github.com/mamedev/mame `src/devices/cpu/upd78k/`
(BSD-3-Clause, copyright AJR). `mame/emu.h` is a local shim. Local changes (all four to be offered upstream after the repository split; three are marked `local fix` in the source):
- `upd78k3d.cpp` lines 440/444 use `s_rp_names[]` instead of passing an int to `%s`.
- `s_bcond[]`: opcodes 86/87 are **BP/BN**, not BN/BP. In every other pair the odd opcode is the "flag set" branch (81 BZ, 83 BC, 85 BV), ASL's `code78k3.c` uses BN=87/BP=86, and the instruction tests on the real chip agree with this decoding (`fw/itest`: the conditional branches with random PSW values).
- `dasm_05xx`: `05 C9` is **DECW SP** and `05 C8` INCW SP; MAME tested bit 4 instead of bit 0 (found on the real chip by the instruction tests, `fw/itest`).
- `dasm_08xx`: `08 80-87` / `90-97` are **SET1 / CLR1 saddr.bit**, as for the sfr forms; MAME decoded the first as BF / BT, which are `08 A0-B7` (real chip, `fw/itest`).
