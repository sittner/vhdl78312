; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; fw/periph/sfrseq.asm: a list of SFR writes, then N samples of one SFR at a fixed period, then a second list of
; writes (tests P18, P19, P22 - P24 of the peripheral bench rounds; periph.py composes the lists and
; refuses any address outside the test's own list: no P0, no PM0, no PM2.7 / RSCK, no WDM / STBC, no PMC3.6).
;
; Parameters (written by the host from C0F0 on; they may run past C0FF):
;   +0  n1: writes before the samples      +1  low byte of the sampled SFR (FFxx)
;   +2  number of samples (1 ... 240)      +3  n2: writes after the samples
;   +4  n1 pairs (address low byte, value), then n2 pairs
; Result at D100: the samples, one byte each.  A sample is `MOV A,[DE]` / `MOV [HL+],A` / `DBNZ C`: one period for
; every sample (its state count is read from a bus capture with MARK, or from the machine; the emulator's is not used).
; The writes go through `MOV [HL],A` with H = FFH: an ordinary memory write to the SFR area.
        cpu     78310
        page    0
        include "reg78310.inc"

PAR     equ     0c0f0h
SAVE    equ     0fe30h                  ; the second list's address during the samples

        org     0c000h
        movw    de,#PAR+4
        mov     a,!PAR+0
        mov     c,a
        call    !wlist
        movw    ax,de                   ; the second list
        movw    SAVE,ax
        movw    de,#0ff00h
        mov     a,!PAR+1
        mov     e,a
        mov     a,!PAR+2
        mov     c,a
        movw    hl,#0d100h
        ifdef   MARK
        mov     a,#15h                  ; bus-trace marker for the scope (MARK builds only)
        mov     !0d1e0h,a
        endif
smp:
        mov     a,[de]
        mov     [hl+],a
        dbnz    c,smp
        movw    ax,SAVE
        movw    de,ax
        mov     a,!PAR+3
        mov     c,a
        call    !wlist
        ret
wlist:                                  ; DE -> pairs, C = count (0: none); DE is left behind the list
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
