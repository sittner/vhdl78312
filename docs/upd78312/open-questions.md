<!-- Copyright (C) 2026 Sascha Ittner -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# µPD78312: inventory of the old files, what was dropped, and the open questions

Companion of `docs/upd78312/cpu.md`. Section 1 is the inventory of the older CPU documents that `cpu.md` replaced
(they are not part of this repository), section 2 what was not carried over, section 3 the fifteen open questions
and their decisions (3.0: the state of the list), section 4 what could not be checked.

How the files were read: `two-phase.md` and `core.md` chapters 0 to 7 (with 8.6, 8.14, 8.16, 8.18.1) in full;
every other file completely by a reading agent each, which returned a digest (facts with their tags, open items,
superseded statements). The digests were used to classify the files and to settle contradictions; `cpu.md` is
written from `two-phase.md`, `core.md` and the manual.

---

## 1. The inventory of the older CPU documents

The files below are retired: the table is the record of what was there.

"Superseded" means: no statement about the chip stands only
there. "Source transcript" means: a copy of vendor pages; the vendor document is the source.

| File | Lines | What it is | Status |
|---|---|---|---|
| `core.md` chapters 0 - 7 | 1 938 | the consolidated description of blocks, micro-program, SFR map, evidence index, written as a description of the Python models | superseded by `cpu.md`, except 3.3 (the generated row table, the same rows as `make ucode`) and 4.1 (the generated SFR timing table), which `cpu.md` names and does not copy |
| `core.md` chapter 8 | 1 330 | the Python model's bus unit, controller, sequencer and datapath as register classes; session logs | model, not chip; history. Its findings about the chip (8.6, 8.14, 8.16: the internal-ROM fetch) are carried into `cpu.md` 3.1.5 and question 1 |
| `two-phase.md` | 731 | the core as a two-phase machine: pin timing in half-states (1.1), the register table, the plan for the VHDL core | current for the core's design (its sections 2 - 10 are the blueprint of the VHDL session); its chip facts (1.1, F1) are carried into `cpu.md` 2 and 5 |
| `peripherals.md` | 1 978 | the peripherals on paper: manual quotes, candidates, six bench parts as a log, the final interface (section 4), the closed list (14.8) | current for the facts (3.0, 4, 14.8); the rest history. Superseded by `cpu.md` chapter 6 |
| `machine.md` | 4 053 | chronological log of how the rows, the limits, the controller, standby, reset and the PSW latch were found | history; its head is stale. Its "Not explained / not decided" list is carried into section 3 here |
| `bench-requests.md` | 2 144 | the bench questions about the CPU with predictions and results | history; the only complete list of what was never measured (carried into section 3 and `cpu.md` chapter 8) |
| `bench-requests-peripherals.md` | 1 117 | the same for the peripherals | history; every result is in `peripherals.md` |
| `microarchitecture.md` | 661 | specification for the withdrawn state-level VHDL core, in the terms of an earlier model | superseded (`core.md` 2.1 - 2.10, 3.3); its own notes say so |
| `architecture_sources.md` | 472 | what the vendor documents and patents say about the structure, as a log of reading passes | history of the reading; still the only place for several vendor quotes (block diagram in detail, data sheet page 1, addressing pages): those used are quoted in `cpu.md` with their page |
| `sources/manual_ch5_interrupts.md` | 755 | transcript of manual chapter 5, PDF 182 - 209, from the page images | source transcript |
| `sources/manual_cpu_standby_reset.md` | 1 346 | transcript of manual pages on memory, PSW, state estimation, call / return, strings, standby, reset, refresh, precautions | source transcript |
| `sources/patents_us4930068_ep0227118.md` | 464 | quotes from two NEC patents (interrupt controller with macro service; prefetch control) | not a source for the chip: generic embodiments that disagree with the µPD78312 in three places (priority resolver, EI, mask) |
| `peripherals/capture_pwm_timer_rtop.md` | 960 | manual extract: capture unit, PWM, timer unit, real-time output port | source transcript; its question lists are answered in `peripherals.md` |
| `peripherals/count_unit.md` | 798 | manual extract: count unit | source transcript; the same |
| `peripherals/ports_clock_reset_refresh.md` | 893 | manual extract: ports, clock generator, standby, reset, refresh, cautions | source transcript; the same |
| the instruction table's transcript | 564 | the data sheet's instruction table (operation, bytes, flags) | source transcript, current (not public: the data sheet is the source) |
| the register transcript | 347 | memory map, banks, PSW, SFR table with reset values, from the manual | source transcript, current (not public: the manual is the source) |
| `timers.md` | 298 | manual notes on timer unit, count unit, time base, with worked arithmetic for one clock setting | register layouts are the manual's; its derived behaviour is superseded (`peripherals.md` 3.8 - 3.10) |
| `interrupts_serial.md` | 426 | manual notes on interrupts and the serial interface "for an emulator" | register layouts are the manual's; its emulator model and "unspecified" items are superseded (`core.md` 2.6, 2.18) |
| the access timing transcript | 266 | transcript of the manual's state estimation (10.2), Tables 5-1, 5-4, 5-5, 10-4, 10-5 | source transcript, current (not public: the manual is the source) |
| `timing_part1.csv`, `timing_part2.csv` | 150, 178 | the manual's Table 10.1 as data (states, idle states) | source transcript, current, **and a build input** (`model/emu/gen_timing.py`, the `manual` check line): must stay as files |
| the transcription notes of `timing_part1.csv` and `timing_part2.csv` | 70, 81 | transcription notes for the two tables | with the CSVs; the paragraph of part 2 that reads the lists' "41" as 4 is wrong |
| `bus_timing.md` | 85 | the first bus measurement, in whole states | history; superseded (`two-phase.md` 1.1, `core.md` 2.1); two statements in it are wrong (section 2) |
| `acceptance_survey.md` | 139 | a printout of the model's interrupt acceptance per capture | superseded; model output of one day, its own header says so |

### Must survive the retirement of `core.md`

`cpu.md` points to three tables that were sections of `core.md`. Each has a file of its own now; they were
generated from the rows and the checks' lists by a tool that is no longer in the tree, and are kept by hand as
records.

| Table | `core.md` | `cpu.md` uses it in | Made from | File |
|---|---|---|---|---|
| the rows as a readable table, with the notation needed to read them and the field values with their counts | 3.3, with 3.1 and 3.2 (3.2's meanings are hand-written and checked against the rows) | 3.2.2, 4.1, 4.3 | the same rows as `make ucode` | `docs/upd78312/ucode-rows.md` |
| the SFR timing per byte: owner, cycle length, the state a write acts in and a read samples in, reset value | 4.1 | 6.1 | the machine's SFR table | `docs/upd78312/sfr-timing.md` |
| the check lines: what each line of `make check-machine` and `make check-periph-parts` compares, with its count | 6.1 | every `[C: check-machine x]` and `[C: check-periph-parts x]` tag | the checks' own list | `docs/upd78312/check-lines.md` |

The appendix proper (`build/hdl/ucode_rom.txt`, `ucode_words.txt`, `ucode_decode.txt`, by `make ucode`) is build
output and does not depend on `core.md`.

---

## 2. What was dropped (per old file: what is not carried over, and why)

Why: **W** wrong, **S** superseded by a later finding, **P** about the Python model or an emulator and not the
chip, **D** measurement detail or history.

| File | Not carried over | Why |
|---|---|---|
| `core.md` 0 - 7 | every model name, fingerprint and constant name (`m2.IntCtl.UF`, `fp ...`), chapter 0, 5.7 (the constants), 6.3 (run logs), 7 (workarounds), the "Reader's test" verdicts | P |
| | 2.8 and 5.2 M3: "the entry has 13 states" for context switching | W: the row has 11, as the manual's page 5-25 (`cpu.md` 3.8) |
| | 2.15: CRC's bits "CM00 0, CM01 1, CM10 4, CM11 5" | W: the manual has CM00 0, CM01 3, CM10 4, CM11 7 (Figure 4-14) |
| | the counts of the check lines that pin a failing count (`q59`, `q59b`, `inte2`, `latch`, `func`, `sets`) as evidence | not evidence for the number they pin; the gap behind each is a question or a line of `cpu.md` chapter 8 |
| | the timer and count unit of the CPU model (`UF = -5`, `TM_START`, `CUF`), 5.2 P1 - P5 | P: two models of one counter; the part's rule is the chip's |
| `core.md` 8 | the register classes, the dump formats, the session gates and workarounds | P, D |
| | 8.6 / 8.14: "B and RD" as the internal-ROM model | S: B is refuted by the reset captures (8.16) |
| `two-phase.md` | sections 2 - 10 as they describe `hdl-cpu-3` (signal names, removed registers, cost estimate, plan) | the core's design, not the chip; kept in that file |
| | 7.2 "the pin is sampled at M" for NMI | an inference from one fitted number; part of question 2 |
| `peripherals.md` | sections 1, 9 - 14.7 (the bench parts as a log), section 5 (the emulator's gaps), section 7 (workarounds), the model columns | D, P |
| | "a write of TM0 while counting does not reach the counter"; "one six-state period is spent before the A/D starts"; "STF at the start of the frame"; "L_STF 7 ... 10 / the chain's phase"; "the divider runs on at n >= 1"; one-shot "O-2"; TMC0 "33H" | W / S, each corrected later in the same file |
| `machine.md` | the tool sections, check tables, workaround tables, "Next" | P, D |
| | `MOV !addr16,A` with a doubled state; "an extra ALE pulse is a micro-order"; hypotheses H1 - H5; the 8-bit ALU / 8-bit bus; the PSW-latch rules of the earlier sessions; the rule ARB / HOLD; "a return clears the scan counter through ISPR"; NMI "about 10 states" and "+ m"; "standby: the fetch ends first"; context switching "13 states" | W / S |
| `bench-requests.md` | predictions, parameter tables, bench housekeeping | D, P |
| | "POPU has three extra states"; "a slow window behind DI / EI"; "vectored interrupts: no scan delay"; the structure reading "an address travels ahead of its cycle" | W / S |
| `bench-requests-peripherals.md` | all (predictions, procedure, results restated in `peripherals.md`) | D |
| `microarchitecture.md` | the step vocabulary of the earlier model, the VHDL proposal, the emulator's cycle mode | P, S |
| | "a second clock phase shows as extra ALE pulses"; "macro service is not blocked by ISPR"; "BRKCS 9 - 10 states"; "the target fetch's extra state is address setup"; "PSW direct forms use 1-state cycles"; "vector read 3 states" | W / S |
| `architecture_sources.md` | the mapping of quotes to the model's choices; the background on other CPUs; the search logs | P, D |
| | "the bus traces show at most 2 bytes fetched beyond the instruction"; "the extra ALE pulses may be NEC's glitch" | W |
| `sources/patents_...md` | all | not this chip (section 1) |
| the manual's page transcripts and extracts, the instruction table, register and access timing transcripts, the CSVs | the transcripts themselves | the manual is the source; `cpu.md` cites its pages |
| `peripherals/*.md` | the emulator audits (sections D, E); "CK0 = 1 gives fXX / 4" | P; W (not in the manual) |
| `timers.md` | the 1.5 MHz arithmetic; one-shot "N clocks"; "[derived] only CMn1 matters"; "if TM = 0 leave it 0" | D, W |
| `interrupts_serial.md` | the emulator approximations; "the save takes 24 states"; "whether the vectors follow TPF is not measured" | P, W, S |
| `bus_timing.md` | "prefetch queue: 2 bytes"; "a request flag set by software causes no interrupt"; the plan for the HDL | W, D |
| `acceptance_survey.md` | all | P |
| `core.md` 1.2 against `machine.md`, `bench-requests.md`, `microarchitecture.md` | "where the chain stands against /RESET is not known" against "the divide-by-3 runs through reset" | neither carried as fact: question 11 |
| `machine.md` against `peripherals.md` | "PWM0 does not read back what was written" against "PWMn reads the register" | neither carried as fact: question 13 |
| the transcription notes of `timing_part2.csv` | "idle states can't plausibly be 41 ... reads the constants as 4" | W: the 41 is the loop over all eight list bits |

---

## 3. The open questions

Fifteen, the cap; most consequential first. The test: the answer changes what a program running on the chip can
observe, or what happens at the generic core's ports. 31 further open items failed that test or fell below the
fifteenth and are one-liners in `cpu.md` chapter 8. **The bench is closed: none of the fifteen can be measured
any more.** Where only a measurement could settle a question, that is said and the recommendation is the simplest
circuit. All fifteen are decided.

### 3.0 The state of the list

**All fifteen are decided; each question's first line has the decision, `cpu.md` states it.**
- 2: a micro-word's state runs from the address edge (`cpu.md` 2.2).
- 1: the fetch from the internal ROM is the simplest circuit (`cpu.md` 3.1.5, `rom-fetch.md`).
- 12: the functions known from the manual only are built behind one generic, off by default.

**Accepted as a block on their recommendations: 5, 6, 7, 8, 9; decided one by one: 3, 4, 10, 11, 13,
14, 15** (14 with constants instead of generics; 3 with its text corrected against the generated rows). Each
decision is restated on NEC's page and the chip's records in `generic-audit.md`, and the first line of each question
below says what holds now. Question 9 was partly reversed there: 09 80 / 81 and their other encodings load and store A as
the chip does; 09 82 and its other encodings run the chip's row `DECC`.


### 1. The fetch from the internal ROM: which rules does the core build?

**Decided: the simplest circuit; the list of cases and its generics are dropped.** The ROM is a
synchronous memory on the shared address path, a data cycle has priority, a fetch that loses is done in the next
free state (`cpu.md` 3.1.5; worked on paper in `rom-fetch.md`). By hand against the chip: store to external RAM
11 / 11, table read 10 / 11, `mov A,!addr16` 10 / 11, a call through the mask ROM 316 / 315, a later entry into it 180 / 182 (the
list: 12, 12, 11, 322, 195); the reset routine 26 / 23 and one RET of q41 46 / 45, where the list was exact.
**Reset timing is not a design goal:** the gate against the reset captures compares order, address and data
with a floating offset. The observation that AD0 - 7 may be a second shared resource (`rom-fetch.md` 3) is not
pursued. The text below is the record.

- **Question.** The rules of `cpu.md` 3.1.5 are a list of cases. In ROM code that mixes external data cycles with
  four-byte instructions the chip is one to three states apart from them per instruction. Build the list as it
  is, or derive one circuit first?
- **Why not settled.** The manual gives one state per byte and nothing else (PDF 280). The older captures of ROM
  code (the q41 line, the reset captures) agree with the list. The last two sets (q59, q59b: routines of the mask
  ROM's user program) do not: a store to external RAM is 11 states on the chip and 12 by the rules, a table read from
  external memory 10 against 12, `mov A,!addr16` 10 against 11; a whole call through the mask ROM 316 against 322 or 312
  depending on the variant. Two sessions tried single rules: a rule that fits the
  stores breaks the pushes of a CALL and the reset captures; "a doubled first state keeps the fetch in flight"
  fits q59b and fails all reset captures. The two groups of evidence contradict each other within every rule
  tried.
- **Options.** (a) Build the list of `cpu.md` 3.1.5. (b) Design the ROM fetch anew on paper from the per-entry
  table of q59b (one row per test: the chip's state counts) and the older captures together, as one
  circuit, before any VHDL. (c) Build (a) with the fetch's two delays as generics.
- **What each changes.** The state count of instructions that run from the internal ROM, nothing else: no bus
  cycle is added or lost, no result changes. With (a) a call through the mask ROM's user program is about
  1 % to 4 % off in length. (b) changes the bus unit's ROM part (a handful of flip-flops and their rule).
- **The hand check (on paper, three cases, no machine run).** Each case is a step of the q59b record:
  the call entered at the instruction against the call entered at the next instruction, both behind the CALL's
  branch (`J` in state j shows the target's first fetch, its byte comes in j + 1, then one byte per state). Rows of
  ucode-rows.md 3, the rules of `cpu.md` 3.1.5 (with "a doubled first state starts nothing", `cpu.md` 3.1.2, and
  so ends no fetch: the withdrawn core document, 8.6, finding 3), external cycles of 4 states, states S to S (`cpu.md` 2.2).
  1. *Store to external RAM*, a 4-byte store of A to a based, indexed address (row `^4 · RX>TA $4 · I>TB add.w ad ·
     gap · R1>DO dbl · Wa(AD)`) in front of the same store at the next instruction. `^4` ends in j + 4, `$4` in j + 5; the
     latches are free in j + 7; the fetch with its address state in j + 7 brings the next store's 0A in j + 8, the
     doubled first state (address on the pins from its S, ALE from its H), and is kept; the fetch with its address
     state in j + 8 is ended by the write's T1 in j + 9; none while the write runs (j + 9 ... 12); an address
     state of its own in j + 13, the second store's last three bytes in j + 14 ... 16; the next store's T1 in j + 21,
     against j' + 9 when entered at the second store: **12** (chip 11).
  2. *Table read from external memory*, a 4-byte read of A from a based, indexed address (row `^4 · RX>TA $4 · I>TB
     add.w ad · gap · Ra(AD) · Rd`) in front of a 2-byte shift. `$4` in j + 5; the fetch with its
     address state in j + 7 is ended by the read's T1 in j + 8 (address on the pins from its S); data state
     j + 11 (/RD rises at its H); an address state of its own in j + 12, the shift's two bytes in j + 13 ... 14,
     where the shift's `$2` ends, against j' + 2 when entered at the shift: **12** (chip 10).
  3. *`mov A,!addr16` from external RAM* (4 bytes; row `^4 · gap · gap · Ra(1) $4 · Rd`) in front of a 4-byte
     indexed read of A. `^4` ends in j + 4 and keeps the bytes, so no fetch
     runs; T1 and `$4` in j + 7, data state j + 10; the latches free in j + 9, inside the read; an address state of
     its own in j + 11, the four bytes in j + 12 ... 15, where the next row's `^4` ends, against j' + 4 when
     entered at the indexed read: **11** (chip 10).

  The three totals are those the withdrawn core document, 8.6 gives for the rules. **Result: the decided reading changes none of the
  predictions**, because the rules place every fetch against whole states only (the T1 that ends a fetch in
  flight, the states a cycle runs, the address state of its own behind it, the latch free two states after its
  byte is taken), which are the same words in both countings, while the reading moves only edges inside a state
  (the address from the middle of the state in front of T1 or of the doubled first state to that state's start,
  ALE's edges, /RD's rise into the middle of the data state); and a fetch is kept through a doubled first state
  with the external address on the pins, so where the address appears within a state is not what ends a fetch.
- **Recommendation.** Question 2 is decided and gives no new rule for the ROM fetch (the hand check above); by
  the condition this recommendation set, that leaves (c): the list of `cpu.md` 3.1.5 with its two delays as
  generics, the residual of 1 % to 4 % in a call through the mask ROM accepted. Reason: the subject was closed with a stop
  rule after two attempts (no stored data can improve it); a third attempt without a new rule would repeat them.

### 2. The state boundary: does a micro-word's state run from ALE's fall or from the address edge?

**Decided: (b).** The text below is kept as the record.

- **Question.** All documents count a state from B (ALE's fall) to B. The chip has every cycle's address on the
  pins from the M before T1, also when the cycle's own word forms it. Is the word's state B to B, with the address
  formed ahead of the word, or M to M, with the address as the word's own transfer?
- **Why not settled.** The manual never names a state against the bus; its waveform (PDF 496) draws the CLK
  period from the edge at which the address changes, with ALE's edges and /RD's rise in the middle of a period,
  and tSAL = 1.5 T. The captures show pins only. What could distinguish the readings without a bench:
  (1) *where read data are taken against where the word that uses them runs*: data are taken at /RD's rise, a B.
  Reading B-to-B: they are latched at the boundary and the `Rd` word's transfer uses them in the phase after.
  Reading M-to-M: they are taken at the end of phase 1 of the `Rd` word, that is, through a latch that is
  transparent during the very phase in which they are transferred. Both are consistent; the second needs no
  register between pin and ring. (2) *A cycle whose address comes from a register-file read in its own word*
  (`RB>AD,TA stp.w Ra(AD)`, 17 such words): under B-to-B the chip would need that file read half a state before
  the word, in the state of another word that may use the one port itself. **The search in the stored captures
  is done: such cases exist, 125 of them, and in every one the address is on the pins early** (below).
  (3) *Write data* appear from M of T2 to M of T4,
  the address from M to M: in the M-to-M reading everything on AD0 - 7 changes at state boundaries. (4) NMI's
  measured 6.45 states and the half-integer in it are what a sample at M gives; under M-to-M that is a sample at
  the state boundary. None of (1), (3), (4) is proof, and neither is (2): see "What the search shows".
- **The search of point (2).** One pass with a read-only script over the pod records
  (`build/itest/bq/<set>/test_<n>.npz` of the main checkout; the cycle reader is that of
  `hdl/upd78312/tools/capread.py`, extended by the time from the last change of AD0 - 7 to ALE's fall;
  the tests' programs are in `<set>_trace.json`; the Python machine was not used). Of the 17 words, seven stand
  directly behind a word with a file access (the rows of ucode-rows.md 3): MOVBK's write (`L>RS · RB>AD,TA stp.w
  Wa(AD)`), CMPBK's second read (the same with `Ra`), CMPM's first read (`RA>TB · RB>AD,TA stp.w Ra(AD)`), and
  the memory read of the four macro-service rows "in" (`L>RMCL · RMP>AD,TA inc.w Ra(AD)`). The 6 342 tests of the
  64 sets with a program list were filtered by name for these instructions: 82 captures opened, 185 candidate
  cycles looked at, **125 of them the wanted case**. Cycle numbers count the ALE falls of the record from 0;
  the lead is the time from the address byte's last change to ALE's fall, in states of 166.7 ns (samples of 16
  or 20 ns; the nominal 1.5 less the pin's settling time):

  | Word | Set: test: cycles | Cases | Where the cycle stands | Lead |
  |---|---|---|---|---|
  | MOVBK's write, source and destination in external RAM | q10: 1: 1334, 1337, 1339; 7: 1332, 1335, 1337. q16: 2: 1329, 1331; 7: 1335, 1337; 12: 1332, 1335; 17: 1333, 1336. q25: 4: 277, 280, 283; 5: 280, 283, 286. q27: 21: 251, 253 ... 263; 22: 252, 254 ... 264. q6c: 57: 1365, 1368, 1371; 64: 1369, 1372, 1375 | 40 | ALE falls 5 + m states behind the source read's (m = 0 ... 3): one state lies between the read's last state and the write's T1, as the row says | 1.20 ... 1.44 |
  | CMPBK's second read, both in external RAM | q11: 16: 1331; 17: 1328, 1331; 19: 1328; 20: 1329, 1332; 22: 1329; 23: 1330, 1332; 24: 1327, 1329, 1331; 26: 1328; 27: 1329, 1331. q24: 70: 276, 279; 71: 281, 284; 72: 277, 280; 73: 281, 284. q25: 20 to 31, two each (276 ... 284) | 47 | 5 states behind the first read's ALE fall: one state between | 1.20 ... 1.44 |
  | CMPM's first read, external RAM | q11: 0: 1325; 1: 1325; 2: 1322; 3: 1324; 4: 1325; 5: 1321; 6: 1322; 7: 1324; 8: 1324; 9: 1323; 10: 1326; 11: 1328; 12: 1325; 13: 1323 | 14 | behind the opcode's fetches; that `RA>TB` is the word in front is the row's statement, the pins cannot show it | 1.08 ... 1.20 |
  | the memory read of a macro-service transfer "in" (8 and 16 bits, MSP incremented and kept, memory external and internal) | q31: 44: 272, 285, 298; 45: 275, 288, 301; 46: 275, 288, 301; 47: 275, 288, 301; 48: 274, 288, 297; 49: 275, 289, 303; 50: 275, 289, 299; 51: 274, 288, 302 | 24 | T1 is the state behind the last state of the fetch in front; the three words in front run beside that fetch, so their order is the row's statement | 1.34 ... 1.44 |

  For comparison, all 642 371 cycles of the 82 captures (2 392 ALE spikes shorter than 0.6 state left out):
  579 082 have a lead of 1.15 to 1.6 (the M before T1), 1 022 of 0.9 to 1.15, 60 839 of 2.15 to 2.6 (a doubled
  first state), 1 428 a longer one (the bus already showed the byte), **none below 0.9**: no cycle has its
  address at the B before T1 or later, and the 125 cases lie where every other cycle lies.
- **What the search shows.** (i) The address of these cycles is out at the M before T1 like any other; there is
  no "late address" case in the captures, so under B-to-B the address would be formed ahead of the word for
  every cycle without exception. (ii) Under B-to-B with the rows as they stand, the file is read for the address
  in the same state in which the word in front writes or reads it: two file accesses in one state in 125
  measured places (for MOVBK and CMPBK the pins fix that state: it is the one state between two cycles). That
  breaks the rule "one register-file access per state" (`cpu.md` 2.3, an `[A]`) the core's single-port file is
  built on. (iii) It does **not** rule B-to-B out: each of the seven words can be rewritten within the rows'
  limits with the address transfer one word earlier and the word's other jobs moved behind it (worked out on
  paper for the four row shapes, with the same state counts; not generated, not run). B-to-B then means: a
  cycle's address transfer always lies in the word in front of its `Ra` / `Wa` word, which is the shape most
  rows already have (`RB>AD · gap · Ra(AD)`). So this search alone does not decide; the second one does, as
  far as the rows' limits go.
- **The second search: RET behind an instruction with a tail.** RET, RETI and POP PSW have `SP>AD Ra(AD)` as
  their second word, behind a first word that carries the tail of the instruction before; the row has no earlier
  word that could take the address transfer. Wanted: such a row directly behind an instruction whose result
  leaves the ALU in its last word and is written by the tail (`ALU R8,IMM`, `ALU R8,R8`, `ALU R8,saddr`: in
  ucode-rows.md 3 the pass is in the last word, so the write cannot be earlier), with the return's opcode already
  fetched, so that no cycle lies between. Same tooling, one pass: the 6 342 test programs were scanned for the
  bytes of such an instruction in front of 56H / 57H; 36 captures opened (424 656 cycles, 1 694 RETs found in
  them by their two stack reads and the branch to the address read, the monitor's included; lead of the first
  stack read 1.08 ... 1.44, median 1.25, as every other cycle). In 17 of the 36 the instruction really stands in
  front of a RET (the others are operand bytes with a NOP between), all with the code in internal RAM; in **6**
  the RET's opcode was fetched before the instruction's last word. No program has such an instruction in front
  of RETI or POP PSW (their predecessors are stores, bit instructions on memory, NOP, or the entry itself).

  | Capture: cycle | Program | What the pins fix | Lead |
  |---|---|---|---|
  | q6c: 18: 1373 | `ADD A,saddr` x 4 ; RET | the stack read's ALE falls 3.00 states behind the saddr read's: the data state, **one** state, T1 | 1.32 |
  | q6c: 37: 1372; q6c: 39: 1381 | `XOR A,PSWL` (01 9D FE) x 3 ; RET | the same behind the PSW's 2-state cycle: 3.00 | 1.20, 1.32 |
  | q6c: 16: 1371 | `ADD A,X` x 4 ; RET | T1 begins 3 states behind the end of the fetch burst that delivers the second byte and the RET's opcode: two words of the ADD, **one** state, T1 | 1.32 |
  | q6d: 1: 1362; q6d: 27: 1361 | `SUB A,#byte` x 3 ; RET and `OR A,#byte` x 3 ; RET | T1 begins 2 states behind the end of the fetch burst that delivers the immediate byte and the RET's opcode: the instruction's last word, **one** state, T1 | 1.32, 1.32 |

  In all six exactly one state lies between the word in which the ALU makes the result and the stack read's
  T1, and the stack address is on the pins in the middle of that state. By the rows that state is the return's
  first word, in which the tail writes the result into the file.
- **What the second search shows.** Under B-to-B the transfer `SP>AD` lies in the first half of that same
  state. With the rows' limits as they stand that is a second ring transfer in one state (L into the file, SP
  into AD) and a transfer of the row's own in its first word; both are forbidden (`cpu.md` 4.2). **No
  rewriting of a row avoids it**: the return has no earlier word, and the instruction in front cannot write its
  result earlier (for `ALU R8,R8` three file accesses in three states; for `ALU R8,IMM` the immediate arrives
  with the fetch; for `ALU R8,saddr` only if internal read data were used a state before the cycle's data
  state, against `cpu.md` 3.1.2). B-to-B can be kept only by giving up a limit or adding a part: (1) two ring
  transfers in a state; (2) a path from SP to the address pins beside the ring, which the manual's drawing
  does not have (SP is on the ring); (3) a new tail rule: behind such an instruction the tail is written in the
  return's second word, whose own transfer B-to-B has moved ahead (a tail kept for two words, in three rows).
  Under M-to-M the six cases need nothing: the tail is the first word's transfer, `SP>AD` the second word's, and
  the address appears where that transfer begins. This is a statement about the rows and their limits, which
  are `[A]`: it shows that B-to-B does not fit the micro-program as it is, not that the chip cannot be built
  as (1), (2) or (3). The anchors of the last three cases rest on the fetch rules for code in internal RAM
  (`cpu.md` 3.1.5); the first three rest on the pins alone.
- **Options.** (a) B to B, as now. (b) M to M.
- **What each changes.** In a latch-based chip an address appears early in the phase in which it is transferred
  (the latch is transparent); in an edge-triggered core at the phase's end. Under (a) the chip must look ahead:
  the next word's bus field and address source are needed half a state early, for which no part is known; the
  core is one state late by structure (`cpu.md` chapter 7). Under (b) nothing looks ahead; the phases keep their
  jobs but the pins move against them (ALE's edges, /RD's rise and the data latch at the end of phase 1; /RD's
  fall and the address at a boundary); the core could have its address half a state after the chip's instead of
  one, and the register table of `two-phase.md` shifts by half a state for the bus unit. State counts, rows and
  results are the same in both.
- **What `cpu.md` says:** 2.2 names the two edges S (the address edge, formerly M) and H
  (formerly B) and states the reading once; 2.3, the register tables of chapter 3 and chapter 5 count by it;
  chapter 7 keeps the decided reading only. The rows are unchanged.
- **Recommendation.** (b), now on evidence: the second search decides the question as far as the stored
  captures and the rows' limits can. (a) does not fit the micro-program as it is: in six measured cases it needs
  a second ring transfer in a state, and no rewriting of a row removes that; (b) leaves the rows, the tail and
  the rules of one transfer and one file access per state as they are in all 131 measured cases. It is also the
  manual's own drawing, needs no circuit that nothing else asks for, and makes four separate oddities (the early
  address, the sample at M, the data path, the write data) one ordinary two-phase design. What stays open is
  only whether the chip is built against the limits ((1) to (3) above), which no stored capture can show. It
  must be decided before the VHDL session assigns phases to the bus unit.

### 3. Which string instructions are left for a pending request, and where?

**Decided: (a): every string has the way out behind a complete element**, on the manual's interrupted
state count for every string [M p.253 (iv)] (`generic-audit.md` row 22). **Correction of the text below:** it says the rows give only MOVBK and MOVM a way out. That is not so: the generated rows (`make ucode`, `build/hdl/ucode_rom.txt`) have the `xit` branch in the CMPBK strings (word 557), the CMPM strings (572), MOVBK (790) and MOVM (804), behind the element's count and compare; only XCHM and XCHBK have none, and they get the same. Where the chip's exit lies against the count of C stays unknown. `cpu.md` states it. The text below is the record.

- **Question.** MOVBK is left behind an element by a branch to its own address and restarted by the RETI. The
  rows give MOVM the same and give XCHM, XCHBK and the compare strings no way out. Is that right?
- **Why not settled.** The manual says every string can be interrupted and gives a state count for it (PDF 253
  (iv)) but not where the string stops or what C holds. Measured: MOVBK only (two captures). One later capture
  (q59) shows `CMPME [DE+],A` left by a request where the rows run it to its end. A compare string counts C
  before it compares, so the place of the way out decides what the restarted string sees.
- **Options.** (a) Every string has the way out behind each element, as MOVBK. (b) Only MOVBK and MOVM, as the
  rows now. (c) Every string, with the compare strings leaving before C is counted.
- **What each changes.** The interrupt latency during a string (up to 256 elements) and, for compare strings, C
  and the flags after an interrupted run: a program can observe both. In the micro-program: four words and a
  branch word per string row.
- **Recommendation.** (a). Reason: the manual says all of them, the one capture of a compare string agrees, and
  one way out in one place is the simplest micro-program. A measurement would be needed to choose between (a)
  and (c).

### 4. Does IE set by POP PSW clear the scan counter?

**Decided: (a): as EI does**: the manual's sentence [M p.186], which fits q59 without a level in service;
with level 7 in service the chip is 4 states later and no rule is found (`generic-audit.md` row 8: open). `cpu.md`
states it. The text below is the record.

- **Question.** EI clears the scan counter; a return that sets IE clears it three states behind the PSW write.
  What does POP PSW do when it sets IE?
- **Why not settled.** The manual says "the IE flag is set" clears the counter (PDF 186) without naming
  instructions, and warns that an interrupt right behind POP PSW followed by an instruction of two bytes or more
  "may overrun" (PDF 531). One capture set (q59): with no level in service the chip is exactly "cleared as by
  EI"; with level 7 in service the entry comes four states later than that, and no rule tried fits.
- **Options.** (a) POP PSW clears the counter as EI does. (b) As a return does (three states behind the write).
  (c) Not at all.
- **What each changes.** The states from POP PSW to the entry of a pending interrupt (up to 16). One term in the
  counter's clear. The overrun of PDF 531 is not built in any option.
- **Recommendation.** (a). Reason: it is the manual's sentence and fits the case without a level in service; the
  other case needs a measurement.

### 5. Acceptance in the cases no rule explains

**Decided (accepted as a block with 5 to 9): (a): the rules of `cpu.md` 3.6 as stated**: three single
captures at a rule's edge, no timing in the manual (`generic-audit.md` row 9: open). `cpu.md` chapter 7 states it.
The text below is the record.

- **Question.** Three observations of the interrupt acceptance stand unexplained: one test in which a held state
  and a fetch meet (q30, test 152); a request raised eight states after its own macro-service transfer's SFR
  read starts (lost at 6 and 7, kept from 9); two sources raised at once by software (one of four captures
  agrees with the fixed order). Build the rules of `cpu.md` 3.6 as they are?
- **Why not settled.** The irq check line passes with these captures counted as they are; the cases are single
  captures at the edge of a rule, and the manual has no timing for them.
- **Options.** (a) The rules as stated. (b) Search the stored captures of these three cases once more on paper
  for a common cause before coding the controller.
- **What each changes.** One state of an entry's time in rare coincidences; for "state 8", whether one request is
  lost or kept.
- **Recommendation.** (a). Reason: each is one capture at the edge of a rule the other captures hold, and (b) has
  no new data.

### 6. What does a read of the PSW through the 01 prefix return?

**Decided (accepted as a block with 5 to 9): (b): the core returns the PSW**: FFFEH / FFFFH are not in
the manual's SFR list, the PSW is read by its own encodings [M p.64]; the chip's low byte (the next opcode byte) is a
record, its high byte has no rule (`generic-audit.md` row 7: open; function test 44 excepted). `cpu.md` chapter 7
states it. The text below is the record.

- **Question.** A form with a register destination that reads FFFEH / FFFFH through the 01 prefix is not answered
  by the PSW. The low byte is the queue's head; the high byte follows "a store loads a latch, a load keeps it" in
  about two thirds of the measured bytes. What does the core return?
- **Why not settled.** It is not an instruction of the manual (the PSW is read in 8-bit units, PDF 64). Seven
  capture sets were made; every rule found was refuted by the next; the last rule leaves 71 of 194 latch bytes
  unexplained (an external load clears bit 7; some internal loads clear bits).
- **Options.** (a) Build the last rule (an 8-bit latch loaded by every write cycle's byte). (b) Return the PSW
  itself. (c) Return a constant.
- **What each changes.** Only the value such a read returns; (a) costs eight flip-flops. The manual defines no
  such read.
- **Recommendation.** (b). Reason: for the generic core the documented meaning of the address is the least
  surprising; (a) reproduces the chip in two cases of three at the price of a rule nobody can explain.

### 7. `MOV STBC,#byte` and `MOV WDM,#byte` with a third byte that is not the complement

**Decided (accepted as a block with 5 to 9): (a): the write does not happen.** `cpu.md` chapter 7 states it;
the core builds it (`hdl/upd78312/README.md` 1.8). The text below is the record.

- **Question.** What does the chip do when the check byte is wrong?
- **Why not settled.** The manual only says the registers "can be written only by executing a special
  instruction" (PDF 210, 175). Never measured.
- **Options.** (a) The write does not happen, the instruction takes its states. (b) The write happens (the byte
  is not checked). (c) (a), and something else happens besides.
- **What each changes.** Whether a wrong encoding can stop the clock or start the watchdog: a comparator and a
  gate on the write.
- **Recommendation.** (a). Reason: it is what the encoding is for, and the simplest circuit that uses the byte
  at all. Only a measurement could tell (a) from (c).

### 8. The manual's fault 12.3: built or not?

**Decided (accepted as a block with 5 to 9): (a): not built.** `cpu.md` chapter 7 states it. The text below is the
record.

- **Question.** "If an instruction which accesses an saddr area is executed immediately after a specific SFR has
  been manipulated by an arithmetic / logic operation instruction, the SFR area is accessed instead" (PDF 527).
  Does the core have it?
- **Why not settled.** The manual lists registers at xxEH and instructions. Four of eight stored tests on the PSW
  show the fault, four do not (those that show it wrote a PSWH with bit 0 set); which written values trigger it
  is not known, and the cause (a page bit kept from the cycle before) is a guess.
- **Options.** (a) Not built. (b) Built as the manual words it, for every listed register and instruction.
- **What each changes.** Where the saddr access after such an instruction goes: a program written to the
  manual's caution never sees it. (b) is one flip-flop for the page bit and its condition, with the condition
  uncertain.
- **Recommendation.** (a). Reason: a documented defect whose trigger is not pinned; software avoids it.

### 9. The encodings 09 80 to 09 83

**Decided (accepted as a block with 5 to 9): (c): a no-operation of four bytes; partly reversed
by the audit of `generic-audit.md`:** 09 80, 81 and their other encodings (bits 1 - 0 = 0, 1) load and store A as the chip does (16
function tests; `generic-audit.md` row 1). 09 82 and its other encodings (bits 1 - 0 = 2) run the chip's row `DECC`
as read (option (a) for this row: the chip's designers added no special handling
for these encodings, the core has none either): C - 1, an external read at the next instruction's address, the
write of its byte to FFBBH; not measured: the write's high address byte (FFH assumed: A13, A12, A9, A8 = 1 seen) and
test 1821's FFH at D104H (`generic-audit.md` row 2). 09 83 and theirs (bits 1 - 0 = 3) stay a no-operation of four
bytes, eight states, no bus cycle: the byte the chip writes is not known (row 3). An opcode the decode has no
instruction for is a no-operation of its length, three states (`cpu.md` chapter 7; `hdl/upd78312/core_rows.txt`
C1, C2). The text below is the record of the first decision.

- **Question.** On the plain µPD78312 these four-byte encodings (MOVW rp,!addr16 on the µPD78312A) do something:
  09 80 acts as `MOV A,!addr16`, 09 81 as the store, 09 82 reads at the prefetch address, counts C down and
  writes a byte whose value is not known, 09 83 writes to FF00H + the fourth byte. Does the core build them?
- **Why not settled.** Not in the manual; rows read from four captures and 16 function tests, one of which
  (test 1821) shows a byte nobody can explain.
- **Options.** (a) Build the four rows as read, the unknown byte as FFH. (b) Treat them as the µPD78312A does.
  (c) Treat them as no operation of four bytes.
- **What each changes.** What a program sees that executes an undefined encoding; four rows and three address
  sources in the micro-program.
- **Recommendation.** (c). Reason: undefined in this chip's manual and not explained; (a) carries a guess into the
  ROM.

### 10. INTE0, INTE1 and NMI: which input circuit?

**Decided: (a): one circuit, the measured one** (INTE2's, q54, against the manual's "three system
clocks" [M p.178]; INTE0 / INTE1 never driven: `generic-audit.md` row 13, open). `cpu.md` states it. The text below
is the record.

- **Question.** INTE2's noise remover is measured: two samples a state apart. INTE0 and INTE1 are not measured,
  and the edge selection of INTM and NMI's path (an analog delay, then six states) only in one setting. What do
  the other inputs get?
- **Why not settled.** The manual says "wider than three system clocks" for all three digital inputs (PDF 178),
  which INTE2 refutes. The other pins could not be driven on the test board (`test-board.md`).
- **Options.** (a) INTE2's circuit three times, INTM's edge selection in front as the manual draws it; NMI as a
  six-state chain. (b) The manual's three clocks for INTE0 and INTE1.
- **What each changes.** The shortest pulse that makes a request and the delay from pin to flag: one flip-flop
  per input.
- **Recommendation.** (a). Reason: one circuit, the measured one.

### 11. Which stages of the clock chain does /RESET clear?

**Decided: (a): one defined start**, one of the phases the 24 warm resets allow; the manual is silent
(`generic-audit.md` row 14, open). `cpu.md` states it. The text below is the record.

- **Question.** The count unit's divider by 3 and the dividers behind it: where do they stand at the release of
  /RESET?
- **Why not settled.** The manual is silent. Early captures (24 warm resets) need three consecutive phases of six
  and never the other three, read then as "the divider by 3 runs through reset, the stages behind it are
  cleared"; the withdrawn core document, 1.2 says "not known" and resets everything. The check accepts any phase that fits, so it
  does not decide.
- **Options.** (a) /RESET clears all stages. (b) It clears the binary stages and not the divider by 3. (c) None.
- **What each changes.** The first timer and counter values a program reads after reset (by up to two count
  clocks) and the phase of the A/D's and the timers' clocks against the program. A reset input on two
  flip-flops.
- **Recommendation.** (a). Reason: a simulation and a test need a defined start, and (a) is one of the three
  phases the captures allow under (b).

### 12. The blocks known from the manual only

**Decided: (d), with one generic.** All are built from the manual and marked as unverified, behind
**one** generic for all of them ("functions from the manual only"; not one per block), off by default (off, the core
holds only what a record has checked; `generic-audit.md` rows 15, 16).
Each function is written together with the peripheral it belongs to, not as a job of its own; the variant with
the generic on gets a synthesis run and a test from the manual's wording. The text below is the record.

- **Question.** These have no measurement: the count unit's pin modes 1 to 4 with their noise remover, and how
  COV / CUF are set and cleared; the capture on EXIFn and on TBF; the real-time port's TRG strobe; TO0; the
  serial I/O-mode reception; P4, P5 and MM's memory modes; the PWM's restart on MOD; the serial clock taps
  beyond the second. Build each from the manual's wording?
- **Why not settled.** Their pins are tied or not reachable on the test board. Where the manual was measured elsewhere
  it was wrong in detail five times (the remover's sample count, the compare flag of channel 0, the one-shot's
  clock selectors, nesting of NMI and watchdog, the scan counter's clear at a return).
- **Options.** (a) Build all from the manual, marked as unverified in the VHDL. (b) Build only what a generic
  user needs first (ports, MM's modes, pin modes) and leave the rest out with an assertion. (c) Leave out what
  no record covers. (d) Build all from the manual behind a generic per block, off by default.
- **What each changes.** Whether the generic core has these functions at all, and whether a build with them
  carries logic that was never held against a chip. A rough cost per block (LUT6 and flip-flops; an
  estimate from the manual's register widths and the logic its wording implies, not a synthesis; the counters,
  shift registers and capture registers these blocks share with the measured parts are not counted):

  | Block | Reasoning | LUT | FF |
  |---|---|---|---|
  | count unit: pin modes 1 to 4, noise removers, COV / CUF | per channel two pins with INTE2's remover (3 FF, 2 LUT each), count pulse and direction from two edges in four modes (4 LUT), two flags set by carry / borrow and cleared by a write (2 FF, 4 LUT); two channels | 24 | 16 |
  | capture on EXIFn and on TBF | a trigger selection in front of four existing 16-bit registers | 8 | 2 |
  | real-time port's TRG strobe | one edge detector and a gate | 2 | 1 |
  | TO0 | TO1's measured circuit once more (one toggle flip-flop) | 2 | 1 |
  | serial I/O-mode reception | the receiver's shift register and bit counter exist; the clock selection and the control of eight bits | 8 | 3 |
  | P4, P5, MM's memory modes | P4 latch 8, P5 latch 8, PM5 8 (MM's three bits exist); read multiplexer one LUT per bit (16); port or address per pin group (12); the address ranges that are external, per mode (6, the only part inside the CPU core's bus unit) | 34 | 24 |
  | PWM restart on MOD | one term in the counter's load | 2 | 0 |
  | serial clock taps beyond the second | the tap multiplexer exists; its other inputs | 2 | 0 |
  | **sum** | to a factor of about 1.5 either way | **82** | **47** |

  Against the core's budget of 1 800 LUT and 750 FF (`two-phase.md` 9.2): the budget is for the
  joined CPU core (datapath, sequencer with former, bus unit, interrupt controller, system control); of these
  blocks only MM's address ranges lie in it (about 6 LUT, 0.3 %). The rest are peripheral entities outside that
  sum; if they were counted against it they would be 4.6 % of the LUTs and 6.3 % of the flip-flops.
- **Recommendation.** (d). Reason: the numbers show that area is no reason to leave anything out (about 80 LUT
  and 50 FF in all, 6 LUT of it in the core); the reason for the generic is verification, not size. The core is
  generic and an unverified block that follows the manual is more use than a missing one, so all are built and
  marked; a build with the generic off carries no logic that was never held against a chip.

### 13. PWM0's read-back and PWM1's write length

**Decided: (a) and (c)**: (a) the manual's read / write register and the later capture set (q24); (c)
the two channels one circuit twice, PWM1 never measured (`generic-audit.md` row 18; the unit itself is not built
yet). `cpu.md` states it. The text below is the record.

- **Question.** One capture set shows PWM0 reading back other bytes than were written (15H, 0CH, 00H); a later
  one shows it reading the register (40H, 48 samples). A write to PWM0 is a 2-state cycle; PWM1 was not measured.
  What does a read of PWMn return, and how long is a write to PWM1?
- **Why not settled.** The two sets wrote under different conditions (the first from code in internal RAM, the unit's setting not stated in the
  documents; the second with the unit running); neither can be shown wrong from the stored
  material. The manual lists PWMn as read / write.
- **Options.** Read: (a) the register; (b) something else while the unit is off. Write to PWM1: (c) 2 states as
  PWM0; (d) 3 as every other SFR.
- **What each changes.** The value a program reads back; one state of a write to PWM1.
- **Recommendation.** (a) and (c). Reason: (a) is the manual and the later, cleaner measurement; (c) because the
  two channels are one circuit twice.

### 14. The latencies fitted with a range

**Decided: the recommended values as named constants in one package, not generics, each with its range and source in the comment** (for example `-- A/D start: 4 (captures allow 4..5)`): each range is what the captures allow, the manual has none
of the numbers (`generic-audit.md` row 23). `cpu.md` states it. The text below is the record.

- **Question.** Several delays are known only to a range: the A/D's start (4 or 5 states behind the write); the
  CLR pins' remover (7 or 8 states); NMI's entry behind STOP's release (4 to 7 states); SRF's delay behind the
  stop sample (3, in some calls 4, cause not found); the timers' fCLK / 128 against TBC6's fall (1 to 3 states);
  EXIF2 behind the remover's second sample (a fraction of a state); whether a pulse too short for the remover
  can still trigger the A/D and the timer (one observation says no). Which values?
- **Why not settled.** Each range is what the stored captures allow; the manual has none of the numbers.
- **Options.** (a) The lowest value of each range as a constant. (b) The same as generics of the entity.
- **What each changes.** One state in the time of a flag; one flip-flop each.
- **Recommendation.** (b) with the values A/D 4, CLR 7, NMI 4, SRF 3, fCLK / 128 one state behind TBC6, the
  trigger behind the remover. Reason: these are the values the checks run with; as generics they cost nothing and
  say plainly that they are not known to the state.

### 15. The rows no capture pins

**Decided: (b): the paper table, as the first step of the VHDL session** (`generic-audit.md` row 24).
`cpu.md` states it. The text below is the record.

**Carried out** (the core's gate 2 compares every class and form it runs with Table 10.1,
`hdl/upd78312/gates/counts.txt`; `cpu.md` 3.2.3): of the rows that differ from the table, 62 are pinned by captures
(among them MOVW SP,#word / SP,AX / AX,SP at 3 states, decided by the captures of 2026-12-03), and 11 that no capture pins or
separates are accepted as built [O]: XCH A,sfr, CMP sfr,#byte, CMP saddr,#byte in FF00H - FF1FH, MOV1 sfr.bit,CY (the
manual's figure a probable misprint); the six PSW forms without the 01 prefix and `MOV STBC,#byte`
(the manual's figure cannot be tested: the bench is closed). None is open
(`hdl/upd78312/gates/counts_accepted.txt` gives each one's reason).

- **Question.** Some rows stand on analogy with their neighbours: the bit branches and BTCLR / BFSET on an SFR;
  `BR [rp]` / `CALL [rp]` with the pair's address in external memory; CALLT with TPF = 0; a page byte taken
  before its second byte is there; lists with no bit set; strings with one element or with C = 0; shifts and
  RORC / ROLC by 0; PUSHU / POPU's extra word from external code; the 01 prefix's own length. Accept them?
- **Why not settled.** Each was on the bench list and not run. The manual's Table 10.1 gives a count for each
  that the neighbours' rows differ from in known ways.
- **Options.** (a) Accept the rows as they are. (b) Check each against the manual's count and its measured
  neighbour on paper and list the ones where the two disagree.
- **What each changes.** One or two states of those instructions; for the empty list, some forty.
- **Recommendation.** (b), as a table in the VHDL session's first step: it costs an hour and tells the tests
  which rows are not backed.

### Where the items of `two-phase.md` 11 and 12 and of the withdrawn core document, 5 went

| Item | Went to |
|---|---|
| `two-phase.md` 11.1 - 11.6 | decided: `cpu.md` chapter 7 |
| 11.7, 12.1 (F1) | question 2 (decided) |
| 12.2, 12.3, 12.5, 12.7 | `cpu.md` chapter 8, lines 15, 13, 16, 17 |
| 12.4 (which edge samples NMI) | question 2 (decided) |
| 12.6 (the cost) | the core's, not the chip's |
| the withdrawn core document, 5.1 (the take) | fact, `cpu.md` 3.6.3 |
| 5.2 P1 - P5 | model against model: dropped |
| 5.2 M1 - M6 | facts, `cpu.md` 3.2.3, 3.6, 3.8, 3.9 (M3 corrected: 11 states); M7 question 8 |
| 5.2 R1, R4 - R6, R9, R11 | `cpu.md` chapter 8; R2 question 6; R3 question 1; R7 question 7; R8 question 9; R10 question 13 |
| 5.3 | question 6 |
| 5.4 | questions 12, 14; `cpu.md` chapter 8 lines 19, 23 |
| 5.5 | question 12; INTE0 / INTE1 question 10 |
| 5.6 | `cpu.md` 3.2.2 and chapter 8 line 11 |

---

## 4. What could not be checked

1. Manual pages opened as images and every citation of `cpu.md` to them checked against the page: the ten cited
   most often (counted by a script over the `[M p.N]` tags: PDF 35 eleven times, 186, 280 and 495 five each,
   212, 216 and 221 four each, 489, 210 and 211 three each; four more pages also have three and were not
   opened: 174, 191, 220, 233), and PDF 496: 56 citations checked (tags that name one of these pages, range
   ends included, counted after the corrections). Two were wrong and are corrected: the
   check byte of `MOV STBC,#byte` is not on PDF 210 (which has only "a special instruction"; the tag now names
   PDF 468, not opened), and PDF 211 does not say that SBF "is set by the write" (it says SBF cannot be cleared
   by software or by /RESET; the sentence now says that). PDF 61 - 63 and 103 were read as images when the
   document was written. Every other `[M p.N]` is taken from the old documents, which state that they read
   those pages as images; those pages were not opened.
2. The manual's Figure 3-5, Table 3-2 and the legend of Table 10.1 are cited in `cpu.md` without a page: the old
   files disagree on the page numbers and the pages were not opened.
3. No check line was run: `[C: check-machine x]` relies on the withdrawn core document, 6.3. `make ucode`'s three commands were run
   in this worktree; the counts in `cpu.md` chapter 4 are from those files.
4. The subset counts behind `[C: function tests]` (3 692 of 3 692; 82 word forms; 570 tests of the displacement
   modes; 32 division-by-0 tests) are from the withdrawn machine log, not recounted. That the 3 708 blocks of the line are
   these 3 692 and the 16 tests of the encodings 09 80 to 09 83 (15 equal, test 1821 not) is the withdrawn machine log's
   table for the session that added them ("3692 / 3692" to "3707 / 3708: + 16 tests"); the line was not run.
5. The older files were read by reading agents, not by this session.
6. `cpu.md` 3.1.5 restates the internal-ROM fetch rules as the withdrawn core document gives them; not compared with captures.
7. Question 2, the search: (a) only strings with source and destination in external RAM were taken (in
   internal RAM a read and a write cycle look alike at the pins); (b) for CMPM and for macro service the word
   in front is the row's statement, not seen at the pins; (c) the sets searched are those with a program list
   in `build/itest/bq`; the older bench records and the reset captures were not opened;
   (d) the rewriting of the seven words under B-to-B is on paper, not generated and not run against the
   captures; (e) the second search (RET behind an instruction with a tail) found its six cases only with the
   code in internal RAM; three of them are anchored on the fetch rules of `cpu.md` 3.1.5 and not on the pins
   alone; no program has the case for RETI or POP PSW, and none with the code in external memory; which
   instruction stands in front of a RET was taken from the test's code bytes, not from a disassembly; (f) the
   search scripts are not in the repository (this session changes two files only); the method is in the
   question.
8. Question 13: the conditions of the two PWM0 read-back sets are as the old documents describe them in a line
   each; the captures were not opened.
9. `cpu.md` chapter 5: the edges are those of `two-phase.md` 1.1 (one reset capture at two clock rates); the
   wait states' effect on the strobes and the A8 - 15 behaviour between cycles are from the manual and from
   the withdrawn machine log respectively.
10. Question 1, the hand check: the queue's state at each step is worked from the rules as `cpu.md` 3.1.5 words
    them; the three totals agree with the withdrawn core document, 8.6, which was not re-run. That a ROM byte is usable in its data
    state, that `^4` is met in the state the fourth byte arrives, and m = 0 for the test board's external cycles are
    readings, not checked against the machine's code or the captures' raw samples. The CALL's two pushes behind
    its branch are taken to cost both calls of a step the same (the chip's first store comes at the same state,
    69, entered at the first store and at the second); they are not worked through.
