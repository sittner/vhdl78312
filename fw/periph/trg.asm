; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; fw/periph/trg.asm: the A/D converter's external trigger and timer 0's start on INTE2 (test P14 of
; the peripheral bench requests).  Pin 20 (INTE2) carries the bench host's GPIO17 stimulus (BC548,
; pulled low while the GPIO is high; 15 k pull-up on the board) and scope CH2.  INTM stays as the monitor has it
; (00H: INTE2 on the falling edge).
; Parameters: +0 ADM (D3H: CS, TRG, FR = 1, AN1, select), +1 TMC0 (02H: TRG = 1, TS0 = 0, fCLK/6, interval).
; The routine arms both, polls EXIF2 (EXIC2.7, masked) for up to 8 x 65536 turns, then (MARK: the marker write) reads TM0,
; polls ADIC.7 for the first ADF, reads TM0, clears ADF, polls for the second ADF, reads TM0.
; Result at D100: +0/+1 TM0 at EXIF2 found (low, high), +2/+3 TM0 at the first ADF, +4 polls to the first ADF,
; +5/+6 TM0 at the second ADF, +7 polls to the second, +8 1 if EXIF2 was found, +9 ADIC right after EXIF2 was found
; (about 150 states behind the edge: a conversion started by the edge may already have ended, 11.0 b).
; P14 b (third part): the wait loop also tests ADIC.7: +13 = 1 if ADF was set BEFORE EXIF2, with +10/+11 DE (low,
; high) and +12 B at that turn (DE counts down from 0000H, B from 8: the turn since the ADM write); 0 otherwise.
; Leaves ADM = 00H, TMC0 = 00H, EXIC2 = 47H, ADIC = 47H.  Words are stored byte by byte (MOVW !addr16,AX is uPD78312A-only).
        cpu     78310
        page    0
        include "reg78310.inc"

PAR     equ     0c0f0h
RES     equ     0d100h

        org     0c000h
        mov     a,#00h
        mov     !RES+8,a
        mov     !RES+10,a               ; +10 ... +12 are written only when ADF comes early: cleared here, so that
        mov     !RES+11,a               ; they are never stale D100 bytes (the third part's P14 b read 80H there)
        mov     !RES+12,a
        mov     !RES+13,a
        mov     TMC0,#00h
        movw    MD0,#0ffffh
        mov     EXIC2,#47h
        mov     ADIC,#47h
        mov     a,!PAR+1
        mov     TMC0,a                  ; armed: TS0 is set by the valid INTE2 edge [M: PDF 133]
        mov     a,!PAR+0
        mov     ADM,a                   ; TRG = 1: stopped until the edge [M: PDF 167]
        movw    de,#0000h
        mov     b,#8                    ; about 2 s: the host's pulse comes about 1 s after the call
wt:     bt      EXIC2.7,fnd
        bt      ADIC.7,early            ; P14 b: a conversion while TRG waits?
        decw    de
        movw    ax,de
        or      a,x
        bnz     wt
        dbnz    b,wt
        br      fin
early:  movw    ax,de
        mov     !RES+11,a
        mov     a,x
        mov     !RES+10,a
        mov     a,b
        mov     !RES+12,a
        mov     a,#01h
        mov     !RES+13,a
wt2:    bt      EXIC2.7,fnd             ; the rest of the wait without the ADIC test (ADF stays set for +9)
        decw    de
        movw    ax,de
        or      a,x
        bnz     wt2
        dbnz    b,wt2
        br      fin
fnd:
        ifdef   MARK
        mov     a,#15h
        mov     !0d1e0h,a
        endif
        movw    ax,TM0
        mov     !RES+1,a
        mov     a,x
        mov     !RES+0,a
        mov     a,ADIC
        mov     !RES+9,a
        mov     b,#00h
q1:     inc     b
        bz      q1e
        bf      ADIC.7,q1
q1e:    movw    ax,TM0
        mov     !RES+3,a
        mov     a,x
        mov     !RES+2,a
        mov     a,b
        mov     !RES+4,a
        clr1    ADIC.7
        mov     b,#00h
q2:     inc     b
        bz      q2e
        bf      ADIC.7,q2
q2e:    movw    ax,TM0
        mov     !RES+6,a
        mov     a,x
        mov     !RES+5,a
        mov     a,b
        mov     !RES+7,a
        mov     a,#01h
        mov     !RES+8,a
fin:    mov     ADM,#00h
        mov     TMC0,#00h
        mov     EXIC2,#47h
        mov     ADIC,#47h
        ret
