<!-- Copyright (C) 2026 Sascha Ittner -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# µPD78312: the SFR timing per byte
A record: made by a generator that is no longer in the tree; it is kept by hand.

Per SFR byte the part that decodes it, the length of its cycle, the state a write acts in and the state a read samples in, and the value after /RESET; `docs/upd78312/cpu.md` 6.1 states the rules. Made from the peripheral parts (`hdl/upd78312/periph/`) and the CPU machine.

Owner = the part that decodes the address (`hdl/upd78312/periph/`: `timer`, `count`, `count.Capture`, `pwm`, `ports`, `adc`, `serial`; `sim.Flags` the interrupt control registers), or "CPU" for the registers the CPU itself acts on. Cycle = the states of the SFR cycle (a range: the unit's clock edge decides, `cpu.md` 3.1.1). The states count from the cycle's first state (T1) = 0; "n" is the cycle's length. Reset = the value after /RESET ([M] Table 7-1, PDF 222 - 224); empty = undefined after reset. The names are those of the emulator's SFR list (MAME's `upd78k3d.cpp`), a 16-bit register by its low byte.

| Address | Name | Owner | Cycle (states) | Write acts in state | Read samples in state | Reset |
|---|---|---|---|---|---|---|
| FF00H | P0 | ports | 3 | 1 | 1 |  |
| FF01H | P1 | ports | 3 | 1 | 1 |  |
| FF02H | P2 | ports | 3 | 1 | 1 |  |
| FF03H | P3 | ports | 3 | 1 | 1 |  |
| FF04H | P4 | — | 3 | — | — |  |
| FF05H | P5 | — | 3 | — | — |  |
| FF08H | CR00L | count | 3 … 5 | n + 1 (the edge behind the cycle's end) (before the edge's count) | n − 1 (the cycle's last state) |  |
| FF09H | CR00H | count | 3 … 5 | n + 1 (the edge behind the cycle's end) (before the edge's count) | n − 1 (the cycle's last state) |  |
| FF0AH | CR01L | count | 3 … 5 | n + 1 (the edge behind the cycle's end) (before the edge's count) | n − 1 (the cycle's last state) |  |
| FF0BH | CR01H | count | 3 … 5 | n + 1 (the edge behind the cycle's end) (before the edge's count) | n − 1 (the cycle's last state) |  |
| FF0CH | CR10L | count | 3 … 5 | n + 1 (the edge behind the cycle's end) (before the edge's count) | n − 1 (the cycle's last state) |  |
| FF0DH | CR10H | count | 3 … 5 | n + 1 (the edge behind the cycle's end) (before the edge's count) | n − 1 (the cycle's last state) |  |
| FF0EH | CR11L | count | 3 … 5 | n + 1 (the edge behind the cycle's end) (before the edge's count) | n − 1 (the cycle's last state) |  |
| FF0FH | CR11H | count | 3 … 5 | n + 1 (the edge behind the cycle's end) (before the edge's count) | n − 1 (the cycle's last state) |  |
| FF10H | CPT0L | count.Capture | 3 | 1 | 2 (the cycle's last state) |  |
| FF11H | CPT0H | count.Capture | 3 | 1 | 2 (the cycle's last state) |  |
| FF12H | CPT1L | count.Capture | 3 | 1 | 2 (the cycle's last state) |  |
| FF13H | CPT1H | count.Capture | 3 | 1 | 2 (the cycle's last state) |  |
| FF14H | PWM0L | pwm | R 3, W 2 | 1 (the cycle's last state) | 2 (the cycle's last state) |  |
| FF15H | PWM0H | pwm | R 3, W 2 | 1 (the cycle's last state) | 2 (the cycle's last state) |  |
| FF16H | PWM1L | pwm | 3 | 1 | 2 (the cycle's last state) |  |
| FF17H | PWM1H | pwm | 3 | 1 | 2 (the cycle's last state) |  |
| FF1CH | UDC0L | count | 3 … 5 | n + 1 (the edge behind the cycle's end) (before the edge's count) | n − 1 (the cycle's last state) |  |
| FF1DH | UDC0H | count | 3 … 5 | n + 1 (the edge behind the cycle's end) (before the edge's count) | n − 1 (the cycle's last state) |  |
| FF1EH | UDC1L | count | 3 … 5 | n + 1 (the edge behind the cycle's end) (before the edge's count) | n − 1 (the cycle's last state) |  |
| FF1FH | UDC1H | count | 3 … 5 | n + 1 (the edge behind the cycle's end) (before the edge's count) | n − 1 (the cycle's last state) |  |
| FF20H | PM0 | ports | 3 | 1 | 1 | FFH |
| FF21H | PM1 | ports | 3 | 1 | 1 | FFH |
| FF22H | PM2 | ports | 3 | 1 | 1 | FFH |
| FF23H | PM3 | ports | 3 | 1 | 1 | FFH |
| FF25H | PM5 | — | 3 | — | — | FFH |
| FF32H | PMC2 | ports | 3 | 1 | 1 | 0FH |
| FF33H | PMC3 | ports | 3 | 1 | 1 | 0FH |
| FF38H | RTPC | ports | 3 | 1 | 1 | 08H |
| FF3AH | P0L | ports | 3 | 1 | 1 |  |
| FF3BH | P0H | ports | 3 | 1 | 1 |  |
| FF40H | MM | CPU (MM: the wait states from the cycle's end) | 3 | — | — | 30H |
| FF41H | RFM | CPU (RFM: read every state) | 3 | — | — | 10H |
| FF42H | WDM | — | 3 | — | — | 00H |
| FF44H | STBC | CPU (STBC: HLT / STP, CK1) | 3 | — | — | 20H |
| FF46H | TBM | — | 3 | — | — | 00H |
| FF48H | INTM | — | 3 | — | — | 00H |
| FF4AH | ISPR | CPU (ISPR, read only) | 3 | — | — | 00H |
| FF4EH | CCW | CPU (CCW: EOS, TPF) | 3 | — | — | 00H |
| FF50H | SCM | serial | 3 | 1 | 1 | 00H |
| FF52H | SCC | serial | 3 | 1 | 1 | 00H |
| FF53H | BRG | serial | 3 | 1 | 1 | 00H |
| FF56H | RXB | serial | 3 | 1 | 1 |  |
| FF57H | TXB | serial | 3 | 1 | 1 |  |
| FF60H | FRCC | count.Capture | 3 | 1 | 2 (the cycle's last state) | 00H |
| FF64H | CPTM | count.Capture | 3 | 1 | 2 (the cycle's last state) | 00H |
| FF66H | PWMM | pwm | 3 | 1 | 2 (the cycle's last state) | 00H |
| FF68H | ADM | adc | 3 | 1 | 2 (the cycle's last state) | 00H |
| FF6AH | ADCR | adc | 3 | 1 | 2 (the cycle's last state) |  |
| FF70H | CUIM | — | 3 | — | — | 00H |
| FF72H | UDCC0 | count | 3 … 5 | n + 1 (the edge behind the cycle's end) (before the edge's count) | n − 1 (the cycle's last state) | 00H |
| FF74H | CRC | count | 3 | n + 1 (the edge behind the cycle's end) (before the edge's count) | 2 (the cycle's last state) | 00H |
| FF7AH | UDCC1 | count | 3 … 5 | n + 1 (the edge behind the cycle's end) (before the edge's count) | n − 1 (the cycle's last state) | 00H |
| FF80H | TMC0 | timer | 3 … 8 | n (the edge the cycle ends on) (before the edge's count) | n − 1 (the cycle's last state) | 00H |
| FF82H | TMC1 | timer | 3 … 8 | n (the edge the cycle ends on) (before the edge's count) | n − 1 (the cycle's last state) | 00H |
| FF88H | TM0L | timer | 5 … 10 | n (the edge the cycle ends on) (before the edge's count) | n − 1 (the cycle's last state) |  |
| FF89H | TM0H | timer | 5 … 10 | n (the edge the cycle ends on) (before the edge's count) | n − 1 (the cycle's last state) |  |
| FF8AH | MD0L | timer | 5 … 10 | n (the edge the cycle ends on) (before the edge's count) | n − 1 (the cycle's last state) |  |
| FF8BH | MD0H | timer | 5 … 10 | n (the edge the cycle ends on) (before the edge's count) | n − 1 (the cycle's last state) |  |
| FF8CH | TM1L | timer | 5 … 10 | n (the edge the cycle ends on) (before the edge's count) | n − 1 (the cycle's last state) |  |
| FF8DH | TM1H | timer | 5 … 10 | n (the edge the cycle ends on) (before the edge's count) | n − 1 (the cycle's last state) |  |
| FF8EH | MD1L | timer | 5 … 10 | n (the edge the cycle ends on) (before the edge's count) | n − 1 (the cycle's last state) |  |
| FF8FH | MD1H | timer | 5 … 10 | n (the edge the cycle ends on) (before the edge's count) | n − 1 (the cycle's last state) |  |
| FFC0H | CRIC00 | sim.Flags | 3 | 1 | 0 | 47H |
| FFC1H | CRMS00 | — | 3 | — | — |  |
| FFC2H | CRIC01 | sim.Flags | 3 | 1 | 0 | 47H |
| FFC4H | CRIC10 | sim.Flags | 3 | 1 | 0 | 47H |
| FFC5H | CRMS10 | — | 3 | — | — |  |
| FFC6H | CRIC11 | sim.Flags | 3 | 1 | 0 | 47H |
| FFC8H | EXIC0 | sim.Flags | 3 | 1 | 0 | 47H |
| FFC9H | EXMS0 | — | 3 | — | — |  |
| FFCAH | EXIC1 | sim.Flags | 3 | 1 | 0 | 47H |
| FFCBH | EXMS1 | — | 3 | — | — |  |
| FFCCH | EXIC2 | sim.Flags | 3 | 1 | 0 | 47H |
| FFCDH | EXMS2 | — | 3 | — | — |  |
| FFCEH | TMIC0 | sim.Flags | 3 | 1 | 0 | 47H |
| FFCFH | TMMS0 | — | 3 | — | — |  |
| FFD0H | TMIC1 | sim.Flags | 3 | 1 | 0 | 47H |
| FFD1H | TMMS1 | — | 3 | — | — |  |
| FFD2H | TMIC2 | sim.Flags | 3 | 1 | 0 | 47H |
| FFD3H | TMMS2 | — | 3 | — | — |  |
| FFDAH | SEIC | sim.Flags | 3 | 1 | 0 | 47H |
| FFDCH | SRIC | sim.Flags | 3 | 1 | 0 | 47H |
| FFDDH | SRMS | — | 3 | — | — |  |
| FFDEH | STIC | sim.Flags | 3 | 1 | 0 | 47H |
| FFDFH | STMS | — | 3 | — | — |  |
| FFE0H | ADIC | sim.Flags | 3 | 1 | 0 | 47H |
| FFE1H | ADMS | — | 3 | — | — |  |
| FFE2H | TBIC | sim.Flags | 3 | 1 | 0 | 47H |

**The registers marked "CPU"**: MM's wait states apply to the cycles that start behind the MM write's cycle (`cpu.md` 3.1.2); RFM is read in every state (`cpu.md` 3.1.6); STBC's HLT / STP act at the instruction boundary behind the write (`cpu.md` 3.9); ISPR is read only; CCW (EOS, TPF) is read by the controller in the state it needs it (`cpu.md` 3.6). **No owner (—)**: P4, P5, PM5, WDM (the watchdog takes its write in its own part), TBM, INTM, CUIM and the macro-service control registers xxMS (read by the transfer's held state, `cpu.md` 3.7) are decoded by no part here; P4, P5 and PM5 belong to the functions known from the manual only (`cpu.md` 7).
