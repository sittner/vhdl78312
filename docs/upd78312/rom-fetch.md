<!-- Copyright (C) 2026 Sascha Ittner -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# µPD78312: the fetch from the internal ROM as one circuit

A study of one circuit for the fetch from the internal ROM, held against the stored captures. Tags as in `cpu.md`
(`[M p.N]` the user manual by PDF page, read as images for it: 35, 51, 233, 234, 280, 495, 496; `[C: ...]` a stored
capture; `[L]` reasoning). The Python machine was not run and not read. Sections 0 and 1 were committed before any
capture was held against them (section 4 says what was looked at before that commit).

---

## 0. The path, drawn

What the manual draws [M p.35, the block diagram]: a bar with two inputs, the ALU's output and the 16-bit ring; the
bar's output is one 16-bit line that goes to SPC, up to BUS CONTROL (A8 - A15, AD0 - AD7) and into the internal ROM's
address input. The ROM's 8-bit output joins the 8-bit line from BUS CONTROL's AD0 - AD7 and goes into the
instruction queue. The queue has no line back to the bar. Call the bar's output **the path P**.

```
                    ring (16)            ALU output (16)
                       |                      |
                       +-------> BAR <--------+          phase 1: a transfer (ring -> AD, SPC)
                                  |                       phase 2: a pass's output (`ad`, `spc`)
            SPC -----drives------>|  (the path P, 16)     SPC drives P when nothing else does
             ^  <-----loads-------+
             |                    +------> BUS CONTROL: AD (address register) -> pins A8-15, AD0-7, ALE
             | +1 per fetch       |
             |                    +------> RA: the ROM's address register (13 bits)
             |                                 |
             |                            INTERNAL ROM 8K (synchronous: RA at H, byte out at the next S)
             |                                 | 8
             |        pins AD0-7 -> pin latch -+-> QUEUE (3 places) -> decode / operand former -> ring
```

Per phase of a state (S = the address edge, H = the middle; phase 1 = S to H, phase 2 = H to S; `cpu.md` 2.2):

| Who | Phase 1 (S to H) | Phase 2 (H to S) |
|---|---|---|
| a word's transfer into AD or SPC (`SP>AD`, `RB>AD`, `L>AD`, `R0>PC,SPC`, ...) | drives P from the ring | — |
| a cycle word's operand address (`Ra(1)`, `Wa(0)`, `Ra(bit)`, `Ra(VEC)`) and a doubled first state (`dbl`) | drives P (the address is on the pins from S) | holds it |
| an external cycle, states T2 ... Tlast | holds its address on P (A8 - 15 show it for all its states) | holds it |
| an internal cycle (internal RAM, SP / PSW, a ROM data read, a store to 0000H - 1FFFH, SFR), states after its first | nothing (its address went out in its first state) | nothing |
| the ALU's pass marked `ad` / `spc` | — | drives P from the ALU's output into AD / SPC |
| SPC | drives P when nothing above does | — |
| RA (the ROM's address register) | loads P at H when SPC drove it (a fetch) or a ROM data read's address is on it | — |
| the queue | — | loads the ROM's byte at S (the end of the state after the fetch) |
| AD | transparent from P in phase 1 (`cpu.md` 2.2) | holds |
| refresh | drives nothing on P (no address, no ALE [M p.234 Figure 8-6]) | nothing |

---

## 1. The circuit (fixed before the hand checks)

### 1.1 Registers

| Register | Bits | Loads at | Holds |
|---|---|---|---|
| SPC | 16 | S | the address of the next code byte; loaded by a transfer or a pass at a branch [M p.35]; counted at the S that ends a fetch's state |
| RA | 13 | H | the ROM's address register: the path's value in a state in which SPC or a ROM data read drives it |
| (ROM output) | 8 | — | ROM[RA], valid from the S behind the H that loaded RA |
| the queue | 3 x 8 | S | as for external code (`cpu.md` 3.1.3); for ROM code the ROM output takes the pin latch's place |
| "external cycle in hand" | 1 | S | already in the bus unit (the cycle in hand, its kind and state count, `cpu.md` 3.1) |

Nothing else: no "address state" flag, no "given-up fetch", no delay counter, no special case per cycle kind beyond
the ownership table 1.2.

### 1.2 Who owns P, per cycle kind (the first "say exactly")

P is **owned** in a state when, in that state's phase 1, anything other than SPC drives it or holds it:

| Cycle kind / word | Owns P in |
|---|---|
| a word that transfers into AD or SPC | its state |
| an external data cycle (read or write, 4 + m states), with or without a doubled first state | **every state from its first (the doubled first state, else T1) to its last** |
| an internal data cycle (internal RAM, SP / PSW, a ROM data read, a store to 0000H - 1FFFH: 2 states; SFR: 3 or more) | **its first state only** |
| `ack` (bus held, no ALE), refresh (3 states, no ALE) | no state |
| `J` (the branch word) | no state of its own: P carries SPC, which holds the target (loaded by the word in front); the fetch in `J` is an ordinary fetch, shown at the pins as the address cycle with ALE [C: `cpu.md` 3.1.4] |

Ground, from the record and the manual, not from a fit: the pins show an external cycle's address on A8 - A15 for
all its states and, between cycles, the page of the prefetch pointer [`cpu.md` 5.4; M p.496: "Upper Address" held to
the cycle's end]: the pins follow P, and P holds the cycle's address for its whole length. No mask-ROM fetch starts
while an external data cycle is on the bus (the reading "fetches go on in a data cycle's later states" is refuted on q5,
q5b, q41, q50). An internal cycle's address leaves through P only in its first state (ALE with the
address byte, nothing driven in the data phase, `cpu.md` 5.4); a fetch has its address state in an internal-RAM
cycle's second state (`cpu.md` 3.1.5, the rule "begins one state later"). Refresh: ROM fetches do not wait for it
(`cpu.md` 3.1.6). **The starting premise "fetches run beside an external data cycle" is not what the record says**;
the circuit takes the record.

### 1.3 The fetch's slot (the second "say exactly")

**The fetch's slot is phase 1** (S to H), the phase in which every address is transferred (`cpu.md` 2.2: a word's
transfer, an address into AD included, is phase 1). Phase 2 belongs to the ALU's output (`ad`, `spc`). One slot per
state gives one byte per state in an undisturbed run [M p.280: "When program in internal ROM: (state count) + 1 x
(execution instruction byte count) - (idle state count)"; "when the peripheral bus is idle, the OP code is fetched
... concurrently with instruction execution"].

### 1.4 The rule (one)

**A fetch takes place in state n when (a) SPC is in 0000H - 1FFFH and the code is not cut off by `stop`, (b) P is
not owned in n (1.2), and (c) one of the queue's three places was free at the end of n - 1 (the external code's
condition, `cpu.md` 3.1.4; a byte of a fetch in n - 1 occupies its place).** Then: SPC drives P in phase 1 of n, RA
loads at H(n), the byte enters the queue at S(n + 1) and is usable in n + 1, SPC counts at S(n + 1). A fetch that
does not take place is not "given up": nothing has happened, and the same address goes out in the next state that
meets (a) - (c). A data cycle never waits for a fetch.

**(c) in a branch word's state** (added with the core built from this rule): read literally, (c) would
refuse `J`'s fetch when the queue was full at the end of n - 1. `J` empties the queue in its own state (`cpu.md`
3.1.4) and is the target's first fetch (`cpu.md` 3.1.5), so the places it empties count as free for (c): `J`'s
fetch always takes place, as `Jf`'s external fetch does.

Consequences, read off the rule (not added):
- a run: a fetch in every state, the next fetch's address in the state the byte before arrives: one byte per state;
- behind an external cycle the first fetch is in the state after the cycle's last; behind an internal cycle in its
  second state; behind a branch in `J` itself;
- a ROM data read (2 states) owns P in its first state; RA takes its address at that H and its byte is the read data
  in the second state (the data state): the ROM's own port serves it with the same register, and a fetch can run in
  the data state;
- a refresh costs ROM code nothing; it delays only the data cycles that wait for it (`cpu.md` 3.1.6).

### 1.5 Queue rules used (as for external code)

From `cpu.md` 3.1.3 and the bench's statements on the queue, used as they stand:
- three places; a byte is usable from the state after its fetch;
- a byte taken in state k frees its place for a fetch in k + 1 (`cpu.md` 3.1.4: "free at the end of the state
  before");
- a row starts when its opcode (a page byte with its second byte) is usable; a one-byte instruction frees its
  opcode's place at its row's first state; an instruction of four bytes frees its first byte's place at its row's
  first state (a statement of the bench); `$k` takes the instruction's first k bytes at the end of its word, `^k`
  waits for them and takes none (`cpu.md` 3.1.3);
- **not added**: the list's "a latch is free for the next fetch two states after its byte is taken" (`cpu.md`
  3.1.5). With the rule above the free place is used one state after the take, as with external code (2.x checks
  whether that is what the chip shows).

### 1.6 What stays as it is

- Code in internal RAM: a 3-state cycle on request that holds the sequencer (`cpu.md` 3.1.5, first part). Not
  merged with the ROM.
- External code: fetch cycles are external cycles (4 + m states) and own P as in 1.2.
- The rows, the tail, the words without a job, the data cycles' rules of `cpu.md` 3.1.2.

### 1.7 What it costs (the build)

- RA: 13 flip-flops, which a block RAM with a registered address has anyway.
- "P owned" (1.2): an OR of four signals the bus unit already has (the word's AD / SPC sink, a cycle word or `dbl`
  in its first state, "an external cycle in hand"); about 3 LUT.
- (a): SPC[15:13] = 000 (1 LUT); (c): the external code's free-place condition, shared.
- SPC's count enable: one more OR term (1 LUT).

About 5 LUT and the 13 address bits of the ROM's block RAM: under the 30 LUT set for it. Nothing is special-cased.

---

## 2. The hand checks

### 2.0 How the captures are read

- Cycles from the stored pod records with the script of appendix A (read only; derived from
  `hdl/upd78312/tools/capread.py`): `python3 -I cyc.py q59b N FROM TO` for
  `build/itest/bq/q59b/test_N.npz`, `cyc.py - FILE.npz FROM TO` for any record. Time in states of 166.7 ns from the
  marker write's ALE fall (q59b, q41); the reset record from /RESET's rise in 666.7 ns states (fXX / 8).
- A cycle whose ALE falls at time f has its first state T1 = f - 2 (ALE falls at H of T2, `cpu.md` 5.1; state n
  runs from n + 0.5 to n + 1.5 in the tool's time); a doubled first state is T1 - 1; a branch to a ROM target
  shows its address cycle with ALE rising at H of `J` and falling at H of `Jf`, so `J` = f - 2. This reproduces the
  per-step numbers of the q59b record (2F@54: the push's ALE fall at 54.05).
- Rows from ucode-rows.md 3 (words, `$k`, `^k`, tails); queue rules 1.5; ownership 1.2; the rule 1.4. "F a (b)" in the
  tables: a fetch with its address in this state, of the byte at address a, value b, usable in the next state.
- All q59b and q41 tests start with `CALL !target` from external code at C2xx: `J` in state 50 (q41: 26), `Jf`
  51, the pushes' T1 at 52 and 56 (q41: 28, 32), the CALL's row ends in 58 (q41: 34); every one of these is on the
  pins in every capture used. The circuit does not move them (they are the row's).

### 2.1 A store to external RAM (q59b 54 against 55: two 4-byte stores of A to a based, indexed address)

Two stores of the same form follow each other; test 54 enters at the first, test 55 at the second. Row `row 4
MOV [X8],R8`: `^4 · RX>TA $4 · I>TB add.w ad · gap · R1>DO dbl · Wa(AD)`. Test 54:

| State | Word | P | Fetch | Queue / note |
|---|---|---|---|---|
| 50 | CALL `J` | SPC | F (store 1's byte 1) | emptied at `J`; address cycle at the pins |
| 51 | `Jf` | SPC | F (its byte 2) | |
| 52 - 59 | the pushes (T1 52, 56) | owned | — | |
| 59 | store 1 `^4` (row starts) | owned | — | byte 1's place freed (4-byte row) |
| 60 | `^4` stands | SPC | F (its byte 3) | |
| 61 | `^4` stands | SPC | F (its byte 4) | |
| 62 | `^4` met | SPC | — (full: bytes 2 - 4) | |
| 63 | `RX>TA $4` | SPC | — | three bytes taken at its end |
| 64 | `I>TB add.w ad` | SPC (the pass is phase 2) | F (store 2's byte 1) | |
| 65 | `gap` | SPC | F (its byte 2) | |
| 66 | `R1>DO dbl` | owned | — | |
| 67 - 70 | `Wa(AD)` (word 67 - 69), write T1 67 | owned | — | |
| 70 | store 2 `^4` (row starts) | owned | — | byte 1 freed |
| 71, 72 | `^4` stands | SPC | F (its byte 3), F (its byte 4) | |
| 73 - 76 | `^4` met, `$4`, `ad` (F: the next instruction's byte 1), `gap` (F: its byte 2) | | | |
| 77 | `dbl` | owned | | |
| 78 - 81 | write T1 78 | owned | | |
| 81, 82 | RET's first word, its pop T1 82 | | | then pop T1 86, `J` 91, the return's fetch T1 92 |

Chip (`cyc.py q59b 54 -5 175`): `J` 50, pushes 52 / 56, store 1 doubled state 66 and T1 67 (ALE 2.11 states wide,
falls 69.02), store 2 T1 78 (80.06), pops 82 / 86 (84.00 / 88.03), the return fetch T1 92 (93.98, ALE two states
wide). **Every cycle as the circuit places it.** Test 55 (entry at store 2, the same table from state 59 with the
store 2 row): store T1 67 (chip 69.02 - 2 = 67), pops 71 / 75 (72.96 / 76.99), return fetch 81 (82.94): **every
cycle agrees.** Step: 78 - 67 = **11** (chip 11, list 12).

### 2.2 A table read from external memory (q59b 46 against 47: a 4-byte read of A from a based, indexed address)

Row `row 4 MOV R8,[X8]`: `^4 · RX>TA $4 · I>TB add.w ad · gap · Ra(AD) · Rd`, tail D>R0. Behind it a 2-byte shift
of a register by 4 (`row 2 SHIFT R8,IMM`, 4 + 3 x 4 = 16 states), a 2-byte OR of A with an immediate byte (`— · R0>TA
$2 · I>TB op.b!`) and a 4-byte store of the form of 2.1. Test 46 enters at the table read, test 47 at the shift.

| State | Test 46 (entry at the table read) | Test 47 (entry at the shift) |
|---|---|---|
| 50 / 51 | F (the read's bytes 1, 2) | F (the shift's bytes 1, 2) |
| 59 | `^4` (row starts) | `shl` `$2` (row starts) |
| 60 - 62 | F (the read's bytes 3, 4); `^4` met in 62 | F (the OR's two bytes, the store's byte 1); then full |
| 63 - 65 | `$4`, `ad` (F: the shift's byte 1), `gap` (F: its byte 2) | the shift's words |
| 66 - 69 | the read, T1 66, owns P 66 - 69 | the shift |
| 70 - 85 | `shl` (F: the OR's two bytes and the store's byte 1 in 70 - 72, then full) | 75 `or` row; `$2` in 76; F (the store's byte 2) in 77 |
| 86 - 88 | `or`; `$2` in 87; F (the store's byte 2) in 88 | 78 store row; F (its bytes 3, 4) in 78, 79; `^4` met 80; `dbl` 84; **T1 85** |
| 89 - 96 | store row 89; `^4` met 91; `dbl` 95; **T1 96** | |

Chip (`cyc.py q59b 46 44 140`, `47`): test 46 read T1 66 (67.97), store T1 96 (98.02): **agrees**; test 47
store T1 **86** (87.94): the circuit is **one state early**. Test 48 (entry at the OR, then the store): the
circuit gives T1 69, chip 69 (71 - 2): agrees. Step of the table read: circuit 96 - 85 = **11** (chip 10, list 12);
step of the shift: circuit 16, chip 17. The two together: 27 = 27. The state the circuit misses lies in the stretch
`shl` / `or` / store entered straight behind the CALL (test 47); the same stretch behind the table read (test 46)
agrees.

### 2.3 `mov A,!addr16` from external RAM (q59b 7 against 8: a 4-byte read of A from an absolute address)

Row `row 4 MOV R8,addr16`: `^4 · gap · gap · Ra(1) $4 · Rd`, tail D>R0; the bytes leave the queue when the cycle
starts (`cpu.md` 3.1.3). Behind it a 4-byte table read of the form of 2.2 whose table is in the internal ROM (a ROM
data read), a 2-byte AND of two registers, and a 4-byte branch on a bit of an internal-RAM byte (`row 4 BF
bit(saddr),TGT`, taken). Test 7 enters at the absolute read, test 8 at the table read.

| State | Test 7 (entry at the absolute read) | Test 8 (entry at the table read) |
|---|---|---|
| 50 / 51 | F (the read's bytes 1, 2) | F (the table read's bytes 1, 2) |
| 59 - 62 | `^4`, F (bytes 3, 4), met in 62 | `^4`, F (bytes 3, 4), met in 62 |
| 63 - 65 | gap, gap (full), **read T1 65** (owns 65 - 68) | `$4`, `ad` (F: the AND's byte 1), `gap` (F: its byte 2) |
| 66 | | **ROM read T1 66** (owns 66 only) |
| 67 - 70 | | `Rd` (F: the branch's byte 1), `and` row 68 - 70 (F: its bytes 2, 3) |
| 69 - 72 | F (the table read's bytes 1, 2); row starts 71 (byte 1 freed); F (its bytes 3, 4) | 71 `bf` row (byte 1 freed), 72 `$4` stands for byte 4 (F), met 73 |
| 73 - 76 | `^4` met 73, `$4` 74, F (the AND's bytes 1, 2) in 75 / 76 | 75 **bit read T1 75** (internal RAM) |
| 77 | **ROM read T1 77** | 80 **`J` to the branch target** |

Chip (`cyc.py q59b 7 44 160`, `8`): test 8 ROM read T1 66 (67.97), bit read 75 (76.99), `J` 80 (81.98): **agrees**.
Test 7: external read T1 65 (67.01): agrees; ROM read T1 **76** (78.05), bit read 85, `J` 90: the circuit is **one
state late** from the ROM read on. To meet 76 the chip must fetch one of the table read's four bytes during the
external read's states 66 - 68, which 1.2 forbids. Step: circuit 77 - 66 = **11** (chip 10, list 11).

### 2.4 The reset capture (the mask ROM's reset routine)

No reset capture has a CALL in ROM code: the code behind the reset is external (2000H). The ROM part of every reset
capture is the mask ROM's reset routine, two instructions of three bytes each: an SFR write with an immediate byte
(`row 3 MOV sfr,IMM` = `$3 · I>DO dbl · Wa(0)`) and a branch to the external code (`row 3 BR TGT` =
`$3 · TG>PC,SPC · J · Jf`); it is the place where B was refuted. States from /RESET's rise at fXX / 8 (`cyc.py` on
the monitor's warm reset capture `reset_0`, the times divided by 4; the same in `capread.py dump`): the vector read
T1 6 (ALE falls 8.22), the branch's address cycle `J` 11 (13.20), the SFR write T1 18 with its doubled state 17
(20.22, ALE two states wide), the first external fetch at 2000H T1 26 (28.20, ALE two states wide: `J` 25). Refresh
is on after /RESET (RFM 10H); its request is in state 14 (the machine's `RF_DLY`, fitted on the captures; a 3-state
cycle without ALE).

| State | Word | P | Fetch | Note |
|---|---|---|---|---|
| 11 | reset `J` | SPC | F (the SFR write's byte 1) | |
| 12 | `Jf` | SPC | F (its byte 2) | |
| 13 | the SFR write's `$3` stands | SPC | F (its byte 3) | |
| 14 | `$3` met (three bytes taken) | SPC | — (full) | refresh 14 - 16 (owns no P) |
| 15 | `I>DO dbl` wants the bus: stands (refresh) | SPC | F (the branch's byte 1) | |
| 16 | stands | SPC | F (its byte 2) | |
| 17 | `dbl` | owned | — | chip: 17 |
| 18 | `Wa(0)`, SFR T1 18 (3 states) | owned | — | chip: 18 |
| 19 | `Wa(0)` | SPC (an internal cycle owns its first state only) | F (its byte 3) | |
| 20 | `br` `$3` met | | | |
| 21, 22 | `TG>PC,SPC`, `J` (address 2000H out) | | | |
| 23 | `Jf`: the fetch's T1 | | | **chip 26** |

**The circuit is three states early** from the `br` on (the chip's `J` is 25). The list reaches 26 by giving up the
fetch whose byte would come in the doubled state and by keeping the ROM off the path for the whole SFR cycle (an
address state of its own in 21). With 1.2 extended to "an internal cycle owns all its states" the circuit would
still be one early (fetches 15, 16, 21: `J` 24); only the lost byte gives 26. Neither is in the circuit.

### 2.5 The CALL's pushes, and one stretch of q41

The pushes themselves are the CALL row's and are on the pins where the row puts them in every capture of 2.1 -
2.6 and in q41. What the circuit decides is the first ROM row behind them:

| Capture | First row behind the pushes | Circuit | Chip |
|---|---|---|---|
| q59b 54, 55, 49 | a 4-byte store (`^4` met in 62) | store T1 67 | 67 |
| q59b 8, 46 | a 4-byte table read | read T1 66 | 66 |
| q59b 7 | `mov A,!addr16` | read T1 65 | 65 |
| q59b 48 | a 2-byte OR of A with an immediate byte, then the store | store T1 69 | 69 |
| q59b 47 | the shift of a register by 4, the OR, the store (2.2) | store T1 85 | **86** |
| q59b 0 | a 2-byte read of A from an internal-RAM byte (`mov A,saddr`, `$2 · Ra(1) · Rd`; both bytes in from `J` / `Jf`) | internal read T1 60 | **62** |
| q41 6 | a 3-byte load of a register pair with an immediate word (`movw rp,#word`), a 3-byte add of an immediate word to AX (`addw AX,#word`), RET | the RET's pop T1 45 | **46** |

q41 test 6 (`cyc.py q41 6 -2 140`; a short routine of these three instructions): `J` 26 (F: the `movw`'s byte 1),
`Jf` 27 (F: its byte 2), pushes 28 - 35; `movw` row 35 (`— · $3 · I>R0`): F (its byte 3) in 36, `$3` met and taken
in 37, F (the `addw`'s byte 1) in 38 (the place is free one state after the take, 1.5), `addw` row 39 - 43 (`— ·
R0>TA $3 · I>TB op.w! · gap`; F (its bytes 2, 3) in 39, 40; `$3` met in 41), RET 44, its pop T1 45. Chip: pops 46 /
50 (48.00 / 52.03), the return's fetch T1 56. **One state early.** The list's "a latch is free for the next fetch
two states after its byte is taken" gives the chip's 46 here (F: the `addw`'s byte 1 in 39): this is the rule the
study was not to add; it does not come out of the circuit. In 2.1 the same rule would put the second store one state
late (F: store 2's byte 1 in 65, `dbl` 66 owns P, its byte 2 not before 71: T1 79 for 78).

### 2.6 A whole call through the mask ROM (q59b 0) and a later entry into it (q59b 41)

Test 0 enters the called routine at the `mov A,saddr` of 2.5 and runs it to its RET; it was worked state by state
from `J` 50 to the next call's first push with the rows of `ucode-rows.md` (the BF / BT rows taken or not taken as
the pins show; `mov1`, `not1` on PSW bits with the `bit(sfr)` rows; 45 instructions); compared at every cycle the pins
show (`cyc.py q59b 0 48 380`). On its way it passes the stretch of 2.3 (the absolute read, the table read in the
internal ROM, the taken bit branch).

| Cycle (pins), in the capture's order | Chip T1 / `J` | Circuit | Off |
|---|---|---|---|
| the internal-RAM read of the first instruction (`mov A,saddr`, 2.5) | 62 | 60 | -2 |
| two ROM data reads | 80, 88 | 79, 87 | -1, -1 |
| `J` of a taken branch on the PSW's UF bit (`bf UF`), to the `mov A,!addr16` of 2.3 | 102 | 101 | -1 |
| the external read of that `mov A,!addr16` | 109 | 108 | -1 |
| 2.3's ROM data read, its bit read (internal RAM), its branch's `J` | 120, 129, 134 | 120, 129, 134 | 0 |
| an external read of A from a register-based address with a displacement (`mov A,[DE+disp]`) | 191 | 189 | -2 |
| an internal-RAM bit read, the `J` of its taken branch | 215, 220 | 214, 219 | -1 |
| `J` of a taken branch on a bit of A (`bf A.bit`) | 234 | 232 | -2 |
| an external read | 262 | 259 | -3 |
| two external stores | 300, 312 | 298, 311 | -2, -1 |
| pops, the return's fetch | 316, 320, 326 | 315, 319, 325 | -1 |
| **call length, push to push** | **316** | **315** | **-1** |

Test 41 (`cyc.py q59b 41 48 240`) enters the same routine further on, at a stretch that runs twice through an external
read of the `mov A,[DE+disp]` form, a table read of the form of 2.2 from external memory and two 4-byte stores of
the form of 2.1: in the first pass the table read is that of 2.2, with its shift, OR and store, then a 1-byte move
into A and the second store; in the second pass the table read is followed by the two stores of 2.1. Chip / circuit,
T1 of each data cycle in the capture's order: read 1 84 / 84, table read 1 93 / **94**, stores 1 and 2 123 / **124**,
135 / **137**, read 2 145 / **146**, table read 2 154 / **156**, stores 3 and 4 165 / **167**, 176 / **178**, pops
180 / **182**; **call length 180 on the chip, 182 in the circuit (+2)**. Where it grows: behind each external read the
next 4-byte row's last byte comes one state later than on the chip (as in 2.3), and between stores 1 and 2 (the 1-byte
move between them) the circuit has 13 states for the chip's 12.

---

## 3. Result

| Case | Chip | List (`cpu.md` 3.1.5) | Circuit |
|---|---|---|---|
| store to external RAM, q59b 54 / 55 (step, states) | 11 | 12 | **11** (both captures every cycle) |
| table read from external memory, q59b 46 / 47 | 10 | 12 | 11 (46 every cycle; 47 one state early) |
| `mov A,!addr16`, q59b 7 / 8 | 10 | 11 | 11 (8 every cycle; 7 one state late) |
| reset capture: first external fetch (T1, states from /RESET) | 26 | 26 (28 / 28 captures) | **23** (3 early) |
| q41 test 6: the RET's first pop (T1) | 46 | 46 (q41 12 / 12) | **45** (1 early) |
| q59b 0: first data cycle behind the CALL (T1) | 62 | not worked | 60 |
| a whole call (q59b 0), push to push | 316 | 322 (312 with B + RD, refuted) | **315** |
| the same call entered further on (q59b 41), push to push | 180 | 195 (188 with B + RD) | **182** |

(The list's numbers: `open-questions.md` question 1 and the earlier core document that `cpu.md` replaced; not re-worked here.)

**Verdict under the stop rule.** The circuit is **not** at least as good as the list on these cases: it is better on
every q59b case (equal on one) and on both call lengths (-0.3 % and +1.1 % against the list's +1.9 % and +8.3 %),
and worse on the two older cases the list reproduces exactly (reset capture 3 states early, q41 one state early). By
the second clause it is **kept**: the residual is one to three states in a sequence, 0.3 % / 1.1 % of a
call through the mask ROM, inside the list's 1 % to 4 %; no bus cycle is added or lost and no result changes in any case
worked (the cycles, their addresses and their order are the chip's in all of them). No rule was added after the
commit of section 1, and the one allowed variant was not taken: the fetch's slot in phase 2 is not the natural
reading (phase 2 is the ALU's output onto P, `ad` / `spc`), and on 2.1 it puts the first store one state late (the
bytes of `J` / `Jf` usable in 52 / 53, `^4` met in 63, T1 68 for 67).

**What the reset captures' gate must tolerate.** The circuit runs the reset routine three states (fXX / 8: 2.0 µs)
shorter: the first external fetch at state 23 instead of 26, and from there every cycle of the external code three
slow states early as long as nothing else moves. The refresh requests stay on the time base (every 16 states from
state 14), so the refresh cycles fall three states later against the code: where a refresh takes the slot of a
thrown-away prefetch on the chip it may cost its 3 states in the circuit and the other way round. The gate must
therefore compare cycle order, addresses and data, and times with an offset that may change at each refresh by up
to 3 states (not worked out; 4.4). q41: one state per call of a short ROM routine like that of 2.5 (test 6); the other older mask-ROM
captures (q5, q5b, q6b 38 / 42, qx 13, s3 0, q50) were not worked.

**What the observations point at (not rules, not tried).** (1) In the reset routine the chip behaves
as if the byte whose fetch ends in a doubled first state is lost and an SFR cycle keeps the ROM off for its three
states; at the CALL's `Jf` the byte that ends in the first push's T1 is kept (2.1). (2) Behind an external read the
chip has one ROM fetch more than the circuit (2.3, 2.6 test 41), behind an external write none (2.1). (3) The q41
stretch wants the place free two states after its take, the q59b stores one. (4) In [M p.35] the ROM's 8-bit output
joins the AD0 - AD7 line into the queue: the states in which the chip seems to lose a byte or to refuse a fetch are
states in which AD0 - AD7 carry an address or write data. That is a second shared resource; the circuit studied here has
one, so it was not used.

### 3.1 Proposed text for `cpu.md` 3.1.5 (second part), if the circuit is taken

> **Code in the internal ROM** (0000H - 1FFFH). "ALE is activated except when internal ROM is accessed" [M p.51];
> "when the peripheral bus is idle, the OP code is fetched ... concurrently with instruction execution", one state
> per byte [M p.280]. The ROM is a synchronous memory on the 16-bit address path P (the bar of [M p.35]): its
> address register RA loads P at H, its byte enters the queue at the next S. **A fetch takes place in state n when
> SPC is in the ROM, no `stop` holds, P is free in n's phase 1 and a queue place was free at the end of n - 1;**
> then SPC drives P, the byte is usable in n + 1 and SPC counts. P is not free in a state in which a word transfers
> into AD or SPC, in a data cycle's first state (or its doubled first state), and in every state of an external
> cycle; an internal cycle's later states, `ack` and refresh leave it free. A data cycle never waits for a fetch; a
> fetch that does not take place is simply not done. A branch's `J` is the target's first fetch (the address cycle
> at the pins). [rom-fetch.md] Residual against the chip: q59b exact on the stores, one state per table read or
> `mov A,!addr16` behind an external read, a whole call through the mask ROM -0.3 % / +1.1 %; the reset routine
> three states short, q41's short routine of rom-fetch.md 2.5 one state short (rom-fetch.md 3). Cost: RA (in the ROM's block RAM) and about 5 LUT.

and in open question 1: "(b) done on paper (rom-fetch.md): kept under the residual clause; the reset and q41
residuals are the price; (c) is dropped".

---

## 4. What could not be checked, and the order of work

1. **Order of work.** Before section 1 was written down, the study read the cycle list of one capture (q59b 54,
   while writing the reading script and checking it against the q59b record's per-step table) and noticed that the stores fit "an
   external cycle owns P for all its states". The ownership was then written from the record (`cpu.md` 5.4), but it
   was not chosen blind. No other capture was opened before the commit.
2. The starting premise "fetches run beside an external data cycle" was not found in the record, which says the
   opposite (1.2). The circuit took the record.
3. The queue rules of 1.5 (which byte's place is freed when) are read from the bench's statements and `cpu.md`
   3.1.3, not from the machine's code. A different reading of "free at the end of the state before" moves
   single states in every case.
4. The reset gate's behaviour with refresh against a code shifted by three states was not worked (3).
5. The PSW-bit forms (`bf UF`, `mov1 CY,UF`, `not1 CY`) were run with the `bit(sfr)` rows of ucode-rows.md 3 (the
   same length as the `bit(R8)` rows); that these are the rows the decode gives was not checked.
6. Test 0 and test 41 were worked once, by hand, over 45 and 20 instructions; a slip of one state in one place is
   possible. The per-cycle offsets in 2.6 are the check that exists: each was read from the pins. The instruction
   counts are the hand work's, not the capture's: the routine runs from the internal ROM, whose fetches do not show on
   the pins. The appendix's script on test 41 (`cyc.py q59b 41 48 240`) shows the data cycles 2.6 names and nothing
   else from the routine: the two external reads, the two table reads, the four stores and the pops, at the T1 given
   there (ALE's fall less two states).
7. The other q59b entries (all but 0, 7, 8, 41, 46 - 49, 54, 55), the other q41 tests, q5, q5b, q6b 38 / 42, qx 13,
   s3 0, q50 and 27 of the 28 reset captures were not worked. The full count is the core's gate.
8. The list's numbers in 3 are taken from the record, not re-worked.
9. The script of appendix A is reproduced below; its outputs were not kept.

## Appendix A: the reading script

```python
"""Read-only: bus cycles of a stored pod record (w17: D0-7 AD0-7, D8 /RD, D9 /WR, D10 ALE, D12-15 A8 A9 A12
A13), times in states (166.7 ns) from the marker write (W to xxE0 with data 15). cyc.py SET TEST [from [to]];
cyc.py - FILE.npz [from [to]] for any record (then from its first cycle)."""
import sys
import numpy as np
BQ = 'build/itest/bq'          # the stored pod records, from the tree's root

def cycles(path):
    z = np.load(path); v = z['v'].astype(np.int64); xi = float(z['xi']) * 1e9
    ale, rd, wr = (v >> 10) & 1, (v >> 8) & 1, (v >> 9) & 1
    ad, hb = v & 0xff, (v >> 12) & 0xf
    d = np.diff(ale)
    fall, rise = np.flatnonzero(d == -1) + 1, np.flatnonzero(d == 1) + 1
    out = []
    for k, f in enumerate(fall):
        r = rise[rise < f]
        hi = (f - r[-1]) * xi if len(r) else float('nan')
        nxt = fall[k + 1] if k + 1 < len(fall) else len(v)
        srd, swr = np.flatnonzero(rd[f:nxt] == 0), np.flatnonzero(wr[f:nxt] == 0)
        kind = 'W' if len(swr) else 'R' if len(srd) else '-'
        st = swr if len(swr) else srd
        h = int(hb[f - 2])
        out.append(dict(t=f * xi, hi=hi, kind=kind, a=int(ad[f - 2]), d=int(ad[f + st[-1]]) if len(st) else -1,
                        hb='%d%d%d%d' % ((h >> 3) & 1, (h >> 2) & 1, (h >> 1) & 1, h & 1)))
    return out

if __name__ == '__main__':
    s, n = sys.argv[1], sys.argv[2]
    c = cycles(n if n.endswith('.npz') else '%s/%s/test_%s.npz' % (BQ, s, n))
    T = 1e3 / 6.0
    m = [x for x in c if x['kind'] == 'W' and x['a'] == 0xE0 and x['d'] == 0x15]
    t0 = m[0]['t'] if m else c[0]['t']
    lo = float(sys.argv[3]) if len(sys.argv) > 3 else -10
    up = float(sys.argv[4]) if len(sys.argv) > 4 else 200
    for x in c:
        ts = (x['t'] - t0) / T
        if lo <= ts <= up:
            print('%8.2f ale=%4.2f %s A13,12,9,8=%s a=%02X d=%s' % (ts, x['hi'] / T, x['kind'], x['hb'], x['a'],
                  '--' if x['d'] < 0 else '%02X' % x['d']))
```
