# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
# The CPU repository's part of the Makefile: the generic uPD78312 (the core, its peripherals, the emulator's
# CPU, the Python machine, their tests) and what every part uses (the output places, the need lines, the
# level-2 aggregate, the public-tree checks, the assembler). Included first by each top Makefile; it names no
# file of a superproject's part or of the private one.

.DELETE_ON_ERROR:

# the CPU tree's root: every path of this part's sources goes through it. `.` in the CPU repository; a superproject
# (a repository that holds this one as a submodule) sets it to the submodule's folder before it includes this part.
# Build products, the inputs (docs/checks.md) and scratch stay in the folder make runs in (the work tree). Programs
# get both places from the environment (model/tools/cpuroot.py: CPU_ROOT, CPU_WORK)
CPU ?= .
export CPU_ROOT := $(abspath $(CPU))
export CPU_WORK := $(CURDIR)

# every recipe's scratch (Python's tempfile, mktemp, ghdl's temporary files) under build/tmp, not in /tmp: /tmp is a
# small tmpfs on some machines. Vivado's runs set their own TMPDIR (VIVADO_TMP below)
export TMPDIR := $(CURDIR)/build/tmp
$(shell mkdir -p build/tmp)

# where the bitstream builds and board runs write their large outputs (the bitstreams, Vivado's reports and logs,
# the captures) and where Vivado keeps its temporary files: under build/ by default. A machine with a disk for
# large data sets its own places in the untracked file local.mk beside this one (OUT_ROOT = /path/to/disk, VIVADO_TMP =
# /path/to/disk/tmp); it is read when it exists (LOCAL_MK=/dev/null reads none: check-live-paths, check-need-lines judge
# the public tree)
LOCAL_MK ?= local.mk
-include $(LOCAL_MK)
OUT_ROOT   ?= $(CURDIR)/build/out
VIVADO_TMP ?= $(CURDIR)/build/tmp
export VIVADO_TMP
# the output folder exists, or is made when it is the default under build/ (a folder set in local.mk that is missing,
# such as a link a worktree lacks, stops the build: in a worktree make wt-setup)
OUT_READY = test -d $(OUT_ROOT) || { test "$(OUT_ROOT)" = "$(CURDIR)/build/out" && mkdir -p $(OUT_ROOT); } || { echo "$@: the output folder $(OUT_ROOT) is missing (local.mk; in a worktree: make wt-setup)"; exit 1; }

CXXFLAGS ?= -O2 -std=c++17 -Wall -Wno-unused

# the test ROM (fw/irom-test/README.md): the internal mask ROM image every bench, gate and emulator run from reset loads,
# assembled from our own source (the vectors' hand-over to the external memory at 2000H). TROM names the image the
# programs load (model/tools/cpuroot.py irom, through CPU_IROM); a superproject may set it to another image
TROM ?= build/irom-test/irom.bin
export CPU_IROM = $(abspath $(TROM))
build/irom-test/irom.bin: $(CPU)/fw/irom-test/irom.asm $(CPU)/model/tools/aslcheck.py build/dasm78k3
	@mkdir -p build/irom-test
	$(ASL) -q -L -i $(ASLINC) -olist build/irom-test/irom.lst -o build/irom-test/irom.p $<
	$(P2BIN) -q build/irom-test/irom.p $@ -r '$$0-$$1fff' -l 255
	python3 $(CPU)/model/tools/aslcheck.py $@ build/irom-test/irom.lst

build/dasm78k3: $(CPU)/model/tools/dasm78k3/main.cpp $(wildcard $(CPU)/model/tools/dasm78k3/mame/*)
	@mkdir -p build
	$(CXX) $(CXXFLAGS) -I$(CPU)/model/tools/dasm78k3/mame -include emu.h -o $@ $(CPU)/model/tools/dasm78k3/main.cpp $(CPU)/model/tools/dasm78k3/mame/upd78kd.cpp $(CPU)/model/tools/dasm78k3/mame/upd78k3d.cpp

clean:
	rm -rf build
.PHONY: clean

# ---- inputs outside the public tree (docs/checks.md "Inputs outside the public tree"; model/tools/need.py). A check that
# needs one (your own ROM dumps, stored captures, the chip data in the main checkout's build/itest, a
# submodule) names it in NEED_<target> and takes need/<target> as its FIRST prerequisite: when one is missing the check
# ends before anything is built from it, with one line "SKIP <target>: needs <what> (<where it comes from>)" and exit
# status 77 (make reports "Error 77"; the level-2 aggregate check-level2 counts it as "not run", never as a pass).
# Python tools see the recipe's target as $NEED_TARGET (need.need() in a tool prints the same line).
export NEED_TARGET = $@
need/%:
	@python3 model/tools/need.py $* $(NEED_$*)
# the inputs, by kind (every one of class chip: a measurement of a real uPD78312)
CHIP_ITEST = $(or $(WT_MAIN),$(CURDIR))/build/itest

# ---- the level-2 merge set (docs/checks.md "Level 2", one line per row): make check-level2 runs every line (or
# LINES="boot vol" those), one target after the other, and prints PASS / NOT RUN / FAIL with the time of each
# (model/tools/level2.py; logs in build/level2/). The conditional targets of a row are its lines too.
L2_LINES    = live split headers public-machine asm cpu
L2_live     = check-live-paths check-need-lines check-public-imports
L2_split    = check-split-map
L2_headers  = check-headers
L2_public-machine = check-public-machine
L2_asm      = check-asl
L2_cpu      = check-upd78312-pkg check-hdl-cpu-quick
check-level2:
	@python3 model/tools/level2.py $(foreach l,$(or $(LINES),$(L2_LINES)),$(l)=$(subst $(eval) ,$(comma),$(strip $(L2_$(l)))))
.PHONY: check-level2
# the live set's check (docs/checks.md level 2; model/tools/livepaths.py): every path a live target (make -n -B over
# every target) or a script it reaches names exists, and docs/checks.md names no target that does not; nothing
# private, seconds. `livepaths.py dead DIR` lists what nothing live reads
check-live-paths:
	python3 model/tools/livepaths.py check
.PHONY: check-live-paths
# the need lines of the public targets (docs/checks.md "Inputs outside the public tree"; livepaths.py needs): for every
# target docs/checks.md names, each path outside the public tree that its tree's recipes, its prerequisites, the
# programs its recipes run or the C / C++ sources of the programs it builds name is in a need line of that tree, and
# need/<target> is the first prerequisite of every target that has one; nothing private, seconds. The planted fault:
# make check-need-lines NEED_PLANT=NEED_check-fw= (a need line taken away) must fail
check-need-lines:
	python3 model/tools/livepaths.py needs $(NEED_PLANT)
.PHONY: check-need-lines
# the imports of the public trees (livepaths.py imports; docs/checks.md level 2): no public program (map side cpu, clone,
# both) imports or runs a private one, no program of the CPU repository one of the side clone; in a tree without the
# private files also no import that resolves to nothing there. Seconds, nothing private. The self-test plants an
# import of a private module, of a module of the side clone from a CPU file and a run of a private script
check-public-imports:
	python3 model/tools/livepaths.py imports --selftest
	python3 model/tools/livepaths.py imports
.PHONY: check-public-imports

# the split map as data (the rules model/tools/splitmap.py reads): every tracked path is placed
# on one side (cpu, clone, both, fork, private) by exactly one rule (or one override), no rule is stale; seconds,
# nothing private
check-split-map:
	python3 model/tools/splitmap.py selftest
	python3 model/tools/splitmap.py check
.PHONY: check-split-map
# the licence headers (model/tools/headers.py; REUSE.toml, pub/*/NOTICE.md): every public source file of ours carries
# its copyright and SPDX-License-Identifier lines (the generated sources from their generators), every other public file
# is listed in REUSE.toml, no listed path is stale; seconds, nothing private. headers.py apply writes the headers
check-headers:
	python3 model/tools/headers.py selftest
	python3 model/tools/headers.py check
.PHONY: check-headers
# the public set's text (model/tools/pubscan.py): the operator's machines and person, private places, project
# shorthand, factory data by file name, in the CPU side's files a product named (class product); a hit not in
# docs/public-text-rest.txt fails; seconds, nothing private
check-public-text:
	python3 model/tools/pubscan.py selftest
	python3 model/tools/pubscan.py check
.PHONY: check-public-text
# one class alone, so that a class brought to its rest can be a level-2 line before the others are done (the class
# machine since the publication edit's first piece: L2_public-machine); the same scan and rest list as above
check-public-machine:
	python3 model/tools/pubscan.py selftest
	python3 model/tools/pubscan.py check --class machine
.PHONY: check-public-machine

# 78K/3 code: ASL (cpu 78310), then cross-checked against MAME's disassembler
# the vendored, patched ASL (asm/asl-current, build it with its own Makefile: make -C asm/asl-current asl p2bin) if it is built,
# else the installed one; stock ASL 1.42 has several 78K/3 encoding errors (asm/test78k3, model/tools/aslcheck.py) that
# aslcheck rejects
ASL     ?= $(if $(wildcard $(CPU)/asm/asl-current/asl),$(CPU)/asm/asl-current/asl,asl)
P2BIN   ?= $(if $(wildcard $(CPU)/asm/asl-current/p2bin),$(CPU)/asm/asl-current/p2bin,p2bin)
# the vendored include directory too: its reg78310.inc has NEC's names that stock ASL lacks (EXIC0-2, the word names, UF)
ASLINC  ?= $(if $(wildcard $(CPU)/asm/asl-current/include/reg78310.inc),$(CPU)/asm/asl-current/include,/usr/local/include/asl)

# assembler self-test: register operands of every 78K/3 register-pair form against MAME's disassembler
check-asl: $(CPU)/asm/test78k3/regs.asm $(CPU)/model/tools/aslcheck.py build/dasm78k3
	@mkdir -p build/asltest
	$(ASL) -q -L -olist build/asltest/regs.lst -o build/asltest/regs.p $<
	$(P2BIN) -q build/asltest/regs.p build/asltest/regs.bin -r '$$0-$$ffff' -l 0
	python3 $(CPU)/model/tools/aslcheck.py build/asltest/regs.bin build/asltest/regs.lst
	$(ASL) -q -L -olist build/asltest/expr.lst -o build/asltest/expr.p $(CPU)/asm/test78k3/expr.asm
	$(P2BIN) -q build/asltest/expr.p build/asltest/expr.bin -r '$$2000-$$2008' -l 0
	@python3 -c "import sys; b = open('build/asltest/expr.bin', 'rb').read().hex(' '); e = open('$(CPU)/asm/test78k3/expr.expect').read().strip(); \
		print('expressions: ' + b); sys.exit(0 if b == e else 'expected ' + e)"
	$(ASL) -q -L -i $(ASLINC) -olist build/asltest/forms.lst -o build/asltest/forms.p $(CPU)/asm/test78k3/forms.asm
	$(P2BIN) -q build/asltest/forms.p build/asltest/forms.bin -r '$$2000-$$202f' -l 0
	@python3 -c "import sys; b = open('build/asltest/forms.bin', 'rb').read().hex(' '); e = open('$(CPU)/asm/test78k3/forms.expect').read().strip(); \
		print('forms: ' + b); sys.exit(0 if b == e else 'expected ' + e)"
	$(ASL) -q -L -olist build/asltest/phase.lst -o build/asltest/phase.p $(CPU)/asm/test78k3/phase.asm
	$(P2BIN) -q build/asltest/phase.p build/asltest/phase0.bin -r '$$0-$$6' -l 0
	$(P2BIN) -q build/asltest/phase.p build/asltest/phase1.bin -r '$$c000-$$c002' -l 0
	$(P2BIN) -q build/asltest/phase.p build/asltest/phase2.bin -r '$$10000-$$10004' -l 0
	@python3 -c "import sys; b = '\n'.join(open('build/asltest/phase%d.bin' % i, 'rb').read().hex(' ') for i in range(3)); \
		e = open('$(CPU)/asm/test78k3/phase.expect').read().strip(); print('phase: ' + b.replace('\n', ' | ')); sys.exit(0 if b == e else 'expected ' + e)"
	@for f in phase_ovf1 phase_ovf2; do if $(ASL) -q -o build/asltest/$$f.p $(CPU)/asm/test78k3/$$f.asm > /dev/null 2>&1; \
		then echo "$$f.asm assembled, but must not"; exit 1; else echo "$$f: rejected, as it must be"; fi; done
	@# the uPD78312A-only forms (NEC IEU-1265D Table 1-2): the uPD78312's own forms assemble to their bytes and pass
	@# aslcheck; each A form (asm/test78k3/aform_fail.txt, one per line) is refused with the assembler's own message;
	@# aslcheck's selftest: its A-form rule flags the A bytes, and the plant (the rule off) misses them (MAME decodes them)
	$(ASL) -q -L -i $(ASLINC) -olist build/asltest/aforms.lst -o build/asltest/aforms.p $(CPU)/asm/test78k3/aforms.asm
	$(P2BIN) -q build/asltest/aforms.p build/asltest/aforms.bin -r '$$2000-$$2027' -l 0
	@python3 -c "import sys; b = open('build/asltest/aforms.bin', 'rb').read().hex(' '); e = open('$(CPU)/asm/test78k3/aforms.expect').read().strip(); \
		print('aforms: ' + b); sys.exit(0 if b == e else 'expected ' + e)"
	python3 $(CPU)/model/tools/aslcheck.py build/asltest/aforms.bin build/asltest/aforms.lst --base 0x2000
	@n=0; while IFS= read -r l; do case "$$l" in ''|'#'*) continue;; esac; n=$$((n + 1)); \
		printf '\tcpu 78310\n\torg 2000h\n\t%s\n' "$$l" > build/asltest/aform_fail.asm; rm -f build/asltest/aform_fail.p; \
		if $(ASL) -q -o build/asltest/aform_fail.p build/asltest/aform_fail.asm > build/asltest/aform_fail.out 2>&1; \
		then echo "aform_fail: '$$l' assembled, but must not"; exit 1; fi; \
		grep -q 'uPD78312A-only' build/asltest/aform_fail.out || { echo "aform_fail: '$$l' refused, but not by the A-form message:"; cat build/asltest/aform_fail.out; exit 1; }; \
		done < $(CPU)/asm/test78k3/aform_fail.txt; echo "aform_fail: $$n uPD78312A-only forms refused with the A-form message, as they must be"
	python3 $(CPU)/model/tools/aslcheck.py --selftest
.PHONY: check-asl

# reverse-engineering monitor EPROM (fw/remon/README.md); check-remon runs every command in the emulator
build/remon/remon.bin: $(CPU)/fw/remon/remon.asm $(CPU)/model/tools/aslcheck.py build/dasm78k3
	@mkdir -p build/remon
	$(ASL) -q -L -i $(ASLINC) -olist build/remon/remon.lst -o build/remon/remon.p $<
	$(P2BIN) -q build/remon/remon.p $@ -r '$$0-$$ffff' -l 0
	python3 $(CPU)/model/tools/aslcheck.py $@ build/remon/remon.lst
# routines loaded through the monitor (work RAM C000): the image of the first 192 bytes
# the reset-phase test image: a full EPROM image like the monitor
build/remon/rstphase.bin: $(CPU)/fw/remon/rstphase.asm $(CPU)/model/tools/aslcheck.py build/dasm78k3
	@mkdir -p build/remon
	$(ASL) -q -L -i $(ASLINC) -olist build/remon/rstphase.lst -o build/remon/rstphase.p $<
	$(P2BIN) -q build/remon/rstphase.p $@ -r '$$0-$$ffff' -l 0
	python3 $(CPU)/model/tools/aslcheck.py $@ build/remon/rstphase.lst
build/remon/%.bin: $(CPU)/fw/remon/prog/%.asm $(CPU)/model/tools/aslcheck.py build/dasm78k3
	@mkdir -p build/remon
	$(ASL) -q -L -i $(ASLINC) -olist build/remon/$*.lst -o build/remon/$*.p $<
	$(P2BIN) -q build/remon/$*.p build/remon/$*_full.bin -r '$$0-$$ffff' -l 0
	python3 $(CPU)/model/tools/aslcheck.py build/remon/$*_full.bin build/remon/$*.lst
	$(P2BIN) -q build/remon/$*.p $@ -r '$$c000-$$c0bf' -l 0
# The bench capture tool's parts that need no bench (spike mark, pod / analog skew, the guard against writing over
# a capture), on a made-up record. The bench itself: `python3 model/tools/benchhost.py check`.
.PHONY: check-cpubus
check-cpubus:
	python3 $(CPU)/model/tools/cpubus.py selftest

# r1's image for gate 1: the 2100H page as r1's captures fetched it over r2's image (chip data in, so only after the
# gate's need line has passed)
build/itest/rstphase_r1.bin: $(CPU)/hdl/upd78312/tools/r1image.py
	python3 $(CPU)/hdl/upd78312/tools/r1image.py

# the core's register classes: the bus unit, the interrupt controller and the sequencer as
# register classes (no time, no list edits outside the clocked rule, every state element declared with its width);
# the self-test plants a look-ahead and a retroactive pop and requires both to be found
# the micro-program as tables: the decode from opcode bytes and the micro-word encoding, generated
build/hdl/ucode_decode.txt build/hdl/ucode_words.txt build/hdl/ucode_rom.txt: $(CPU)/hdl/upd78312/machine/ucode.py $(CPU)/hdl/upd78312/machine/m3.py $(CPU)/hdl/upd78312/machine/m2.py $(CPU)/hdl/upd78312/machine/m1.py build/hdl/decode_ref.txt
	mkdir -p build/hdl
	python3 $(CPU)/hdl/upd78312/machine/ucode.py decode > build/hdl/ucode_decode.txt
	python3 $(CPU)/hdl/upd78312/machine/ucode.py words > build/hdl/ucode_words.txt
	python3 $(CPU)/hdl/upd78312/machine/ucode.py rom > build/hdl/ucode_rom.txt.new && mv build/hdl/ucode_rom.txt.new build/hdl/ucode_rom.txt
.PHONY: ucode
ucode: build/hdl/ucode_decode.txt build/hdl/ucode_words.txt build/hdl/ucode_rom.txt

.PHONY: check-machine-structure
check-machine-structure:
	python3 $(CPU)/hdl/upd78312/machine/structure.py selftest
	python3 $(CPU)/hdl/upd78312/machine/structure.py check

build/emu/sfr_names.inc: $(CPU)/model/emu/gen_sfr_names.py $(CPU)/model/tools/dasm78k3/mame/upd78k3d.cpp
	@mkdir -p build/emu
	python3 $^ $@
build/emu/timing_table.inc: $(CPU)/model/emu/gen_timing.py $(CPU)/docs/upd78312/timing_part1.csv $(CPU)/docs/upd78312/timing_part2.csv
	@mkdir -p build/emu
	python3 $^ $@
# the CPU's external interrupt inputs on their own (model/emu/extint.h; model/tools/extint/extint_test.cpp):
#   check-emu-extint      the rules (pulse widths and phases on INTE0, INTM's edge selection on all four inputs, NMI's
#                         entry, nesting and RETI; fast and cycle mode), the q54 captures' pulses on INTE2 through the
#                         remover (204 / 205 made / not made, the one the CPU machine's rule misses too). Seconds once
#                         build/extint/q54_pulses.txt is made (about 2.5 minutes: the 205 analog records decoded)
#   check-emu-extint-plants  (once, when the check changes: docs/checks.md rule 3) the plant (one sample decides,
#                         EXTINT_PLANT_ONE_SAMPLE) must fail the q54 check by its diagnostic
EXTINT_SRC = $(CPU)/model/tools/extint/extint_test.cpp $(CPU)/model/emu/cpu78k3.cpp $(CPU)/model/emu/cpu78k3_cycle.cpp $(CPU)/model/emu/decode.cpp \
             $(CPU)/model/tools/dasm78k3/mame/upd78kd.cpp $(CPU)/model/tools/dasm78k3/mame/upd78k3d.cpp
build/extint_test: $(EXTINT_SRC) $(CPU)/model/emu/*.h build/emu/sfr_names.inc build/emu/timing_table.inc
	$(CXX) $(CXXFLAGS) -I$(CPU)/model/emu -I$(CPU)/model/tools/dasm78k3/mame -Ibuild/emu -include emu.h -o $@ $(EXTINT_SRC)
build/extint_test-plant: $(EXTINT_SRC) $(CPU)/model/emu/*.h build/emu/sfr_names.inc build/emu/timing_table.inc
	$(CXX) $(CXXFLAGS) -DEXTINT_PLANT_ONE_SAMPLE -I$(CPU)/model/emu -I$(CPU)/model/tools/dasm78k3/mame -Ibuild/emu -include emu.h -o $@ $(EXTINT_SRC)
build/extint/q54_pulses.txt: $(CPU)/model/tools/extint/q54pulses.py $(CPU)/hdl/upd78312/machine/inte2.py $(CPU)/model/tools/cpubus.py
	@mkdir -p build/extint
	python3 $(CPU)/model/tools/extint/q54pulses.py $@
# the q54 part reads the chip's 205 INTE2 captures (model/tools/extint/q54pulses.py): without them it says SKIP and the
# rules part still runs
N_Q54 = $(addprefix assets/cpubus_bench_2026-11-28d/,inte2_h inte2_hb inte2_l)
check-emu-extint: build/extint_test
	build/extint_test rules
	@if python3 model/tools/need.py check-emu-extint $(N_Q54); then $(MAKE) -s build/extint/q54_pulses.txt && \
	  build/extint_test q54 build/extint/q54_pulses.txt; else test $$? -eq 77; fi
NEED_check-emu-extint-plants = $(N_Q54)
check-emu-extint-plants: need/check-emu-extint-plants build/extint_test-plant build/extint/q54_pulses.txt
	@build/extint_test-plant q54 build/extint/q54_pulses.txt > build/extint/plant.txt; rc=$$?; \
	  if [ $$rc -ne 0 ] && grep -q "FAIL q54: 204 of 205" build/extint/plant.txt; \
	  then echo "plant one-sample: caught by its expected diagnostic (the q54 check)"; \
	  else cat build/extint/plant.txt; echo "plant one-sample: NOT CAUGHT by its expected diagnostic (exit $$rc)"; exit 1; fi
.PHONY: check-emu-extint check-emu-extint-plants
build/sertx_test: $(CPU)/model/tools/sertx/sertx_test.cpp $(CPU)/model/emu/sertx.h
	@mkdir -p build
	$(CXX) $(CXXFLAGS) -o $@ $<
# ---- uPD78312 core designed from the documents (hdl/upd78312/README.md) ------------------------------------------
# the tables: the committed package hdl/upd78312/rtl/upd78312_tab_pkg.vhd (written by tools/gen_core.py from
# build/hdl/ucode_rom.txt, make ucode: write-chip-pkgs, check-upd78312-pkg below)
C3_W = build/hdl/cpu3
PERIPH_W = build/hdl/periph
C3_PKG = $(CPU)/hdl/upd78312/rtl/upd78312_tab_pkg.vhd
# the micro-program's layout (rows, classes, decode) that gate 2's coverage verdict and tools/coverage.py read: written
# by the generator beside the package it generates (not a build input)
C3_LAYOUT = $(C3_W)/pkg/upd78312_layout.txt
$(C3_LAYOUT): $(CPU)/hdl/upd78312/tools/gen_core.py $(CPU)/hdl/upd78312/tools/core_rows.py $(CPU)/hdl/upd78312/core_rows.txt build/hdl/ucode_rom.txt
	python3 $(CPU)/hdl/upd78312/tools/gen_core.py $(C3_W)/pkg > /dev/null
# the committed tables are what the generator gives from the micro-program build/hdl/ucode_rom.txt and core_rows.txt
# (gen_core.py's checks included); about 30 s with the decoder dump and the micro-program made, seconds after. If it
# breaks, the core runs other micro-words than its rows and its gates' coverage reads another layout
check-upd78312-pkg: build/hdl/ucode_rom.txt
	python3 $(CPU)/hdl/upd78312/tools/gen_core.py $(C3_W)/pkg > /dev/null
	python3 model/tools/pkgcmp.py $(C3_PKG) $(C3_W)/pkg/upd78312_tab_pkg.vhd
.PHONY: check-upd78312-pkg
# ---- the core's gates (hdl/upd78312/README.md 2). XP = the test bench's clocks per crystal period: 1 (default,
# the everyday clocking: xtal_ce = '1', two clocks per state at fXX / 2) or 4 (the confirmation before a merge);
# GHDL = the simulator (this family's default ghdl, the mcode backend: hdl/upd78312/README.md workaround 11). Gate 1: the reset captures; gate 2: the manual's programs and the coverage; gate 3: interrupts;
# gate 4: external word cycles and /EA low.
XP ?= 1
NEED_check-hdl-cpu-gate1 = assets/cpubus_bench_2026-11-26b assets/cpubus_bench_2026-11-17
check-hdl-cpu-gate1: need/check-hdl-cpu-gate1 $(C3_PKG) $(TROM) build/remon/remon.bin build/remon/rstphase.bin build/itest/rstphase_r1.bin
	$(CPU)/hdl/upd78312/tools/build_core.sh
	python3 $(CPU)/hdl/upd78312/tools/gate1.py --xp $(XP)
check-hdl-cpu-gate2: $(C3_PKG) $(TROM) $(C3_LAYOUT)
	$(CPU)/hdl/upd78312/tools/build_core.sh
	python3 $(CPU)/hdl/upd78312/tools/gate2.py --xp $(XP)
check-hdl-cpu-gate3: $(C3_PKG) $(TROM)
	$(CPU)/hdl/upd78312/tools/build_core.sh
	python3 $(CPU)/hdl/upd78312/tools/gate3.py --xp $(XP)
check-hdl-cpu-gate4: $(C3_PKG) $(TROM)
	$(CPU)/hdl/upd78312/tools/build_core.sh
	python3 $(CPU)/hdl/upd78312/tools/gate4.py --xp $(XP)
# gate 5 (hdl/upd78312/README.md 2.7): the wait input bus_wait, every external cycle kind at m = 0 ... 3 and both clockings, against
# hdl/upd78312/README.md 4.5's table; run B: the input high outside the external cycles changes nothing
check-hdl-cpu-gate5: $(C3_PKG) $(TROM)
	$(CPU)/hdl/upd78312/tools/build_core.sh
	python3 $(CPU)/hdl/upd78312/tools/gate5.py --xp $(XP)
# the full set: gates 2, 4, 5, 1, 3 at XP (about 3
# minutes at XP = 1); gate 2 fails the target on any failing check (no row is open since the close session, hdl/upd78312/README.md 2.4)
NEED_check-hdl-cpu-gates = assets/cpubus_bench_2026-11-26b assets/cpubus_bench_2026-11-17 assets/captures/2026-11-28/periph
check-hdl-cpu-gates: need/check-hdl-cpu-gates $(C3_PKG) $(TROM) $(C3_LAYOUT) build/remon/remon.bin build/remon/rstphase.bin build/itest/rstphase_r1.bin $(PERIPH_W)/mcu_prog.bin $(PERIPH_W)/mcu_timers.bin
	python3 $(CPU)/hdl/upd78312/tools/writers.py
	$(CPU)/hdl/upd78312/tools/build_core.sh
	python3 $(CPU)/hdl/upd78312/tools/gate2.py --xp $(XP)
	python3 $(CPU)/hdl/upd78312/tools/gate4.py --xp $(XP)
	python3 $(CPU)/hdl/upd78312/tools/gate5.py --xp $(XP)
	python3 $(CPU)/hdl/upd78312/tools/gate1.py --xp $(XP)
	python3 $(CPU)/hdl/upd78312/tools/gate3.py --xp $(XP)
	$(CPU)/hdl/upd78312/tools/build_periph.sh
	python3 $(CPU)/hdl/upd78312/tools/mcu_run.py units
	python3 $(CPU)/hdl/upd78312/tools/capreplay.py units
	python3 $(CPU)/hdl/upd78312/tools/capreplay.py run
	python3 $(CPU)/hdl/upd78312/tools/mcu_run.py prog
	python3 $(CPU)/hdl/upd78312/tools/mcu_run.py timers
# the quick tier (hdl/upd78312/README.md 2.8): what can fail for an everyday RTL change, in about a minute and a half at XP = 1:
# gate 2 (with its coverage), gate 4, gate 5, gate 1's family monitor, gate 3's quick part. Not a merge's verdict.
NEED_check-hdl-cpu-quick = assets/cpubus_bench_2026-11-26b assets/captures/2026-11-28/periph
check-hdl-cpu-quick: need/check-hdl-cpu-quick $(C3_PKG) $(TROM) $(C3_LAYOUT) build/remon/remon.bin build/remon/rstphase.bin $(PERIPH_W)/mcu_prog.bin $(PERIPH_W)/mcu_timers.bin build/hdl/dec78k3dump
	python3 $(CPU)/hdl/upd78312/tools/writers.py
	$(CPU)/hdl/upd78312/tools/build_core.sh
	python3 $(CPU)/hdl/upd78312/tools/gate2.py --xp $(XP)
	python3 $(CPU)/hdl/upd78312/tools/gate4.py --xp $(XP)
	python3 $(CPU)/hdl/upd78312/tools/gate5.py --xp $(XP)
	python3 $(CPU)/hdl/upd78312/tools/gate1.py --xp $(XP) --fam monitor
	python3 $(CPU)/hdl/upd78312/tools/gate3.py --xp $(XP) --quick
	$(CPU)/hdl/upd78312/tools/build_periph.sh
	python3 $(CPU)/hdl/upd78312/tools/mcu_run.py units
	python3 $(CPU)/hdl/upd78312/tools/capreplay.py units
	python3 $(CPU)/hdl/upd78312/tools/capreplay.py run b12 b12b
	python3 $(CPU)/hdl/upd78312/tools/mcu_run.py prog
	python3 $(CPU)/hdl/upd78312/tools/mcu_run.py timers
	GHDL=ghdl-gcc python3 $(CPU)/fw/itest/triage.py sim chip:batches.json --quick -o $(C3_W)/itest_quick.json --work $(CURDIR)/$(C3_W)/itest > /dev/null
	python3 $(CPU)/fw/itest/triage.py gate chip:batches.json $(C3_W)/itest_quick.json chip:res_dev.json --quick
# the chip's stored function tests as a gate (fw/itest/README.md "FPGA against the chip", hdl/upd78312/README.md 2.16):
# the 3 710 tests of the packed batches on the chip as built (fw/itest/tb_itest.vhd, ghdl-gcc) against the
# chip's results, CR00 / CR01 included, equal but the exception list fw/itest/exceptions.txt (each with its reason);
# the gate's self-test first. About 20 minutes. chip:NAME = the chip's function-test data in
# fw/itest/results/chip_2026-11-14 (in the tree; triage.py chip_path)
check-hdl-cpu-itest: $(C3_PKG) $(TROM) build/remon/remon.bin build/hdl/dec78k3dump
	python3 $(CPU)/fw/itest/triage.py gate-selftest chip:batches.json chip:res_dev.json
	mkdir -p $(C3_W)
	GHDL=ghdl-gcc python3 $(CPU)/fw/itest/triage.py sim chip:batches.json -o $(C3_W)/itest_full.json --work $(CURDIR)/$(C3_W)/itest > $(C3_W)/itest_sim.out
	python3 $(CPU)/fw/itest/triage.py gate chip:batches.json $(C3_W)/itest_full.json chip:res_dev.json > $(C3_W)/itest.out; rc=$$?; cat $(C3_W)/itest.out; test $$rc -eq 0
.PHONY: check-hdl-cpu-itest
# the coverage table hdl/upd78312/gates/coverage.txt (one line per class: row, opcodes, the manual's
# page, with --uses a program's uses, the gates that ran it), from the .cov files the last runs of gates 1 - 4 left in
# build/hdl/cpu3 (tools/coverage.py)
hdl-cpu-coverage-table: $(C3_PKG) $(C3_LAYOUT)
	python3 $(CPU)/hdl/upd78312/tools/coverage.py table
.PHONY: hdl-cpu-coverage-table
# rows session (hdl/upd78312/README.md 2.4, 4.7): gate 2's state counts against Table 10.1 (written by its last run to build/hdl/cpu3/counts.txt)
# as the checked-in table hdl/upd78312/gates/counts.txt
hdl-cpu-counts-table:
	cp $(C3_W)/counts.txt $(CPU)/hdl/upd78312/gates/counts.txt
.PHONY: hdl-cpu-counts-table
# the structure check (tools/writers.py): no mod / rem / division, no `case` on a whole opcode byte, no reference to the
# chip's Python model in rtl, tb, tools, syn or this core's part of the Makefile; the registers with more than one assignment
# site listed. In the quick tier and the full set
check-hdl-cpu-writers:
	python3 $(CPU)/hdl/upd78312/tools/writers.py
.PHONY: check-hdl-cpu-gate1 check-hdl-cpu-gate2 check-hdl-cpu-gate3 check-hdl-cpu-gate4 check-hdl-cpu-gate5 check-hdl-cpu-gates \
  check-hdl-cpu-quick
.PHONY: check-hdl-cpu-writers
# ---- the peripherals: the serial interface, the ports, the joined chip upd78312_mcu (hdl/upd78312/README.md 2.12 - 2.14) --
# check-hdl-cpu-periph (in the quick tier and the full set): the units' benches (tb_serial, tb_ports, the manual-only
#   functions off and on), the joined chip running tb/mcu_prog.asm, the stored captures r7/b12 / b12b replayed on the
#   joined chip (capreplay.py run b12 b12b; the full set replays every gate record: capreplay.py run); check-hdl-cpu-remon
#   (about 6 minutes): the unmodified monitor fw/remon on the joined chip, its replies byte for byte
$(PERIPH_W)/mcu_prog.bin: $(CPU)/hdl/upd78312/tb/mcu_prog.asm $(CPU)/model/tools/aslcheck.py build/dasm78k3
	@mkdir -p $(PERIPH_W)
	$(ASL) -q -L -i $(ASLINC) -olist $(PERIPH_W)/mcu_prog.lst -o $(PERIPH_W)/mcu_prog.p $<
	$(P2BIN) -q $(PERIPH_W)/mcu_prog.p $@ -r '$$0-$$ffff' -l 0
	python3 $(CPU)/model/tools/aslcheck.py $@ $(PERIPH_W)/mcu_prog.lst
$(PERIPH_W)/mcu_timers.bin: $(CPU)/hdl/upd78312/tb/mcu_timers.asm $(CPU)/model/tools/aslcheck.py build/dasm78k3
	@mkdir -p $(PERIPH_W)
	$(ASL) -q -L -i $(ASLINC) -olist $(PERIPH_W)/mcu_timers.lst -o $(PERIPH_W)/mcu_timers.p $<
	$(P2BIN) -q $(PERIPH_W)/mcu_timers.p $@ -r '$$0-$$ffff' -l 0
	python3 $(CPU)/model/tools/aslcheck.py $@ $(PERIPH_W)/mcu_timers.lst
NEED_check-hdl-cpu-periph = assets/captures/2026-11-28/periph
check-hdl-cpu-periph: need/check-hdl-cpu-periph $(C3_PKG) $(TROM) $(PERIPH_W)/mcu_prog.bin $(PERIPH_W)/mcu_timers.bin
	$(CPU)/hdl/upd78312/tools/build_periph.sh
	python3 $(CPU)/hdl/upd78312/tools/mcu_run.py units
	python3 $(CPU)/hdl/upd78312/tools/capreplay.py units
	python3 $(CPU)/hdl/upd78312/tools/capreplay.py run b12 b12b
	python3 $(CPU)/hdl/upd78312/tools/mcu_run.py prog
	python3 $(CPU)/hdl/upd78312/tools/mcu_run.py timers
check-hdl-cpu-remon: $(C3_PKG) $(TROM) build/remon/remon.bin
	$(CPU)/hdl/upd78312/tools/build_periph.sh
	python3 $(CPU)/hdl/upd78312/tools/mcu_run.py remon > $(PERIPH_W)/remon.out; rc=$$?; cat $(PERIPH_W)/remon.out; test $$rc -eq 0
.PHONY: check-hdl-cpu-periph check-hdl-cpu-remon
# ---- the two-phase rebuild (docs/upd78312/two-phase.md) ---------------------------------------------------------------
# check-hdl-cpu-phases: the static check (every register listed in hdl/upd78312/phases.txt) and the phase monitor's
#   table from the last gate runs (gate 2's program and the monitor family of gate 1; both gates fail on a violation)
check-hdl-cpu-phases:
	python3 $(CPU)/hdl/upd78312/tools/phasemon.py gen $(C3_W)
	python3 $(CPU)/hdl/upd78312/tools/phasemon.py report $(C3_W)/gate2.log.phases
	python3 $(CPU)/hdl/upd78312/tools/phasemon.py report $(C3_W)/monitor.log.phases --quiet
.PHONY: check-hdl-cpu-phases

# ---- uPD78312: the decoder dump and the instruction tests (hdl/upd78312/README.md) ----------------------------------------------------------------------
DEC_SRC = $(CPU)/hdl/upd78312/tools/dec78k3dump.cpp $(CPU)/model/emu/cpu78k3.cpp $(CPU)/model/emu/cpu78k3_cycle.cpp $(CPU)/model/emu/decode.cpp \
          $(CPU)/model/tools/dasm78k3/mame/upd78kd.cpp $(CPU)/model/tools/dasm78k3/mame/upd78k3d.cpp
build/hdl/dec78k3dump: $(DEC_SRC) $(CPU)/model/emu/cpu78k3.h $(CPU)/model/emu/busq.h $(CPU)/model/emu/decode.h build/emu/sfr_names.inc build/emu/timing_table.inc
	@mkdir -p build/hdl
	$(CXX) $(CXXFLAGS) -I$(CPU)/model/tools/dasm78k3/mame -I$(CPU)/model/emu -Ibuild/emu -include emu.h -o $@ $(DEC_SRC)
build/hdl/decode_ref.txt: build/hdl/dec78k3dump
	$< > $@
# instruction tests (fw/itest/README.md): generated forms; RAM batches for the chip
build/itest/tests.json: $(CPU)/fw/itest/itest.py build/hdl/dec78k3dump build/hdl/decode_ref.txt
	@mkdir -p build/itest
	python3 $(CPU)/fw/itest/itest.py gen -o $@
build/itest/batches.json: build/itest/tests.json $(CPU)/fw/itest/harness.inc
	python3 $(CPU)/fw/itest/itest.py pack $< -o $@
# the peripheral blocks as executable parts, each record of the acceptance list replayed
.PHONY: check-periph-parts
NEED_check-periph-parts = assets/captures/2026-11-28/periph
# (m2.py reads build/remon/remon.bin and build/hdl/decode_ref.txt, and keeps its monitor-state cache in build/itest
# without making the folder)
check-periph-parts: need/check-periph-parts $(TROM) build/remon/remon.bin build/hdl/decode_ref.txt
	@mkdir -p build/itest
	python3 $(CPU)/hdl/upd78312/periph/check.py

comma := ,
