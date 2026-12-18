<!-- Copyright (C) 2026 Sascha Ittner -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Instruction tests for the µPD78312

Generated tests that run the same instruction forms on three implementations:
- the emulator's CPU (`model/emu/cpu78k3.cpp`) in the system emulator (`$SYS_EMU`, `model/tools/cpuroot.py`);
- the VHDL core (`hdl/upd78312`);
- the real chip on the test board (`docs/upd78312/test-board.md`), through the monitor EPROM (`fw/remon`).

Each test sets up registers, PSW, SP and memory, executes one instruction, and saves everything it could have changed.

## Running them
```sh
make build/hdl/dec78k3dump build/hdl/decode_ref.txt        # and the system emulator ($SYS_EMU)
python3 fw/itest/itest.py gen -o build/itest/tests.json             # 3710 tests (2 per form), 87 mnemonics
python3 fw/itest/itest.py pack build/itest/tests.json -o build/itest/batches.json   # RAM batches (assembled)
python3 fw/itest/itest.py run build/itest/batches.json --emu -o build/itest/res_emu.json
# on the test board with the monitor EPROM (needs only itest.py, remon.py and batches.json; no assembler):
python3 fw/itest/itest.py run batches.json --dev /dev/snd/midiC1D0 -o res_dev.json
python3 fw/itest/itest.py compare build/itest/res_emu.json res_dev.json build/itest/tests.json
```
`--first` / `--count` select a range of tests. A chip run takes about 1–2 s per batch of 27 tests, so 138 batches take
about 4 minutes.

## How a test works
`harness.inc` runs in register bank 6. The instruction under test runs in bank 7. For each test record the harness:
- loads bank 7 (FE80–FE8F);
- fills the saddr area FE30–FE4F and the RAM area D100–D13F from a pattern table, and the test SFRs CR00 / CR01
  (FF08–FF0B) from the first four RAM bytes;
- writes up to two fixup words (pointers, return addresses);
- sets SP and enters the snippet through RETI, so PC and PSW are loaded together.

The snippet is the instruction, then `MOV 0FE4FH,#55H`, then `BR !done`. Every branch target is the `BR`, so a taken
branch skips the marker byte. At `done` the harness pushes the PSW and saves a 120-byte result block:
- bank 7 (16 bytes), PSW (2), SP after the push (2);
- the saddr area (32), the RAM area (64), CR00 / CR01 (4).

`itest.py gen` takes every opcode form from the emulator's decoder:
- One test key per opcode, or per opcode and second byte where the second byte selects the operation or registers.
  The large register-field families are sampled, 24 second bytes each.
- It decodes each form once with marker bytes (31H, 33H, ...) to find which byte is a saddr / sfr address, an absolute
  address, an immediate, a displacement, a relative or absolute target, or a [saddrp] pointer.
- It fills those bytes so that every access stays inside the test areas:
  - saddr in FE30–FE4F or FF08–FF0B;
  - sfr in FF08–FF0B or PSWL;
  - absolute addresses in D100–D13F.
- Pointer and index registers, displacements and the stack follow from a random target address in the RAM area.
  [saddrp] pointers and the words that BR / CALL [rp], RET and RETI read are fixups.
- Registers, PSWL (including RSS) and immediates are random. PSWH starts with bank 7 and IE = 0.

**Not covered:**
- CALLF and CALLT: their targets and tables are in the mask ROM.
- BRK: its vector is in the mask ROM.
- MOV STBC / WDM.
- BRKCS to banks other than 7, because the other banks are not initialised.
- SFRs other than CR00 / CR01 / PSWL.
- PSWH as a byte operand. Its bits are covered through the bit instructions and through POP PSW / RETI.

## Modes
- **EPROM image** (`itest.py eprom`): boots through the internal ROM's reset path into 2000H and runs up to 255 tests, in the EPROM
  socket or in the system emulator. (Its instruction-by-instruction compare ran against the first VHDL core and went with it.)
- **RAM batches** (`itest.py pack` / `run`): 27 tests per batch at C000. The monitor writes the batch, calls it and reads
  back the result blocks (D200 on). In emulator mode one emulator run handles one batch, so write, call and read go in
  one transfer.

## Results on the test board's µPD78312 (the runs of 2026-11-14)
The 3710 generated tests, 32 directed division-by-zero tests and 96 tests with the PSW as the sfr operand were run on the
chip through the monitor, each batch written, called and read back.

**First run, against the emulator as it was: 3594 / 3710 agree.** The differences come down to six findings. Other
differences were collateral damage from mis-decoded tests in the same batch; the same tests agree when run alone.
1. **`05 C9` is DECW SP**, not INCW SP. MAME's disassembler tested bit 4 instead of bit 0.
2. **`08 80–87` / `08 90–97` are SET1 / CLR1 saddr.bit** (3 bytes), as `08 88–8F` / `98–9F` are for sfr. MAME decoded them
   as BF / BT saddr (4 bytes), which are at `08 A0–A7` / `B0–B7`. The chip uses its own encoding scheme:
   bit 3 = sfr / saddr, the same layout for both. An INC-count experiment confirmed the length: an `INC A` run after the
   instruction counts how many bytes were consumed.
3. **SHR / SHL / SHLW by 0 leave the value and all flags unchanged.** The emulator recomputed P/V, SUB, Z, S, AC.
   SHRW is assumed to behave the same. Rotates by 0 were not tested.
4. **MULUW writes rp1 (low word) first, then AX (high word).** With rp1 = AX, the high word stays.
5. **PUSHU / POPU: list bit 5 is the PSW, in RP5's place in the order** (pushed 7…0, popped 0…7). The emulator had it
   first / last. POPU writes every register into the bank that was current at the start, even after the popped PSW has
   switched banks. The PSW slot also writes the raw word (without the 72FF mask) into RP5 there. The final UP goes into
   the bank of the PSW at the end.
6. **The PSW through sfr addressing.** `01`-prefixed forms with sfr = FE / FF:
   - `ALU A,sfr`, `XCH A,sfr`, `XCHW AX,sfrp`, `ADDW / SUBW / CMPW AX,sfrp` **do not read the PSW**. A byte read gives
     the next instruction byte (prefetch). The word read gives that byte and what looks like a low byte of the PC.
   - `ALU sfr,#imm` with PSWL agrees with the emulator.
   - The dedicated MOV forms (`10 / 12 / 2B` with FE / FF) read and write the PSW.
   This shows how the chip is built: the PSW sits on the CPU side, not on the SFR bus. **Not modelled yet**; more directed tests are needed (ADDW / SUBW sfrp,#imm and all word forms).

Further results:
- **Division by zero** agrees with the emulator's assumptions (32 / 32): DIVUW gives AX = FFFFH and r1 = low byte of the
  dividend; DIVUX gives AXDE = FFFFFFFFH and rp1 = low word.
- **`09 80–87` / `09 90–97` (MOVW rp,!abs / !abs,rp) are not that instruction on this chip.** MAME notes that they exist
  only on the µPD78310A/312A. The generator leaves them out. On the plain µPD78312 bits 1–0 select A ← (addr),
  (addr) ← A, C − 1 or nothing (step 4, hdl/upd78312/seqmodel/README.md; 09 82 / 86 / 92 / 96 run the chip's row `DECC`). The emulator
  (default) and the VHDL core do this; the core has no µPD78312A variant, the
  emulator's `--variant-a` keeps the µPD78312A's MOVW.

**After fixing 1–5 in the emulator (and MAME's disassembler) and in the VHDL core: 3677 / 3710 agree.** The rest are the
32 absolute-MOVW tests and one PSW-through-sfr test.

## FPGA against the chip (`triage.py`)
The packed batches of the chip run of 2026-11-14 (`build/itest/batches.json`) ran through the monitor on an early FPGA build
of the core (core, serial, ports; no timer unit; the build is not part of this repository):
```sh
python3 fw/itest/itest.py run build/itest/batches.json --serial /dev/ttyUSB0 -o res_fpga.json     # the board, 31 250 baud
python3 fw/itest/triage.py compare build/itest/batches.json res_fpga.json build/itest/res_dev.json --res sim=res_sim.json
GHDL=ghdl-gcc python3 fw/itest/triage.py sim build/itest/batches.json -o res_sim.json   # the chip as built, 20 - 33 min
python3 fw/itest/triage.py gate chip:batches.json res_sim.json      # against the chip with exceptions.txt (the gate)
python3 fw/itest/triage.py emu build/itest/batches.json --cr-ff -o res_emu_ff.json       # the emulator, CR00 / CR01 = FFH
python3 fw/itest/triage.py show build/itest/batches.json 2934 --res chip=build/itest/res_dev.json --res fpga=res_fpga.json
```
`triage.py` takes each test's identity from the batch images (`tests.json` was regenerated after the pack and no
longer matches it): harness, pattern table, the 34-byte records, the snippets, disassembled with `dec78k3dump`.
`sim` runs every batch on `upd78312_chip` (`tb_itest.vhd`: the monitor's own init, then CALL C000H;
the PWM and A/D units, not built, read FFH). `chip:NAME` names the chip's function-test data in `results/chip_2026-11-14/` (the batches as run on the chip, the chip's results). `compare` classes each difference: `cr` (an operand at FF08H - FF0BH),
`psw01`, `undef09`, `other` (the module text).

The first board run (the run of 2026-12-04): 3 532 / 3 710 equal (CR00 / CR01 field ignored); the simulation equals the FPGA in all 3 710
blocks, CR field included. The 178:
- `cr` 132: the timer unit is not in the design. Expected to vanish with it.
- `psw01` 1 (test 44, XOR A,PSWL through 01): cpu.md 7, the core returns the PSW (the chip: the next opcode byte, 3AH).
- `undef09` 23 (09 80 - 97): then core_rows.txt C1, a four-byte no-operation; the chip runs A ← (addr), (addr) ← A,
  C − 1, nothing (32 tests: the 9 others show no visible effect). Built since (below). Test 1821's FFH at D104H is
  open-questions.md 9.
- `other` 22: POPU with post bit 5 (the PSW), the popped PSW selecting another bank (all 22 do). **A core fault, two
  parts**: on the chip the start bank's RP5 holds the popped PSW word as read (finding 5) and the final UP goes to
  the popped PSW's bank. The core (a) does not write pair 5 in the PSW slot (`upd78312_dp.vhd`, the file write's
  `is_pswp = '0'`) and (b) writes the tail `L>RU` in the next row's first word with the old row's latched bank RBL,
  so UP lands in the start bank. A trial copy of the RTL with both changed gives 22 / 22 and changes no other test.

**The core as it stands** (the POPU fault fixed in `upd78312_dp`, the timer side in the simulated chip, the 09 8x / 9x
load and store forms built by the generic audit and the chip's row `DECC` for 09 82 / 86 / 92 / 96; with the first
two alone 3 686 / 3 710 with 24 exceptions): **3 708 / 3 710 equal with CR00 / CR01 compared, the 2 others test 44 (`psw01`,
`regs1:48/35`) and test 1821 (`undef09`, only `ram4:0b/ff`: the chip's FFH at D104H, not explained)**; no `cr` and no
`other` difference is left. They are the exception list `exceptions.txt` of the gate `triage.py gate` (`make check-hdl-cpu-itest`, the
quick form in `check-hdl-cpu-quick`, and a board gate of an FPGA build: `hdl/upd78312/README.md` 2.16): each
entry pins the core's exact result, the differing bytes with the core's and the chip's value (`regs1:48/35`: byte 1
of the field `regs`, 48H in the core, 35H on the chip; every other byte of the block equal), with its reason. The gate
judges exactly the batches' 3 710 tests (the quick form: exactly the 378 tests of its 14 batches, `--quick`): a test
missing from the run or the reference, a test beyond the set, an unlisted difference, a listed test that equals the
chip or differs in any byte but its pinned ones (or there with another value) fails. `triage.py gate-selftest` plants
each of these on the reference (a one-result run against three, one more changed byte in a listed test, the quick form
one test short or long, ...) and must see each fail; `triage.py compare` names the tests it could not compare. With a bitstream that has the timer unit, the board must give the same. 32 tests of the pack hold two instructions (`08 80 - 97 xx 03`: SET1 / CLR1, then `03 3A 4F` eats the marker's
first two bytes); FPGA and chip agree on all of them.

## Timing
`itest.py tgen tests.json -o timing.json` makes one timing test per form: the instruction 32 times between two reads of TM0
(free running at fCLK/6 from FFFFH, read in bank 6 so the test registers stay untouched), plus a baseline with the two
reads alone (36 states on the emulator). Every branch target is the next copy, so the taken path is measured.
Post-increment / -decrement pointers start where 32 steps stay in the RAM area, and RSS is 0. Left out because they
cannot simply be repeated: strings, PUSH / POP lists, RET / RETI / RETCS / BRKCS, branches through registers or memory.
TM0 before and after the block is at FE4C / FE4E of the saddr area. The chip's tick delta against the emulator's gives
the real state counts against the manual's table. This prepares the state-level sequencer (hdl/upd78312/README.md).
1681 tests, 141 batches (12 tests each); all run to the end on the emulator with exactly 32 copies per block.

**Chip run of 2026-11-14: 1358 / 1680 forms agree with the emulator within half a state per instruction**
(`itest.py tcompare`; the full list is in `results/timing_2026-11-14.txt`, with columns emulator / chip / difference). The run
stopped once after 672 tests (the monitor stopped answering). The same batch ran normally on its own, so the hang is not
tied to a test. `run` now saves after every batch and resumes with `--first`; `merge` joins the parts.

Findings:
- **Conditional branches taken to the next instruction** were counted as not taken: "taken" came from the PC. Fixed in
  the emulator and the core with an explicit taken flag.
- **Taken conditional branches are about 1 state faster than the table** (BF / BT / BFSET / BTCLR / Bcc / DBNZ).
- **Accesses to CR00 / CR01 cost about 2 extra states each.** That is the SFR-access penalty of the counter unit, which
  the manual leaves "not defined" (0–2); the emulator ignores it. Reading PSWL as an sfr costs nothing extra.
- **MULU / DIVUW / MULUW are 1 state faster** than the table, **DIVUX 2**. DI / EI take about 5 states instead of 4.
  Some `[base+disp8]` memory forms are 1 state faster.

The timer reads give 6-state ticks, and the baseline was 36 states on the emulator and 42 on the chip. Both are within
one tick, so all values carry an uncertainty of about 0.2 states.

**Open:** MOV STBC / WDM; macro service. Resolved since: rotates by 0, the PSW through sfr addressing (the next opcode
byte), `09 8x / 9x`, CALLT and interrupts with CCW.TPF = 1 (8000H; BRK always 003EH), BRKCS to other banks. These need new tests or a harness that initialises the other banks.

## Bus traces (logic analyser, captured 2026-11-14)
`model/tools/cpubus.py` captures the external bus on the MSO-X 3014A's logic pods:
- probes D0–D4 = AD0–AD4 (multiplexed, at the CPU), D5 = A12, D6 = ASTB, D7 = /RD, D8 = /WR;
- one capture per trace test (`itest.py tracegen timing.json tcmp.txt`: per mnemonic one form whose timing differs and one
  that agrees, 8 copies per block, a marker write of 15H to D1E0H before the block);
- 1 ms window at 1 ns per sample. The marker is found in software, because the trigger (data 10101 with A12 = 1 on /WR
  rising) can also fire on an earlier write.

94 captures in the capture set `cpubus_2026-11-14` (outside the repository): raw `test_K.npz` and decoded `test_K.txt`, together with
`trace.json` and `trbatches.json`. First observations:
- A bus cycle is 4 states for a fetch, with ASTB high for 1 state; the address is on AD before ASTB, data after.
- Back-to-back fetches run every 4 states. NOP is fetch-bound at 4 states, as the timer measurement gave.
- **Internal accesses appear as ASTB cycles without /RD or /WR, carrying the internal address** (TM0 at FF88, a saddr
  write at FE4C). Internal data accesses can therefore be timed from the bus as well.
- The harness's MOVBK copies one byte per 14 states (read cycle, then write cycle).

The state sequence per form, derived from these and the later captures (prefetch and execution separated): the CPU's
machine in `hdl/upd78312/machine`.

## Campaign (monitor v3, the runs of 2026-11-14)
`campaign.py tests2.json timing.json outdir` generates these sets, and `campaign.sh` runs them unattended. Each step
saves its results; when a step hangs the monitor, the script reloads it through the EPROM emulator.
- `c_res`: interrupt entry, BRK, BRKCS RB1–6, rotates / shifts by 0, PSWH through the sfr forms;
- `c_time`: wait states m = 0–3, execution from internal RAM, a CALL into the mask ROM;
- `c_trace`: the same as bus traces, plus single executions of the forms that cannot be repeated;
- `c_callt`: CALLT with TPF = 1, last because it could have crashed the chip;
- `c_irq` / `c_irqtr`: request flag set by software, and a real timer interrupt.

Custom snippets (`'code'` in a test) carry their own asm lines. Monitor v3 routes the vectors and the TPF tables into RAM
jump tables, so interrupt, BRK and CALLT handlers can be installed (`install()` in campaign.py).

Results: `results/campaign_2026-11-14/`.
- Instruction tests with the new generator: 3677 / 3678 agree. The exception is the PSW through the sfr forms, which is
  still open.
- Rotates by 0 change no flags; CALLT honours TPF. Both are fixed in the emulator and the core; the emulator's CALLT also
  read its target doubly indirect.
- A software-set request flag does not interrupt.
- Interrupt entry sequence and timing are measured.

## Bench requests
`bench.py tests2.json outdir [set ...]` generates the bus-trace sets of the CPU bench requests (q1 / q1b:
PUSH / POP lists and queued one-byte instructions, qx: instructions whose bytes wait in the queue, q4: RET with a full
queue, q13: interrupt and macro-service acknowledge, q6: code in internal RAM, q11: compare strings, q12: branches after
internal cycles, q7b: DI runs, q9: timer / counter units, q10: wait states). The sets that call routines of the test
board's mask ROM program (q5, q5b, q6d, q59, q59b) are not part of this repository: they hold that program's bytes as
test data.
`bench.sh <set>` packs the set, **runs it in the emulator first** (a set the emulator cannot run is not sent to the
chip), captures it (probe set w16 = w15 + /RESET on D11; `WIRING=w15` without it) and stores everything in
`build/itest/bq/`. `cpubus.py` checks the probe channels of every capture (image bytes at consecutive read addresses
bit by bit, no two channels alike, marker write, /RESET high throughout) and prints the verdict;
`hdl/upd78312/tools/cmp_bus.py q1 …` compares the sets with the model (`--phase-cache FILE` keeps the clock phase of
every capture that agreed, for repeated runs; `SYS_EMU=path` names the system emulator).

Sets captured 2026-11-17: q6b / q6c (code in internal RAM: every class with 0–3 NOPs in
front), q13b / q13c (request
flags written by software at each priority, timer requests, two sources, shifts of every length before a transfer),
q16 (strings at m = 0–3, MOVW SP,#word, 4-byte forms after a full queue).

`model/tools/cpubus.py reset image.bin N -o DIR` captures N resets from the rising edge of /RESET (the EPROM emulator
loads the image each time; `fw/remon/rstphase.asm` is the test image for the clock phase at reset). Load the monitor
again afterwards.


## Probe set w17 and the pin tool
`WIRING=w17 fw/itest/bench.sh <set>`: w16 plus D12 = A8 (CPU pin 43), D13 = A9 (44), D14 = A12 (47), D15 = A13 (48),
CH1 = ALE (pin 55, analog), CH3 = A8 (pin 43, analog); 200 us / div, i.e. 16 ns for the pods and 2 ns for the analog
channels (with an analog channel on, the scope gives the pods an eighth of the analog rate). `cpubus.py` stores the
analog records with the capture (`an1`, `an3` and their scaling in `test_N.npz`), adds the four high address bits
to every line of `test_N.txt` and extends the probe check: D12-D15 against every address that is known (fetches found
in the test image or the monitor image, the marker write, the pushes of the calls), CH1 / CH3 against D10 / D12, and
the skew between the pod record and the analog record (52 ... 62 ns, different in every capture).
`hdl/upd78312/machine/pins.py` reads the raw samples: per cycle the moment the low address byte and the high bits
take the address, the ALE edges, the spike in front of ALE (volts, width); by row and word of the machine
(`pins.py iram:q19 --addr`), per cycle without the machine (`pins.py cycles q20 2 126 160`), or edge by edge
(`pins.py raw q19 0 160 176`).

A set that has captures is never written over: `cpubus.py run` stops before it sends a test whose capture exists, and
`bench.py` refuses to write a set's tests when the set has captures and the tests generated now differ (the random
registers of a set depend on which sets one call generates: generate one set per call, as `bench.sh` does). To take a
set again, give it a new name (`q18r` = q18 with w17; `q18s` / `q18t` = its 54 register-addressed tests again).

The interrupt set, captured 2026-11-26: q27 (an entry
with the request pending under DI and `EI` in the block, from internal RAM and from external code; BRK and BRKCS / RETCS
from internal RAM; BRK behind 2 / 3 NOPs; the entry with TPF = 1; a timer request inside MOVBK and around the 01 prefix).

Sets captured 2026-11-26: q19 (register-addressed loads and
stores at chosen addresses and in the three address spaces), q20 (`!addr16`, `BR !addr16` to external RAM, PUSH / POP
from internal RAM), q21 (SP changed right before a stack cycle), q22 (`BR rp`, `CALL rp`, `BR [rp]`, `CALL [rp]`,
`[SP+byte]`, the encodings 09 80-83, register-addressed reads behind MULU in external code), q23 (rows that had no
chip data: sfr forms on PWM0 / P0 / MM, the 3-byte conditional branches, BF / BT / BFSET / BTCLR on saddr, A, X,
PSWL and an sfr, DBNZ saddr, INCW / DECW saddrp, XCH / XCHW saddr,saddr, MULUW, DIVUW, DIVUX, `[UP+byte]`, `[VP+byte]`,
CALLT, BRK, BRKCS / RETCS), q24 (rows that were not pinned: full sfr addresses, the bit operations of the 08 and 02
pages, NOT1 CY, SWRS, SEL RBn,ALT, MOVW AX,SP / SP,AX, PUSHU / POPU, exchange and compare strings), q25 (the
decrementing string forms and the compare strings on carry), q26 (BZ and BN taken).
