; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; Encodings of the 78K/3 forms our ASL patches fix (make check-asl): the bytes are compared with forms.expect.
; Found by assembling a disassembled program back to its own bytes, each against NEC's encoding table
; (uPD7831xA data sheet p. 7-36 ff.):
;   - a register written by number keeps the general form: MOV R1,R0 = 24 10, MOV A,R0 = D0; XCH R1,R7 = 25 17, XCH A,R7 = DF
;     (A follows RSS at run time, R1 does not; a program may use both forms)
;   - XCH r,r1 = 25, r << 4 | r1 (p. 7-38); the operands are swapped only if the second one is R8-R15
;   - ALU saddr,saddr in bytes = 78 + op, source offset, destination offset (the unpatched assembler gave the word form
;     3D / 3E / 3F, and 30 for the operations without a word form)
;   - UF = PSWL.3 (reg78310.inc)
        cpu     78310
        page    0
        include "reg78310.inc"
        org     2000h
        mov     r1,r0
        mov     a,r0
        xch     r1,r7
        xch     a,r7
        xch     r5,r3
        xch     r6,r7
        xch     r0,r12
        add     0fe7ch,0fe7dh
        addc    0fe20h,0fe21h
        sub     0fef3h,0fefch
        subc    0fe20h,0fe21h
        and     0fe70h,0fe8ch
        xor     0fef0h,0fe5dh
        or      0fe6eh,0fef0h
        cmp     0fe2fh,0fe5eh
        addw    0fe7ch,0fe7eh
        clr1    UF
        movw    MD0,#0074h
        mov     EXIC1,#07h
