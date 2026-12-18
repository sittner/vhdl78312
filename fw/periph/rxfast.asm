; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; fw/periph/rxfast.asm: SRF against the stop sample to one state (L_RX), and whether SRIC takes SRF on the scan's 2-state
; phase as STIC takes STF (sixth part, 14.7; RxD on CH2 at pin 22, the host's MIDI byte as the stimulus).
;
; The loop: one write of STIC (40H: the last interrupt control register write before SRF's take, so the scan's phase
; is in the record), then eight polls of SRIC.7 about 12 states apart; a 16-bit turn count ends it after about 0.6 s
; without a byte. At the hit: the marker (the scope's trigger: the frame lies in front of it), RXB read and stored,
; FEH sent (its start bit on TxD gives the input clock's phase: the receiver samples on the same edges).
; Parameters: none used. Result at D100: RXB (00H: no byte). Leaves SCM = C9H, BRG = 30H; SRF, SEF cleared.
        cpu     78310
        page    0
        include "reg78310.inc"

        org     0c000h
        mov     a,RXB
        mov     SEIC,#40h
        mov     SRIC,#40h
        mov     b,#00h
        mov     c,#00h
lp:
        mov     STIC,#40h               ; the scan's phase, every turn
        bt      SRIC.7,hit
        bt      SRIC.7,hit
        bt      SRIC.7,hit
        bt      SRIC.7,hit
        bt      SRIC.7,hit
        bt      SRIC.7,hit
        bt      SRIC.7,hit
        bt      SRIC.7,hit
        dbnz    b,lp
        dbnz    c,lp
        mov     a,#00h
        mov     !0d100h,a
        ret
hit:
        ifdef   MARK
        mov     a,#15h                  ; bus-trace marker for the scope
        mov     !0d1e0h,a
        endif
        mov     a,RXB
        mov     !0d100h,a
        mov     SRIC,#40h
        mov     SEIC,#40h
        mov     a,#0feh
        mov     TXB,a                   ; FEH: the host's monitor tool skips it (active sensing)
        ret
