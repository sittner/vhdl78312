; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; must not assemble (make check-asl): code at a load address above FFFFH without PHASE
        cpu     78310
        org     10000h
        nop
        end
