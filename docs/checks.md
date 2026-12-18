<!-- Copyright (C) 2026 Sascha Ittner -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Checks

The goal: the core behaves as the µPD78312 does, as NEC's documents describe it and as the chip's measurements
show. The instruction gates and the chip's function tests are the judge; everything else is a diagnostic.

## Level 1: the chip's function tests (per change of the core's RTL)

| Check | What it judges | Cost |
|---|---|---|
| `make check-hdl-cpu-itest` | the 3 710 stored function tests of the packed batches on the core as built (`fw/itest/tb_itest.vhd`, `ghdl-gcc`) against the chip's results, equal but the exception list `fw/itest/exceptions.txt` (each with its reason) | ~30 min (28 on an i5-8500) |

## Level 2: the merge set

Run the line of each folder the change touches. `make check-level2 LINES="cpu asm"` runs the named lines (the
Makefile's `L2_<line>`; without `LINES` every line) one target after the other, each under a 900 s time-out, and
prints PASS / NOT RUN / FAIL with the seconds of each (logs in `build/level2/`). NOT RUN is a target whose input is
missing (next section); it is neither a pass nor a fail.

| Change touches | Run | Cost |
|---|---|---|
| a file added or moved; `REUSE.toml`; a generator of a committed source | `check-headers` (every source file of ours carries its copyright and `SPDX-License-Identifier` lines; every other file is listed in `REUSE.toml`) | seconds |
| `asm/` | `check-asl` | seconds |
| `hdl/upd78312` (with `machine/`), `model/emu/cpu78k3*` | `check-upd78312-pkg` (the committed tables `rtl/upd78312_tab_pkg.vhd` are what `tools/gen_core.py` gives from the micro-program, byte for byte; the micro-program's decode comes from the emulator's decoder dump), `check-hdl-cpu-quick` (gate 2, gate 4, gate 5, gate 1's monitor family, gate 3 `--quick`, the peripherals, itest quick) | ~6 min |

## Inputs outside the tree

The tree holds no chip's ROM image. The bench captures its checks read are in `fw/captures/captures.tar.xz`. A check that
needs captures has `NEED_<target>` in the Makefile and the prerequisite `need/<target>` first: a missing set is unpacked
to `assets/` (`model/tools/captures.py`). When an input is missing after that (a superproject's checks may need others),
the check ends before any build with one line and exit status 77 (`model/tools/need.py`), for example:

    SKIP check-hdl-cpu-quick: needs the stored bench captures of a real uPD78312's pins assets/cpubus_bench_2026-11-26b, ... (fw/captures/README.md says which are in the tree)

Where the inputs are expected: the table `INPUTS` in `model/tools/need.py`. Every input of this repository's checks
is of the class `chip` (need.py's classes: `own`, made here from the sources; `chip`, a measurement of a real
µPD78312; `rom`, a chip's mask ROM image, never an input here; `clone`, a superproject's file): the stored bench
captures, the measurements the bus gates compare with (the chip's function-test data is in the tree:
`fw/itest/results/chip_2026-11-14`). The core's gates
run the chip that was measured (`docs/upd78312/test-board.md`) with the test ROM in its mask ROM (`MROM_IMG`;
`fw/irom-test/README.md`), which `make` builds from our own source.

## Level 3: diagnostics (on demand)

The full gate set `check-hdl-cpu-gates`, the single gates `check-hdl-cpu-gate1` ... `-gate5`, `check-hdl-cpu-periph`,
`check-hdl-cpu-remon`, `check-periph-parts`, `check-emu-extint`, `check-emu-lateread`, the structure checks (`check-hdl-cpu-writers`, `check-hdl-cpu-lint`,
`check-hdl-cpu-phases`, `check-machine-structure`, `check-cpubus`). The plants (once, when a check or its checker is
written): `check-emu-extint-plants`.

## Continuous integration

`.github/workflows/checks.yml` runs the checks in a Debian 13 container (its
GHDL is 5.0.1, the version the gates were run with; the workflow's first step lists the packages):

| When | What |
|---|---|
| every pull request, every push to `main` | `check-headers`, `check-asl`, `check-upd78312-pkg`, `check-machine-structure`, `check-cpubus`, `check-hdl-cpu-writers`, `check-hdl-cpu-lint`, `check-emu-extint`, `check-emu-lateread`, gates 1, 2, 4 and 5, `check-hdl-cpu-phases` |
| every push to `main`, or started by hand | also gate 3, `check-hdl-cpu-remon`, `check-hdl-cpu-periph`, `check-periph-parts` |

Not run there: the full function tests (level 1).

## Rules

1. **A new check names a real fault** it would have caught, or a concrete risk, in one sentence.
2. **Plant a fault once**, when the check is written or its checker is rewritten: it must fail with its own message.
3. A check fails when its bench fails: no recipe line pipes a bench into `grep` / `tail` / `tee` and keeps the pipe's
   status, no `|| true`; a runner that prints FAIL exits non-zero, and a check over nothing fails.
