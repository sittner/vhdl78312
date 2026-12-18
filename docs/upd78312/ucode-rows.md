<!-- Copyright (C) 2026 Sascha Ittner -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# µPD78312: the micro-program's rows with their notation and field values
A record: made by a generator that is no longer in the tree; it is kept by hand.

The rows of `docs/upd78312/cpu.md` chapter 4 as a readable table, made from the same rows as `make ucode`.

## 1. Notation

A row is the list of micro-words of one instruction (by its byte count and signature) or entry (byte count 0); one word per state unless the word stands (`cpu.md` 3.2.2). In the table of section 3 the words are separated by ` · `; a word is its fields:

- `src>sink,sink` the transfer (field `x`); `fn.p` an ALU pass of function fn on part p (b / w), `!` = it writes the flags (field `alu`);
- `Ra(i)` a read cycle starts (address: operand i of the operand former, `AD`, `AS`, `P` = the [saddrp] pointer, `VEC` = the vector, ...), `Rd` its data state, `Wa(i[,H/L])` a write starts, `J` / `Jf` the branch word's two states, `j` / `jt` the one-state branch word (field `bus`);
- `$k` the first k bytes taken at the end of the word, `^k` waited for and left in the queue, `$T` the target word (fields `k`, `keep`);
- the flags `dbl`, `ad`, `spc`, `z`, `clr`, `stop`, `stby`, `rst`, `gap` (no job known), `spec` (a word in front of the decision that serves "taken" only), `sp+` / `sp-`, `n=7` / `n+` / `n-`, `bit[:kind]`, `ack:kind`;
- `?(c)` and `/` the decision and the start of "not taken", `[ ... ]*` a loop, `exit(c)`, `if(c){ } else{ }`, `xit`; `—` a word with no field.

"Tail" is the transfer that falls into the next row's first word (`cpu.md` 3.2.2). "gap" counts the words with no known job (`cpu.md` 3.2.2, "Words without a job"). The limits every word keeps (one transfer, at most one register-file access, one pass, no transfer in a row's first word, a tail is one write into the file, `z` / `ad` / `spc` only with a pass) are enforced when the rows are made (`cpu.md` 4.2).

## 2. The field values

Every value the rows use, how many words use it, and what it means (the meanings are hand-written in the generator; it stops when a value has none):

| Kind | Value | Uses | Meaning |
|---|---|---|---|
| x-src | `BP` | 7 | the Boolean processor's byte latch |
| x-src | `D` | 123 | the bus unit's read data (the cycle's data state or later) |
| x-src | `I` | 42 | the instruction's immediate (or a memory operand's displacement, a list byte, a shift count, a bank number) |
| x-src | `JD` | 12 | the relative branch's displacement, sign-extended |
| x-src | `L` | 146 | the ALU's result latch |
| x-src | `LVL` | 1 | the context-switch entry's level, from the acknowledge |
| x-src | `PC` | 25 | the address of the next instruction (only when all its bytes are taken) |
| x-src | `PSW` | 6 | the PSW as a word |
| x-src | `Q` | 5 | MD's shift register (its structure is assumed: cpu.md 3.4.8) |
| x-src | `QT` | 4 | the two bytes behind the instruction in the queue: the target word of BR [rp] / CALL [rp] / CALLT / the TPF entry |
| x-src | `R0` | 54 | the instruction's register operand 0 (file) |
| x-src | `R1` | 40 | the instruction's register operand 1 (file) |
| x-src | `R54` | 3 | R5:R4 of the bank in hand (context switch) |
| x-src | `R76` | 1 | R7:R6 of the bank in hand (context switch) |
| x-src | `RA` | 7 | register A |
| x-src | `RAX` | 3 | the pair AX (MULU ... DIVUX) |
| x-src | `RB` | 64 | the memory operand's base pair (DE of a string) |
| x-src | `RC` | 9 | register C (a string's count) |
| x-src | `RDE` | 1 | the pair DE (DIVUX) |
| x-src | `RMC` | 8 | the macro-service channel's SFRP:MSC as a word |
| x-src | `RMP` | 12 | the macro-service channel's MSP |
| x-src | `RNP` | 2 | the pair the list counter N names (PUSHU / POPU: bit 5 is the PSW) |
| x-src | `RS` | 4 | a second memory operand's base pair (HL of a string) |
| x-src | `RT` | 5 | the register of a bit operand (A or X) |
| x-src | `RU` | 2 | the user stack pointer UP (pair 5) |
| x-src | `RX` | 21 | the memory operand's index register |
| x-src | `SP` | 36 | the stack pointer (a register on the ring, not the file) |
| x-src | `TG` | 3 | a 16-bit branch target from the instruction |
| x-src | `TGM` | 1 | RETCS's 16-bit immediate |
| x-src | `U` | 1 | a byte not known (09 83's write datum; the core makes 09 83 a no-operation, cpu.md 7) |
| x-sink | `AD` | 94 | the bus unit's address latch |
| x-sink | `AS` | 8 | the bus unit's sfr address (FFxxH from the word's high byte: macro service) |
| x-sink | `BANK` | 1 | the PSW's bank field (SEL RBn; ",ALT" sets RSS) |
| x-sink | `BANKL` | 2 | the bank field and the bank latch RBL (BRKCS, the context-switch entry) |
| x-sink | `BP` | 12 | the Boolean processor's byte latch |
| x-sink | `DO` | 80 | the bus unit's write data latch (a word) |
| x-sink | `DOH` | 2 | the write data latch's high byte |
| x-sink | `DOL` | 2 | the write data latch's low byte |
| x-sink | `PC` | 26 | the program counter |
| x-sink | `PCH` | 2 | PC's high byte |
| x-sink | `PCL` | 2 | PC's low byte |
| x-sink | `PSW` | 1 | the PSW as a word (RETCS) |
| x-sink | `PSWH` | 2 | the PSW's high byte |
| x-sink | `PSWL` | 2 | the PSW's low byte |
| x-sink | `Q` | 5 | MD's shift register |
| x-sink | `R0` | 56 | the instruction's register operand 0 |
| x-sink | `R1` | 3 | the instruction's register operand 1 |
| x-sink | `R54` | 3 | R5:R4 |
| x-sink | `R76` | 2 | R7:R6 |
| x-sink | `RA` | 4 | register A |
| x-sink | `RAX` | 3 | the pair AX |
| x-sink | `RB` | 24 | the memory operand's base pair |
| x-sink | `RC` | 13 | register C |
| x-sink | `RDE` | 1 | the pair DE |
| x-sink | `RMCL` | 8 | the channel's MSC (a byte) |
| x-sink | `RMP` | 4 | the channel's MSP |
| x-sink | `RNPH` | 2 | the high byte of the pair N names |
| x-sink | `RNPL` | 2 | the low byte of the pair N names |
| x-sink | `RS` | 3 | the second base pair |
| x-sink | `RT` | 3 | the bit operand's register |
| x-sink | `RU` | 2 | the user stack pointer UP |
| x-sink | `RXR` | 1 | register X (MULU's high byte) |
| x-sink | `SPC` | 19 | the prefetch pointer (the branch target on the address path) |
| x-sink | `TA` | 193 | the ALU's input latch A |
| x-sink | `TB` | 123 | the ALU's input latch B |
| alu | `add` | 47 | TA + TB (an address) |
| alu | `adj` | 1 | ADJ4's decimal adjust of TA |
| alu | `cmp` | 2 | TA - TB with the flags (the compare strings) |
| alu | `d4a` | 1 | ROR4 / ROL4: A's new value |
| alu | `d4m` | 1 | ROR4 / ROL4: the memory's new byte |
| alu | `dec` | 36 | TA - 1 |
| alu | `ds` | 48 | MD: one restoring divide step (assumed: cpu.md 3.4.8) |
| alu | `inc` | 27 | TA + 1 |
| alu | `ms` | 24 | MD: one shift-add multiply step (assumed: cpu.md 3.4.8) |
| alu | `op` | 52 | the instruction's operation (ADD ... XOR; CMP = SUB) |
| alu | `pa` | 16 | pass TA |
| alu | `pb` | 11 | pass TB |
| alu | `sh` | 2 | the instruction's shift / rotate of TB, one place |
| alu | `sl` | 2 | TB one place left, the bit out to CO (the lists) |
| alu | `sr` | 2 | TB one place right, the bit out to CO (the lists) |
| alu | `stp` | 9 | a string's pointer up or down, by the opcode |
| bus | `J` | 29 | the branch word's first state: the target fetch's doubled first state, the queue flushed |
| bus | `Jf` | 29 | the branch word's second state: the target fetch starts |
| bus | `Ra` | 123 | a read cycle starts (its address source in the parentheses) |
| bus | `Rd` | 123 | the read cycle's data state |
| bus | `Wa` | 97 | a write cycle starts (its data state is the next state) |
| bus | `j` | 2 | the one-state branch word to the address in SPC (BR [rp] / CALL [rp]) |
| bus | `jt` | 2 | the one-state branch word to a table address the bus unit forms (CALLT, the TPF entry) |
| bit | `True` | 2 | a bit operation on a PSW bit the opcode names (SET1 / CLR1 / NOT1 of a PSW bit, SWRS, DI / EI) |
| bit | `cy` | 3 | CY <- the operand bit (MOV1), or CY and / or / xor it (AND1, OR1, XOR1; inverted for "/") |
| bit | `ie0` | 5 | IE <- 0 (an entry, a context switch) |
| bit | `mod` | 10 | the operand bit <- 1 / 0 / its inverse / CY |
| bit | `msend` | 8 | a transfer's end: the source's flag <- 0, or its ISM <- 0 when the count reached 0 |
| bit | `test` | 7 | the operand bit to the condition T |
| ack | `bus` | 1 | the context-switch entry's second held state (the level comes from the controller) |
| ack | `int` | 3 | the acknowledge: the flag cleared, the ISPR bit set (the vector number comes back) |
| ack | `ms` | 8 | a transfer's held state: the controller names channel and mode |
| ack | `ret` | 2 | a return's held state: EOS <- 0 (and the ISPR reset with `rst`) |
| n | `0` | 2 | the list counter preset to 0 (POP lists) |
| n | `7` | 2 | the list counter preset to 7 (PUSH lists) |
| n | `dec` | 4 | the list counter counts down at the end of the state |
| n | `inc` | 4 | the list counter counts up |
| sp | `dec` | 27 | SP counts down at the end of the state |
| sp | `inc` | 11 | SP counts up |
| flag | `ad` | 35 | AD <- the ALU output of this state's pass |
| flag | `clr` | 4 | TB <- 0 (MD's start) |
| flag | `dbl` | 42 | the next cycle's first state, doubled: its address out from this state's S, ALE high from its H (cpu.md 3.1.2) |
| flag | `gap` | 282 | the chip takes this word; no job is known for it |
| flag | `keep` | 18 | the bytes waited for stay in the queue (`^k`) |
| flag | `rst` | 2 | ISPR's lowest set bit is reset (unless EOS), one state later |
| flag | `spc` | 12 | SPC <- the ALU output of this state's pass |
| flag | `spec` | 18 | a word in front of the decision whose jobs serve "taken" only |
| flag | `stby` | 1 | the standby row's word in which the CPU clock stands |
| flag | `stop` | 2 | no fetch from this word on, until the branch word |
| flag | `z` | 24 | ZL <- the pass was zero |
| mark | `/` | 11 | the start of the words of "not taken" |
| mark | `?` | 11 | the decision (no state of its own) |
| mark | `exit` | 14 | the loop's way out when the condition holds |
| mark | `if` | 4 | a choice between two runs of words |
| mark | `loop` | 12 | the sequencer's loop: back to the body's first word |
| mark | `xit` | 4 | a string's way out for a pending request (a branch to its own address; no state) |
| cond | `T` | 7 | the tested bit (BT / BTCLR branch on 1, BF / BFSET on 0) |
| cond | `cc` | 2 | the PSW flags the mnemonic names |
| cond | `end` | 2 | the compare string's condition ends it |
| cond | `lb` | 4 | the bit the last shift pass moved out is 1 |
| cond | `nz` | 2 | ZL: the pass held was not zero (DBNZ) |
| cond | `z` | 12 | ZL: the pass held was zero |

## 3. The rows

Several signatures that share one row are one line (the keys in the first column).

| Row (bytes, signature) | Words (one per state; notation in section 1) | Tail | gap |
|---|---|---|---|
| `row 1 01 prefix` | — · gap · gap |  | 2 |
| `row 1 ADJ4` | — · RA>TA adj.b! · L>RA |  | 0 |
| `row 2 ALU R8,IMM` | — · R0>TA $2 · I>TB op.b! | L>R0 | 0 |
| `row 2 ALU R8,R8` | $2 · R1>TB · R0>TA op.b! | L>R0 | 0 |
| `row 2 ALU R8,[+]` | $2 · RB>AD,TA inc.w · L>RB · R0>TA Ra(AD) · D>TB op.b! Rd · gap | L>R0 | 1 |
| `row 2 ALU R8,[-]` | $2 · RB>AD,TA dec.w · L>RB · R0>TA Ra(AD) · D>TB op.b! Rd · gap | L>R0 | 1 |
| `row 3 ALU R8,[D]` | $3 · RB>TA · I>TB add.w ad · gap · R0>TA Ra(AD) · D>TB op.b! Rd · gap | L>R0 | 2 |
| `row 4 ALU R8,[D]` | ^4 · RB>TA $4 · I>TB add.w ad · gap · R0>TA Ra(AD) · D>TB op.b! Rd · gap | L>R0 | 2 |
| `row 2 ALU R8,[P]` | $2 · RB>AD · gap · R0>TA Ra(AD) · D>TB op.b! Rd · gap | L>R0 | 2 |
| `row 2 ALU R8,[X16]` | $2 · RB>TA · RX>TB add.w ad · gap · R0>TA Ra(AD) · D>TB op.b! Rd · gap | L>R0 | 2 |
| `row 2 ALU R8,[X8]` | $2 · RB>TA · RX>TB add.w ad · gap · R0>TA Ra(AD) · D>TB op.b! Rd · gap | L>R0 | 2 |
| `row 4 ALU R8,[X8]` | ^4 · RX>TA $4 · I>TB add.w ad · gap · R0>TA Ra(AD) · D>TB op.b! Rd · gap | L>R0 | 2 |
| `row 2 ALU R8,saddr` | $2 · R0>TA Ra(1) · D>TB op.b! Rd | L>R0 | 0 |
| `row 2 ALU [+],R8` | $2 · RB>AD,TA inc.w · L>RB · R1>TB dbl · Ra(AD) · D>TA op.b! Rd · L>DO Wa(AD) |  | 0 |
| `row 2 ALU [-],R8` | $2 · RB>AD,TA dec.w · L>RB · R1>TB dbl · Ra(AD) · D>TA op.b! Rd · L>DO Wa(AD) |  | 0 |
| `row 3 ALU [D],R8` | $3 · RB>TA · I>TB add.w ad · gap · R1>TB dbl · Ra(AD) · D>TA op.b! Rd · L>DO Wa(AD) |  | 1 |
| `row 4 ALU [D],R8` | ^4 · RB>TA $4 · I>TB add.w ad · gap · R1>TB dbl · Ra(AD) · D>TA op.b! Rd · L>DO Wa(AD) |  | 1 |
| `row 2 ALU [P],R8` | $2 · RB>AD · gap · R1>TB dbl · Ra(AD) · D>TA op.b! Rd · L>DO Wa(AD) |  | 1 |
| `row 2 ALU [X16],R8` | $2 · RB>TA · RX>TB add.w ad · gap · R1>TB dbl · Ra(AD) · D>TA op.b! Rd · L>DO Wa(AD) |  | 1 |
| `row 2 ALU [X8],R8` | $2 · RB>TA · RX>TB add.w ad · gap · R1>TB dbl · Ra(AD) · D>TA op.b! Rd · L>DO Wa(AD) |  | 1 |
| `row 4 ALU [X8],R8` | ^4 · RX>TA $4 · I>TB add.w ad · gap · R1>TB dbl · Ra(AD) · D>TA op.b! Rd · L>DO Wa(AD) |  | 1 |
| `row 3 ALU saddr,IMM` | $3 · I>TB dbl · Ra(0) · D>TA op.b! Rd · L>DO Wa(0) |  | 0 |
| `row 3 ALU saddr,saddr` | $3 · Ra(1) · D>TB Rd · Ra(0) · D>TA op.b! Rd · L>DO Wa(0) |  | 0 |
| `row 3 ALUW R16,IMM` | — · R0>TA $3 · I>TB op.w! · gap | L>R0 | 1 |
| `row 2 ALUW R16,R16` | $2 · R1>TB · R0>TA op.w! · gap | L>R0 | 1 |
| `row 2 ALUW R16,saddr` | $2 · R0>TA Ra(1) · D>TB op.w! Rd · gap | L>R0 | 1 |
| `row 4 ALUW saddr,IMM` | $4 · I>TB dbl · Ra(0) · D>TA op.w! Rd · L>DO Wa(0) |  | 0 |
| `row 3 ALUW saddr,saddr` | $3 · Ra(1) · D>TB Rd · Ra(0) · D>TA op.w! Rd · L>DO Wa(0) |  | 0 |
| `row 2 AND1 CY,bit(R8)`<br>`row 2 MOV1 CY,bit(R8)`<br>`row 2 OR1 CY,bit(R8)`<br>`row 2 XOR1 CY,bit(R8)` | $2 · RT>BP bit:cy · gap · gap · gap · gap |  | 4 |
| `row 3 AND1 CY,bit(saddr)`<br>`row 3 AND1 CY,bit(sfr)`<br>`row 3 MOV1 CY,bit(saddr)`<br>`row 3 MOV1 CY,bit(sfr)`<br>`row 3 OR1 CY,bit(saddr)`<br>`row 3 OR1 CY,bit(sfr)`<br>`row 3 XOR1 CY,bit(saddr)`<br>`row 3 XOR1 CY,bit(sfr)` | $2 · $3 · gap · Ra(bit) · D>BP Rd bit:cy · gap |  | 2 |
| `row 2 AND1 CY,bit(sfr)`<br>`row 2 MOV1 CY,bit(sfr)`<br>`row 2 OR1 CY,bit(sfr)`<br>`row 2 XOR1 CY,bit(sfr)` | $2 · bit:cy · gap · gap · gap · gap |  | 4 |
| `row 2 BC TGT`<br>`row 2 BE TGT`<br>`row 2 BL TGT`<br>`row 2 BN TGT`<br>`row 2 BNC TGT`<br>`row 2 BNE TGT`<br>`row 2 BNL TGT`<br>`row 2 BNV TGT`<br>`row 2 BNZ TGT`<br>`row 2 BP TGT`<br>`row 2 BPE TGT`<br>`row 2 BPO TGT`<br>`row 2 BV TGT`<br>`row 2 BZ TGT` | $2 · gap · gap · ?(cc) · PC>TA · JD>TB add.w spc · L>PC J · Jf · / |  | 2 |
| `row 3 BF bit(R8),TGT`<br>`row 3 BT bit(R8),TGT` | $2 · RT>BP bit:test · $3 · gap · PC>TA spec · JD>TB add.w spc spec · gap · ?(T) · L>PC · J · Jf · / |  | 2 |
| `row 4 BF bit(saddr),TGT`<br>`row 4 BF bit(sfr),TGT`<br>`row 4 BT bit(saddr),TGT`<br>`row 4 BT bit(sfr),TGT` | — · $4 · PC>TA spec · Ra(bit) · D>BP Rd bit:test · JD>TB add.w spc spec · gap · ?(T) · L>PC · J · Jf · / |  | 1 |
| `row 3 BF bit(sfr),TGT`<br>`row 3 BT bit(sfr),TGT` | $2 · bit:test · $3 · gap · PC>TA spec · JD>TB add.w spc spec · gap · ?(T) · L>PC · J · Jf · / |  | 2 |
| `row 3 BFSET bit(R8),TGT`<br>`row 3 BTCLR bit(R8),TGT` | $2 · RT>BP bit:test · $3 · gap · PC>TA spec · JD>TB add.w spc spec · gap · ?(T) · L>PC bit:mod · BP>RT · J · Jf · / |  | 2 |
| `row 4 BFSET bit(saddr),TGT`<br>`row 4 BFSET bit(sfr),TGT`<br>`row 4 BTCLR bit(saddr),TGT`<br>`row 4 BTCLR bit(sfr),TGT` | — · $4 · PC>TA spec · Ra(bit) · D>BP Rd bit:test · JD>TB add.w spc spec bit:mod · ?(T) · BP>DO Wa(bit) · L>PC · gap · gap · J · Jf · / · gap |  | 3 |
| `row 3 BFSET bit(sfr),TGT`<br>`row 3 BTCLR bit(sfr),TGT` | $2 · bit:test · $3 · gap · PC>TA spec · JD>TB add.w spc spec · gap · ?(T) · bit:mod · L>PC · J · Jf · gap · / |  | 3 |
| `row 3 BGE TGT`<br>`row 3 BGT TGT`<br>`row 3 BH TGT`<br>`row 3 BLE TGT`<br>`row 3 BLT TGT`<br>`row 3 BNH TGT` | $3 · gap · gap · gap · gap · ?(cc) · PC>TA · JD>TB add.w spc · L>PC J · Jf · / |  | 4 |
| `row 2 BR R16` | $2 · R0>PC,SPC · gap · J · Jf |  | 1 |
| `row 2 BR TGT` | $2 · PC>TA · JD>TB add.w spc · L>PC · gap · J · Jf |  | 1 |
| `row 3 BR TGT` | $3 · TG>PC,SPC · J · Jf |  | 0 |
| `row 2 BR [P]` | $2 · RB>SPC · gap · j · $T · QT>PC,SPC · J · Jf |  | 1 |
| `row 1 BRK` | — · PSW>DO sp- · Ra(VEC) stop · D>TA pa.w Rd · gap · SP>AD Wa(AD,H) sp- · — · SP>AD Wa(AD,L) · gap · PC>DO sp- · L>PC,SPC bit:ie0 · J · Jf · SP>AD Wa(AD,H) sp- · — · SP>AD Wa(AD,L) |  | 2 |
| `row 2 BRKCS RB` | $2 · PSW>TB pb.w · I>BANKL bit:ie0 · L>R76 · R54>TA,SPC pa.w · PC>R54 · L>PC · gap · gap · gap · J · Jf |  | 3 |
| `row 3 BT bit(saddr),TGT` | — · $3 · Ra(bit) · D>BP Rd bit:test · PC>TA spec · JD>TB add.w spc spec · ?(T) · L>PC · J · Jf · / |  | 0 |
| `row 2 CALL R16` | $2 · PC>DO sp- · R0>PC,SPC · gap · J · Jf · SP>AD Wa(AD,H) sp- · — · SP>AD Wa(AD,L) |  | 1 |
| `row 3 CALL TGT` | $3 · PC>DO sp- · TG>PC,SPC · J · Jf · SP>AD Wa(AD,H) sp- · — · SP>AD Wa(AD,L) |  | 0 |
| `row 2 CALL [P]` | $2 · PC>DO sp- · RB>SPC · j · $T · QT>PC,SPC · J · Jf · SP>AD Wa(AD,H) sp- · — · SP>AD Wa(AD,L) |  | 0 |
| `row 2 CALLF TGT` | $2 · PC>DO sp- · TG>PC,SPC · J · Jf · SP>AD Wa(AD,H) sp- · — · SP>AD Wa(AD,L) |  | 0 |
| `row 1 CALLT [S]` | — · PC>DO jt sp- · $T · QT>PC,SPC · J · Jf · SP>AD Wa(AD,H) sp- · — · SP>AD Wa(AD,L) |  | 0 |
| `row 2 CLR1 bit(R8)`<br>`row 2 NOT1 bit(R8)`<br>`row 2 SET1 bit(R8)` | $2 · RT>BP bit:mod · BP>RT · gap · gap · gap · gap |  | 4 |
| `row 2 CLR1 bit(saddr)`<br>`row 2 SET1 bit(saddr)` | — · $2 · Ra(bit) · D>BP Rd bit:mod · BP>DO Wa(bit) |  | 0 |
| `row 3 CLR1 bit(saddr)`<br>`row 3 CLR1 bit(sfr)`<br>`row 3 NOT1 bit(saddr)`<br>`row 3 NOT1 bit(sfr)`<br>`row 3 SET1 bit(saddr)`<br>`row 3 SET1 bit(sfr)` | $2 · $3 · gap · Ra(bit) · D>BP Rd bit:mod · BP>DO Wa(bit) |  | 1 |
| `row 1 CLR1 bit(sfr)`<br>`row 1 NOT1 bit(sfr)`<br>`row 1 SET1 bit(sfr)`<br>`row 1 SWRS` | — · bit · gap |  | 1 |
| `row 2 CLR1 bit(sfr)`<br>`row 2 NOT1 bit(sfr)`<br>`row 2 SET1 bit(sfr)` | $2 · bit:mod · gap · gap · gap · gap · gap · gap |  | 6 |
| `row 2 CMP R8,IMM` | — · R0>TA $2 · I>TB op.b! |  | 0 |
| `row 2 CMP R8,R8` | $2 · R1>TB · R0>TA op.b! |  | 0 |
| `row 2 CMP R8,[+]` | $2 · RB>AD,TA inc.w · L>RB · R0>TA Ra(AD) · D>TB op.b! Rd · gap |  | 1 |
| `row 2 CMP R8,[-]` | $2 · RB>AD,TA dec.w · L>RB · R0>TA Ra(AD) · D>TB op.b! Rd · gap |  | 1 |
| `row 3 CMP R8,[D]` | $3 · RB>TA · I>TB add.w ad · gap · R0>TA Ra(AD) · D>TB op.b! Rd · gap |  | 2 |
| `row 4 CMP R8,[D]` | ^4 · RB>TA $4 · I>TB add.w ad · gap · R0>TA Ra(AD) · D>TB op.b! Rd · gap |  | 2 |
| `row 2 CMP R8,[P]` | $2 · RB>AD · gap · R0>TA Ra(AD) · D>TB op.b! Rd · gap |  | 2 |
| `row 2 CMP R8,[X16]` | $2 · RB>TA · RX>TB add.w ad · gap · R0>TA Ra(AD) · D>TB op.b! Rd · gap |  | 2 |
| `row 2 CMP R8,[X8]` | $2 · RB>TA · RX>TB add.w ad · gap · R0>TA Ra(AD) · D>TB op.b! Rd · gap |  | 2 |
| `row 4 CMP R8,[X8]` | ^4 · RX>TA $4 · I>TB add.w ad · gap · R0>TA Ra(AD) · D>TB op.b! Rd · gap |  | 2 |
| `row 2 CMP R8,saddr` | $2 · R0>TA Ra(1) · D>TB op.b! Rd |  | 0 |
| `row 2 CMP [+],R8` | $2 · RB>AD,TA inc.w · L>RB · R1>TB dbl · Ra(AD) · D>TA op.b! Rd |  | 0 |
| `row 2 CMP [-],R8` | $2 · RB>AD,TA dec.w · L>RB · R1>TB dbl · Ra(AD) · D>TA op.b! Rd |  | 0 |
| `row 3 CMP [D],R8` | $3 · RB>TA · I>TB add.w ad · gap · R1>TB dbl · Ra(AD) · D>TA op.b! Rd |  | 1 |
| `row 4 CMP [D],R8` | ^4 · RB>TA $4 · I>TB add.w ad · gap · R1>TB dbl · Ra(AD) · D>TA op.b! Rd |  | 1 |
| `row 2 CMP [P],R8` | $2 · RB>AD · gap · R1>TB dbl · Ra(AD) · D>TA op.b! Rd |  | 1 |
| `row 2 CMP [X16],R8` | $2 · RB>TA · RX>TB add.w ad · gap · R1>TB dbl · Ra(AD) · D>TA op.b! Rd |  | 1 |
| `row 2 CMP [X8],R8` | $2 · RB>TA · RX>TB add.w ad · gap · R1>TB dbl · Ra(AD) · D>TA op.b! Rd |  | 1 |
| `row 4 CMP [X8],R8` | ^4 · RX>TA $4 · I>TB add.w ad · gap · R1>TB dbl · Ra(AD) · D>TA op.b! Rd |  | 1 |
| `row 3 CMP saddr,IMM` | $3 · I>TB dbl · Ra(0) · D>TA op.b! Rd |  | 0 |
| `row 3 CMP saddr,saddr` | $3 · Ra(1) · D>TB Rd · Ra(0) · D>TA op.b! Rd |  | 0 |
| `row 2 CMPBKC [+],[+]`<br>`row 2 CMPBKC [-],[-]`<br>`row 2 CMPBKE [+],[+]`<br>`row 2 CMPBKE [-],[-]`<br>`row 2 CMPBKNC [+],[+]`<br>`row 2 CMPBKNC [-],[-]`<br>`row 2 CMPBKNE [+],[+]`<br>`row 2 CMPBKNE [-],[-]` | $2 · RC>TA dec.b · L>RC · gap · [ RS>AD,TA stp.w Ra(AD) · D>TB Rd · L>RS · RB>AD,TA stp.w Ra(AD) · D>TA Rd · L>RB cmp.b! · exit(end) · RC>TA pa.b z · exit(z) · dec.b · xit · L>RC · gap ]* |  | 2 |
| `row 2 CMPMC [+],R8`<br>`row 2 CMPMC [-],R8`<br>`row 2 CMPME [+],R8`<br>`row 2 CMPME [-],R8`<br>`row 2 CMPMNC [+],R8`<br>`row 2 CMPMNC [-],R8`<br>`row 2 CMPMNE [+],R8`<br>`row 2 CMPMNE [-],R8` | $2 · RC>TA dec.b · L>RC · RA>TB · [ RB>AD,TA stp.w Ra(AD) · D>TA Rd · L>RB cmp.b! · exit(end) · RC>TA pa.b z · exit(z) · dec.b · xit · L>RC · gap ]* |  | 1 |
| `row 3 CMPW R16,IMM` | — · R0>TA $3 · I>TB op.w! · gap |  | 1 |
| `row 2 CMPW R16,R16` | $2 · R1>TB · R0>TA op.w! · gap |  | 1 |
| `row 2 CMPW R16,saddr` | $2 · R0>TA Ra(1) · D>TB op.w! Rd · gap |  | 1 |
| `row 4 CMPW saddr,IMM` | $4 · I>TB dbl · Ra(0) · D>TA op.w! Rd |  | 0 |
| `row 3 CMPW saddr,saddr` | $3 · Ra(1) · D>TB Rd · Ra(0) · D>TA op.w! Rd |  | 0 |
| `row 2 DBNZ R8,TGT` | $2 · R0>TA dec.b z · L>R0 · PC>TA spec · JD>TB add.w spc spec · ?(nz) · L>PC · J · Jf · / |  | 0 |
| `row 3 DBNZ saddr,TGT` | $3 · Ra(0) · D>TA dec.b Rd z · L>DO Wa(0) · PC>TA spec · JD>TB add.w spc spec · ?(nz) · L>PC · J · Jf · / |  | 0 |
| `row 1 DEC R8` | — · R0>TA dec.b! · L>R0 |  | 0 |
| `row 2 DEC saddr` | $2 · Ra(0) · D>TA dec.b! Rd · L>DO Wa(0) |  | 0 |
| `row 4 DECC` | ^4 · gap · gap · Ra(NEXTX) $4 · D>DO Rd · RC>TA dec.b · gap · gap · gap · gap · Wa(BBX) · gap · gap · gap · gap | L>RC | 10 |
| `row 1 DECW R16` | — · R0>TA dec.w · L>R0 |  | 0 |
| `row 2 DECW SP` | $2 · sp- · gap · gap · gap |  | 3 |
| `row 3 DECW saddr` | $3 · gap · gap · Ra(0) · D>TA dec.w Rd · L>DO Wa(0) |  | 2 |
| `row 1 DI`<br>`row 1 EI` | — · bit · gap · gap · gap |  | 3 |
| `row 2 DIVUW R8` | $2 · R0>TA · RAX>Q · ds.b clr · ds.b · ds.b · ds.b · ds.b · ds.b · ds.b · ds.b · ds.b · ds.b · ds.b · ds.b · ds.b · ds.b · ds.b · ds.b · Q>RAX · gap · gap · gap · gap · gap | L>R0 | 5 |
| `row 2 DIVUX R16` | $2 · R0>TA · RAX>Q · ds.w clr · ds.w · ds.w · ds.w · ds.w · ds.w · ds.w · ds.w · ds.w · ds.w · ds.w · ds.w · ds.w · ds.w · ds.w · ds.w · Q>RAX · gap · gap · gap · gap · gap · RDE>Q · ds.w · ds.w · ds.w · ds.w · ds.w · ds.w · ds.w · ds.w · ds.w · ds.w · ds.w · ds.w · ds.w · ds.w · ds.w · ds.w · Q>RDE · gap · gap · gap · gap · gap | L>R0 | 10 |
| `row 1 INC R8` | — · R0>TA inc.b! · L>R0 |  | 0 |
| `row 2 INC saddr` | $2 · Ra(0) · D>TA inc.b! Rd · L>DO Wa(0) |  | 0 |
| `row 1 INCW R16` | — · R0>TA inc.w · L>R0 |  | 0 |
| `row 2 INCW SP` | $2 · sp+ · gap · gap · gap |  | 3 |
| `row 3 INCW saddr` | $3 · gap · gap · Ra(0) · D>TA inc.w Rd · L>DO Wa(0) |  | 2 |
| `row 0 INT` | — · PSW>DO sp- ack:int · Ra(VEC) stop · D>TA pa.w Rd · gap · SP>AD Wa(AD,H) sp- · — · SP>AD Wa(AD,L) · gap · PC>DO sp- · L>PC,SPC bit:ie0 · J · Jf · SP>AD Wa(AD,H) sp- · — · SP>AD Wa(AD,L) |  | 2 |
| `row 0 INT CS` | — · PSW>TB pb.w ack:int · LVL>BANKL bit:ie0 ack:bus · L>R76 · R54>TA,SPC pa.w · PC>R54 · L>PC · gap · gap · J · Jf |  | 2 |
| `row 0 INT TPF` | — · PSW>DO sp- ack:int · jt · gap · SP>AD Wa(AD,H) sp- · — · SP>AD Wa(AD,L) · PC>DO $T sp- · QT>PC,SPC bit:ie0 · J · Jf · SP>AD Wa(AD,H) sp- · — · SP>AD Wa(AD,L) |  | 1 |
| `row 2 MOV R8,IMM` | — · $2 · I>R0 |  | 0 |
| `row 1 MOV R8,R8` | — · R1>TA pa.b · L>R0 |  | 0 |
| `row 2 MOV R8,R8` | $2 · R1>TA pa.b · L>R0 |  | 0 |
| `row 1 MOV R8,[+]` | — · RB>AD,TA inc.w · L>RB · Ra(AD) · Rd | D>R0 | 0 |
| `row 2 MOV R8,[+]` | $2 · RB>AD,TA inc.w · L>RB · Ra(AD) · Rd | D>R0 | 0 |
| `row 1 MOV R8,[-]` | — · RB>AD,TA dec.w · L>RB · Ra(AD) · Rd | D>R0 | 0 |
| `row 2 MOV R8,[-]` | $2 · RB>AD,TA dec.w · L>RB · Ra(AD) · Rd | D>R0 | 0 |
| `row 3 MOV R8,[D]` | $3 · RB>TA · I>TB add.w ad · gap · Ra(AD) · Rd | D>R0 | 1 |
| `row 4 MOV R8,[D]` | ^4 · RB>TA $4 · I>TB add.w ad · gap · Ra(AD) · Rd | D>R0 | 1 |
| `row 1 MOV R8,[P]` | — · RB>AD · gap · Ra(AD) · Rd | D>R0 | 1 |
| `row 2 MOV R8,[P]` | $2 · RB>AD · gap · Ra(AD) · Rd | D>R0 | 1 |
| `row 2 MOV R8,[S]` | $2 · Ra(P) · D>AD Rd · Ra(AD) · Rd | D>R0 | 0 |
| `row 2 MOV R8,[X16]` | $2 · RB>TA · RX>TB add.w ad · gap · Ra(AD) · Rd | D>R0 | 1 |
| `row 2 MOV R8,[X8]` | $2 · RB>TA · RX>TB add.w ad · gap · Ra(AD) · Rd | D>R0 | 1 |
| `row 4 MOV R8,[X8]` | ^4 · RX>TA $4 · I>TB add.w ad · gap · Ra(AD) · Rd | D>R0 | 1 |
| `row 4 MOV R8,addr16` | ^4 · gap · gap · Ra(1) $4 · Rd | D>R0 | 2 |
| `row 2 MOV R8,saddr`<br>`row 2 MOV R8,sfr`<br>`row 2 MOVW R16,SP`<br>`row 2 MOVW R16,saddr`<br>`row 2 MOVW R16,sfr` | $2 · Ra(1) · Rd | D>R0 | 0 |
| `row 1 MOV [+],R8` | — · RB>AD,TA inc.w · L>RB · R1>DO dbl · Wa(AD) |  | 0 |
| `row 2 MOV [+],R8` | $2 · RB>AD,TA inc.w · L>RB · R1>DO dbl · Wa(AD) |  | 0 |
| `row 1 MOV [-],R8` | — · RB>AD,TA dec.w · L>RB · R1>DO dbl · Wa(AD) |  | 0 |
| `row 2 MOV [-],R8` | $2 · RB>AD,TA dec.w · L>RB · R1>DO dbl · Wa(AD) |  | 0 |
| `row 3 MOV [D],R8` | $3 · RB>TA · I>TB add.w ad · gap · R1>DO dbl · Wa(AD) |  | 1 |
| `row 4 MOV [D],R8` | ^4 · RB>TA $4 · I>TB add.w ad · gap · R1>DO dbl · Wa(AD) |  | 1 |
| `row 1 MOV [P],R8` | — · RB>AD · gap · R1>DO dbl · Wa(AD) |  | 1 |
| `row 2 MOV [P],R8` | $2 · RB>AD · gap · R1>DO dbl · Wa(AD) |  | 1 |
| `row 2 MOV [S],R8` | $2 · R1>DO Ra(P) · D>AD Rd · Wa(AD) |  | 0 |
| `row 2 MOV [X16],R8` | $2 · RB>TA · RX>TB add.w ad · gap · R1>DO dbl · Wa(AD) |  | 1 |
| `row 2 MOV [X8],R8` | $2 · RB>TA · RX>TB add.w ad · gap · R1>DO dbl · Wa(AD) |  | 1 |
| `row 4 MOV [X8],R8` | ^4 · RX>TA $4 · I>TB add.w ad · gap · R1>DO dbl · Wa(AD) |  | 1 |
| `row 4 MOV addr16,R8` | ^4 · gap · R1>DO · Wa(0) $4 |  | 1 |
| `row 3 MOV saddr,IMM`<br>`row 3 MOV sfr,IMM` | $3 · I>DO dbl · Wa(0) |  | 0 |
| `row 2 MOV saddr,R8`<br>`row 2 MOV sfr,R8`<br>`row 2 MOVW SP,R16`<br>`row 2 MOVW saddr,R16`<br>`row 2 MOVW sfr,R16` | $2 · R1>DO dbl · Wa(0) |  | 0 |
| `row 3 MOV saddr,saddr`<br>`row 3 MOVW saddr,saddr` | $3 · Ra(1) · Rd · D>DO Wa(0) |  | 0 |
| `row 4 MOV sfr,IMM` | $4 · I>DO dbl · dbl · dbl · dbl · Wa(0) |  | 0 |
| `row 2 MOV1 bit(R8),CY` | $2 · RT>BP bit:mod · BP>RT · gap · gap · gap · gap · gap |  | 5 |
| `row 3 MOV1 bit(saddr),CY`<br>`row 3 MOV1 bit(sfr),CY` | $2 · $3 · gap · Ra(bit) · D>BP Rd bit:mod · gap · BP>DO Wa(bit) |  | 2 |
| `row 2 MOV1 bit(sfr),CY` | $2 · bit:mod · gap · gap · gap · gap · gap · gap · gap |  | 7 |
| `row 2 MOVBK [+],[+]`<br>`row 2 MOVBK [-],[-]` | $2 · gap · gap · gap · [ RS>AD,TA stp.w Ra(AD) · D>DO Rd · L>RS · RB>AD,TA stp.w Wa(AD) · — · L>RB · RC>TA dec.b z · exit(z) · L>RC · xit · gap · gap ]* | L>RC | 5 |
| `row 2 MOVM [+],R8`<br>`row 2 MOVM [-],R8` | $2 · RA>DO · gap · gap · [ RB>AD,TA stp.w Wa(AD) · — · L>RB · RC>TA dec.b z · exit(z) · L>RC · xit · gap · gap ]* | L>RC | 4 |
| `row 3 MOVW R16,IMM` | — · $3 · I>R0 |  | 0 |
| `row 2 MOVW R16,R16` | $2 · R1>TA pa.w · L>R0 |  | 0 |
| `row 4 MOVW SP,IMM`<br>`row 4 MOVW saddr,IMM`<br>`row 4 MOVW sfr,IMM` | $4 · I>DO dbl · Wa(0) |  | 0 |
| `row 0 MS 16 in inc` | — · ack:ms · RMC>TA,AS dec.b z · L>RMCL · RMP>AD,TA inc.w Ra(AD) · D>DOL Rd · L>TA,AD inc.w · dbl · Ra(AD) · D>DOH Rd · gap · Wa(AS) · — · L>RMP · bit:msend · gap · gap |  | 3 |
| `row 0 MS 16 in kept` | — · ack:ms · RMC>TA,AS dec.b z · L>RMCL · RMP>AD,TA inc.w Ra(AD) · D>DOL Rd · L>TA,AD inc.w · dbl · Ra(AD) · D>DOH Rd · gap · Wa(AS) · — · gap · bit:msend · gap |  | 3 |
| `row 0 MS 16 out inc` | — · ack:ms · RMC>TA,AS dec.b z · L>RMCL · RMP>TA inc.w Ra(AS) · D>DO Rd · RMP>AD Wa(AD,L) · — · L>TA,AD inc.w · dbl · Wa(AD,H) · — · L>RMP · bit:msend · gap · gap |  | 2 |
| `row 0 MS 16 out kept` | — · ack:ms · RMC>TA,AS dec.b z · L>RMCL · RMP>TA inc.w Ra(AS) · D>DO Rd · RMP>AD Wa(AD,L) · — · L>TA,AD inc.w · dbl · Wa(AD,H) · — · gap · bit:msend · gap |  | 2 |
| `row 0 MS 8 in inc` | — · ack:ms · RMC>TA,AS dec.b z · L>RMCL · RMP>AD,TA inc.w Ra(AD) · D>DO Rd · gap · Wa(AS) · — · L>RMP · bit:msend · gap · gap |  | 3 |
| `row 0 MS 8 in kept` | — · ack:ms · RMC>TA,AS dec.b z · L>RMCL · RMP>AD,TA inc.w Ra(AD) · D>DO Rd · gap · Wa(AS) · — · gap · bit:msend · gap |  | 3 |
| `row 0 MS 8 out inc` | — · ack:ms · RMC>TA,AS dec.b z · L>RMCL · RMP>TA inc.w Ra(AS) · D>DO Rd · RMP>AD Wa(AD) · — · L>RMP · bit:msend · gap · gap |  | 2 |
| `row 0 MS 8 out kept` | — · ack:ms · RMC>TA,AS dec.b z · L>RMCL · RMP>TA inc.w Ra(AS) · D>DO Rd · RMP>AD Wa(AD) · — · gap · bit:msend · gap |  | 2 |
| `row 2 MULU R8` | $2 · R0>Q · RA>TA · ms.b clr · ms.b · ms.b · ms.b · ms.b · ms.b · ms.b · ms.b · Q>RXR · gap · gap · gap · gap · gap | L>RA | 5 |
| `row 2 MULUW R16` | $2 · R0>Q · RAX>TA · ms.w clr · ms.w · ms.w · ms.w · ms.w · ms.w · ms.w · ms.w · ms.w · ms.w · ms.w · ms.w · ms.w · ms.w · ms.w · ms.w · Q>R0 · gap · gap · gap · gap · gap · gap | L>RAX | 6 |
| `row 1 NOP` | — · gap · gap |  | 2 |
| `row 4 NOP4` | ^4 · gap · gap · gap · gap · gap · U>DO · Wa(SFR4) $4 |  | 5 |
| `row 1 POP LIST` | — · SP>AD Ra(AD) sp+ · D>PSWL Rd · SP>AD Ra(AD) sp+ · D>PSWH Rd · gap |  | 1 |
| `row 2 POP LIST` | — · gap · $2 · I>TB n=0 · [ pb.b z · exit(z) · sr.b · if(lb){ L>TB · SP>AD Ra(AD) sp+ · Rd · D>RNPL · SP>AD Ra(AD) sp+ · Rd · D>RNPH n+ } else{ L>TB n+ · gap } ]* · gap · gap · gap · gap |  | 6 |
| `row 2 POPU LIST` | — · gap · RU>TA,AD · $2 · I>TB n=0 · [ pb.b z · exit(z) · sr.b · if(lb){ L>TB inc.w · Ra(AD) · L>AD,TA inc.w Rd · D>RNPL · Ra(AD) · L>AD,TA Rd · D>RNPH n+ } else{ L>TB n+ · gap } ]* · pa.w · gap · gap · gap | L>RU | 5 |
| `row 1 PUSH LIST` | — · PSW>DO sp- · SP>AD Wa(AD,H) sp- · — · SP>AD Wa(AD,L) |  | 0 |
| `row 2 PUSH LIST` | — · gap · $2 · I>TB n=7 · [ pb.b z · exit(z) · sl.b · if(lb){ L>TB · RNP>DO sp- · SP>AD Wa(AD,H) sp- · — · gap · SP>AD Wa(AD,L) n- } else{ L>TB n- · gap } ]* · gap · gap · gap · gap |  | 7 |
| `row 2 PUSHU LIST` | — · gap · RU>TA · $2 · I>TB n=7 · [ pb.b z · exit(z) · sl.b · if(lb){ L>TB dec.w · RNP>DO · L>AD,TA dec.w Wa(AD,H) · — · gap · L>AD,TA Wa(AD,L) n- } else{ L>TB n- · gap } ]* · pa.w · gap · gap · gap | L>RU | 6 |
| `row 1 RET` | — · SP>AD Ra(AD) sp+ · D>PCL Rd · SP>AD Ra(AD) sp+ · D>PCH Rd · PC>SPC · J · Jf |  | 0 |
| `row 3 RETCS addr16` | $2 · R54>PC,SPC $3 · TGM>R54 · J · Jf · R76>PSW · gap · gap · rst ack:ret |  | 2 |
| `row 1 RETI` | — · SP>AD Ra(AD) sp+ · D>PCL Rd · SP>AD Ra(AD) sp+ · D>PCH Rd · PC>SPC · SP>AD Ra(AD) sp+ · D>PSWL Rd · SP>AD Ra(AD) sp+ · D>PSWH Rd · rst ack:ret · J · Jf · gap · gap · gap · gap |  | 4 |
| `row 2 ROL4 [P]`<br>`row 2 ROR4 [P]` | $2 · RB>AD · RA>TA · Ra(AD) · D>TB d4m.b Rd · L>DO d4a.b Wa(AD) · gap | L>RA | 1 |
| `row 2 SEL RB`<br>`row 2 SEL RB,ALT` | $2 · I>BANK · gap · gap |  | 2 |
| `row 2 SHIFT R16,IMM` | $2 · R0>TB · I>TA pa.b z · [ exit(z) · sh.w! · L>TB dec.b z · L>TA ]* · pb.w | L>R0 | 0 |
| `row 2 SHIFT R8,IMM` | $2 · R0>TB · I>TA pa.b z · [ exit(z) · sh.b! · L>TB dec.b z · L>TA ]* · pb.b | L>R0 | 0 |
| `row 0 STBY` | PC>SPC stby · J · Jf |  | 0 |
| `row 1 XCH R8,R8` | — · R0>TA pa.b · R1>TB · L>R1 pb.b | L>R0 | 0 |
| `row 2 XCH R8,R8` | $2 · R0>TA pa.b · R1>TB · L>R1 pb.b | L>R0 | 0 |
| `row 2 XCH R8,[+]` | $2 · RB>AD,TA inc.w · L>RB · R0>DO Ra(AD) · Rd · D>R0 Wa(AD) · gap |  | 1 |
| `row 2 XCH R8,[-]` | $2 · RB>AD,TA dec.w · L>RB · R0>DO Ra(AD) · Rd · D>R0 Wa(AD) · gap |  | 1 |
| `row 3 XCH R8,[D]` | $3 · RB>TA · I>TB add.w ad · gap · R0>DO Ra(AD) · Rd · D>R0 Wa(AD) · gap |  | 2 |
| `row 4 XCH R8,[D]` | ^4 · RB>TA $4 · I>TB add.w ad · gap · R0>DO Ra(AD) · Rd · D>R0 Wa(AD) · gap |  | 2 |
| `row 2 XCH R8,[P]` | $2 · RB>AD · gap · R0>DO Ra(AD) · Rd · D>R0 Wa(AD) · gap |  | 2 |
| `row 2 XCH R8,[S]` | $2 · R0>DO Ra(P) · D>AD Rd · Ra(AD) · Rd · D>R0 Wa(AD) |  | 0 |
| `row 2 XCH R8,[X16]` | $2 · RB>TA · RX>TB add.w ad · gap · R0>DO Ra(AD) · Rd · D>R0 Wa(AD) · gap |  | 2 |
| `row 2 XCH R8,[X8]` | $2 · RB>TA · RX>TB add.w ad · gap · R0>DO Ra(AD) · Rd · D>R0 Wa(AD) · gap |  | 2 |
| `row 4 XCH R8,[X8]` | ^4 · RX>TA $4 · I>TB add.w ad · gap · R0>DO Ra(AD) · Rd · D>R0 Wa(AD) · gap |  | 2 |
| `row 2 XCH R8,saddr`<br>`row 2 XCHW R16,saddr` | $2 · R0>DO Ra(1) · Rd · D>R0 Wa(1) |  | 0 |
| `row 3 XCH saddr,saddr`<br>`row 3 XCHW saddr,saddr` | $3 · Ra(1) · D>DO Rd · Ra(0) · Rd · Wa(0) · — · D>DO Wa(1) |  | 0 |
| `row 2 XCHBK [+],[+]`<br>`row 2 XCHBK [-],[-]` | $2 · gap · gap · gap · [ RS>AD Ra(AD) · D>DO Rd · gap · RB>AD,TA stp.w Ra(AD) · Rd · L>RB Wa(AD) · D>DO · RS>AD,TA stp.w · L>RS Wa(AD) · — · RC>TA dec.b z · gap · exit(z) · L>RC · gap · gap ]* | L>RC | 7 |
| `row 2 XCHM [+],R8`<br>`row 2 XCHM [-],R8` | $2 · RA>DO · gap · gap · [ RB>AD,TA stp.w Ra(AD) · Rd · D>RA Wa(AD) · — · L>RB · RC>TA dec.b z · gap · exit(z) · L>RC · RA>DO · gap ]* | L>RC | 4 |
| `row 2 XCHW R16,R16` | $2 · R0>TA pa.w · R1>TB · L>R1 pb.w · gap | L>R0 | 1 |

187 rows for 277 signatures.
