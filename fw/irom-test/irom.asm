; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; The test ROM: an internal mask ROM image of our own (8 KiB, 0000H - 1FFFH) for every bench, gate and emulator run of
; this repository that starts the chip from reset with /EA high (fw/irom-test/README.md). Written from the test board's
; document (docs/upd78312/test-board.md) and the manual's vector table (docs/upd78312/cpu.md 3.6, 3.10), not from any
; chip's ROM: it holds no user program, only the hand-over to the external memory.
;
;  - reset (vector 0000H): MM = 07H, the value the test board's external memory runs with (no wait states, the address
;    / data bus selected; after reset MM is 30H, the port mode, so no external fetch can come before this write), then
;    BR !2000H: the program in the external memory starts at 2000H;
;  - the interrupt vectors lead into the external memory, one 3-byte slot per source in the order of the vector
;    table: slot i at 2003H + 3i (i = 0 NMI ... 16 ADF, 17 BRK); the monitor (fw/remon/remon.asm) and the test
;    programs place a BR !handler in each slot;
;  - the vector words without a source (0014H - 0018H, 002AH - 003CH) and the CALLT table (0040H - 007EH, read with
;    CCW.TPF = 0) are FFFFH: no test calls CALLT with TPF = 0 (the monitor's tables for TPF = 1 are at 8000H);
;  - a RET at 0800H (RETAT): the target of the tests that call into the internal ROM, CALL !0800H or CALLF !0800H
;    (CALLF reaches 0800H - 0FFFH [M]);
;  - every other byte is FFH.
        cpu     78310
        page    0
        include "reg78310.inc"

SLOT    function n,2003h+3*(n)          ; the external slot of vector source n

        org     0000h
        dw      reset                   ; 0000H  reset
        dw      SLOT(0)                 ; 0002H  NMI
        dw      SLOT(1)                 ; 0004H  EXIF0 (INTE0)
        dw      SLOT(2)                 ; 0006H  EXIF1 (INTE1)
        dw      SLOT(3)                 ; 0008H  EXIF2 (INTE2)
        dw      SLOT(4)                 ; 000AH  the watchdog
        dw      SLOT(5)                 ; 000CH  TBF
        dw      SLOT(6)                 ; 000EH  TMF0
        dw      SLOT(7)                 ; 0010H  TMF1
        dw      SLOT(8)                 ; 0012H  TMF2
        dw      0ffffh,0ffffh,0ffffh    ; 0014H - 0018H  no source
        dw      SLOT(9)                 ; 001AH  CRF00
        dw      SLOT(10)                ; 001CH  CRF01
        dw      SLOT(11)                ; 001EH  CRF10
        dw      SLOT(12)                ; 0020H  CRF11
        dw      SLOT(13)                ; 0022H  SEF
        dw      SLOT(14)                ; 0024H  SRF
        dw      SLOT(15)                ; 0026H  STF
        dw      SLOT(16)                ; 0028H  ADF
        rept    10                      ; 002AH - 003CH  no source
        dw      0ffffh
        endm
        dw      SLOT(17)                ; 003EH  BRK
        rept    32                      ; 0040H - 007EH  the CALLT table (TPF = 0): no entry
        dw      0ffffh
        endm

        org     0080h
reset:  mov     mm,#07h                 ; the test board's memory map: the address / data bus, no wait states
        br      !2000h                  ; the external program

        org     0800h
RETAT:  ret                             ; the tests' call into the internal ROM (CALL / CALLF !0800H)
