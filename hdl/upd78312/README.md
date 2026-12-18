<!-- Copyright (C) 2026 Sascha Ittner -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# µPD78312 core in VHDL: the two-phase core

This file describes the current state of the core as built. The chip: `docs/upd78312/cpu.md` (chapter 7: where the core deliberately differs); the design:
`docs/upd78312/two-phase.md`; the internal ROM's fetch: `docs/upd78312/rom-fetch.md`. Judges: the chip's captures at
the pins (gate 1), the manual (gates 2 - 5), the chip's stored function tests (section 2).

**The tables are data from the machine.** The micro-program, and with it every table of the core (micro-ROMs A and B,
the branch table, the decode, the class table, the operand former's words), is the Python machine's fit to the chip's
captures: `make ucode` writes `build/hdl/ucode_rom.txt` from `hdl/upd78312/machine/ucode.py` (the rows of `m1.py` -
`m3.py`, the decode from `build/hdl/decode_ref.txt`, which the emulator's CPU and MAME's disassembler make), and
`tools/gen_core.py` turns it, with the core's differences of `core_rows.txt` (section 4.6), into
`rtl/upd78312_tab_pkg.vhd`. That package is committed as a source: the RTL, its builds and its gates read only it;
none of them imports the machine or runs the generator. `make check-upd78312-pkg` (level 2, line `cpu`) generates it
again into `build/hdl/cpu3/pkg` and requires the committed file to be the same, byte for byte
(`model/tools/pkgcmp.py`; nothing private is needed, about 30 s from a fresh tree). After a change of the machine's
rows, of `core_rows.txt` or of the generator: `make write-chip-pkgs`, then commit the package. The layout file gate
2's coverage verdict reads (`build/hdl/cpu3/pkg/upd78312_layout.txt`) is written by the same generator run.

Counting as `cpu.md` 2.2: a state runs from S (the edge at which a cycle's address changes) to S; H is its middle.

## 1. What the core is

### 1.1 The entities

| Entity | Box | Source |
|---|---|---|
| `upd78312_seq` | sequencer, micro-ROM (ROM A, ROM B, branch table), decode ROM, class ROMs, operand former | `rtl/upd78312_seq.vhd`, tables `rtl/upd78312_tab_pkg.vhd` (from `tools/gen_core.py`) |
| `upd78312_biu` | bus unit, prefetch queue, the internal ROM's fetch on the one path P | `rtl/upd78312_biu.vhd` |
| `upd78312_dp` | datapath, register file (single-port LUT RAM) | `rtl/upd78312_dp.vhd` |
| `upd78312_ic` | interrupt controller (the minimum: section 6) | `rtl/upd78312_ic.vhd` |
| `upd78312_sys` | system control: clock generator, MM / RFM / STBC, TBC, the clock chain, /RESET's sequence | `rtl/upd78312_sys.vhd` |
| `upd78312_core` | the joined core and the internal ROM (block RAM, one port at RA; a second port to load it at run time, a core addition: section 1.7) | `rtl/upd78312_core.vhd` |
| `upd78312_serial` | the serial interface: baud rate generator, transmitter, receiver, SEF / SRF / STF (section 9) | `rtl/upd78312_serial.vhd` |
| `upd78312_ports` | ports P0 - P3 with their mode and mode-control registers, the real-time output port (section 10) | `rtl/upd78312_ports.vhd` |
| `upd78312_mcu` | the core, the serial interface, the ports, the SFR port's read join, the pins, the open group `x_*` (section 11) | `rtl/upd78312_mcu.vhd` |
| `upd78312_extint` | the external interrupts: INTM, the removers and edge detectors of INTE0 - 2 (section 12) | `rtl/upd78312_extint.vhd` |
| `upd78312_tbase` | the time base's TBM / TBF and the watchdog (WDM, its counter and request) (section 13) | `rtl/upd78312_tbase.vhd` |
| `upd78312_timer` | the timer unit: TMC0 / 1, TM0 / 1, MD0 / 1, TMF0 - 2, TO0 / 1, interval and one-shot (section 14) | `rtl/upd78312_timer.vhd` |
| `upd78312_count` | the count unit and the capture unit: UDC0 / 1, CR00 - CR11, UDCC0 / 1, CRC, CUIM, CPT0 / 1, CPTM, FRCC (section 15) | `rtl/upd78312_count.vhd` |
| `upd78312_adc` | the A/D converter: ADM, ADCR, the sequencer on the 6-state edges, select and scan mode, TRG, ADF; per channel a value, a start pulse and a busy input (section 17) | `rtl/upd78312_adc.vhd` |
| `upd78312_chip` | the chip as built: `upd78312_mcu` with the timer side's units and the A/D converter on its `x_*`, a smaller open group for the PWM unit, the converter's ports, the internal ROM's generic and second port passed through (sections 1.7, 11) | `rtl/upd78312_chip.vhd` |
| `upd78312_periph_pkg` | the peripherals' constants (latencies known only from the captures), the SFR port's byte rule, the units' register types | `rtl/upd78312_periph_pkg.vhd` |

### 1.2 The two edges

**The two edges.** Clock inputs `clk` and `xtal_ce` (one crystal period) only. The clock generator counts crystal
periods (`xc`, `phs`) and makes `ph1_ce` (H) and `ph2_ce` (S), each a registered decode; a phase is 4 periods at
fXX / 8, 1 at fXX / 2, and the first phase of the state behind a write that changes CK1 is 2 (two-phase.md 2.5, 7.3). Every
other register loads at H or S: `phases.txt` lists the core's 231 registers (199 at S, 24 at H, 8 on `clk`: the clock
generator and the internal ROM's pending write of the second port, section 1.7), the phase monitor checks every listed one in every gate run (section 2.10). The internal ROM's RA loads at H.

### 1.3 The core's bus

**The core's bus** (`rtl/upd78312_core.vhd`, `rtl/upd78312_biu.vhd`; cpu.md 7, two-phase.md 6.2; the timing in
clocks: section 4.4; the wait input: section 4.5; a 16-bit access to external memory: section 4.1): not multiplexed.
`bus_a` (16) = CA, loaded at the S that ends a cycle's first state (T1) and held to the S that ends the cycle;
`bus_as` (the address strobe) = the marker, high from the S that ends T1 to H of T2
(external cycles only; the chip's ALE rises at H of T1); `bus_rd` / `bus_wr` low-active in the chip, here high from
the S that starts T3 to H of the last state (T4 + m + the input's waits); `bus_we` the cycle is a write; `bus_wait`
(input, section 4.5; a core addition) high in the clock that ends at the S in front of an external cycle's last state
inserts one more wait state of MM's kind (tie '0' for the chip); `bus_dout` the write data from DO (stable while the write runs); `bus_din` is
taken at **H of the last state only** (the pin latch; before that H the latch is open: the decode and the transfer
read it in that half state); the system must hold it from the start of that state (the held-input constraint names
it, section 2.10). An
internal cycle (internal RAM, SP / PSW, SFR, a ROM data read) shows the marker and the address, no strobe. Fetches
from the internal ROM show nothing but J's address state. Refresh: a 3-state cycle without the marker.

**The order of fetch and data cycles** (`rtl/upd78312_biu.vhd`; the rule of cpu.md 3.1.4):
**in a state in which a fetch may start (the bus free, a latch free at the end of the state before, no `stop`) and the
running word asks for the bus, the fetch goes first only when the state before was a fetch's last state in which no
bus word asked and a queue latch is free for the fetch's byte (fewer than two bytes in the two queue latches: its byte
would not have to stay in the pin latch); in every other case the bus word goes first** - behind an idle state, a
refresh, a data cycle, a word that already asked in the state before, and behind a fetch whose successor would fill
the last latch. Branch words (`J`, `j`, `jt`) are bus words like `Ra`, `Wa`, a doubled first state and `ack`. The
records that fix it (section 2.15): the word after an idle state, r7/b12
and r7/b12b (730 cases, the BT reads behind the full queue); the branch with both queue latches full, r7/b12b's DBNZ
(19); the fetch first with a queue latch free, the monitor's MOV sfr,#byte (gate 1, 29 cases in the monitor's
captures, 4 + 4 in r1 / r2's) and the BR $ loops of r1 / r2 and BR lp of r7/b12 (5 992 + 83). [O]: the case a data
word (not a branch) behind a fetch's last with both queue latches full, and a word first asking behind a refresh, have
no record (the rule as stated: the word goes first in both).

### 1.4 The peripherals' port group

**The port group** `p_*` of `upd78312_core` (the units sit in `upd78312_mcu`, section 11): `p_a` (the SFR's low
address byte, = CA's low byte from the S that ends T1), `p_wd` (16, the write data), `p_we` = the SFR write's data
state, the whole state (take it at S with `state_ce`), not for the CPU's own SFRs (MM, RFM, STBC, the controller's);
`p_wide`: the access is 16 bits (`MOVW sfrp,...`, `ADDW sfrp,...`, `XCHW AX,sfrp`: the bus unit's `k_wide`, an S
register that loads with CA at the S that ends T1 and holds to the next cycle's): valid with `p_a` from the S that ends
T1 to the next cycle's, so through `p_we`'s state and through a read's data state; a 16-bit write carries the low byte
in `p_wd`(7 - 0) for `p_a` (even) and the high byte in `p_wd`(15 - 8) for `p_a` + 1, a byte write `p_wide` = 0 and its
byte in `p_wd`(7 - 0); `p_rd` (16) read in the read's data state (the ring takes it at H, the bus unit's D likewise): a
combinational read of the peripheral's registers at `p_a` (7 - 0) and `p_a` + 1 (15 - 8); **`p_re`**: an SFR read's
data state (its last state, the one whose H takes `p_rd`), not for the CPU's own SFRs: a unit with a read side effect
takes it at S (RxB's "read since loaded", section 9.4); `p_flag(14 downto 0)`: the request flags' sets, one per source
in the controller's fixed order (cpu.md 3.6: CRF00 0, CRF01 1, CRF10 2, CRF11 3, EXIF0 - 2 4 - 6, TMF0 - 2 7 - 9, SEF 10,
SRF 11, STF 12, ADF 13, TBF 14), each a one-state pulse taken at S. System control's signals for the units:
**`p_rst`** (the core's /RESET, an S register), **`p_tbc`** (the time base TBC0 - 19, S), **`p_e3`**, **`p_e6`**
(the clock chain's 3- / 6-state edges at the end of this state; the unit registers' cycle lengths end on them).
Into the controller: **`p_nmi_es`** (INTM's ESNMI), **`p_wdt`** (the watchdog's request pulse), **`p_prc`** (WDM's
PRC), each with the default '0' (section 16.3).
Enables: `state_ce` (S) and `h_ce` (H) are outputs of the core; the peripheral pair of enables for HALT (two-phase.md
1.2) is not built (HALT / STOP are not built).

**The instants are the core's** (cpu.md 6.1): every unit stores a write at the S that
ends `p_we`'s state (state 1 of the SFR cycle) and gives its read word for the H of `p_re`'s state (the cycle's last);
no unit shifts these instants. A unit whose pins need another timing adds a pin register of its own: today the serial
unit's TxD, /SCK and receive-clock registers at H (section 9.3) and the external interrupts' samplers at H (section
12.2). A timer / count-unit register's write is stored at that instant too and held in the unit for its unit's clock
edge (the edge the cycle ends on, cpu.md 6.1; sections 14.3, 15.3): the unit registers are clocked by the chain's
edges, not a shifted write instant.

**The byte rule** (`rtl/upd78312_periph_pkg.vhd`): a unit register at address A is written by a byte write to A or by
a 16-bit write to A - 1 (A odd); a unit's read word gives FFH in every byte it does not hold, and `upd78312_mcu` joins
the units' words with AND (an address without a register reads FFH, cpu.md 8 item 25). **Constants** for latencies
known only from the captures: `SER_TXD_DELAY` 3, `SER_STF_DELAY` 6, `SER_RX_DELAY` 3 (range 3 - 4), `INT_SAMPLES` 2,
`CU_CLR_DELAY` 7 (range 7 - 8), `AD_START_ST` 4 (range 4 - 5), and the manual's `CU_PIN_SAMPLES` 3, each with its source in the package. **The generic** `MANUAL_ONLY` (cpu.md 7: the functions known from the manual only, one generic
for all; default off: then the core has only what a chip record has checked) is on `upd78312_chip`, `upd78312_mcu`, `upd78312_serial`, `upd78312_ports`,
`upd78312_timer`, `upd78312_count`: the serial clock taps n = 2 ... 7, the I/O-mode reception, the real-time port's TRG
write, TO0, the count unit's pin modes 1 - 4 and external clock, COV / CUF, the capture on EXIFn and on TBF (sections 9,
10, 14, 15).

### 1.5 The strings' way out

**The strings' way out** (cpu.md 3.2.2, 7; two-phase.md 5.1): the condition `xit` = a request the sequencer may take
(not behind the 01 prefix); taken, it leads to five words the generator appends behind the last row and all `xit`
decisions share: `PC>TA dec.w · L>TA dec.w spc · L>PC · RC>TA pa.b J · Jf`. Every string has it (MOVBK, MOVM, the
CMPBK and CMPM strings from the rows; XCHM and XCHBK through the generator).

### 1.6 Registers not in the documents

Core `rom_q`, `ra0` (RA as the block RAM's own output register and the byte select; two-phase.md 2.3 lists RA);
the second port's `mrom_e`, `mrom_o` (the block RAMs themselves, at H), `mb_q` (H), `mw_p`, `mw_a`, `mw_d`, `mw_be` (any clock: the second
port, section 1.7);
`ic.nmi_c` (NMI's chain, 3 S stages: at the sequencer 6 states behind the pin's edge, cpu.md 3.6.4; two-phase.md 2.4
names it "the chain to the request"); `sys.xc`, `sys.phs`, `sys.h_ce`, `sys.s_ce` (the clock generator, two-phase.md
2.5). All in `phases.txt`. The others the core has beyond the first build are in the documents now: `ic.alvl`,
`ic.asrc`, `ic.nmi_is` (two-phase.md 2.4), `biu.jf`, `biu.xf`, `biu.w2`, `biu.k_hi`, `biu.plw` (two-phase.md 2.3),
`sys.rsq_r` (two-phase.md 2.5). Not in two-phase.md (the controller's take and the watchdog, section 16): `ic.ph0` (the scan's
2-state phase), `ic.fd` (a set waiting for the phase), `ic.fl1`, `ic.rdl` (the flag read of the cycle's first state),
`ic.nmi_f` (NMI's filtered level), `ic.wdt_p`, `ic.wdt_is`, `ic.inmi_w` (the watchdog's request, in service, offered).

### 1.7 The internal ROM's second port (a core addition)

The chip has no such port. The core has it for a system that loads the internal ROM's contents at run time instead of
building an image into its configuration: the internal ROM is two block RAMs `mrom_e`, `mrom_o` of 4 K bytes each (the
even and the odd bytes of the 16-bit words; type `mromb_t` of the tables package; one RAMB36 each, as the ROM was: a
word-wide RAM with byte enables took four in Vivado), and:
- **generics `MROM_INIT`, `MROM_IMG`** (`upd78312_core`, passed through `upd78312_mcu` and `upd78312_chip`): the core
  names no ROM image and builds with none. `MROM_INIT` false (the default everywhere) = all zero at configuration,
  loaded through the second port; true = the image `MROM_IMG`
  (`std_logic_vector(0 to 65535)`, the 8 192 bytes in address order, byte a = bits 8a to 8a + 7 with its bit 7 first,
  as a hex string literal of the image reads). A bench that wants the chip's image passes both:
  `tb_core`, `tb_mcu` and `fw/itest/tb_itest.vhd` (on `upd78312_chip`) take `MASKROM_IMG` from
  `upd78312_maskrom_pkg`, which `tools/gen_maskrom.py` writes from the test ROM (`fw/irom-test/README.md`, an image of
  our own: the vectors' hand-over to the external memory) into `build/` (never committed). Why a flat
  `std_logic_vector`: GHDL and Vivado both take a generic of that type with any default; an array-of-bytes generic
  would need its type in a package every instantiation names, and a file name (`textio` at elaboration) ties the core
  to a file format and a path;
- **the second port** `mrom_we`, `mrom_wa` (13-bit byte address), `mrom_wd` (8), `mrom_ra` (13), `mrom_rq` (16): a byte
  write is taken at any clock into `mw_p`, `mw_a`, `mw_d`, `mw_be` (the lane from the address's bit 0) and
  committed at the next H into that lane; at an H without a write the port reads the word at `mrom_ra` into `mb_q` (`mrom_rq`). Both
  ports act at H only, so the block RAM stays in the one constraint (its enables and write enables are 0 while both
  phase enables are; `mw_*` are single-cycle: `syn/single_cycle.txt`). The port's rule: at most one write per state.
  Unused (the inputs' defaults: no write, address 0) the core is the chip: every instantiation in this tree leaves the
  port open.
- The read side (RA at H, `rom_q` / `ra0`, the byte select) is unchanged in behaviour and timing.
- No test bench of this tree writes through the port: its test belongs to the system that uses it.

### 1.8 The special forms' write: STBC and WDM

`MOV STBC,#byte` (09 44) and `MOV WDM,#byte` (09 42) are four bytes, the third the complement of the fourth [DS
encodings p.7-59]; the two registers are written "only by executing a special instruction" [M p.210, p.175]. The core
(cpu.md 7, open-questions.md 7 (a)):
- **the comparator** is in the operand former (`rtl/upd78312_seq.vhd`, `upd78312_form`): `o_spw` = the address rule
  7 (FF44H / FF42H, which only these two forms use; no class-ROM bit) and the latch's `b2` (the third byte) = NOT
  `b3` (the fourth, the data byte): one 8-bit
  comparison of two bytes the instruction latch holds from the row's first word to its end;
- **its result** is taken by the bus unit with the cycle's kind at the S that ends the write's T1 (`k_ok`, an S
  register, `phases.txt`; 0 for every fetch): in the write's data state, the next row's first word, the instruction
  latch already holds the next instruction;
- **the gate**: `sfr_we` (and with it `p_we` and system control's STBC store) is given for a cycle to FF42H or FF44H
  only with `k_ok`. A wrong check byte and every other write to the two addresses (MOV sfr,#byte, SET1 sfr.bit, a
  16-bit write) run their cycles as they are (address, length, the write data on `p_wd`) without the write enable; the
  instruction's states are those of a write that happens. Reads are not touched.

Gate 2's group CONTROL judges it (section 2.3): each form with the right check byte, with the check byte equal to the
data byte and with the complement's bit 0 / bit 6 flipped (each read back by the very next instruction; each wrong
one's cycles equal the right one's in kind, state and address), and the ordinary MOV sfr,#byte / SET1 sfr.bit to
FF44H / FF42H.

## 2. Verification

Checks: `docs/checks.md`, level-2 line `cpu` (`check-hdl-cpu-quick`); the core's other gates are level 3 there.

The judges are the chip's captures at the pins (gate 1, the stored records of section 2.15), the manual (gates 2 - 5,
the unit benches) and the chip's stored function tests (section 2.16). Every expectation is computed from a document
or a stored capture, never from a run of the core; no file of the core and no gate reads the Python machine.

### 2.1 The gates

Gate 1: the captures (section 2.2). Gate 2: the manual's instructions and Table 10.1's state counts (sections 2.3,
2.4). Gate 3: interrupts (section 2.5). Gate 4: external word cycles and /EA low (section 2.6). Gate 5: the wait
input (section 2.7). The phase monitor (section 2.10) runs inside every gate run. The writers check
(`tools/writers.py`) is a rule of the design: no `case` on a whole latch or queue byte outside the generated tables,
no mod / rem / division, no file of the core reads the machine. The peripherals' benches, the replays and the monitor
image (section 2.12), the function tests (section 2.16). The CPU gates run on `ghdl`'s mcode back end (workaround 11);
the test bench runs at XP = 1 clock per crystal period by default (`XP=4` gives four). A gate's verdict is its last
line (`gate2: PASS`); any failing check, an open state-count entry included, fails gate 2.

### 2.2 Gate 1: the captures

**Gate 1** (`tools/gate1.py`, its docstring is the specification) compares, cycle by cycle in order: kind (- R W; the
capture cannot tell a fetch from a data read), the address byte, the data byte; every capture cycle must be matched.
The time floats: d_i = the chip's distance from cycle i - 1 to cycle i less the core's (crystal periods); d_i != 0 is
an offset change, classed **rom** (the core's PC below 2000H in a state between the two cycles: a ROM stretch, its
first cycle after included), **refresh** (a core refresh cycle between them, or a chip refresh request by the time
base's rule placed on the chip's state numbers through the offset so far: the captures carry no /RFSH), **unit**
(behind a cycle to a count-unit / timer-unit register, whose length ends on the clock chain's edge) or **elsewhere**
(fails). The rom changes: each capture's cycle 3 (the fetch of 2000H behind the ROM's reset routine), +24 periods =
3 states at fXX / 8 (`rom-fetch.md` 2.4). The refresh changes are pairs in which both sides have a refresh, the chip's
predicted request between one pair of cycles, the core's refresh cycle between the next. Reference:
`gates/gate1_base.txt`. The captures: the monitor's 4 reset captures and the 24 reset-phase captures r1, r2.

### 2.3 Gate 2: the manual

A directed program from /RESET (`tools/gate2.py`, `tools/gate2_cases.py`, groups MOV8, ALUMEM, ALUS, ALURR, WORD,
INCDEC, SHIFT, BIT, BRANCH, BITBR, CALL, STACK, STRING, CONTROL, UNDEF). Every expectation is computed from the
manual's definitions (the operation and flag columns [DS p.32 - 43], the addressing modes [M p.320 - 327], the
instruction pages; where the manual is silent, cpu.md, named at the case); operands with carries out of bit 3 / 7 /
15, overflow, borrows, zero results, flags preset to the opposite of what an unchanged flag must show; every memory
mode and register variant, internal and external memory, the saddr area FF00H - FF1FH (an SFR cycle), the strings'
way out with a request, the bit branches both ways, the undefined opcodes and 09 80 - 09 97 (section 4.6; for 09 82's
`DECC` the read and the write between marker writes, also from internal RAM, where the read gives the external
memory's byte), POPU whose popped PSW selects another bank (the expectation is the chip's function tests', cpu.md),
the special forms of section 1.8 with the right and wrong check bytes (group CONTROL). SFR operands come from a
scratch device in the test bench (workaround 9); CALLF and CALLT with TPF = 0 run with /EA low (workaround 10). The
program assembles with the vendored assembler (`asm/asl-current`) and stops on the assembler's overlap warning and
when its listing's encodings of ADD ... CMP saddr,saddr or SUBW AX,sfrp disagree with the data sheet.

**Coverage.** Every gate run writes the test bench's coverage (`tb_core.vhd`, generic COV): classes started,
micro-addresses run, ROM B words read for a running word, both sides of every branch entry, per class the row lengths
in words, and (`gate2.cov.rows`) one line per row run with its class, words and start PC; `tools/coverage.py table`
writes `gates/coverage.txt`. Gate 2 fails when a class that is not excluded was not run. **The exclusion list**
(`gates/gate2_exclude.txt`, 52 classes): the entries section 6 lists as not built (INT CS, INT TPF, the eight MS rows,
STBY) and BRKCS, RETCS (context switching); the classes no opcode starts (the sfr forms: behind the 01 prefix the
saddr class runs with `pre`; `MOVW rp,!addr16`), the six other names of the condition branches (BE, BL, BNE, BNL, BPE,
BPO). Of the manual's instructions (its appendix A's mnemonics) only BRKCS and RETCS are not run (not built).

### 2.4 Gate 2's state counts

Gate 2 compares every class, form and condition it runs with Table 10.1 (the rule and the classes that differ:
section 4.7), writes the table to `build/hdl/cpu3/counts.txt` (kept as `gates/counts.txt`) and prints every entry
that is open; an open entry fails it.

### 2.5 Gate 3: interrupts

Two programs from the manual and cpu.md. STRING: the six strings run with and without a request: the results equal
the manual's in both runs, the handler once inside the string, the pushed PC the string's own address. EI: a request
pending under DI is taken in place of the instruction behind EI. VECREAD: a higher request raised around the lower
one's vector read; each handler once. RACE and NMI (the rules of sections 4.2 and 4.3): a request withdrawn by the
next instruction (mask write, flag clear, level change, DI, CLR1 PSWH.1, POP PSW with IE = 0, MOV PSWH,#00H) at every
distance: the handler at most once, ISPR and the flag right in it and behind it, its pushed PC a boundary the case
allows; NMI with IE = 0 / 1, during a maskable handler, a second edge during NMI's routine, a maskable request during
it (held until NMI's RETI [M p.195]), NMI's edge swept against a maskable request's pulse. Requests come from a
stimulus device in the test bench: a write of d to FD80H + i raises `p_flag(i)` for the one state that ends d states
after the write's strobe (workaround 5); a write of d to FD8FH lowers `nmi_n` for 4 states (workaround 8).

### 2.6 Gate 4: external word cycles and /EA low

`tools/gate4.py` (the rules of section 4.1): word instructions at m = 3 from /RESET with MM = 37H, 07H, 17H, 27H and
with /EA high (the results, the two byte cycles even / odd back to back, each 4 + m states), word reads with refresh
every 16 states (some with a refresh between their two cycles), EXIF0, CALLT and BRK through the external tables, /EA
switched at run time (workaround 8). It prints, not judges, the reset's J in state 23 (the manual's 41, section 4.1).

### 2.7 Gate 5: the wait input

`tools/gate5.py` (the rules of section 4.5): one program from /RESET at fXX / 8 and fXX / 2, m = 0 ... 3, with wait
patterns at and one clock off the decision edges (gate5.py's docstring names them). The test bench's wait device
(`tb_core.vhd`, `WDEV`) drives `bus_wait` in every external cycle and gives `bus_din` the byte only in the last
state's first half. **Expected from section 4.5's table** (never from the core's log): per cycle the strobe's span,
`bus_a` / `bus_we` held, the time base 2 + m + k states on, the program's stored results. Run B (`WCPL`: `bus_wait`
high in every clock outside an external cycle) must equal run A line for line; run C (`WSTUCK`: `bus_wait` never
falls): the first armed cycle never ends and the bench's bound stops the run. The wait device names a cycle's kind in
its counts by external names (`k_fetch`, `k_hi`, `rf_act`, the word's `dbl`); no expectation depends on them.

### 2.8 The quick tier

`check-hdl-cpu-quick` (its parts: `docs/checks.md`, the Makefile) leaves out, and only the full set
`check-hdl-cpu-gates` (level 3) runs: gate 1's families r1 and r2 (the reset-phase captures at fXX / 8, the refresh
counts at RFM's other periods), gate 3's long sweeps, the replay of every stored record but b12 / b12b (section 2.15),
four clocks per crystal period.

### 2.9 The planted faults

No recurring plant run (`docs/checks.md` rule 3: a fault is planted once, when its check is written or rewritten, and
must fail with its own message; recorded in the commit).

### 2.10 The phase monitor and the constraint

**The phase monitor** (`tools/phasemon.py gen`, the test bench's `tb_phasemon.vhd`; in every gate run): `phases.txt`
lists every register with the edge it loads at; the monitor has one process per listed register, which waits for a
change of that register and judges it against the edge code the falling clock edge before it sampled; the counts and
the first 20 violations go to the run's `.phases` log (`check-hdl-cpu-phases` reads them). Its static part parses the
RTL (comments stripped): every signal assigned in a clocked process must be listed.

**The one constraint** (`tools/mcpgen.py xdc`, generated from `phases.txt` at every build; a design that instantiates
the core needs the same set under its instance path): every
register `phases.txt` lists at H or S, each by its own cell pattern, with every named cell's children (a LUT RAM
macro's primitives are the timing endpoints); 8 (setup) / 7 (hold) between them; the held inputs (`bus_din`, `p_rd`,
`p_flag`, the EA strap) by name. Every other sequential cell is single-cycle and must match `syn/single_cycle.txt`
(the clock generator, the phase enables, the second port's `mw_*`, wrapper registers). `tools/mcpgen.py check` proves
the set on a netlist dump (`syn/mcp_dump.tcl`): no cell of the set can load while both phase enables are 0, every
sequential cell maps to a listed register or to `single_cycle.txt`, the constraint's set equals the H / S registers'
cells.

### 2.11 The gates' inputs

The stored captures are read at the places `model/tools/need.py`'s table `INPUTS` names (`docs/checks.md`, "Inputs
outside the tree"); they are not in git. The chip's function-test data is in the tree (section 2.16).

### 2.12 The peripherals' benches

`tools/build_periph.sh` compiles the units, the joined chip and their test benches (each with its own phase monitor;
the core's registers under `dut.mcu.core` in `tb_mcu`; `tb_trep` for the replays); `tools/mcu_run.py` and
`tools/capreplay.py` run them and compute every expectation from the documents or the stored captures (never from a
run):

- **`units`**: `tb_serial` (section 9.5), `tb_ports` (section 10.4) and `tb_timers` (sections 12 - 15), each with
  `MANUAL_ONLY` off (the default) and on; `tb_adc` (section 17.4) once.
- **`capreplay.py units`** and **`capreplay.py run`**: the stored records (section 2.15).
- **`prog`**: `tb_mcu` (the core, the units, a memory model of the test board: workaround 15) runs `tb/mcu_prog.asm` from /RESET behind
  the mask ROM's reset code: the units' SFRs read back, P1's input bits, P0 with a real-time nibble, a 16-bit read of
  PM0 / PM1, four bytes at 31 250 baud (384 crystal periods per bit, the real ratio at XP = 1) each echoed + 1 by the
  SRF interrupt (vector 0024H) with SEIC's flag clear behind it (RxB's read reached the unit through `p_re`); the pins
  at the end (workaround 16).
- **`timers`**: `tb_mcu` runs `tb/mcu_timers.asm`: timer 1's TMF2 through vector 0012H (TMF1 beside it, TO1 read
  back through P37), INTE0's fall through 0004H (its rise none), NMI on its rising edge with ESNMI = 1, TRG (INTE2's
  rise starts timer 0, TMF0's vector 000EH, EXIF2 set), CRF00 through 001AH, the watchdog's window request through
  000AH, TBF through 000CH; the bench's pin script (`PINF`) moves P20, P21, P23 at fixed states.
- **`remon`** (`check-hdl-cpu-remon`): the unmodified monitor image `build/remon/remon.bin` on `tb_mcu`: the hello at
  reset, ping, read 2000H (the EPROM), read 0000H (the internal mask ROM, /EA high through the P0.4 net), write C000H
  and read it back, every message 8N1 at 31 250 baud, the replies as `fw/remon/README.md`'s protocol gives them.

### 2.13 The peripherals' planted faults

As section 2.9: planted once by their own bench (`docs/checks.md` rule 3), recorded in the commit.

### 2.14 The peripherals in the phase monitor and the constraint

`phases.txt` lists the units' registers: the serial unit's TxD, /SCK and receive-clock pin registers and the external
interrupts' samplers `z` at H, every other unit register (ports, time base, timer, count unit, the controller's,
the A/D converter) at S. The static check covers every file of `rtl/`; each test bench's monitor covers its own
instances. `tools/mcpgen.py xdc --top TOP` writes the multicycle constraint for the joined chip (`mcu`, `chip`) and for
a unit alone (its SFR port's wrapper registers held, its pins single-cycle).

### 2.15 The stored captures replayed (`tools/capreplay.py`, `tb/tb_trep.vhd`)

**r7/b12 (4 records) and r7/b12b (2)** (`fw/periph/tmtake.asm`, cpu.md 3.6.3 [C: B12]): timer 0 at fCLK / 6,
MD0 = 0028H (a period of 246 states), started behind the marker, 40 underflows polled by `BT TMIC0.7` 20 states apart,
cleared by `MOV TMIC0,#47H` at each find (that write the scan's phase for the next one; B12b an odd delay behind every
other clear). `capreplay.py units` plays every SFR cycle of the record (MD0, TMC0, TMIC0 writes and reads, their kind
from the program's listing) at its own state on `upd78312_timer` and `upd78312_ic` (`tb_trep`), the clock chain's
phase swept 0 ... 5: every poll's bit 7 must be the record's at exactly one phase, the one the record's TMC0 write
cycle length gives (its cycle ends on a 6-state edge). It fixes the request latency (section 16.1) and one timer
period.

**`capreplay.py run`: the records on the joined chip** (`tb_mcu`'s cycle log `CAP`): the record's program
(`fw/periph/*.asm` with MARK, at C000H, its parameter bytes at C0F0H from the record's `.json`) called from a boot
stub with the monitor's settings (MM = 07H, RFM = 00H, STBC = 00H, SP = DFFFH: `fw/remon/remon.asm`) behind the mask
ROM's reset code; every cycle behind the marker write compared with the record in kind, address byte, data byte (a
fetch's data only where the listing defines the byte) and state; the chain's phase against the program moved by the
stub's prologue until a run reproduces the record. **The gate set**: r7/b12, r7/b12b, 75 of the 129 sfrseq records of
r2 - r5 (`fw/periph/sfrseq.asm`: a list of SFR writes, samples of one SFR, a second list; P18 count unit, P19 timer
unit and one-shot, P22c / P22d, P23b, P25, B2, B5; `SFRSEQ_GATE`: count-unit and timer-unit writes and reads, each at its state, fix
the unit cycle lengths of section 15.3 and the order of fetch and data cycles of section 1.3) and A28's 16 adsync
records (section 17.4). `record()` ends a record at the program's return; a data read outside C0xxH that the scope's
decoder calls a fetch is named per program (`NOT_END`).

**Not in the gate set** (54 sfrseq records, each with its first difference: `capreplay.py run sfrseq --list`): in
every one every cycle's kind, address and state is the record's; only sampled data differ, each for a value the replay
cannot know: pin levels (34 records sampling P0, P2 or P3: P23's real-time port pins, P24's serial pins, P22's P3 with
the PWM outputs, not built; the test board's pins against `tb_mcu`'s memory model, workaround 15), a register an earlier
run on the board left (13: P0L / P0H, kept through /RESET, in P23d / P23q; CPT0 in P18h; FRCC's OVF in P25o1), the time base's
absolute count (5: CPT0 / CPT1 = FRC in P18g, P22ep; P19e1 - 3: the one-shot on fCLK / 128 = TBC6's fall), and the
one-shot's fCLK / 12 divider, whose phase the core clears at /RESET [O] and the chip carries from call to call
(P19f41, P19f44 one sample early where P19f40, f42, f43, f45 - f4A agree).

**Not replayed**, and why: q54 (INTE2's remover; analog pin records, the stimulus' edges come from the scope's analog
channel: no SFR stimulus to replay, the pin times would need `cpubus` decoding of the `.npz`); A30 / W1 (STF's take:
the serial generator's phase is a further unknown per call) and the other records of r2 - r7 with serial, RxD or pin
stimuli (txstf, txclk, rxfast, rxflags, rxe, portrmw, trg, sfrrot: their defines are not in the records' `.json`, and
the serial ones need the stimulus timing); A16 / B3 (TRG, parked in the records' own check); A4 / A5 (the watchdog
and NMI's priority: runs of seconds, and the nesting needs the sequencer).

### 2.16 The chip's stored function tests (`check-hdl-cpu-itest`, `fw/itest/README.md` "FPGA against the chip")

The 3 710 tests packed (`batches.json` in `fw/itest/results/chip_2026-11-14`, named
`chip:batches.json` by the tools) ran on the test board's µPD78312 (`docs/upd78312/test-board.md`); its result blocks (`chip:res_dev.json`: the registers
of bank 7, PSW, SP, 32 saddr bytes, 64 RAM bytes, CR00 / CR01) are the reference. `fw/itest/triage.py sim` runs every
batch on `upd78312_chip` (`fw/itest/tb_itest.vhd`: the monitor's own init, then CALL C000H; ghdl-gcc), `triage.py
gate` compares exactly the batches' 3 710 tests (the quick form: exactly its 378, `--quick`; a missing or an extra test
fails), every block, CR00 / CR01 included: equal, or on the exception list `fw/itest/exceptions.txt` (one line per test:
its class, the core's exact differing bytes `FIELDbyte:CORE/CHIP`, the reason), and each listed test must differ in
exactly its pinned bytes (equal to the chip, one more byte or another value fails). `triage.py gate-selftest` plants on
the reference itself: the pinned results (must pass), an undocumented difference, one more changed byte in a listed
test, another value at a pinned byte, a listed test equal, a one-result run against three, the quick form one test
short or long (each must fail).

**The exception list** (2 tests; the full gate passed on it: 3 708 equal, the 2
listed): test 1821
(09 92 26 D1: the core runs the chip's row `DECC` and gives C - 1 as the chip; the chip also leaves FFH at D104H, which
nothing explains: `ram4:0b/ff`, `docs/upd78312/generic-audit.md` row 2) and test 44 (XOR A,PSWL through the 01 prefix:
the chip reads the next opcode byte, the core the PSW, cpu.md 7). The other 31 tests of 09 80 - 97 (1800 - 1831) are
equal (the two batches 1782 - 1835 simulated alone): the core runs the load / store encodings and `DECC`
as the chip does (section 4.6).

**The quick form** (in `check-hdl-cpu-quick`): the 14 batches with a test of POPU, PUSHU, POP, PUSH, RETI, RETCS,
BRKCS, SEL or SWRS (`triage.py sim --quick`): the bank switches, the PSW as a list slot, the stack forms, which the
manual cannot judge.

### 2.17 The lint (`check-hdl-cpu-lint`, `tools/lint.sh`)

GHDL analyses the RTL and synthesises the whole chip (`upd78312_chip`, with `MANUAL_ONLY` false and true); Verilator
then checks the Verilog netlist GHDL wrote, for combinational loops, which GHDL 5.0.1 does not report. Every warning
counts as an error, but the few `tools/lint.sh` names with its reasons. It takes seconds and needs nothing from outside
the tree.

| Found by (one planted fault each) | Fault |
|---|---|
| GHDL's analysis | an incomplete sensitivity list, a subprogram's unused variable |
| GHDL's synthesis | a latch, an undriven signal or bit, two drivers, unequal widths |
| Verilator | a combinational loop: in one signal, over two signals, over two units |

Not found: a delay (`after`) in the RTL, which synthesis ignores, and a signal nothing reads. The test benches are not
linted.

## 3. Limits and the synthesis numbers

A design that uses the core synthesises it in its own build; a block synthesised alone explains a failure there.
The figures below are the last out-of-context runs (Vivado 2026.1, xc7s25ftgb196-1, 98.304 MHz, the hierarchy kept;
the runs of 2026-12-03 to 05; the per-block synthesis scripts that made them are no longer in the tree).

### 3.1 The core

Hard limits (a stop rule): the core above 2 700 LUT / 1 100 FF / 4 RAMB36 + 3 RAMB18; an entity inside the core above
twice its estimate (seq 500, biu 380, dp 690, ic 200, sys 150); the ROM part (the core less a copy without the ROM
fetch) above 60 LUT; a negative slack. Reported, with one sentence on where the LUTs are: the core above 1 800 / 750,
an entity above its estimate, the ROM part above 30. The verdict is the joined core synthesised with its five
entities kept as hierarchy.

| | LUT | FF | Block RAM | Slack |
|---|---|---|---|---|
| core | **2 015** (56 LUTRAM) | **608** | 4 RAMB36 + 3 RAMB18 (the internal ROM's two lanes as one ROM, the second port unused) | the one constraint's paths **+50.278 ns**; the single-cycle rest **+2.496 ns** |
| seq / biu / dp / ic / sys | 439 / 420 / 812 / 292 / 37 (Vivado prints system control no row of its own: sys = the core less the other four) | | | |
| the ROM part | **8** (placement noise) | | | |

Above the estimates: the core 2 015 > 1 800, biu 420 > 380, dp 812 > 690, ic 292 > 200: PSW's next value, the ALU
under `spc_v`, the former, the address path's AD, the controller's registers and its selection; in the bus unit the
read data's multiplexer and the path P. With the second port used (section 1.7) the core is 1 971 LUT, 4 RAMB36 +
3 RAMB18 (the lanes 1 RAMB36 each), in a larger design that meets timing.

### 3.2 The peripherals

A unit alone: its SFR port's wrapper registers (standing for the core's S / H registers) are held inputs, its pins
single-cycle. The rule: no latch, no negative setup or hold slack; no LUT limit (the estimates of section 3.1 are
the core's).

| Entity | LUT | FF | Block RAM | Worst setup / hold slack |
|---|---|---|---|---|
| `upd78312_serial` alone | **152** | 140 (the unit 107) | 0 | **+6.238 ns** / +0.177 ns |
| `upd78312_ports` alone | **211** | 170 (the unit 100) | 0 | **+6.960 ns** / +0.132 ns |
| `upd78312_mcu` (core + serial + ports) | **2 380** | 847 | 4 RAMB36 + 3 RAMB18 | **+2.149 ns** / +0.133 ns |
| `upd78312_timer` alone | **352** | 153 (the unit 116) | 0 | **+6.491 ns** / +0.171 ns |
| `upd78312_count` alone | **713** | 297 (the unit 246) | 0 | **+6.074 ns** / +0.134 ns |
| `upd78312_extint` alone | **20** | 35 | 0 | **+8.052 ns** / +0.149 ns |
| `upd78312_tbase` alone | **40** | 62 | 0 | **+7.656 ns** / +0.149 ns |
| `upd78312_chip` (mcu + the timer side) | **3 685** | 1 261 (core 611, ic 173, timer 116, count 246) | 4 RAMB36 + 3 RAMB18 | **+2.511 ns** / +0.132 ns |

The joined entities' worst path is the single-cycle `sys.h_ce` -> the register file's LUT RAM, as the core's. No
latches in any. `upd78312_adc` has no out-of-context figure of its own: synthesised in a larger design, the chip with
it is 3 700 LUT / 1 246 FF; the PWM unit (not built) about 150 - 250 LUT more by the units' sizes so far. **The count
unit's write slots `wq` are in the multicycle set**: their cells are named `wq_reg[k][field][bit]` (a record), and
`tools/mcpgen.py`'s cell pattern takes a record field's name as an index (timed in one clock they gave the chip's worst
slack, +0.548 ns on `cnt/wq` -> `cnt/crf_r`).

## 4. Reference

### 4.1 Wide data cycles to external memory

Wide = the bus unit's
`k_wide` (one 16-bit access in one micro-word). m = MM's wait states (3 after /RESET, MM = 30H [M p.222]).
Manual figures: "external memory accesses x (2 + m)" per instruction, a word counting two accesses (Table 10-3,
10-5 [M p.281, p.283]: `MOVW rp1,!addr16` = 2); "CALLT and BRK ... branch destination address from external
memory ... increased by (12+4m) states" [M p.281 (10-34)]; the vectored entry "16 when stack memory and branch
destination vector table are set in internal memory ... if the branch destination vector table is set in external
memory, 16 + 4m states increase" [M p.183 (5-2)]; reset "11 when the reset vector table is set in internal ROM or 41
when the table is set in external memory" [M p.221 (7-1)]; FFB0H - FFBFH "External access area (*) ... *: The
external memory space can be accessed by SFR addressing", its "16-bit Manipulation" column "-" [M p.75 (3-17)];
macro service, SFRP in the external access area: "1 + m" added states [M p.201, Table 5-5].

| Place (bus select, word) | Wide | External with /EA high | External with /EA low | Manual | cpu.md |
|---|---|---|---|---|---|
| `VEC`, the reset sequence's vector read at 0000H (no instruction) | yes | never (ROM) | always | 11 / 41 states to the first prefetch [M p.221] | 3.10: vector read in state 6, J in state 11; 8 item 27: "the manual's count, the internal sequence's order" |
| `VEC`, the vectored entry (`row 0 INT`: `Ra(VEC) stop · D>TA pa.w Rd`), NMI's 0002H included | yes | never | always (0002H - 0028H) | + (16 + 4m) with the vector table outside [M p.183] | 3.6.4: "the vector read (a 2-state read of the internal ROM)" |
| `VEC`, BRK (003EH) | yes | never | always | + (12 + 4m) [M p.281] | 3.1.4: "BRK reads its vector at 003EH as a data cycle whatever TPF is" |
| `jt` (CALLT table 0040H + 2n, the TPF entry): **not a data cycle**, the fetch path | (two fetched bytes) | TPF = 1: always (8000H + ...) | always | CALLT + (12 + 4m) [M p.281] | 3.1.4: the target word "through the fetch path" |
| `P`, the [saddrp] pointer (FE20H - FF1FH) | yes | never | never | - | 3.3: saddrp |
| `OP0` / `OP1` with `o_wide`: saddrp | yes | never | never | - | 3.3 |
| `OP0` / `OP1` with `o_wide`: sfrp in FFB0H - FFBEH (MOVW AX,sfrp; MOVW sfrp,AX; MOVW sfrp,#word; XCHW; ADDW ... CMPW sfrp) | yes | always | always | the area is external memory by SFR addressing; **no 16-bit manipulation is listed for it** [M p.75] | 8 item 26: "the manual's (1 + m states)" |
| `OP0` / `OP1` with `o_wide`: !addr16 (MOVW rp1,!addr16 / !addr16,rp1 of the µPD78312A) | (yes) | - | - | 10 / 8 states, 2 accesses [M Table 10.1, 10-5] | not decoded: 09 90, 91, 94, 95 load / store A as on the plain µPD78312, 09 92, 93, 96, 97 are four-byte no-operations (section 4.6) |
| `AS` with `o_ms16` (macro service, the SFR side, 16 bits) | yes | SFRP in FFB0H - FFBFH | the same | + (1 + m) [M p.201] | 3.7: "the SFR's side is one cycle also for 16 bits"; macro service is not built in the core |
| `AD` (memory operands, the stack, the macro-service memory side) | never: the rows run byte cycles (PUSH / CALL `Wa(AD,H)` · `Wa(AD,L)`, RET / POP two `Ra(AD)`, MS 16 two cycles) | - | - | Table 10-5 counts per byte | 1.2: "a push writes one word in two cycles" |

**The circuit.** The bus is eight bits wide; a 16-bit access to external memory is two byte cycles. The simplest
circuit that gives the manual's results: **the bus unit runs a wide external data cycle as two byte cycles inside
the one micro-word**: the low byte at the even address (A0 = 0), then the high byte at A0 = 1 ("the even address
contents of the vector table are set in the low-order eight bits of the PC and the odd address contents ... in the
high-order eight bits" [M p.59]; the order of the two cycles is not documented: low byte first; the chip's own 16-bit
macro-service rows read and write the memory side low byte first, address + 1 behind it [U: `row 0 MS 16`; C:
check-machine irq]). The word waits for the second cycle's last state (the existing rule "the word behind a cycle
start waits for its last state"). Each byte cycle is an ordinary external cycle of 4 + m states (marker, strobes,
pin latch); the read's low byte waits in the pin latch PL while the high byte's cycle runs and the data state
takes `bus_din & PL`; a write's second cycle drives DO's high byte. A refresh request due at the end of the low
byte's cycle goes between the two (cpu.md 3.1.2 rule 7: an external cycle waits for a refresh); no fetch and no
other cycle goes between. The kind (external) is the first cycle's: /EA changing between the two does not split
the word. The reset sequence's words obey the bus rules like every word (its `Rd` waits for the data state; J and
Jf wait for a refresh), and the sequence keeps its order: the vector read in state 6, J three states behind the
data state.

**State counts that follow from it** (m = 3 after /RESET; "core" = this circuit, compared with the manual):

| Case | Internal | Core, vector / table external | Manual | Agree |
|---|---|---|---|---|
| reset: J (the first prefetch's address cycle) after the release | 11 | 6 + 2 (4 + m) + 3 = **23** (m = 3; a refresh due inside the read adds none: it runs in the three empty states) | 11 / **41** | 11 yes, 41 **no (-18)** |
| vectored entry, the vector read | 2 | 2 (4 + m): + (6 + 2m) | + (16 + 4m) | **no (-(10 + 2m))** |
| BRK, the vector read | 2 | + (6 + 2m) | + (12 + 4m) | **no (-(6 + 2m))** |
| CALLT, the table word through the fetch path | (gate 4 prints it) | two external fetches | + (12 + 4m) | printed by gate 4 |
| a word access to the external access area (MOVW AX,sfrp at FFB0H) | an SFR cycle, 3 | 2 (4 + m): + (5 + 2m) | not defined (no 16-bit manipulation there); by Table 10-3's rule two accesses x (2 + m) | not comparable |
| macro service 16 bits, SFRP in FFB0H - FFBFH | 3 | + (5 + 2m) | + (1 + m) | **no** (not built: macro service is not in the core) |

The disagreements are reported, not tuned: the manual's external figures do not follow from any one byte-cycle
length (41 - 11 = 30 = 4 (4 + m) + 2 at m = 3; 16 + 4m and 12 + 4m differ for the same two-byte read), and no
capture has a vector or a table in external memory.

**Built** (`rtl/upd78312_biu.vhd`, `rtl/upd78312_sys.vhd`, `rtl/upd78312_seq.vhd`): in the bus unit `w2` (S: the
high byte's cycle is due), `k_hi` (S: the cycle in hand is the high byte's), `plw` (H: a wide read's low byte, taken
with PL at H of the low byte's last state); A0 of CA is 0 for the low byte's cycle (saddrp / sfrp ignore bit 0 [M
p.79]) and 1 for the high byte's; the high byte's cycle starts in the state behind the low byte's end unless a
refresh runs; while it is due the bus counts as in use, no fetch starts and the path P is owned; the word's data
state (`Rd`, the D load, `c_dlast`) is the second cycle's last state; a write's second cycle drives DO's high byte.
In system control `rsq_r` (S): the reset sequence's word, which advances only when its word runs (the words
obey the bus rules: the `Rd` word waits for the data state, J for a refresh); the three empty words between the
data state and J are words 5 - 7 (ROM B's all-zero entries 253 - 255), so the sequencer starts no row inside the
sequence. The sequencer's `run` gives a reset word no byte condition and the bus rules of any word.

### 4.2 The taken request and the acknowledge

**The manual first.** "After an interrupt request occurs, if the scan counter value matches the priority level of
the interrupt, the scan counter stops and the interrupt is acknowledged ... When the interrupt is acknowledged, after
the instruction being executed terminates, automatic save operation is performed and the interrupt service routine
is entered" [M p.186 (5-5)]; "The interrupt request flag remains set until it is reset to (0) by software or
interrupt request is acknowledged"; ISPR: "When an interrupt request is acknowledged, the bit corresponding to the
priority level of the group under which the interrupt request falls is set" [M p.190 - 191]. The manual has no
sentence on a request withdrawn after it was acknowledged and before the automatic save; its order (acknowledge,
then the instruction ends, then the save) is the core's decision: **the acknowledge acts on the request that
was offered and taken** [O]. cpu.md 3.6.1 ("A counter standing on a request that goes away ... counts on") speaks of
a request not yet acknowledged and is not touched.

**The window.** The offer (`req_r`, `sel_r`, `lvl_r`) is one state old; the sequencer takes it at a row's end; the
entry's `ack:int` is its second word. An SFR write's data state runs beside the next row's first word (cpu.md 3.1.1:
"a write word ends one state before its cycle does"), so the write of the instruction in front of the entry lands
between the take and the acknowledge: `MOV EIC0,#0C3H` (mask), `CLR1 EIC0.7` (the flag), a level change. A second
window: an instruction that clears IE in its row's next-to-last state (POP PSW: `D>PSWH Rd · gap`) leaves the
one-state-old offer standing at its row's end: the request was taken behind an instruction that ended with IE = 0.
DI and CLR1 PSWH.1 clear IE in the second of five / eight words (their offer is gone by their end); MOV PSWH,#byte
stores in its write's data state, beside the next row's first word, so its row ends with IE = 1. The manual gives no rule that takes
a request behind an instruction that cleared IE ([M p.186]'s "after the instruction being executed terminates" is
said of a request acknowledged while IE was 1, and DI "all interrupt requests other than nonmaskable interrupt
requests are pending" [M p.182]): **the core does not take a maskable request behind an instruction whose row ends
with IE = 0**.

**Built** (`rtl/upd78312_ic.vhd`, `rtl/upd78312_seq.vhd`, `rtl/upd78312_core.vhd`): the sequencer tells the
controller the take (`take` = a row's start on the request, the S at its end); at that S the controller keeps the
offered request: `asrc` (S, 4 bits: the source, 15 = NMI) and `alvl` (S, moved from the acknowledge to the take);
the acknowledge clears `asrc`'s flag and sets `alvl`'s ISPR bit (NMI: its request), the vector read names `asrc`'s
vector (a constant per source: `vec_r` and `avec` are gone). The offer reaches the sequencer as `req_r and (NMI or
IE's next value)` (`ie_nx` = the PSW's next value's bit 9, the value the PSW takes at the S of the take). A higher
request that appears between the take and the acknowledge waits for the next boundary (the entry is the taken one's).

### 4.3 NMI's in-service bit

**The documents.** cpu.md 3.6.4: NMI "sets no ISPR bit"; "Each has an in-service bit, set by its entry and cleared
by its RETI: a nonmaskable request enters only when no nonmaskable source of its own or a higher priority is in
service (NMI never nests in NMI ...)" [C: check-periph-parts A5]; two-phase.md 2.4 lists "NMI and watchdog in
service". The manual: "Other interrupts cannot be nested in the nonmaskable interrupt (NMI or WDT) service routine"
[M p.195 (5-14)]; the captures refute the sentence for NMI against the watchdog (A5) and say nothing about maskable
requests. **Built as the manual states it for the maskable requests**: while NMI is in service no maskable request is
offered (it counts as a level above level 0 in service). With that, a RETI while NMI is in service is always NMI's
RETI: it clears NMI's in-service bit and leaves ISPR alone; any other RETI resets ISPR's highest-priority bit as
before (EOS = 1 suppresses both).

**Built** (`rtl/upd78312_ic.vhd`): `nmi_is` (S): set by NMI's acknowledge (`ack:int` with the taken request NMI),
cleared by a RETI's `ack:ret` (EOS = 0) while set; NMI is offered only while `nmi_is` = 0 (a second edge stays pending
in `nmi_p` and is served behind the RETI, once); the maskable selection is empty while `nmi_is` = 1. An edge in the
state of NMI's acknowledge stays pending (the set is ordered behind the clear). The watchdog's in-service bit `wdt_is`
and the priority between the two by WDM's PRC: section 16.3.

### 4.4 One external cycle in clocks

The data sheet's AC characteristics (its table is given at 6 MHz): the chip changes its
address just behind CLK's rise at the start of T1 (the edge S), raises ALE at H of T1 and lowers it at H of T2,
lowers /RD at S of T3 and raises it at H of the last state, and needs the read data tDAID = (3.5 + n) T − 170 behind
the address. cpu.md 5.1 has the same edges measured on the chip. The core shows its address one phase later than
the chip (cpu.md 7: "A cycle's address is later than the chip's pins").

Counting: edge 0 is the S that starts T1 (the clock edge with `state_ce` = 1); "from clock j" means the edge j − 1
changed it. c = clocks per crystal period (the core's constraint needs c >= 8; a 98.304 MHz clock with a 12 MHz
crystal gives 8.192, so n crystal periods take floor(8.192 n) or one clock more); p = crystal periods per phase (1 with
CK1 = 0, fXX / 2, 6 MHz at 12 MHz; 4 with CK1 = 1, fXX / 8, 1.5 MHz; 2 for the first phase behind a write that changes
CK1, two-phase.md 7.3); m = wait states (MM bits 5 - 4: 3 after /RESET, 0 after a write of MM = 07H, as the monitor's
set-up makes it). In periods from edge 0: H of T1 = p, S of T2 = 2p, H of T2 = 3p, S of
T3 = 4p, H of the last state = (7 + 2m) p, S at the cycle's end = (8 + 2m) p.

Measured (`tools/buscyc.py measure` on gate 2's and gate 4's programs, XP = 8 = c, zero-delay RTL; workaround 12):
every external cycle (fetches, data reads and writes, the high
byte's cycle of a wide access) has

| Signal | Clock (XP = 8, fXX / 2, m = 0) | In general (periods from edge 0) |
|---|---|---|
| the path P holds the cycle's address | from clock 1 (every cycle but the high byte's, whose address is CA with A0 = 1: a register) | from S of T1 + its settle time |
| `bus_a` = CA | from clock 17, held to the next cycle's S of T2 (fXX / 8: 65) | from S of T2 = 2p |
| `bus_as` (the marker `ah` and not `cact`) | clock 17 to 24 (fXX / 8: 65 to 96) | S of T2 to H of T2 |
| `bus_we` = `k_wr` | from clock 17 (with CA) | from S of T2 |
| `bus_rd` / `bus_wr` | clock 33 to 56 (m = 1 ... 3 at fXX / 8: to 288, 352, 416) | S of T3 to H of the last state |
| PL, D, the decode take `bus_din` | edge 56 | H of the last state, (7 + 2m) p |
| `bus_din` must be stable | from edge 48 | 8 clocks before H of the last state (the held-input constraint `r_d`, section 2.10) |
| `bus_a` while the strobe is high | unchanged in every cycle | |

These are the edges a system's bus logic works from (section 1.3); a waited cycle stretches by section 4.5.

**Per address source: when it is valid on the path P in T1** (the sources of `upd78312_biu.vhd`'s `addr_p` and
`fsa`; edges from `phases.txt`). No source is formed at H of T1: every one is an S register or a combinational
function of S registers, of H registers loaded in an earlier state, and of the register file, which is written only at
H by a transfer and never in a state whose own transfer reads it (one port, two-phase.md 3). The measurement's "from
clock 1" is the same statement for the cycles the two runs have.

| Cycle kind | Address source | Its registers (edge) | Valid on P from |
|---|---|---|---|
| fetch (external) | SPC; in a branch word's state the target `tgt` = BT, or the CALLT / TPF table address from the former (`opr.mpp`, CCW.TPF) | `biu.spc` S, `biu.bt` S, `seq.il0` - `il3` S, `seq.frm_r` S, `ic.ccw` S | S of T1 |
| fetch behind `J` (`Jf`; the chip's doubled first state in `J`) | SPC, loaded with the target at the S that ends `J` | `biu.spc` S | S of T1 (the chip: S of `J`, one state earlier; cpu.md 7) |
| data read / write, `Ra(AD)` / `Wa(AD)` | AD; when the same word transfers into AD (`SP>AD Wa(AD,H)`, `RMP>AD,TA inc.w Ra(AD)`), the ring: SP, PC, L, Q, PSW (S), the file, D (H, loaded in an earlier data state: a word with `Ra` cannot run in a data state) | `dp.ad_r` S; the ring's sources as named | S of T1 |
| data, `Ra(AS)` / `Wa(AS)` (macro service, not built) | AS, loaded by `RMC>TA,AS` two words before `Ra(AS)` and five before `Wa(AS)` in every MS row | `dp.as_r` H (an earlier state) | S of T1 |
| data, the formed operands (`OP0`, `OP1`, `BIT`, `P`: saddr, sfr, !addr16, the bit's byte, the [saddrp] pointer) | the former from the instruction latch and the class's rule (the 01 prefix) | `seq.il0` - `il3`, `seq.frm_r`, `seq.pre` S | S of T1 |
| data, `VEC` (the vectored entry, BRK, the reset vector) | the taken source's constant vector; 003EH by the former's `o_brk`; 0000H in the reset sequence | `ic.asrc` S, `seq.frm_r` S, `sys.rsq_r` S | S of T1 |
| the second byte cycle of a wide external access | CA with A0 = 1 | `biu.ca` S | S of T1 |
| a cycle behind a refresh | as its kind; its T1 is the state behind the refresh's third | as its kind | S of T1 |
| any, with /EA switching | the class (internal ROM or external) from `ea_n`, an input the system registers from the /EA pin (on the test board the P0.4 net) | input | S of T1 |

So for every row the address can be valid on the path P from the start of T1 plus the logic's settle time, which the
existing 8-clock constraint bounds by H of T1 (P feeds RA, an H register). No row has an address that appears only
later; no row has to be hidden in an average.

### 4.5 The wait input `bus_wait`

`bus_wait` is an input the chip does not have (it has no ready pin; cpu.md 7): high in the clock that ends at the S in
front of an external cycle's last state, it inserts one more wait state of the kind MM's are; tied low the core is the
chip. A system raises it for an external access whose data are not there yet (a memory slower than MM's waits allow).

**The manual** (MM [M p.228 - 229]; the bus timing [M p.495, DS p.7-23]):

- **So:** a wait cycle lengthens by one T exactly the times that span the strobe's low level, and none of the times
  before /RD, /WR fall or after they rise. A wait state is one whole state inserted while /RD or /WR is low, between
  their fall (S of T3) and their rise (H of the last state): the address stays, ALE stays low, a write's data stay, and
  nothing is taken (the data are taken at /RD's rise only: tDAID). Which state is "repeated" is not visible at the pins:
  every state between /RD's fall and the last state is the same there. cpu.md 5.1 counts the last state T4 + n.
- **In the core** (`rtl/upd78312_biu.vhd`): MM's waits are the cycle's length `k_len` = 4 + m (an S register loaded with
  CA); `cs` (S) counts the cycle's states, and the state with `cs` + 1 = `k_len` is the last (`lastl`, combinational
  in the state; `last` with the unit registers' rule). For an external cycle nothing else reads `cs`: T3 (`cs` = 2) and
  every programmed wait state are the same state (strobe window `sw` = 1, `sh` = 1, PL closed, `bus_a` / `bus_we` /
  DO unchanged, no fetch: the path P is owned while an external cycle is in hand). **The input's wait state is one
  more of them**: the bus unit holds `cs` at the state in front of the last (`cs` = `k_len` − 2: T3 at m = 0, the last
  programmed wait at m >= 1); the next state is that state again.

**The decision edge.** "Wait or last" for the next state is decided at the S that ends the state with `cs` + 2 =
`k_len`: D_0 = the S that starts T4 + m, (6 + 2m) phases behind the S that starts T1 (edge 0). The register that takes
the decision is `cs`, an S register (`phases.txt`: `biu cs S`); with j input waits the next decision is D_j = D_0 + 2j
phases. `bus_wait` must hold its value in the clock that ends at D_j, i.e. it is a register that changed at D_j − 1 at
the latest; changed at D_j it is one clock too late for D_j (and if D_j was the last decision, the cycle's last state
runs and the input is not looked at again in this cycle). The programmed waits run first and the input is looked at
only where the cycle would end: an input wait raised during the programmed waits overlaps them (the cycle ends at the
first D_j with `bus_wait` low; 4 + m states at the least).

**When the system can know the cycle.** `bus_as` (`ah` and not `cact`), `bus_a` (CA) and `bus_we` (`k_wr`) change at
the S that ends T1 (S of T2; section 4.4: from clock 17 at c = 8.192, fXX / 2), so the decode of the target and of
`bus_we` is valid in the clock behind S of T2; a system that registers it at R = S of T2 + 1 (and starts its slow
access there) can have `bus_wait` high from clock R + 1. The raise is in time for D_0 when R <= D_0 −
1; the margin is D_0 − 1 − R:

| c (clocks per crystal period) | p (periods per phase) | m | S of T2 | R | D_0 | last change for D_0 | margin D_0 − 1 − R | the access's time R .. V with k = 0 / 1 / 2 / 3 input waits |
|---|---|---|---|---|---|---|---|---|
| 1 (XP = 1) | 1 (fXX / 2) | 0 / 1 / 2 / 3 | 2 | 3 | 6 / 8 / 10 / 12 | 5 / 7 / 9 / 11 | **2** / 4 / 6 / 8 | m = 0: 2 / 4 / 6 / 8 clocks |
| 1 | 4 (fXX / 8) | 0 ... 3 | 8 | 9 | 24 ... 48 | 23 ... 47 | 14 ... 38 | m = 0: 14 / 22 / 30 / 38 |
| 4 (XP = 4) | 1 | 0 ... 3 | 8 | 9 | 24 ... 48 | 23 ... 47 | 14 ... 38 | m = 0: 14 / 22 / 30 / 38 |
| 4 | 4 | 0 ... 3 | 32 | 33 | 96 ... 192 | 95 ... 191 | 62 ... 158 | m = 0: 62 / 94 / 126 / 158 |
| 8.192 (98.304 MHz / 12 MHz) | 1 | 0 | 16 | 17 | 49 | 48 | **31** | **30 / 47 / 63 / 79 clocks = 305 / 478 / 641 / 804 ns** |
| 8.192 | 1 | 1 / 2 / 3 | 16 | 17 | 65 / 81 / 98 | 64 / 80 / 97 | 47 / 63 / 80 | m = 1: 478 / 641 / 804 / 977 ns |
| 8.192 | 4 | 0 ... 3 | 65 | 66 | 196 ... 393 | 195 ... 392 | 129 ... 326 | m = 0: 1 312 / 1 973 / 2 645 / 3 306 ns |

(The rows at c = 8.192 at the fewest clocks n crystal periods can take, floor(8.192 n).) **The raise always arrives
in time**: the first decision of every external cycle is two states behind S of T2 (no external cycle is shorter than
4 states), so the margin is at least 2 clocks at one clock per crystal period and 31 clocks at c = 8.192, fXX / 2,
m = 0. No row has a decision edge before a system registered at R can know the target.

**The access's time** with k input waits is R .. V, V the edge at which the system takes the byte and drops
`bus_wait` (one register edge for both): V <= D_k − 1; an answer that comes one clock before V may thus come up to
29 / 46 / 62 / 78 clocks behind the request for 0 / 1 / 2 / 3 waits (c = 8.192, fXX / 2, m = 0).

**The cycle kinds.** Every kind has the same edges from S of T1 (section 4.4): a fetch, a data read, a data write (the
input acts on writes as on reads: it is general), the low and the high
byte's cycle of a wide external access (each its own cycle with its own T1 ... last state and its own decisions; the
high byte's T1 is the state behind the low byte's last, or behind a refresh between them), a cycle behind a refresh
(its T1 is the state behind the refresh's third), a cycle behind a doubled first state (the `dbl` word's state is in
front of T1 and shows nothing at the core's bus, cpu.md 7; the cycle's own edges are the same). Internal cycles
(internal RAM, SP / PSW, SFR and the unit registers, a ROM data read, an internal-RAM fetch), the internal ROM's
fetches, J's address state and the refresh cycle are not external cycles: `bus_wait` must change nothing in them.

**The paths.** (1) CA (S) → `bus_a` → the system's decode → its wait register: one clock; a single-cycle path of
the joined design (the generated multicycle constraint names only the core's H / S registers as ends). (2) The wait register → `bus_wait` → `cs`: `bus_wait` changes at any clock (the controller's
`valid` comes at any clock) and `cs` loads at any S, so it is a **single-cycle path**, not a held input (the held list
of `tools/mcpgen.py`, `r_d` / `r_p` / `r_f` / `r_e`, does not get it). In a joined design the system's wait register
→ `cs` is timed in one clock; in the core's out-of-context synthesis a wrapper register `r_w` stood for it
(`syn/single_cycle.txt`, `^r_\w+_reg`; in the "single-cycle rest" slack of section 3.1). The generator's rule needs no
change.

| Part | During an input wait | The same as an MM wait state? |
|---|---|---|
| the fetch queue | no fetch starts (`busy`), no internal-ROM fetch (the path P is owned while an external cycle is in hand: `p_own`), the queue holds; a word that needs a byte the waited fetch brings stands; the sequencer runs words that need neither bus nor byte | yes: the existing mechanism carries it |
| a refresh that falls due during the waits | `rf_pend` holds it; it starts in the state behind the cycle's last (`rfstart_c` waits for `lastl`), 3 states | yes |
| an interrupt request | the controller's flags, scan and selection (S) run on; a data cycle's word stands (`c_dcont` and not `c_dlast`), so no row ends and nothing is taken until the cycle's last state; a request is taken at the next row boundary | yes |
| the wide access's second byte | `w2` is set at the S that ends the low byte's last state, whenever that comes; the high byte's cycle has its own decisions (it may be waited again); a refresh due between them goes first | yes |
| the read data | PL, D and the decode take `bus_din` at H of the real last state only (`lastl`); in a held state the pin latch is closed (`pin` = PL) | yes |
| `bus_a`, `bus_we`, `bus_dout`, the strobes | CA, `k_wr` unchanged (they load only at a cycle's start); DO is not changed while a write's word stands; `sw` stays 1 (cleared at H of the last state), `sh` stays 1 | yes |
| the time base (TBC), the clock chain (`e3`, `e6`), the phases | count on: a wait is a state (`state_ce`, TBC + 1); the clock generator does not see the bus | yes |
| the peripherals' port | `p_we` is an internal SFR cycle's data state: not affected; a unit register's cycle ends on its unit's edge (internal) | yes |

Nothing differs from an MM wait state: the input adds states of the kind MM's waits already are, so every rule that holds
across a 7-state cycle at m = 3 holds across a waited one.

**A wait that never ends** (the slow side never answers): the core simply waits, as a chip with a ready pin would
(the time base, the controller's flags and the peripherals run on; no timeout in the core). The test bench bounds it:
`tb_core` stops after `NST` states (the runner reports a run that did not reach its end).

**As built** (`rtl/upd78312_biu.vhd`, `rtl/upd78312_core.vhd`): no new register. In the bus unit one combinational
term `whold` = `ext` and `bus_wait` and (`cs` + 2 = `k_len`), and `cs`'s count at S: `if last then cs <= 0 elsif
whold = '0' then cs <= cs + 1` (held otherwise); the input reaches only `cs` (an S register). The capture view
`lg_ale` / `lg_a` keeps the chip's names; the system's wait register → `cs` is a single-cycle path (above).

### 4.6 The core's own rows: `core_rows.txt`

**The one place.** `hdl/upd78312/core_rows.txt` (parsed by `tools/core_rows.py`) lists every place where the core's
tables differ on purpose from the chip's rows in `build/hdl/ucode_rom.txt`: a row of the core's own (laid out behind
the chip's rows), a class that runs another row, a decode entry that names another class; each entry names its item
in cpu.md 7. `gen_core.py` applies it after loading the
micro-program and writes `upd78312_layout.txt` beside the package it generates (`build/hdl/cpu3/pkg`: rows, classes, decode as laid out), which
`tools/coverage.py` reads instead of the micro-program's `row` / `cls` / `dec` lines. No row of the micro-program
and no hand-written RTL carries such a difference.

| Entry | The chip's row | The core |
|---|---|---|
| C1: 09 83, 87, 93, 97 | `NOP4`: `^4 · gap x 5 · U>DO · Wa(SFR4) $4`: a write of a byte not known (`U`) to FF00H + the fourth byte | the class of NOP4 runs the core's row `NOP4 core`: `^4 · — · — · — · — · — · — · $4`, eight words, no bus cycle: the chip's NOP4 row without its write's two words [O: the length is the chip's 09 83 row's, eight states] |
| C2: 5FH (class 21) | no row: the class table's default base 0, `row 0 INT` (the vectored entry with the controller's last taken source) | NOP's row `— · gap · gap` (three words; the decode takes the byte) |
| C2: the 2 509 two-byte opcodes of class 122 (02 E0H ...) | as 5FH | the core's row `NOP2 core`: `$2 · — · —` (three words; the second byte taken by the first word) |

`gen_core.py` stops when a class of two or more bytes has a row that takes fewer (the decode removes only an opcode's
first byte from the queue; the class table's byte count counts the bytes into PC but takes none). The core's choices
are cpu.md 7's ("Outside the manual's instructions"; open-questions.md 9). 09 80, 81, 84, 85, 90, 91, 94, 95 have no
entry: they run the chip's classes of `MOV A,!addr16` (`^4 · gap · gap · Ra(1) $4 · Rd`, tail D>R0) and `MOV !addr16,A`
(`^4 · gap · R1>DO · Wa(0) $4`), as the function tests 1800 - 1827 show (`docs/upd78312/generic-audit.md` row 1).
09 82, 86, 92, 96 have no entry either: they run the chip's row `DECC` (`^4 · gap · gap · Ra(NEXTX) $4 · D>DO Rd ·
RC>TA dec.b · gap x 4 · Wa(BBX) · gap x 4`, tail L>RC): C counted down, a read at `NEXTX` and the write of its byte
to `BBX` (`generic-audit.md` row 2, a decision [O]). In the bus unit `NEXTX` is SPC (the row waits
for its four bytes, so the prefetch pointer stands at the next instruction) and `BBX` FFBBH, both external cycles
whatever the address (q22 11, 26: the read at FExxH with /RD); the high byte FFH of `BBX` is an assumption [O: A13,
A12, A9, A8 = 1 seen, the other four bits not probed]. 09 83's form is the one override of C1 left: there a value,
not an address, is unknown, so nothing can be written.

### 4.7 The state counts against Table 10.1

**Measurement.** The test bench's coverage (`tb_core.vhd`, generic COV) writes a second file, `gate2.cov.rows`: one line
per row run, its class, its words and the PC at its start (a test-bench change; no RTL change). A row's words are the
instruction's states when no word stands (cpu.md 4.4); the 01 prefix and the row behind it are one instruction.

**Expectation** (`tools/counts.py`, from the manual only): the transcripts `docs/upd78312/timing_part1.csv` /
`timing_part2.csv` of Table 10.1 [M p.10-8 - 10-32], each entry with its CSV line and page, under the table's own
conditions: the count before "/" for saddr in FE20H - FEFFH, after it for FF00H - FF1FH (symbol (iii)); the first of
"a, b" for register indirect, the second for base / base index / index (10-7); taken / not taken (symbol (ii)); n =
the shift count, the list's registers, the string's elements until it ends (symbol (i)). The form comes from the
class (the decode) and the assembled text (`gate2.lst`); the conditions decided at run time from the program: a
branch is taken when the next row starts at its target (the listing's label), a string's n (and whether its count or
its condition ended it) is stated by the case (`gate2_cases.Cases.nstr`). Not compared (13 instances, listed at the
end of `gates/counts.txt`): a string left for a request (the manual's interrupted count is not judged: the way
out's exit words are the core's, cpu.md 7, two-phase.md 5.1) and its rerun behind the RETI (n not stated); one `MOV saddr,saddr` with only one operand in FF00H - FF1FH
(symbol (iii) gives no count for it).

**The one rule** between the two countings: manual states = the row's words + one per access to the SFR area FF00H -
FFFBH (an SFR cycle is 3 states, internal RAM 2: cpu.md 3.1.1); SP
and the PSW at FFFCH - FFFFH are 2-state cycles (none). An instance's accesses are its operation's ([DS p.32 - 43]: a
source read, a destination written, XCH / ALU / INC / DEC / DBNZ / SET1 / CLR1 / NOT1 / MOV1 to a bit / BTCLR and BFSET
when taken read and write, CMP reads only, the [saddrp] pointer is read). No other offset; no class has an exception.

**Verdicts:** `equal`; `capture overrides` (the row differs from the manual, `gates/counts_evidence.txt` names chip
evidence for exactly the row's count; the row must equal it); `accepted against the manual` (the row stands by
decision, `gates/counts_accepted.txt` names the reason: a probable misprint of the manual or a figure no
capture can test; the row must equal it); `open` (on `gates/open_rows.txt`: fails gate 2). The table:
`gates/counts.txt` (gate 2's last one; `tools/counts.py` recomputes it). Gate 2 prints the summary and every open
entry; an open entry fails it. No entry is open. Gate 2 runs every form Table 10.1 lists for a class it runs, both ends of the data-dependent counts (shifts by 0, 1, 3,
5, 7; strings with n = 1, 3, 4 and, for the compare strings, ended by the count and by the condition; branches taken
and not; the lists with 1, 3, 4 registers).

Capture overrides (the chip's count, the manual's in brackets; the source in `counts_evidence.txt`): DI, EI 5 (3);
MULU 17 (18), MULUW 26 (27), DIVUW 25 (26), DIVUX 48 (50); RETI 17 (14); BRK 16 (20); POP post 18 / 22 / 57 (46 / 61:
the lists end behind the last set bit) (cpu.md 3.2.3); CMP saddr,#byte 4 (5), CMP saddr,saddr 5 (6); **CALLT 9 (13)**
and **XCHM 1 + 10n (2 + 12n)**; MOVBK 1 + 10n (2 + 10n); **MOVM 1 + 7n, XCHBK
1 + 15n, CMPMx 1 + 7n by the count and 7n by the condition, CMPBKx 1 + 10n / 10n (all 2 + kn in the manual)**;
MOVW SP,#word / SP,AX / AX,SP 3 (4).
Accepted against the manual (`counts_accepted.txt`): XCH A,sfr 9 (8), CMP sfr,#byte 8 (10), CMP saddr,#byte with
saddr in FF00H - FF1FH 5 (7), MOV1 sfr.bit,CY 9 (8) (probable misprints); MOV PSWL / PSWH,#byte, MOV PSWL / PSWH,A,
MOV A,PSWL / PSWH 3 (4), MOV STBC,#byte 7 (6) and MOV WDM,#byte 7 (6) (accepted as built [O]: no capture runs or
separates them). cpu.md 3.2.3 holds the same
lists.

## 5. Differences from the documents

The core's deliberate differences from the chip are cpu.md chapter 7 (with `core_rows.txt`, section 4.6). The
differences from the documents found earlier are folded into cpu.md, two-phase.md and rom-fetch.md. Still differences
today (their numbers kept; the missing numbers are folded):

3. **`run`'s byte count is 4 bits** (an earlier version had 3, which wraps at 8 bytes): a width two-phase.md does not give.
4. **STBY's first word**: its `PC>SPC` is not executed; the bus unit's action on the kind (two-phase.md 8.5) is not
   built (standby is not built, section 6).
48. **TxD, /SCK and the receive clock change at H**, 3.5 states behind the transmission generator's output: with the
    core's write instant (the S that ends the data state) three S stages would put the start bit at the BRG write's ALE
    fall + 3.5 + 2G k, the capture A30 b at + 4.0 ... 4.2 (section 9.3). Folded: cpu.md 6.8 states the
    measured total and this split as the core's [O] (the rule: the write instant is the core's, a pin's
    special case a register in the unit, section 1.4). Kept here as the one place a unit adds half a state.
50. **The units reset at S** while the core's `rst` is high (an S register held for whole states), not at any clock as
    the core's registers do; no unit register carries `phases.txt`'s note on /RESET's loads.
51. **Folded** (cpu.md 3.1.1, 3.1.2 rule 6, 7): a count-unit register's write cycle ends one state in front
    of the unit's 3-state edge (two behind a read's edge), a read on the edge (section 15.3); fixed by the sfrseq
    records (section 2.15).
52. **Folded** (cpu.md 3.1.4, 7): the order of fetch and data cycles is section 1.3's; fixed by r7/b12,
    r7/b12b and gate 1's captures.
53. **Folded** (cpu.md 7): INTE0 - 2 are sampled at H (a pin register at H, as the serial pins'), NMI at S
    (the controller's chain); q54 puts INTE2's sampling edge at the boundary ALE falls on (section 12.2).
54. **Folded** (cpu.md 7): the scan's phase is cleared by a control register's write and by any state that
    sets IE; a return's clear and macro service's are the scan counter's, not built (section 16.1).

## 6. Not built, what cannot be checked, what is still owed

**Not built** (the cuts; `rtl/upd78312_ic.vhd`'s header names them too): the interrupt controller beyond the
minimum (the scan counter: only its 2-state phase is built (section 16.1), a request is offered in the state after its
flag; macro service and context switching: ISM / CSE requests are taken as vectored; the TPF table entry; the HALT
release); HALT / STOP and the peripheral pair of enables (and STOP's oscillation wait timed by the watchdog); the PSW
read's latch; internal-RAM code is fetched ahead like external code.

**The peripherals not built** (the open group `x_*` of `upd78312_chip`, section 11, takes them): the PWM unit (PWM0 /
1, PWMM; FRCC is the count unit's, its PWM bits come out on `x_frcc`; PWM0 / 1 go in on `x_pwm`), macro service for
every unit (the xxMS registers read FFH, their writes go nowhere; the controller's; the A/D converter's macro request
is ADF itself), P4 / P5 / PM5 and MM's memory modes (a later item: they need a change in the bus unit). **Not built
yet**: the PWM unit and macro service; each is a function of the
chip the manual and the records describe (`docs/upd78312/generic-audit.md` rows 18 - 20); they stay listed here with
their interface hooks below. **What building them takes**: the PWM unit's SFRs on
the open group with the byte rule (section 1.4), the PWM outputs on `x_pwm`, FRCC's ENPWM / ALV from `x_frcc`; macro
service in the controller (the transfer rows exist in the micro-program, `row 0 MS`), with the scan counter (section
16.1). The A/D converter is built (section 17).

**Cannot be checked** (no capture or no partner exists):
- the timing of a vector, a CALLT / BRK table or a word in external memory against the chip: no capture has one; the
  core's counts disagree with the manual's figures (section 4.1);
- where the chip takes a request around an instruction that clears IE late (POP PSW, MOV PSWH,#byte), and whether a
  maskable request can enter NMI's routine: never measured (sections 4.2, 4.3);
- the acknowledge latency against the chip (the scan counter is not built; two-phase.md 7.1);
- the strings' way out's timing against the chip (not measured; the manual's (4 + 7n) for MOVM not judged);
- BR [rp] and CALL [rp] against the chip: no capture pins them;
- the CK1 switch from fXX / 2 to fXX / 8 (no capture has it);
- the chip's behaviour on undefined opcodes (no capture); the core's eight states for 09 83 against anything (a
  decision; the chip's write: `docs/upd78312/generic-audit.md` row 3); 09 82's write address's high byte (FFH
  assumed) and test 1821's FFH at D104H (row 2); 09 82's timing from internal RAM against q22 11, 26: the core fetches
  ahead between the read and the write (internal-RAM code is fetched ahead like external code, section 6), so its
  write comes 15 states behind the read instead of the chip's 9 (gate 2 judges the cycles and their order, not this
  distance);
- RFM's bit 6 as macro service stores it (the chip stored 40H in three of four word transfers into internal RAM; every
  instruction read 0: `generic-audit.md` row 5) and RFLV's set waiting for the time-base tap [M p.236] (row 6);
- the state counts accepted against the manual (section 4.7) against the chip;
- the physical settle time of the path P in T1 (the measurement is zero-delay RTL; only the 8-clock bound to RA is
  proven).

**Owed by a design that uses the core:**
- the pins' synchronisers: `upd78312_mcu` samples its pins at S (section 11); RxD and the other inputs that come from
  outside need two flip-flops on `clk` in front of `pN_in`;
- the core joined with the system's bus: no test bench of this tree runs the core against a system's bus logic (the
  core is checked against its own side of section 1.3 and 4.4 - 4.5); gate 1 at the system's real phase lengths belongs
  to the joined simulation;
- the wait's path from the core's CA through the system's decode to its wait register, one clock, timed in the joined
  design. The core's side (the wait register → `cs`) is single-cycle (section 4.5).

## 7. Workarounds in force

The numbers of ended workarounds (1, 2, 6, 13, 14, 18, 20) are not reused. Gate 1's three images are the checkout's
own: the monitor's and r2's by their make rules, r1's by `tools/r1image.py` (from r1's captures).

3. The tables are the machine's data: `make ucode` runs its generator (`build/hdl/ucode_rom.txt`), `tools/gen_core.py`
   makes the committed `rtl/upd78312_tab_pkg.vhd` from it (section "The tables are data from the machine" at the
   top); no build or gate imports the machine. `check-upd78312-pkg` builds the emulator's CPU and MAME's disassembler
   for the decode (`build/hdl/decode_ref.txt`), so the generator's proof needs the emulator's decoder beside the core.
   Would end with the micro-program file committed as data.
4. Gate 1's chip-side refresh requests are predicted (no /RFSH in the captures); a record ending inside its last
   cycle (r1 `reset_9`, r2 `reset_0`) is compared in its address only.
5. Gate 3's requests come from a stimulus device in the test bench (writes to FD80H + i), not from peripherals.
7. The time base's first crystal periods after /RESET differ between XP = 4 and XP = 1 by a constant (the reset's
   alignment to the crystal enable); gate 1 compares distances only.
8. NMI and /EA come from stimuli in the test bench (a write to FD8FH lowers `nmi_n`; a write to FD90H sets `ea_n`;
   the generic EAL holds /EA low from /RESET), not from a board.
9. Gate 2's SFR operands (`MOV A,sfr`, `ADDW AX,sfrp`, the saddr area FF00H - FF1FH ...) come from a scratch device in
   the test bench (generic SDEV: every SFR the core does not own is a byte of RAM; a write's width from `p_wide`), not
   from peripherals.
10. CALLF and CALLT with TPF = 0 run with /EA low (workaround 8's stimulus) so that their target and table are in the
    external image: in the internal ROM they would be the mask ROM's user program, not the test's.
11. The compiled simulator is not used for the CPU gates: `ghdl-gcc` 5.0.1 cannot run the test bench's VHDL-2008
    external names ("NULL access dereferenced" at the first use; a 20-line reproduction fails the same way). Handled
    in one place: `GHDL` (default `ghdl`, the mcode back end) in `tools/build_core.sh` and `tools/gate1.py`'s
    `simulate`, which every gate uses; with `GHDL=ghdl-gcc` the run fails at once.
12. `buscyc.py measure` runs the test bench at XP = 8 clocks per crystal period (a 98.304 MHz clock has 8.192): the measurement
    gives the edges in phases and states; the budget's clock counts are computed for 8.192 (`buscyc.py budget`,
    `buscyc.py wait`), not measured.
15. `tb_mcu`'s surroundings are a memory model of the test board (`docs/upd78312/test-board.md`), not the board:
    ROM 0000H - BFFFH flat (the image's bank window at 8000H is the EPROM bank `fw/remon` selects; no bank switching),
    RAM C000H - DFFFH, E000H - FFFFH reads FFH and takes no write (the board's other devices absent).
16. `mcu_run.py prog` does not judge bit 4 of its P2 read-back byte: P24 in control mode with PM = 0 reads the
    internal TxD (Table 4-3), whose level in that read is mid-frame and follows from the generator's phase, not from a
    page; the unit bench checks that read path with a fixed TxD (section 10.4).
17. The captures' replays (`capreplay.py`) write TM0 / TM1 = FFFFH in front of the record's program: TM is undefined
    after /RESET [M p.134] and what ran under the monitor before had left some value; with 0000H a start borrows at once (NOTE 2),
    with any other value the start presets MD, so every nonzero value gives the same run.
19. Gate 2's UNDEF window "a request around an undefined opcode" runs d = 0 ... 9 (was 0 ... 10): with the take on the
    scan's phase the request raised at d = 10 comes behind the next instruction in one phase.

## 8. History

The working record (what each step found and decided, before / after numbers, ended workarounds, folded differences)
is not published; it is not needed to work on the core.

## 9. The serial interface (`rtl/upd78312_serial.vhd`)

[M] = NEC's µPD78312A user's manual, PDF pages; [DS] = the data sheet, PDF pages.

### 9.1 The block, as the manual draws it

Figure 4-46 [M p.147] (asynchronous mode (a), I/O interface mode (b)) and Figure 4-50 [M p.155]:

- **The clock.** A selector of the time base's taps ("Selector", "TBC Tap Output") feeds a divider by two (the "1/2"
  in front of both generators); its output is the generators' input clock and the "Start Bit Sampling" clock. SCC's
  PRS2 - 0 choose fCLK / 2 (n = 0) or TBC0 ... TBC6 (n = 1 ... 7, "fCLK / 4 (TBC TBC0 tap output)" ...) [M p.153,
  Figure 4-49]: the figure's rates are those behind the divider, so the selector takes fCLK itself at n = 0 and
  TBC(n-1)'s fall at n >= 1 (cpu.md 2.4, 6.8).
- **Two 8-bit generators** ("Reception Baud Rate Generator (8)", "Transmission Baud Rate Generator (8)"), both
  loaded from BRG ("BRG (8)" on the internal bus), each followed by a divider by two ("Frequency Divider", the "1/2" in
  front of "Shift Clock for Transmission" / "Shift Clock for Reception") [M p.155]: "Serial communication interface
  shift clock is provided by furthermore dividing the baud rate generator output signal by two"; B G = 10^6 fCLK /
  2^(n+2) [M p.154]. So one bit is 2^(n+2) G states: the generator's output every 2^(n+1) G states, its divider
  alternating the bit's boundary and its middle.
- **Transmission:** TxB (write only) -> the serial register -> TxD; "Transmission Control" with /CTS (asynchronous) or
  TXE (I/O) [M p.147]; STF from TxB [M p.147]: the request means TxB is empty.
- **Reception:** RxD -> the serial register -> RxB -> SRF; "Reception Control" -> SEF [M p.147].
- **I/O interface mode (b):** /SCK is the transmit clock out (enabled by TXE), /CTS the receive clock in or out
  (RCLK) [M p.147, p.150].

### 9.2 Registers

| SFR | Address | Bits | Reset | Read | Page |
|---|---|---|---|---|---|
| SCM | FF50H | asynchronous (MD1 MD0 = 01): 7 TXRDY, 6 RXE, 5 PEN, 4 EP (1 even), 3 CL (1 = 8 bits), 2 SL (1 = 2 stop bits); I/O (00): 7 TXE, 6 RXE, 3 TSK (a write of 1 gives eight receive clocks), 2 RSCK (1 = internal receive clock) | 00H (I/O mode) | as written | [M p.148 - 152, p.74] |
| SCC | FF52H | 2 - 0 PRS (n) | 00H | bits 7 - 3 read 0 | [M p.153, p.74] |
| BRG | FF53H | G (8 bits; G = 0 counts 256 [O]) | 00H | as written | [M p.154, p.74] |
| RxB | FF56H | the received byte (seven bits: bit 7 = 0 [M p.161]) | undefined (here 00H) | read only | [M p.74] |
| TxB | FF57H | the byte to send (seven bits: bit 7 not sent [M p.159]) | empty ("cleared" [M p.159]; content undefined [DS p.14]) | write only: reads FFH (cpu.md 8 item 25) | [M p.74] |

SEIC / SRIC / STIC (FFDAH, FFDCH, FFDEH, the group SEF > SRF > STF [M p.163]) are the controller's (`upd78312_ic`); the
unit gives the three set pulses (`p_flag` 10, 11, 12). SRMS / STMS (macro service) are not built (section 6). MD1 is
stored but not decoded: MD0 = 1 is the asynchronous mode [O] (the manual defines 01 and 00 only [M p.148]).

### 9.3 Timing in states (S = the state's end; every register at S but the three pin registers at H)

n = PRS, G = BRG, one input clock every 2^(n+1) states. In clocks: a state is 2 crystal periods at fXX / 2 (8 at
fXX / 8); 31 250 baud (n = 0, G = 48 at 6 MHz, the test board's rate) is 192 states = 384 crystal periods = 3 146
clocks of 98.304 MHz per bit (8.192 clocks per crystal period, section 4.4). Counting from w = the S that ends a BRG write's data state
(section 1.4: the core's write edge):

| Event | When | Source |
|---|---|---|
| the input clock's divider and the transmission generator's divider cleared, the generator reloaded with G | at w | cpu.md 6.8 [C: A30 b, B8] |
| input clocks (n = 0) | the states that end at w + 2, w + 4, ... | [M p.155]: the divider behind the selector |
| the transmission generator's outputs | every G input clocks: w + 2G, w + 4G, ... (n = 0); the first a boundary, then middle, boundary ... | cpu.md 6.8: "the first output behind the write begins a bit" |
| TxB -> shift register | at a middle output with TxB full, the transmitter enabled, the shift register idle or in its last bit | [M p.158 - 159]; cpu.md 6.8 |
| STF's set pulse | in the state that ends `SER_STF_DELAY` = 6 states behind that middle output | cpu.md 6.8 [C: A30] |
| STF when the transmitter is enabled with TxB empty | in the state behind the SCM write (or /CTS's fall) | [M p.158 (i)]; cpu.md 6.8 |
| the next bit's level | at a boundary output | |
| TxD / /SCK at the pin | `SER_TXD_DELAY` = 3 states behind (three S stages), then the pin register at the H behind: **3.5 states behind the generator's output** | cpu.md 6.8: the core's split [O] of the measured total [C: A30 b, A35]; below |
| a frame's start bit after a BRG write (TxB full, enabled, idle) | the third output, w + 6G (n = 0): TxD falls at the H 6G + 3.5 states behind w | the rows above |

**Why the pin register loads at H.** The measured fact is the total: A30 b (cpu.md 6.8) puts the start bit at the BRG
write's ALE fall + 4.0 ... 4.2 + 2G k states. ALE falls at H of the write cycle's T2 = 1.5 states behind its T1's S; w,
the core's write instant (section 1.4), is the S that ends the data state = 2 states behind T1's S = ALE + 0.5. Three
S stages would put the edge at ALE + 3.5 + 2G k; the pin register at H puts it at ALE + 4.0 + 2G k. The split (the
core's write instant, then 3.5 states inside the unit) is the core's [O]: one write instant for every unit, the half
state kept in the serial unit (section 1.4's rule; difference 48).

**Reception (asynchronous)** from the low sample l (an input clock state whose S sees RxD low while the receiver is
idle and RXE = 1; a level, not an edge):

| Sample | At (n = 0) | In general | Source |
|---|---|---|---|
| the start check (high: back to idle, no request) | l + 2G | l + 2^(n+1) G | [M p.160]; cpu.md 6.8 |
| data bit k (LSB first), the parity bit, the stop bit | l + (4k + 6) G; 8N1's stop bit l + 38G | l + 2^(n+1) (2k + 3) G | cpu.md 6.8 |
| RxB loaded, SRF (and SEF) set | the stop sample + `SER_RX_DELAY` = 3 states (the pulse's state ends there) | | cpu.md 6.8 [C: B10: 3, in some calls 4] |

One stop bit is sampled whatever SL is (cpu.md 6.8 [C: B11]); the receiver is idle from the stop sample on.
**The tolerance** that follows (n = 0, 8N1, the edge on an input clock): the stop sample at 38G lies in the stop bit
for a sender's bit T' with 9 T' <= 38 G < 10 T': 3.8 G < T' <= 4.22 G, i.e. -5 % ... +5.6 % (the test bench's
183 ... 202 states for 4G = 192, section 9.5).

### 9.4 Requests and errors

- **STF** (`p_flag` 12): TxB emptied by its move into the shift register (6 states behind the middle output), and the
  transmitter enabled while TxB is empty [M p.158 - 159]. TXRDY = 0 during a frame: the frame ends, a full TxB waits
  [M p.159]. Asynchronous enable = TXRDY and /CTS low [M p.149] (/CTS: P27 in control mode, else inactive [O]; the
  manual: "If setting to port mode, the serial communication interface cannot be implemented" [M p.149]).
- **SRF** (11) at every stop sample; **SEF** (10) with it for a low stop bit (framing), a parity error (PEN, EP), or
  RxB not read since its last load (overrun: the new byte is kept, cpu.md 6.8 [C: P6]) [M p.160]. "Read" = `p_re` at
  FF56H (section 1.4). RXE = 0 drops a running frame [M p.149].
- **I/O mode** [M p.161 - 163]: transmission MSB first, /SCK low in a bit's first half, TxD changing at its fall (cpu.md
  6.8 [C: A35]); the reception (manual only): the external clock's rise on /CTS (RSCK = 0) or eight internal clocks
  after a TSK write (RSCK = 1, /CTS driven), eight bits MSB first to RxB, SRF, SEF on an overrun; TSK clears the count;
  RXE = 0 holds it [M p.150, p.162].

### 9.5 Tests (`tb/tb_serial.vhd`, section 2.12)

Reset values; SCC's read; TxB's read; the test board's setting (n = 0, G = 48) from the BRG write: the start bit's TxD
edge at the half state the rows of section 9.3 give, STF at the middle + 6, the frame A5H; back to back (the next start
bit right behind the stop bit, its STF at the stop bit's middle + 6); the enable with TxB empty (STF in the state behind
the write); /CTS high and low; TXRDY = 0 inside a frame; all 16 formats (CL, PEN, EP, SL); SL = 1 back to back (11
bits); seven bits; the division bit = 2^(n+2) G for n = 0 ... 7 and G = 1, 5, 255 (n >= 2 without the manual-only
functions: no clock); the receiver's sampling instants for G = 48 and 3 (each bit present only in the state of its
sample edge (4k + 6) G, the opposite one state either side, and the same held one state early / late: not read; SRF
at the stop sample + 3); a low pulse shorter than half a bit; the tolerance (T' = 202, 183 accepted; 203, 182 a
framing error); overrun, framing and parity errors with SRF / SEF / RxB; seven bits; one stop bit sampled; RXE = 0 in
a frame; the I/O-mode transmission (eight /SCK pulses, MSB first, TxD at /SCK's fall); with MANUAL_ONLY the I/O-mode
reception (external and internal clock). Each check names its page in the log.

## 10. The ports (`rtl/upd78312_ports.vhd`)

### 10.1 One port bit, as the manual draws it

Figure 4-1 [M p.80]: the mode latch PMxn (written by WR_PM), the output latch (written by WR_PORT whatever the mode
[M p.81 (2)]), the output buffer enabled by PMxn = 0 [M p.86: "0 Output mode (output buffer on)"], the read path
"RDOUT" from the output latch and "RDIN" from the pin through the input buffer. A read: an output bit (PM = 0) its
latch, an input bit (PM = 1) its pin (Table 4-2 [M p.90]); the output latch of an input bit cannot be read [M p.81].
Ports 2 and 3 add the control mode (Figure 4-4 [M p.82], PMC2 / PMC3 [M p.88 - 89]): the pin is the block's signal
"regardless of P2, PM2, P3, PM3" [M p.85]; a read gives the pin with PM = 1 and the internal signal with PM = 0
(Tables 4-3, 4-4 [M p.91 - 92]), but P25 (RxD) and P27 (/CTS) give the latch with PM = 0 [M p.91; cpu.md 6.6 [C:
A27]]. P20 - P23 (NMI, INTE0 - 2) and P30 - P33 (CI0, CTRL0, CI1, CTRL1) are inputs only: no latch, "Written data is
invalid", their PM / PMC bits read 1 [M p.85 - 89; cpu.md 6.6].

**The read's instant.** Every pin (or, for a control output with PM = 0, the internal signal) is sampled at every S
(`s0` ... `s3`); a read in the cycle's data state (its last state, section 1.4) gives the sample of the S that ends the
cycle's state 1: "A port read takes the pin or the internal signal in state 1 of its cycle" (cpu.md 6.1 [C: B1, A35]).

**The real-time output port** (4.3.5, Figure 4-44 [M p.140]) is the master-slave pair "P0H / P0L buffer register" ->
P0's output latch, the transfer strobed by TMF1 (P0H) and by a selector of TMF0 / TMF1 (P0L): built in this unit,
because the transfer writes P0's latch and Table 4-13 changes P0's read and write [M p.143 - 144]; the timer unit
owes only its two flags' set pulses (`tmf0`, `tmf1`, the open group's `x_tmf0`, `x_tmf1`).

### 10.2 Registers

| SFR | Address | Bits | Reset | Read | Page |
|---|---|---|---|---|---|
| P0, P1 | FF00H, FF01H | 8 latches | undefined (not reset; 00H after power-on) | per bit: PM = 0 the latch, 1 the pin; P0's real-time nibbles the latch | [M p.80, p.90, p.143] |
| P2 | FF02H | latches 7 - 4 (P24 TxD, P25 RxD, P26 /SCK, P27 /CTS); 3 - 0 no latch (NMI, INTE0 - 2) | undefined | 3 - 0 the pins; 7 - 4 Table 4-3 | [M p.88, p.91] |
| P3 | FF03H | latches 7 - 4 (P34 PWM0, P35 PWM1, P36 TO0, P37 TO1); 3 - 0 no latch | undefined | 3 - 0 the pins; 7 - 4 Table 4-4 | [M p.89, p.92] |
| PM0, PM1 | FF20H, FF21H | 1 = input | FFH | as written | [M p.86] |
| PM2, PM3 | FF22H, FF23H | bits 7 - 4; 3 - 0 fixed 1 | FFH | 3 - 0 read 1 | [M p.86; cpu.md 6.6] |
| PMC2, PMC3 | FF32H, FF33H | bits 7 - 4: 1 = control mode; 3 - 0 fixed 1 | 0FH | 3 - 0 read 1 | [M p.88 - 89; cpu.md 6.6] |
| RTPC | FF38H | 3 BYTE, 2 TRG, 1 P0HM, 0 P0LM | 08H | 7 - 4 read 0 | [M p.142] |
| P0L, P0H | FF3AH, FF3BH | 4-bit buffers (P0L the low nibble of a byte written to FF3AH, P0H the high nibble of one to FF3BH; both from either in the 8-bit real-time mode) | kept through /RESET; 0 after power-on | P0H & P0L from either address | [M p.140, p.143 - 144; cpu.md 6.6] |

**Pins:** P0 / P1: `oe` = not PM. P2: P24 / P26 in control mode drive TxD / /SCK (buffer on), P25 is RxD's input, P27
/CTS's input or, with the internal receive clock, its output [M p.88]; P3: P34 - P37 in control mode drive PWM0 / 1,
TO0 / 1 (`p3_ctl`, the open group's `x_p3ctl`) [M p.89]. RxD / /CTS reach the serial interface only in control mode
(port mode: idle '1' [O]). NMI: the core's `nmi_n` is P20's pin.

### 10.3 The real-time transfer

Table 4-14 [M p.145]: with TRG = 0 P0L takes its buffer at TMF0's set signal (BYTE = 0) or TMF1's (BYTE = 1), P0H at
TMF1's; each nibble only in its real-time mode (P0LM, P0HM) [M p.142]; at every set pulse, also while the flag is
still set (cpu.md 6.6 [C: A25]). With TRG = 1 the transfer is the write of 1 into TRG (manual only: `MANUAL_ONLY`; off,
"a write of RTPC transfers nothing", cpu.md 6.6); TRG = 1 disables the TMF strobes (Table 4-14). A write of P0 does not
reach a real-time nibble's latch (Table 4-13). The pins' buffers stay PM0's (the manual's real-time mode does not
switch them [M p.86]).

### 10.4 Tests (`tb/tb_ports.vhd`, section 2.12)

Reset values; every bit of P0 and P1 in both modes (the latch written in input mode appears when the bit turns output
[M p.90]); a pin changed in the read's data state is not seen (the sample of state 1's S); P2 / P3 inputs only, the
fixed 1s of PM2 / PM3 / PMC2 / PMC3; the control mode per bit (P24 / P26 the internal signal, P25 / P27 the latch, the
pin with PM = 1, the output buffers, P27's with the internal receive clock); RxD / /CTS to the serial interface; a
16-bit write (PM0 / PM1); the real-time port: the buffers' pair read, the nibble write, TMF0 / TMF1 per BYTE, every set
pulse, the 8-bit buffer write, TRG (on and off), /RESET keeps the buffers.

## 11. The chip so far: `upd78312_mcu` and `upd78312_chip`

`rtl/upd78312_mcu.vhd` joins the core, the serial interface and the ports: the units' read words with AND into
`p_rd`, their request pulses into `p_flag` (SEF 10, SRF 11, STF 12), `nmi_n` from P20's pin. Outward: the core's bus
(section 1.3), the pins of P0 - P3 (`pN_in`, `pN_out`, `pN_oe`: no tristate inside), and **the open group `x_*`**:
`x_a`, `x_wd`, `x_we`, `x_wide`, `x_re`, `x_rst`, `x_tbc`, `x_e3`, `x_e6` out (the SFR port and system control),
`x_rd` (the outer units' read word, FFFFH when none), `x_flag` (their request pulses, ORed), `x_tmf0`, `x_tmf1` (the
real-time port's strobes), `x_p3ctl` (PWM0 / 1, TO0 / 1), `x_nmi_es`, `x_wdt`, `x_prc` (to the controller: INTM's
ESNMI, the watchdog's request, WDM's PRC; default '0') in.

`rtl/upd78312_chip.vhd` is **the chip as built**: `upd78312_mcu` with the timer side's units and the A/D converter
attached through `x_*` (sections 12 - 15, 17): their read words ANDed into `x_rd`, their request pulses into `x_flag`
in the controller's order (CRF00 - CRF11 0 - 3, EXIF0 - 2 4 - 6, TMF0 - 2 7 - 9, ADF 13, TBF 14), TMF0 / TMF1 to `x_tmf0` / `x_tmf1`, TO0 / TO1 to
`x_p3ctl` 6 / 7, ESNMI / the watchdog / PRC to the controller; INTE0 - 2 from P21 - P23, CI0 / CTRL0 / CI1 / CTRL1 from
P30 - P33, CLR0 / CLR1 from P36 / P37 (the pins' levels: the manual's "be sure to select the input port mode for the
P36 and P37 pins" [M p.49]); EXIF2's set pulse to the timer's and the converter's TRG. Outward the mcu's ports, **the
converter's ports** `an0` - `an3` (8 bits each, in), `ad_start` (4, out), `ad_busy` (4, in) (section 17), and **a
smaller open group `x_*`** for the PWM unit: the SFR port and system control out, `x_rd`, `x_flag` in, `x_pwm` (PWM0 /
1 for P34 / P35) in, `x_frcc` (FRCC's PWM bits, the count unit holds the register) out; the internal ROM's generics `MROM_INIT` / `MROM_IMG` and its second port `mrom_*` passed through to the mcu (section 1.7).
`tb_mcu` and `fw/itest/tb_itest.vhd` run `upd78312_chip` and tie the converter's values to the test board's
(AN1 = AN2 = 99H, AN0 = AN3 = 00H, busy '0'). The pins need the system's synchronisers where they come from outside the FPGA
(the units sample them at S, the external interrupts at H).

**What `fw/remon` needs from the chip** (`fw/remon/remon.asm`, read whole): MM, RFM, STBC (the core); SCM = 49H,
SCC = 00H, BRG = 30H, TXRDY toggled around every TxB write, RxB read behind the flag; SEIC / SRIC / STIC (the
controller: the flags polled, masked); INTM = 00H (the external interrupt unit); P0 = 28H, PM0 = 10H, PM1 = 60H,
PM2 = CFH, PMC2 = FFH, PMC3 = 0FH, PM3 = 40H; P2.2 (only in `poke`'s handshake with a device of the test board); CCW
and the interrupt control registers in `tidy`; no timer, no interrupt taken, no INTE edge. The addresses of the test
board's devices that `poke` serves (F840H - F87FH, F007H, F800H - F804H, F9BFH) only as memory cycles. **All of it is there** (`make check-hdl-cpu-remon`, section
2.12).

## 12. The external interrupts (`rtl/upd78312_extint.vhd`)

### 12.1 The block

4.7 [M p.178 - 181]: INTE0 - INTE2 (P21 - P23, input only) each through a digital noise remover and an edge detector,
the valid edge chosen in INTM; a valid edge sets EXIF0 - 2 (the controller's flags, sources 4 - 6). NMI (P20) has the
same selection (ESNMI) but its remover and chain are the controller's (section 16.3). The circuit [O: the simplest that
gives every mode without a false edge]: per pin a sampler at H (`z`, INT_SAMPLES = 2 samples), a level filter at S
(`f`: takes the pin's level when the samples agree) and an edge detector on the filtered level gated by INTM, so a
write of INTM selects edges but makes none. INTE0 and INTE1 have INTE2's measured circuit (cpu.md 6.9, 7). INTE0's
remover means a source must hold its level two samples between a clear and the next edge (33 clocks at fXX / 2): a
system that drives INTE0 from logic must allow for it (a request that rises for less than two samples between two
reports loses its edge).

| SFR | Address | Bits | Reset | Read | Page |
|---|---|---|---|---|---|
| INTM | FF48H | 0 ESNMI (0 falling, 1 rising), 2 ES0, 4 ES1 (0 falling, 1 both edges), 6 ES2 (0 falling, 1 rising) | 00H | bits 7, 5, 3, 1 read 0 [O] | [M p.179, Figure 4-65; p.75] |

EXIC0 - 2 (FFC8H - FFCCH, the group INTE0 > INTE1 > INTE2 [M p.180]) are the controller's; EXMS0 - 2 (macro service)
are not built (section 6).

### 12.2 Timing

The pin is taken at H ("once per state ... the sampling edge 21 ns before the boundary ALE falls on", the analog
record of q54: ALE falls at H, its output delay 21 ns); the request comes at the second sample in a row that finds the
valid level [C: q54, 204 / 205; the manual's "three system clocks" [M p.178] refuted]. A pin that changes behind the S
of state a is sampled at H of a + 1 and a + 2; the set pulse is high in state a + 3, the flag in its register from
a + 4 (or a + 5: the take, section 16.1). A pulse of one state is noise, one of two states is a request.

### 12.3 Why the pulse is in the state behind the deciding sample's

m2's fit of q54 (`machine/m2.py` INTE_PIN): EXIF2 "is raised ... the flag is set in the second state behind the one the
second sample ends". In the core's counting that state is the one that begins at the S behind the deciding H; the
replay of r7/b12 fixed the same mapping for the timer's flag (section 16.2). [O: q54 is not replayed (section 2.15).]

## 13. The time base's request and the watchdog (`rtl/upd78312_tbase.vhd`)

Figure 4-61 [M p.173]: the 20-bit TBC is system control's (`upd78312_sys`); around it TBM's selector for TBF and the
8-bit watchdog counter.

| SFR | Address | Bits | Reset | Read | Page |
|---|---|---|---|---|---|
| WDM | FF42H | 7 RUN, 4 PRC, 2 - 0 WDI (000 TBC6, 010 TBC8, 100 TBC10, 110 TBC12; WDI0 ignored [O]) | 00H | as written (cpu.md 6.2 [C: P20]) | [M p.176, Figure 4-63; p.73] |
| TBM | FF46H | 1 - 0 TB (00 TBC9, 01 TBC12, 10 TBC15, 11 TBC19) | 00H | bits 7 - 2 read 0 [O] | [M p.174, Figure 4-62; p.74] |

- **TBF**: the set pulse one state behind the S at which the selected tap falls (TBCk ... 0 all 1 in the state in
  front) [M p.174 - 175; cpu.md 6.1]; it also strobes CRn1's capture (section 15). TBIC (FFE2H) is the controller's.
- **The watchdog** [M p.176 - 177; cpu.md 6.2]: counts the selected tap's falls while RUN = 1; cleared by /RESET and by
  a write of RUN = 1; its request (one state, in the state behind the S of the 256th fall or of the write) by the carry
  out of bit 7 [C: A4] or by a write of RUN = 1 while RUN is already 1 and bits 7 - 4 are 0 (Figure 4-61's AND of the
  four inverted bits; the window of 16 counts [C: A4]). The request goes to the controller as the second nonmaskable
  source (section 16.3), vector 000AH. The unit takes every write to FF42H it sees; the core gives `p_we` for FF42H
  only to MOV WDM,#byte with its check byte right (section 1.8). STOP's oscillation wait (cpu.md 3.9) is not built
  (standby is not).

## 14. The timer unit (`rtl/upd78312_timer.vhd`)

### 14.1 The block, as the manual draws it

Figure 4-37 [M p.129]: TM0 with a selector of fCLK / 6 or / 128 (interval) or fCLK / 12 or / 128 (one-shot, by TMC0's
MOD), MD0 (the modulo register; in one-shot mode a second counter with its own selector fCLK / 12 or / 128, MCLK0),
TM1 with fCLK / 6 or / 128 and MD1, each counter's borrow to its flag and its output control circuit (TO0, TO1). The
clocks (cpu.md 2.4): fCLK / 6 = the chain's 6-state edges (`p_e6`), fCLK / 12 = every second of them (`d12`, cleared
by /RESET [O]), fCLK / 128 = TBC6's fall (cpu.md 6.2). Flags: interval mode TMF0 from TM0, TMF1 and TMF2 from TM1;
one-shot TMF0 from TM0, TMF1 from MD0, TMF2 from TM1 (Figure 4-41 [M p.137]).

### 14.2 Registers

| SFR | Address | Bits | Reset | Read | Page |
|---|---|---|---|---|---|
| TMC0 | FF80H | 7 TS0, 6 TCLK0, 5 MS0, 4 MCLK0, 3 ENTO0, 2 ALV, 1 TRG, 0 MOD | 00H | TS0 the run bit (interval: also a start waiting), MS0 MD0's run bit | [M p.131, Figure 4-38; p.76] |
| TMC1 | FF82H | 7 TS1, 6 TCLK1, 3 ENTO1, 2 ALV | 00H | bits 5, 4, 1, 0 read 0; TS1 as TS0 | [M p.132, Figure 4-39] |
| TM0, MD0, TM1, MD1 | FF88H, FF8AH, FF8CH, FF8EH | 16 bits, bytes or words | undefined [M p.134] (not reset) | the counters / registers of the cycle's last state | [M p.76, p.129] |

TMIC0 - 2 (FFCEH - FFD2H, the group TMF0 > TMF1 > TMF2 [M p.137 - 138]) are the controller's; TMMS0 - 2 not built.

### 14.3 Timing in states

The bus side (cpu.md 3.1.2 rule 6, 6.1; `upd78312_biu`'s rule): a cycle to TMCn ends on a 6-state edge from its state 2
on, to TMn / MDn from its state 4 on; the core stores the write at the S that ends state 1 (section 1.4) and the unit
holds it (`wp`, `wa`, `wd`, `ww`, `wst`) for **the edge the cycle ends on**, where it is taken before that edge's count
[C: check-machine time; A9, A14]. A read gives the registers as they stand in the cycle's last state (the count before
the edge it ends on). With E the edge a TS write's cycle ends on and N = MD:

| Event | When | Source |
|---|---|---|
| the start (TS = 1, or EXIF2's pulse with TRG = 1 in interval mode) | at the next count clock, at or behind E (fCLK / 6: E itself): TM := MD, or with TM = 0000H the borrow at once | [M p.133 - 134, NOTE 1, 2]; cpu.md 6.3 [C: A8, A10] |
| the borrow (interval) | E + 6 (N + 1), every 6 (N + 1) behind (fCLK / 128: N + 1 falls of TBC6 behind the start) | [M p.133]; cpu.md 6.3 |
| the flag's set pulse | the state behind the borrow's edge's state (`tmf_r` marks the edge, `tmf_q` the pulse): the flag in its register from the S that ends it (or one state later, section 16.1) | cpu.md 6.3 [C: irq, q34]; the replay of r7/b12 (section 2.15) |
| TO's Q | toggled at the borrow's edge while ENTO = 1, cleared while ENTO = 0; TO = Q xor NOT ALV | cpu.md 6.3 [C: A15] |
| a TM write while counting | the counter takes it at the cycle's edge and counts it there | cpu.md 6.3 [C: A9] |
| an MD write | the register at the cycle's edge; the counter sees it at its next reload | [M p.133] |
| one-shot: a TM0 / MD0 write while that counter stands | loaded at the cycle's edge (the bytes written), its run bit set; counted from that edge on its own clock (fCLK / 12 edges: `k mod 12 = 0`); the borrow out of 0000H (N + 1 clocks) clears the run bit, keeps 0000H, raises TMF0 / TMF1; a write while it runs is ignored | [M p.135 - 136]; cpu.md 6.3 [C: A11 - A14] |

Known from the manual only (`MANUAL_ONLY`, cpu.md 7): TO0 (off: TO0 stays NOT ALV).

### 14.4 Tests

`tb/tb_timers.vhd` (section 2.12): reset values; timer 1 interval at fCLK / 6 with MD = 0, 1, 5 (three periods each:
the first flag at E + 6 (N + 1) + 1, the period), MD = FFFFH (the reload), a TM read while counting, TS = 0 holds,
an MD write inside a period (that period unchanged, the next the new MD), a TM write while counting, NOTE 1 and NOTE
2; TO1 (ALV both ways, the toggles at the borrows' states, ENTO = 0); timer 0 at fCLK / 128 (TBC6's falls) with TO0
(per MANUAL_ONLY); TRG (INTE2's rising edge starts timer 0, TS0 reads 1); one-shot TM0 on fCLK / 12 (N + 1 clocks,
one flag, 0000H kept, TS0 live, a write while running ignored), MD0 on fCLK / 128 (TMF1, MS0 live). The joined program
(`mcu_run.py timers`): five TMF2 interrupts through vector 0012H, TMF1 beside them, TO1 read back through P37, TRG with
TMF0's vector.

## 15. The count unit and the capture unit (`rtl/upd78312_count.vhd`)

### 15.1 The block, as the manual draws it

Figure 4-11 [M p.97]: per channel UDCn (16-bit up / down, internal fCLK / 3 or the CI pin), the up / down detector
(CTRL, CI, CUIM), CRn0 (compare with UDCn, or capture on CLRn's rise) and CRn1 (compare / modulo terminal, or capture on
TBF), the overflow / underflow bits COV / CUF, the clear by CLRn (ENCLR), CRFn0 / CRFn1. Figure 4-30 [M p.121]: CPTn
takes the free-running counter FRC (TBC2 - 17, CCLK = 1: TBC4 - 19, Figure 4-33 [M p.124]) on UDCn's count clock or
EXIFn's set. Each pin through a remover of CU_PIN_SAMPLES = 3 samples at S ("three system clocks" [M p.98], not
measured).

### 15.2 Registers

| SFR | Address | Bits | Reset | Read | Page |
|---|---|---|---|---|---|
| CR00, CR01, CR10, CR11 | FF08H, FF0AH, FF0CH, FF0EH | 16 bits | not affected [M p.98] (not reset) | the cycle's last state | [M p.72, p.98] |
| CPT0, CPT1 | FF10H, FF12H | 16 bits, writable (cpu.md 6.4 [C: A23]) | undefined [M p.121] | | [M p.72, p.121] |
| UDC0, UDC1 | FF1CH, FF1EH | 16 bits | not affected [M p.97] | the cycle's last state | [M p.73, p.97] |
| FRCC | FF60H | 7 OVF, 4 CCLK, 3 ENPWM1, 2 ALV1, 1 ENPWM0, 0 ALV0 (bits 3 - 0 the PWM unit's: `x_frcc`) | 00H | bits 6, 5 read 0 | [M p.123, Figure 4-32] |
| CPTM | FF64H | 7 CT1, 4 MOD1, 3 CT0, 0 MOD0 | 00H | the others 0 | [M p.122, Figure 4-31] |
| CUIM | FF70H | 7 CTRLM11, 6 CTRLM10, 4 ES1, 3 CTRLM01, 2 CTRLM00, 0 ES0 | 00H | bits 5, 1 read 0 | [M p.105, Figure 4-15] |
| UDCC0, UDCC1 | FF72H, FF7AH | 7 CS, 6 COV, 5 CUF, 4 U/D (1 down), 3 I/E (1 the CI pin), 2 ENCLR, 0 MOD | 00H | bit 1 reads 0 | [M p.100, Figure 4-13] |
| CRC | FF74H | 0 CM00, 3 CM01, 4 CM10, 7 CM11 (1 capture) | 00H | the others 0 | [M p.103, Figure 4-14; cpu.md 6] |

CRIC00 - 11 (FFC0H - FFC6H, CRF00 > CRF01 > CRF10 > CRF11 [M p.118]) are the controller's; CRMS00 / CRMS10 not built.

### 15.3 Timing in states

The bus side (`upd78312_biu`; the sfrseq records, section 2.15): a read of UDCn / CRnn / UDCCn ends on a 3-state edge
(3 ... 5 states), a write one state in front of one, i.e. two states behind a read's edge (3 ... 5 states; the system
control's `n3`: a 3-state edge at the end of the next state); a read gives the registers of the cycle's last state; a
write is taken "at the unit's clock edge behind the cycle's end, before that edge's count" (cpu.md 6.1 [C: A17]): the
core stores it at its instant (section 1.4), the unit holds it (two slots `wq`, the older first) for the first 3-state
edge that ends a cycle state 3 or later, which is the edge one state behind the write cycle's end. One write instant,
the core's; the cycle's end is the bus unit's (cpu.md 3.1.1; difference 51, folded). CUIM, CRC, CPTn, CPTM, FRCC are ordinary SFRs.

| Event | When | Source |
|---|---|---|
| counting | at every count clock from the edge behind the one that took CS = 1; a write of UDCn while counting is counted at its edge, never sets the terminal flip-flop; a write while CS = 0 clears it | cpu.md 6.4 [C: A17, A19]; [M p.108 - 111] |
| modulo (MOD = 1, CRn1 compare) | the terminal flip-flop set by the count to CRn1 (up) or 0000H (down); the next count clears / presets CRn1 in place of counting (period N + 1); a CLR clear while counting down sets it [M p.110] | cpu.md 6.4; [M p.108] |
| CRF00 / CRF01 | the pulse one state behind the count that makes the match (UDC0 = CR00; the terminal condition or UDC0 = CR01) | cpu.md 6.4 [C: A18] |
| CRF10 / CRF11 | one count clock later (`mp0`, `mp1`: at channel 1's next count) | cpu.md 6.4 [C: A18] |
| CLRn | CU_CLR_DELAY = 7 states behind the pin's rise (an S) CRn0 captures UDCn as it stood (CMn0 = 1), CRFn0 one state behind [O]; with ENCLR UDCn cleared at the count clock at or behind that S, in place of its count | cpu.md 6.4 [C: A20, A21] |
| CPTn (CTn = 1, MODn = 1) | FRC at UDCn's count clock, none while it stands | cpu.md 6.4 [C: A22] |
| OVF | set by the carry out of TBC17 (CCLK = 1: TBC19) and by a write of 1, cleared by a write of 0 | [M p.124]; cpu.md 6.4 [C: A23] |

Known from the manual only (`MANUAL_ONLY`, cpu.md 7): CUIM's modes 1 - 4 and the external clock I/E = 1 (off: mode 0,
I/E = 1 counts nothing), COV / CUF (off: never set by the counter), CPTn on EXIFn's set (CTn = 0), CRn1's capture on
TBF (off: none). Mode 4's sense of rotation [O]: CI rising with CTRL high counts up (mode 3's [M p.116]).

### 15.4 Tests

`tb/tb_timers.vhd`: UDC0 up from FFFEH through the wrap with CRF00 at the count to CR00; UDC1 down with CRF10 one count
clock later; modulo up (the period N + 1, CRF01) and down (CR01's preset, CUF per MANUAL_ONLY); UDC0 = CR01 written
while counting (no clear, no flag); CLR1's capture CU_CLR_DELAY behind the rise, CRF10, ENCLR's clear; the remover (a
two-state CLR pulse is noise, three pass); CPT1 on UDC1's count clock (CCLK both ways), none while UDC1 stands; CPT0
written; OVF by the carry and by writes; with MANUAL_ONLY modes 1, 3, 4, the external clock, CPT0 on EXIF0; without,
mode 1 ignored. The joined program: CRF00 through vector 001AH.

## 16. The controller's flags, NMI and the watchdog (`rtl/upd78312_ic.vhd`)

### 16.1 The flag's take and read (the open point of cpu.md 3.6.3)

**What the documents and captures require.** cpu.md 3.6.3: "A flag set by its source is seen by the scan and by a read
one state later; a read takes the flag in the first state of its cycle"; "a source's set is taken into the flag on
the scan counter's 2-state phase: a flag set in state t is in its register from the first state s >= t with s - w
even, w the first state of the last write to any interrupt control register" [C: A30, B12, W1, W2].

**Built** (`upd78312_ic`): `ph0` (S), the scan counter's 2-state phase: 0 in the state behind a
clear, then alternating, where a clear is the data state of a write to an interrupt or macro-service control register
or a state that sets IE (the counter shows 0 two states behind it, cpu.md 3.6.2 [M p.186]; a return's three-state delay
and macro service's clear are the scan counter's, not built); a set pulse in a state with `ph0` = 1 waits one state in
`fd` (15 S registers). The read: `fl1` (15 S registers) holds every flag of the state before, `rdl` (S) takes the
addressed one at the S that ends the cycle's state 1, so the read word's bit 7 is the flag as it stood in state 0 (the
core's address comes one state behind the chip's, cpu.md 7, hence the extra stage). The flag that a bit instruction
writes back is that read's.

**The captures that fix it now agree**: the six B12 / B12b records replayed on the timer and the controller
(`capreplay.py units`, section 2.15), 2 236 TMIC0 polls with 240 finds, every poll's bit 7 as recorded, at the one
chain phase the records' TMC0 cycles give; the take off (`take_off`), the read at the last state (`read_late`) and the
flag one state early (`req_early`) each fail them (planted once, recorded in the commit). Measured from the records: a poll sees the flag when
its ALE is 3 states (the take's other phase: 4) behind the borrow's edge, i.e. the pulse in the state behind that
edge's state, the flag behind its S, the read of state 0.

**Not built** (owed with the scan counter, section 6): the scan counter itself (the levels, the 2-state count, the
request two states behind a match, four behind a clear: the offer still comes in the state behind its flag), a
return's and macro service's clears of the phase.

### 16.2 The set pulses' stage

Every unit's set pulse is one state behind the edge that sets it ("a flag is set one state behind the clock edge that
sets it", cpu.md 6.1): the timer (`tmf_r` -> `tmf_q`), the count unit (`crf_r` -> `crf_q`), TBF (`tbf_r` -> `tbf_q`);
the serial unit's constants are counted so. The real-time port takes the same pulse.

### 16.3 NMI and the watchdog

NMI's pin (P20, the core's `nmi_n`) is taken at S (`nmi_s`), filtered (`nmi_f`: two samples in a row, the external
interrupts' measured circuit, cpu.md 6.9, 7), its edge selected by ESNMI (`nmi_es`), then NMI_CHAIN = 2 stages: the
request at the sequencer 6 states behind the pin's edge as before (cpu.md 3.6.4; gate 3's NMI group unchanged). The
watchdog's request (`wdt`) is kept pending in `wdt_p`; NMI and the watchdog each have an in-service bit (`nmi_is`,
`wdt_is`); a source is offered when it is pending, not in service and no source of a higher priority (WDM's PRC: 0
NMI over the watchdog, 1 the watchdog over NMI) is in service; of two pending the higher; the vector 000AH; a RETI
while one is in service clears the innermost (the higher when both are); no maskable request while one is in service
(cpu.md 3.6.4 [C: A5]; [M p.176, p.195]). `inmi_w` marks the offered nonmaskable request as the watchdog's; `asrc` 16
is the taken watchdog.

## 17. The A/D converter (`rtl/upd78312_adc.vhd`)

### 17.1 The block, as the manual draws it

Figure 4-57 [M p.166]: AN0 - AN3 and P23/INTE2 into one input circuit controlled by ADM; a sampling and hold
circuit; a comparator against the resistor string's tap decoder; SAR (8) driven by "Control"; SAR -> ADCR (8) -> the
internal bus. "When 8-bit comparison terminates, SAR retains the valid digital result. The result is latch-input to
the ADCR register and the interrupt request flag (ADF) is set to 1" [M p.165]. The data sheet's sampling time is 24 /
36 states of the 120 / 180 [M p.476]: a conversion is ten steps of 12 / 18 states, two sampling, eight deciding one
SAR bit each (cpu.md 6.7: the steps on the timer chain's 6-state edges behind a divider the start resets [C: A28]).

The core has no comparator (no analog side): its outside is the core's choice [O]: per channel
an 8-bit value `an0` - `an3`, a start pulse `ad_start(k)` out and a busy input `ad_busy(k)`, all on
`upd78312_chip`'s ports and sampled at S (the system owns the synchronisers, section 6). SAR takes the selected
channel's value at the conversion's end and moves into ADCR with ADF's pulse. The macro request (ADMS, macro service)
is ADF itself; macro service is the controller's and not built (section 6).

### 17.2 Registers

| SFR | Address | Bits | Reset | Read | Page |
|---|---|---|---|---|---|
| ADM | FF68H | 7 CS, 6 TRG, 4 FR (0: 180 states, 1: 120), 2 - 1 ANI1 - 0, 0 MS (0 scan, 1 select) | 00H | as written, bits 5 and 3 read 0 [O]; CS is never cleared by the hardware | [M p.167 - 168, Figure 4-58] |
| ADCR | FF6AH | the result | not affected by /RESET [M p.169]; power-up FFH [O] (no source fixes it) | the register; a write goes nowhere (read only [M p.73]) | [M p.165, p.169] |

ADIC (FFE0H, the group ADF > TBF [M p.170]) is the controller's; ADF is source 13 on `x_flag`'s place in
`upd78312_chip`'s join. `AD_START_ST` = 4 (`upd78312_periph_pkg`; range 4 - 5, open-questions 14).

### 17.3 Timing in states (S = a state's end; every register at S)

t0 = the ADM write cycle's first state; the core stores the write at the S that ends t0 + 1 (section 1.4). L = 12
states at FR = 1, 18 at FR = 0.

| Event | When | Source |
|---|---|---|
| the start behind a write of CS = 1, TRG = 0 | at the first 6-state edge (an S with `e6`) that ends a state t0 + 3 or later: "the first 6-state edge at least 4 states behind the write's first state", the edge counted as the start of the state behind it (`dl`, `pend`) | cpu.md 6.7 [C: A28, the replay below] |
| the start with TRG = 1 | at the first 6-state edge at or behind EXIF2's set pulse (the pulse's own S when it is an edge); every later pulse re-initialises the same way (scan from AN0) | [M p.167, p.169]; cpu.md 6.7 |
| `ad_start(k)` | high in the state behind the start's S, one state, on the channel then converted (the first start, every automatic restart, every TRG restart; none when a write stops a conversion) | the core's outside (section 17.1) [O] |
| the end | the tenth step's edge, the start's S + 10 L, if the selected channel's busy is low at that S; else the first S behind it that samples busy low (the stretch: "busy counts only if it rises before the chip's time is over") | cpu.md 6.7; the core's outside (section 17.1) [O] |
| SAR, ADCR, ADF | SAR := an(sel) at the end's S; ADCR := SAR and ADF's set pulse in the state two behind the end's state (`adf_r` -> `adf_q`: the edge's state, then the pulse, as the timer's flag, section 16.2) | cpu.md 6.7 ("ADCR and ADF change together, one state behind the tenth step's edge") |
| the next conversion | at the end's S when it is a 6-state edge (always without a stretch), else at the first 6-state edge behind it; scan: AN0 ... ANI1-0 in turn, select: the same input | [M p.169]; [O] behind a stretch |
| a write of ADM | any value, in a conversion or a stretch: stopped, initialised, no ADF, ADCR kept; CS = 0 stops | [M p.167, p.169] |

Busy tied '0' is the chip state for state: the stretch is a choice at one S on a constant.

### 17.4 Tests

`tb/tb_adc.vhd` (`mcu_run.py units`, section 2.12; once, the converter has no manual-only part): reset values and the
read-back; select mode at FR = 1 and 0 (the start, three ADF, no other channel, ADCR old in the state in front of the
pulse and new in it); scan mode at FR = 1 (AN0 - AN2) and FR = 0 (AN0 - AN3), five conversions each with ADCR behind
every ADF; the start at all six phases of the write against the chain (the bench writes cpu.md's 4, not the package's
constant); ADM rewritten inside a conversion, CS = 0, a 16-bit write, a write of ADCR; TRG (nothing before EXIF2, the
start off an edge and on one, scan on and restarted from AN0, the dropped conversion, TRG with CS = 0); the stretch
(busy falling off an edge behind the chip's time, ADCR held, the next start at the next edge with the scan advanced;
busy rising behind the chip's time ignored; busy high and low inside it; busy high from the end's state; another
channel's busy; an ADM write and an EXIF2 restart inside a stretch); /RESET (ADM cleared, ADCR kept).

**The stored captures** (section 2.15): `capreplay.py run adsync` replays A28's sixteen records (`fw/periph/adsync.asm`,
p16_13 at FR = 1 and p16_03 at FR = 0, PAD 0 - 7: the start one state later per record against the chain's 6-state
clock, eight conversions polled by `BT ADIC.7`, each poll count stored) on the joined chip, every cycle in kind,
address, data and state but the ADCR reads' data and their store (`FREE`: the test board's battery voltage on AN1); the records
replay their own bytes (09 90 00 D1 included, section 4.6). It judges the ten steps of 12 / 18 states and ADF's state
against the chip (ADF one state early fails it) and the start's constant to its range: `AD_START_ST` 3 fails, 4 and 5
both reproduce every record (cpu.md 6.7's open state; 4 kept).
