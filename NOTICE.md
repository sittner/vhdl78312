<!-- Copyright (C) 2026 Sascha Ittner -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Notice: licences and third-party parts of the µPD78312 repository

Copyright (C) 2026 Sascha Ittner.

| What | Licence | Text |
|---|---|---|
| Our code: VHDL, C, C++, Python, shell, Tcl, assembly, make files; our data (tests, expected results, the chip's stored results, tables) | GPL-3.0-or-later | `LICENSE`, `LICENSES/GPL-3.0-or-later.txt` |
| Our documents: `docs/`, the README files | CC-BY-SA-4.0 | `LICENSES/CC-BY-SA-4.0.txt` |
| MAME's 78K/3 disassembler (below) | BSD-3-Clause | `LICENSES/BSD-3-Clause.txt` and the files' own headers |

Every source file of ours carries its copyright line and an `SPDX-License-Identifier` line. The files that carry no
header (data a check reads byte for byte, records written by our tools, the third-party files) are listed with their
licence in `REUSE.toml`. `model/tools/headers.py check` (`make check-headers`) checks both.

## Third-party parts

### MAME's 78K/3 disassembler
- **Where:** `model/tools/dasm78k3/mame/upd78k3d.cpp`, `upd78k3d.h`, `upd78kd.cpp`, `upd78kd.h` (vendored copies).
- **Origin:** MAME, https://github.com/mamedev/mame, `src/devices/cpu/upd78k/`. `upd78k3d.h`, `upd78kd.cpp` and
  `upd78kd.h` are byte for byte the files of upstream commit 701cae983fdc844788fb9f6b2a2a85100128d927; `upd78k3d.cpp` is
  that file with the four changes below.
- **Licence:** BSD-3-Clause, as each file's header states (`license:BSD-3-Clause`, `copyright-holders:AJR`).
- **What we changed** (in `upd78k3d.cpp`; three of the four lines are marked `local fix`; `model/tools/dasm78k3/README.md`):
  1. `MOVW rp1,!addr16` / `MOVW !addr16,rp1`: the register name taken from `s_rp_names[]` (an int was passed to `%s`).
  2. Opcodes 86 / 87 are BP / BN (MAME had them swapped).
  3. `05 C9` is DECW SP and `05 C8` INCW SP (MAME tested bit 4 instead of bit 0).
  4. `08 80-87` / `90-97` are SET1 / CLR1 saddr.bit (MAME decoded them as BF / BT).
- **Ours beside it:** `model/tools/dasm78k3/mame/emu.h` (a small stand-in for MAME's `emu.h` so that the files build
  alone) and `model/tools/dasm78k3/main.cpp`.
- **Where it is used:** the emulator's CPU (`model/emu/decode.cpp` reads the disassembler's text; the emulator's
  program links these files), the assembler check `model/tools/aslcheck.py` and the dump tool `build/dasm78k3`.

### ASL, the macro assembler AS
- **Where:** `asm/asl-current`, a submodule (our fork of ASL with the 78K/3 changes listed in that fork's history).
- **Licence:** as stated in its own files: `COPYING` (the GNU General Public License version 2) and, on its source
  files, `SPDX-License-Identifier: GPL-2.0-only OR GPL-3.0-only`.
- **How it is used:** a build tool. It assembles our test programs and monitor (`fw/itest`, `fw/periph`, `fw/remon`,
  `hdl/upd78312/tb`); none of its source is compiled into our programs or into a bitstream.

## What is not in this repository, and why
- **No mask ROM image of a chip.** A µPD78312's mask ROM holds its user's program, which is not ours. The benches,
  gates and emulator runs from reset load the test ROM instead, an image of our own built from `fw/irom-test/irom.asm`
  (the vectors' hand-over to the external memory); the tests that called routines of the measured chip's program are
  not part of this repository.
- **NEC's manuals.** They are NEC's documents. Our documents cite them by title and page; the instruction timing table
  (`docs/upd78312/timing_part*.csv`) and the SFR table (`fw/periph/sfr_manual.tsv`) are our tables of the manual's
  numbers, with the pages cited.
- **The bench's captures** that are not needed by a check or a statement of the documents (the stored results that are
  needed are in `fw/itest/results` and `fw/periph/results`, the captures in `fw/captures`).
