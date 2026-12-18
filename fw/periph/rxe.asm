; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; fw/periph/rxe.asm: the receiver with RXE = 0 in the middle of a frame (third part, group 1; bench file "Third round").
; The host sends a two-byte MIDI message (C0H, then the byte under test 353 us later: the interface's spacing);
; the routine waits for the first byte's SRF, then counts D1 turns of a 9-state loop... (the states from the record),
; writes SCM = 09H (RXE = 0, the rest as 49H), counts D2 turns, writes SCM = 49H (RXE = 1) again, and polls SEIC.7 /
; SRIC.7 as rxflags does for up to 32 768 turns, logging up to 3 entries.
; Manual [PDF 149]: RXE set to 0 "during reception operation, reception processing is stopped at the time and a
; reception completion interrupt request does not occur".
; Parameters at C0F0: +0 D1 (low), +1 D1 (high), +2 D2 (low), +3 D2 (high)  (16-bit turn counts, 0 = 65 536)
; Result at D100: +0 RXB of the first byte, +1 entries (0 ... 3), then per entry turn low, turn high, flags (bit 7
; SEF, bit 6 SRF), RXB; +14 RXB as read at the end.  MARK: the marker write right behind the first byte's SRF.
; Leaves the monitor's serial set-up (SCM = C9H, BRG = 30H, flags cleared, RXB read).  No port, no mode register.
        cpu     78310
        page    0
        include "reg78310.inc"

PAR     equ     0c0f0h
RES     equ     0d100h
CNT     equ     0fe30h
FLG     equ     0fe31h
TRN     equ     0fe32h

        org     0c000h
        mov     a,#00h
        mov     !RES+1,a
        mov     a,RXB
        mov     SEIC,#47h
        mov     SRIC,#47h
        clr1    SCM.7                   ; the transmitter as rxflags leaves it: idle
        mov     SCM,#49h
        movw    de,#0000h
        mov     b,#8
w1:     bt      SRIC.7,got              ; the first byte (C0H)
        decw    de
        movw    ax,de
        or      a,x
        bnz     w1
        dbnz    b,w1
        br      fin
got:
        ifdef   MARK
        mov     a,#15h
        mov     !0d1e0h,a
        endif
        mov     a,RXB
        mov     !RES+0,a
        clr1    SRIC.7
        mov     a,!PAR+0
        mov     e,a
        mov     a,!PAR+1
        mov     d,a
d1:     decw    de
        movw    ax,de
        or      a,x
        bnz     d1
        mov     SCM,#09h                ; RXE = 0
        mov     a,!PAR+2
        mov     e,a
        mov     a,!PAR+3
        mov     d,a
d2:     decw    de
        movw    ax,de
        or      a,x
        bnz     d2
        mov     SCM,#49h                ; RXE = 1
        movw    hl,#RES+2
        mov     a,#3
        mov     CNT,a
        movw    TRN,#0000h
lp:     incw    TRN
        bt      SEIC.7,hit
        bt      SRIC.7,hit
        bf      TRN+1.7,lp
        br      fin
hit:    mov     a,SEIC
        and     a,#80h
        mov     FLG,a
        mov     a,SRIC
        shr     a,1
        and     a,#40h
        or      a,FLG
        mov     FLG,a
        mov     a,TRN
        mov     [hl+],a
        mov     a,TRN+1
        mov     [hl+],a
        mov     a,FLG
        mov     [hl+],a
        mov     a,RXB
        mov     [hl+],a
        mov     a,!RES+1
        inc     a
        mov     !RES+1,a
        clr1    SEIC.7
        clr1    SRIC.7
        dbnz    CNT,lp
fin:    mov     a,RXB
        mov     !RES+14,a
        clr1    SCM.6
        mov     BRG,#30h
        mov     SCM,#49h
        mov     a,RXB
        mov     SEIC,#47h
        mov     SRIC,#40h
        set1    SCM.7
        ret
