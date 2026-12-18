<!-- Copyright (C) 2026 Sascha Ittner -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# The µPD78312 core against the manual and the chip: undefined, unmeasured and unbuilt behaviour

The rule: the core is a generic µPD78312; what a program run on the chip does or never does is no argument for what
the core does. This list has one row per place where the core, its tests or its documents took a decision that
neither the manual nor a record of the chip had settled (or left a function out), and settles each from NEC's
documents and the chip's own records.

**Evidence ranks:** a chip record outranks the manual; the manual outranks anything of ours. The Python machine, the
emulator's CPU and the programs run on the chip are not evidence. **[M p.N]** = NEC's user manual of the µPD78312A
(IEU-1265D), PDF page N; **[DS]** = NEC's µPD7831xA data sheet with the instruction encodings. Pages **opened as
images for this list**: 40, 236, 237, 238. Pages read in an OCR text of the scan: 64, 178, 186, 201,
233, 253, 527, 531, and the data sheet's SFR list. Every other page tag is carried from `cpu.md` / `open-questions.md`
and was not reopened here.

**Classes:**
- **A**: the manual and the records settle it and the core already does it: only the text is restated.
- **B**: they settle it and the core does something else or nothing: to build. *Small* = a unit-bench case and under
  ~50 lines of RTL; *large* = its own session.
- **C**: neither settles it: an open question, with the measurement that would settle it (the bench is closed: none is
  available now) and what the core does meanwhile, a choice, the simplest circuit consistent with the records.

**Found by** reading `cpu.md` 7 and 8, `open-questions.md` 3, the README's sections 2, 4.6, 6, 7, 12, and by a
search of `hdl/upd78312` (with the machine, `hdl/upd78312/machine`), `docs/upd78312`, `model/emu/cpu78k3*`, `fw/itest`
and `fw/periph` for decisions stated without a page of the manual or a record; the decisions are the rows below.

## 1. The table

| # | Place | Decided / left out | Vendor | Chip records | Class | Itest exceptions today |
|---|---|---|---|---|---|---|
| 1 | `cpu.md` 7 ("the encodings 09 80 to 09 83"); `open-questions.md` 9; `core_rows.txt` C1 (8 `dec` lines); README 4.6, 6, workaround 20; `gate2_cases.undefined`; `capreplay.py` SUBST | **09 80, 81, 84, 85, 90, 91, 94, 95** ran as a four-byte no-operation | Table 1-2 [M p.40]: MOVW rp1,!addr16 / !addr16,rp1 are the µPD78312A's, "No" on the µPD78312; the manual says nothing of what these encodings, or any undefined opcode, do on the µPD78312 | 16 function tests: A <- (addr) in all 8 loads, (addr) <- A in all 7 stores whose target the block shows (2.1); the A28 adsync records' 09 90 00 D1 make one read of D100H in the cycle times of `MOV A,!addr16` (workaround 20) | **B, small** (a `core_rows.txt` edit: the chip's classes exist in the core) | 15: 1800 - 1803, 1808, 1809, 1811, 1816 - 1819, 1824 - 1827 |
| 2 | the same places; `cpu.md` 8 item 22 | **09 82, 86, 92, 96** (the chip's row `DECC`) ran as the no-operation; **built** (decided: the chip's row, no special handling): C - 1, the read at the next instruction's address, the write of its byte to FFBBH | as row 1 | 8 function tests: C <- C - 1 in all 8; q22 11, 26: a read at the next instruction's address and 9 states later a write of that byte to xxBBH (A13, 12, 9, 8 = 1; the other high bits not probed); test 1821 leaves FFH at D104H, which no rule explains (2.1) | **B, small** for C - 1, the read and the write (built: no `core_rows.txt` entry, two address sources in the bus unit); **C** for what is not measured: the write's high address byte (FFH: an assumption) and test 1821 | 1: 1821 (`ram4:0b/ff`) |
| 3 | the same places | **09 83, 87, 93, 97** (the chip's row `NOP4`) run without its write: the one override of `core_rows.txt` C1 left (a value, not an address, is unknown: nothing can be written) | as row 1 | q22 12, 27: a cycle at FF00H + the fourth byte, no data on the pins (an SFR), the next fetch 3 states behind (a write); 8 function tests equal (their fourth byte D1H: TMMS1, not in the result block) | **C** (the byte written is not known) | 0 |
| 4 | `rtl/upd78312_sys.vhd` RFM; `cpu.md` 8 item 24 | RFM's **bits 5, 3, 2** read back as written | Figure 8-8 [M p.238]: drawn 0 | no record writes them as 1 (every RFM write in the records is 00H or 10H) | **B, small** | 0 |
| 5 | the same | RFM's **bit 6** read back as written | Figure 8-8 [M p.238]: drawn 0 | every read by an instruction 00H (q24 54, 55); macro-service word transfers into external memory 00H eight times (q31 40, 42; q35 13); into internal RAM 00H, 40H, 40H (q31 41) and 40H (q31 43) (2.2) | **B, small** for an instruction's read (0); **C** for the macro-service value (macro service is not built) | 0 |
| 6 | `cpu.md` 8 item 16 (refresh); README 6 | RFLV is written at once | RFLV's set "in synchronization with time base counter tap output" (Figure 8-7 NOTE [M p.236]); "When the standby mode is set, the RFLV bit is reset to 0 by hardware" [M p.237] | none (no record sets RFLV: q24 writes 00H, rfmcyc 10H) | **B** (the set waits for a tap, the standby clear) / **C** (which tap, which edge: Figure 8-7 draws "TBC Tap Output", rising); not built in this session: with /RFSH (review F12) and standby | 0 |
| 7 | `cpu.md` 3.4.5, 7; `open-questions.md` 6 | a read of FFFEH / FFFFH through the 01 prefix returns the PSW | the PSW "is read/written in 8-bit units" [M p.64] by its own encodings (MOV PSWL / PSWH [DS]); FFFEH / FFFFH are not in the data sheet's SFR list, so the 01-prefixed sfr forms on them are not instructions the manual defines | function test 44 and `fw/itest/README.md` 1 - 5: a byte read gives the next instruction byte; the high byte a latch whose rule is not found (71 of 194 bytes unexplained, `open-questions.md` 6) | **C** (the high byte); the low byte is a record (**B, large**: a path from the queue head into the read) | 1: 44 |
| 8 | `open-questions.md` 4; `cpu.md` 7 | POP PSW that sets IE clears the scan's phase as EI | "the IE flag is set to (1), the scan counter is cleared" [M p.186], no instruction named | q59: with no level in service exactly as EI; with level 7 in service the entry 4 states later, no rule found | **C**; meanwhile the manual's sentence (it fits the record without a level in service) | 0 |
| 9 | `open-questions.md` 5 | the acceptance rules of `cpu.md` 3.6 as stated also in three unexplained single captures | no timing for these cases | q30 152; the macro-service request raised 8 states after its own transfer's SFR read; two sources raised at once (1 of 4 captures in the fixed order) | **C** | 0 |
| 10 | `open-questions.md` 3.0 ("7: only a wrong encoding"), 7 | `MOV STBC / WDM,#byte` with a wrong check byte: no write | "can be written only by executing a special instruction" [M p.210, p.175] | never measured | **C**; meanwhile no write (the simplest circuit that uses the byte) | 0 |
| 11 | `open-questions.md` 3.0, 8; `cpu.md` 7 | the manual's fault 12.3 not built | "the SFR area (FF20H to FFFFH) is accessed instead of the saddr area ... not caused by a specific condition ... but only by a combination of instructions" [M p.527] | 4 of 8 stored PSW tests show it (those that wrote a PSWH with bit 0 set) | **C** (the trigger) | 0 |
| 12 | `cpu.md` 7 | the manual's fault 12.4 not built | "the CPU may overrun" behind POP PSW, depending "on the internal state of the instruction prefetch queue" [M p.531] | none | **C** | 0 |
| 13 | `open-questions.md` 10; `cpu.md` 6.9, 7; README 12 | INTE0, INTE1 get INTE2's measured remover; NMI a six-state chain | "wider than three system clocks" for INTE0 - 2 [M p.178] | INTE2: two samples a state apart (q54, refutes the manual's three); INTE0, INTE1 never driven | **C** (INTE0, INTE1); meanwhile the one measured circuit | 0 |
| 14 | `open-questions.md` 11 | /RESET clears every stage of the clock chain | silent | 24 warm resets allow three consecutive phases of six; "all cleared" is one of them | **C**; meanwhile all cleared (one defined start, inside the records) | 0 |
| 15 | `open-questions.md` 12; `cpu.md` 7; README 1.4, 2.12; `two-phase.md` 2 item 7 | the functions known from the manual only behind `MANUAL_ONLY`, off | the manual's wording per function | none | **C** (each function); the generic's default off is restated: off = only what a record has checked | 0 |
| 16 | the same (count unit mode 4 inside `MANUAL_ONLY`) | mode 4 (two-phase inputs) built from the manual | Table 1-2 [M p.40]: "No" on the µPD78312 | none; but Table 1-2's next line is refuted by row 17's record, so the table does not settle this die | **C** (the product: µPD78312 or µPD78312A behaviour) | 0 |
| 17 | `cpu.md` 6.3; README 14 | timer 0 started by INTE2's edge with TRG = 1 is built | Table 1-2 [M p.40]: "Count start by using interval timer external trigger": "No" on the µPD78312 | A16 / P14 (`docs/upd78312/check-lines.md` 82): TMC0 = 02H (TRG = 1, TS0 = 0), TM0 read FFF1H, FFDAH, FFBBH behind EXIF2: the measured plain µPD78312 starts the timer on the edge | **A** (the record outranks the table) | 0 |
| 18 | `open-questions.md` 13; `cpu.md` 7; README 6 | PWM read-back as written; PWM1's write 2 states as PWM0's; the unit not built | PWMn read / write [M, the PWM chapter, carried]; PWM1's write length not given | q24: PWM0 reads the register (40H, 48 samples) in the later set; PWM1 never measured | read-back **A**; PWM1's length **C**; the unit **B, large** (not built) | 0 |
| 19 | `cpu.md` 3.7, 7; README 6 | macro service not built: an ISM request is taken as a vectored interrupt | chapter 5 [M p.201 ff.] | q13b, q13c, q31, q35 (the transfers' rows exist in the micro-program) | **B, large** (a program that uses macro service enters a vector it did not set up) | 0 |
| 20 | README 6, `gate2_exclude.txt` | context switching (BRKCS, RETCS, the CSE entry), HALT / STOP, the scan counter, P4 / P5 / PM5 and MM's memory modes not built | the manual's chapters | HALT, BRKCS / RETCS and the scan's latencies have records; P4 / P5 / memory modes none | **B, large** each; restated as "not built yet" | 0 |
| 21 | `cpu.md` 7, `core_rows.txt` C2; `open-questions.md` 9 | an opcode the decode has no instruction for: a no-operation of its length | nothing | none | **C**; meanwhile NOP's length (choice) | 0 |
| 22 | `cpu.md` 3.2.2; `open-questions.md` 3 | every string has the way out behind a complete element | "When an interrupt request is accepted during execution of a string instruction, the number in ( ) ..." [M p.253 (iv)]: every string can be interrupted | MOVBK (two captures), CMPME left by a request (q59) | **A** (where against C's count: **C**) | 0 |
| 23 | `open-questions.md` 14 | latencies known to a range as named constants | none of the numbers | each range is what the captures allow | **C** each | 0 |
| 24 | `open-questions.md` 15 | the rows no capture pins: held against Table 10.1; 11 accepted against the manual | Table 10.1 | 62 capture overrides; the 11 accepted have no capture | **A** (the 62), **C** (the 11, `gates/counts_accepted.txt`) | 0 |
| 25 | `cpu.md` 7 | the A/D, PWM and macro service listed as not built | — | — | text: untrue since the A/D is built (README 17) | 0 |
| 26 | `tools/coverage.py`, README 2.1 / 2.3, workaround 14 | the classes one program uses (152 / 152) as part of the CPU gate's coverage | Table 10.1 / appendix A: the instruction list | — | **B, small** (a tool): the generic measure is the manual's instructions; a program's use is an optional input | 0 |
| 27 | test settings and record names (2.4) | — | — | — | text only | 0 |

**Counts:** A 3 (rows 17, 22, 24's 62 overrides); B small 5 (rows 1, 2's C - 1 and bus cycles, 4, 5's instruction
read, 26); B large 4 (rows 7's low byte, 18's unit, 19, 20); C 16 (rows 2's write address and test 1821, 3, 5's
macro-service value, 6's tap and edge, 7's high byte, 8 - 16, 18's PWM1 length, 21, 22's place, 23, 24's 11); text
only 2 (rows 25, 27). Rows that split are counted once per class (row 6's B part, the standby clear and the waiting
set, goes with /RFSH: counted under C until the edge is read).

**The itest exceptions** (`fw/itest/exceptions.txt`): 2, test 1821 for row 2 (only its FFH at D104H) and test 44 for
row 7 (24 before part 2: 15 for row 1, 8 for row 2, 1 for row 7).

## 2. The rows that need more than a line

### 2.1 Rows 1 - 3: the encodings 09 80 - 97

**The vendor.** Table 1-2 [M p.40, read as image]: "16-bit data transfer instructions between memory and register
pair · MOVW rpl, !addr16 instruction · MOVW !addr16, rpl instruction": µPD78312A "Yes", µPD78312 "No". The µPD78312
is "the same in function except for the differences listed in Table 1-2". The OCR of the whole manual and both data
sheets has no sentence on undefined or reserved opcodes ("undefined" appears only for register contents). So on the
plain µPD78312 the manual defines nothing for 09 80 - 97.

**The records, byte for byte** (the function tests 1800 - 1831 of the chip's function-test records, `batches.json`
against `res_dev.json`; every test is the four bytes, then the harness's marker; the block's other bytes equal the
start state except the harness's own stack bytes D12CH - D12FH and FE4FH = 55H; registers of bank 7, PSWL's RSS
selects A = R1 / R5 and C = R2 / R6; read with a script of the fixing session, `undef09.py`, not kept in the tree):

| Test | Bytes | b1 & 3 | (addr) before | A / C before | The chip's change |
|---|---|---|---|---|---|
| 1800 | 09 80 1A D1 | 0 | D11AH = 82H | A 95H | A = 82H |
| 1801 | 09 80 0C D1 | 0 | D10CH = BFH | A 94H | A = BFH |
| 1808 | 09 84 2E D1 | 0 | D12EH = 18H at the read (the harness's pushed PSWL) | A 1AH | A = 18H |
| 1809 | 09 84 22 D1 | 0 | D122H = 26H | A 2DH | A = 26H |
| 1816 | 09 90 30 D1 | 0 | D130H = B1H | A (R5, RSS = 1) FEH | R5 = B1H |
| 1817 | 09 90 00 D1 | 0 | D100H = BEH | A 62H | A = BEH |
| 1824 | 09 94 10 D1 | 0 | D110H = 91H | A ECH | A = 91H |
| 1825 | 09 94 1E D1 | 0 | D11EH = 30H | A 70H | A = 30H |
| 1802 | 09 81 28 D1 | 1 | D128H = 41H | A 01H | D128H = 01H |
| 1803 | 09 81 26 D1 | 1 | D126H = 61H | A (R5, RSS = 1) ECH | D126H = ECH |
| 1810 | 09 85 2E D1 | 1 | D12EH (harness stack) | A D8H | not visible (the harness's push overwrites D12EH) |
| 1811 | 09 85 12 D1 | 1 | D112H = F0H | A (R5, RSS = 1) 84H | D112H = 84H |
| 1818 | 09 91 08 D1 | 1 | D108H = 82H | A 51H | D108H = 51H |
| 1819 | 09 91 0E D1 | 1 | D10EH = B4H | A 3EH | D10EH = 3EH |
| 1826 | 09 95 3A D1 | 1 | D13AH = CCH | A (R5, RSS = 1) 49H | D13AH = 49H |
| 1827 | 09 95 12 D1 | 1 | D112H = D8H | A CEH | D112H = CEH |
| 1804, 1805, 1812, 1813, 1828 | 09 82 / 86 / 96 | 2 | — | C | C - 1 (27 -> 26, 93 -> 92, F4 -> F3, 80 -> 7F, 44 -> 43) |
| 1820, 1829 | 09 92 / 96 | 2 | — | C (R6, RSS = 1) | R6 - 1 (26 -> 25, FA -> F9) |
| 1821 | 09 92 26 D1 | 2 | — | C E2H | C = E1H, and D104H 0BH -> FFH |
| 1806, 1807, 1814, 1815, 1822, 1823, 1830, 1831 | 09 83 / 87 / 93 / 97 xx D1 | 3 | — | — | nothing in the block |

The bus records (`bq/q22`, tests 11, 26: `09 82 09 D1` from internal RAM): per instruction an external read
(`F`) at the next instruction's address (the byte EBH, 33H, 3AH) and 9 states later a write `W A0-7 = BB` of that
same byte with A13, A12, A9, A8 = 1111 (the probes saw no other high bits). Tests 12, 27 (`09 83 09 D1`): a cycle
at FFD1H with no data on the pins, the next fetch 3 states behind it. `cpu.md` 8 item 32 (W16: 09 90 "stored
nothing") agrees with row 1: 09 90 is a load.

**What the core would have to do to pass the 23 tests without an exception:**
- *15 (load / store, bits 1 - 0 = 0 / 1):* decode 09 80, 84, 90, 94 to the class of `MOV A,!addr16` and 09 81, 85,
  91, 95 to `MOV !addr16,A`. The chip's rows are these classes (`ucode_rom.txt`; they already run 09 F0 / 09 F1), so
  this is the removal of eight `dec` lines of `core_rows.txt` C1: no RTL, no new row. It also ends workaround 20
  (the adsync replay can run the record's own 09 90 00 D1). **Class B, small: built in part 2.**
- *8 (bits 1 - 0 = 2):* C - 1. Seven need nothing more; test 1821 also needs FFH at D104H, which neither the
  chip's row nor any rule gives, so one exception (`ram4:0b/ff`) stays. Two ways were open, both small in size:
  (a) the chip's row `DECC` with its read at the next instruction's address (`NEXTX`) and its write to FFBBH (the high
  byte FFH is consistent with the four probed bits and puts the write in the external access area FFB0H - FFBFH,
  which is shown at the pins [M p.201]; the other four bits are a guess); (b) a row of the core's own: C - 1 and no bus
  cycle (consistent with every result block, not with q22's pins). **Built: (a)** (the chip's
  designers added no special handling for these encodings; the core models the plain µPD78312 and has none either).
  The stored row reproduces q22 11 and 26 in every cycle, address byte and data byte (`m2.py bus q22:11,26`: 605 /
  605 and 608 / 608 cycles). The core: the four `dec` lines of `core_rows.txt` C1 removed; in the bus unit `NEXTX`
  is SPC (the row waits for its four bytes, so the prefetch pointer stands at the next instruction) and `BBX` FFBBH,
  both external cycles whatever the address. **Not measured, marked so:** the write's high address byte (FFH
  assumed), and test 1821's FFH at D104H, explained by nothing. From internal RAM the core's write comes 15 states
  behind the read, the chip's 9: the core fetches internal-RAM code ahead (README 6), and its fetches go between.
- *0 (bits 1 - 0 = 3):* nothing in any result block. The chip writes an unknown byte to FF00H + the fourth byte:
  **class C**. The core's no-operation of the same length is the choice that writes nothing unknown.

### 2.2 Row 5: RFM bit 6

**The vendor.** Figure 8-8 [M p.238, read as image]: RFM = RFLV, 0, 0, RFEN, 0, 0, RFT1, RFT0; after /RESET 10H.
Figure 8-7 [M p.236, image]: the RFLV bit set by software reaches 1 only at the "TBC Tap Output"'s edge (the NOTE);
[M p.237]: "When the standby mode is set, the RFLV bit is reset to 0 by hardware." No other bit is said to change by
itself.

**Every record that reads FF41H** (searched: every `bq/*_trace.json` program for `0ff41h`, `rfm`, a macro-service
SFR pointer of 40H / 41H with a 16-bit transfer, and `MOV A,MM`-like reads; the function tests never touch RFM; the
monitor and the harness only write it 00H):

| Record | How FF41H is read | Read instants (the SFR cycle at the pins, states from the marker) | Bit 6 |
|---|---|---|---|
| q24 54, 55 | `MOV A,RFM ; MOV RFM,A` x 3 from internal RAM, A dumped | the third read 317 / 334 | 0 (A = 00H at the end) |
| q31 40 | macro service, 16-bit, FF40H word -> D108H external, MSP incremented, TM0 md = 8, MSC = 3 | 140, 199, 238 | 0, 0, 0 (the writes at the pins: 07 00 x 3) |
| q31 42 | the same, MSP kept | 140, 198, 240 | 0, 0, 0 |
| q35 13 | 16-bit MM -> external memory, MSC = 2 | 230, 356 | 0, 0 |
| q31 41 | as 40, memory FE30H (internal) | 140, 195, 250 | 0, 1, 1 (FE30H - FE35H dumped: 07 00 07 40 07 40) |
| q31 43 | as 42, memory FE30H | 140, 194, 248 | the last: 1 (07 40) |

RFM was 00H in every one (the monitor writes it at boot; q24 writes back what it read). **No record anchors the time
base** in these runs (RFM = 00H, so no refresh cycle; TM0 on fCLK / 6; no TBF, no capture of FRC), and the machine's
batch runs have no time base either (`m2.py`: `rf = None`, "refresh: None = not in the run"). So each record's phase
of TBC is unknown, and each record was tested alone with every phase (a script of the fixing session, `rfm_cand.py`, not kept in the tree;
read instants rounded, then with one state of slack either way):

| Candidate (the simplest circuits: a live flag of the refresh logic) | Exact instants | ± 1 state |
|---|---|---|
| the selected tap's level (RFT = 00: TBC3, either polarity) | refuted (q31 42) | refuted (q31 42) |
| the refresh request as a pulse at the selected tap's fall, 1 or 2 states wide | refuted (q31 41) | refuted (q31 41) |
| the request held w states from the tap's fall, w = 1 ... 15 | refuted for every w | survives only for w = 6, 7 |
| the request latched until a refresh cycle (none runs with RFEN = 0) | stuck at 1: refuted by q31 40, 42, q35 13, q24 | — |
| the request gated by RFEN (the machine's rule, `clocks.py`) | always 0: refuted by q31 41, 43 | — |
| a pending RFLV set (Figure 8-7) | no set was written: always 0, refuted by q31 41 | — |
| an unselected tap's level (TBC4, 5, 7 and slower) | not refuted (any record alone fits some phase) | not refuted |

**Conclusion.** No circuit of the refresh logic that has a reason to drive bit 6 survives the records at their
instants; an unselected tap is not refuted only because each record's phase is free, and nothing connects such a tap
to RFM. The one regular pattern in the records is the transfer's destination: every read by an instruction and
every macro-service transfer into external memory gave 0 (10 values in 5 records); the 1s came only in 16-bit
macro-service transfers into internal RAM, never in the first transfer of a run. That points at the transfer's
internal word write, not at RFM, but no record separates the two. **Sureness:** that an instruction reads bit 6 as
0 is as sure as two records and the manual make it (B, small: built in part 2, with bits 5, 3, 2); what the
macro-service transfer stores as the high byte is open (C). The measurement that would settle it: the same 16-bit
transfer into internal RAM with another SFR pointer (e.g. FF0AH, CR01), and RFM read by `MOV A,RFM` inside a
macro-service run at known time-base phase (a TBF interrupt as the anchor). Macro service is not built in the core
(row 19), so the core cannot show the case.

### 2.3 Row 17: Table 1-2 is refuted once

Table 1-2's second line says the plain µPD78312 cannot start the interval timer on the external trigger. The
measured chip (a plain µPD78312: 09 80 - 97 are not MOVW, row 1) does: A16 / P14 armed TMC0 = 02H (TRG = 1, TS0 = 0),
and TM0 read FFF1H at EXIF2's detection and counted on (FFDAH, FFBBH) in all six calls (`check-lines.md` 82). The
core builds it on that record. The same table's first line (count unit mode 4: "No") is therefore not taken as
settled either: row 16 is C. Which product the core is (the µPD78312 with the trigger as measured, mode 4 as the
manual draws it behind `MANUAL_ONLY`) is left open: neither record nor manual decides it.

### 2.4 Rows 25 and 27: text only

- Records named by the code that ran (not arguments): `cpu.md` 3.1.5 "a call through the mask ROM" (q59b ran
  routines of the mask ROM's user program), the wait input's budget in `buscyc.py` / README 4.4 - 4.5, the test
  board's memory map in `tb_mcu` and its 31 250 baud in `mcu_prog.asm` / `tb_serial.vhd` (test settings:
  `test-board.md`). They name the set-up the chip was measured in, are no argument, and are not part of this list.

## 3. What part 2 does with these rows

Built (class B, small): row 1 (the load / store encodings run the chip's classes: 15 exceptions and workaround 20
end), rows 4 and 5 (RFM reads bits 6, 5, 3, 2 as 0), row 26 (a program's column in the coverage is an optional input).
Restated in place (the decision on its page and record): rows 7 - 15, 18 - 25, 27 in
`cpu.md`, `open-questions.md` 3, the README. Not built: rows 2, 3, 6, 7, 16, 18 - 20 (C or large); each keeps its
line in `cpu.md` 8 or README 6.

The checks: gate 2 holds the RFM read-back (`mov rfm,#6fh` reads 03H, `mov rfm,#00h` 00H) and the load /
store expectations for 09 80, 81, 84, 85, 90, 91, 94, 95 (A <- (addr16) = 6DH; (addr16) <- A = 3EH). The core without
these builds fails it: `gate2: FAIL`, 2 594 / 2 603 (the RFM case got 6FH; eight UNDEF checks kept the no-operation);
with them: `gate2: PASS`, 2 603 / 2 603, state counts 543 / 543. The A28 adsync records replay their own bytes 09 90 00 D1
(`capreplay.py run adsync`: 16 / 16). The emulator (`model/emu/cpu78k3.cpp`) already runs the load / store forms;
the machine (`machine/`) runs the chip's rows; neither needed a change.

Row 2: gate 2's UNDEF expects for 09 82, 86, 92, 96 C - 1 (4EH) and, between the marker
writes, besides the fetches two cycles at the next instruction's address (the first an external read), one write,
the byte read to FFBBH; once more from internal RAM at FEA0H, where the read must give the external memory's A7H, not
the code's 09H. Before the change (the override in): `gate2: FAIL`, 2 597 / 2 607 (5 C checks got 4FH, 5 windows
without the read and the write); with the change: `gate2: PASS`, 2 607 / 2 607, 543 / 543; the plant "the read not
forced external" fails the internal-RAM window alone (2 606 / 2 607). The emulator's CPU does C - 1 without the two
bus cycles and is not gate 2's reference (gate 2 computes its expectations from the records); it and the machine were
not changed.
