<!-- Copyright (C) 2026 Sascha Ittner -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# The µPD78312 core as a two-phase machine: the schedule on paper

The plan on paper from which the VHDL core (`hdl/upd78312`) was built. It counts with the edges S and H of
`docs/upd78312/cpu.md` 2.2 and follows the decisions of its chapter 7; where this document and `cpu.md` differ,
`cpu.md` holds. It was corrected where the core built from it showed it wrong or incomplete (2.1, 2.3 – 2.5, 5.1,
5.5, 5.6, 6.1 – 6.4, 7.1, 7.3, 8.2, 8.7, 8.8, 10.3, 11, 12 and the answer in 1).

**The answer.** Every register of the core can load on one of two edges per state. The core then runs from the
chip's own 12 MHz clock (one clock edge per phase at fCLK = fXX / 2) and from a faster system clock (98.304 MHz in
the worked example of 1.2) with two enables per state and one timing constraint. Three things are not 1 : 1 with the chip and are named in section 8:
the clock generator works in crystal periods (as the chip's must), a cycle's address reaches the core's port one
state later than the chip's pins, and the cycle-start marker (the core's address strobe `bus_as`) rises half a state
later than the chip's ALE (it falls where ALE falls). One thing the chip does not have at all: a wait input
`bus_wait` that adds wait states to an external cycle (the core only; tied low the core is the chip;
6.2). No part needs a third edge.

Sources and how they are cited:
- `[cpu x]`: `docs/upd78312/cpu.md`, section x; the rows: `docs/upd78312/ucode-rows.md` (the Python machine was not
  opened).
- `[M: PDF n]`: NEC user manual IEU-1265D (the µPD78312A user's manual, a scanned PDF). PDF 495 (page 11-27) and
  496 (11-28) were read as images; PDF 489 – 490 (the AC table's numbers) from the OCR text beside the PDF.
- `[DS: 1]`: the data sheet's first page (OCR text): "The internal processor clock is two-phase, and thus machine
  states are executed at a rate of 6 MHz. The shortest instructions require three states, making the minimum time
  500 ns. The CPU contains a three-byte instruction prefetch queue".
- `[CAP]`: the stored capture `warm/reset_0` of the monitor's warm reset (the monitor's reset capture, 20 ns per sample, 11 907
  cycles), read with `hdl/upd78312/tools/capread.py`; cycle numbers are `capcmp.py`'s (ALE pulses of 100 ns or more,
  counted from /RESET's rise).
- `[U]`: the micro-program as data, `build/hdl/ucode_rom.txt` (`make ucode`; 1 425 words, 60 branch words, 187
  rows), counted with two read-only scripts through `gen_core.load()` of `hdl-cpu-3`. The counts are quoted where
  used.
- `[H]`: what exists on `hdl-cpu-3`: `hdl/upd78312/rtl/upd78312_*.vhd`, `tools/gen_core.py`, `README.md`,
  `syn/core/util_hier.rpt`.
- **[O]**: no source decides; decided by the simplest circuit, with the reason.

Words used throughout, as `cpu.md` 2.2 has them: a **state** is one fCLK period from the edge at which a cycle's
address changes to the next such edge. **S** is that edge, a state's start; **H** is the edge in its middle.
**Phase 1** is S to H, **phase 2** H to S. A **φ1 register** loads at H (the end of phase 1), a **φ2 register** at S
(the end of phase 2). T1 … T4 are the states of an external cycle, T1 the state of the word that starts it.

---

## 1. The two phases

### 1.1 What the manual and the captures say

The manual's bus timing is written in halves of T = 1 / fCLK [M: PDF 495, "tCYK Dependent Bus Timing Definition"]:

| Symbol | Expression | Meaning [M: PDF 489 – 490, 496] |
|---|---|---|
| tSAL | 1.5 T − 100 min | address setup to ALE↓ |
| tWLH | T − 40 min | ALE high-level width |
| tDLR, tDLW | 0.5 T − 20 min | /RD↓, /WR↓ delay from ALE↓ |
| tWRL, tWWL | (1.5 + n) T − 50 min | /RD, /WR low-level width (n = wait states) |
| tDLID | (2 + n) T − 100 max | data input from ALE↓ |
| tDRA | 0.5 T − 30 min | address active from /RD↑ |
| tDRL, tDWL | T − 50 min | ALE↑ delay from /RD↑, /WR↑ |
| tDLOD | 0.5 T + 110 max | data output from ALE↓ (write) |

The waveform [M: PDF 496, "Read operation" / "Write operation"] draws the address changing at a CLK edge, ALE rising
half a period later and falling one period after that, /RD falling half a period after ALE and rising one and a half
periods later, the next ALE one period after /RD's rise.

The capture resolves the same edges. In its first part the chip runs at fXX / 8 (a state is 666.7 ns, the pads'
delays are small against it); later at fXX / 2 (166.7 ns). Times from the S at the start of T1 (`cpu.md` 5.1; the
capture's own reference, ALE's fall, lies at + 1.5):

| Pin event | fXX / 8, in states (cycles 4 – 24; doubled: 3, 7, 12, 17, 21) | fXX / 2, mean in ns | Edge |
|---|---|---|---|
| address valid | + 0.03 … + 0.09 | + 24 (7 444 read cycles) | S, the start of T1 |
| ALE rises | + 0.45 … + 0.48 | + 62.5 | H of T1 |
| ALE falls | + 1.5 | + 250 | H of T2 |
| /RD falls | + 2.01 … + 2.04 | + 343.6 | S, the start of T3 |
| /RD rises (the data are taken) | + 3.45 … + 3.48 | + 564 | H of T4 |
| /WR falls, rises | — | + 343, + 563 (150 write cycles) | S of T3, H of T4 |
| write data on AD0 – 7 | — | + 359 … + 671 | S of T3 … S at the end of T4 |
| doubled first state: address, ALE rises | − 0.93 … − 0.96, − 0.51 … − 0.54 | − 133, − 104 (2 471 cycles) | one state earlier each |

**Every pin edge is on a half-state edge.** The "/RD falls about 100 ns after ALE" of the hdl-cpu-3 README is the
half state from ALE's fall (H) to the next S (83 ns) plus the pad. The captures show no edge between the two phase
edges. The manual's CLK period starts at S [cpu 2.2].

**The address is on the pins from the S at the start of T1 for every kind of cycle** [cpu 2.2],
also for the cycles whose rows form the address in the T1 word itself: in the chip that is the T1 word's own
phase-1 transfer, out from the start of the phase through a transparent latch. The two pushes of the monitor's
`CALL !lcdcold` (row `SP>AD Wa(AD,H) sp- · — · SP>AD Wa(AD,L)`, address bytes FEH and FDH, near cycle 998) show
their address at the S, as the fetches do. Section 8.2 says what the core does with it.

### 1.2 The core's clock interface

`clk`, `xtal_ce` in; nothing else. `xtal_ce` marks one crystal period (fXX). The core makes its two enables itself,
because the divider fXX / 2 or fXX / 8 is the chip's own (STBC's CK1, [cpu 2.1]) and standby stops them [cpu 3.9]:

- `ph1_ce`: the clock edge that ends phase 1 (H). `ph2_ce`: the edge that ends phase 2 (S). Two decoded enables,
  not an enable and a phase bit: each register uses one of them as its clock enable and nothing else has to be
  decoded at the register. (Decided: two control sets in the FPGA instead of a LUT in front of every enable.)
- A second pair for the peripheral side, which runs on in HALT; the CPU pair stands ([cpu 3.9]: the state in which
  "the CPU clock stands (sequencer, datapath and bus unit)").

Driven from 12 MHz: `clk` is the crystal clock, `xtal_ce` = '1'. At fCLK = fXX / 2 the enables alternate clock by
clock; at fXX / 8 each comes every eighth clock. The constraint is the plain 83.3 ns clock.

Driven from 98.304 MHz: `xtal_ce` comes 375 times in 3 072 clocks (a phase accumulator that adds 125 modulo 1024 per clock: 3 072 × 125 = 375 × 1024), 8 or 9 clocks apart.
Both enables are made from `xtal_ce`, so two enable edges of any kind are at least 8 clocks apart. **One constraint:
a multi-cycle path of 8 (setup) and 7 (hold) from every register under a phase enable to every register under a
phase enable.** It holds by construction because no such register loads between two enable edges. Not covered, and
single-cycle: the few registers of the clock generator (section 7.3) and inputs that another block launches (the
rule for those is in section 10.3).

---

## 2. The register table

Each row: the register, its bits, **its edge** (H or S, with the `cpu.md` section that fixes it), what it loads
from, which registers its input depends on, and what becomes of today's register(s) [H]. "ring" is the ring's value
of the state (section 4.1: it holds through the whole state). **The words' registers** (sequencer, datapath, queue,
SPC, controller) keep their place in the word's state: φ1 = H, φ2 = S [cpu 2.3]. **The registers that make a pin
edge** keep that edge [cpu 2.3, 5.1, 7]: the address and the marker's rise at S, the marker's fall at H, the
strobes' fall at S and their rise at H, the pin latch at H.

### 2.1 Sequencer, decode, operand former

| Register | Bits | Edge | Loads from | Input depends on | hdl-cpu-3 |
|---|---|---|---|---|---|
| UW, the micro-word (micro-ROM B's output register) | 70 | S [cpu 3.2] | ROM B at the successor's word number when the word ran; "no word" (all zero) at a row's start and when no row runs; a reset word | AQ (H), the branch table, the conditions' next values (H TA / TB through the pass, S), the start decision | `romb_q` and `uw_r` (a second 70-bit copy, loaded at `state_ce`): merged, the copy removed |
| UPC, the micro-program counter | 11 | S [cpu 3.2] | UA, or the branch table's target | AQ, the condition | `upc` kept; `na`, `na2`, `na3`, `endrow`, `end2`, `end3`, `rend` removed |
| UA, the address read in ROM A | 11 | H [cpu 2.3: the word's own state] | UPC + 1, or the class table's base + 1 in a row's first word | S | new (`na`'s job) |
| AQ, micro-ROM A's output register | 9 | H [the same] | ROM A at UA's input | S | `roma_q`, read three times a state: one read |
| DQ, the decode ROM's output register (the class of the next opcode), with "valid" | 9 + 1 | H [cpu 2.3: the pin latch open in phase 1] | the decode ROM at the queue's head as it will stand in the next state | queue (S), the pins through the open pin latch, this state's take (run) | `d1`, `d2a`, `d2b`, `cls_d`, `ndec_d` (ph 9 – 11): merged |
| class table output: base 11, tail 3, bytes 3, first-word kind 3, prefix 1, the bytes the decode takes 2 | 23 | S [cpu 3.2] | the class ROM at the class, at a row's start | DQ (H), or the entry class of the controller's request (S) | `clsrow` 28, `rend`, `nbr`, `tidx`, `clsr`: the ROM's output register; the row's end is no longer a field (section 5.1) |
| FRM, the former's control word | 71 | S [cpu 3.2] | the class ROM, at a row's start | as above | `frm_r` kept |
| `inrow`, `first` | 1, 1 | S [cpu 3.2] | start / end of a row; the first word ran | AQ, DQ, request | kept |
| IL, the instruction latch b0 – b3 | 32 | S [cpu 3.2] | the queue's bytes; a byte that arrives at this S directly: the ROM's byte at the S it enters the queue, an external fetch's byte from the pin latch at the S that ends the fetch's last state (the decode's view of the queue, read at H, cannot hold them: RA loads at that H) | queue, pin latch, the ROM's output, `rm` | kept |
| `rm`, `tk` (bytes removed, bytes counted into PC) | 3, 3 | S [cpu 3.2, 3.4.7] | the word's k | UW, `first` | kept |
| `pre` (behind the 01 prefix) | 1 | S [cpu 3.2] | the class's prefix bit at a row's end | class table | kept |
| the tail and the old R0 descriptor | 7, 8 | S [cpu 3.2] | the ending row's tail entry, the former's R0 | class table, IL | `tail_r`, `tr0_r` kept |
| `run` | — | none | **not a register**: in phase 1, from UW (or the first-word kind), the queue count, the bus status and the grant (section 5.3) | S only | `run_r` removed; `start`, `ent_cls`, `rsq_r` removed |

The operand former has no register: a function of IL, FRM and `pre` [H: `upd78312_form`], unchanged.

The bytes the decode takes (0 for an entry class, 1, or 2 for a page opcode) are class data: the first word counts
them into PC (the manual's PC of a page opcode). They need no register; the generator stops on a class that is
decoded from one byte and from two.

### 2.2 Datapath and register file

| Register | Bits | Edge | Loads from | Input depends on | hdl-cpu-3 |
|---|---|---|---|---|---|
| TA, TB | 16, 16 | H [cpu 2.3, forced] | the ring (TB: 0 with `clr`) | S registers, the file | kept (ph 3). TB's second load at ph 7 (the MD step's result) removed: section 4.4 |
| DO | 16 | H [cpu 2.3] | the ring: word, high byte, low byte | as TA | kept (ph 3) |
| AS | 8 | H [cpu 2.3] | the ring's high byte | as TA | kept |
| D | 16 | H [cpu 2.2, 2.3] | the read data in a read cycle's data state | the pins through the open pin latch, the file at CA (S), SFR registers, SP / PSW, the ROM's output at RA (H) | `d_r` (ph 1) moved; in the data state the ring takes the read data directly (section 4.2) |
| the file, 256 × 8 | LUT RAM | H (write) [cpu 2.3] | the ring (a transfer, the tail) or DO (the bus unit's store) | as TA; the address from S registers or CA | kept (ph 3); reads at ph 1 and ph 2 become one read through the state |
| RV, the ring's register | 16 | — | — | — | **removed** (ph 2); the per-edge strobes `e1`, `e2`, `e3`, `e7` and the per-edge next-value selects (`tb_d`, `ad_d`, `q_d`, `sp_d`, the PSW's two halves) go with it |
| L | 16 | S [cpu 2.3, forced] | the ALU | TA, TB (H), Q, PSW | kept (ph 7) |
| PSW | 10 used | S [cpu 2.3, 7] | the pass's flags, the Boolean processor, the ring (PSW, PSWL, PSWH, BANK, BANKL), a write cycle's store to FFFEH / FFFFH, /RESET | TA, TB, BP, ring, DO | ph 3 and ph 7: one edge |
| ZL, CO, T | 1 each | S [cpu 2.3, forced] | the pass was zero; the shift's bit; the tested bit | TA, TB, BP, ring | kept |
| BP | 8 | S [cpu 2.3, 7] | the Boolean processor's output on the ring (the word names BP as a sink) or on BP | ring, BP, PSW.CY | ph 3 and ph 7: one edge |
| Q | 16 | S [cpu 3.4, 7] | the ring, or the MD step's shift | ring, Q, the pass | ph 3 and ph 7: one edge |
| AD | 16 | S [cpu 7] | the ring, or the ALU's output (`ad`) | ring, TA, TB | ph 3 and ph 7: one edge |
| PC | 16 | S [cpu 3.4, 7] | the ring (PC, PCL, PCH), else PC + bytes taken | ring, `tk`, UW | ph 3 → S |
| SP | 16 | S [cpu 3.4.6, 7] | SP ± 1 (`sp`), a write cycle's store to FFFCH / FFFDH | SP, DO | ph 3 and ph 7: one edge |
| N, RBL | 3, 3 | S [cpu 3.2, 3.4] | preset / count; PSW's bank in a first word, the ring (BANKL) | UW, PSW, ring | kept |

### 2.3 Bus unit and prefetch queue

| Register | Bits | Edge | Loads from | Input depends on | hdl-cpu-3 |
|---|---|---|---|---|---|
| CA, the address of the cycle in hand (the core's address port) | 16 | S at the end of T1 [cpu 7] | the address multiplexer (the path P) at the end of a cycle's first state, or of J's state when the target is in the internal ROM (a doubled first state is not shown early [cpu 7]) | the ring or AD, AS, VEC, the formed operands (IL), SPC, BT; the grant | `dc_a`, `fc_a`, `busa_r`, `lga_s`, `ma_a`, `mda`: one register |
| the cycle's kind: write, word, class 3, unit 2, length 4, byte select 2, fetch 1, the special write's check 1 (`k_ok`) | 14 | S [cpu 7] | with CA; `k_ok` from the operand former's comparison (MOV STBC / WDM,#byte: the third byte the complement of the fourth), 0 for a fetch | CA's input, UW, MM's waits, IL | `dc_wr`, `dc_wide`, `dc_c`, `dc_u`, `dc_len`, `fc_ext`, `fc_len`, `we_r`: one set; `k_ok` new: the SFR write enable for FF44H / FF42H needs it (`hdl/upd78312/README.md` 1.8) |
| `ah` (the marker's first rank) | 1 | S [cpu 7] | the grant; cleared at the S that ends the cycle | S | `dc_new`, `fc_new`, `ale_r`, `ale_s`, `dbl_r` |
| `cact` (the marker has fallen) | 1 | H of T2 [cpu 5.1, 7] | `ah` (half a state later) | S | `dc_act`, `fc_act` |
| `cs` (the cycle's state number; 0 = no cycle in hand, 1 in T2: "a cycle started" is `cs` = 1) | 4 | S [cpu 2.3] | the grant; the count (held at the S that ends the state in front of an external cycle's last while `bus_wait` is high: that state runs again, 6.2); the cycle's end (length, or the unit's clock edge) | kind, chain, `bus_wait` (an input, single-cycle: it may change at any clock) | `dc_s`, `fc_s`: one counter (one cycle at a time) |
| `w2` (the high byte's cycle of a 16-bit external access is due), `k_hi` (it is in hand; the high byte's cycle runs at CA with A0 = 1) | 1, 1 | S [cpu 3.1.1] | `w2`: set at the low byte's last state, cleared when the second cycle starts (behind a refresh that is due); `k_hi`: with that start | `cs`, kind, refresh | new |
| PLW (`plw`), a 16-bit external read's low byte | 8 | H of the first cycle's last state | `bus_din` | `sw`, kind | new: the data state takes `bus_din` & PLW |
| `sw` (the strobe window), `sh` (its second rank) | 1, 1 | `sw` H, `sh` S [cpu 5.1] | `sw`: set at H of T2, cleared at H of the last state; `sh` ← `sw` | `cs`, kind | `rd_r`, `wr_r` (ph 4); new |
| PL, the pin latch | 8 | H of the last state [cpu 2.3, forced] | `bus_din` | `sw`, kind | `fbyte` and `ext_d`: one latch [cpu 3.1.3: "a latch at the pins and two queue latches"] |
| the queue q0 – q2, its count, "latches busy at the end of the state" | 24, 2, 3 | S [cpu 2.3] | the bytes shifted by the take; PL, the ROM's byte or the internal RAM's byte behind them; a flush | UW, run, PL, the file at CA | kept; `qvn`, `qb0n` – `qb2n`, `qxn`, `ibyte`, `mb_a`, `mb_d`, `md_ok` removed |
| SPC | 16 | S [cpu 3.1] | BT at a branch word (`J`, `j`), the table address at a `jt` word; + 1 at the S that ends a fetch's state | BT, the operand former's table address, CCW.TPF, grant | kept (ph 1, ph 6, `state_ce`: one edge) |
| BT, the branch target | 16 | S [cpu 7] | the ring (sink SPC), the ALU's output (`spc`) | ring, TA, TB, IL | kept (ph 3, ph 7: one edge) |
| `nofetch`, `own` | 1, 1 | S [cpu 3.1] | `stop` / the branch word; who had the bus | UW, run, grant | kept |
| `jf`, `xf` | 1, 1 | S [cpu 3.1.4] | `jf`: `Jf`'s fetch is due (it is unconditional); `xf`: no fetch in the state behind a branch word or a doubled first state | UW, run, grant | `jhold`, `dbl_r` and the look-ahead's terms on "the word in the state before" |
| refresh: request, cycle, its state | 1, 1, 2 | S [cpu 2.3, 3.1] | the time base's tap; the grant | TBC, RFM | kept |
| MM's waits and mode as they act | 2, 3 | S [cpu 3.1] | MM at a cycle's end | MM | kept |
| RA, the internal ROM's address register | 12 + 1 | H [cpu 3.1.5] | the path P in a state in which SPC (a fetch) or a ROM data read drives it | SPC, the address multiplexer, "P owned" | `ma_new`, `ma_v`, `md_v` and the mask ROM's run logic removed; the ROM's output register is the block RAM's own |
| removed outright | | | | | `ncont_r`, `ndl_r`, `nb_r`, `nh_r`, `fsn`, `fsb`, `rfstart`, `dc_wd` (DO serves: it is not changed while a write runs) |

A `jt` word's fetch address (CALLT's table word, the TPF entry) is not a register: the bus unit forms it in the
word's state from the operand former's table address (`mpp`, CALLT's 0040H + 2n) with bit 15 = `mpp`(15) or CCW.TPF
(`rtl/upd78312_biu.vhd`, signal `tgt`), puts it on the path P like a branch target and SPC takes it (+ 1 with the
fetch that starts); BT is not loaded by it.

### 2.4 Interrupt controller

| Register | Bits | Edge | Loads from | Input depends on | hdl-cpu-3 |
|---|---|---|---|---|---|
| the 15 control registers (flag, mask, ISM, CSE, level) | 105 | S [cpu 2.3, 3.6] | in this priority at one edge: the acknowledge / a transfer's end, an SFR write in its data state, the source's set | UW, run, DO, CA, the sources | loads at ph 4 (set), ph 5 (write), `state_ce` (acknowledge): one edge, the same order as a multiplexer |
| ISPR, CCW | 8, 2 | S [cpu 3.6] | acknowledge, return, SFR write | UW, run, DO | kept |
| the scan counter, its two-state phase bit, "stopped on" | 3, 1, 5 | S [cpu 3.6] | one count per two states; clears; a match | flags, levels, ISPR, IE | not built on hdl-cpu-3 ("Cuts") |
| NMI and watchdog in service (`nmi_is`, `wdt_is`) | 1, 1 | S [cpu 3.6] | the source's acknowledge sets it; a RETI (EOS = 0) while it is set clears it and leaves ISPR alone | UW, run, the taken request | new. While `nmi_is` is set, NMI is not offered (a second edge waits in `nmi_p`); while either is set, no maskable request is offered [cpu 3.6.1] |
| the request to the sequencer: valid (`req_r`), NMI (`inmi`), level (`lvl_r`), source (`sel_r`) | 1, 1, 3, 4 | S [cpu 3.6] | the selection | control registers, ISPR, IE, NMI, `nmi_is` | `req_r`, `lvl_r`, `sel_r`, `inmi` (ph 8); `vec_r` removed (the vector is a constant per source); the kind (macro service, context switching) is not built. The offer reaches the sequencer as `req_r` and (NMI or IE's next value): no maskable request is taken behind a row that ends with IE = 0 [cpu 3.2.1] |
| the taken request's source and level (`asrc`, `alvl`) | 4, 3 | S [cpu 3.6.4] | the offered request, at the take (a row's start on it) | the offer | new: the acknowledge clears that source's flag and sets that level's ISPR bit, the vector read is that source's (the vector is a constant per source). Without them a request masked or cleared, or a higher one selected, between the take and the vector read gives an entry without its acknowledge or with another's vector |
| NMI: the pin's samples, the chain to the request, the pending edge (`nmi_s`, `nmi_c`, `nmi_p`) | 2, 3, 1 | S [cpu 3.6, 7] | the pin at S, then one stage per state | pin | `nmi_s` (every clock), `nmi_p` |
| removed | | | | | `fpend` (the sources' sets are S events) |

### 2.5 System control

| Register | Bits | Edge | Loads from | Input depends on | hdl-cpu-3 |
|---|---|---|---|---|---|
| the prescaler (crystal periods in the phase), the phase bit | 2, 1 | **crystal period** (`xtal_ce`) [cpu 2.3, forced] | count; the phase's end; CK1 and the CK1 switch as they will be after the coming S (7.3) | themselves, STBC's next value | `xc`, `cnt`, `ph_r` (the 16-step phase counter), `sw`: replaced |
| `ph1_ce`, `ph2_ce` (CPU pair, peripheral pair) | 4 | every clock | the prescaler's end of phase | prescaler, standby | `ce` |
| STBC | 8 | S [cpu 2.1, 2.3] | an SFR write, at the S that ends its data state (the cycle's second state) | DO, CA | `stbc_r` (ph 5) |
| MM, RFM | 8, 8 | S [cpu 3.1] | an SFR write in its data state | DO, CA | kept |
| the HLT flip-flop, "the clock stands" | 1, 1 | S (peripheral pair) [cpu 3.9] | the STBC write; a release | STBC, the controller | not built |
| TBC, the time base | 20 | S (peripheral pair) [cpu 2.4] | + 1 | itself | kept |
| the clock chain (÷ 3, ÷ 6, ÷ 12) | 4 | S (peripheral pair) [cpu 2.4] | count | itself | `ch` kept |
| /RESET's synchroniser, the reset sequence's word and its end (`rst_r`, `rsq_r`, `rdone`) | 1, 3, 1 | S [cpu 3.10] | the pin; the sequence's next word when this one ran (it starts from TBC); its last word | pin, TBC, run | kept; the word register new: the words obey the bus rules, so an external vector delays J |

**No path inside a phase.** A φ1 register's input depends on φ2 registers, on φ1 registers loaded at an earlier H,
on the pins through the open pin latch, and on the file, which is written at H only. A φ2 register's input depends
on φ1 and φ2 registers. Every path is from one edge to the next edge (half a state) or longer. The two longest are
named in section 9.3.

Registers that had two load edges on hdl-cpu-3 because the documents give them two writers, one in the transfer and
one in the pass (PSW, SP, BP, Q, AD, BT; PC with its byte count): **each is one φ2 register** [cpu 7]. Its ring
input is taken at S instead of at H, which is the same value because the ring holds through the state (section
4.1). The chip, with latches, can write such a register in either phase; an edge-triggered flip-flop cannot, and one
flip-flop on the later edge is the least logic.

---

## 3. The register file with one port

**The sources.** "The register file has one access per state, a read or a write, of a byte or of a register pair
... A bus cycle to the internal RAM uses the same port in its data state" [cpu 2.3]; a register-file access is a
transfer [cpu 1.3], and the transfer is phase 1 [cpu 2.2].

**Decided: one access per state, in phase 1** [cpu 7]. Not a read in one phase and a write in the other: the
micro-program never needs two (below), and one access is what the documents say. The address is valid from the
state's start. A read is the ring's source for the whole state; a write lands at H. In the FPGA the file is
single-port LUT RAM (asynchronous read, clocked write, one address for both: 2 lanes × 128 × 8, 48 LUTs on hdl-cpu-3
[H: `util_hier.rpt`]). Block RAM does not fit here: its clocked read would need the address one edge before the
micro-word that names the register is known.

The cases in which hdl-cpu-3 uses the port more than once in a state (it reads for the bus unit at ph 1, for the
transfer at ph 2, and writes at ph 3):

| Case | Documents | Two-phase | Why there is one use |
|---|---|---|---|
| A read cycle's data state in the internal RAM, and the word's transfer | [cpu 2.3]; `Rd` = "the read cycle's data state" [cpu 4.2] | the port's address is CA; the read data are the ring's source D of that state (section 4.2) | of 123 `Rd` words none names a file register [U] |
| The tail store of the row before | "The last transfer of the row before ... falls into it" [cpu 3.2.2] | the first word's one transfer: L or D into the file at H | the first word has no transfer of its own (186 of 187 rows; the 187th is `STBY`, section 8.5) [U] |
| A write cycle's store | the data state, which is the state behind the `Wa` word [cpu 3.1.1] | DO into the file at CA, at H of the data state | of 97 `Wa` words none is followed by a word that names a file register, and no row that ends in `Wa` has a tail [U] |
| SP and PSW at FFFCH – FFFFH | "a 2-state internal cycle" [cpu 3.4.5]; registers on the ring, not the file | a read: SP / PSW are the read data; a store: DO into SP / PSW at S of the data state (their one edge) | not a file access |
| A fetch from internal RAM | "while such a fetch runs the sequencer's clock is held" [cpu 3.1.5] | the port's address is CA in the fetch's last state; the byte goes to the queue at S | the sequencer stands: no transfer |
| `R0>TA Ra(1)`: a file read in a cycle's first state | the cycle's port use is its data state | the read is the transfer's; the cycle only takes its address (P) | no `Ra` word writes the file [U] |

**The check the generator must make** (it stops on a failure; today's `gen_core.py` checks "at most one file name
per word" and the tails' form only):
1. a word names at most one file register (source or sink);
2. no `Rd` word names a file register;
3. no successor of a `Wa` word names a file register, and a row whose last word is `Wa` has no tail;
4. a row's first word has no transfer.

All four hold on the present micro-program [U]. **No case needs two uses.**

---

## 4. The datapath in two phases

### 4.1 The transfer (phase 1)

The ring is a multiplexer: the word's one source onto 16 lines. Its sources are φ2 registers (L, PC, PSW, SP, Q, BP,
the controller's level), functions of the instruction latch (I, JD, TG, TGM, QT), the file, and D. **The ring holds
its value from the state's start to its end**: the word and every source are stable over H (the file is written at
H only when it is the sink, and then it is not the source; D: 4.2). So:

- at H the sinks of the transfer proper load: TA, TB, DO, AS, the file;
- at S the registers load that also have a writer in the pass (PSW, SP, BP, Q, AD, BT, PC), and the bus unit's CA
  when the word starts a cycle (section 6): from the same ring.

No register RV between source and sinks: hdl-cpu-3 needed it only to cut the path between its edges 2 and 3.

### 4.2 Where read data enter

In a read cycle's data state (the state of the `Rd` word) the read data are [cpu 2.2, 3.1.2]:

| Cycle | Read data | Valid |
|---|---|---|
| external | `bus_din`, through the pin latch open in phase 1 of the last state (T4 + n); taken at its H, where /RD rises | phase 1 of the last state, to H |
| internal RAM | the file at CA | the whole data state (the port's one access) |
| SFR, SP, PSW | the register | the whole data state |
| internal ROM (a data read) | the ROM's output at RA, which loaded the address at H of the cycle's first state | the whole data state |

The ring's source D is **the read data themselves in a data state**, and the register D in every later state; D and
PL load the read data at H of the data state, the same H at which the `Rd` word's sinks load. `D>TB op.b! Rd`
therefore is: read data → ring → TB at H → the pass → L and the flags at S, in the one state the row gives it. The
core's data input is taken at the H of the cycle's last state, as in the chip [cpu 7]. hdl-cpu-3 loaded D at its
edge 1 and read it at edge 2.

### 4.3 The pass (phase 2)

From H to S: TA, TB (as the transfer left them) through the ALU into L, with the flags into PSW (`!`), "zero" into
ZL (`z`), the shifted-out bit into CO, the result into AD (`ad`) and BT (`spc`). In the same half: the Boolean
processor (4.5), SP's count, N's count, PC's count of the bytes taken.

"A value transferred in a state passes the ALU in the same state; the pass's result is on the ring from the next
state" [cpu 2.2]: source (φ2 or file) → ring → TA / TB at H → ALU → L at S. L is a ring source from the next state
on. Two half-state paths; nothing is needed inside a phase.

A pass without a transfer into TA / TB in its word (94 words [U], for example `L>R1 pb.b`) reads TA / TB as an
earlier word left them: φ1 registers loaded a state or more ago.

### 4.4 The multiply / divide step

MD's structure is not known [cpu 3.4.8; chapter 8 line 1]: a shift register Q and one step per state. On hdl-cpu-3 a
step writes TB a second time, at its edge 7. Two-phase: the step's result is in L at S anyway, and the 72 step words
have no transfer [U], so **each step word but the first of a run carries the transfer `L>TB`** (the first has `clr`)
[cpu 7]. TB stays a φ1 register with one writer, Q shifts at S. The generator writes the transfer into the word; the
state counts do not change.

### 4.5 The Boolean processor

One operation on one bit, in phase 2, on the byte it is given: the ring when the word names BP as a sink (all 12
such words carry their bit operation in the same word [U]: `D>BP Rd bit:mod`, `RT>BP bit:test`), else BP (a later
word's `bit:mod`, as in `JD>TB add.w spc spec bit:mod`), or a PSW byte. Its outputs load at S: BP (the byte, with
the modified bit), T, PSW.CY, a PSW bit. So "the byte read in a data state is changed in that state and written by
the next word" [cpu 2.2] holds without a second load of BP.

### 4.6 SP

SP counts at S (`sp+` / `sp-`: "at the S that ends the state", [cpu 3.4.6]) and is a ring source in the same word
(`SP>AD Ra(AD) sp+`): the ring carries the old value all state. No change of structure.

---

## 5. The sequencer with one ROM read per state

### 5.1 The micro-ROM's form

Today [H]: ROM A (2 048 × 9) holds per address a word number or a branch number; ROM B (256 × 70) the 222 distinct
words; a branch table of 60 entries in LUTs. In one state ROM A is read three times and ROM B once, at seven
consecutive edges, because a branch word is an address of its own that has to be read before it can be resolved.

The facts that shape the new form [U]: of 1 425 words, **1 390 have one successor and 35 have two; none has three;
no decision reads two conditions** (the "chains of two" are a condition followed by an unconditional turn). The 35
have 33 distinct target pairs; 18 of the targets are the row's end. In 32 cases the condition is set by the pass of
the very word in front of the decision (`z` 20, `lb` 8, `end` 4: `I>TA pa.b z · exit(z)`, `sl.b · if(lb)`,
`L>RB cmp.b! · exit(end)`).

**The form: the successor is read ahead, the word at the boundary.**

- **ROM A, 2 048 × 9, one read at H**, at the address behind the running word (UPC + 1). The entry is the word
  number of the word there, or the number of a branch entry, or "end of row".
- **The branch table, 64 × 43 in LUTs**: per entry the condition (3 bits) and, for "holds" and "does not hold", the
  successor's address (11), its word number (8) and "end of row" (1). The generator resolves every chain to its
  final word, so one entry is one decision.
- **ROM B, 256 × 70, one read at S**: the word of the next state. Its address: AQ's word number, or the branch
  entry's side chosen by the condition, or "no word" (entry 255), or a reset word (entries 249 – 252, as today).
- At S also UPC ← the successor's address.

So there is **one clocked read between H and S (none between "the flags are known" and "the word is valid")**: the
condition goes into ROM B's address as the value the condition's register is about to take. For ZL, CO and the PSW
flags that is the multiplexer in front of the register (the pass's output if this word loads it, else the register's
content); for T, the request and the registered flags it is the register. One path, from TA / TB through the ALU,
its zero detect, the condition select and one 2 : 1 select of 8 bits to ROM B's address: half a state.

How the generator brings today's ROM into the form (no change to the micro-program's content):
1. Branch words keep their addresses in ROM A (a branch number instead of a word number), as today. The branch
   table's entries are widened from (kind, condition, target) to both sides resolved, with word numbers.
2. A row's first word leaves the ROM. First words are of six kinds only [U]: no byte (48 rows), `$2` (94), `$3`
   (22), `$4` (4), `^4` (18), and `STBY`'s. The kind is 3 bits of the class table; the word itself is "no word".
   The address a row starts at becomes ROM A's **"end of row" marker** for the row in front of it (rows are
   contiguous; 1 485 is the marker behind the last). The marker's code is word number 254; ROM B's entry 254 is
   all zero.
3. Checks that stop the generator: a word has at most two successors and one condition; at most 64 branch entries;
   at most 248 distinct words; the four file checks of section 3; every first word is one of the six kinds.
4. Every string row has the way out `xit` behind a complete element [cpu 3.2.2, 7]: XCHM and XCHBK get the branch
   word the other strings have (one branch entry and its words per row). The condition `xit` is a request the
   sequencer may take (not behind the 01 prefix). The rows give `xit` no target: the words behind it are the
   core's [cpu 7], five words the generator appends behind the last row and every `xit` decision shares:
   `PC>TA dec.w · L>TA dec.w spc · L>PC · RC>TA pa.b J · Jf` (PC and the branch target ← PC − 2, the string's own
   address; L ← C, so that the row's tail `L>RC` writes C back unchanged; no flag written). The row then ends and
   the request is taken at the next row's start.

Depth and width: ROM A 2 048 × 9 (1 RAMB18, as today), ROM B 256 × 70 (1 RAMB36, as today), the branch table 43
LUTs (today 17 LUTs and a resolver used twice). The decode ROM and the class ROMs: 5.2.

### 5.2 A row's start: the decode done ahead

- **The decode ROM, 2 048 × 9, one read at H**, on the queue's head **as it will stand in the next state**: the
  queue's bytes and the pin latch, less the bytes the running word takes (known in phase 1). A first byte that is
  not a page byte addresses its class directly; a page byte addresses, with the second byte's high nibble through
  the page tables in LUTs (256 × 6 and 416 × 7), a block of 16, and the second byte's low nibble the class in it.
  One read for one- and two-byte opcodes (256 + 1 472 entries; today's `DEC1` in LUTs moves into the ROM). "Valid"
  (DQ's tenth bit) says the byte, or both bytes, are there.
- **At S**, when the running row ends (the successor is "end of row") or no row runs: a request of the controller
  is taken if one stands (not behind the 01 prefix: the class table's prefix bit), else the decoded class if valid.
  Then the class ROMs are read at that class (base, tail, byte count, first-word kind; the former's control word
  FRM), ROM B at "no word", `first` ← 1, the decode's one byte leaves the queue, and the ending row's tail and R0
  descriptor are kept.
- **In the first word's state** the word's need for bytes comes from the first-word kind; at H the tail's transfer,
  and ROM A at base + 1; at S RBL ← PSW's bank, the take, and ROM B at the second word. The tail's file write is
  addressed with the PSW's bank, the one RBL takes at this S, not with RBL's old content [cpu 3.4.5].
- **When the bytes are not there**: "valid" is 0, ROM B is read at "no word", `inrow` ← 0. Every state the decode
  reads again; the row starts at the first S that finds "valid".

This keeps hdl-cpu-3's rule [H: README O1] in the decided counting: a byte fetched from outside is on the pins in
phase 1 of its cycle's last state, the decode reads it through the open pin latch at that H (the decode ROM's
address multiplexer takes `bus_din` in that state), and the row's first word is the next state [cpu 2.2, 3.1.3].

### 5.3 A word that stands, a request, the reset sequence, "no word"

`run` is decided **in the state itself**, in phase 1, from φ2 registers only:

- the bytes: the word's k (or the first-word kind) against the bytes in IL, the queue and the pin latch;
- the data cycle in hand: the word behind a cycle start waits for the cycle's last state (`cs`);
- the bus: a word that needs it (a cycle start, a branch word, `dbl`, `ack`) runs when no cycle or refresh runs
  **and it is granted**: the word goes first, except in the state right behind a fetch's last state in which no word
  asked (`own` = 0), where the fetch goes first while a queue latch is free for its byte [cpu 3.1.1];
- an internal-RAM fetch holds the sequencer.

A word that does not run: nothing loads under `run` at H or S, ROM B is not read (its output register keeps the
word), ROM A's read repeats. hdl-cpu-3 decided `run` for the next state before the boundary and registered it;
with ROM B a block RAM the next word is not known before the boundary, so the decision moves behind it. It reads the
same conditions, so the states should come out the same; that is on paper only until step 1 of section 10 runs the
gates.

A request is taken at a row's start only (5.2). The reset sequence's four words are ROM B entries addressed by
system control's count, as today. "No word" is ROM B's entry 255.

### 5.4 The conditions and the phase they were loaded in

| Condition | Read at S as | Loaded |
|---|---|---|
| `z`, `nz` (ZL) | ZL's next value | S, by a pass marked `z` |
| `lb` (CO) | CO's next value | S, by a shift pass |
| `cc`, `end` (PSW flags) | PSW's next value | S, by a pass marked `!` |
| `T` | T | S, at least one state before (7 decisions, none immediate [U]) |
| a request (`xit`) | the controller's request | S |
| bytes, bus, cycle (for `run`) | the registers | S |

### 5.5 Example 1: `MOV A,#byte`, then a conditional branch that is taken

Rows [`ucode-rows.md`]: `row 2 MOV R8,IMM` = `— · $2 · I>R0`; `row 2 BC TGT` (and the other conditions) =
`$2 · gap · gap · ?(cc) · PC>TA · JD>TB add.w spc · L>PC J · Jf · /`. External code; the four bytes are in the queue
when asked for (otherwise the `$2` words stand, 5.3). The opcode B9H was decoded and the row started at the S in
front of state 1.

| State | Word | H (φ1 loads) | S at the state's end (φ2 loads) |
|---|---|---|---|
| 1 | first word, kind "no byte" | the tail of the row before, if any; AQ ← ROM A at base + 1 (the number of `$2`) | UW ← `$2`; UPC ← base + 1; RBL ← PSW's bank |
| 2 | `$2` | AQ ← number of `I>R0`; DQ ← class of the byte behind the two (the branch's opcode), valid | two bytes taken: IL.b1 ← the immediate, PC + 2; UW ← `I>R0` |
| 3 | `I>R0` | the file at A ← the ring (the immediate); AQ ← "end of row" | the row ends and DQ is valid: class ROMs at the branch's class, UW ← "no word", `first`; the opcode leaves the queue |
| 4 | first word, kind `$2` | no tail (the row has none); AQ ← number of `gap` | the displacement taken: IL.b1, PC + 2 (PC is the address behind the branch); UW ← `gap` |
| 5 | `gap` | AQ ← number of `gap` | UW ← `gap` |
| 6 | `gap` | AQ ← the branch entry of `?(cc)` | the entry's condition on PSW (registered: no pass in this state): it holds, so UW ← `PC>TA`, UPC ← its address |
| 7 | `PC>TA` | TA ← PC; AQ ← next | UW ← `JD>TB add.w spc` |
| 8 | `JD>TB add.w spc` | TB ← the displacement, sign-extended | L ← TA + TB; BT ← the same; UW ← `L>PC J` |
| 9 | `L>PC J` (runs when the bus is granted; the doubled first state of the target's fetch) | | PC ← the ring (L); SPC ← BT; the queue is emptied; UW ← `Jf` |
| 10 | `Jf` = T1 of the target's fetch | AQ ← the entry of `/` | CA ← SPC: the target's address at the port; `ah`: the marker rises; `cs` ← 1; SPC + 1; the entry says "end of row", nothing is valid: UW ← "no word" |
| 11 | — (T2) | `cact`: the marker falls; `sw` | /RD falls (`sh`) |
| 12 | — (T3) | | |
| 13 | — (T4) | /RD rises; PL ← the target's first byte; DQ ← its class (through the open latch), valid | the next row starts |

The move has its three states, the branch its seven words in seven states and nothing more: each decision was
taken at the S that loaded the next word.

### 5.6 Example 2: the DBNZ loop on an internal-RAM operand, from the capture

The monitor's delay `lcdw: dbnz c,lcdw ; dbnz T1,lcdw` at 2415H (`build/remon/remon.lst`; T1 is saddr 21H, FE21H).
[CAP], cycles 2027 – 2034, one pass through `DBNZ T1,lcdw` taken, at fCLK = 6 MHz:

| Cycle | Kind, address byte, data | States since the cycle before |
|---|---|---|
| 2027 | R 17 3B (the opcode) | 4 |
| 2028 | R 18 21 | 4 |
| 2029 | R 19 FB | 4 |
| 2030 | R 1A 2C (the fetch ahead) | 4 |
| 2031 | − 21 (the read of FE21H: ALE, no strobe) | 4 |
| 2032 | − 21 (the write) | 2 |
| 2033 | R 1B 61 (the fetch ahead) | 2 |
| 2034 | R 15 32 (the target; ALE two states wide) | 5 |

From cycle 2027 to cycle 2034 (ALE fall to ALE fall): 4 160 ns = 25 states. Row [`ucode-rows.md`]:
`row 3 DBNZ saddr,TGT` = `$3 · Ra(0) · D>TA dec.b Rd z · L>DO Wa(0) · PC>TA spec · JD>TB add.w spc spec · ?(nz) ·
L>PC · J · Jf · /`. State 0 is T1 of cycle 2027 (its ALE falls at H of state 1); the inner `DBNZ C` in front, not
taken this time, ends at the S that ends state 3.

| State | Bus | Word | H | S at the state's end |
|---|---|---|---|---|
| 0 – 3 | fetch 2417H | (the row before) | state 3: PL ← 3BH; DQ ← its class (through the open latch), valid | state 3: the row before ends at its `?(nz)`; this row starts |
| 4 – 10 | fetches 2418H, 2419H (4 – 7, 8 – 11) | first word, kind `$3`: stands, bytes missing | state 7: PL ← 21H | |
| 11 | T4 of 2419H | first word runs (the third byte comes through the open pin latch) | PL ← FBH; AQ ← number of `Ra(0)` | three bytes taken; UW ← `Ra(0)` |
| 12 – 15 | fetch 241AH | `Ra(0)` stands: the bus is free in 12, but a fetch had it in 11 and a latch is free, so the fetch goes first (`own`) | | 12: CA ← 241AH |
| 16 | read FE21H, first state | `Ra(0)` runs (a word that stood for the bus goes first) | | CA ← FE21H; the marker; UW ← `D>TA dec.b Rd z` |
| 17 | read, data state | `D>TA dec.b Rd z` | the file at 21H → ring → TA (and D) | L ← TA − 1; ZL ← "zero"; UW ← `L>DO Wa(0)` |
| 18 | write FE21H, first state | `L>DO Wa(0)` | DO ← L | CA ← FE21H; the marker; UW ← `PC>TA spec` |
| 19 | write, data state | `PC>TA spec` (no file register) | TA ← PC; **the file at 21H ← DO** | UW ← `JD>TB add.w spc spec` |
| 20 | fetch 241BH, T1 | `JD>TB add.w spc spec` | TB ← the displacement; AQ ← the entry of `?(nz)` | L, BT ← PC + displacement; CA ← 241BH; ZL (loaded at the S that ends 17) is 0: UW ← `L>PC` |
| 21 | T2 | `L>PC` | | PC ← L; UW ← `J` |
| 22 – 23 | T3, T4 | `J` stands (the bus) | | |
| 24 | — | `J` runs | | SPC ← BT = 2415H; the queue emptied |
| 25 | fetch 2415H, T1 | `Jf` | | CA ← 2415H; the marker |

ALE falls at H of states 1, 5, 9, 13, 17, 19, 21, 26: the capture's 4, 4, 4, 4, 2, 2, 5. The inner loop
(`row 2 DBNZ R8,TGT`, cycles 2034 – 2038: 4, 4, 4, 5 = 17 states, measured 2 840 ns) comes out the same way: `$2` in
T4 of its second fetch, five words, `J` standing three states behind the fetch that the bus unit started in the
state `L>PC` ran.

---

## 6. The bus unit and the pins in two phases

### 6.1 The decision in a state's first half

In phase 1, from φ2 registers and the running word: is the bus free (no cycle in hand, no refresh), does the word
ask for it, does the bus unit want a fetch (a latch was free at the end of the state before, no fetch stop), who is
granted (`own`). The winner's cycle has this state as its first; at the S that ends it CA and the kind load, `cs`
counts to 1 and `ah` is set [cpu 7]. hdl-cpu-3 did this at its edges 1, 4, 5 and 8 and committed at the boundary.

### 6.2 The external cycle (4 + n states, and one more per wait of `bus_wait`)

| Edge | Core | Chip (1.1, [cpu 5.1]) |
|---|---|---|
| S at the start of T1 | — | the address on the pins |
| H of T1 | — | ALE rises |
| S at the end of T1 | CA ← address (`bus_a`), the kind (`bus_we`); `ah`: the marker (`bus_as`, the address strobe) rises | — |
| H of T2 | `cact`: the marker falls (marker = `ah` and not `cact`); `sw` ← 1 | ALE falls |
| S at the start of T3 | `sh` ← `sw`: /RD or /WR falls (strobe = `sw` and `sh`); a write's data on the bus | the same |
| S at the end of the state in front of the last (T3 at n = 0, else MM's last wait state) | `cs` holds while `bus_wait` is high: that state runs again, a wait state of MM's kind (strobe low, address and data held, nothing taken); looked at again at the next S (clone only) | — (no such pin; MM's waits only) |
| H of the last state (T4 + n) | `sw` ← 0: the strobe rises; PL, D and the `Rd` word's sinks take `bus_din` | the same |
| S at the end of the last state | `sh` ← 0: a write's data end; `ah` ← 0 | the next address at the earliest |

The marker and the strobes are each the AND of an S and an H flip-flop of which only one changes at an edge: no
glitch, and no register with two edges. A doubled first state (`dbl`) and the `J` in front of an external target's
fetch do not load CA or `ah` early: the address and the marker come at the S that ends T1, as for every cycle
[cpu 7]. `J` to a target in the internal ROM shows the address and the marker in its own state.

**What differs at the pins and what gate 1 still checks.** The address comes one state later than the chip's and the
marker rises half a state later than ALE (section 8.2); with `bus_wait` low everything else is on the chip's edges.
`capcmp.py` compares the cycle's kind, the address byte two samples before ALE falls, the data byte and the crystal periods between ALE
falls: all unchanged. It does not check when the address appears or when ALE rises. A comparison of the strobes'
edges in half-states can be added (section 10.2).

### 6.3 Internal RAM, SP / PSW, SFR, internal ROM (data cycles)

The same counter; no strobe, no PL. First state: CA at the S that ends it (the chip shows ALE with the address byte
for these too: cycles 2031, 2032); RA takes a ROM data read's address from P at its H. Data state: a read's data are
the ring's D (4.2); a store goes into the file at H, into SP / PSW, MM, RFM, STBC and the controller's registers
at S (STBC: 7.3). An SFR cycle's write enable is valid through the whole data state, for FF44H (STBC) and FF42H
(WDM) only with the kind's `k_ok` (2.3; `hdl/upd78312/README.md` 1.8); a unit register's cycle ends
on its unit's clock edge (an S signal), as today.

### 6.4 The fetch into the queue

- External: a cycle as 6.2; in T4 the byte comes through the pin latch, which closes at H; the sequencer may take it
  at the end of T4; at the S that ends T4 it enters the queue.
- Internal RAM: three states, the sequencer held; the file at CA in the last state, into the queue at S.
- Internal ROM, one circuit [cpu 3.1.5; `rom-fetch.md` 1]: a fetch takes place in state n when SPC is in the ROM, no
  `stop` holds, P is not owned in n's phase 1 and a queue place was free at the end of n − 1 (a branch word empties
  the queue in its own state and its places count as free: `J`'s fetch always takes place, as `Jf`'s external
  fetch does, and the count of places busy at the end of the state counts them free). Then SPC drives P, RA
  loads at H(n), the byte enters the queue at the S that ends n and is usable in n + 1, SPC counts at that S. P is
  owned in a state in which a word transfers into AD or SPC, in a data cycle's first state (or its doubled first
  state), and in every state of an external cycle. A data cycle never waits for a fetch; a fetch that does not take
  place is done in the next state that allows it. `J` is the target's first fetch.

### 6.5 Refresh

[cpu 3.1.6]: a request at the time base's tap, a 3-state cycle without ALE when the bus is free, every data cycle
waits for it, internal-ROM fetches do not. Request and cycle counter are S registers on the same grant. /RFSH is low
for the first 1.5 states [cpu 5.5]: its rise is an H flip-flop.

---

## 7. Interrupt controller and system control

### 7.1 The controller

Everything in it is a matter of whole states [cpu 3.6]: a flag set by its source, the scan counter's count per two
states, the compare "once per count, in the count's first state", the request "at the sequencer 2 states later",
the acknowledge in the entry's held state, the return's reset one state later. All its registers are S, the
selection is a path of a full state. hdl-cpu-3's three edges (flags at 4, writes at 5, selection at 8) were an
order inside a state; the order remains as the priority of one multiplexer (acknowledge over write over set).
The selection (source, request, vector, level) is an S register too: a flag that changes at an S is in the request
at the next S, one state later than on hdl-cpu-3 (which selected at ph 8 before the S). The latency from a flag to
the sequencer is counted against [cpu 3.6.1] ("from a match ... 2 states later") once the scan counter is built;
until then no test measures it against the chip.

The scan counter's two-state phase, which decides where a set is taken ([cpu 3.6.3]: a flag set in state t is in
its register from the first state s ≥ t with s − w even), is one S flip-flop. The latencies known only to a range
are named constants in one package, each with its range and source [cpu 7].

### 7.2 NMI's synchroniser

[cpu 3.6.4]: "the request is at the sequencer 6 states and a fraction behind the pin's edge". The input circuit is
the measured one of INTE2, as for INTE0 and INTE1 [cpu 6.9, 7]: **the pin is sampled at S, followed by a chain of S
stages** to the request; the fraction is the pin's analog delay and is not built [cpu chapter 8, lines 8 and 20].

### 7.3 Clock generator, STBC, standby, dividers

- The prescaler counts crystal periods and ends a phase after 1 (fXX / 2) or 4 (fXX / 8). It is clocked by
  `xtal_ce`, not by a phase: it makes the phases.
- [cpu 2.1]: a write that changes CK1 acts inside the write cycle: its second state (the data state) keeps the old
  length, and the state behind it is the first that is shorter; from fXX / 8 to fXX / 2 it lasts 3 crystal periods.
  **[O]** [cpu chapter 8, line 13]: that state's first phase lasts 2 periods, its second 1. STBC loads at the S
  that ends the data state, as every SFR does; the first phase behind a write that changes CK1 lasts 2 periods,
  every later phase the new length. (Counted from ALE's fall, as the older documents count, this is the 6-period
  state of 4 + 2: the data state's second phase and the next state's first. The capture gives 10 crystal periods
  from the write's ALE fall to the next fetch's: 4 + 3 + 2 + 1 from S; a data state of 4 + 2 would give 7.)
- The prescaler takes CK1 and the CK1 switch as they will be after the coming S (from STBC's next value), not from
  the registers: with one clock per crystal period it counts the first period behind that S before the registers
  have changed, and would give that state 6 periods with the old values. It ends a phase when its count reaches the
  phase's length or more.
- HALT: the CPU pair of enables stops in the standby row's first word; the peripheral pair, the time base, the
  chain and the controller run on; a release starts the CPU pair again [cpu 3.9]. STOP: `xtal_ce` itself is the
  oscillator; the watchdog's count of 256 tap periods is the peripheral side's; the timer unit's clock returns with
  the CPU's [cpu 2.4].
- TBC and the chain's dividers count once per state at S.

---

## 8. What does not fit, honestly

**Nothing needs more than two edges per state; the generic core's minimum clock is the crystal's.** What is
restructured or kept:

1. **The clock generator** (prescaler, CK1's synchroniser, the enable pulses) is clocked in crystal periods. Kept:
   it is the part that produces the phases, in the chip too. With a 12 MHz clock it is still one edge per period.
2. **The address is at the port one state after the chip's pins, the marker rises half a state after the chip's
   ALE** (decided [cpu 7]). The chip has a cycle's address on the pins from the S at the start of T1, also for the
   55 of the 220 cycle-start words that form it by their own transfer (from SP 36, a file register 17, L 2 [U]):
   the transfer runs in phase 1 through a transparent latch. An edge-triggered core could show it at the H of T1 at
   the earliest; the core loads CA and the marker's first rank at the S that ends T1, 0.5 states before the marker
   falls where ALE falls; everything after it is on the chip's edges. A latch on the marker's fall sees no
   difference; the chip's tSAL of 1.5 T − 100 becomes 0.5 T and tWLH of T − 40 becomes 0.5 T. hdl-cpu-3 has the
   same lateness (its address is set at the fourth clock of T1 [H: README]). The marker is the core's port
   `bus_as` (the address strobe: the bus is not multiplexed, so it is not an ALE). The address is not moved to the
   start of T1: a slow memory's late answer is handled by the wait input `bus_wait` (6.2), not by an earlier
   request.
3. **A decision on a condition its own state's pass sets** (32 of 35): solved by taking the condition's next value
   (5.1). It is the core's longest path, not a third edge.
4. **`run` as a registered signal**: becomes a function of registers (5.3).
5. **`STBY`'s first word has a transfer (`PC>SPC stby`)**, the only first word that does, in the state that also
   carries the row before's tail: two ring uses. Restructured: SPC ← PC is the bus unit's own action on the flag
   `stby` ("its first word loads SPC from PC ... the queue is dropped", [cpu 3.9]) on the address path, not a ring
   transfer; `stby` becomes a first-word kind of the class table. Standby is not built on hdl-cpu-3, so no test
   changes.
6. **Registers with two writers** (PSW, SP, BP, Q, AD, BT, PC; TB in an MD step): one edge each (2.5 end, 4.4).
7. **The peripherals' port.** The parts in `hdl/upd78312/periph` choose the state a write acts in; the port gives
   them the write enable through the whole data state, both enables and the access width (`p_wide`: the bus unit's
   `k_wide`, an S register that loads with CA; a byte write to TM0L cannot be told from a word write to TM0
   otherwise). The functions known from the manual only
   are built behind one generic, off by default [cpu 7].
8. **The bus contract** of the logic around the core names the core's two edges, not only its state boundaries:
   the signals change at H as well (the marker's fall, the strobes' rise, the read data taken). The address,
   `bus_we` and `bus_as` from the S that ends T1; the strobes from the S that starts T3 to H of the last state;
   `bus_din` valid from the S that starts the last state to its H; `bus_wait` from a register of the logic around
   the core (set with a slow read's request, cleared when its byte is there). A test bench of that logic plays the
   core's edges.

---

## 9. The cost, estimated before any code

### 9.1 Today (hdl-cpu-3)

Entities alone: datapath 762, sequencer with former 443, bus unit 446,
interrupt controller 173, system control 129. The joined core [H: `syn/core/util_hier.rpt`, 13:11]: **1 990 LUT, 920
FF, 4 RAMB36 + 3 RAMB18, WNS +0.52 ns**, by hierarchy: `seq` 1 002 (of them the former 132), `biu` 446, `dp` 242 (48
LUT RAM), `ic` 172, `sys` 128. (In the joined core most of the datapath's selection logic is counted under `seq`;
only the sum is comparable.)

### 9.2 Two-phase, by parts (LUT6; a 16-bit multiplexer of k inputs = 16 × ⌈k / 4⌉)

| Unit | Parts | LUT | FF |
|---|---|---|---|
| datapath | ring 14 : 1 (64); read data select (32); file address (30) and LUT RAM (48); ALU operands, 18-bit adder, result select, MD, flags (150); next values of PC, SP, AD, PSW, BP, Q, DO, N (220) | 545 | 205 (today 222: RV gone) |
| sequencer + former | former (132); IL loading (60); `run`, take, PC count (40); UA and its select (22); branch table (43), condition and word-number select (25); page tables (26 + 49); entry class, tail, start (35) | 430 | 150 (today 234: `uw_r`, the three address stages and the decode stages gone) |
| bus unit | address multiplexer 10 : 1 (48); class and length (20); counter and end (25); SPC, BT (32); queue (70); grant, occupancy, refresh (45); the internal ROM's fetch rule (5, `rom-fetch.md` 1.7); pins (10); SFR port (10) | 265 | 150 (today 263) |
| interrupt controller (the minimum of hdl-cpu-3) | unchanged in content | 170 | 140 |
| system control | prescaler and enables in place of the 16-step counter | 110 | 50 |
| **sum** | | **≈ 1 520** | **≈ 700** |

**Estimate: 1 500 – 1 750 LUT (today 1 990), 650 – 720 FF (today 920).** The saving comes from registers and
multiplexers that existed per edge (the ring's register, the word's copy, three address registers, the per-edge
next-value selects, the queue written twice), not from the phases as such. The ROM fetch as one circuit replaces the
list of cases (about 20 LUT) by about 5. With the generic for the functions known from the manual only on, MM's
memory modes add about 6 LUT to the bus unit (`open-questions.md` question 12). Proposed budget for the make target:
**1 800 LUT, 750 FF.**

Block RAM, unchanged: ROM A 1 RAMB18, ROM B 1 RAMB36, decode 1 RAMB18, class ROMs (21 + 71 bits × 512) 1 RAMB36 +
1 RAMB18, internal ROM (4 K × 16, one port at RA; a fetch takes the byte RA's lowest bit selects) 2 RAMB36:
**4 RAMB36 + 3 RAMB18** (11 RAMB18 equivalents; 7 without the internal ROM, which is the chip's own memory
and a generic of the core).

A LUT-only variant of the tables (from hdl-cpu-3's own history [H: README, commit messages]: ROM B "was 220 LUTs";
the decode's second level and the class table moved the sequencer from 1 395 to 1 050; the former's control word
about 130; ROM A, never built in LUTs, 9 bits × 32 LUT ≈ 300): **about + 1 000 LUT**, a core of about 2 600. Not
built now; possible as a generic later [cpu 7].

### 9.3 Timing

The two longest paths, each within half a state (81.4 ns at 98.304 MHz with 8 periods; 83.3 ns at 12 MHz):
- phase 2: TA / TB → ALU (carry chain) → zero detect → condition → word-number select → ROM B's address: about 11
  levels, 15 ns;
- phase 1: UW (block RAM output) → `run` → file address → LUT RAM → read data select → ring → TA: about 12 levels,
  20 ns.

Proposed limit for the make target: **slack of 40 ns or more on the 8-period constraint** (a failing run means a
path that is not what this document describes).

---

## 10. The plan

### 10.1 Order of changes on hdl-cpu-3 (the gates after each)

The gates: the 363 programs pass; the monitor's and the reset captures compare order, address and data of every
cycle with a floating time offset (reset timing is not a design goal: the ROM fetch circuit is not exact against the
chip, [cpu 3.1.5, 7]).

0. **The two tests first.** (a) `phases.txt`, the register table of section 2 as data (signal, edge), and a
   test-bench monitor that fails when a listed register changes at another edge, or a register is not listed. It
   starts with today's edges and loses rows step by step. (b) the synthesis target with limits (10.3).
1. **Generator and sequencer**: the new ROM A / branch table / decode ROM / first-word kinds, the strings' way out
   and the checks of sections 3 and 5.1; the sequencer reads ROM A once and ROM B once; `run` in the state. Still on
   the fast clock, the datapath untouched (its conditions are registered at edge 7, before ROM B's read).
2. **Bus unit**: the grant in the first half, CA and the kind at one edge, one counter, one pin latch, the queue
   written once; the pins as 6.2; the internal ROM's fetch as 6.4.
3. **Datapath**: read data into the ring, RV removed, the sinks at H, the pass at S, the conditions as next values,
   `L>TB` in the step words.
4. **Controller and system control**: one edge; the prescaler and the two enables; `clk` and `xtal_ce` the only
   clock inputs; the 16-step counter and `FAST` removed; the latencies as named constants.
5. **Constraints**: the lists `syn/mcp_*.xdc` replaced by the one constraint; then the test "two clocks per state".

Steps 1 – 3 each leave a core that still uses several edges; the monitor of step 0 shows how many are left.

### 10.2 New tests

- **Two clocks per state**: the test bench with `xtal_ce` = '1' (the 12 MHz case), the same 363 programs and the
  four monitor captures (with the floating offset). It is also the fastest simulation (2 clocks per state instead
  of 16).
- **Every register at its edge**: the monitor of step 0, run with both clockings.
- **The strobes in half-states** (optional): /RD, /WR and the marker's fall against the capture's fXX / 8 part,
  where a half-state is 333 ns.

### 10.3 Limits the make targets enforce

- `check-hdl-cpu-syn ENTITY=core` (a synthesis target, not part of this repository; the five entities measured inside the joined core; an entity alone is not
  synthesised) fails above the budget (LUT, FF, block RAM) or below the slack; it reads the numbers from the reports
  and writes them into the verdict line of its stamp `gates/syn_core.pass`.
- No path into the core from another block is covered by the 8-period constraint unless that block holds the
  signal 8 clocks before the core's edge; such inputs are listed in the constraint file by name.
- The constraint is generated from `phases.txt`, the register table as data: every register listed at H or S by
  its own cell pattern, with every primitive of a LUT RAM macro (those are the timing endpoints), and the held
  inputs by name. A netlist check on the synthesised core proves it: every cell of the set loads only under a phase
  enable; every other sequential cell is listed as single-cycle with its reason; the set equals the cells of the H
  and S registers. A planted register that loads every clock must fail the check.

---

## 11. Decided (`cpu.md` chapter 7, `open-questions.md` section 3)

The bus is not multiplexed; the address and the marker's rise at the S that ends T1, the marker's fall at H of T2,
the read data taken at H of the last state (8.2). A register with two writers is one flip-flop at S (2.5). The file:
one access per state, in phase 1 (3). `clk` and `xtal_ce`, the divider and the enables inside (1.2). The MD step as
`L>TB` (4.4). The tables in block RAM; the LUT-only variant not built now (9.2). The early address: a state runs from
S, the address is the T1 word's own transfer (1.1). The internal ROM's fetch: one circuit (6.4). Every string has the
way out (5.1). The latencies known to a range: named constants (7.1). The functions from the manual only: one
generic (8.7). The reset captures: order, address and data with a floating offset (10.1). The
wait input `bus_wait` (6.2; the core only); the marker's port is `bus_as`; the address stays at the S that ends T1.

## 12. Left as `cpu.md` chapter 8 has it

Where the address drive ends in a read (the core ends it at the S that starts T3: line 15); the split of the 7
crystal periods behind the CK1 write's ALE fall (7.3: line 13); the /RFSH edges and the refresh mode's /WR timing
(line 16); the wait states' effect on the strobes, the manual's (1.5 + n) T (line 17). The cost of section 9 is
arithmetic on parts, not a synthesis; its budget and slack (9.2, 9.3) are a proposal.
