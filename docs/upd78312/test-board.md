<!-- Copyright (C) 2026 Sascha Ittner -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# The test board

Every measurement in this repository (the stored captures, the function tests' results, the peripheral records) was
taken on one board, named "the test board" in every document, comment and tool of this repository. This page is the one
description of it; the other files point here. What the tests depend on:

## The chip

- A **µPD78312** in its 64-pin flat package (the mask-ROM part of the family; not the µPD78312A). Its 8 KiB mask ROM
  (0000H - 1FFFH) holds a user program, as every µPD78312's does; /EA is high, so the internal ROM is on. Reset and the
  interrupt vectors run through that program into the external memory, where the monitor (`fw/remon/README.md`) takes
  them over: the program starts at 2000H, and each vector source has a 3-byte slot at 2003H + 3i in the order of the
  vector table (NMI 2003H, EXIF0 2006H, ..., ADF 2033H, BRK 2036H). The mask ROM's contents are not part of this
  repository: the benches, gates and emulator runs from reset load the test ROM instead (`fw/irom-test/README.md`), an
  image of our own that makes the same hand-over.
- /EA is also wired to P0.4 (a 15 kΩ pull-up to +5 V on the net): a program that drives P0.4 low switches 0000H - 1FFFH
  to the external memory. The tests never do.
- A **12 MHz crystal**: fCLK = 6 MHz with STBC = 00H, 1.5 MHz with the divide-by-8 setting.

## The memory map outside the chip

| Range | What | Used by the tests |
|---|---|---|
| 0000H - 7FFFH | a 64 KiB EPROM (27C512, in a socket), its low half; 0000H - 1FFFH is hidden behind the internal ROM | the monitor and the test images from 2000H; during the measurements an EPROM emulator sits in the socket |
| 8000H - BFFFH | a banked window, the bank selected by P0.5 - P0.7: the EPROM's 8000H and C000H halves, or other memories of the board | the monitor selects the EPROM's bank 4 (P0 = 28H) and writes nothing here |
| C000H - DFFFH | 8 KiB static RAM | the tests' programs, data and stack (the monitor loads code at C000H, results at D100H) |
| E000H - FDFFH | other devices of the board, decoded outside the chip; unused addresses float when read | not used by the tests; the monitor's `poke` command serves the devices at F000H - F007H (busy on F007H bit 7), F800H - F804H (a done / resend flag at F9BFH and P2.2) and a 2 × 40 character display of the HD44780 type at F840H - F87FH, on which the monitor prints its banner. The test benches model the range as reading FFH |
| FE00H - FFFFH | the chip's internal RAM and SFRs | |

The address latch for AD0 - AD7 is outside the chip (ALE). The external memory runs without wait states: the monitor
sets MM = 07H (and RFM = 00H, STBC = 00H, SP = DFFFH), and the shortest external cycle in the captures is 4 states.

## The pins the tests use

- **Serial interface:** TxD and RxD at 31 250 baud (a MIDI interface: RxD through an optocoupler), the link between the monitor and the
  host. /CTS (P2.7) is at ground.
- **NMI (P2.0, pin 17) and INTE2 (P2.3, pin 20):** each pulled up to +5 V by 15 kΩ and otherwise unconnected on the
  board. For the interrupt measurements a host GPIO drives an NPN transistor (BC548, 2.2 kΩ in the base, emitter at
  ground) whose collector pulls the pin low: GPIO high = pin low (`model/tools/benchhost.py`, `pin`).
- **RxD (pin 22):** from the optocoupler's open collector with a 15 kΩ pull-up.
- **Reset:** the EPROM emulator holds the CPU in reset while it loads an image; the mask ROM's reset path then enters
  2000H (with the test ROM: `MOV MM,#07H`, `BR !2000H`).
- **INTE0 (P2.1), INTE1 (P2.2):** driven by other devices of the board, high while they are idle; the tests leave them
  alone (the monitor's `poke` reads P2.2 as a handshake bit).
- **Ports:** P0.0 - P0.2 drive LEDs through transistors; P0.5 - P0.7 select the bank (above); P1.5 and P1.6 are
  inputs with 15 kΩ pull-ups and read high; P3.6 reads high and must stay an input (a driver sits on it); P3.0 - P3.3
  are at ground; P1.0 - P1.2 have pull-ups. Under the monitor P0 reads 38H (P0.4 is the /EA net, pulled up) and the port
  modes are PM1 = 60H, PM2 = CFH, PMC2 = FFH, PM3 = 40H, PMC3 = 0FH.
- **A/D converter:** AVREF through 10 kΩ from +5 V with 1 nF to AVSS, AVSS at ground; AN0 through 10 kΩ to ground,
  AN3 at AVSS, AN1 and AN2 from op-amp followers of two battery voltages (`model/tools/adbench.py` measures with them;
  the test benches give AN1 = AN2 = 99H, AN0 = AN3 = 00H).

## The measuring equipment

A mixed-signal oscilloscope (Keysight MSO-X 3014A: four analog channels, 16 logic channels) on the bus and the pins:
the probe sets are in `fw/itest/README.md` ("Bus traces", "Probe set w17"), the capture reader is
`model/tools/cpubus.py`. The host runs the monitor's tool (`fw/remon/remon.py`) on the serial link, loads the EPROM
emulator and drives the GPIO (`model/tools/benchhost.py`).
