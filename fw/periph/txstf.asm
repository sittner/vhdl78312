; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; fw/periph/txstf.asm: the transmitter's request flag STF against the write of TXB and against the frame (tests P9, P10).
;
; Manual (PDF 158 / 159, printed 4-79 / 4-80): setting the transmission enable state with TxB empty generates the
; request; "when transmission operation starts and send data in the transmit buffer is transferred to the shift
; register, the transmit buffer becomes empty and a transmission completion interrupt request occurs"; a byte
; written while a frame runs is "transferred consecutively after the preceding transmission operation terminates".
; Not in the manual: on which clock the transfer waits (none, the baud rate generator's input clock of 2 states,
; its output of 2 x BRG states, the bit clock), and where in the stop bit the next transfer is made.
;
; Parameters at C0F0:  +0 mode   +1 the byte to send (FEH: active sensing, the host's monitor tool skips it)
; TMRD (defined): one read of TM0L behind the marker (B6: pins the clock chain's phase in the record).
; BRGW (defined): a write of BRG (30H, the monitor's own value) behind it (B7: the transfer at a fixed state of the code).
; SRICW (defined): MOV SRIC,#40H in front of the BRG write (B9).
; MULB / MULP (defined): a MULU X in front of the TXB write / behind it (B7: a delay of 2 mod 4 states).
; DLYB / DLYP (defined): that many NOPs in front of the TXB write / between it and the polls (B7).
; PADP (1 ... 7, defined): a ROR between the write under test and the polls (B7: the polls move, the TXB write not).
; Assembly symbol PAD (0 ... 7): the count of a ROR in front of the write under test, 0 = none (3 PAD + 1 states:
; the TXB write at +59, +69, +75 for PAD 0, 3, 5 in the records; the sixth part's correction of "one state each").
;   mode 0   TXRDY = 0, STF cleared, TxB empty; SET1 SCM.7: polls until STF          -> D100
;   mode 1   idle and enabled, STF cleared; write TXB: polls until STF (the transfer)  -> D100
;            then the byte again at once (the frame runs): turns until STF           -> D101 / D102
;            and a third time: turns until STF                                        -> D103 / D104
; The monitor's transmitter must be idle at the call (it is: the call's reply comes after the return), and is
; left as the monitor has it: SCM = C9H, STF set, masked.
        cpu     78310
        page    0
        include "reg78310.inc"

        ifndef  PAD
PAD     equ     0
        endif

PAR     equ     0c0f0h
TRN     equ     0fe32h

        org     0c000h
        movw    hl,#0d100h
        mov     b,#00h
        mov     c,#02h
w0:
        dbnz    b,w0                    ; 512 turns: a frame the monitor may still be sending ends (a frame is 1920 states)
        dbnz    c,w0
        mov     a,!PAR+0
        cmp     a,#00h
        bnz     m1
        clr1    SCM.7
        mov     STIC,#40h
        mov     b,#00h
        if      PAD > 0
        ror     a,PAD
        endif
        set1    SCM.7                   ; the write under test
pl0:
        inc     b
        bz      pl0e
        bf      STIC.7,pl0
pl0e:
        mov     a,b
        mov     [hl+],a
        ret
m1:
        mov     STIC,#40h
        ifdef   MARK
        mov     a,#15h                  ; bus-trace marker for the scope (MARK builds only: P10, P16, P17)
        mov     !0d1e0h,a
        endif
        ifdef   TMRD
        mov     a,0ff88h                ; TM0L: the read ends on the timer unit's 6-state edge, so the record pins the
        endif                           ; clock chain's phase (fifth part, B6: STF's one-state jitter against the chain)
        ifdef   SRICW
        mov     SRIC,#40h               ; sixth part, B9: a write of another interrupt control register, fixed against
        endif                           ; the transfer: does it set the 2-state phase STF is taken on (shared scan)?
        ifdef   BRGW
        mov     BRG,#30h                ; sixth part, B7: the write reloads the transmission generator and clears the
        endif                           ; input clock's divider, so the transfer stands at a fixed state of the code
        ifdef   MULB
        mulu    x                       ; sixth part, B7: 14 states (the machine), A and X reloaded behind it
        endif
        ifdef   DLYB
        rept    DLYB
        nop                             ; sixth part, B7: moves the TXB write and the polls, not the transfer
        endm
        endif
        mov     a,!PAR+1
        mov     x,a
        mov     b,#00h
        if      PAD > 0
        ror     a,PAD
        endif
        mov     a,x
        mov     TXB,a                   ; the write under test
        ifdef   PADP
        ror     a,PADP                  ; sixth part, B7: moves the polls (not the TXB write) by PADP states
        endif
        ifdef   MULP
        mulu    x                       ; sixth part, B7: as MULB, behind the TXB write; X reloaded for the next byte
        mov     a,!PAR+1
        mov     x,a
        endif
        ifdef   DLYP
        rept    DLYP
        nop                             ; sixth part, B7: moves the polls, not the TXB write
        endm
        endif
pl1:
        inc     b
        bz      pl1e
        bf      STIC.7,pl1
pl1e:
        mov     STIC,#40h
        mov     a,x
        mov     TXB,a                   ; second byte, the first frame runs
        mov     a,b
        mov     [hl+],a
        call    !turns
        mov     a,x
        mov     TXB,a                   ; third byte
        call    !turns
        ret
turns:                                  ; turns of the loop until STF, to the log; STF cleared
        movw    TRN,#0000h
t1:
        incw    TRN
        bf      STIC.7,t1
        mov     STIC,#40h
        mov     a,TRN
        mov     [hl+],a
        mov     a,TRN+1
        mov     [hl+],a
        ret
