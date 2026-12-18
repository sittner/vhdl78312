; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; fw/periph/portrmw.asm: port latches and mode registers (tests F3 - F5 of the peripheral bench
; rounds; bench file P21).  Under the monitor PM1 = 60H (P1.5 / P1.6 inputs with 15 k pull-ups only,
; the other P1 bits outputs into a connector, a decoder's inputs or nothing: docs/upd78312/test-board.md), PM2 = CFH, PMC2 = FFH, PM3 = 40H, PMC3 = 0FH.
;
; Parameter +0: the bit operation on P1 between the two reads: 0 none, 1 SET1 P1.0 (an output bit), 2 CLR1 P1.5
;               (an input bit), 3 SET1 P1.5.   +1: the value written to the P1 latch first.
; Result at D100:
;   +0 PM3  +1 PMC3  +2 PM2  +3 PMC2  +4 PM1   (the fixed-1 nibbles: as written by the monitor, read back)
;   +5 P1 after the latch write   +6 P1 after the bit operation   +7 P1 with PM1 = 00H for one read (every latch)
;   +8 PM2 after a write of C0H (the high nibble as the monitor's)   +9 P2 after a P2 latch write of 00H
;   +10 P2 after a P2 latch write of 20H
; Leaves PM1 = 60H, PM2 = CFH, the P1 latch as the parameter +1, the P2 latch 20H.
        cpu     78310
        page    0
        include "reg78310.inc"

PAR     equ     0c0f0h

        org     0c000h
        ifdef   MARK
        mov     a,#15h                  ; bus-trace marker for the scope (MARK builds only; added in the third part:
        mov     !0d1e0h,a               ; the second round's P21 captures never triggered and kept nothing)
        endif
        movw    hl,#0d100h
        mov     a,pm3
        mov     [hl+],a
        mov     a,pmc3
        mov     [hl+],a
        mov     a,pm2
        mov     [hl+],a
        mov     a,pmc2
        mov     [hl+],a
        mov     a,pm1
        mov     [hl+],a
        mov     a,!PAR+1
        mov     p1,a
        mov     a,p1
        mov     [hl+],a
        mov     a,!PAR+0
        cmp     a,#01h
        bnz     o2
        set1    p1.0
        br      od
o2:
        cmp     a,#02h
        bnz     o3
        clr1    p1.5
        br      od
o3:
        cmp     a,#03h
        bnz     od
        set1    p1.5
od:
        mov     a,p1
        mov     [hl+],a
        mov     pm1,#00h                ; every P1 bit an output for one read: P1.5 / P1.6 drive into their 15 k pull-ups only
        mov     a,p1
        mov     pm1,#60h
        mov     [hl+],a
        mov     pm2,#0c0h               ; high nibble as the monitor's (PM2.7 = 1: /CTS stays an input)
        mov     a,pm2
        mov     pm2,#0cfh
        mov     [hl+],a
        mov     p2,#00h                 ; PMC2 = FFH: the write reaches the latches only
        mov     a,p2
        mov     [hl+],a
        mov     p2,#20h
        mov     a,p2
        mov     [hl+],a
        ret
