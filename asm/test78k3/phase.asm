; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; More ROM than the CPU addresses, in one assembly (make check-asl): the bytes are compared with phase.expect.
; For a program that spans an external EPROM with a banked window and the mask ROM in one source: the EPROM fills the
; load addresses 0000-FFFF (its own low 8 KiB, the fixed area, a bank at 8000, another at C000 with PHASE 8000H), the
; mask ROM is a second image for the CPU addresses 0000-1FFF and is placed at 10000H with PHASE 0000H. code78k3.c allows load addresses up to FFFFFH
; when the address the CPU sees (load address + phase) stays within 64 KiB; labels of all images are ordinary labels.
; phase_ovf1.asm / phase_ovf2.asm must NOT assemble: code above FFFFH without PHASE, and a phased address above FFFFH.
        cpu     78310
        page    0
        org     0000h
e_0000: dw      e_0004,l_0002
e_0004: br      !l_0002
        org     0c000h
        phase   8000h
b_8000: call    !l_0002
        dephase
        org     10000h
        phase   0000h
l_0000: dw      b_8000
l_0002: br      !e_0004
        dephase
        end
