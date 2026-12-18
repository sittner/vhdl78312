; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; Loaded through the monitor (fw/remon): the A/D converter one start and a fixed delay per sample, and conversion by
; conversion (model/tools/adbench.py; the inputs: docs/upd78312/test-board.md).  Parameters at C0F0 (written by the host):
;   +0 ADM with CS = 0 (13H: AN1, FR = 1, select mode; 11H: the same with FR = 0)
;   +1 number of samples (1 ... 255)
;   +2 0: per sample: stop, ADIC = 47H, read ADCR, CS = 1, the fixed delay (delay1), read ADCR
;      else: one start, then every conversion: wait for ADF (ADIC.7), clear it, read ADCR; the number of polls with it
;            (0 = no ADF within 256 polls)
; Results from D100: mode 0 one byte per sample; else two (ADCR, polls).  The converter is stopped at the end.
        cpu     78310
        page    0
        include "reg78310.inc"

PAR     equ     0c0f0h
CNT     equ     0fe30h

        org     0c000h
        movw    hl,#0d100h
        mov     a,!PAR+1
        mov     CNT,a
        mov     a,!PAR+2
        cmp     a,#00h
        bnz     perconv
dseq:
        mov     a,!PAR+0
        mov     ADM,a                   ; select, conversion stopped
        mov     ADIC,#47h
        mov     a,ADCR
        set1    ADM.7
        call    !delay1
        mov     a,ADCR
        mov     [hl+],a
        dbnz    CNT,dseq
        br      stop
perconv:
        mov     a,!PAR+0
        mov     ADM,a
        mov     ADIC,#47h
        mov     a,ADCR
        set1    ADM.7
pc1:
        mov     b,#00h
pc2:
        inc     b
        bz      pc3                     ; 256 polls without ADF: give up, polls = 0
        bf      ADIC.7,pc2
pc3:
        clr1    ADIC.7
        mov     a,ADCR
        mov     [hl+],a
        mov     a,b
        mov     [hl+],a
        dbnz    CNT,pc1
stop:
        mov     a,!PAR+0
        mov     ADM,a
        ret
delay1:                                 ; a fixed delay: 46 turns of DBNZ C
        push    rp1
        mov     r2,#2eh
dl:
        dbnz    c,dl
        pop     rp1
        ret
