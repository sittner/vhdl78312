; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; fw/periph/sfrrot.asm: sfrseq with three samples a turn (bench item B1 of the peripherals' fourth round): TM1L
; (its read ends on the timer clock, so the loop is locked to the chain and the record pins the phase), then PAD states (ROR), then P3 (bit 7: TO1's internal signal) and UDC1L (cleared
; by CLR1 = TO1). Each PAD moves the P3 and UDC1L reads one state against the chain.
; Parameters as sfrseq (+1, the sampled SFR, is not used); the writes go through the same whitelist (periph.seq).
; Result at D100: per turn TM1L, P3, UDC1L.
        cpu     78310
        page    0
        include "reg78310.inc"

        ifndef  PAD
PAD     equ     0
        endif
PAR     equ     0c0f0h
SAVE    equ     0fe30h
TM1LA   equ     0ff8ch
P3A     equ     0ff03h
UDC1LA  equ     0ff1eh

        org     0c000h
        movw    de,#PAR+4
        mov     a,!PAR+0
        mov     c,a
        call    !wlist
        movw    ax,de
        movw    SAVE,ax
        mov     a,!PAR+2
        mov     c,a
        movw    hl,#0d100h
        ifdef   MARK
        mov     a,#15h
        mov     !0d1e0h,a
        endif
smp:
        mov     a,TM1LA
        mov     [hl+],a
        if      PAD > 0
        ror     a,PAD
        endif
        mov     a,P3A
        mov     [hl+],a
        mov     a,UDC1LA
        mov     [hl+],a
        dbnz    c,smp
        movw    ax,SAVE
        movw    de,ax
        mov     a,!PAR+3
        mov     c,a
        call    !wlist
        ret
wlist:
        mov     a,c
        cmp     a,#00h
        bz      wle
wl:
        movw    hl,#0ff00h
        mov     a,[de+]
        mov     l,a
        mov     a,[de+]
        mov     [hl],a
        dbnz    c,wl
wle:
        ret
