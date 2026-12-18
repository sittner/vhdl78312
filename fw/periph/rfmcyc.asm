; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; fw/periph/rfmcyc.asm: does the refresh function take bus time? (test P13)
;
; RFM = 10H is the reset value: "Power down self-refresh operation (RFSH pin set low)" in Figure 8-8 [M: PDF 238],
; "refresh pulse generation mode" in chapter 7 [M: PDF 222]; the reset captures show bus cycles stretched by three
; states about every 16 states until RFM is written.  The routine times a fixed loop of external fetches with timer 0
; (fCLK/6 from FFFFH), once with RFM = 00H and once with the value under test, and puts RFM back to 00H.
; If refresh cycles are inserted the second time is longer (3 states in 16 would be about 19 %).
; The host passes 10H only, unless the user has said that the RFSH pin of the board may move (values with bit 7).
;
; Parameter at C0F0: +0 the RFM value under test.
; Result at D100: TM0 behind the loop with RFM = 00H (2 bytes, high first), then with the value (2 bytes).
; Elapsed timer clocks = FFFFH - value.  Leaves RFM = 00H, TMC0 = 00H.  No port, no mode register, no STBC / WDM.
        cpu     78310
        page    0
        include "reg78310.inc"

PAR     equ     0c0f0h

        org     0c000h
        movw    hl,#0d100h
        mov     a,#00h
        call    !timed
        ifdef   MARK
        mov     a,#15h                  ; bus-trace marker for the scope (MARK builds only: P10, P16, P17)
        mov     !0d1e0h,a
        endif
        mov     a,!PAR+0
        call    !timed
        ret
timed:
        mov     TMC0,#00h
        movw    MD0,#0ffffh
        mov     RFM,a
        mov     TMC0,#80h
        mov     b,#00h
        mov     c,#08h
lp:
        nop
        nop
        nop
        nop
        dbnz    b,lp
        dbnz    c,lp                    ; 2048 turns of six fetched bytes
        movw    ax,TM0
        mov     RFM,#00h
        mov     TMC0,#00h
        mov     [hl+],a
        mov     a,x
        mov     [hl+],a
        ret
