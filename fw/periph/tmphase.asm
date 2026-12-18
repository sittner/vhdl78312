; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; fw/periph/tmphase.asm: the two timers against each other, and a timer on fCLK/128 against the time base counter
; (tests P11, P12).
;
; mode 0  TM0 and TM1 both in interval mode on fCLK/6 from MD = FFFFH; TM1 is started PAD states later than the
;         shortest distance; then four reads of each, to the log (16 bytes).  If the two count on the same edges,
;         TM0 - TM1 is the same in all reads and steps by one count once per six pad states, at the same pad for
;         every run; counters on different edges show a difference that depends on which is read first.
; mode 1  TM1 on fCLK/128 from FFFFH; TBM = 00H (the tap TBC9: TBF every 1024 states), TBIC = 47H (masked).
;         Sixteen times: wait for TBF, wait D turns of DBNZ, read TM1, clear TBF; the low byte to the log.
;         1024 states are eight counts, so the bytes step by 8; swept over D the byte steps by one where the
;         timer's count edge lies behind the tap's falling edge.  If fCLK/128 is the time base counter's tap TBC6,
;         that place is the same in every run and after every reset; a divider of its own gives a place that
;         changes with the reset (the divider runs free of TMC0).
; Parameters at C0F0:  +0 mode   +1 D (1 ... 255)
; Assembly symbol PAD (0 ... 7) for mode 0.
; Leaves both timers stopped (TMC0 = TMC1 = 00H), TBIC = 47H, TBM = 00H (its reset value).
; The time base mode register is written with its reset value only; no port, no mode register, no STBC / WDM.
        cpu     78310
        page    0
        include "reg78310.inc"

        ifndef  PAD
PAD     equ     0
        endif

PAR     equ     0c0f0h
CNT     equ     0fe30h

        org     0c000h
        movw    hl,#0d100h
        mov     TMC0,#00h
        mov     TMC1,#00h
        movw    MD0,#0ffffh
        movw    MD1,#0ffffh
        mov     a,!PAR+0
        cmp     a,#00h
        bnz     m1
        mov     CNT,#04h
        movw    ax,TM0                  ; locks the code to the timer unit's clock (the value is not used)
        mov     TMC0,#80h
        if      PAD > 0
        ror     a,PAD
        endif
        mov     TMC1,#80h
rd0:
        movw    ax,TM0
        mov     [hl+],a
        mov     a,x
        mov     [hl+],a
        movw    ax,TM1
        mov     [hl+],a
        mov     a,x
        mov     [hl+],a
        dbnz    CNT,rd0
        br      fin
m1:
        mov     CNT,#10h
        mov     TBM,#00h
        mov     TBIC,#47h
        mov     TMC1,#0c0h              ; TS1 = 1, fCLK/128
tb0:
        bf      TBIC.7,tb0
        mov     a,!PAR+1
        mov     c,a
tb1:
        dbnz    c,tb1
        movw    ax,TM1
        mov     a,x
        mov     [hl+],a
        clr1    TBIC.7
        dbnz    CNT,tb0
fin:
        mov     TMC0,#00h
        mov     TMC1,#00h
        mov     TBIC,#47h
        ret
