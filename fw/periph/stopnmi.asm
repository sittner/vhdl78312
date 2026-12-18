; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; fw/periph/stopnmi.asm: STOP released by the NMI pin, the watchdog interval as the oscillation wait, the watchdog in STOP
; (group 3 of the third part; bench file "Group 3").  NEEDS THE USER'S WORD PER RUN (STOP), and the GPIO17 stimulus on
; NMI (pin 17).  The board has a 12.0 MHz crystal on X1 / X2 (service notes p. 13: X1, C48 / C49 33 pF), not an external
; clock, so STOP is allowed electrically [M: PDF 95, 535].
; The routine installs an NMI handler (CF00H) and a watchdog handler (CF0CH) that log, writes MOV WDM,#WDMV (the
; stabilisation interval: WDI2 - 0; RUN as given), the marker, then MOV STBC,#02H (STP = 1; CK = 00 as now; SBF written 0,
; which leaves it as it is [M: PDF 213]).  The host pulses NMI about 1.2 s later.  The bus capture (triggered on the NMI
; edge on CH2) shows the last cycle before STOP, the edge, and the first cycle after it.
; Result at D100: +0 entries, then id (1 watchdog, 3 NMI, 5 back behind the STOP instruction), TM1 high, TM1 low
; (TM1 at fCLK/6 started right before STOP: it stops with the clock).  Leaves WDM = 00H, TMC1 = 00H, both slots RETI.
        cpu     78310
        page    0
        include "reg78310.inc"

        ifndef  WDMV
WDMV    equ     00h
        endif
RES     equ     0d100h
NSLOT   equ     0cf00h
WSLOT   equ     0cf0ch

        org     0c000h
        mov     a,#0
        mov     !RES,a
        movw    hl,#nmij
        movw    de,#NSLOT
        mov     c,#3
c1:     mov     a,[hl+]
        mov     [de+],a
        dbnz    c,c1
        movw    hl,#wdj
        movw    de,#WSLOT
        mov     c,#3
c2:     mov     a,[hl+]
        mov     [de+],a
        dbnz    c,c2
        mov     TMC1,#00h
        movw    MD1,#0ffffh
        mov     TMC1,#80h               ; TS1, fCLK/6
        mov     wdm,#WDMV
        ifdef   MARK
        mov     a,#15h
        mov     !0d1e0h,a
        endif
        mov     stbc,#02h               ; STOP
        nop
        mov     a,#5
        call    !log
        mov     wdm,#00h
        movw    de,#0000h               ; a watchdog request after the release would come within 1.4 s at most
w1:     decw    de
        movw    ax,de
        or      a,x
        bnz     w1
        mov     wdm,#00h
        mov     TMC1,#00h
        mov     a,#57h
        mov     !NSLOT,a
        mov     !WSLOT,a
        ret

log:    push    hl
        push    bc
        mov     c,a
        mov     a,!RES
        cmp     a,#8
        bnc     lg9
        mov     b,a
        movw    hl,#RES+1
        cmp     a,#0
        bz      lgw
lgl:    incw    hl
        incw    hl
        incw    hl
        dbnz    b,lgl
lgw:    mov     a,c
        mov     [hl+],a
        movw    ax,TM1
        mov     [hl+],a
        mov     a,x
        mov     [hl],a
        mov     a,!RES
        inc     a
        mov     !RES,a
lg9:    pop     bc
        pop     hl
        ret

wdh:    push    ax
        mov     a,#1
        call    !log
        mov     wdm,#00h
        pop     ax
        reti
nmih:   push    ax
        mov     a,#3
        call    !log
        pop     ax
        reti
nmij:   br      !nmih
wdj:    br      !wdh
