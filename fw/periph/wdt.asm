; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; fw/periph/wdt.asm: the watchdog (test F1 of the peripheral bench rounds;
; bench file P20).  Vector 000AH -> mask ROM 200FH -> the monitor's `BR !CF0CH` (RAM jump table entry 4, RETI after
; reset): the routine puts `BR !wdhdl` there and RETI back at the end.
; Assembly symbol WDMV: the WDM value (RUN = 1 and WDI; MOV WDM,#byte is the only way to write WDM).
; Parameters: +0 TMC0 (80H: fCLK/6, C0H: fCLK/128) for the time stamps; +1 / +2 D (low, high): turns of a 7-state..
;   loop (its states from a capture) between the first write and a second write of WDMV; D = 0: no second write.
; Result at D100: +0/+1 TM0 behind the first write, +2/+3 TM0 behind the second, +4/+5 TM0 in the handler,
;   +6 the handler's count, +7 WDM as read at the end (the register is "R/W" in Table 3-3).
; Leaves WDM = 00H (RUN = 0: stopped), TMC0 = 00H, the RAM slot RETI.
        cpu     78310
        page    0
        include "reg78310.inc"

        ifndef  WDMV
WDMV    equ     80h
        endif
PAR     equ     0c0f0h
SLOT    equ     0cf0ch
RES     equ     0d100h

        org     0c000h
        movw    hl,#jmp
        movw    de,#SLOT
        mov     c,#3
cp:     mov     a,[hl+]
        mov     [de+],a
        dbnz    c,cp
        mov     a,#00h
        mov     !RES+6,a
        mov     TMC0,#00h
        movw    MD0,#0ffffh
        mov     a,!PAR+0
        mov     TMC0,a
        mov     wdm,#WDMV               ; RUN 0 -> 1: the count starts (no fault)
        movw    ax,TM0
        mov     !RES+1,a            ; the word byte by byte: MOVW !addr16,AX (09 90) stored nothing on the chip (seen 2026-11-28)
        mov     a,x
        mov     !RES+0,a
        mov     a,!PAR+1                ; D: low byte at +1, high at +2 (byte loads: the 09-page word forms are uPD78312A-only)
        mov     x,a
        mov     a,!PAR+2
        movw    de,ax
        or      a,x
        bz      wt
dl:     decw    de
        movw    ax,de
        or      a,x
        bnz     dl
        mov     wdm,#WDMV               ; a clear while running: a fault inside the first 16 counts [M: PDF 177]
        movw    ax,TM0
        mov     !RES+3,a            ; the word byte by byte: MOVW !addr16,AX (09 90) stored nothing on the chip (seen 2026-11-28)
        mov     a,x
        mov     !RES+2,a
wt:     movw    de,#0000h               ; wait for the handler: at most 65536 turns (about 0.4 s; the longest overflow is 0.35 s)
        mov     b,#1
w1:     mov     a,!RES+6
        cmp     a,#00h
        bnz     wd
        decw    de
        movw    ax,de
        or      a,x
        bnz     w1
        dbnz    b,w1
wd:     mov     wdm,#00h
        mov     a,wdm                   ; the sfr form (W12 fixed in the vendored ASL; was MOV A,[HL] with HL = FF42H)
        mov     !RES+7,a
        mov     TMC0,#00h
        mov     a,#57h                  ; RETI back into the slot
        mov     !SLOT,a
        ret
wdhdl:
        push    ax
        movw    ax,TM0
        mov     !RES+5,a            ; the word byte by byte: MOVW !addr16,AX (09 90) stored nothing on the chip (seen 2026-11-28)
        mov     a,x
        mov     !RES+4,a
        mov     wdm,#00h
        mov     a,!RES+6
        inc     a
        mov     !RES+6,a
        pop     ax
        reti
jmp:    br      !wdhdl
