; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; Expressions the project's generated code uses (make check-asl): the bytes are compared with expr.expect.
; x >> 0 must give x: the vendored assembler's operator.c shift_right_core masked with MASK(64), a shift by 64, and gave 0
; (patched there).
        cpu     78310
        page    0
        org     2000h
        db      (2670h >> 0) & 0FFh, (2670h >> 8) & 0FFh, 2670h >> 0 & 0FFh, (lbl >> 0) & 0FFh, (lbl >> 8) & 0FFh
        db      (-2 >> 0) & 0FFh, (8000h >> 15), (1 << 0), (0FFh >> 4)
lbl     equ     3412h
