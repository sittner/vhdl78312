; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; Clock phase at reset: an EPROM image that the internal ROM's fixed reset path enters at 2000H (the test board,
; docs/upd78312/test-board.md), into counter-unit and timer-unit accesses, so a capture triggered on the release
; of /RESET shows whether the 3- / 6-state clock chain and the fCLK/128 divider start in a fixed phase.
;   make build/remon/rstphase.bin ; python3 model/tools/cpubus.py reset build/remon/rstphase.bin 12 -o DIR
; fCLK is fXX/8 = 1.5 MHz after reset (STBC = 20H): 1 state = 667 ns. The values read are stored to D100.. so they are on
; the bus. Every access is an internal cycle (ALE only); the fetches around it show when it ends.

        cpu     78310
        page    0
        include "reg78310.inc"

        org     2000h
        br      !start

        org     2100h
start:
        di
        mov     rfm,#00h                ; no refresh pulses (after reset they stretch a bus cycle every 15 states or so)
        movw    sp,#0dfffh
        nop
        nop
        nop
        mov     a,CR00L                 ; counter unit: ends on the 3-state clock
        mov     !0d100h,a
        mov     a,CR00L                 ; a second one, now locked to that clock
        movw    MD0L,#0ffffh            ; timer unit: ends on the 6-state clock
        mov     TMC0,#80h               ; TM0 counts fCLK/6 from here
        movw    ax,0ff88h               ; TM0
        mov     !0d101h,a
        xch     a,x
        mov     !0d102h,a
        mov     TMC0,#0c0h              ; TM0 counts fCLK/128
        movw    ax,0ff88h
        mov     !0d103h,a
        xch     a,x
        mov     !0d104h,a
        movw    hl,#0d110h              ; 48 more reads of the low byte, one every 42 or 48 states: the states at which
        mov     c,#48                   ; the value steps give the phase of the fCLK/128 divider to a few states
rdl:    movw    ax,0ff88h
        xch     a,x
        mov     [hl+],a
        dbnz    c,$rdl
        mov     a,#15h
        mov     !0d1e0h,a               ; the marker of the other captures: the end of the part of interest
loop:   br      $loop

        end
