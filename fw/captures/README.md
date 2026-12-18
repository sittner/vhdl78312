<!-- Copyright (C) 2026 Sascha Ittner -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# The bench captures the checks read

`captures.tar.xz` holds recordings of a real µPD78312's pins, taken with an oscilloscope while the chip ran our monitor
and test programs (`fw/itest/README.md`, `docs/upd78312/test-board.md`). The checks compare the core, its peripherals
and the Python machine with them. `make` unpacks a set to `assets/` when a check needs it and it is not there; a set that
is there is never touched.

| Set (under `assets/`) | What | Read by |
|---|---|---|
| `cpubus_bench_2026-11-26b` | the monitor from a warm and a cold reset, 4 captures | gate 1 |
| `cpubus_bench_2026-11-17` | two reset programs (r1, r2), 12 captures each | gate 1 |
| `captures/2026-11-28/periph` | the peripherals' test programs | `check-hdl-cpu-periph`, `check-periph-parts` |

A `.npz` is the raw record (`v`: the logic pods' samples, `xi` / `xo`: their time step and origin; `an2`: an analog
channel), a `.txt` the bus cycles decoded from it, a `.json` the program's parameters and results.

**It is a selection.** The full sets are about 790 MB; here are the files the checks open (`files.txt`), and of a raw
record only the arrays they use. So other tools that read captures (the searches in `hdl/upd78312/machine`, for example)
do not find theirs here.

The 205 captures of short pulses on INTE2 (121 MB) are not here either. `check-emu-extint` reads the table made from
them, `model/tools/extint/q54_pulses.txt`; where the captures are present it makes the table again and compares the two.

`model/tools/captures.py pack` writes the archive from the full sets, byte for byte the same each time with the same
versions of Python, numpy and liblzma.
