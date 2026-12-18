; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; fw/periph/adrewrite.asm: a write of ADM in the middle of a conversion (test P2).
;
; Manual (PDF 169, printed 4-90): "If the ADM register is rewritten during conversion operation, the conversion
; operation is stopped, then initialized. In this case, the ADF flag is not set and the ADCR register is not
; updated."  PDF 167: with CS reset "every conversion operation is stopped although conversion operation is being
; performed. At this time, the ADCR register is not updated and the ADF flag is not set."
; The test: one conversion of input A runs to its end (ADCR = A's value), then input B is started and ADM is
; written again D turns of the wait loop later, with a value the host chooses (CS = 1: a restart; CS = 0: a stop).
; Logged: ADIC and ADCR right behind the second write, then the number of polls until ADF (0 = none) and ADCR.
; D swept across the end of the conversion shows the instant up to which a write still prevents ADF and the
; result, and whether the two go together.
;
; Parameters at C0F0:  +0 ADM for input A, CS = 0   +1 ADM for input B, CS = 0
;                      +2 the value of the second write   +3 D (1 ... 255 turns of DBNZ, about 12 states each)
; Result at D100: ADCR after A; ADIC, ADCR behind the second write; polls, ADCR behind the wait for ADF.
; Leaves the converter stopped, ADIC = 47H.
        cpu     78310
        page    0
        include "reg78310.inc"

PAR     equ     0c0f0h

        org     0c000h
        movw    hl,#0d100h
        mov     a,!PAR+0
        mov     ADM,a
        mov     ADIC,#47h
        set1    ADM.7                   ; input A
wa:
        bf      ADIC.7,wa               ; its first conversion
        mov     a,ADCR
        mov     [hl+],a
        mov     a,!PAR+1
        mov     ADM,a                   ; stop, input B
        mov     ADIC,#47h
        mov     a,!PAR+3
        mov     c,a
        mov     a,!PAR+2
        set1    ADM.7                   ; input B starts
dl:
        dbnz    c,dl
        mov     ADM,a                   ; the write under test
        mov     a,ADIC
        mov     [hl+],a
        mov     a,ADCR
        mov     [hl+],a
        mov     b,#00h
pw:
        inc     b
        bz      pe
        bf      ADIC.7,pw
pe:
        mov     a,b
        mov     [hl+],a
        mov     a,ADCR
        mov     [hl+],a
        mov     a,!PAR+1
        mov     ADM,a                   ; stop
        mov     ADIC,#47h
        ret
