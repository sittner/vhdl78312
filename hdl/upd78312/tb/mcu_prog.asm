; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; The joined chip's own program (hdl/upd78312/README.md 2.12, `make check-hdl-cpu-periph`): the serial interface and the
; ports set up and read back through their SFRs by the real core; the expectations are in tools/mcu_run.py, each with
; its page. Runs behind the internal ROM's reset path into 2000H (docs/upd78312/test-board.md) with the external image of tb_mcu
; (ROM 0000H - BFFFH, RAM C000H - DFFFH); 31 250 baud 8N1 at 6 MHz as on the test board (BRG = 30H).
;   1. sends the read-back block (READBK bytes), every byte with the STF poll of fw/remon;
;   2. echoes every received byte + 1 from the SRF interrupt (vector 0024H -> 202DH through the internal ROM's entries),
;      then SEIC's flag (80H: a reception error, here an overrun, if RxB's read had not reached the unit).
        cpu     78310
        page    0
        include "reg78310.inc"

        org     2000h
        br      !start
        org     202ah                   ; SEF (0022H): not unmasked
        reti
        org     202dh                   ; SRF (0024H)
        br      !srf_isr
        org     2030h                   ; STF (0026H): not unmasked
        reti

        org     2100h
start:
        di
        movw    sp,#0dfffh
        mov     mm,#07h
        mov     rfm,#00h
        mov     stbc,#00h               ; fCLK = fXX / 2
        mov     seic,#47h               ; serial group level 7, every source masked
        mov     sric,#47h
        mov     stic,#47h
        ; the ports [M p.81 - 92]
        mov     p0,#28h
        mov     pm0,#10h                ; P0.4 input (the /EA net, pulled up on the test board)
        mov     pm1,#0f0h               ; P1.0 - 3 output, P1.4 - 7 input (tb_mcu's levels: 5AH)
        mov     p1,#00h
        set1    p1.0                    ; a byte read and write: P1.4 - 7's latches take the pins (cpu.md 6.6)
        mov     pm1,#00h                ; all output: the latches show
        mov     pmc2,#0ffh              ; TxD, RxD, /SCK, /CTS
        mov     pm2,#0cfh
        mov     pmc3,#0fh
        mov     pm3,#40h
        mov     p3,#0a0h
        mov     rtpc,#02h               ; P0H real time (4-bit), TRG = 0
        mov     p0h,#0c0h
        ; the serial interface [M p.151 - 154]
        mov     scm,#49h                ; asynchronous, 8N1, RXE
        mov     scc,#00h
        mov     brg,#30h                ; 31 250 baud at 6 MHz
        mov     a,rxb                   ; (RxB read: empty)
        set1    scm.7                   ; TXRDY with TxB empty: STF at once (cpu.md 6.8)
        ; 1. the read-back block
        movw    hl,#rbtab
rb1:    mov     a,[hl+]                 ; the SFR's low address byte (00H ends)
        cmp     a,#00h
        bz      rb2
        movw    de,#0ff00h
        mov     e,a
        mov     a,[de+]
        call    !tx
        br      rb1
rb2:    mov     a,p1
        call    !tx
        mov     a,p0
        call    !tx
        movw    ax,0ff20h               ; a 16-bit read of PM0 / PM1 (the byte rule, README 1.4)
        call    !tx
        mov     a,x
        call    !tx
        ; 2. the echo: the SRF interrupt
        clr1    sric.7
        clr1    seic.7
        mov     a,rxb
        mov     sric,#07h               ; SRF unmasked
        ei
main:   br      main

srf_isr:
        push    ax
        mov     a,rxb
        inc     a
        call    !tx
        mov     a,seic                  ; SEF: 0 (RxB was read since its last load: no overrun)
        and     a,#80h
        call    !tx
        pop     ax
        reti

; send A (STF polled, as fw/remon)
tx:     bf      stic.7,tx
        clr1    stic.7
        mov     txb,a
        ret

rbtab:  db      50h, 52h, 53h           ; SCM, SCC, BRG
        db      20h, 21h, 22h, 23h      ; PM0 - PM3
        db      32h, 33h, 38h, 3ah, 3bh ; PMC2, PMC3, RTPC, P0L, P0H
        db      02h, 03h, 57h, 18h      ; P2, P3, TxB (write-only), FF18H (no register: FFH)
        db      0
