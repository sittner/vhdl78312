; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; The joined chip's timer-side program (hdl/upd78312/README.md 2.12, tools/mcu_run.py timers): the timer unit, the
; count unit, the time base's TBF, the watchdog, the external interrupts and NMI's edge selection, set up through their
; SFRs by the real core, each request taken through its vector and the internal ROM's
; jump into the external code (the slots below), each result sent at 31 250 baud 8N1 (BRG = 30H, the STF poll of fw/remon). tb_mcu's pin
; script (prog_timers_pins.txt, written by mcu_run.py) moves P20 (NMI), P21 (INTE0) and P23 (INTE2) at fixed states;
; the program waits for each event. The expectations are in tools/mcu_run.py, each with its page.
        cpu     78310
        page    0
        include "reg78310.inc"

INTMR   equ     0ff48h
TBMR    equ     0ff46h
TMC0R   equ     0ff80h
TMC1R   equ     0ff82h
TM0R    equ     0ff88h
MD0R    equ     0ff8ah
TM1R    equ     0ff8ch
MD1R    equ     0ff8eh
UDC0R   equ     0ff1ch
CR00R   equ     0ff08h
UDCC0R  equ     0ff72h
C_TM2   equ     0fe40h                  ; the handlers' counts (internal RAM, saddr)
C_EX0   equ     0fe41h
C_NMI   equ     0fe42h
C_TM0   equ     0fe43h
C_CR0   equ     0fe44h
C_WDT   equ     0fe45h
C_TBF   equ     0fe46h

        org     2000h
        br      !start
        org     2003h                   ; NMI (0002H)
        br      !nmi_isr
        org     2006h                   ; EXIF0 (0004H)
        br      !ex0_isr
        org     200fh                   ; the watchdog (000AH)
        br      !wdt_isr
        org     2012h                   ; TBF (000CH)
        br      !tbf_isr
        org     2015h                   ; TMF0 (000EH)
        br      !tm0_isr
        org     201bh                   ; TMF2 (0012H)
        br      !tm2_isr
        org     201eh                   ; CRF00 (001AH)
        br      !cr0_isr

        org     2100h
start:
        di
        movw    sp,#0dfffh
        mov     mm,#07h
        mov     rfm,#00h
        mov     stbc,#00h               ; fCLK = fXX / 2
        mov     seic,#47h
        mov     sric,#47h
        mov     stic,#47h
        mov     tmic0,#47h              ; every source masked, level 7
        mov     tmic1,#47h
        mov     tmic2,#47h
        mov     exic0,#47h
        mov     exic2,#47h
        mov     cric00,#47h
        mov     adic,#47h
        mov     tbic,#47h
        movw    0fe40h,#0               ; the counts
        movw    0fe42h,#0
        movw    0fe44h,#0
        mov     0fe46h,#0
        mov     pmc2,#0f0h              ; TxD, RxD, /SCK, /CTS
        mov     pm2,#0cfh
        mov     pmc3,#80h               ; P37 = TO1
        mov     pm3,#00h
        mov     scm,#49h
        mov     scc,#00h
        mov     brg,#30h
        set1    scm.7
        mov     INTMR,#41h              ; ESNMI = 1 (rising), ES0 = 0 (falling), ES2 = 1 (rising) [M p.179]
        ei
        ; 1. timer 1, interval, fCLK / 6, MD1 = 99: TMF2 through its vector, five times; TO1 toggled by each
        movw    TM1R,#0ffffh
        movw    MD1R,#99
        mov     tmic0,#43h              ; the timer group at level 3 (TMIC0's PR bits)
        mov     tmic2,#03h              ; TMF2 unmasked
        mov     TMC1R,#8ch              ; TS1, ENTO1, ALV = 1 [M p.132]
t1:     cmp     C_TM2,#5
        bne     t1
        mov     TMC1R,#0ch              ; stopped (TS1 = 0), ENTO1 kept: ENTO1 = 0 would clear TO1 [M p.134]
        mov     tmic2,#47h
        mov     a,C_TM2
        call    !tx                     ; (b0)
        mov     a,tmic1                 ; TMF1 set with TMF2 (masked)
        and     a,#80h
        call    !tx                     ; (b1)
        mov     a,p3                    ; P37 in control mode, PM = 0: TO1 (the internal signal) [M p.92]
        and     a,#80h
        call    !tx                     ; (b2)
        ; 2. INTE0's falling edge (the pin script: P21 low at 20000, high at 21000): EXIF0 through its vector
        mov     exic0,#02h              ; unmasked, level 2
t2:     cmp     C_EX0,#0
        bz      t2
        mov     c,#4                    ; a wait across P21's rise (no request: ES0 = 0)
t2a:    mov     b,#0
t2b:    dbnz    b,t2b
        dbnz    c,t2a
        mov     a,C_EX0
        call    !tx                     ; (b3)
        ; 3. NMI on its rising edge (ESNMI = 1; P20 low at 50000: no request, high at 56000: the request)
t3:     cmp     C_NMI,#0
        bz      t3
        mov     a,C_NMI
        call    !tx                     ; (b4)
        ; 4. TRG: INTE2's rising edge (P23 low at 65000, high at 66000) starts timer 0, MD0 = 99, TMF0's vector (the
        ; handler stops the timer: one request)
        movw    TM0R,#0ffffh
        movw    MD0R,#99
        mov     tmic0,#03h              ; TMF0 unmasked, level 3
        mov     TMC0R,#02h              ; TRG = 1, TS0 = 0 [M p.131]
t4:     cmp     C_TM0,#0
        bz      t4
        mov     TMC0R,#00h
        mov     tmic0,#47h
        mov     a,C_TM0
        call    !tx                     ; (b5)
        mov     a,exic2                 ; EXIF2 set by the same edge (masked)
        and     a,#80h
        call    !tx                     ; (b6)
        ; 5. the count unit: UDC0 up from 0 on fCLK / 3, CR00 = 50: CRF00 through its vector
        movw    UDC0R,#0
        movw    CR00R,#50
        mov     cric00,#04h             ; CRF00 unmasked, level 4
        mov     UDCC0R,#80h             ; CS0, up, internal, normal [M p.100]
t5:     cmp     C_CR0,#0
        bz      t5
        mov     UDCC0R,#00h
        mov     a,C_CR0
        call    !tx                     ; (b7)
        ; 6. the watchdog: RUN, then RUN again within 16 counts: a request at once [M p.177], vector 000AH
        mov     wdm,#80h
        mov     wdm,#80h
t6:     cmp     C_WDT,#0
        bz      t6
        mov     a,C_WDT
        call    !tx                     ; (b8)
        ; 7. TBF on TBC9 (every 1024 states), three times
        mov     TBMR,#00h
        mov     adic,#45h               ; the A/D - TB group at level 5 (ADIC's PR bits), ADF masked
        mov     tbic,#05h               ; TBF unmasked
t7:     cmp     C_TBF,#3
        bc      t7
        mov     tbic,#47h
        mov     a,C_TBF
        call    !tx                     ; (b9)
        mov     a,#5ah
        call    !tx                     ; (b10) the end
main:   br      main

nmi_isr:
        inc     C_NMI
        reti
ex0_isr:
        inc     C_EX0
        reti
wdt_isr:
        mov     wdm,#00h                ; stopped (no overflow behind)
        inc     C_WDT
        reti
tbf_isr:
        inc     C_TBF
        reti
tm0_isr:
        mov     TMC0R,#00h
        inc     C_TM0
        reti
tm2_isr:
        inc     C_TM2
        reti
cr0_isr:
        inc     C_CR0
        reti

; send A (STF polled, as fw/remon)
tx:     bf      stic.7,tx
        clr1    stic.7
        mov     txb,a
        ret
