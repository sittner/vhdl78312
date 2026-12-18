; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; Instruction-test harness for the uPD78312 (fw/itest/README.md). Included by the batch files that fw/itest/itest.py
; generates; they define RECORDS, NTESTS, RESULTS, ADVANCE (1: one result block per test, 0: every test overwrites
; the same block) and provide the records, the pattern table and the snippets.
;
; TIMING = 1: the snippets read TM0 before and after their block into FE4C / FE4E (fw/itest/README.md, "Timing").
; One test = one record (34 bytes):
;   +0   registers of bank 7 (FE80-FE8F)        +16  PSW    +18 SP    +20 pattern for the saddr area
;   +22  pattern for the RAM area              +24  snippet address
;   +26  fixup 1: address, word                 +30  fixup 2: address, word   (address 0000H: none, the write goes to ROM)
; The harness runs in bank 6 (RSS = 0). It loads bank 7, the saddr area FE30-FE4F, the RAM area D100-D13F and the test
; SFRs CR00 / CR01 (FF08-FF0B, from the first 4 bytes of the RAM pattern), writes the fixups, sets SP and enters the
; snippet through RETI (PC and PSW at once). The snippet is the instruction under test, then MOV 0FE4FH,#55H (skipped
; by a taken branch: every branch target is the byte after it), then BR !done.
; Result block (120 bytes): bank 7 (16), PSW (2), SP after pushing the PSW (2), saddr area (32), RAM area (64), CR00 / CR01 (4).

SAREA   equ     0fe30h                  ; 32 bytes
RAREA   equ     0d100h                  ; 64 bytes
NLEFT   equ     0fe2ah                  ; harness variables (the monitor uses FE20-FE29)
RECP    equ     0fe2ch
SAVESP  equ     0fe2eh
HV      equ     0fe50h                  ; record bytes 16-33
RESP    equ     0fe62h
TSPV    equ     0fe64h

run:
        push    psw                     ; caller's PSW (register bank) on the caller's stack
        sel     rb6
        movw    ax,sp
        movw    SAVESP,ax
        movw    ax,#RECORDS
        movw    RECP,ax
        movw    ax,#RESULTS
        movw    RESP,ax
        mov     NLEFT,#NTESTS
        if      TIMING                  ; timer 0 free running at fCLK/6 from FFFFH (timing tests read it)
        movw    0ff8ah,#0ffffh          ; MD0
        mov     0ff80h,#80h             ; TMC0: TS0, fCLK/6, interval
        endif
next:
        movw    ax,RECP
        movw    hl,ax
        movw    de,#0fe80h
        mov     c,#16
        movbk   [de+],[hl+]
        movw    de,#HV
        mov     c,#18
        movbk   [de+],[hl+]
        movw    ax,hl
        movw    RECP,ax
        movw    ax,HV+4
        movw    hl,ax
        movw    de,#SAREA
        mov     c,#32
        movbk   [de+],[hl+]
        movw    ax,HV+6
        movw    hl,ax
        movw    de,#RAREA
        mov     c,#64
        movbk   [de+],[hl+]
        movw    hl,#RAREA
        movw    de,#0ff08h
        mov     c,#4
        movbk   [de+],[hl+]
        movw    ax,HV+10                ; fixups
        movw    hl,ax
        movw    ax,HV+12
        xch     a,x
        mov     [hl+],a
        xch     a,x
        mov     [hl],a
        movw    ax,HV+14
        movw    hl,ax
        movw    ax,HV+16
        xch     a,x
        mov     [hl+],a
        xch     a,x
        mov     [hl],a
        movw    ax,HV+2                 ; test SP; PSW and PC on it, RETI
        movw    sp,ax
        movw    ax,HV+0
        push    rp0
        movw    ax,HV+8
        push    rp0
        reti

done:
        push    psw
        sel     rb6
        movw    ax,sp
        movw    TSPV,ax
        movw    ax,RESP
        movw    de,ax
        movw    hl,#0fe80h
        mov     c,#16
        movbk   [de+],[hl+]
        movw    ax,sp
        movw    hl,ax
        mov     c,#2
        movbk   [de+],[hl+]
        movw    hl,#TSPV
        mov     c,#2
        movbk   [de+],[hl+]
        movw    hl,#SAREA
        mov     c,#32
        movbk   [de+],[hl+]
        movw    hl,#RAREA
        mov     c,#64
        movbk   [de+],[hl+]
        movw    hl,#0ff08h
        mov     c,#4
        movbk   [de+],[hl+]
        if      ADVANCE
        movw    ax,de
        movw    RESP,ax
        endif
        dec     NLEFT
        bz      fin
        br      !next
fin:
        movw    ax,SAVESP
        movw    sp,ax
        pop     psw
        ret
