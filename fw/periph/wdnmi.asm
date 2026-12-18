; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; fw/periph/wdnmi.asm: WDM.PRC, the priority between the watchdog's and the NMI pin's nonmaskable requests (group 3 of
; the third part; bench file "Group 3").  Needs the GPIO17 stimulus on NMI (pin 17): the CPU session's NMI pinning.
; Vectors through the monitor's RAM table: NMI 0002H -> CF00H, watchdog 000AH -> CF0CH (RETI after reset).
; The routine: TM0 free at fCLK/128 for stamps; MOV WDM,#WDMV (RUN, TBC6: overflow after 5.46 ms).  The watchdog
; handler's first entry writes WDM again at once (a clear inside the first 16 counts: a second watchdog request at
; once, P20) and then stays in the handler for about 2.5 s, during which the host gives one NMI pulse (about 1.2 s after
; the call).  At its RETI two nonmaskable requests are pending, the watchdog's and the NMI pin's: the order of the next
; two entries is PRC's priority.  The second watchdog entry stops the watchdog (WDM = 00H).
; Assembly symbol WDMV: 80H (PRC = 0: NMI > WDT) or 90H (PRC = 1: WDT > NMI) [M: PDF 176, 177].
; Result at D100: +0 the number of log entries (<= 8), then 3 bytes each: id (1 watchdog entry, 2 watchdog exit,
; 3 NMI entry, 4 NMI exit), TM0 high, TM0 low (fCLK/128 counts, down).  Leaves WDM = 00H, TMC0 = 00H, both slots RETI.
        cpu     78310
        page    0
        include "reg78310.inc"

        ifndef  WDMV
WDMV    equ     80h
        endif
RES     equ     0d100h
NSLOT   equ     0cf00h
WSLOT   equ     0cf0ch
WCNT    equ     0fe40h

        org     0c000h
        mov     a,#0
        mov     !RES,a
        mov     WCNT,a
        movw    hl,#nmij
        movw    de,#NSLOT
        mov     c,#3
c1:     mov     a,[hl+]
        mov     [de+],a
        dbnz    c,c1
        movw    hl,#wdj
        movw    de,#WSLOT
        mov     c,#3
c2:     mov     a,[hl+]
        mov     [de+],a
        dbnz    c,c2
        mov     TMC0,#00h
        movw    MD0,#0ffffh
        mov     TMC0,#0c0h              ; TS0, fCLK/128
        ifdef   MARK
        mov     a,#15h
        mov     !0d1e0h,a
        endif
        mov     wdm,#WDMV
        movw    de,#0000h               ; wait about 4 s for both handlers (the log's 5th entry)
        mov     b,#24
w1:     mov     a,!RES
        cmp     a,#5
        bnc     done
        decw    de
        movw    ax,de
        or      a,x
        bnz     w1
        dbnz    b,w1
done:   mov     wdm,#00h
        mov     TMC0,#00h
        mov     a,#57h                  ; RETI back into both slots
        mov     !NSLOT,a
        mov     !WSLOT,a
        ret

log:    push    hl                      ; A = id: one entry at RES + 1 + 3 n (n < 8)
        push    bc
        mov     c,a
        mov     a,!RES
        cmp     a,#8
        bnc     lg9
        mov     b,a
        movw    hl,#RES+1
        cmp     a,#0
        bz      lgw
lgl:    incw    hl
        incw    hl
        incw    hl
        dbnz    b,lgl
lgw:    mov     a,c
        mov     [hl+],a
        movw    ax,TM0
        mov     [hl+],a                 ; TM0 high (A), then low (X)
        mov     a,x
        mov     [hl],a
        mov     a,!RES
        inc     a
        mov     !RES,a
lg9:    pop     bc
        pop     hl
        ret

wdh:    push    ax
        push    de
        push    bc
        mov     a,#1
        call    !log
        mov     a,WCNT
        inc     a
        mov     WCNT,a
        cmp     a,#1
        bnz     wd2
        mov     wdm,#WDMV               ; a clear inside the first 16 counts: the second watchdog request [P20]
        movw    de,#0000h               ; about 2.5 s in the handler (6 x 65 536 turns of 37.7 states, the loop's
        mov     b,#6                    ; time read in P26's record): the NMI pulse comes in here
wl:     decw    de
        movw    ax,de
        or      a,x
        bnz     wl
        dbnz    b,wl
        mov     a,#2
        call    !log
        br      wd9
wd2:    mov     wdm,#00h
wd9:    pop     bc
        pop     de
        pop     ax
        reti

nmih:   push    ax
        mov     a,#3
        call    !log
        mov     a,#4
        call    !log
        pop     ax
        reti

nmij:   br      !nmih
wdj:    br      !wdh
