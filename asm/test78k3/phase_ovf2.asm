; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; must not assemble (make check-asl): the phased address runs over FFFFH
        cpu     78310
        org     10000h
        phase   0fffeh
        nop
        nop
        nop
        dephase
        end
