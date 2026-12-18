; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; fw/periph/aslw12.asm: an assembler fault, fixed in the vendored ASL: MOV A,WDM and
; MOV A,STBC assemble to the sfr form (10 42, 10 44; Table 3-3: WDM and STBC are R/W); MOV WDM,#byte and MOV STBC,#byte
; stay the special instructions (09 42 / 09 44, complement, byte). Checked by aslw12.py (make check-periph).
        cpu     78310
        page    0
        include "reg78310.inc"
        org     0c000h
        mov     a,wdm
        mov     a,stbc
        mov     wdm,#80h
        mov     stbc,#00h
        ret
