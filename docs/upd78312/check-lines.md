<!-- Copyright (C) 2026 Sascha Ittner -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# µPD78312: the check lines of `check-machine` and `make check-periph-parts`
A record: made from the checks' own lists by a generator that is no longer in the tree; it is kept by hand.

What each line is: the lines the tags `[C: check-machine x]` and `[C: check-periph-parts x]` of `docs/upd78312/cpu.md` name, made from the checks' own lists.

## 1. `check-machine`

The make target `check-machine` and the program that runs its lines (`checks.py`) are not part of this repository; the programs of the column Command are in `hdl/upd78312/machine`, where the line does not say otherwise. Each line compares stored captures of the chip's pins (or the function tests' result blocks) with the CPU machine; the numbers are those the line prints when it passes (equal / total where a line counts captures, forms or blocks). A line marked "pins a failing count: not evidence for the rule" passes by printing a count below its total: it holds the gap steady, and the captures it counts are not evidence for the rule `cpu.md` states (the gap is a decided question or a line of `cpu.md` chapter 8).

| Line | Command | Numbers the line prints when it passes |
|---|---|---|
| `check-machine stored 904 / 904` | `m2.py bus @stored` | 904 / 904 |
| `check-machine round 808 / 808` | `m2.py bus @round` | 808 / 808 |
| `check-machine irq 614 / 614` | `m2.py bus @irq` | 614 / 614 |
| `check-machine q34 168 / 168` | `m2.py bus q34` | 168 / 168 |
| `check-machine standby 295 / 295` | `m2.py bus q32 q33 q35 q36 q37 q38 q45 q46 q49` | 295 / 295 |
| `check-machine nmi 59 / 59` | `m2.py bus q29 q47 q47b` | 59 / 59 |
| `check-machine inte2 204 / 205` | `m2.py bus q54` | 204 / 205 (pins a failing count: not evidence for the rule) |
| `check-machine q39 44 / 44` | `m2.py bus q39` | 44 / 44 |
| `check-machine q40 400 / 400` | `m2.py bus q40` | 400 / 400 |
| `check-machine q41 35 / 35` | `m2.py bus q41 q50` | 35 / 35 |
| `check-machine q42 234 / 234` | `m2.py bus q42 q51 q52 q53 q55 q56 q56r q57 q58 LATCH_SPLIT=1` | 234 / 234 |
| `check-machine q59 8 / 48` | `m2.py bus q59` | 8 / 48 (pins a failing count: not evidence for the rule) |
| `check-machine q59b 2 / 57 / 37 / 55` | the machine's tool on q59b (not in this repository) | 2 / 57 / 37 / 55 (pins a failing count: not evidence for the rule) |
| `check-machine latch 123 / 194` | `latch.py check` | 123 / 194 (pins a failing count: not evidence for the rule) |
| `check-machine q43 129 / 129` | `m2.py bus q43 q44 q44w` | 129 / 129 |
| `check-machine reset 28 / 28` | `m2.py reset @all` | 28 / 28 |
| `check-machine time 1681 / 1681` | `m2.py time` | 1681 / 1681 |
| `check-machine func 3707 / 3708` | `m3.py func` | 3707 / 3708 (pins a failing count: not evidence for the rule) |
| `check-machine rows 187 / 23 / 17 / 147 / 0` | `m3.py rows` | 187 / 23 / 17 / 147 / 0 |
| `check-machine sets 124 / 128` | `m3.py sets` | 124 / 128 (pins a failing count: not evidence for the rule) |
| `check-machine manual 184 / 43 / 50` | `m1.py manual` | 184 / 43 / 50 |

The sets q5, q5b and q6d (in `stored`), q59 and q59b call routines of the mask ROM's user program: their programs and
stored results are not part of this repository (they hold that program's code); the lines above read their captures
as inputs.

## 2. `make check-periph-parts`

`hdl/upd78312/periph/check.py`: one line per test id (the `Axx`, `Bxx`, `Wx` of the tags), as it prints today:

```
ok   A2 P17 refresh request (RFT = 01: TBC4 every 32 states): p17b_11/0: turns {32: 319, 36: 8, 39: 2, 44: 1}, refresh cycles 332, the part [331, 332]; p17b_11/1: turns {32: 319, 36: 8, 39: 2, 44: 1}, refresh cycles 332, the part [331, 332]; p17b_00/0: turns {33: 320, 41: 1}, refresh cycles 0, the part [0]; p17b_00/1: turns {33: 320, 41: 1}, refresh cycles 0, the part [0]
ok   A4 P20 overflow (256 counts of TBC6 / 8 / 10 / 12): 80H: 32874 states, the part 32768 less the phase, remainder 106 ... 232; 82H: 130968 states, the part 131072 less the phase, remainder -104 ... 400; 84H: 523008 states, the part 524288 less the phase, remainder -1280 ... 736; 86H: 2094848 states, the part 2097152 less the phase, remainder -2304 ... 5760
ok   A4 P20 window (16 counts): 21 / 21 calls; distance = 153 + 37.01 D states; faults up to 1966, clears from 2077
ok   A6 P28 STOP wait (256 tap periods, RUN or not; start-up parked): stopnmi_80_0: first ALE 38208 states behind the edge, the part 32640 ... 32760, the start-up implied 5448 ... 5568 states; stopnmi_02_0: first ALE 135879 states behind the edge, the part 130560 ... 131040, the start-up implied 4839 ... 5319 states
ok   timer = machine: 9504 / 9504 reads and flag lists as m2 (TM_START 2, TMC_LONG 6, UF -5)
ok   A8 P19 c (NOTE 2): 2 / 2 records (96 samples)
ok   A9 P19 d (TM0 write while counting): 2 / 2 records (96 samples)
ok   A10 P19 h (T-2): 1 / 1 records (48 samples)
ok   A11 P19 f (O-1, TMC0): 11 / 11 records (528 samples)
ok   A12 P19 fm (MD0 as the counter): 1 / 1 records (48 samples)
ok   A13 P19 e2 / e3 (fCLK/12 selectors): 2 / 2 records (480 samples)
ok   A13 P19 e1 (TM0 on TCLK0 = fCLK/128): 1 / 1 records (240 samples)
ok   A9 - A14 alternative: a byte written on an edge wins over that edge's count: refuted by 7 of 7 records: P19a40L call 0, P19a40L call 1, P19d call 0, P19d call 1, P19f47 call 0, P19f4A call 0, P19fm call 0
ok   A14 P19 a / b (one-shot starts): 12 / 12 records (576 samples)
ok   A15 F1 fitted on r2/P22b call 0: F1 (the P3 read's sampling state) in [0, 1, 2]
ok   A15 P22 b (TO1, F1 = 1): 2 / 2 records (400 samples)
ok   count = machine (UDC0 reads): 594 / 594 reads as m2 (CU_START 1)
ok   count = machine (CRF00): the part sets CRF00 [0] states from m2's (CUF -2, q30 C); r4/B2e83 confirms it directly. CRF10 comes one count clock later (r2/P18e_cr83): the machine has no CRF10 yet, it must take the part's rule (section 4)
ok   A17 P18 a, b, c, f (count, modulo): 4 / 4 records (192 samples)
ok   A18 P18 d, e (CRF10 one state behind the count clock after the match): 16 / 16 records (448 samples)
ok   A18 alternative: CRF10 at the match (m2 CUF's reading for CRF00): refuted by 2 of 16 records: P18e_cr83 call 0, P18e_cr83 call 1
ok   A18 / B2 / B5 compare flag per channel (CRF00 and CRF01 at the match, CRF10 and CRF11 a count clock later): B2e82/0 (channel 0, phase [0, 3]): match fits, next fits too (the control); B2e82/1 (channel 0, phase [0, 3]): match fits, next fits too (the control); B2e83/0 (channel 0, phase [0, 3]): match fits, next refuted; B2e83/1 (channel 0, phase [0, 3]): match fits, next refuted; P18e_cr83/0 (channel 1, phase [0, 3]): next fits, match refuted; P18e_cr83/1 (channel 1, phase [0, 3]): next fits, match refuted; B5c0182/0 (channel 0, phase [0, 3]): match fits, next fits too (the control); B5c0182/1 (channel 0, phase [0, 3]): match fits, next fits too (the control); B5c0183/0 (channel 0, phase [0, 3]): match fits, next refuted; B5c0183/1 (channel 0, phase [0, 3]): match fits, next refuted; B5c1182/0 (channel 1, phase [0, 3]): next fits, match fits too (the control); B5c1182/1 (channel 1, phase [0, 3]): next fits, match fits too (the control); B5c1183/0 (channel 1, phase [0, 3]): next fits, match refuted; B5c1183/1 (channel 1, phase [0, 3]): next fits, match refuted
ok   A19 P18 i (K-1): 4 / 4 records (192 samples)
ok   A20 F2 fitted on r2/P22c call 0: F2 (TO1's rising edge to the clear) in [7, 8, 9, 10, 11, 12]
ok   A20 F2 = 7 and 8 are one circuit for a CLR from TO1 (13.3): identical bytes for every chain phase in r2/P22c (2), r3/P22d1, d2: TO1 and the count clock come from one divider, so the remover's output 7 or 8 states behind TO1 lands on the same count edge; only a CLR edge free against the chain (a stimulus on the CLR1 pin: a lead) separates them
ok   A20 / A21 F2 checked on P22c call 1, P22d1, P22d2: F2 in [7, 8] of [7, 8, 9, 10, 11, 12]
ok   A20 P22 c (CLR1 clear, F2 = 7): 2 / 2 records (400 samples)
ok   A21 P22 d (capture on CLR1, F2 = 7): 2 / 2 records (400 samples)
ok   A21 alternative: the capture at the count edge too: refuted for every F2 0 ... 15
ok   A22 P18 g, h (capture unit on UDC0's count clock): P18g: 48 samples, phase [0, 1, 2, 3, 4, 5], t0 [0, 1, 2]; P18h: 48 samples, phase [0, 1, 2, 3, 4, 5], t0 [0, 1, 2, 3]
ok   A23 P25 (CPT0 write, OVF): P25w 5AH x 16; P25o1 80H x 16; P25o2 00H x 16; P25o3 80H x 16
ok   A25 F1 (from part 2: 0 ... 2) on the real-time port records: F1 in [0, 1, 2] fits all of them
ok   A25 P23 (real-time transfer, F1 = 1): 17 / 17 records (816 samples)
ok   A25 alternative R-2: a transfer only on the flag's 0 -> 1: refuted by 1 of 17 records: P23c1 call 0
ok   A26 P23 d0, q, ph (the buffer pair): P23ph 20H; P23q1 2BH; P23q2 2BH; P23q2/1 2BH; P23q2/2 2BH; P23q3 2BH; P23q4 2BH; P23p0 38H; P23pp 38H; P23pp/1 38H; r3b FF3AH 88H = FF3BH 88H
ok   A27 P21 (read multiplexer, fixed nibbles, byte read-modify-write): op 0: 4FH 0FH CFH FFH 60H 60H 60H 00H CFH 59H 79H; op 1: 4FH 0FH CFH FFH 60H 60H 61H 61H CFH 59H 79H; op 2: 4FH 0FH CFH FFH 60H 60H 60H 40H CFH 59H 79H; op 3: 4FH 0FH CFH FFH 60H 60H 60H 60H CFH 59H 79H
ok   A24 P22 a, e (PWM width N, 100 %, the byte race; F1 = 1): 15 records: P22a 1 phase, P22a/1 1 phase, P22e3F 1 phase, P22e41 1 phase, P22eh 169 phases, P22er 1 phase, P22er/1 3 phases, P22er/2 1 phase, P22er/3 1 phase, P22er/4 1 phase, P22er/5 1 phase, P22er/6 1 phase, P22er/7 3 phases, P22er/8 3 phases, P22er/9 1 phase
ok   A24 P22 ep (PWM0 reads the register): 48 samples of 40H
ok   A24 alternative W-2: width N - 1: refuted by 4 of 4 records: P22a, P22a, P22e3F, P22e41
ok   A24 alternative W-2: width N + 1: refuted by 4 of 4 records: P22a, P22a, P22e3F, P22e41
ok   A28 P16 (A/D start: the first 6-state edge 4 states behind the write, 10 steps of 12 / 18): p16_13: 8 / 8 records (64 ADF found by the polls, every other poll without), chain phase from the TM0 read [(1, 5)] (phase, read length); p16_03: 8 / 8 records (64 ADF found by the polls, every other poll without), chain phase from the TM0 read [(1, 5)] (phase, read length)
ok   A28 alternative: CS seen in the write's acting state + 1: refuted: 10 / 16 records
ok   A28 alternative: one 6-state period behind the edge (1.2 a): refuted: 0 / 16 records
parked A16 P14, P14 b (TRG: the timer and the converter started by EXIF2 set signal, G-1): 5 / 6 records; trg_0: edge -73.2, EXIF2 -71, TM0 FFF1H FFDAH FFBBH, 4 ADIC reads: phase [0, 3, 4, 5]; trg_1: edge -63.8, EXIF2 -61, TM0 FFF3H FFDCH FFBDH, 4 ADIC reads: phase [3, 4]; trg_2: edge -79.0, EXIF2 -76, TM0 FFF0H FFD9H FFBAH, 4 ADIC reads: phase [0, 3, 4, 5]; trg_0: edge -82.2, EXIF2 -80, TM0 FFF2H FFDBH FFBCH, 4 ADIC reads: NONE; trg_1: edge -65.0, EXIF2 -62, TM0 FFF2H FFDBH FFBCH, 4 ADIC reads: phase [0, 1, 4, 5]; trg_2: edge -87.7, EXIF2 -85, TM0 FFEEH FFD7H FFBEH, 3 ADIC reads: phase [0, 1, 5]; p14b/0 OPEN: its CH2 edge is clean at -82.2, but the TM0 bytes (F2H FFH, as p14b/1 whose edge is 17 states later) and the ADIC polls both need EXIF2 about 16 states later than the remover gives (s = -64 fits both parts): the signal was late in that call, cause not in the record; parked (14.8)
ok   A5 P27, P27 m (PRC: a nesting priority between NMI and the watchdog): wdnmi 80H: the part 1 3 4 2 1, the records 1 3 4 2 1 / 1 3 4 2 1 / 1 3 4 2 1; wdnmi 90H: the part 1 2 1 3 4, the records 1 2 1 3 4 / 1 2 1 3 4 / 1 2 1 3 4; nmiwd 80H: the part 3 4 1 2, the records 3 4 1 2 / 3 4 1 2 / 3 4 1 2; nmiwd 90H: the part 3 1 2 4, the records 3 1 2 4 / 3 1 2 4 / 3 1 2 4
ok   A5 alternative: no nesting between the two (PDF 195): refuted by wdnmi 80H, nmiwd 90H
ok   B1 F1 / F2 (r4/B1, 6 records, one chain phase for all: the code in front of the marker is the same): F1 in [1, 2] (0 refuted; r2/P24 refutes 2, line A35: F1 = 1), F2 in [7, 8, 9] (P22c: 7 ... 8; 7 and 8 one circuit for TO1, line A20), phase [0]
parked A16 B3: the sure pulses as TRG calls (t24_0: the timer started about 640 states early; t33_4, t5_0: the converter 2 ... 3 states late): 21 / 24 records; not reproduced: ['trg_t24_0', 'trg_t33_4', 'trg_t5_0']
parked B3 G-1 / G-2 (a pulse too short for the remover, TRG = 1; G-1 taken, 14.8): 1 sub-threshold pulse(s) in 25 calls: trg_t33_0: 124 ns above 1.4 V, no EXIF2, ADF before EXIF2 (+13) = 0; G-1 favoured (a one-sample raw detector would have restarted the converter with odds of about 3 in 4), not decided: the storage time of the BC548 makes such pulses rarely (none below 33 turns, 1 in 9 at 33)
ok   A30 F3 D_TX (TxD behind the generator's output; r3/p10r/rxflags_p0_0 with r2/P24, the BRG-pinned records): fits D_TX [3] (the BRG write clears the input clock's divider, so it fixes h); the part takes 3
ok   A30 b alternative: the BRG write leaves the input clock's divider running: each record fits alone, but all eleven with the same half against the write's parity ([1]): with a free divider the parity is random from call to call (the monitor's wait loop is 45 states), so 1 in 2^10 by chance: refuted as a coincidence, not by one record
ok   A30 P10 TxD (p10t, r5, r6: every STIC poll and every start bit; the transfer at the middle output, STF raised 6 states behind it and taken by STIC on the scan's 2-state phase of the last interrupt control register write): 110 / 110 records with no unknown but the generator state from the first start bit; 55 polls at a transfer + 7 decide the phase, every one as the rule says
ok   A30 alternative: the phase from STIC's own last write: refuted by r6/b9 7
ok   A30 alternative: STF always seen from + 7 (j = 0): refuted by p10t 3, r5/p10t 1, r6/b7a 9, r6/b7b 8, r6/b9 16
ok   A30 alternative: STF always seen from + 8 (j = 1): refuted by r5/p10t 3, r6/b7a 7, r6/b7b 8
ok   B8 the input clock at n = 1 (r6/b8, b8b, b8c, 48 records: TBC0's fall through the divider, bits of 8G; a BRG write clears the divider at every n, the tap runs on): 48 / 48 records (polls, first fall and rise); the TM0L records b8 + b8b at one TBC0 phase against the chain (1); the part's start bit - BRG write: b8 [579], b8b [579], b8c [579, 580] (the records: 579 in b8 and b8b, 579 / 580 in b8c)
ok   B8 alternative: the divider runs on at n >= 1 (the part's code until the sixth part): refuted: 6 b8b records are reproduced by no phase at all (txclk_p0_0, txclk_p0_2, txclk_p0_5, txclk_p0_11, txclk_p0_12, txclk_p0_15: the n = 0 write at an odd distance leaves the divider's other bit), and no one TBC0 phase fits b8 and b8b together
ok   B8 alternative: the write restarts the time base tap too: refuted by 7 of 16 b8c records (one residue for every call; the records have two)
ok   B12 TMF0 taken on the interrupt controller's scan phase (r7/b12 4, b12b 2: 40 underflows each, the timer part with every flag taken): 6 / 6 records, every TMIC0 poll (chain phase [4])
ok   B12 alternative: TMF0 set directly (seen a fixed time behind the underflow): refuted by b12b/tmtake_p0_0, b12b/tmtake_p0_1 (b12 cannot tell: its polls stand at one parity against the clears)
ok   A30 alternative: back to back, the transfer at the end of the stop bit: refuted by 4 of 4 records (txstf_p0_0, txstf_p0_1, txstf_p0_2, txstf_p0_3): the second STF windows
ok   A30 P9 (results/: mode 0 STF at the first poll, start (i); mode 1 waits for the generator): mode 0: 24 calls, polls [1]; mode 1: polls [2, 3, 4, 5] over 24 calls (the distribution is the machine's loop against a free generator)
ok   A30 alternative T1 / T2: the transfer at once / on the input clock (STF by the first poll in every call): refuted by 24 of 24 mode 1 calls
ok   A30 b the BRG write reloads the transmission generator (first boundary at the write's ALE + 4.1 + 2G k): (start bit - last write) mod 2G over p10r x 10 and P24: BRG 4.0 ... 4.2; the last SCM write spreads 67.0, TXB 14.1 states; without the reload one value in eleven calls would be chance (about 1 in 96^10)
ok   A31 P10 RxD (r3/p10r: every SEIC / SRIC poll, SRF L_RX behind the stop sample at 38 G, RXB FEH; the reply's TxD): 10 / 10 records
ok   B10 L_RX (r7/b10, 48 calls: SRF raised L_RX + rx_j behind the stop sample, rx_j in {0, 1} per call, taken on the scan phase; seen 5 or 6 states behind the stop sample): L_RX [3] for every sampling instant phi 0.05 ... 0.95 (the part takes 3); set directly it would be [4]: the take is the controller's rule (STF, TMF0), not decided by these calls
ok   B10 alternative: one latency with no jitter (either take): refuted: (found poll - stop sample) spans 21 states against a 20-state poll window in 48 calls
ok   B11 one stop bit sampled whatever SL is (r7/b11g 4 gapless, b11c 4 controls: two entries, SRF, FFH FFH): 8 / 8 calls
ok   B11 alternative: SL = 1 samples the second stop bit (a low one gives SEF): refuted by 4 of 4 gapless calls
ok   A32 P4, P4b (the comb: accept / refuse, RXB per G): 148 / 148 calls, each for some stretch s in 10.1 ... 12.2 states
ok   A33 P5 - P8 (flags, RXB, restart on a low level, overrun, parity): 64 / 64 calls, each for some stretch s in 10.1 ... 12.2 states
ok   A32 / A33 alternative: only a falling edge starts a frame: refuted by P5 G 19 F8H
ok   A32 / A33 alternative: R1 (SRF at the last character bit, SEF at the stop bit): refuted by P5 G 20 F8H
ok   A32 / A33 alternative: an overrun keeps the old byte: refuted by P6 G 48 F8FEH
ok   A32 / A33 alternative: no start check: refuted by P4b G 102 FFH
ok   A34 P26 (RXE = 0 drops the frame; after RXE = 1 a low level starts one, the start check applies): 7 / 7 records (r1: no entry, C0H; r2: FDH; r3: 55H; r4: F8H)
ok   A34 alternative: RXE = 0 pauses the frame, RXE = 1 resumes it: refuted by 2 of 2 records (p26_r1/rxe_p0_0, p26_r1/rxe_p0_1)
ok   A34 alternative: only a falling edge starts a frame: refuted by 2 of 2 records (p26_r4/rxe_p0_0, p26_r4/rxe_p0_1)
ok   A35 P24 (I/O mode transmit: /SCK and TxD in P2, the six TxD edges on CH4; read in state F1 = 1): 240 samples and 6 edges for h [0, 1]; F1 0: [0, 1], 2: [], 3: [] (F1 = 2 refuted here: the read at 177 takes TxD low, the pin rises at 179.14 and the internal signal is not later than the pin; B1 refuted F1 = 0: F1 = 1)
ok   W1 the wired machine: txstf with a BRG write (r6/b7a, b7b, b9: m2 with m3's field rows runs the program from the monitor's call; the serial part wired in; IntCtl.TAKE decides STF): 48 / 48 records: every STIC cycle's state, the result byte (the polls until STF) and the start bit, each against the machine's run at the record's own chain phase
ok   W2 the wired machine: tmtake (r7/b12, b12b: m2's own timer, its UF unchanged, and IntCtl.TAKE, 40 underflows from the program's own code): 6 / 6 records: every TMIC0 cycle (polls, finds, clears) at the record's state for one machine phase
ok   W1 / W2 alternative: the machine without the take (IntCtl.TAKE = False, the machine's earlier rule): refuted: W1 15 / 48, W2 0 / 6
0 failed
```
