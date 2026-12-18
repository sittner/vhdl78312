<!-- Copyright (C) 2026 Sascha Ittner -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Cycle-level model of the µPD78312 (reference for the state-level sequencer)

`seqmodel.py` models the chip's timing from its structure instead of the manual's table. The rules come from the bus
traces of the real chip; the model is checked against them form by form:
```sh
python3 hdl/upd78312/seqmodel/seqmodel.py check     # against fw/itest/results/busan_2026-11-14.txt
```
The check compares the steady-state period and the time of every instruction fetch inside one copy.

**The consolidated specification was a document since withdrawn; `docs/upd78312/cpu.md` replaces it.** The sections
below are the derivation log, in the order the findings came.

## Structure
- **Bus unit:** one cycle at a time; fetch / external read / external write = 4 states (+ m). Requests of the execution
  unit have priority over prefetch.
- **Queue: 2 bytes.** A fetch needs a free slot; a slot frees when the execution unit takes the byte. The execution unit
  takes opcode bytes at decode and **operand bytes only when it uses them**. That's why a long operation (MULU) blocks
  prefetch after 1 byte: its operand byte still sits in the queue.
- **Execution unit:** per instruction a micro-program of `take n`, `exec k` (internal states), `bus kind len` (data cycle)
  and `branch` (taken: drop the queue, refetch from the target 1 state after the end).

## Fitted so far: 45 forms, period and fetch pattern exact
| Class | Micro-program |
|---|---|
| 1-byte simple (NOP, ADJ4, SWRS, DI, EI, INC / DEC r) | take 1 (fetch-bound: 4) |
| 2-byte simple (MOV1 / AND1 / OR1 / XOR1 / SET1 / CLR1 / NOT1 on PSW and A / X bits, SEL, INCW / DECW SP) | take 2 (8) |
| MULU / DIVUW / MULUW / DIVUX | take 1, exec 17 / 25 / 26 / 48, take 1 |
| relative branches (Bcc, BLT…BH, BF / BT / BFSET / BTCLR on PSW / A / X bits, DBNZ r, BR $) | take n; taken: exec 8, branch (17 / 21) |
| CALL !addr16 | take 1, W, W (push), take 2, exec 4, branch (25) |

## Data-cycle forms (fit.py)
`fit.py` searches per form the micro-program (bytes taken, internal states, data-cycle kinds and lengths) that reproduces
the measured pattern; the results are in `fit_2026-11-14.txt`, and the first program per form is in `fitted.json`.
`check` uses these until rules per addressing mode replace them. With them, **83 forms are exact** (period, fetch and
data-cycle times). Not yet fitted: ROL4 and MOV [base+disp8],A (they need an internal step between the data cycles); the
shifts by n.

What the fits show:
- **Internal RAM (saddr)** accesses are internal cycles of 1–2 states.
- **Counter-unit SFRs (CR00 / CR01):** a read is about 3 states; a read-modify-write has 3-state gaps; DEC saddr in the
  SFR area has a 5-state cycle.
- **PSW through sfr:** 1-state internal cycles.
- **External R / W:** 4 states, with fetches filling the gaps as far as the queue allows.
- **Operand bytes leave the queue after the data cycle**, the same rule as for MULU.

Several programs fit some forms equally well, because a longer cycle can stand in for an internal step. The rules per
mode have to pick the variant that is consistent across forms.

## Rules per addressing mode (rules.py)
`rules.py timing.json tres_dev.json` builds the micro-program of every form from its decoded operands and the memory
type of its data operand. It compares the period with the chip's timer measurement of all 1680 generated forms:
**1582 / 1647 comparable forms agree** to within half a state. The remaining 65 are listed in
`rules_diff_2026-11-14.txt`; they are mostly PSW bits through the 08 forms and a few counter-unit / MOV / MOVW variants,
1–2 states off. 33 forms are not comparable: BTCLR / BFSET, whose first copy branches and changes the bit, and CALL.

Memory types: EXT (external), RAM (internal RAM / saddr), CNT (counter-unit SFRs), PSW. Access: R, W, RMW.

| Type | R | W | RMW |
|---|---|---|---|
| EXT | R4 | W4 (indirect / index modes: W4 + I1) | R4 W4; ALU with memory destination R4, 1, W4 |
| RAM | I2 | I2 | I1, 1, I2 |
| CNT | I3 | I1, 2, I1 | I1, 3, I1, 3, I1 |
| PSW | I1 | I1 | I1 I1 |

Further rules:
- Bytes: forms with an immediate take n − 1 bytes before the data cycles, the others take 1; the rest after them.
- 16-bit address / displacement forms (`09`, `0A`) take all bytes first, then 2 states, then the cycle.
- CMP with the memory operand first: one more 1-state cycle.
- MOV1 bit,CY: read-modify-write of the byte. MOV1 PSW bit,CY: one more state.
- BT / BF with a memory bit: one more cycle after the read (3 on CNT); taken: 4 states, then flush.
- Shifts / rotates by c > 1: 4 + 3c states after the opcode byte.
- SP: MOVW SP,… 3 states, MOVW AX,SP 2.
- Measured extra states for immediate forms on CNT / PSW and for the PSW through sfr forms.

Some of these constants are empirical (the counter-unit and PSW cases): they describe the chip's behaviour, not yet its
structure. The bus traces of those forms can show which internal cycles stand behind them.

## Peripheral bus
**Every form that accesses the counter-unit SFRs (CR00 / CR01, FF08–FF0B) has a period that is a multiple of 3 states:**
170 of 177. The 7 exceptions are BTCLR / BFSET, whose first copy differs. For all other forms the share is 368 / 1503,
about what chance gives. The manual gives the cause: counter-unit accesses wait k = 0–2 states, "depending on the
state of the counter at the time of access" (Table 10-3; timer unit 0–5).

**Phase test** (`fw/itest/phase.py`, results in `fw/itest/results/phase_2026-11-15/`, raw captures:
the capture set `cpubus_phase_2026-11-15`): 8 counter-unit forms, each followed by 0–3 NOPs, on the timer and on the bus.

- **Rule, fits 32 / 32 traces:** a counter-unit access takes at least 3 states and ends on the counter clock, which has a
  3-state period. A read ends on one phase, a write 2 states later. So in a read-modify-write the write always takes 5
  states and the read 3–5, depending on the phase. The wait falls at the end of the cycle; its start is not aligned.
- **While a cycle waits, an extra ALE pulse appears** about 1.3 states before its end, at a half-state offset, with all
  AD lines high (low byte FF, the undriven bus). This is the "I1F" cycle of the earlier traces (only AD0–AD4 were probed
  then). It is not a PSW access. **[note]** The half-state offset fits a second clock phase in the bus control.
- In the model: cycle kinds `PR` / `PW` in `seqmodel.py`, used by `rules.py --pbus` (`use_pbus()`):
  CNT R = PR3, W = 1 state + PW3, RMW = PR3 PW3. ALU sfr,#imm: 1 state before the read. saddr,saddr forms that write a
  counter register: 3 states between the destination's read and write (periods only, not traced).
- **Periods:** the 32 pairs agree 32 / 32. Over all timer-measured forms **1610 / 1647 agree** (before the phase test
  1611 with the P3 approximation, without it 1582). Remaining counter-unit diffs: SUB CR00,CR01 and CMP saddr,CR00 (one
  form each, not traced); the list is in `rules_diff_pbus_2026-11-15.txt`.
- **Open: cycle positions.** The model gets the periods right, but the positions of fetches and data cycles inside a
  copy agree in only 4 / 32 traces. The traces show two queue rules the model does not have yet:
  - **The data cycle comes after all of the instruction's bytes are in.** With NOPs after the form, the counter access
    waits for the NOP's fetch to finish, even when its own operand byte is already there.
  - **The data cycle of one instruction follows the opcode fetch of the next.** For example `MOV r,CR01`, k = 0:
    next opcode fetch 0–4, read 4–8, next operand fetch 8–12.
  A simple 1-state latency for bytes taken straight from the bus makes things worse (0 / 32). The 32 traces are the
  data set for revising the queue rules.

## Queue rules (busq.py, rules2.py)
The look-ahead model (`seqmodel.Model`) got the periods right but the cycle positions wrong: only 4 / 32 phase traces
matched. `busq.py` is a state-by-state model instead, and `rules2.py` holds the micro-programs per class. **Result:
32 / 32 phase traces and 83 / 85 older traces match cycle for cycle (fetches and data cycles at the same states);
1639 / 1646 timer periods agree.** The 7 left: 4 PSW-through-sfr forms (`01 6E FE`, `01 9D FE`, `08 7F FE`,
`08 8D FE`), DI / EI (timer 4.88, bus 4), and DBNZ saddr, which is not comparable (its counter changes). The 2 traces
left are OR PSWL,#byte and BTCLR (not comparable).

**Bus unit and queue:**
1. **The bus unit does not look ahead.** When it is idle and the queue (2 bytes) has room, a fetch starts. A pending data
   request goes first.
2. **An instruction's data cycles start only when all of its bytes are in,** 1 state after the last one (decode).
   For a 16-bit address / displacement (`09`, `0A`) it is 2 states (stores 3, fitted on periods).
3. **Bytes needed later stay in the queue** (immediates, a 16-bit address while it is computed) until the data cycles
   are done. The queue is then full, so no prefetch slips in before the data cycle.
4. Together this gives the order seen on the bus: the data cycle of one instruction usually follows the opcode fetch
   of the next. That fetch started in the state the last byte arrived, before the data request (rule 2).
5. **Writes cannot start in the state right after a fetch ends** (external, internal RAM, counter unit). Neither can the
   first cycle of an immediate form. **[note]** Probably a bus turnaround; the traces show the 1-state gap.

**Cycles per memory type:** external R / W 4; internal RAM 2; counter unit PR / PW (>= 3, ends on the 3-state counter
clock, writes 2 states after reads); PSW 1.

**Per class:**
- ALU with a memory destination: R, 1 state, W. A prefetch slips in before the W, which then has the 1-state gap.
- CMP with the external memory operand first: one 1-state cycle after the read.
- saddr,saddr: the source is read first (RAM I2, counter PR3). An exchange writes both operands back
  (XCHW saddrp,CR: PR, I2, I2, PW).
- [saddrp] indirect: the pointer is read from internal RAM first (I2).
- Store through an index mode: W3 and a 1-state cycle in its last state (06 80 3C: 5W 8I 9F).
- BT / BF on saddr / sfr bits (08 forms): one 1-state cycle after the read; taken: 4 states, then the flush.
  BT saddr (70–77): no extra cycle; taken: 8 states, as the relative branches.
- MOV1 PSW bit,CY: one 1-state cycle. CY / PSW-bit forms, SEL, INCW / DECW SP: fetch-bound.
- SP: MOVW SP,… 3 states, MOVW AX,SP 2. Shifts by c > 1: 4 + 3c. MULU 17, DIVUW 25, MULUW 26, DIVUX 48.

Not covered yet: PUSH / POP, CALL forms other than CALL !addr16, RET / RETI, strings, interrupt entry, wait states,
internal-RAM execution (next steps). `rules.py` / `seqmodel.Model` stay as the earlier stage.

## Step 2: queue depth, stack, returns, strings, wait states, interrupts
New repeated-block traces with all 8 AD lines (`fw/itest/step2.py`, `fw/itest/results/step2_2026-11-15/`, raw captures:
the capture set `cpubus_step2_2026-11-15`). Without A12, reads are split into fetches and data reads by following the fetch
address through the batch image (`tracepat.classify`). Summary of `rules2.py` now:

| Data | Agree |
|---|---|
| Older traces (busan_2026-11-14) | 84 / 85 (BTCLR not comparable) |
| Phase traces | 32 / 32 |
| Wait-state traces (m = 1–3) | 12 / 12 |
| Step-2 traces | 11 / 11, timer 10 / 10 |
| Interrupt entry (campaign) | cycle for cycle |
| Timer periods, all forms | 1644 / 1646 (DI / EI: timer 4.88, bus 4) |

**Queue: 3 bytes, the opcode holds its slot until the instruction ends** (`busq.QSIZE = 3`, `HOLD_OP`). This is the
manual's "3-byte instruction prefetch queue". For ordinary instructions it is the same as 2 bytes beyond the opcode.
PUSH / POP lists and the string instructions free the opcode right after decode (`('release',)`). While they run, the
queue then holds the next three bytes (PUSH: the POP's two bytes and the next opcode).

**Wait states:** fetches and external R / W take 4 + m (`busq.M`).

**Taken branches:** the target fetch starts 1 state after the bus is free; a fetch in progress completes and its byte
is dropped. The target is ready 5 states after the last byte for relative branches, and 4 for CALL !addr16 /
BR !addr16 (no displacement to add). So at m = 0 two prefetched bytes are dropped (BR $: 17 states), at m >= 1 one
(3 × (4 + m) + 1). The target fetch goes before pending data cycles: CALL pushes the return address after it.

**Stack and returns:**
- PUSH list: setup 7 states, then bits 7..0 at 4 states each, plus W, 1, W, 3 for each set bit; end 2.
- POP list: setup 5 states (5–8 fit), set bits only (a zero bit costs nothing): R, 1, R, 4 each; end 3.
  **[note]** PUSH steps through all bits, while POP looks like a priority encoder.
- PUSH PSW: 1 state, W, W. POP PSW: R, R.
- RET: R, R, 1 state, branch.
- RETI: R, R (PC), 1 state, R, R (PSW), then 1 state that holds the bus without an ALE pulse (`('bus', 'X', 1)`;
  **[note]** probably the PSW written internally), branch.

**Strings (per byte; the last byte without the trailing states):** MOVBK R, 1, W, 5; MOVM W, 5; XCHM R, W, 6;
XCHBK R, 1, R, W, 1, W, 5. End 3 (XCHM 4). The 5–6 states are the loop step (count, pointers).

**Writes without the 1-state gap after a fetch:** stack pushes (CALL, PUSH, interrupt entry) and string writes. The gap
applies to ALU / MOV stores. **[note]** Pushes and string writes have their data ready early.

**PSW through the sfr address** (`01 … FE`, `08 … FE`): 2-state cycles, as internal RAM, not the 1-state cycles of the
direct PSW forms. Inside them a second ALE pulse often comes half a state later with the same address. This is the same
kind of pulse as the undriven-bus pulse of a waiting counter access.

**Interrupt entry** (`IRQ_ENTRY`): 1 state after the instruction the queue is flushed and prefetch stops. Then the
vector from the internal ROM (3-state internal cycle), PSW pushed high byte first, 2 states, the fetch at the
jump-table entry, and the return address pushed after it.

**Code in internal RAM (observed, not modelled):** each byte is a 3-state internal cycle at its FExx address. Bytes
come in pairs 3 states apart, then about 7 states with a half-state undriven-bus pulse; NOPs average 6.5 states (timer
6.75). The manual says "3 × bytes", without overlap.

Not modelled yet: BRK / BRKCS / CALLT / CALLF / RETCS / RETB, the 09 8x forms, the vector read with TPF = 1 (external
table), code in internal RAM, DI / EI.

## Step 3: the remaining control transfers
Repeated blocks (`fw/itest/step3.py`, `fw/itest/results/step3_2026-11-15/`, the capture set `cpubus_step3_2026-11-15`):
**7 / 7 traces agree in period, 6 / 7 cycle for cycle, 7 / 7 timer pairs.**

- **The next instruction's decode overlaps the last bus cycle of an instruction** (`busq.LASTBUS_OVERLAP`). The
  execution unit goes on once that cycle has started. This makes the two RETI traces consistent: after CALL the pops
  follow the pushes at once, while after BR, which has no data cycle, a prefetch comes first. It changes nothing in the
  earlier data.
- **The target fetch's extra state is the external address setup:** none for an internal-ROM target, none after an
  internal cycle (`LASTEXT_RULE`), none when the target comes from the data bus (CALLT).
- **CALLF !addr11** (into the mask ROM): target 1 state after the last byte. The internal-ROM fetch is a 2-state
  internal cycle with ALE (`IROM_FETCH`); the pushes follow. Open: the model makes one more internal prefetch ALE
  (RET+1) in the state before RET's branch, which the chip does not show (the period agrees).
- **CALLT [addr5]:** it reads its table through the prefetch path: a branch to the table entry, two fetch cycles (8040,
  8041), and a third sequential fetch (8042) that is dropped. Then the branch to the target (no extra state) and the
  pushes after the target fetch (`CALLT_TABLE`).
- **BRK:** a 1-state decode, then the interrupt entry (`IRQ_ENTRY`: flush, vector 3-state internal read, PSW push,
  2 states, jump-table fetch, PC push). **BRK always takes its vector from 003EH, also with CCW.TPF = 1** (the trace
  shows the internal read at 3E). The manual's BRK operation has no TPF term, unlike CALLT's. The emulator and the VHDL
  core used 803EH and are fixed. The result tests could not tell, because both paths ended at the same RETI.
- **BRKCS RBn:** no bus cycles; the bank registers are not on the bus. Target 1 state after the last byte.
- **RETCS !addr16:** see step 4 (the "early refetch" was a misreading; BRKCS frees its opcode).
- **DI / EI:** 4 states, from the 9th consecutive one on 5 (step 4 corrects the step-3 explanation).
- RETB does not exist on this chip (5F is illegal). The 09 8x / 9x forms are not documented; not modelled.

## Step 4: open questions that show more of the implementation
`fw/itest/step4.py` (result dumps, timer, traces), `fw/itest/results/step4_2026-11-15/`,
the capture set `cpubus_step4_2026-11-15`. `rules2.py`: step-4 traces 11 / 12. All earlier data still agree.

**RETCS has no early refetch.** That was a misreading of the step-3 window. With the queue fill varied (BRKCS after
0–3 NOPs or after MULU), the return always lands on the return address. **BRKCS frees its opcode at decode** (like
PUSH, the strings and MULU), so the queue fills with 3 bytes. Then it does about 9–10 states of internal work (PC / PSW
into the bank registers, not on the bus) and branches. RETCS: target 1 state after its last byte, then 1 internal state
(no ALE) after the target fetch.

**MULU / DIVUW / MULUW / DIVUX free their opcode at decode too** (the queue fills with 3 bytes during MULU). This gives
the same MULU-only pattern as before (0F+0 13F+1). Open, 1 state: MULU right after a branch takes 18 states from its
second byte instead of 17. A decode state seems to be hidden behind the previous instruction normally and to show when
the bytes arrive late.

**Interrupt vectors follow CCW.TPF (BRK does not).** With TPF = 1 the vector is read through the prefetch path, like
CALLT's table (`IRQ_ENTRY_TPF1` + `IRQ_VECTOR`): a branch to 8000H + n, low byte, PSW push, high byte, one more
sequential fetch (dropped), target 1 state after the bus is free, PC push. With TPF = 0 the vector is one 3-state
internal read (a 16-bit internal ROM word). Emulator and VHDL core already use 8000H for interrupts with TPF = 1.

**Compare strings** (CMPBKE / NE, CMPME / NE, all 4 elements compared): the same structure as the moving strings with
a read in place of the write: CMPBK R, 1, R, 5; CMPM R, 5; end 3.

**CALL / RET with m = 1:** agrees with the wait-state rules (one prefetch after the return, as at m = 0).

**PSW read through the 01 sfr forms returns the next opcode:** XOR / ADD A,PSWL (01 9D FE / 01 98 FE) with A = 0 give
A = the first byte of the following instruction (00 after NOP, BB before MOV B,#, BA before MOV C,#). The read takes
what is on the internal data bus: the head of the prefetch queue. The PSW is not reachable through this sfr path.
**[note]** The PSW is a CPU register, not an SFR on the peripheral bus. The 01 forms run a peripheral read cycle at
FFFE, and nothing drives the bus but the queue.

**`09 80`–`97` on the plain µPD78312** (MOVW rp,!addr16 / !addr16,rp exist only on the µPD78310A / 312A). Result dumps
and traces: 4 bytes long, one data cycle. Only bits 1–0 count; bit 2 and the direction bit 4 are ignored:

| bits 1–0 | effect |
|---|---|
| 00 | A ← (addr16), a byte read (like 09 F0, MOV A,!addr16) |
| 01 | (addr16) ← A (like 09 F1, MOV !addr16,A) |
| 10 | C ← C − 1, flags unchanged |
| 11 | no visible effect |

**[note]** The plain chip maps this range onto the micro-program entries of the 09 Fx group by these two bits.
Entry 10 looks like a shared count step (C − 1); entry 11 like an empty one. A generic core needs a variant switch
(312 / 312A) for these opcodes.

**DI / EI take 5 states from the 9th one in a row on.** The first 8 consecutive DI take 4 states (fetch-bound), every
further one 5. This holds with 0, 40, 120 and 400 NOPs between the TM0 start and the block. It holds with all request
flags unchanged (EXIF1, STF, TBF pending and masked, TM0 or not). So it is not tied to TM0 or a request: the count of
consecutive DI / EI decides. The step-3 "pending request" explanation is withdrawn; `IRQ_PENDING` just selects
5 states. Mechanism open: something counts 8.

## Step 5: macro service and the DI / EI run
`fw/itest/step5.py`, `fw/itest/results/step5_2026-11-15/`, the capture set `cpubus_step5_2026-11-15`.

**Macro service works as documented** (TMF0 from TM0 with MD0 = 3, TMIC0 = 67H: masked, ISM = 1; channel 7 at FEECH):
- 8-bit, MSP incremented: MM (07) → D108–D10B, MSP D10C, MSC 0.
- 16-bit: three times FF40 / FF41 → D108–D10D, MSP D10E.
- MSP kept: D108 written four times, MSP unchanged.
- memory → SFR: CR01L = the last byte.
- SFR → internal RAM: FE30–FE33.
- With MSC at 0 the masked TMF0 does not interrupt.
- **Neither the emulator nor the VHDL core implements macro service** (MSC stays 4). This is a gap for the generic
  core: the channel layout, the modes and the end-of-count switch to a vectored interrupt are in
  the user manual's macro-service section [M].

**One transfer on the bus** (`rules2.MACRO_SERVICE`, 4 / 4 traces cycle for cycle): it is inserted between two
instructions. There is no flush and no refetch; prefetch resumes after it.

| mode | cycles | states taken |
|---|---|---|
| SFR → external, 8-bit | SFR read I3, W4, 5 held | 12 |
| SFR → external, 16-bit | I3, W4, 2 held, W4, 5 held | 18 |
| external → counter SFR, 8-bit | R4, 1 held, PW (counter clock), 5 held | 13 (with the clock wait) |
| SFR → internal RAM, 8-bit | I3, I2 (visible, saddr path), 5 held | 10 |

The channel itself (MSP / MSC / SFRP at FEE0H–FEFFH, the register-bank area) is never accessed on the bus. The 5 held
states at the end are probably the pointer / count update through the register-file path. **[note]** Register banks
and channels use the register-file port; saddr data uses the internal-RAM bus cycle that shows on ALE. The manual's
counts (12 / 16 internal, 14 + m / 20 + 2m external) are close to these but count differently.

**DI / EI: what counts to 8** (fetch spacing in the traces):
- Only DI / EI directly in a row count. DI × 32, EI × 32 and (DI, EI) × 16 all slow down from the 10th fetch on: every
  further cycle takes 5 states, and the extra state is idle (no ALE, no strobe).
- One other instruction in between resets it: (DI, NOP) × 16 and (DI, NOP × 3) × 8 stay at 4.
- 8 NOPs before the run do not count (still the 9th DI). SET1 CY × 32 stays at 4.
- Clearing the request flags changes nothing (TBF sets itself again; it is periodic).
- After a slow run, the next ~4 fetches are still at 5 states, then normal.
- **[note]** DI / EI write PSW.IE, and the manual's priority scan restarts when IE is set. Some interrupt-controller
  activity that builds up over 8 back-to-back IE writes and then takes one bus state per cycle would fit. Not resolved.
  In the model, `IRQ_PENDING` selects the slow form.

## Step 6: mixed code, from the whole captures
The whole-capture comparison (`hdl/upd78312/tools/cmp_bus.py`, emulator cycle mode) left about 8 places per capture
where instruction pairs in the shared harness were 1 state off or a data cycle and a fetch were swapped. No new
captures; the rules below come from the existing ones (`cmp_bus.py --show SET N LO HI` puts emulator instructions,
emulator cycles and chip lines side by side).

**Two queue rules replace the fitted ends** (`busq.FREE_LATE`, `busq.FREE_AT_CYCLE`):
1. **The bus unit sees a freed slot one state later.** The pairs all had the same shape: an instruction that ran with
   a full queue (PUSH, a string), then one whose bytes were waiting. The chip started that instruction's data cycle
   where the model started a fetch. With the slot visible one state later, the data request (1 state after the bytes
   are taken) meets the freed slot and goes first. A byte that arrives and is used in the same state never counts,
   so fetch-bound code is unchanged. MULU ; BRKCS showed the same from the other side ("MULU takes 18 after a
   branch"): MULU is 17 in both cases, the fetch after it starts one state later.
2. **Kept operand bytes leave the queue when the first data cycle starts** (not when the instruction ends). Needed
   once slots are seen late: the forms with a 16-bit address and a 1-state last cycle were 1 state long otherwise.
   The trailing `take 0` of the immediate forms is gone.

**Constants that had been fitted as sums, now separate:**
- PUSH: opcode (slot freed), 2 states, list byte, 6 states, the bits, 1 state. POP: opcode, 1 state, list byte,
  5 states, the bits, 2 states. In the PUSH ; POP blocks both bytes wait in the queue (8 / 6 states to the first
  bit); alone, the list byte comes late and the first bit is 6 states after it (PUSH; twice in every capture).
- The list scan stops after the last set bit in both directions (campaign: PUSH 04 alone ends right after its
  pushes). POP pays 4 states for each zero bit below the first set one (campaign: POP 08, POPU 02; the old "a zero
  bit costs nothing" was the stop after the last set bit). POPU needs 3 states more than this gives (one capture).
- String end 2 instead of 3 (XCHM 3 instead of 4).
- RETI frees its opcode: after PUSH a prefetch runs between its PC pops and PSW pops.
- The 16-bit address stores keep their 3 address states (fitted on periods, as before).

**Withdrawn:** "PUSH setup 7 / POP setup 5, end 2 / 3" (sums only); "a zero bit costs nothing in POP"; "a timer-unit
read ends one state before the write phase" and "5 of 42 first TM0 reads end early" (see below).

**Counter- and timer-unit clocks are one chain.** In one capture (marker time): counter reads end at 1 mod 3, counter
writes at 0 mod 3, timer-unit reads and writes at 1 mod 6. The earlier fit had the timer read one state before the
write and a free phase between the clocks; that fitted the test blocks and put the error into one counter-unit
write of the harness (5 states on the chip, 4 in the model). TM0 counts on the same clock: value read =
MD0 − (read end − write end) / 6 + 1, exact for both reads of all 42 harness captures. The emulator's cycle mode
counts TM0 this way (`--clk-phase` = the phase at reset, 0–5; `cmp_bus.py` tries them per capture).

**DI / EI run:** not "from the 9th on". The 8th and every further DI / EI in a row delays the bus cycles that would
start 8 to 16 states after it by one state. This gives the start (8 states after the 8th), the tail (the last window
ends 16 states after the last DI), and the two slow cycles after a run of exactly 8 (step-3 capture), which the old
rule did not have. `('slow', 8, 16)` in the model.

**MM:** a new wait count applies to the cycles that start after the cycle writing MM has ended.

**Not modelled, measured in the CPU bench requests:** code in internal RAM (fetch bursts; five captures
do not fix the structure), sequential fetches in the mask ROM, RET with a full queue, the POP scan details.

## Step 7: the bench requests on the chip
`fw/itest/bench.py` / `bench.sh` (251 captures, sets q1 … q13 in `build/itest/bq/`, raw in
the capture set `cpubus_bench_2026-11-16`), each test dry-run in the emulator first, every capture with the probe check of
`model/tools/cpubus.py` (bytes read at consecutive addresses = the loaded image, bit by bit; no two channels alike;
marker write found). What changed in the model:

**Execution times exist and show when the queue is full.** After MULU the queue holds 3 bytes; what follows then runs
at the execution unit's speed, not the bus's:
- one-byte instructions without a bus cycle: 3 states (NOP measured exactly, 11 others 4 or less), slot freed at
  the start;
- **DI / EI: 5 states.** Fetches take 4, so in a run the queue fills after 8 of them and each further fetch waits.
  That is the whole "DI / EI run" effect; the slow window of step 6 and the "counts 8" of step 5 are withdrawn.
  The model has no special rule and all 22 DI / EI captures agree;
- waiting bytes are taken one per state, a byte that has just come in costs 1 state (`stake`, `fresh`); then the
  address states of the class (table in the spec, §4.1). Register-indirect and bit forms, PUSH PSW and CALLF free
  their opcode at the start;
- the next instruction starts 1 state before a write cycle ends (it was "1 state after it starts"); a
  register-indirect read ends the instruction when it ends; BT saddr computes its target while the read runs.

**Stack lists:** POP and POPU are the same, 5 + 4 × (bit number) states from the list byte to the first pop, zero bits
between set bits cost 4 too (PUSH likewise). The "3 extra states of POPU" of step 6 were a prefetch in the way.
**RET frees its opcode** (a prefetch after its pops when the queue was full).

**A data request made in the very state a fetch ends does not stop the next fetch** when the queue has room, unless
the execution unit had been waiting for that byte (POP's first read after NOP and at m = 1). One capture (XCHM at
m = 2) says the opposite; open.

**Timer unit:** TMCn accesses need 3 states (MDn / TMn 5). TM1 as TM0. fCLK/128 is a free-running divider.
**Interrupts:** a vectored request is acknowledged at the end of the instruction in which it is raised (23 captures,
no scan delay). Macro service is not: 1 held state + 3 states, then the transfer, and it is accepted only at scan
points (fitted, `Cpu::ms_ready`; 3 of 12 captures exact).

**Mask ROM:** sequential internal fetches are not on the bus (only a branch target shows an ALE). **Compare strings**
ending on their condition after the 2nd or a later element end 1 state earlier. **Indexed stores** are a plain 4-state write (the "I1" of the first traces was an ALE pulse off the
grid); the 1-byte ones have 1 held state before.

**Withdrawn:** the DI / EI slow window; POPU + 3; "W3 + I1"; "the next decode starts 1 state after the last cycle
starts" for writes; interrupt acknowledge "12 states after the request" (that was the 3-state TMC0 write).

**Not modelled, data captured:** code in internal RAM (bursts), execution time in the mask ROM.

## Step 8: internal RAM, mask ROM, reset, priority scan (overnight session)
New bench sets (`fw/itest/bench.py`: q6b, q6c, q6d, q5b, q13b, q13c, q16; 404 captures, all with the probe check) and
24 captures from the rising edge of /RESET (`cpubus.py reset`, wiring w16 = w15 + /RESET on D11). Raw data:
the capture set `cpubus_bench_2026-11-17`.

**Code in internal RAM is fetched on request only** (spec §3.5). What the five blocks of step 6 and the 24 of step 7
could not separate, 170 more blocks did: every class with 0 / 1 / 2 / 3 NOPs in front (the burst boundary at each
place inside the instruction), data cycles to internal RAM, SFR and external memory, branches taken and not taken,
calls inside internal RAM and into the ROM.
- A fetch starts one state after the execution unit asks for bytes that are not in the queue, 3 states per byte; the
  burst lasts while the request lasts and one byte longer (the bus unit's one-state lag); the execution unit stands
  still meanwhile. Request = the next opcode (1 byte) or the rest of the instruction (all at once).
- A branch target gets a 2-state cycle that delivers nothing.
- The classes' own times show (table in the spec). `busq.py` has the mode (`Sim(..., iram=True)`, steps `until` and
  `meta`), `rules2.ram_program()` the measured classes, `rules2.py` step 8 checks 27 one-instruction blocks cycle by
  cycle: 27 / 27. The emulator (`busq.h`: `ram_start()`, the need flag; `cpu78k3_cycle.cpp`) agrees with 188 of the
  194 captures in every cycle; the other 6 differ only in a copied value.

**Withdrawn:** "the gap after a burst is the execution time + 1" (it is the request lag); "a burst is 3 bytes when
the last operand bytes complete an instruction" (it is 3 when 2 bytes were asked for); "MOV A,[HL] reads twice"
(two instructions); the idea that fetch and execution share the bus in a way that lets the bus unit refill when the
execution unit *stalls* is right, but the execution unit also stands still for the extra byte.

**Mask ROM** (spec §3.6). The step-7 guess "the fetches run beside the pushes" is withdrawn. With the execution times
from the internal-RAM blocks (the same routines copied there, q6d): the ROM's sequential fetches wait for data
cycles, the first one after them takes 2 states, the following ones 1 state each; a data cycle or a target fetch does
not wait for one. 34 of 35 captures agree (27 routines). Two rules are fitted on few captures and marked [F].

**Execution times that external code hides** (in both regions the same): one-byte register forms 3 states, XCH A,r 4;
register,#immediate 3 (ADDW AX,#word 4); register,register 3 (XCH r,r and ADDW / SUBW rp,rp 4, XCHW 5); shifts
4 + 3c also for c = 1; SEL 4; MULU 17 with its second byte one state after the first.

**Two rules for external code came out of the same data:**
- An instruction of 4 or more bytes frees its first byte's queue slot when it is taken (the second byte's slot lasts
  to the end). After a full queue the fetch of the fourth byte starts 1 state earlier: `DI` × 12 ; `MOV A,!addr16`
  (the open single case of step 7) and `MOVBK` ; `MOVW sfrp,#word`.
- RETI: the next instruction starts 4 states later than after RET (seen in internal RAM; behind an external target
  fetch it does not show).

**Priority scan** (spec §8.2, §8.4; bench request 13). The "16-state scan" of step 7 is the manual's priority scan,
and it is not special to macro service. With the request flag written by software at each priority (a request at a
known state) and instruction ends 3 states apart (shifts by 1 … 7): the scan passes level L 2 + 2L states after the
write to the interrupt control register, and a request it has passed is served in place of the next instruction.
The transfer's head is 1 state, 1 held state, 2 states; its tail 4 states with the bus free. What looked like "1 held
+ 3" and "5 held" in step 7 were transfers that stood in front of an instruction whose bytes filled the queue.
Timer requests: the scan goes round every 16 states; fitted: a pass 6 states or more after the request, a restart
when a transfer ends. `Cpu::request_irq`'s "a request during its own transfer is lost" never fired (the variable was
never set); the bench shows a request in the transfer's last states is kept, so the code is gone.

**Withdrawn:** the scan points "15 states after a restart, then 35 + 16k" and "the request must be 6–7 states old" as
a lattice (they are the scan round, the restart and one fitted age); "a vectored request needs no scan" (it needs
one pass after a restart); "1 held + 3 states" and "5 held states".

**Single cases closed:** `DI` × 12 ; `MOV A,!addr16` (the 4-byte rule above); XCHM at m = 2 (the next element of a
string is asked for one state before it can start, so it wins against a fetch ending then); the TPF = 1 entry by a
software request (the scan). **Found on the way:** `MOVW SP,#word` keeps its immediate in the queue; shifts are
counted from their second byte (the earlier "4 + 3c from the opcode, count byte last" gave the same block periods)
and free their opcode's slot when the opcode is taken, not with the count byte (the shifts by 1 behind a transfer);
UDC1 runs on the counter clock.

**Reset** (bench request 8): the first fetch at 2000H comes 28 states after /RESET rises. The 3-state counter clock
runs through reset, the divide-by-2 behind it and the fCLK/128 divider are cleared: 3 possible phases of the 6-state
chain instead of 6. Refresh pulses are on after reset (RFM = 10H) and stretch bus cycles; not modelled.

## Opcode map and control
The manual's block diagram shows a **micro sequencer with a micro ROM** behind the instruction queue
[M p.35]. The question for the model is how an opcode selects its micro-program.

**Chip data, ALU groups** (timer periods of the forms with RAM / external operands): within every ALU group the
3 low opcode bits (ADD ADDC SUB SUBC AND XOR OR CMP) do not change the timing, with one exception. CMP with a memory
destination skips the write back:

| Group | ADD … OR | CMP |
|---|---|---|
| 88–8F r,r1 / A8–AF A,#byte | 8 | 8 |
| 06 08–4F A,mem (register destination) | 15.9 | 15.9 |
| 06 88–CF mem,A | 21 | 17 (one W4 cycle less) |
| 0A 88–BF [base+disp16],A | 27 | 23 |
| 68–6F saddr,#byte | 17 | 15 |

So the operation field most likely goes straight to the ALU. The micro-program is chosen by the other bits (mode,
direction) and has one conditional step, the write, suppressed for operation 7. In the `06` / `0A` pages the second
byte reads `d mmm 1 ooo`: d = direction (A,mem / mem,A), mmm = memory mode, ooo = operation.

**Manual state table** (`opmap.py`, `opmap_2026-11-15.txt`): grouping all opcodes by their state / idle numbers gives
96 classes over all pages, covered by 155 opcode bit patterns. Large classes are single patterns (branches 10000xxx,
BT saddr 01110xxx, CALLT 111xxxxx, ALU A,saddr 10011xxx). The 70-opcode class of 1-byte register forms needs 11.
**[note]** That fits entry points taken from a few opcode bits plus some irregular mapping. It does not tell a decoding
PLA in front of the micro ROM from a direct mapping.

**Queue depth.** The manual's "3-byte instruction prefetch queue" and the measured "2 bytes beyond the executing
instruction" describe the same three byte latches if the byte being decoded counts as a queue entry. MULU / DIVUW / MULUW
/ DIVUX keep their second byte and hold one prefetched byte (bus idle until the end), which is 3 bytes in total. The
traces do not separate the two views; for the VHDL it is 3 byte registers either way.

## Next
1. **Forms with data cycles.** The traces show their order and type: external R / W, and internal I cycles with the
   address of SFRs and saddr; register accesses are not on the bus.
   - The lengths of the internal cycles (2–5 states, the counter-unit penalty) still have to be pinned down.
   - Each copy's data cycle lies inside the next copy's fetches. This needs the full cycle pattern in the check, not
     only the fetches.
2. Shifts / rotates by n, PUSH / POP lists, strings, RET / RETI from the single-execution traces. Wait states (m = 1–3)
   and internal-RAM execution from the campaign traces.
3. The 1681 timer-measured forms as a wide check of the periods.
4. Port to VHDL. The execution engine of `upd78k3_core.vhd` becomes a bus unit with the queue and a micro-program per
   class. The VHDL writes the same cycle trace, so `seqmodel.py` and the captures check it too.
