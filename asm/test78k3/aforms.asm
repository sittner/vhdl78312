; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; The uPD78312's own 16-bit moves (make check-asl): must assemble; the bytes are compared with aforms.expect and the
; build with MAME's disassembler (aslcheck.py, which also rejects any uPD78312A-only form). Their counterparts,
; MOVW rp1,!addr16 (09 80+Q) and MOVW !addr16,rp1 (09 90+Q), are uPD78312A / 78310A additions ("16-bit data transfer
; instructions between memory and register pair ... uPD78312A Yes, uPD78312 No", NEC IEU-1265D Table 1-2, p. 1-21 =
; PDF 40): the assembler refuses them (aform_fail.txt). Codes: the instruction list p. 10-9 / 10-10 = PDF 256 / 257,
; the op codes p. 10-44 = PDF 291 (uPD7831xA data sheet p. 7-39).
        cpu     78310
        page    0
        include "reg78310.inc"
        org     2000h
        movw    ax,0fe80h               ; 1C 80        MOVW AX,saddrp
        movw    0fe80h,ax               ; 1A 80        MOVW saddrp,AX
        movw    0fe80h,0fe82h           ; 3C 82 80     MOVW saddrp,saddrp (source offset first)
        movw    ax,TM0                  ; 11 88        MOVW AX,sfrp (CR00 = FF08H would be a saddrp)
        movw    TM0,ax                  ; 13 88        MOVW sfrp,AX
        movw    hl,#1234h               ; 67 34 12     MOVW rp1,#word
        movw    0fe80h,#1234h           ; 0C 80 34 12  MOVW saddrp,#word
        xchw    ax,0fe80h               ; 1B 80        XCHW AX,saddrp
        mov     a,!1234h                ; 09 F0 34 12  MOV A,!addr16 (the byte form is on both chips)
        mov     !1234h,a                ; 09 F1 34 12  MOV !addr16,A
        mov     a,0fe80h                ; HL from a saddrp by byte moves
        mov     l,a
        mov     a,0fe81h
        mov     h,a
        movw    ax,0fe80h               ; or through AX
        movw    hl,ax
