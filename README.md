<!-- Copyright (C) 2026 Sascha Ittner -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# µPD78312: a VHDL core, its machine and its emulator CPU

NEC's µPD78312 (78K/3 family) rebuilt from NEC's documents and checked against measurements of the chip:

- `hdl/upd78312/`: the core in VHDL (bus unit, sequencer, interrupt controller, the peripherals: serial interface,
  ports, timers, A/D), its micro-program as tables, its test benches and gates; `machine/` the chip as a Python state
  machine, `seqmodel/` the sequencer's model.
- `model/emu/`: the emulator's CPU in C++ (fast and cycle mode), with the decoder built on MAME's disassembler.
- `fw/itest/`, `fw/periph/`: the instruction tests and the peripheral test programs with the chip's stored results.
- `fw/remon/`: the monitor through which the chip was measured; `fw/irom-test/`: the test ROM, the internal mask ROM
  image of our own that every run from reset loads.
- `asm/test78k3/`: the encoding tests of our ASL patches; `asm/asl-current/`: ASL with those patches.
- `model/tools/dasm78k3/`: MAME's 78K/3 disassembler (five vendored files, the upstream commit recorded) and our driver.
- `docs/upd78312/`: the CPU's documents (`cpu.md` first); `docs/upd78312/test-board.md`: the board the chip was
  measured on; `docs/checks.md`: the checks and when to run them.

## Origin

This core was started for an FPGA clone of the Roland D-550. That project lives in the repository
[vhla-synth](https://github.com/sittner/vhla-synth), which uses this core as a submodule.

## What is not in it, and why

No mask ROM image of a chip: a µPD78312's mask ROM holds its user's program, and that program is not ours. The
benches, gates and emulator runs from reset load the test ROM (`fw/irom-test/README.md`), which `make` assembles from
our own source. NEC's manuals are not here either; our documents and tables cite them by title and page. The raw bench
captures are not in git. No system around the CPU: the tools that can run the monitor in an emulator
(`fw/remon/remon.py --emu`, parts of `fw/itest` and `fw/periph`) run it in a superproject's system emulator, which
this repository does not hold (`model/tools/cpuroot.py`); no check of this repository needs one.

## What to bring

GNU make, Python 3 (3.11 or later) with numpy, a C++17 compiler (g++), GHDL with its mcode and GCC back ends (`ghdl`,
`ghdl-gcc`; the CPU's gates were run with GHDL 5.0.1), and Verilator for the lint alone (`check-hdl-cpu-lint`).

The chip's function-test data is in the tree (`fw/itest/results/chip_2026-11-14/`: the packed instruction tests as
they ran on a real µPD78312 through the monitor, and the chip's results), so the function-test gate runs as it is. The
checks that compare with the chip's bus read the stored bench captures, which are not in git, at the places
`model/tools/need.py`'s table `INPUTS` names (`docs/checks.md`, "Inputs outside the tree"); `fw/itest/README.md` and
`docs/upd78312/test-board.md` describe how they are taken. Without them those checks end with
`SKIP <target>: needs ...`.

## First commands

    git submodule update --init           # ASL, our fork (asm/asl-current)
    cp asm/asl-current/Makefile.def.tmpl asm/asl-current/Makefile.def   # ASL's build settings (cc -O3; edit if needed)
    make -C asm/asl-current asl p2bin     # the patched assembler, once (about a minute)
    make check-asl                        # its 78K/3 encodings against MAME's disassembler
    make check-upd78312-pkg               # the core's tables = the generator's output from the micro-program
    make check-hdl-cpu-gate2              # the VHDL core runs the manual's instructions (GHDL, under a minute)
    make check-level2                     # every level-2 line; a line whose input is missing says NOT RUN

## Licence

Copyright (C) 2026 Sascha Ittner. The code and the data of this repository are under the GNU General Public License,
version 3 or any later version (`LICENSE`); the documents (`docs/`, the README files) are under Creative Commons
Attribution-ShareAlike 4.0 (`LICENSES/CC-BY-SA-4.0.txt`). MAME's 78K/3 disassembler in `model/tools/dasm78k3/mame` is
under BSD-3-Clause, and ASL (`asm/asl-current`, a submodule) under its own licence; `NOTICE.md` lists each third-party
part, its licence and what we changed, and `REUSE.toml` the files that carry no header of their own.
