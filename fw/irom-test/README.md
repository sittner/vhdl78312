<!-- Copyright (C) 2026 Sascha Ittner -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# The test ROM

A µPD78312's 8 KiB mask ROM (0000H - 1FFFH, on while /EA is high) holds its user's program. This repository holds no
such program: every bench, gate and emulator run that starts the chip from reset loads the **test ROM** instead, an
image of our own assembled from `irom.asm`:

```sh
make build/irom-test/irom.bin    # 8 KiB, every unused byte FFH; cross-checked against MAME's disassembler (aslcheck)
```

What it holds is what the test board's chip does on the way into the external memory (`docs/upd78312/test-board.md`),
written from that document and the manual's vector table (`docs/upd78312/cpu.md` 3.6, 3.10), nothing else:

| Place | Contents |
|---|---|
| 0000H | the reset vector: the reset code at 0080H |
| 0002H - 0028H, 003EH | the 18 vectors with a source, each to its slot in the external memory: slot i at 2003H + 3i, in the order of the table (NMI 2003H, EXIF0 2006H, ..., ADF 2033H, BRK 2036H); the monitor (`fw/remon/remon.asm`) and the test programs put a `BR !handler` in each slot |
| 0014H - 0018H, 002AH - 003CH | FFFFH: no source |
| 0040H - 007EH | the CALLT table for CCW.TPF = 0: FFFFH (no test calls CALLT with TPF = 0; the monitor's tables for TPF = 1 are at 8000H) |
| 0080H | the reset code: `MOV MM,#07H` (the address / data bus and no wait states, the value the test board's external memory runs with; MM is 30H after reset, the port mode, so no external fetch can come before this write), `BR !2000H` |
| 0800H | a `RET`: the target of the tests that call into the internal ROM (`CALL !0800H`, `CALLF !0800H`; CALLF reaches 0800H - 0FFFH) |

The programs find the image through `model/tools/cpuroot.py` (`irom()`, the Makefile's `TROM`, exported as
`CPU_IROM`); a superproject may name another image there.

## What the stored results say about it

The chip was measured with its own mask ROM, whose program is not part of this repository. A stored result stays a
result for a run with the test ROM where the measured code does not reach that program: the reset path's external
cycles (gate 1 compares the cycles with an ALE and lets the time offset float in a stretch of internal-ROM code), the
vectors' hand-over (the same slots), a read of a vector word the two ROMs share. The tests that call a bare `RET` in
the internal ROM (`fw/itest/campaign.py`, `step3.py`, `bench.py` q6b and qx) called one of the measured chip's
program at another address when they were captured: their stored cycles carry that address on the address pins, and
their times hold for the test ROM's `RET` as far as an internal-ROM fetch takes the same time at any address. The
tests that called routines of the measured chip's program are not part of this repository.
