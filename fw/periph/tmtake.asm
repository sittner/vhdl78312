; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; fw/periph/tmtake.asm: is TMF0 taken on the interrupt controller's 2-state scan phase, as STF is? (sixth part, B12)
;
; Timer 0 in interval mode at fCLK/6, MD0 = 0028H (an underflow every 6 x 41 = 246 states), started behind the marker;
; TMF0 polled by eight BT TMIC0.7 in a row (20 states apart) and cleared by MOV TMIC0,#47H at each find (that write is
; also the scan's phase for the next underflow: its parity against the underflow changes from event to event, since
; the 246-state period beats against the loop; ODD: an odd delay behind the clear every other event, B12b). 40 events, then the timer stopped. Result at D100: none (00H).
        cpu     78310
        page    0
        include "reg78310.inc"

        org     0c000h
        mov     TMC0,#00h
        movw    MD0,#0028h
        mov     TMIC0,#47h
        mov     b,#40
        ifdef   MARK
        mov     a,#15h                  ; bus-trace marker for the scope
        mov     !0d1e0h,a
        endif
        mov     TMC0,#80h               ; TS0 = 1: interval mode, fCLK/6
lp:
        bt      TMIC0.7,hit
        bt      TMIC0.7,hit
        bt      TMIC0.7,hit
        bt      TMIC0.7,hit
        bt      TMIC0.7,hit
        bt      TMIC0.7,hit
        bt      TMIC0.7,hit
        bt      TMIC0.7,hit
        br      lp
hit:
        mov     TMIC0,#47h              ; TMF0 cleared (masked, level 7): the scan's phase for the next event
        ifdef   ODD
        mov     a,b                     ; B12b: every other event 7 more states (ROR A,2) behind the clear, so the
        and     a,#01h                  ; clear's parity against the polls that follow changes from event to event
        bz      sk
        ror     a,2
sk:
        endif
        dbnz    b,lp
        mov     TMC0,#00h
        mov     TMIC0,#47h
        mov     a,#00h
        mov     !0d100h,a
        ret
