; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; fw/periph/rxflags.asm: the receiver's flags and buffer for bytes the host sends while the routine runs (tests P4 ... P8).
;
; The routine sets SCM and BRG as the host asks, then polls SEIC.7 (SEF) and SRIC.7 (SRF) in a loop with a 16-bit
; turn counter and logs every turn in which a flag was found set: the turn, the two flags, and RXB if the option
; says the buffer is read (not reading it is the overrun test).  A found flag is cleared.  It ends after the asked
; number of log entries or after 32 768 turns without a flag (about 0.34 s), puts the monitor's serial set-up back
; (SCM = C9H, BRG = 30H, flags cleared, RXB read) and returns.
; The host sends the stimulus bytes behind the call request; they are ordinary MIDI bytes at 31 250 baud, 8N1.  What
; makes them wrong for the receiver is the receiver's own mode: with seven data bits the stimulus's bit 7 is the
; stop bit, with parity on the stimulus's stop bit is the parity bit, with another BRG value the sampling comb
; moves over the stimulus's bits.
;
; Parameters at C0F0:  +0 SCM (bit 7 as 0, bit 6 = 1: 49H = 8N1, 41H = 7N1, 69H / 79H = 8 bits odd / even parity,
;                         4DH = 8N2)   +1 BRG   +2 bit 0: read RXB when SRF is found   +3 log entries (1 ... 32)
; Result: D100 = number of entries, then per entry 4 bytes: turn low, turn high, flags (bit 7 SEF, bit 6 SRF), RXB
; (FFH when not read); behind the last entry: RXB as read at the end.
; No port, no mode register, no STBC / WDM; interrupts stay off.
        cpu     78310
        page    0
        include "reg78310.inc"

PAR     equ     0c0f0h
CNT     equ     0fe30h
FLG     equ     0fe31h
TRN     equ     0fe32h                  ; the turn counter (a word)
OPT     equ     0fe34h

        org     0c000h
        movw    hl,#0d101h
        mov     a,!PAR+3
        mov     CNT,a
        mov     !0d100h,a
        clr1    SCM.6                   ; receiver off before the mode changes [M: PDF 148]
        mov     a,!PAR+1
        mov     BRG,a
        mov     a,!PAR+0
        mov     SCM,a
        mov     a,RXB
        mov     SEIC,#47h
        mov     SRIC,#47h
        mov     a,!PAR+2
        mov     OPT,a
        movw    TRN,#0000h
lp:
        incw    TRN
        bt      SEIC.7,hit
        bt      SRIC.7,hit
        bf      TRN+1.7,lp              ; about 62 states a turn
        br      fin                     ; 32 768 turns without a flag: about 0.34 s
hit:
        ifdef   MARK
        mov     a,#15h                  ; bus-trace marker for the scope (MARK builds only: P10, P16, P17)
        mov     !0d1e0h,a
        endif
        mov     a,SEIC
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
        mov     a,#0ffh
        bf      FLG.6,nord
        bf      OPT.0,nord
        mov     a,RXB
nord:
        mov     [hl+],a
        bf      FLG.7,nose
        clr1    SEIC.7
nose:
        bf      FLG.6,nosr
        clr1    SRIC.7
nosr:
        dbnz    CNT,lp
fin:
        mov     a,!0d100h
        sub     a,CNT
        mov     !0d100h,a
        mov     a,RXB
        mov     [hl+],a
        clr1    SCM.6
        mov     BRG,#30h
        mov     SCM,#49h
        mov     a,RXB
        mov     SEIC,#47h
        mov     SRIC,#40h
        set1    SCM.7
        ret
