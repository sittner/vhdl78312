<!-- Copyright (C) 2026 Sascha Ittner -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# The monitor (µPD78312)

A small monitor that replaces the program EPROM of the test board (`docs/upd78312/test-board.md`) and gives a host on
the serial link access to the CPU's address space. The chip was measured through it:
- **dump the internal 8 KiB mask ROM** (`dump-irom`);
- **read and write** any address, and **poke** lists of single writes with the handshakes of two devices of the test
  board (below);
- **run code on the real CPU** (load into the work RAM, call, read the results back): the instruction tests (`fw/itest`),
  the peripheral programs (`fw/periph`), the A/D program (`prog/adconv.asm`).

**State:** works on the test board and in a system emulator around the emulator's CPU (`fw/remon/test_emu.py`: every
command, the error replies, the mask ROM dump against the test ROM the emulator runs (`fw/irom-test/README.md`), the emulator
session; the system emulator is `$SYS_EMU`, `model/tools/cpuroot.py`).

**Version 2** recovers from serial receive errors: version 1 stopped answering once while idle (the receiver stays
blocked after an overrun or framing error until the receive buffer is read; assumed cause, not observed directly).
**Version 3** (`MONVER` = 03H, the current one) leads the internal ROM's vectors (2003H - 2036H, where the test board's
internal ROM passes them on) and the CCW.TPF = 1 tables at 8000H - 807FH into jump tables in work RAM (CF00H, CF60H), so
that loaded code can install interrupt, BRK and CALLT handlers.

## Build and test
```sh
make build/remon/remon.bin      # 64 KiB image for a 27C512; cross-checked against MAME's disassembler (aslcheck)
python3 fw/remon/test_emu.py    # runs the image in the system emulator ($SYS_EMU) and checks every command
```
Needs the patched ASL in `asm/asl-current` (the Makefile uses it when it is built; its 78K/3 encodings are checked by
`make check-asl`, `asm/test78k3`). Stock ASL 1.42 produces a wrong image from this source (`movw de,#word`,
`cmpw ax,#word`); aslcheck rejects it.

## Protocol
Both directions: `F0 7D 4D <cmd> <bytes as nibble pairs, high nibble first> F7` (a MIDI system-exclusive frame at
31 250 baud). The last byte is a checksum: the bytes of a message sum to 0 (mod 256). The monitor answers every valid
message with exactly one reply and sends one "ping" reply at reset.

| Command | Payload | Reply |
|---|---|---|
| 00 ping | – | 40: version |
| 01 read | address high, low, n (0 = 256) | 41: address, n data bytes |
| 02 write | address high, low, data… (consecutive addresses) | 42: count |
| 03 poke | (address high, low, data)… in order | 43: count, handshake timeouts, resend requests, last F9BF value |
| 04 call | address high, low | 44: A, X after the code's `RET` |
| – | | 7E: error 1 checksum, 2 unknown command, 3 protected address, 4 length |

- **Poke handshakes** (two devices of the test board): before a write to F0xx the monitor waits while F007 bit 7 (busy)
  is set; after a write to F804 (which starts a serial transfer to a device) it waits for P2.2 low, then for F9BF bit 1
  (done) or bit 0 (resend requested), and writes F800. All waits are bounded; the reply counts the timeouts and the
  resend requests.
- **Writes to 8000–BFFF are refused.** That window is banked (it can select other memories of the board); the monitor
  selects the EPROM bank (P0 = 28H). Loaded code can do anything: do not touch P0 bits 5–7 in it.
  **A read of P0 gives 38H, not 28H** (read on the test board): P0.4 is an input (PM0 = 10H), the /EA net with its
  pull-up to +5 V; a read-modify-write of P0 (`and P0,#…`, `set1 P0.n`) therefore writes 1 into P0.4's output latch,
  which does not reach the pin while PM0.4 = 1. List bytes written to P0 from a read of it.
- **Called code** runs with interrupts off at 6 MHz, must keep SP and return with `RET`. Free memory: work RAM C000–CEFF,
  CFC0–CFFF and D100–DEFF (the monitor uses CF00–CFBF for version 3's jump tables, RAMVEC CF00–CF5F and RAMCT
  CF60–CFBF, D000–D0FF as its message buffer, the stack below DFFF, internal RAM FE20–FE29).
- Speed: 31250 baud, two bytes on the link per data byte, i.e. about 1.5 data bytes per ms. Timing-critical sequences
  belong in loaded code, not in single pokes.

## Host tool
```sh
python3 fw/remon/remon.py --dev DEV ping                         # DEV: the host's raw MIDI device, e.g. /dev/snd/midiC1D0
python3 fw/remon/remon.py --dev DEV dump-irom -o irom.bin
python3 fw/remon/remon.py --dev DEV read 0xC000 16
python3 fw/remon/remon.py --dev DEV write 0xC000 B9 5A B8 A5 56
python3 fw/remon/remon.py --dev DEV call 0xC000
python3 fw/remon/remon.py --emu ...                              # the same against the system emulator ($SYS_EMU)
```
Standard library only, so it also runs on a small host beside the test board (`--emu` needs the repository).

## With an EPROM emulator
An EPROM emulator (EPROM EMU NG, mygeekyhobby.com, hardware v1.9c, firmware 2.0rc4) in the EPROM socket replaces burning;
it holds the CPU in reset while loading, so the board can stay powered and the image can be switched in about 10 s:
```sh
python3 eprom-emu.py -mem 27512 -map n build/remon/remon.bin /dev/ttyUSB0     # monitor
```
`eprom-emu.py` is the emulator's own loader script (mygeekyhobby.com, version 2.0rc3; Python 3, needs pyserial; it
states no licence and is not in this repository). It runs on the host where the emulator's serial port and the MIDI
interface are (the port needs group `dialout`); `remon.py` runs there with `--dev DEV`. `model/tools/benchhost.py
eprom` loads an image the same way.

## Procedure on the test board (burned EPROM)
1. Power off. Note the orientation of the program EPROM, swap in the burned 27C512, keep the board's own EPROM safe.
2. The serial link both ways: interface OUT → RxD's input, TxD's output → interface IN.
3. Power on. The board's text display shows "78312 remote monitor v3" (the monitor initialises the display and writes a
   banner at start-up, about 60 ms). `remon.py --dev … ping` must answer "monitor version 3".
4. `dump-irom` first (read-only): CRC, compared with an image when one is given (`CPU_IROM`; by default the test ROM,
   which a chip's own mask ROM differs from), and
   a transfer check against the monitor image.
5. Power off and put the board's own EPROM back when done. The monitor writes no memory of the board but the work RAM.

## If nothing answers
- The hello message at reset shows whether the transmit side works without the receive line (record the link's raw bytes
  while powering on: `F0 7D 4D 40 00 03 0F 0D F7`: version 03 as the nibbles 00 03, checksum 00H - 03H = FDH as 0F 0D, so
  that 03H + FDH = 0 mod 256). If it arrives but `ping` gets no reply, the receive side (wiring, SCM/BRG setup) is the
  problem.
- Nothing at all: the reset path. The internal ROM is assumed to pass reset on to 2000H (the test board's); every unused
  EPROM byte is 00 (NOP) with `BR !start` catch-alls at 7FFD, BFFD and FFFD, so execution from anywhere in the EPROM ends
  in the monitor. Then check CPU pin 21 (TxD) and the EPROM /CE with the scope.

## Loaded programs (`fw/remon/prog/`)
Small routines for `write` + `call` (work RAM C000), assembled by `make build/remon/<name>.bin`: `adconv.asm`, the A/D
converter conversion by conversion (`model/tools/adbench.py`).

## Open on the hardware
- The monitor stopped answering twice, both times while idle for some minutes after commands that had returned (once
  after a call, once after reads); reloading it fixed it. Cause not found.
- The interrupt request flags are polled with the interrupts masked and off; no interrupt is ever taken.
