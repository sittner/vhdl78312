; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; fw/periph/adsync.asm: the A/D converter's start against the timer unit's clock
; (the peripheral bench rounds, test P1; loaded through the monitor fw/remon, run with `call C000`).
;
; Question: the first ADF comes 7 ... 12 states later than one conversion period behind the ADM write, and differs
; from run to run (stored run of 2026-11-27, fw/periph/adc_stored.py).  Is the converter's step clock the timer
; unit's free-running fCLK/6?  A read of TM0 ends on the timer unit's clock edge, so the instruction behind it starts at a fixed distance from that edge: with the
; write of ADM right behind such a read the first ADF must come at a fixed time if the answer is yes, and move back
; state by state with the pad (period 6).
;
; Parameters at C0F0 (written by the host):
;   +0  ADM with CS = 0 (13H: AN1, FR = 1, select mode; 03H: FR = 0)
;   +1  number of conversions to log (1 ... 64)
; Assembly symbol PAD (0 ... 7): the count of the ROR between the timer read and the start, 0 = no ROR
; (periph.py assembles the eight variants; each count is one state more).
; Result at D100: TM0 as read (2 bytes; not on the uPD78312: see the store behind the start), then per conversion ADCR and the number of polls of ADIC.7 (0 = none in 256).
; Leaves: the converter stopped, TM0 stopped (TMC0 = 00H), ADIC = 47H.  No port, no mode register, no STBC / WDM.
        cpu     78310
        page    0
        include "reg78310.inc"

        ifndef  PAD
PAD     equ     0
        endif

PAR     equ     0c0f0h
CNT     equ     0fe30h

        org     0c000h
        movw    hl,#0d102h
        mov     a,!PAR+1
        mov     CNT,a
        mov     TMC0,#00h               ; timer 0 stopped
        movw    MD0,#0ffffh
        mov     TMC0,#80h               ; TS0 = 1, fCLK/6, interval mode: TM0 <- MD0, counts
        mov     a,!PAR+0
        mov     ADM,a                   ; input selected, conversion stopped
        mov     ADIC,#47h               ; ADF cleared, masked
        mov     a,ADCR
        ifdef   MARK
        mov     a,#15h                  ; bus-trace marker for the scope (MARK builds only: P10, P16, P17)
        mov     !0d1e0h,a
        endif
        nop
        nop
        nop
        nop
        movw    ax,TM0                  ; ends on the timer unit's clock: the code behind it is locked to that clock
        if      PAD > 0
        ror     a,PAD                   ; PAD states more (the rotated byte is TM0's high byte, stored rotated)
        endif
        set1    ADM.7                   ; CS = 1: start
        db      09h,90h,00h,0d1h        ; MOVW !0D100H,AX of the uPD78312A, as it ran on the bench (P16): on the uPD78312
                                        ; a no-operation of four bytes (docs/upd78312/cpu.md chapter 7, list item 32), so
                                        ; D100 / D101 never held TM0. Kept as bytes so the source stays the program of the
                                        ; stored captures; the assembler refuses the form (NEC IEU-1265D Table 1-2)
pc1:
        mov     b,#00h
pc2:
        inc     b
        bz      pc3                     ; 256 polls without ADF: give up, polls = 0
        bf      ADIC.7,pc2
pc3:
        clr1    ADIC.7
        mov     a,ADCR
        mov     [hl+],a
        mov     a,b
        mov     [hl+],a
        dbnz    CNT,pc1
        mov     a,!PAR+0
        mov     ADM,a                   ; stop
        mov     TMC0,#00h
        ret
