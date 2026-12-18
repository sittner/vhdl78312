<!-- Copyright (C) 2026 Sascha Ittner -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# µPD78312: the CPU inside

One document for the engineer who has NEC's user manual beside it. The manual describes the chip from the pins
and from the program; this document adds what the manual does not have: the blocks inside, the two clock phases,
the micro-program, the bus unit and the prefetch queue. Where neither the manual nor a measurement settles a point, the
text says so and names what the core does; the record of those decisions is `docs/upd78312/open-questions.md`.

**Source tags.** Every statement carries one.

| Tag | Meaning |
|---|---|
| `[M p.N]` | NEC user manual IEU-1265D (the µPD78312A user's manual, as a scanned PDF), PDF page N (the printed page in parentheses where it helps) |
| `[DS p.N]` | NEC's data sheet of the µPD78310A / µPD78312A, page N |
| `[C: x]` | measured on the chip: `check-machine x` is a line of the check `check-machine` (its make target is not part of this repository), `check-periph-parts x` a line of `make check-periph-parts` (both listed in `check-lines.md`; each compares stored captures of the chip's pins with the rule stated); a bare name (`q41`) is a stored capture set; "reset capture" is the capture of the pins from /RESET |
| `[C: function tests]` | the 3 692 result blocks of the ordinary instructions in `check-machine func`, all equal to the chip's. The line runs 3 708 blocks: the other 16 are the tests of the undefined encodings 09 80 to 09 83, of which 15 are equal and one differs (the line's 3 707 / 3 708) |
| `[U]` | the micro-program rows of the appendix (chapter 4) reproduce it and the captures check it: a state count, a bus cycle and its place, a result. Also a count of the appendix itself, with its file named |
| `[A]` | a model assumption: a structural rule the rows were built under and the generator enforces (one transfer per state, one register-file access per state, the tail and the like). The captures are reproduced under it, which shows that the rule is sufficient, not that the chip has it. Such a rule is still the blueprint for the core: it is sufficient, measured to be sufficient, and cheap; a VHDL core may depart from one if the captures still pass. An `[A]` is not an open question |
| `[L]` | follows from the facts named beside it, with the reasoning in half a sentence; where one of them is an `[A]`, that is said ("given ... `[A]`") |

**Words.** A **state** is one period of the internal system clock fCLK; a micro-word's state runs from the edge at
which a cycle's address changes to the next such edge (2.2). **S** is that edge, a state's start; **H** is the edge
in its middle; **phase 1** is S to H, **phase 2** is H to S. A bus cycle's first state (T1, "state 0") is the state
of the word that starts it; T1 ... T4 are the states of an external cycle. State counts are the captures' (from
ALE's fall to ALE's fall: the same numbers, 2.2). A **word** is a micro-word, a **row** the words of one
instruction or entry.

Chapters 1 to 6 describe the chip. Chapter 7 describes the core where it differs; nothing in chapters 1 to
6 is about the core.

---

## 1. Overview

### 1.1 The block diagram, completed

The manual's block diagram [M p.35 (1-16)] draws: BUS CONTROL (A8 - A15, AD0 - AD7, ALE, /RD, /WR, /RFSH, /EA),
SYSTEM CONTROL (X1, X2, /RESET), INTERNAL ROM 8K BYTE, INSTRUCTION QUEUE, MICRO SEQUENCER / MICRO ROM, SPC, and
the CPU block: a 16-bit bus drawn as a ring around ALU, TA, TB, BOOLEAN PROCESSOR, PC / PSW / SP and INTERNAL
RAM 256 BYTE (general registers, macro service channels); below it the peripheral bus with the peripherals.
Completed by what was found (the added parts in capitals with a star):

```
        A8-A15  AD0-AD7  ALE /RD /WR /RFSH /EA                 X1 X2 /RESET
       +------------------------------------------+       +------------------+
       | BUS CONTROL (3.1)                         |       | SYSTEM CONTROL   |
       |  cycle in hand, wait states, refresh      |       | clock select,    |
       |  PIN LATCH*   AD* (address)  DO* (write)  |       | HLT / STP F/Fs,  |
       +---+-------------+--------------+----------+       | reset sequence   |
   address |  fetched    |  read data   |                  +------------------+
   path 16 |  bytes 8    |  D*          |
       ^   |             v              |        INTERNAL ROM 8K (fetched by its own rule, 3.1.5)
       |   |    QUEUE: pin latch + 2 latches = 3 bytes
      SPC  |             | opcode and operand bytes
       ^   |             v
       |   |    DECODE* -> MICRO SEQUENCER / MICRO ROM (3.2): one micro-word per state
       |   |             |          OPERAND FORMER* (3.3): operands from the instruction's bytes
       |   |             v controls
   +---+---+-------------+---------------------------------------------------------------+
   | 16-bit RING: one transfer per state, one source, any number of sinks (3.4)          |
   |   TA, TB -> ALU (16 bit, one pass per state) -> L*      BOOLEAN PROCESSOR + BP*     |
   |   PC    PSW    SP (COUNTS BY ITSELF*)    ZL* CO* T* N* RBL* (conditions, counters)  |
   |   MD* step unit with Q* (multiply / divide)                                          |
   |   INTERNAL RAM 256 bytes = register file, ONE ACCESS PER STATE* (3.5)                |
   +--------------------------------------+-----------------------------------------------+
                                          | peripheral bus (SFR cycles)
   +----------------+---------+-----------+----+---------+--------+-------+-------------+
   | INTERRUPT      | timer   | count unit /   | PWM     | serial | A/D   | ports /     |
   | CONTROLLER     | unit    | capture unit   |         |        |       | real-time   |
   | SCAN COUNTER*  |         |                |         |        |       | output port |
   +----------------+---------+----------------+---------+--------+-------+-------------+
         ^ request flags                 CLOCK CHAIN* (fCLK/3, /6, /12) and time base TBC0-19 to all
```

What the drawing itself shows and the text relies on [M p.35]: TA and TB take their input from the ring and leave
only through the ALU; the ALU's output goes to a bar that feeds the ring and, beside a second input straight from
the ring, the 16-bit address path to SPC, BUS CONTROL and the ROM's address; the RAM has one double-headed
connection to the ring; the queue's output goes to the micro sequencer with a branch into the ring and has no
line to the address path; no shifter and no multiply / divide unit is drawn.

### 1.2 What was added to the drawing, and on what ground

Each part is marked **forced** (no design without it meets the measured counts and results) or **chosen** (one
design that meets them). A part that is forced only under an `[A]` rule is marked chosen, and the rule is named.

| Added part | | Ground |
|---|---|---|
| L, the ALU's result latch | chosen | a result is usable on the ring from the state after its pass [A]; the bar behind the ALU in [M p.35]. TA and TB holding the ALU's inputs would do as well |
| AD (address), DO (write data) of the bus unit | forced | [L]: the pins hold a cycle's address and write data through states in which the next word already runs (3.1.1) [U; C: check-machine stored], and a push writes one word in two cycles [U] |
| D (read data) of the bus unit | chosen | [L] given the tail [A]: the rows use read data in words behind the data state (3.2.2) |
| the queue as a pin latch and two queue latches | chosen | three bytes are the manual's [M p.280]; the split is [L] from the timing: 3.1.3 |
| decode and operand former | chosen | [L]: a row is chosen from one or two opcode bytes, and every operand is a fixed function of the instruction's bytes (3.2, 3.3). The functions are needed; the boundary between the two blocks is this document's |
| BP, the Boolean processor's byte latch | chosen | the block is drawn [M p.35]; that it holds the byte and changes it without an ALU pass is [A]. `SET1 saddr.bit` writes in the state behind its read's data state [U], which an ALU pass gives as well (DBNZ saddr) |
| SP's own counter | chosen | forced under one transfer and one pass per state [A]: [L] PUSH PSW has five states [C: check-machine stored]; with SP through the ALU it needs six (3.4.6) |
| ZL, CO, T (conditions), N (list counter) | chosen | [L] from the order of the passes in the rows [A]: 3.2.4 |
| RBL (bank latch) | forced | an instruction that changes the bank finishes in the old one, its tail in the new one [C: function tests] (3.4.5) |
| MD with Q | chosen | forced under one ALU pass per state [A] and an ALU without a shifter [M p.35]: the multiply / divide state counts [C] cannot be met otherwise (3.4.8) |
| the scan counter | forced | named in the text [M p.186], not drawn; its counting is measured (3.6.1) |
| the clock chain | forced | one free-running divider gives the count unit's and the timer unit's clock edges [C: check-machine time] (2.4) |

### 1.3 The buses inside

- **The ring** ("16" in [M p.35]): in every state at most one transfer: one source, any number of sinks; a
  register-file access is such a transfer [A: no word has two; `make ucode` stops otherwise].
- **The address path**: from the ring or from the ALU's output into AD and into SPC [M p.35: the bar with two
  inputs], from there to the pins and to the internal ROM's address.
- **The fetch path**: pins or internal ROM or internal RAM into the queue (8 bits); from the queue to the decode
  and, as operand bytes, into the ring [M p.35].
- **The peripheral bus**: carries every SFR cycle. NEC's text uses the same word for the bus the opcode fetches
  use: "The OP code is fetched via a peripheral bus which accesses the on-chip hardware" [M p.280 (10-33)]:
  fetches and data cycles share one bus unit and run one at a time [C: check-machine stored, round].

### 1.4 What the manual covers and what this document adds

| Subject | Manual | This document |
|---|---|---|
| Instruction set, addressing, flags, encodings | chapters 9, 10; [DS] | not repeated |
| State counts per instruction | Table 10.1 [M p.255 - 279], an estimate formula [M p.280 - 284] | the chip's own counts as rows (chapter 4); 43 rows differ from Table 10.1 [C: check-machine manual] |
| Bus timing at the pins | chapter 11 [M p.489 - 496] | the same in half-states, and the internal cycles (chapter 5) |
| Blocks inside, phases, queue, micro-program | the block diagram and "3-byte instruction prefetch queue" only | chapters 2 to 4 |
| Interrupt acknowledge, scan, macro service, context switching | chapter 5 [M p.182 - 209] | the states in which each step acts (3.6 to 3.8) |
| Standby, reset | chapters 6, 7 [M p.210 - 224] | the same in states (3.9, 3.10) |
| Peripherals | chapter 4 | only the rules beyond the manual (chapter 6) |

---

## 2. Clock, state and the two phases

### 2.1 The clocks

- **fXX** is the oscillator (X1, X2). **fCLK** = fXX / 2 with STBC's CK1 = 0, fXX / 8 with CK1 = 1; /RESET sets
  CK1 = 1 [M p.95, p.211]. The selector is drawn as "1/2", then direct or through "1/4" [M p.212, Figure 6-2].
- The clock that leaves the selector feeds the peripherals directly ("PERIPHERAL CLK") and the CPU through a gate
  ("CPU CLK") that the standby flip-flops close [M p.212]. In HALT the CPU clock stands and the peripheral clock
  runs; in STOP the oscillator stands [M p.216].
- A write that changes CK1 acts inside the write cycle. From fXX / 8 to fXX / 2: the cycle's second state (T2)
  starts with the old length; from ALE's fall in T2 to the next cycle's address there are 7 oscillator periods,
  to the next fetch's ALE fall 10, and every later state has the new length [C: check-machine reset; reset
  capture, warm and cold]. T2 keeps its 8 periods and the state behind it, the first that is shorter, lasts 3
  (2 in its first half, 1 in its second): how the 7 periods divide is not seen at the pins (chapter 8). Counted
  from ALE's fall, as the older documents count, the same is one state of 6 periods (4 + 2). The other direction,
  fXX / 2 to fXX / 8, was not measured.

### 2.2 The state and its two phases

**The two edges of a state.** The older documents (the records in `open-questions.md` among them) count a state
from ALE's fall and call that edge B, the other M. This document counts from the address edge:

| Edge | There | Here | What happens on it |
|---|---|---|---|
| the edge at which a cycle's address changes; CLK's rise in [M p.496] | M | **S**, a state's start | the address changes on AD0 - 7 and A8 - 15 (start of T1 or of the doubled first state); /RD and /WR fall (start of T3); write data go out (start of T3) and end (end of the last state); the pass's results load (L, the flags, ZL, CO, T, BP); SP, N and PC count; the next micro-word; the queue latches and the cycle's state count |
| the edge in a state's middle; CLK's fall in [M p.496] | B | **H**, a state's middle | ALE rises (middle of T1) and falls (middle of T2); /RD and /WR rise (middle of the last state); the read data are taken (the pin latch closes); the transfer's sinks load (TA, TB, AD, AS, DO, D, a write into the register file) |

- "The internal processor clock is two-phase, and thus machine states are executed at a rate of 6 MHz. The
  shortest instructions require three states" [DS p.1]. One state is one fCLK period: 166.7 ns at 6 MHz [M p.282].
- **One micro-word per state** [A]. A word that cannot run (a byte is missing, the bus is in use) stands for whole
  states [U; C: check-machine stored, round].
- **Phase 1 is the transfer, phase 2 the ALU pass and the bit operation** [A]. A value transferred in a state
  passes the ALU in the same state; the pass's result is on the ring from the next state [A; what is measured,
  U: `row 2 ALU R8,saddr` reads, adds and ends in the read cycle's data state; C: check-machine stored]. For the
  Boolean processor the same order holds: the byte read in a data state is changed in that state and written by
  the next word [A; U: `SET1 saddr.bit` writes in the state behind the data state].
- **Every pin edge lies on a half-state edge** (S or H), none between [C: reset capture, at both clock rates;
  M p.495 - 496: every bus time is a multiple of 0.5 T]. Chapter 5 has the edges per cycle kind.
- **A word's state runs from S to S**, the manual's CLK period [M p.496]: taken on the evidence of
  two searches of the stored captures, not measured (`open-questions.md`, question 2). A cycle's address is on
  the pins from the S at the start of T1 for every kind of cycle, from the S of the doubled first state where
  there is one (3.1.2) [C: reset capture; the 125 + 6 cases of `open-questions.md` question 2; M p.495: tSAL = 1.5 T - 100]: the bus
  unit switches the pins to AD (or to the operand former's address) at that S. Where the first word itself
  transfers the address into AD, the address is that word's own phase-1 transfer, out from the start of the phase
  because AD is a latch transparent in phase 1 [L given this reading]. A push's word `SP>AD Wa(AD,H) sp-`: SP's
  value is on the pins from the word's S, ALE rises at its H, and SP counts at the S that ends the word [U: the
  push rows; L given this reading].
- **Read data** are taken at /RD's rise, the H in the middle of the data state (`Rd`): the pin latch is
  transparent in phase 1 of that state and closes at H, so the `Rd` word's own transfer carries the byte from the
  pins to its sinks, which load at the same H [L given this reading and the transfer in phase 1, A]; D holds it
  from there (3.1.2).
- A time counted from ALE's fall, as in the older documents, is 1.5 states less than counted from the S at the
  start of T1 (chapter 5); state counts, rows and results do not depend on the counting [L].

### 2.3 Which kind of register loads in which phase

The phases of the registers are not documented and cannot be seen at the pins; this table is what follows from
2.2 and from the pin edges, with the reasoning per kind. All of it is [L] on the reading of 2.2 (a word's state
is S to S). Forced and chosen as in 1.2, here for the edge: forced where the pins or a measured count fix it.

| Kind of register | Loads at | Members | | Reasoning |
|---|---|---|---|---|
| sinks of the transfer that feed the pass | H (end of phase 1) | TA, TB | forced | transfer and pass lie in one state, in this order: `ALU R8,saddr` ends in its read's data state [U; C: check-machine stored] |
| other sinks only the transfer writes | H | DO, AS, D, a write into the register file | chosen | they are transfer sinks; nothing needs them earlier than the next state, so S would do |
| results of the pass | S (end of phase 2) | L; the PSW's flags; ZL, CO, T; BP's changed byte | forced | behind the pass and usable from the next state (2.2) |
| counters that count "at the end of the state" | S | SP, N, PC's count of the bytes taken | chosen | SP is a ring source with its old value in the word that counts it [A: `SP>AD Ra(AD) sp+`] |
| registers written by a transfer in some words and by the pass in others | H or S, not known which for the transfer | PSW, SP, BP, Q, AD, PC, SPC | chosen | the value is the same: the ring holds one source for the whole state (chapter 8). AD passes its input on while open: the address is on the pins from S (2.2) |
| the micro-word and the micro-program counter | S | sequencer | chosen | one word per state [A] (2.2) |
| the pin latch | transparent in phase 1 of the data state, closes at its H | bus unit | forced | read data are taken where /RD rises [M p.496; C: reset capture]; that the `Rd` word's transfer carries them through the open latch is [L] given 2.2 |
| the queue latches, the cycle's state count, refresh request | S | bus unit | chosen | their effects are seen in whole states [C: check-machine stored]; ALE's edges at H follow the cycle's state by half a state [L] |
| the address at the pins | S at the start of T1 (or of the doubled first state) | bus unit | forced | measured (2.2, 5.1) |
| ALE | rises at H of T1 (of the doubled first state), falls at H of T2 | pins | forced | measured (chapter 5) |
| /RD, /WR | fall at S at the start of T3, rise at H of the cycle's last state | pins | forced | measured (chapter 5) |
| the interrupt controller's flags, scan counter, ISPR | S | 3.6 | chosen | every rule of the controller is a matter of whole states [C: check-machine irq]; the edge inside the state cannot be seen |
| the clock selector | oscillator periods | system control | forced | it makes the phases; the state behind the write that changes CK1 has 3 oscillator periods [C: check-machine reset] (2.1) |

**The register file** has one access per state, a read or a write, of a byte or of a register pair
[A: no word names two file registers]. A read is the transfer's source, a write a transfer's sink, so the access
is phase 1 [L given one transfer per state, A]. A bus cycle to the internal RAM uses the same port in its data
state [A: no word in a data state to internal RAM names a file register]. Whether the chip's RAM could do more
than one access per state is not known and is never needed (chapter 8).

### 2.4 The clock chain and the time base

- **The clock chain**: one free-running divider gives an edge every 3 states (the count unit's clock, fCLK / 3)
  and every second of those, every 6 states (the timer unit's and the A/D sequencer's clock, fCLK / 6); one more
  divider by two behind the 6-state edges gives the one-shot timer's fCLK / 12 [C: check-machine time;
  check-periph-parts A13, A28; M p.97, p.131 for the rates]. Bus cycles to the count unit's and the timer unit's
  registers end on their unit's edge (3.1.2). Which stages /RESET clears is not known; the core's choice is in chapter 7.
- **The time base counter** TBC0 - 19: 20 bits counting fCLK, cleared by /RESET only, never stopped [M p.174]. Its
  taps clock the refresh request (TBC3 - 6), the watchdog (TBC6 / 8 / 10 / 12), the PWM (TBC7 / 9 / 11 / 15), the
  timers' fCLK / 128 (TBC6's fall), the serial interface's clock selector (TBC0 - 6), the capture latch
  (TBC2 - 17 or 4 - 19) and TBF (TBC9 / 12 / 15 / 19) [M p.121, p.155, p.174, p.176, p.237;
  C: check-periph-parts A2, A4, A13, A22, A24, B8].
- Chain and time base are on the peripheral clock: they run in HALT and stand in STOP [M p.216]. In the
  oscillator's wait after STOP the time base counts (the watchdog times the wait, 3.9) and the timer unit's clock
  does not: it returns with the CPU clock [C: check-periph-parts A6: TM1 counted the same in two waits of different length].

---

## 3. The blocks

Every block in the same form: what it does, its registers (name, width, phase by 2.3), its inputs and outputs,
its rules.

### 3.1 Bus unit and prefetch queue

**What it does.** Runs every bus cycle, one at a time: the data cycles the micro-word asks for, the fetches that
fill the queue, the refresh cycle. Holds the queue and hands its bytes to the decode and the operand former.

**Registers.**

| Register | Bits | Phase | Holds |
|---|---|---|---|
| SPC ("slave program counter" [DS]) | 16 | S | the address of the next byte to fetch; loaded from the ring or the ALU's output at a branch [M p.35], counted per fetch |
| AD | 16 | H or S (2.3); a transfer passes through in phase 1 | the address of a data cycle, from the ring or the ALU's output |
| AS | 8 | H | the low byte of an sfr address FFxxH (macro service: the channel's SFRP) |
| DO | 16 | H | write data; a push writes its high byte, then its low byte |
| D | 16 | H | read data of the last read cycle |
| pin latch | 8 | open in phase 1 of the data state, closes at its H | the byte an external cycle read |
| queue latches | 2 x 8 | S | fetched bytes behind the pin latch |
| the cycle in hand: kind, state count | — | S | which cycle runs and its state |
| wait states m | 2 | S | MM bits 5 - 4, as they act (3.1.2) |
| refresh request | 1 | S | 3.1.6 |
| "no fetch" | 1 | S | set by a word marked `stop`, cleared by the branch word |
| internal-ROM fetch state | a few bits | S | 3.1.5 |

**Inputs:** the micro-word's bus field (chapter 4: `Ra`, `Rd`, `Wa`, `J`, `Jf`, `j`, `jt`, `dbl`, `ack`), the
operand former's addresses (saddr, sfr, !addr16, the bit's byte), MM, RFM, the time base's tap, the standby state.
**Outputs:** the pins; D; the queue's bytes with "there"; "the bus is in use".

#### 3.1.1 The cycle kinds and their lengths

| Cycle | States | At the pins |
|---|---|---|
| external (fetch, read, write), address 2000H - FDFFH and what MM maps out | 4 + m | ALE, /RD or /WR |
| a 16-bit data access to external memory (a vector with /EA low: the reset's, an entry's, BRK's; sfrp in FFB0H - FFBFH; macro service's 16-bit SFR side there. CALLT's table word is not one: it comes through the fetch path, 3.1.4) | two byte cycles of 4 + m | the even address first, then the odd one; the word waits for the second; a refresh may run between them [O: no capture has one] |
| internal RAM FE00H - FEFFH; SP and PSW at FFFCH - FFFFH; a data read of the internal ROM | 2 | ALE with the address byte, no strobe |
| a store to 0000H - 1FFFH | 2 | ALE, no strobe; nothing is written |
| SFR | 3 | ALE with the address byte, no strobe |
| SFR of the count unit (UDCn, CRnn, UDCCn) | 3 ... 5: a read ends on the unit's 3-state edge, a write one state in front of one (two states behind a read's edge); the unit takes the write at that edge [C: the sfrseq records of r2 - r5 (P18, B2, B5), every count-unit cycle at its state] | as SFR |
| SFR of the timer unit: TMCn 3 ... 8, TMn / MDn 5 ... 10: ends on the unit's 6-state edge | | as SFR |
| a write to PWM0 | 2 | as SFR |
| fetch from internal RAM | 3 | ALE, no strobe |
| fetch from the internal ROM | not a bus cycle (3.1.5) | nothing; a branch target shows one address cycle |
| refresh | 3 | no ALE (3.1.6) |

Sources: [C: check-machine stored, round, time, q43; check-periph-parts A24 for PWM0; M p.281 Table 10-3 names
the unit registers' extra states "0 to 5" and "0 to 2"]. m is the wait-state count (0 ... 3) and applies to
external cycles only [M p.228; C: check-machine round]. A read word lasts as long as its cycle; a write word ends
one state before its cycle does, so the next word runs beside the write's last state [U; C: check-machine stored].
SP and the PSW at FFFCH - FFFFH: SP's 2-state cycle is pinned by the three SP forms [C: q18 304 - 311, q24 46, 47,
the harness's MOVW SP,AX / AX,SP in every capture], the PSW's through FFFEH / FFFFH by the 01-prefixed forms [C: q42,
q51 - q53]; the PSW forms without the prefix (MOV PSWL / PSWH,#byte / ,A, MOV A,PSWL / PSWH) are not captured and
are taken with the same cycle [O: 3.2.3].

#### 3.1.2 Rules of a data cycle

1. A word that asks for the bus runs when no cycle and no refresh is on it; otherwise it stands
   [C: check-machine stored].
2. `Ra` / `Wa` start the cycle in the word's state (its T1), and its address is on the pins from that state's S
   (2.2); `Rd` is the cycle's last state [U]. The read data are a ring source in it, through the pin latch open
   in its phase 1, and D holds them afterwards [A; L: 2.2].
3. **The doubled first state** (`dbl`): the word in front of some cycles puts the cycle's address out from its S
   and raises ALE at its H, one state before T1; ALE is then two states wide. It starts nothing and holds the
   bus. Which rows have it is the micro-program's content (in the page instructions: those with a memory
   destination) [U; C: check-machine round: every instance at the pins]. `MOV STBC,#byte` has four of them [U; C: check-machine standby].
4. `ack`: the bus is held for one state without ALE; the interrupt controller is accessed in it (3.6).
5. A new wait-state count applies to the cycles that start after the cycle that wrote MM has ended
   [C: check-machine round].
6. A cycle to a count-unit or timer-unit register ends on that unit's clock edge, a write to the count unit one
   state in front of it (table above); the unit takes a write on that edge (the count unit: the edge one state behind
   the write cycle's end) and gives a read's value in the cycle's last state (chapter 6) [C: check-machine time; the
   sfrseq records of r2 - r5].
7. An external cycle waits for a refresh cycle [M p.233].

#### 3.1.3 The queue

- "The µPD78312A has a 3-byte instruction prefetch queue" [M p.280]. It behaves as **a latch at the pins and two
  queue latches** [L from C: check-machine stored]: a byte fetched from outside is usable in the last state of
  its cycle (from the pin latch) and is in a queue latch from the state after; when both queue latches are full
  it stays in the pin latch and is used from there.
- A latch counts as in use to the end of the state in which its byte is taken [C: check-machine stored].
- A word marked `$k` takes the instruction's first k bytes at its end; a word marked `^k` waits until k bytes are
  there and leaves them in the queue (the forms with !addr16: the address bytes go to the bus unit when the
  cycle starts) [U]. A word whose bytes are not there stands.
- A branch word empties the queue (3.1.4). Entering standby empties it (3.9). A macro-service transfer leaves it
  as it is [M p.199].

#### 3.1.4 Fetching, with the code in external memory

- A fetch starts in a state when the bus is free, the running word does not take it, "no fetch" is clear, and one
  of the three latches was free at the end of the state before [C: check-machine stored, round].
- **Fetch or data cycle first.** When a fetch may start in a state and the running word asks for the bus, the word
  goes first, except in the state right behind a fetch's last state in which no word asked for the bus: there the
  next fetch goes first when a queue latch is free for its byte (fewer than two bytes in the two queue latches, so
  that its byte would not have to stay in the pin latch). Behind an idle state, a refresh, a data cycle's last state,
  a word that already asked in the state before, and a fetch whose byte would fill the last queue latch, the word
  goes first. A branch word (`J`, `j`, `jt`) is a bus word like a data cycle's, and so are a doubled first state and
  `ack` [C: r7/b12 and r7/b12b (the word behind an idle state, 730 cases; DBNZ's branch with both queue latches
  full, 19), the monitor's and r1 / r2's reset captures (the fetch first with a queue latch free: MOV sfr,#byte, the
  BR $ loops), BR lp of r7/b12; every competition of these records].
  Two cases have no record: a data word (not a branch) behind a fetch's last state with both queue latches full, and
  a word that first asks behind a refresh; the rule as stated, the word first, is taken for both [O: the same
  record, 4].
- **The branch word** `J` · `Jf` (two states): in `J` the queue is emptied, SPC takes the target, and the target
  fetch's address and ALE are out (as a doubled first state); in `Jf` the fetch starts [U; C: check-machine
  round: every fetch behind a branch]. A target in the internal ROM or RAM shows as an address cycle in `J`.
- `j` is `J` alone (`BR [rp]`, `CALL [rp]`): the pair's address goes to SPC, the target word is read through the
  fetch path and taken from the queue as a ring source, then the real branch follows. `jt` is the same to a
  table address the bus unit forms: 0040H + 2n for CALLT, the vector for an entry with TPF = 1, each 8000H higher
  with TPF = 1 [U; M p.59 - 60; C: check-machine irq]. BRK reads its vector at 003EH as a data cycle whatever TPF is
  [U: `Ra(VEC)`; M p.427].
- A word marked `stop` (the vector read of an entry) starts no fetch until the branch word [U; C: check-machine irq].

#### 3.1.5 Fetching from internal RAM and from the internal ROM

**Code in internal RAM** [C: check-machine stored (the sets with code in internal RAM)]:
- no prefetch: a fetch starts only when the sequencer lacked a byte in the state before; it is a 3-state cycle
  with ALE and no strobe, and its byte is usable in the state after it;
- while such a fetch runs the sequencer's clock is held; a word already waiting for that byte ends when it
  arrives;
- a request is served by a burst that fetches one byte more than was asked for.

**Code in the internal ROM** (0000H - 1FFFH). "ALE is activated except when internal ROM is accessed" [M p.51];
"when the peripheral bus is idle, the OP code is fetched ... concurrently with instruction execution", one state
per byte [M p.280]. The ROM is a synchronous memory on the 16-bit address path P (the bar of [M p.35], which
also feeds SPC and the bus unit): its address register RA loads P at H, its byte enters the queue at the next S
[L: the simplest circuit the drawing allows; decided, `open-questions.md` question 1; worked in `rom-fetch.md`].
- **A fetch takes place in state n when SPC is in the ROM, no `stop` holds, P is free in n's phase 1 and a queue
  place was free at the end of n - 1**; then SPC drives P, the byte is usable in n + 1 and SPC counts.
- P is not free in a state in which a word transfers into AD or SPC, in a data cycle's first state (or its
  doubled first state), and in every state of an external cycle; an internal cycle's later states, `ack` and
  refresh leave it free.
- A data cycle never waits for a fetch; a fetch that does not take place is simply not done and happens in the
  next state that allows it. A branch's `J` is the target's first fetch (the address cycle at the pins): `J`
  empties the queue in its own state (3.1.4), and the places it empties count as free for that fetch, so it takes
  place whatever the queue held [L: 3.1.4 and this rule]. The queue's rules are those of external code (3.1.3).

**This circuit is not exact against the chip, and that is accepted** [C: q59b, q41, reset, by hand:
`rom-fetch.md` 2 and 3]: the stores to external RAM are exact; a table read or `mov A,!addr16` behind an external
read is one state long; a call through the mask ROM is 0.3 % short to 1.1 % long; the reset routine is three
states short and one RET of q41 one state. The function and the order of the bus cycles are not affected. Reset
timing is not a design goal: a comparison with the chip's reset captures holds order, address and data of the
cycles and lets the time offset float (chapter 7).

#### 3.1.6 Refresh

A request is made at every falling edge of the time-base tap RFM selects (TBC3 ... TBC6: every 16 / 32 / 64 / 128
states) while RFEN = 1; RFLV changes only the /RFSH pin's level [M p.237 - 238; C: check-periph-parts A2]. The
request becomes a 3-state cycle without ALE when the bus is free, and not between a doubled first state and its
cycle; bus cycles wait for it, internal-ROM fetches do not [M p.233 - 234, Figure 8-6; C: check-machine reset].
Where a prefetch is due whose byte would be thrown away, the refresh takes its place and costs nothing; otherwise
it costs its 3 states [C: check-periph-parts A2]. Against a time base that is 0 in the release state of /RESET the
request comes 2 states before the tap's fall [C: check-machine reset: fitted on the reset captures]. After /RESET, RFM is 10H: refresh cycles run until the program
writes RFM [M p.223; C: check-machine reset].

### 3.2 Sequencer and decode

**What it does.** Chooses a row from the opcode (or from a request of the interrupt controller) and runs it, one
word per state.

**Registers.**

| Register | Bits | Phase | Holds |
|---|---|---|---|
| micro-word | 60 as encoded in chapter 4 | S | the word of the state |
| micro-program counter | 11 | S | the place in the row (1 485 addresses, chapter 4) |
| instruction latch | 4 x 8, with a count | S | the bytes taken (`$k`), for the operand former |
| prefix | 1 | S | the byte 01 was the instruction before: this instruction's saddr is an sfr |
| ZL | 1 | S | "the pass marked `z` gave zero", kept until the next marked pass |
| CO | 1 | S | the bit the last shift pass moved out |
| T | 1 | S | the bit the Boolean processor tested |
| N | 3 | S | the list counter (PUSH / POP lists), preset 7 or 0, one count per state |
| the tail | select and file address | S | the last transfer of the row before (3.2.2) |

**Inputs:** the queue's bytes with "there"; the conditions (the PSW's flags, ZL, CO, T); the controller's request
with its kind (vectored, vectored with TPF, context switching, macro service with its mode); the HLT flip-flop;
"the bus is in use". **Outputs:** the micro-word to the datapath and the bus unit; the acknowledge to the
controller.

#### 3.2.1 A row's start

1. When no row runs: a request of the controller is taken if one stands; else, when the opcode is in the queue,
   the opcode's row starts. A request is taken in the state behind a row's last word; while the sequencer waits
   for an opcode, only in the state in which that opcode is there [C: check-machine irq]. An entry therefore
   needs no opcode, and an instruction that has taken its opcode runs to its end first.
2. EI holds nothing off: a request pending under DI is taken in place of the instruction behind EI
   [C: check-machine irq (q27)]. Not taken: between the 01 prefix and its instruction [C: check-machine irq (q27)]; during the three states
   behind a return's ISPR reset (3.6.4); in standby; behind an instruction whose row ends with IE = 0 [O: an
   instruction that stores IE after its row's end, MOV PSWH,#byte, can still be followed by an
   entry, the PSW pushed with IE = 0].
3. The row is chosen by the first byte, or by the first two when the first is a page byte; a page byte waits for
   its second byte. 27 first bytes are page bytes, 01 among them (the prefix) [U: `build/hdl/ucode_decode.txt`,
   last line]. 277 instruction forms map to 187 rows [U: `row` lines of `build/hdl/ucode_rom.txt`].

#### 3.2.2 Rules of a row

- **No instruction is shorter than three states** [DS p.1; M p.467: NOP "expends three states"].
- **A row's first word makes no transfer of its own** [A]. The last transfer of the row before, when it is a
  write into the register file, falls into it: the **tail** [A; L given one file access per state, A: `row 2 ALU
  R8,R8` has three file accesses and three states, U; C: check-machine stored]. The one exception is the standby
  row (3.9). [L] given the same two [A]: a first word cannot have a file access of its own.
- A word stands while a byte it needs is missing or while it needs the bus and the bus is in use (3.1).
- **Decisions take no state** [A; the state counts of both outcomes, U]. The word behind a decision is chosen by
  the condition: the PSW's flags (conditional branches), ZL (DBNZ, the loops' counts), T (bit branches), CO
  (lists and shifts), "the compare string's condition ends it" [A]. No decision reads two conditions [A: 60
  branch words, `b` lines of `build/hdl/ucode_rom.txt`].
- **Loops** are part of the row: per bit of a list byte, per place of a shift, per element of a string [U].
- **A string instruction is not suspended.** With a request pending it ends, behind an element, by a branch to
  its own address; the ordinary entry follows, the pushed PC is the string's address, and the RETI starts it
  again [M p.253 (iv); C: check-machine irq, for MOVBK]. The rows have this way out (`xit`) in MOVBK, MOVM,
  the CMPBK and the CMPM strings, behind a complete element (its count of C and its compare done) [U: the `xit`
  branch words 557, 572, 790, 804 of `build/hdl/ucode_rom.txt`]; XCHM and XCHBK have none in the rows and get the
  same one in the core (chapter 7). **The way out is not optional:** the manual gives every string an interrupted
  state count [M p.253 (iv)], so every string can be left for a request; without it a compare string of 256
  elements would hold a request for about 600 µs at 6 MHz.
- **Words without a job.** 282 words of the micro-program have no field set [U: `flag gap`, the count of `ucode-rows.md`
  section 2, from the same rows]. The chip takes these states [C: check-machine stored, round, time]; why is not known
  (chapter 8). They stand in fixed places: two between an address made during the instruction and its first bus
  word; behind a row's last job; the 01 prefix's own; four behind RETI's and RETCS's branch; three of BRKCS; one per shift place;
  the tail of the multiply / divide rows.

#### 3.2.3 Where the chip's rows differ from the manual's Table 10.1

43 of the rows compared have another state count than the table [C: check-machine manual]. Examples, each pinned
by captures [C: check-machine stored, time, irq]: DI / EI 5 states (manual 3); MULU 17 (18), MULUW 26 (27), DIVUW
25 (26), DIVUX 48 (50); RETI 17 with the stack in internal RAM (14); RETCS 9 (6); BRK 16 (20); the lists end
behind the last set bit of the list byte (the manual's 41 + 4n is the loop over all eight bits); CALLT 9 (13)
[C: q12 21, 22, s3 1, q23 187, 188, 193, 194: four words more, in front or at the end, fail exactly these]; XCHM
1 + 10n (2 + 12n) [C: q10, q16, s2 at m = 0 ... 3]; the other strings 1 + kn (2 + kn) [C: check-machine irq for
MOVBK; q11, q16, s2, s4, q24, q25, q6c for MOVM, XCHBK and the compare strings, which end one state earlier again
when their condition ends them]. The rows are the chip's; the table is not corrected here. Where the chip was
measured the capture holds, also for CALLT and XCHM: the manual's figure is wrong there.

The complete comparison of every class and form against Table 10.1 is `hdl/upd78312/gates/counts.txt` (the core's
gate 2: 542 entries, 469 equal, 62 the chip's measured count, `hdl/upd78312/gates/counts_evidence.txt`, 11 accepted
against the manual, `hdl/upd78312/gates/counts_accepted.txt`, none open). The forms that differ from the table:
- MOVW SP,#word / SP,AX / AX,SP 3 (4) [C: q18 304 - 311, q24 46, 47, the harness's MOVW SP,AX / AX,SP in every
  capture]: SP through FFFCH is a 2-state cycle (3.1.1). Each of three placements of a fourth state (the SP cycle 3
  states, a standing state in front of it, a state at the row's end) fails these captures (decided by
  them);
- MOV PSWL / PSWH,#byte, MOV PSWL / PSWH,A, MOV A,PSWL / PSWH 3 (4): the rows of the same forms on an sfr with the
  PSW's 2-state cycle at FFFEH / FFFFH (3.1.1). No stored capture runs these forms (3 500 searched); the rows are
  accepted as built [O: `hdl/upd78312/gates/counts_accepted.txt`];
- `MOV STBC,#byte` 7 (6): the row's 6 words + the SFR write's third state. Its write is an SFR cycle of 3 states and
  the next fetch follows 3 states behind its ALE [C: q23 60, 61, the monitor's four reset captures]; 6 states with
  the write's last state beside the next row's first word give the same pins, so the captures do not separate 6 from
  7. The row is accepted as built [O: `hdl/upd78312/gates/counts_accepted.txt`];
- XCH A,sfr 9 (8), CMP sfr,#byte 8 (10), CMP saddr,#byte with saddr in FF00H - FF1FH 5 (7), MOV1 sfr.bit,CY 9 (8):
  the rows stay; the manual's figure is taken as a misprint (XCH A,sfr: its own sum of the prefix and the FF00H -
  FF1FH form gives the row's 9; CMP repeats ADD's count, which writes) [O:
  `hdl/upd78312/gates/counts_accepted.txt`]; no capture runs them.

#### 3.2.4 The condition latches

- ZL exists because DBNZ and the bit branches form the branch target between the pass that sets the condition and
  the decision: the pass's "zero" has to be kept over another pass, and DBNZ leaves the PSW's flags unchanged
  [L given the row's order of passes, A: `row 3 DBNZ saddr,TGT`; its count C: check-machine time].
- T keeps the tested bit the same way [A: the BT / BF rows]. BTCLR / BFSET change the bit only when the branch
  is taken [M; U].

### 3.3 Operand former

**What it does.** Makes every operand of the instruction from the bytes in the instruction latch (and the queue's
bytes behind them): a fixed function per row and operand, without a register and without an adder
[L given the rows, A: the only additions are ALU passes the rows already have].

| Operand | Formed from |
|---|---|
| register, register pair | opcode bits (byte 0 or 1); the register number through the bank in RBL; with RSS = 1 the A / X / B / C group moves [M Table 3-2] |
| saddr | FE00H + the byte, with bit 8 set when the byte is 00H - 1FH (FF00H - FF1FH) [M p.318]; behind the 01 prefix the byte is an sfr address FFxxH |
| saddrp, sfrp | the same with the byte's bit 0 ignored [M p.79] |
| sfr | FF00H + the byte |
| !addr16, #word | two bytes, low first |
| #byte, shift count, bank number, list byte | one byte or opcode bits |
| $addr16 (relative) | the displacement byte, sign-extended; an ALU pass adds PC [M p.310] |
| CALLF target | 0800H + 11 bits from the opcode and the byte |
| CALLT table address | 0040H + 2 x the opcode's five bits, formed by the bus unit (3.1.4) |
| memory operand | mode, base pair, index register from opcode bits; the displacement one byte (zero-extended) or two |
| bit operand | the byte's address as saddr / sfr, or A / X, or a PSW byte; the bit number from three opcode bits |

The functions are data of the appendix: 1 262 `opf` lines and 148 `reg` lines of `build/hdl/ucode_rom.txt`
[U]. `MOV STBC,#byte` and `MOV WDM,#byte` are four bytes; the third is the complement of the fourth [the encodings data sheet,
NEC's µPD7831xA data sheet with the instruction encodings, p.57 (7-59), the third byte drawn as "Data"
with a bar; M p.468 and p.210 have only "a special instruction"]. What the chip does when it is not is not known; the core does not
write, and writes FF44H / FF42H by no other instruction (chapter 7).

### 3.4 Datapath

**What it does.** In each state at most one transfer on the ring (phase 1) and at most one ALU pass and one bit
operation (phase 2).

**Registers.**

| Register | Bits | Phase | Holds |
|---|---|---|---|
| TA, TB | 16, 16 | H | the ALU's inputs; their only way out is through the ALU [M p.35] |
| L | 16 | S | the ALU's result |
| BP | 8 | S (H or S for a transfer into it) | the byte the Boolean processor works on |
| PSW | 16, 11 bits used | S (H or S for a transfer) | 3.4.5 |
| SP | 16 | S | 3.4.6 |
| PC | 16 | S | 3.4.7 |
| RBL | 3 | S | the bank the register file is addressed with in this row |
| Q | 16 | S | the multiply / divide unit's shift register (3.4.8) |

AD, AS, DO, D and SPC are the bus unit's (3.1); ZL, CO, T, N the sequencer's (3.2).

#### 3.4.1 The ring

One source per state: L, D (in a read cycle's data state the read data themselves), PC, PSW, SP, BP, Q, a
register or pair of the file, an operand of the former (immediate, displacement, branch target), the two queue
bytes of a target word, the level from the controller (context switching). Any number of sinks: TA, TB, AD, AS,
DO (word, high byte, low byte), PC (word, bytes), SPC, PSW (word, bytes, the bank field), BP, Q, a register or
pair of the file [A: the values of field `x`, 91 source / sink combinations, `build/hdl/ucode_words.txt`].

#### 3.4.2 The ALU

- 16 bits wide [DS p.1: "16-bit ALU"], one pass per state, on a byte or a word [A].
- Functions [A: field `alu`; their results C: function tests]: add, the instruction's operation (ADD, ADDC, SUB, SUBC, AND, OR, XOR; CMP is SUB
  without the write-back), increment, decrement, pass TA, pass TB, compare, a string's pointer step, one shift
  place of TB (left, right, the instruction's rotate), the decimal adjust, the two halves of ROR4 / ROL4, the
  multiply and divide steps.
- A pass marked `!` writes the flags; the half carry is the carry out of bit 3 also for a word
  [C: function tests, 82 word forms]; the P/V flag of a logic operation and of SHRW / SHLW is the parity of
  the low byte [M p.65 (3-7); C: the same].
- There is no shifter beside the ALU [M p.35]: a shift is one pass per place [A] and three states per place
  [U; C: check-machine time]; a count of 0 does nothing and leaves the flags [M p.351 (10-147), "when n = 0, the operation ... is not performed"].
- Flags beside the result: `z` loads ZL, `ad` loads AD and `spc` loads SPC with the pass's output [A].

#### 3.4.3 The Boolean processor

One operation on one bit per state [DS p.1: "1-bit and 8-bit logic"; A]: on a bit of BP (selected by the
instruction's three bits) or on a PSW bit (no bus cycle). Operations [A: field `bit`]: test the bit into T;
CY takes the bit, or its AND / OR / XOR with CY (also inverted); the bit is set, cleared, inverted or takes CY;
IE is cleared (entries); the end of a macro-service transfer (3.7). BP is loaded from the ring and read back onto
it [A: 1.2].

#### 3.4.4 An address made in the instruction

A memory operand's address is the base pair itself, or an ALU pass (base + index, base + displacement) into AD;
auto-increment and -decrement write the pair back "after memory is addressed" [M p.323 - 324; U]. An 8-bit index
or displacement is zero-extended [C: function tests, 570 with these modes]. Each computed mode costs one word more than register
indirect [M Table 10.1's legend; U].

#### 3.4.5 The PSW

- PSWL = S, Z, RSS, AC, UF, P/V, SUB, CY (bits 7 ... 0); PSWH = 0, RBS2 - 0, 0, 0, IE, 0 [M p.64, Figure 3-3]. A
  write of PSWH keeps only bits 6, 5, 4 and 1 [C: function tests].
- Written by: a pass marked `!`; the Boolean processor; a transfer of a byte or the word (POP PSW, RETI, RETCS, and
  POPU's PSW slot); the bank field (SEL RBn, BRKCS, the context-switching entry) [A]. **POPU's PSW slot is slot 5 of
  the list, RP5's place**: the popped word goes into the PSW (PSWH keeping its four bits, above) and, as read, into
  the register file's pair 5 of the bank the instruction started in [C: function tests, the POPU forms whose popped
  PSW selects another bank: test 2934 (`36 22`, the popped E573H left in bank 7's pair 5) and 21 others; PUSHU reads
  the PSW in that slot].
- The PSW and SP are also reached as memory at FFFEH / FFFFH and FFFCH / FFFDH by a 2-state internal cycle
  (3.1.1). A read of FFFEH / FFFFH through the 01 prefix by a form with a register destination is not answered by
  the PSW in the chip, and what it returns is not explained; the core returns the PSW (chapter 7).
- RBL takes the PSW's bank at the start of a row's first word and addresses the file for the whole row, so an
  instruction that changes the bank finishes in the old one (POPU's slots behind the PSW go to the start bank). Its
  tail, written in the next row's first word (POPU's `L>RU`, the final UP), is addressed with the bank RBL takes
  there, the new one: the latch loads ahead of the tail [C: function tests, the POPU forms whose popped PSW selects
  another bank: the final UP is in the popped PSW's bank, not in the start bank (test 2934: D114H not in bank 7)].

#### 3.4.6 The stack pointer

SP is a register on the ring, not in the file [M p.35]. "The SP is decremented before write operation into the
stack memory; it is incremented after read operation" [M p.66]. **SP counts by itself**, one count per state at
the S that ends the state (field `sp`), and reaches a cycle by a transfer into AD [L given one transfer and one pass
per state, A: PUSH PSW is `- - W - W`, five states [C: check-machine stored]; with SP through the ALU it needs
two passes, two transfers of write data and a transfer L to SP that cannot be a tail: six]. The other stack rows
fit either way.

#### 3.4.7 The program counter

PC is a register on the ring [M p.35]. As a source it is the address of the next instruction, valid once all
bytes of the instruction are taken [M p.310]; it counts the bytes taken [A]. A branch loads PC and SPC; the
prefetch runs on SPC alone (3.1).

#### 3.4.8 Multiply and divide

MULU, MULUW, DIVUW, DIVUX take 17, 26, 25 and 48 states whatever the operands are [C: check-machine time, stored].
[L] given one 16-bit pass per state [A] and no shifter [M p.35]: that is too few states for an add and a shift
per bit, so a step unit beside the ALU does one bit per state. Its structure is not documented and cannot be
seen from outside;
the rows use a 16-bit shift register Q on the ring and one shift-add or restoring step per state, TB cleared at
the start (chapter 8). The results, also for a division by 0 (DIVUW: AX = FFFFH, the remainder register the
dividend's low byte; DIVUX: AX:DE = FFFFFFFFH, the remainder the low word), are those of a restoring division
[C: the 32 directed division-by-0 tests, all equal].

### 3.5 Register file

The internal RAM FE00H - FEFFH; the general registers are its upper half, FE80H - FEFFH, eight banks of 16 bytes
[M p.62, Figure 3-1]: register n of bank b is at FE80H + (7 - b) x 16 + n; pair n is bytes 2n (low) and 2n + 1
[M Figure 3-5]. With RSS = 1, X / A / C / B are R4 - R7 instead of R0 - R3 [M Table 3-2]. The macro-service channels are four bytes each at FEE0H - FEFFH (3.7).

One access per state through one port, a byte or a pair (2.3). The file is addressed by: a register operand
through RBL; a fixed register (A, AX, C, DE, R5:R4, R7:R6, UP); the pair N names (lists); a channel address from
the controller; the address of a bus cycle to internal RAM in its data state [A]. Registers and channels never
appear as bus cycles; saddr operands in the same RAM do (2 states) [C: check-machine stored].

### 3.6 Interrupt controller and scan counter

**What it does.** Keeps a request flag per source, finds the request to serve by scanning the priority levels,
hands it to the sequencer, and keeps the levels in service.

**Registers** (all S).

| Register | Bits | Holds |
|---|---|---|
| per source (15): request flag, mask, ISM (macro service), CSE (context switching) | 4 | bits 7 ... 4 of its control register xxIC [M p.190] |
| per group (5): level | 3 | bits 2 - 0 of the group's first control register; the others read 1 there [M p.188 - 190] |
| per macro-service source: mode register xxMS | 8 | [M p.204] |
| scan counter | 3, with a 2-state divider | the level being compared |
| "stopped on" | source | the request found |
| ISPR | 8 | one bit per level in service; read only at FF4AH [M p.191] |
| CCW: EOS, TPF | 2 | [M p.67] |
| NMI request, watchdog request | 1, 1 | no flag register, no ISPR bit; NMI an edge kept pending, the watchdog's a pulse |
| NMI in service, watchdog in service | 1, 1 | set by the entry, cleared by its RETI (3.6.4) |

The sources in their fixed order (the priority among equal levels), control register and vector: CRF00 FFC0H
001AH; CRF01 FFC2H 001CH; CRF10 FFC4H 001EH; CRF11 FFC6H 0020H; EXIF0 FFC8H 0004H; EXIF1 FFCAH 0006H; EXIF2
FFCCH 0008H; TMF0 FFCEH 000EH; TMF1 FFD0H 0010H; TMF2 FFD2H 0012H; SEF FFDAH 0022H; SRF FFDCH 0024H; STF FFDEH
0026H; ADF FFE0H 0028H; TBF FFE2H 000CH. Groups (the level's register): FFC0H, FFC8H, FFCEH, FFDAH, FFE0H
[M p.187 - 190]. Reset value 47H [M p.223].

**Inputs:** the sources' set signals; NMI; the watchdog; SFR writes and reads; from the sequencer the acknowledge
(`ack:int`), the return's state (`ack:ret`, `rst`), the transfer's states (`ack:ms`, the bit operation at its
end), IE. **Outputs:** the request (kind, vector, level, channel and mode), the standby release (3.9), ISPR.

#### 3.6.1 The scan

- "The scan counter performs count operation as 0 → 1 → ... 7 → 0 ... if the scan counter value matches the
  priority level of the interrupt, the scan counter stops and the interrupt is acknowledged ... the scan counter
  counts one when two system clocks are input" [M p.186].
- The level shown is compared once per count, in the count's first state; a level is not open after the counter
  has passed it [C: check-machine irq (q28, q30)].
- **The counter's last count is the highest level in service**: with level L in service it counts 0 ... L and a
  higher level is passed every 2 (L + 1) states; with none in service 0 ... 7 [C: check-machine standby (q37,
  q38); no document].
- A source is eligible when its flag is set, it is not masked, IE = 1, no level equal to or higher than its own
  is in service [M p.192] and no nonmaskable request is in service [M p.195; for maskable requests not measured].
  A macro-service request ignores the mask [M p.189], needs IE = 1 [M p.220] and waits
  while its own or a higher level is in service [C: check-machine irq (q31); no document]. Among several at the
  level shown: the fixed order.
- From a match the request is at the sequencer 2 states later; from a clear of the counter to the sequencer for
  level 0 it is 4 states [C: check-machine irq]. (How the 4 divide between the clear and the hand-over cannot be
  seen: chapter 8.)
- A counter standing on a request that goes away (flag cleared, masked, IE cleared) counts on [C: check-machine irq].

#### 3.6.2 What clears the scan counter

- A write to any interrupt control register or macro-service control register; the write acts in the second
  state of its 3-state cycle [M p.186; C: check-machine irq].
- IE set: by EI's bit operation, and by the PSW a return restores, three states behind the state that writes it
  (RETI's held state; RETCS's PSW word) [M p.186; C: check-machine q40].
- The bit operation at the end of a macro-service transfer [C: check-machine irq; not in the manual].
- **Not** the ISPR reset of a return, against [M p.186]: the counter counts on [C: check-machine q39, q40].
- Whether IE set by POP PSW clears it is not settled by the captures; the core clears it as EI does (chapter 7).

#### 3.6.3 The request flags

- One flip-flop per source. A flag set by its source is seen by the scan and by a read one state later; a read
  takes the flag in the first state of its cycle; a write of 1 sets the flag and it is served as any other
  [C: check-machine irq].
- **The take.** A source's set is taken into the flag on the scan counter's 2-state phase: a set in a state of
  one parity against the counter's last clear waits one state [C: check-periph-parts A30, B12, W1, W2: measured
  for STF and TMF0]: a flag set in state t is in its register from the first state s >= t with s - w even, w the
  first state of the last write to any interrupt control register. [L]: there is one controller, so the same holds
  for every source.
- The set, the take and the read of state 0 together, as the timer records show them: a poll (`BT TMIC0.7`) whose ALE
  is d states behind the borrow's edge B finds TMF0 when d >= 3 + p, p = (B - the ALE of the last TMIC0 write) mod 2:
  the set pulse in the state behind the edge's state (6.1), the flag in its register from that pulse's S on the
  take's phase (one state later on the other), the read taking the flag of its cycle's first state [C: B12, B12b:
  2 236 polls, 240 finds].
- A flag set up to the state of its own transfer's end is cleared with it: that request is lost
  [C: check-machine irq (q13)].

#### 3.6.4 Acknowledge and return

- **The vectored entry** [U: `row 0 INT`; C: check-machine irq]: first word; a state with the bus held
  (`ack:int`): the flag is cleared, ISPR's bit of the level is set; the vector read (a 2-state read of the
  internal ROM; with /EA low two external byte cycles, 3.1.1; no fetch from here on); the PSW pushed, high byte first; IE cleared; the branch; the return
  address pushed during the target's first fetches. 16 states with the stack in internal RAM, as [M p.183].
  With TPF = 1 the vector comes through the fetch path [U: `row 0 INT TPF`]. BRK is the same row without the held
  state and sets no ISPR bit [U; M p.191]. The acknowledge acts on the request the sequencer took (its flag, its
  level, its vector), whatever the registers do between the take and the acknowledge [O].
- **The return** (RETI, RETCS) has one held state (`ack:ret`): EOS is cleared; unless EOS was set, ISPR's
  lowest-numbered set bit is reset one state later [M p.67, p.191; C: check-machine q40]. The level the counter
  shows in the reset's state is compared at once, and the sequencer starts no row during the three states from
  the reset [C: check-machine q39]. RETI has its held state in front of its branch word, RETCS as its row's last
  word [U].
- **NMI** does not go through the scan, is taken with IE = 0 or 1, sets no ISPR bit; vector 0002H
  [M p.192; C: check-machine nmi]. The request is at the sequencer 6 states and a fraction behind the pin's edge
  (the pin has an analog delay [M p.178]) [C: check-machine nmi].
- **NMI and the watchdog** nest into each other's routines by WDM's PRC bit: the higher of the two enters the
  lower one's routine, of two pending the higher goes first [C: check-periph-parts A5], against [M p.195]. Each has an in-service bit,
  set by its entry and cleared by its RETI: a nonmaskable request enters only when no nonmaskable source of its own
  or a higher priority is in service (NMI never nests in NMI; the lower waits for the higher's RETI)
  [C: check-periph-parts A5]. A RETI while a nonmaskable request is in service clears that in-service bit, not
  ISPR (no maskable request enters such a routine, 3.6.1, so the RETI is its own); EOS = 1 suppresses both [O].

### 3.7 Macro service

A request with ISM = 1 runs a transfer in place of an entry; "the general purpose registers and instruction queue
in the CPU retain the state" [M p.199].

- **The channel**: four bytes of the register file at FEE0H + 4 x ((channel - 4) mod 8): MSP (word), MSC (byte at
  + 2), SFRP (byte at + 3) [M p.202 - 204]. The mode register: 8 or 16 bits, the direction, MSP incremented or
  kept, the channel [M p.204].
- **The row** [U: the eight `row 0 MS` rows; C: check-machine irq]: first word; a held state in which the
  controller names channel and mode (`ack:ms`); MSC through the ALU (count - 1, "zero" into ZL) and SFRP into AS;
  the count written back; the cycles; MSP written back (not when kept: one word less); the bit operation on the
  source's control register; two words without a job.
- **The cycles**: the SFR's side is one cycle also for 16 bits; the memory side one cycle per byte, and the
  second memory cycle of a 16-bit transfer has a doubled first state [U; C: check-machine irq].
- **The end**: the flag is cleared; when MSC reached 0, ISM is cleared instead and the flag stays, so the ordinary
  request of the same source follows [M p.200]; with CSE = 1 that is a context-switching entry
  [C: check-machine q39]. MSC = 00H at the start means 256 transfers [M p.203].
- State counts: the manual's [M p.201, Table 5-4] plus one [U; C: check-machine irq].

### 3.8 Context switching

- **The entry** (CSE = 1) [U: `row 0 INT CS`; C: check-machine irq (q31, q34)]: 11 states, two of them with the
  bus held; the old PSW through the ALU into R7:R6 of the new bank; the bank number is the request's level, from
  the controller in the second held state, into the PSW's bank field and RBL; RSS and IE cleared, the flag cleared and ISPR's bit set as at a vectored entry
  [M p.206 - 207]; R5:R4 of the new bank
  to SPC and PC, the old PC into R5:R4; the branch. Nothing goes on the stack and no other bank changes
  [M p.206 - 207]. (11 is the number of [M p.206]; Table 5-1 [M p.183] says 12.)
- **BRKCS RBn** is the same with the bank from the instruction and no held state: 12 states [U].
- **RETCS !addr16**: R5:R4 to PC and SPC, the immediate into R5:R4, the branch, R7:R6 into the PSW as a word, the
  return's held state: 9 states (manual 6) [U; M p.209; C: check-machine irq (q27)].

### 3.9 Standby

**Registers:** the HLT flip-flop and the two STP flip-flops of [M p.212, Figure 6-2]; STBC (FF44H: CK1, CK0, SBF,
STP, HLT) [M p.211]. SBF cannot be cleared by software or by /RESET, only by the supply's rise [M p.211].

- `MOV STBC,#byte` sets the flip-flop in its write cycle's second state [C: check-machine standby]. At the next
  instruction boundary, with the flip-flop set and no request to take, the sequencer enters the standby row
  [U: `row 0 STBY`]: its first word loads SPC from PC and is the state in which **the CPU clock stands**
  (sequencer, datapath and bus unit); the queue is dropped. (The manual's "three states are required until the
  standby state is entered" [M p.210] are the write cycle.)
- A bus cycle running at that boundary stands with the clock and goes on at the release: /RD stays low for the
  whole standby when a fetch stands, against Table 6-1 [M p.216; C: check-machine standby]. A fetch whose first
  state is the standing state stands too, with ALE high.
- A request that is already at the sequencer at that boundary keeps the CPU out of standby: vectored with IE = 1,
  the entry runs; with IE = 0, the next instruction runs; with ISM, the transfer runs and standby follows
  [C: check-machine standby (q45)].
- **HALT's release goes through the scan** [C: check-machine standby]: the clock runs again 2 states behind the
  match; one state later for a vectored request that is acknowledged. With IE = 0 a request releases HALT and is
  not acknowledged; the next instruction runs [M p.220]. Inside a service routine only a higher level releases
  [M p.217]. A macro-service transfer runs and HALT is entered again, unless it counts MSC to 0 [M p.220].
  No release waits for wait states.
- **By NMI**: HALT ends when the request reaches the sequencer (3.6.4) [C: check-machine nmi].
- **STOP**: the oscillator stands until an NMI edge; the watchdog's counter counts 256 periods of its tap from 0,
  whatever RUN is, and requests nothing; then as HALT's release by NMI, with the NMI's entry a few states later
  than there [M p.218; C: check-periph-parts A6; check-machine standby]. The oscillator's start-up time is
  analog and not a constant.
- **After the release** the row goes on with its branch word: ALE two states wide, then the fetch at PC; the bytes
  behind the STBC instruction are fetched again [U; C: check-machine standby].

### 3.10 Reset

- /RESET has an analog noise remover [M p.221]. Register values after reset: Table 7-1 [M p.222 - 224]: PC from
  the vector at 0000H, PSW 0000H, SP undefined, MM 30H (three wait states, port mode), RFM 10H, STBC 2xH
  (fCLK = fXX / 8; SBF not affected), the interrupt control registers 47H, PM FFH, PMC 0FH, RTPC 08H, the time
  base counter 0; ports high impedance.
- The sequence [C: check-machine reset; M p.221: "11 ... when the reset vector table is set in internal ROM"]:
  the vector word is read from 0000H as an internal read in the 7th state after the release (state 6); the
  branch to it has its address cycle in state 11. With the vector in external memory the manual gives 41
  [M p.221]; not measured.
- Before the program selects the address / data bus in MM, an ALE pulse shows FFH as its address byte
  [C: check-machine reset].
- A cold start runs as a warm reset, cycle for cycle [C: check-machine reset (the cold captures)].

---

## 4. The micro-program

### 4.1 What it is

The chip's micro-ROM cannot be read. The micro-program of this document is the reconstruction: per instruction and
per entry one row of micro-words, one word per state, such that every state count and every bus cycle of the
captures comes out [C: check-machine stored, round, irq, time, rows] and every result of the function tests
[C: the 3 692 ordinary instruction tests of check-machine func, all equal]. The rows are **the appendix**:

| File | Made by | Holds |
|---|---|---|
| `build/hdl/ucode_rom.txt` | `make ucode` | the value table of each field; per row its entry address, end and tail; every word as field indices; every branch word; the operand former's and the register fields' tables; the entry rows |
| `build/hdl/ucode_words.txt` | `make ucode` | the micro-word's encoding (fields, widths, counts) |
| `build/hdl/ucode_decode.txt` | `make ucode` | opcode bytes to row |
| `docs/upd78312/ucode-rows.md` | by hand (a record; its generator is no longer in the tree) | the same rows as a readable table, with the notation and every field value |

Counts [U: `build/hdl/ucode_words.txt`, last lines; `build/hdl/ucode_rom.txt`, lines by first column]: 187 rows
for 277 instruction forms and entries; 1 425 words and 60 branch words (1 485 addresses); 222 distinct words when
the branch field is left out; 282 words with no field set.

### 4.2 The micro-word

60 bits as the appendix encodes it: 17 fields (40 bits), the tail (3), the branch (17). The encoding is the
appendix's, not the chip's; the fields are what the chip must be told in a state.

| Field | Bits | Values | Meaning |
|---|---|---|---|
| `x` | 7 | 91 source / sink combinations | the transfer: one source, its sinks (3.4.1) |
| `alu` | 5 | 25 and "none" | the pass: function, byte or word, whether it writes the flags (3.4.2) |
| `bus` | 5 | 22 and "none" | `Ra(a)` a read cycle starts, `Rd` its data state, `Wa(a)` a write cycle starts (with H / L: the high or low byte of DO), `J` · `Jf` the branch word, `j`, `jt` (3.1) |
| `k` | 3 | 0, 2, 3, 4, T | bytes of the instruction the word needs; T: the two bytes of a target word |
| `keep` | 1 | | the bytes are waited for and stay in the queue (`^k`); else taken at the word's end (`$k`) |
| `bit` | 3 | test, cy, mod, ie0, msend, a PSW bit, none | the Boolean processor's operation (3.4.3) |
| `ad`, `spc` | 1, 1 | | AD, SPC take the pass's output |
| `z` | 1 | | ZL takes "the pass was zero" |
| `clr` | 1 | | TB is cleared (the start of a multiply / divide) |
| `dbl` | 1 | | the doubled first state of the next cycle (3.1.2) |
| `sp` | 2 | inc, dec, none | SP counts at the S that ends the state |
| `n` | 3 | 7, 0, inc, dec, none | the list counter is preset or counts |
| `ack` | 3 | int, ms, bus, ret, none | a state with the bus held for the interrupt controller (3.6 - 3.8) |
| `rst` | 1 | | ISPR's lowest set bit is reset, one state later, unless EOS |
| `stop` | 1 | | no fetch from this word until the branch word |
| `stby` | 1 | | the word in which the CPU clock stands |
| tail | 3 | 6 and "none" | the row's last transfer, made in the next row's first word: L or D into the register operand, L into A, AX, C or UP |
| branch | 17 | kind 3, condition 3, target 11 | 4.3 |

The address a cycle uses (the parenthesis of `Ra` / `Wa`): AD; AS (FFxxH); operand 0 or 1 of the former (saddr,
sfr, !addr16); `bit` (the bit operand's byte); `P` (the [saddrp] pointer's address); `VEC` (the vector); and three
that only the undefined encodings 09 80 to 09 83 use (chapter 7) [A: field `bus`].

Limits every word keeps, enforced when the appendix is made [A]: one transfer; at most one register-file access;
one pass; `z`, `ad`, `spc` only with a pass; no transfer in a row's first word; a tail is one write into the file.
These are the rules the rows were built under; no capture forces one of them by itself.

### 4.3 Rows and branches

- A row is a run of addresses; the micro-program counter steps through it, one word per state, standing while the
  word stands (3.2.2).
- A **branch word** takes no state: it is read in passing and chooses the next address. Kinds [A: `b` lines]:
  `?` and `if` (to the target when the condition does not hold), `/` and `jmp` (unconditional: over the words of
  the other outcome), `turn` (back to a loop's first word), `exit` (out of a loop when the condition holds),
  `xit` (a string's way out for a pending request).
- Conditions: the PSW's flags as the mnemonic names them (`cc`), ZL set or clear (`z`, `nz`), T, CO (`lb`), "the
  compare string's condition ends it" (`end`). One condition per decision; where a condition is followed by an
  unconditional branch the two are one decision [A].
- Most decisions read a condition that the pass of the word just in front sets (`z`, `lb`, `end`) [A]: the
  condition is used in the state that makes it.
- Words in front of a decision that only "taken" needs (the branch target's sum) run in both outcomes
  [U: flag `spec` in `ucode-rows.md`; C: check-machine stored: a branch not taken has those states].

### 4.4 From the instruction to the row

- The decode gives a row per first byte, or per first and second byte behind a page byte (3.2.1)
  [U: `build/hdl/ucode_decode.txt`: 7 141 entries]. Forms that differ only in an operand's register, the ALU
  operation or the condition share a row; what differs is a decode output the word's fields refer to ("the
  instruction's operation", "operand 0", "the condition the mnemonic names") [A].
- The entries are rows of their own, chosen by the controller's request: vectored, vectored with TPF = 1, context
  switching, the eight macro-service modes; and the standby row [U: `ent` lines].
- A row's length in words is the instruction's time in states when no word stands. With the code outside, bytes
  missing in the queue and cycles in the way make words stand; the manual's estimate for that is [M p.280].

---

## 5. The external bus

All times in states from the S at the start of T1 (0); a whole number is an S, a half an H (2.2); n = wait
states, and the cycle's last state is T4 + n. The edges are measured [C: reset capture, at fXX / 8 and fXX / 2;
check-machine round for the lengths]; the guaranteed times are the manual's, with T = 1 / fCLK [M p.489 - 490,
p.495 - 496].

### 5.1 Read cycle (fetch or data), 4 + n states

| Event | At | Manual |
|---|---|---|
| address on AD0 - 7 and A8 - 15, both at once | 0 (S, start of T1) | tSAL = 1.5 T - 100 min (to ALE's fall) |
| ALE rises | +0.5 (H of T1) | tWLH = T - 40 min |
| ALE falls | +1.5 (H of T2) | |
| AD0 - 7 released | by /RD's fall | address float from /RD↓: 0 |
| /RD falls | +2.0 (S, start of T3) | tDLR = 0.5 T - 20 min; tDAR = 2 T - 100 min |
| /RD rises; the data are taken | +3.5 + n (H of the last state) | tWRL = (1.5 + n) T - 50 min; tDAID = (3.5 + n) T - 170 max; tDLID = (2 + n) T - 100 max |
| next address at the earliest | +4.0 + n (S, the next T1) | tDRA = 0.5 T - 30 min |
| next ALE rises at the earliest | +4.5 + n | tDRL = T - 50 min |

### 5.2 Write cycle, 4 + n states

| Event | At | Manual |
|---|---|---|
| address, ALE | as a read | tSAL, tWLH |
| write data on AD0 - 7 | +2.0 (S, start of T3) to +4.0 + n (S, end of the last state) | tDLOD = 0.5 T + 110 max |
| /WR falls | +2.0 | tDLW = 0.5 T - 20 min |
| /WR rises | +3.5 + n (H of the last state) | tWWL = (1.5 + n) T - 50 min |
| next ALE rises at the earliest | +4.5 + n | tDWL = T - 50 min |

### 5.3 A cycle with a doubled first state, and the branch target's fetch

| Event | At |
|---|---|
| address | -1.0 (S, start of the doubled first state) |
| ALE rises | -0.5 (H of the doubled first state) |
| ALE falls, strobes, data | as 5.1 / 5.2 |

### 5.4 Internal cycles as they show at the pins

| Cycle | States | Pins |
|---|---|---|
| internal RAM, SP, PSW, a data read of the internal ROM, a store to 0000H - 1FFFH | 2 | address and ALE as 5.1; no strobe; nothing driven or taken in the data phase |
| SFR | 3 and more (3.1.1) | the same |
| fetch from internal RAM | 3 | the same |
| a branch target in the internal ROM or RAM | 1 address cycle | address and ALE |
| sequential fetch from the internal ROM | — | nothing [M p.51] |
| a state with the bus held (`ack`) | 1 | no ALE |

AD0 - 7 are driven only inside a cycle. A8 - 15 show a cycle's address for its states and otherwise the page of the
prefetch pointer [C: check-machine round (the captures with the high address probed)].

### 5.5 Refresh cycle

| Event | At | Source |
|---|---|---|
| length | 3 states, ALE low throughout | [M p.234, Figure 8-6; C: check-periph-parts A2] |
| /RFSH low | the first 1.5 states | [M p.234] |
| an external cycle due | waits | [M p.233] |

With refresh on, the manual gives a later and shorter /WR ("refresh mode": tDLW = T - 50, tWWL = (1 + n) T - 50)
[M p.495]; to which write cycles that applies is in chapter 8.

### 5.6 In standby

Address and data lines keep their state; ALE low; /RD and /WR high [M p.216], except that a cycle caught by the
standing clock keeps its strobe low (3.9).

---

## 6. The peripherals: what goes beyond the manual

The registers, bits and functions are the manual's chapter 4; the SFR map is [M p.72 - 77]. Here only the rules
found on the chip. One correction of a bit position that the older documents had wrong: CRC (FF74H) is CM11 bit 7,
CM10 bit 4, CM01 bit 3, CM00 bit 0 [M p.103, Figure 4-14].

### 6.1 Common to every part

- An SFR cycle is three states from its first state (state 0); ALE falls at the H of state 1 (5.1). A request flag
  is read in state 0. A flag is set one state behind the clock edge that sets it, and taken into its control
  register on the scan's phase (3.6.3) [C: check-machine irq; check-periph-parts A30, B12].
- **The write instant and the read instant** [O: the core's, defined once by its peripheral port,
  `hdl/upd78312/README.md` 1.4, and the same for every unit]: a write's data state is state 1, the cycle's second
  (the write data and the write enable stand through the whole state), and the unit stores it at the S that ends
  state 1: the register holds the new value from state 2 on, 0.5 states behind ALE's fall. A read's data state is
  the cycle's last (state 2 of a 3-state cycle): the unit's read word follows the address, and the core takes it at
  that state's H. No capture sees the instant a register loads by itself; what the captures time is a write's effect
  behind it (the start bit behind a BRG write, 6.8; a timer's flag behind the TS write, 6.3; an A/D start, 6.7) and
  the port read's sampling (below). A unit never shifts these instants: where its pins need another timing, it adds
  a register of its own at the pin (the serial unit's TxD and /SCK, 6.8). If a later unit's captures also ask for a
  shifted write, the write instant is questioned, here, in one place. (`sfr-timing.md`, generated from the Python
  parts, counts in the parts' own convention.)
- The count unit's registers: a read gives the value of the cycle's last state; a write is taken at the unit's
  clock edge behind the cycle's end, before that edge's count. The timer unit's registers: a read as above; a
  write is taken on the edge the cycle ends on, before its count [C: check-machine time;
  check-periph-parts A9, A17]. Per register: `sfr-timing.md`.
- A port read takes the pin or the internal signal in state 1 of its cycle [C: check-periph-parts B1, A35]. In the
  core the ports sample every pin at every S, and the read, at the core's instant, gives the sample of the S that
  ends state 1 [O]. A port's output pin follows its output latch with no further register, so it changes at the S
  that ends the write's state 1 [O: the simplest circuit; no capture cited here times a port output pin against its
  write cycle].

### 6.2 Time base, refresh, watchdog

- TBF is set at the fall of TBC9 / 12 / 15 / 19 [M p.174]. The timers' fCLK / 128 keeps its place against TBF over
  resets and is not touched by any timer write [C: check-machine q43].
- Refresh: 3.1.6.
- Watchdog: 256 counts of the selected tap from the RUN write to the request [M p.176; C: check-periph-parts A4].
  A second write of RUN = 1 while the counter's upper four bits are 0 requests at once [M p.173, p.177;
  C: the same]. WDM reads back what was written [C: P20]. In STOP the counter is the oscillator's wait (3.9). NMI against the watchdog: 3.6.4.

### 6.3 Timer unit

- Both timers count on the same 6-state edges [C: check-machine time]. The period is MD + 1 count clocks; the flag
  is set one state behind the borrow's edge [C: check-machine irq, q34].
- TS = 1 (or INTE2's valid edge with TRG = 1) is a request served at the next count clock: TM is preset from MD,
  or, with TM = 0000H, the borrow happens at once [M p.134 NOTE 2; C: check-periph-parts A8, A10]. The flag comes
  one state behind the edge 6 (MD + 1) states behind the edge the TS write's cycle ends on [C: check-machine irq, q34].
- A TM byte written while the timer counts reaches the counter and is counted at the edge that takes it
  [C: check-periph-parts A9].
- One-shot mode: TM0 and MD0 are two counters, each with its own clock selector (TCLK0, MCLK0), against the single
  selector of Figure 4-37 [C: check-periph-parts A13]. A write while a counter stands loads it and starts it (a
  write of the low byte alone too); a write while it runs is ignored; it ends at the borrow out of 0000H (N + 1
  clocks) and keeps 0000H; MD0 reads as the counter; TMC0 reads the run bits live
  [C: check-periph-parts A11, A12, A14].
- TO = Q XOR NOT ALV; Q is toggled by the flag's set pulse (TMF0 for TO0, TMF2 for TO1) while ENTO = 1 and cleared
  while ENTO = 0; the "(ALV)" of [M p.134] is a misprint [C: check-periph-parts A15, for TO1].

### 6.4 Count unit and capture unit

- UDCn counts at each 3-state edge from the edge after the one that took CS [C: check-periph-parts A17].
- Modulo mode is a stored terminal condition per channel: set by the count that brings the counter to CRn1 (up) or
  0000H (down); the next count clock clears or presets instead of counting (period N + 1). A write of UDCn while
  counting reaches the counter and never sets the condition, nor clears one already set [M p.108 - 111, Figure 4-20; C: check-periph-parts A17, A19].
- Compare: CRF00 and CRF01 are set one state behind the count that makes the match; CRF10 and CRF11 one count
  clock later (the manual's wording [M p.119] fits channel 1) [C: check-periph-parts A18].
- CLR: UDCn is captured into CRn0 at the noise remover's output, 7 or 8 states behind the pin's rise (the core's
  constant: chapter 7), and the clear follows at the next count edge, so
  the capture holds the count before the clear [C: check-periph-parts A20, A21].
- Capture unit: CPTn takes TBC2 - 17 (CCLK = 1: TBC4 - 19) at UDCn's count clock while MODn = 1; no capture while
  the counter stands; CPTn can be written; OVF is set by the carry and by a write of 1, cleared by a write of 0
  [M p.124; C: check-periph-parts A22, A23].

### 6.5 PWM

The tap's rising edge sets the output flip-flop and loads the down counter from PWMn as it stands at that instant
(no byte latch: a write of the two bytes around the edge gives a half-new width); the counter counts fCLK and
resets the flip-flop at 0: width exactly N states, 0000H never active, a value beyond the period 100 %
[M p.125 - 127; C: check-periph-parts A24]. A write to PWM0 is a 2-state cycle (3.1.1). PWM0's read-back and
PWM1's write length: not settled; the core's choice is in chapter 7.

### 6.6 Ports and real-time output port

- Read multiplexer per bit: an output bit gives its latch, an input bit its pin; P20 - 23 and P30 - 33 always the
  pin; a control-mode bit with PM = 0 gives the block's internal signal (TxD, /SCK, PWM0 / 1, TO0 / 1), except P25
  and P27, which give the latch [M p.90 - 92; C: check-periph-parts A27]. The low nibbles of PM2, PM3, PMC2, PMC3
  read 1 [C: the same].
- A bit instruction on a port is a byte read and a byte write through that multiplexer: the latches of input bits
  take their pins' levels [C: check-periph-parts A27]; this is what the caution [M p.90, p.532] describes.
- Real-time port: the nibbles of P0 take the buffers at every set pulse of TMF0 / TMF1, also while the flag is
  still set; P0L's choice of TMF0 or TMF1 follows BYTE alone; a write of RTPC transfers nothing; the buffers are
  two 4-bit latches read as a pair from either address, kept through /RESET, 0 after power-on (two power cycles)
  [M p.140 - 145; C: check-periph-parts A25, A26]. P0L is strobed by TMF0, P0H by TMF1 [M p.140 - 145]. A misprint
  (read from the page images, 2026-12-03): Figure 4-45 [M p.142] describes TRG = 0 without BYTE ("when TMF1 is set,
  the P0H contents are transferred; when TMF1 is set, the P0L and P0H contents are transferred"); Table 4-14
  [M p.145] gives it per BYTE, as above.

### 6.7 A/D converter

A conversion is ten steps of 12 states (FR = 1) or 18 (FR = 0) on the timer unit's 6-state edges, behind a divider
the start resets [M p.168; C: check-periph-parts A28]. A start is taken at the first 6-state edge at least 4
states behind the ADM write's first state (4 or 5; the core's constant: chapter 7). ADCR and ADF change together, one state
behind the tenth step's edge, and the next conversion starts at once [M p.169]. A write of ADM during a
conversion stops it with ADCR and ADF unchanged. With TRG = 1 the converter stands until EXIF2 is set, and every
later set restarts it, at the first 6-state edge at or behind the set; a pulse too short to set EXIF2 starts none
[C: check-periph-parts A16, A28, B3; the short pulse one observation]. Scan mode converts AN0 ... ANI in order, one
conversion each; ADCR keeps the old result while a conversion runs [C: the peripheral sets P2, P3].

### 6.8 Serial interface

- Clock: the selector (fCLK or TBC0 - 6) and one divider by two give the input clock; each generator counts BRG
  input clocks and a second divider alternates "boundary" and "middle" outputs: one bit is 2^(n+2) x G states
  [M p.155 - 156]. **A BRG write reloads the transmission generator and clears both dividers**; the time base runs
  on, and the first output behind the write begins a bit [C: check-periph-parts A30, B8].
- Transmitter: TxB moves into the shift register at a middle output when TxB is full, the transmitter is enabled
  and the shift register is idle or in its last bit; back to back that is the middle of the stop bit. STF is
  raised 6 states behind that output. TXRDY set with TxB empty requests STF at once [M p.158; C: check-periph-parts
  A30].
- TxD at the pin: what is measured is the total. The start bit falls at the BRG write's ALE fall + 4.0 ... 4.2
  + 2G k states (n = 0) [C: check-periph-parts A30 b: (start bit - last BRG write) mod 2G over the p10r records
  (ten calls) and P24]; how the total divides inside the chip is not seen (the Python part's "3 states", A30 F3, is
  in its own time convention). The core's split [O]: the write instant of 6.1 (the S that ends the write's state 1,
  ALE + 0.5), the generator's outputs from there, and **3.5 states from an output to the pin**: three S stages and
  the serial unit's pin register at the H behind them, for TxD and /SCK alike, so the start bit falls at ALE + 4.0
  + 2G k. The reason: one write instant for every unit, and the half state kept inside the serial unit. If a later
  unit's captures also ask for half a state, the write instant is what gets questioned, in one place (6.1).
- Receiver: RxD is sampled at each input clock; while idle a low sample (a level) starts a frame; the start is
  checked half a bit later (a high sample there returns the receiver to idle), and every bit, the stop bit too, is
  sampled in its middle (bit k at (4k + 6) G states behind the low sample, the stop bit at 38 G); at the stop sample RXB is loaded and SRF is set, with SEF for a low stop bit, a parity
  error or an RXB not yet read (the new byte is kept). One stop bit is sampled whatever SL is. RXE = 0 drops a
  running frame. SRF and SEF are raised 3 states behind the stop sample (in some calls 4; the core's constant: chapter 7)
  [M p.160; C: check-periph-parts A31 - A34, B10, B11].
- I/O interface mode, transmission: eight bits MSB first, /SCK low in a bit's first half, TxD changing at /SCK's
  fall [C: check-periph-parts A35]. Reception: the manual only.
- The manual's misprints here (read from the page images, 2026-12-03): Figure 4-48 [M p.152] labels TXE's two rows
  "Reception disable / enable" (transmission is meant); Figure 4-55 [M p.163] names STIC's bit 6 "SEMK" (STMK);
  TxB after /RESET is "cleared" in the text [M p.159] and "Undefined" in the data sheet's SFR table [DS p.14] (the
  core: empty, content not defined).

### 6.9 External interrupts

INTE2's noise remover takes the pin once per state and makes a request at the second high sample in a row, not at
the manual's "three system clocks" [M p.178; C: q54]. EXIF2's set signal also starts timer 0 (TRG) and the A/D
(TRG). INTE0, INTE1 and NMI: not measured; the core gives them the same circuit (chapter 7). EXIF2 starting timer 0
is measured on this chip although Table 1-2 [M p.40] lists "count start by using interval timer external trigger" as
absent on the µPD78312 (`generic-audit.md` row 17).

---

## 7. The core, where it deliberately differs from the chip

The design is `docs/upd78312/two-phase.md`. Everything
above describes the chip; this chapter alone describes the core.

| Decision | Reason |
|---|---|
| **A generic core with two edges per state.** Inputs `clk` and `xtal_ce` (one oscillator period); the divider (fXX / 2, fXX / 8) and the two phase enables are made inside. Every register loads on one of the two edges | it runs from the chip's own 12 MHz clock or from a faster system clock with one timing constraint; the divider and standby are the chip's and belong inside |
| **The bus is not multiplexed**: separate address, data in, data out, read and write strobes, an address strobe (`bus_as`, the cycle-start marker; not named ALE: it is not the chip's ALE) and a wait input (`bus_wait`) | the multiplexing is the pins' business; a pin-exact wrapper can be put around the core |
| **A cycle's address is later than the chip's pins** | below |
| **A bus wait input** `bus_wait` (the core only; the chip has no ready pin: its wait states come from MM alone, 3.1.1, [M p.228 - 229]). High in the clock that ends at the S in front of an external cycle's last state, it inserts one more wait state of the kind MM's are: the strobe stays low, the address and the write data stay, nothing is taken ([M p.495]: n lengthens only the times across the strobe's low level); it is looked at again at the next S. MM's programmed waits run first, the input is looked at only where the cycle would end; internal cycles, internal-ROM fetches, `J`'s address state and refresh ignore it. Everything else runs on through a wait as through an MM wait state (the time base, the clock chain, the interrupt controller; a refresh that falls due waits behind the cycle). Tied low, the core is the chip | a memory that answers later than an external cycle at m = 0 allows (a dynamic memory behind an arbiter, say) can stretch the cycle; the alternative, holding the CPU's clock enable, would stop the time base, the clock chain and the peripherals with it |
| **No early address in a doubled first state.** A cycle with a doubled first state (3.1.2), and the target fetch behind an external `J`, put their address and marker out at the S that ends T1, as every cycle does; the chip puts them out one state earlier and its ALE is two states wide (5.3). `J` to a target in the internal ROM shows its address state | the doubled state still holds the bus and starts nothing; the marker's fall, the address at it and every later edge are the chip's, so a latch on the marker's fall sees no difference |
| **A register that the transfer writes in some words and the pass in others is one flip-flop at the state boundary S** (PSW, SP, BP, Q, AD, SPC, PC) | the ring holds its source through the state, so the value is the same; an edge-triggered flip-flop has one edge |
| **The register file is single-port RAM with one access per state**, in phase 1 | the micro-program never asks for two ([A], 2.3) |
| The multiply / divide step writes its partial result through L into TB | the unit's structure is not known (chapter 8); this needs no second writer of TB |
| The tables (micro-ROM, decode, operand former) in block RAM | size |

**The address.** In the chip a cycle's address is on the pins from the S at the start of T1, 1.5 states before
ALE falls (5.1): where the first word transfers it, it is that word's own phase-1 transfer, visible from the
start of the phase because the chip's address latch is transparent (2.2). An edge-triggered core can show it at
the end of that phase, the H of T1, at the earliest: half a state after the chip. The core as decided loads its
address register at the S at the end of T1, 0.5 states before the end of its address strobe `bus_as` (high from
that S to H of T2, where the chip's ALE falls): **one state later than the chip's pins**, half a state behind what
an edge-triggered core could do. `bus_we` and the cycle's kind load with the address. The read data are taken at
the H of the cycle's last state, as in the chip; they must stand from that state's S (the pin latch is open in its
first half). A latch on the address strobe's fall sees no difference. The address is not shown from the start
of T1: with the wait input a slow memory does not need the earlier request.

---

**Outside the manual's instructions the core does the documented or the simplest thing, not what the chip was
seen to do** (decided; `open-questions.md` questions 5 to 9):
- a read of FFFEH / FFFFH through the 01 prefix by a form with a register destination returns the PSW (the chip
  returns the queue's head and a latch byte that no rule explains);
- `MOV STBC,#byte` and `MOV WDM,#byte` with a third byte that is not the complement: the write does not happen,
  the instruction takes its states (the chip was never measured). Any other write to FF44H / FF42H (MOV sfr,#byte,
  SET1 sfr.bit, a 16-bit write) does not write either: the two registers "can be written only by executing a special
  instruction" [M p.210; p.175 for WDM]. The circuit: one 8-bit comparison of the third byte with the fourth's
  complement in the operand former, kept with the write cycle's kind in the bus unit (one flip-flop: the instruction
  latch holds the next instruction by the write's data state), gating the SFR write enable for the two addresses; the
  cycle itself runs unchanged (`hdl/upd78312/README.md` 1.8);
- the manual's fault 12.3 (an saddr access behind an arithmetic instruction on certain SFRs goes to the SFR area
  [M p.527]) is not built, nor its fault 12.4 (an interrupt right behind POP PSW followed by an instruction of two
  or more bytes "may overrun" [M p.531]);
- the encodings 09 80 to 09 97 are not instructions of the µPD78312 (MOVW rp1,!addr16 / !addr16,rp1 are the
  µPD78312A's, Table 1-2 [M p.40]). Bits 1 - 0 of the second byte = 0 or 1 (09 80, 84, 90, 94 / 09 81, 85, 91, 95)
  load A from / store A to the address, as on the chip [C: function tests 1800 - 1827, 15 of 16 visible; the A28
  adsync records' 09 90 00 D1] (`generic-audit.md` row 1). 09 82, 86, 92, 96 run the chip's row `DECC`: C ← C − 1
  (the PSW unchanged), an external read at the next instruction's address (external whatever the address: from
  internal RAM too), and the byte read written to FFBBH, an external cycle [C: function tests 1804 - 1829, C − 1 in
  all 8; q22 11, 26, the read and the write; decided: no special handling, as the chip's
  designers added none]. **Not measured:** the write's high address byte (the probes saw A13, A12, A9, A8 = 1; the
  other four bits high are an assumption [O]), and test 1821's FFH at D104H, which nothing explains (8 item 22).
  09 83, 87, 93, 97 (the chip writes an unknown byte to an SFR) are a no-operation of four bytes: eight states, no
  bus cycle (the chip's 09 83 row without its write) [O; `hdl/upd78312/core_rows.txt` C1, its one override left: a
  value, not an address, is unknown; `generic-audit.md` row 3: open];
- an opcode the decode has no instruction for (5FH, and 2 509 two-byte opcodes behind the page bytes, such as
  02 E0H) is a no-operation of its length: three states, as NOP [O: the chip's behaviour is not
  known, no capture has one; `core_rows.txt` C2]. A request pending around one is taken at the boundary in front
  of it or behind it;
- the interrupt acceptance follows the rules of 3.6 as stated, also in the three single observations they do
  not explain.

**Decided on the manual or the simplest circuit where no measurement settles it** (`open-questions.md` questions
3, 4, 10, 11, 13, 14, 15): every string has the way out behind a complete element, XCHM and XCHBK as the others
(3.2.2); POP PSW that sets IE clears the scan counter as EI does; INTE0, INTE1 and NMI have the one measured
input circuit; /RESET gives the clock chain one defined start; PWM0's read-back as the manual has it and PWM1
as PWM0; the latencies known only to a range are named constants in one package, each with its range and source
in the comment; the rows no capture pins are held against the manual's count and their measured neighbours in a
table before they are built.

**The strings' way out is the core's own words.** The rows mark where a string leaves for a request (`xit`, 4.3)
but give that branch no target. Behind it the core runs five words of its own: PC and the branch target take the
string's own address (PC - 2), C is written back unchanged, no flag is written, and the branch is taken; the
request is taken at the next row's start. That gives what 3.2.2 states (the string is left behind a complete
element, the pushed PC is the string's address). The chip's state count for the way out is not measured; the
manual's second count beside MOVM's 2 + 7n, (4 + 7n) [M p.276, Table 10.1], is neither reproduced nor compared.

**The fetch from the internal ROM** is the simplest circuit on the shared address path (3.1.5), not the chip's
state for state: one to three states per stretch of ROM code differ in places. A gate against the chip's reset
captures therefore compares order, address and data of the cycles with a floating time offset (decided:
reset timing is not a design goal).

**The order of fetch and data cycles is 3.1.4's**, the two cases no record has built as stated there (the word
first) [O]. **The count unit's cycle ends** are 3.1.1's (a write one state in front of the read's edge): a property
of the bus unit's unit cycles; the write instant stays the core's (6.1) and the unit takes the write at its edge.

**The interrupt controller is the minimum** (`hdl/upd78312/README.md` 6, 16):
- the take on the scan's 2-state phase (3.6.3) and the read of a flag as it stood in its cycle's state 0 (6.1) are
  built; because the core's address comes one state behind the chip's pins (above), the read takes the flags of the
  state before at the S that ends the cycle's state 1: one stage more than the chip needs, the same bit [C: B12,
  B12b replayed on the core, every poll at the one chain phase the records' TMC0 cycles give];
- **the scan counter itself is not built**, only its 2-state phase: a request is offered to the sequencer in the
  state behind its flag, not by the level scan of 3.6.1, so the acknowledge latency is not the chip's and is not
  judged against a capture;
- the phase is cleared by the data state of a write to an interrupt or macro-service control register and by every
  state that sets IE (EI's rule of 3.6.2 for every IE set, POP PSW included); a return's clear three states behind
  its PSW (3.6.2) and macro service's clear belong to the scan counter and are not built;
- INTE0 - 2 are sampled at H by a pin register in the unit, as q54 places INTE2's sampling edge (6.9); NMI is taken
  at S into the controller's chain, which gives the measured total of 3.6.4 [O: the split; the totals are measured].

**Units not built yet:** the PWM unit (6.5) and macro service (3.7; an ISM
or CSE request is taken as vectored, so a program that uses macro service enters a vector it did not set up). The PWM
unit's SFRs read FFH and take no write (8 item 25). They are the chip's functions, described by the manual and the
records (`generic-audit.md` rows 18 - 20); not built is not "not needed". The A/D converter is built
(`hdl/upd78312/README.md` 17). The rest of what is not built (HALT / STOP, context switching, the PSW read's latch,
P4 / P5 and MM's memory modes): `hdl/upd78312/README.md` 6.

**Functions known from the manual only** (the count unit's pin modes 1 to 4 with their noise removers and COV /
CUF, the capture on EXIFn and TBF, the real-time port's TRG strobe, TO0, the serial I/O-mode reception, P4, P5
and MM's memory modes, the PWM's restart on MOD, the serial clock taps beyond the second) are built from the
manual's wording, marked as unverified, behind one generic for all of them, off by default: off, the core holds
only what a chip record has checked (decided; `open-questions.md` question 12; `generic-audit.md` rows 15, 16: the
count unit's mode 4 is the µPD78312A's by Table 1-2 [M p.40], a table this chip refutes once). P4, P5 and MM's memory modes are
not built yet: a later item, since they need a change in the bus unit (`hdl/upd78312/README.md` 6).

## 8. Not known

Each line: what is not known, and what is assumed (the simplest circuit). Apart from items 22, 24 and 32 (see
`generic-audit.md` rows 2, 5 and 1), none changes what a program can observe or what happens at the core's ports. The question list is capped at 15; 31 further open items are here, and three
found when the older files were retired (32 - 34).

**Structure that cannot be seen from outside**
1. The multiply / divide unit's structure: a 16-bit shift register Q and one step per state assumed; the state
   counts and results are measured (3.4.8).
2. Whether SP has a counter also where PUSH PSW does not force it: one counter assumed for all stack rows.
3. Whether the register file could do two accesses in a state: one port assumed; the rows never need two.
4. In which phase a transfer writes PSW, SP, BP, Q, AD, SPC, PC: the value is the same either way.
5. How the 4 states from a clear of the scan counter to the sequencer divide (clear, hand-over): 2 + 2 assumed.
6. Whether a waiting sequencer takes a request in the state the opcode's fetch ends or one later: the same on
   every capture; the first assumed.
7. Why an acknowledged vectored request releases HALT one state later than the others, why the return's ISPR
   reset is one state late and three states are held: built as measured.
8. The six states between NMI's pin and the sequencer as a circuit: a shift chain assumed.
9. Why a queue latch is free two states after its byte is taken with code in the internal ROM and one state
   outside: not built; the core frees a place as with external code (3.1.5).
10. Why CRF10 / CRF11 come one count clock later than CRF00 / CRF01; why a timer read returns the count one clock
    behind: built as measured.
11. The cause of the three-state minimum and of the 282 words without a job: built as empty words.
12. Whether the vector read is a 2-state cycle and a word or a 3-state cycle; in which word `MOV A,!addr16` takes
    its bytes; where BRK stops the prefetch; whether a shift keeps its value in TB: each gives the same states.
13. How the 7 oscillator periods from ALE's fall in the CK1 write's second state to the next state's S divide
    (2.1): 4 in that state's second half, then a state of 2 + 1 assumed.
14. What "RAM PROTECT" and the "Reset F/F" of [M p.212] gate: not built.

**Pins, given up by chapter 7**
15. Where the address drive ends in a read: at /RD's fall, as [M p.489].
16. /RFSH's edges within the refresh cycle and the "refresh mode" /WR timing [M p.495]: the manual's, for all
    writes while RFEN = 1.
17. The wait states' effect on the strobes: the manual's (1.5 + n) T; the cycle lengths are measured.
18. The switching spike in front of some ALE pulses and the glitch of [M p.525]: analog, not built.
19. The oscillator's start-up after STOP and a cold start's delay: analog, an input.
20. The fraction in NMI's 6.45 states and in INTE2's sampling instant: pin delays, not built.

**Not reachable, or one observation**
21. A store to 0000H - 1FFFH appeared as an external write in the captures of one day and never again: the
    internal 2-state cycle is built.
22. The 09 82 forms (the chip's row `DECC`, built): the high byte of the write's address (FFH assumed: A13, A12, A9,
    A8 = 1 seen, the other four bits not probed), and function test 1821 (09 92: besides C - 1 the chip leaves FFH
    at D104H, which no rule gives; the core leaves 0BH there, the one byte of its itest exception) (`generic-audit.md`
    row 2).
23. Four TRG calls in thirty that the remover's rule does not reproduce, and one INTE2 capture in 205: stimulus
    timing; the rule is built.
24. RFM's bit 6: read by an instruction it is 0, as the manual draws it [M p.238; C: q24 54, 55], and the core
    reads bits 6, 5, 3, 2 as 0. A 16-bit macro-service transfer of MM / RFM into internal RAM stored 40H as the high
    byte in three of four transfers (q31 41: 00, 40, 40; q31 43: 40), into external memory always 00H (q31 40, 42;
    q35 13): **open**; no circuit of the refresh logic fits these records (`generic-audit.md` 2.2). Macro service
    is not built, so the core cannot show it.
25. An access to an SFR address without a register ("malfunction may occur" [M p.71]): a read gives FFH, a write
    does nothing.
26. The external access area FFB0H - FFBFH (1 + m states [M p.201]): the manual's.
27. The reset sequence with the vector in external memory (41 states [M p.221]): the internal sequence's order;
    the count follows the two byte cycles of 3.1.1 (23 states to the first prefetch at m = 3). The manual's 41,
    and its counts for a vectored entry and BRK with an external vector, are not reproduced (they fit no single
    byte-cycle length, and no capture has an external vector).
28. Standby entered from code in the internal ROM, and a release by /RESET: as from external code; /RESET as a
    reset.
29. The "extra" STF of [M p.523] on /CTS or TXRDY: built as the transmitter's rule of 6.8 gives it.
30. The take on the scan's phase for the sources other than STF and TMF0: the same rule (3.6.3).
31. Division by 0 is documented nowhere for this family; the measured results are built (3.4.8).
32. 09 90 (`MOVW !addr16,AX` of the µPD78312A) stored nothing in one program (W16, `fw/periph/wdt.asm`): on this
    chip it is a load of A (bits 1 - 0 = 0), as the core runs it (chapter 7).
33. A fetch from FF00H - FFFFH ("cannot be instruction-fetched" [M p.424, p.433 - 434]): never measured; the core
    fetches through the same address decode as any address (an SFR read).
34. UDCn and CRnn after /RESET: "not affected" [M p.97] against "undefined" [M p.72, p.222]; not measured: kept.
