; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; fw/periph/txclk.asm: the baud rate generator's input clock with SCC = 01H (sixth part, bench item B8).
;
; Manual (Figure 4-50, PDF 155): SCC selects fCLK (n = 0) or the time base counter's tap TBC(n-1)
; (n = 1 ... 7); a divider by two follows: the input clock is fCLK / 2^(n+1). With n = 1 that is TBC0 / 2, one bit = 8 x
; BRG states. The fifth part found (A30 b, 13.2) that a write of BRG reloads the transmission generator and clears the
; input clock's divider at n = 0; serial.py's code keeps the divider running at n >= 1 while its head says it is cleared:
; this program decides it from the spread of TxD's start bit against the BRG write over calls that start at random
; against the time base counter.
;
; Parameters at C0F0:  +0 unused   +1 the byte to send (FEH: active sensing, the host's monitor tool skips it)
; Result at D100: the poll loop's turns until STF.
; BRG0 (defined): a BRG write at n = 0 in front of the marker (B8b).
; TMRD (defined): one read of TM0L behind the marker (pins the clock chain's phase in the record, as txstf).
; Leaves the monitor's serial set-up: SCC = 00H and BRG = 30H written again after the frame (ten bits of 384 states)
; has left the pin; STF set, masked. The host sends nothing while the routine runs.
        cpu     78310
        page    0
        include "reg78310.inc"

PAR     equ     0c0f0h

        org     0c000h
        movw    hl,#0d100h
        mov     b,#00h
        mov     c,#02h
w0:
        dbnz    b,w0                    ; 512 turns: a frame the monitor may still be sending ends (a frame is 1920 states)
        dbnz    c,w0
        mov     STIC,#40h
        ifdef   BRG0
        mov     BRG,#30h                ; B8b: at n = 0, at a random phase (in front of the TM0L read): clears the divider
        endif                           ; there, so its bit against TBC0 is random per call when SCC goes to 01H
        ifdef   MARK
        mov     a,#15h                  ; bus-trace marker for the scope
        mov     !0d1e0h,a
        endif
        ifdef   TMRD
        mov     a,0ff88h                ; TM0L (the chain's phase)
        endif
        mov     SCC,#01h                ; the input clock: TBC0 through the divider by two
        mov     BRG,#30h                ; the write under test: reloads the generator; does it clear the divider at n = 1?
        mov     a,!PAR+1
        mov     TXB,a
        mov     b,#00h
pl:
        inc     b
        bz      ple
        bf      STIC.7,pl
ple:
        mov     STIC,#40h
        mov     a,b
        mov     [hl+],a
        mov     b,#00h
        mov     c,#04h
w1:
        dbnz    b,w1                    ; 1024 turns (about 10 000 states): the frame (3840 states) has left the pin
        dbnz    c,w1
        mov     SCC,#00h                ; the monitor's set-up again
        mov     BRG,#30h
        ret
