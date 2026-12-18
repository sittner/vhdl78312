; Copyright (C) 2026 Sascha Ittner
; SPDX-License-Identifier: GPL-3.0-or-later
; Monitor for a uPD78312 on the test board (docs/upd78312/test-board.md; ASL "cpu 78310"): it replaces the program EPROM and
; gives a host on the serial link access to the CPU's address space: read (incl. the internal mask ROM), write, write lists
; with the handshakes of two devices of the test board (below), and calling code loaded into the work RAM.
;   make build/remon/remon.bin        (assembles, then cross-checks against MAME's disassembler)
; Host side: fw/remon/remon.py; protocol and procedure: fw/remon/README.md.
;
; Messages, both directions:  F0 7D 4D <cmd> <bytes as nibble pairs, high nibble first> F7
;   the last byte of every message is a checksum: all bytes of the message sum to 0 (mod 256).
;   host -> monitor                                   reply (cmd + 40H)
;   00 ping                                           40 version
;   01 read    ah al n          (n = 0: 256)          41 ah al data[n]
;   02 write   ah al data...    (consecutive)         42 count
;   03 poke    (ah al data)...  (in order)            43 count timeouts resends last-F9BF
;   04 call    ah al                                  44 A X            (after the code returns with RET)
;   errors:                                           7E code   1 checksum, 2 command, 3 protected address, 4 length
; Poke handshakes (two devices of the test board): before a write to F000-F0FF it waits while F007.7 (busy) is set; after a
; write to F804 (a serial transfer to a device starts) it waits for P2.2 low, then for F9BF.1 = done or F9BF.0 = resend, and
; writes F800. Writes to 8000-BFFF are refused (the bank window, which can also select the board's other memories; P0
; selects the EPROM bank here).
;
; Interrupts stay off; everything is polled. CPU at 6 MHz (STBC = 00H, BRG = 30H: 31 250 baud).
; Registers (RSS=0): X=R0 A=R1 C=R2 B=R3, R4-R7 scratch, E=R12 D=R13 L=R14 H=R15.
;   R4 = payload count, R5 = checksum, R6 = command, R7 = scratch.  Message buffer: work RAM D000-D0FF.  Stack below DFFF.

        cpu     78310
        page    0
        include "reg78310.inc"

MONVER equ     03h                     ; (version 3 also covers the display delay and `tidy`: no address moved)
BUF     equ     0d000h
T0      equ     0fe20h                  ; tx timeout counter
T1      equ     0fe21h                  ; outer timeout counter of the handshakes
NTMO    equ     0fe22h                  ; poke: handshake timeouts
NRES    equ     0fe23h                  ; poke: resend requests seen (F9BF.0)
LAST    equ     0fe24h                  ; poke: last F9BF value read
RETA    equ     0fe28h                  ; call: A and X after the return
RETX    equ     0fe29h

RAMVEC  equ     0cf00h                  ; v3: interrupt / BRK jump table in work RAM (3 bytes per entry, RETI after reset)
RAMCT   equ     0cf60h                  ; v3: CALLT targets in work RAM with CCW.TPF = 1 (3 bytes per entry, RET after reset)

        org     2000h                   ; the internal ROM's reset code enters here (BR !2000H; fw/irom-test)
        br      !start
        ; v3: the internal ROM's vectors (NMI 2003 ... ADF 2033, BRK 2036) lead into the RAM jump table, so loaded code can install
        ; interrupt and BRK handlers (fw/itest); entry i = vector 2003 + 3i -> RAMVEC + 3i
vi      set     0
        rept    18
        br      !RAMVEC+3*vi
vi      set     vi+1
        endm

        org     2100h
start:
        di
        movw    sp,#0dfffh
        mov     mm,#07h                 ; the board's memory map (fixed by its wiring)
        mov     rfm,#00h
        mov     stbc,#00h               ; fCLK = 6 MHz
        mov     scm,#49h                ; serial: asynchronous, 8 data bits, no parity, 1 stop bit
        mov     scc,#00h
        mov     brg,#30h                ; 31250 baud at 6 MHz
        mov     seic,#40h               ; serial interrupts masked: the request flags are polled
        mov     sric,#40h
        mov     stic,#40h
        mov     intm,#00h               ; ports (fixed by the board's wiring)
        mov     p0,#20h
        mov     pm0,#10h
        mov     pm1,#60h
        mov     p0,#28h                 ; P0.5 = EPROM in the bank window (never another memory), P0.3 high (idle level)
        mov     pm2,#0cfh
        mov     pmc2,#0ffh
        mov     pmc3,#0fh
        mov     pm3,#40h
        movw    hl,#RAMVEC              ; v3: RAM jump tables: RETI for the vectors, RET for the CALLT entries
        mov     c,#32
vt0:    mov     a,#57h
        mov     [hl+],a
        mov     a,#00h
        mov     [hl+],a
        mov     [hl+],a
        dbnz    c,vt0
        movw    hl,#RAMCT
        mov     c,#32
vt1:    mov     a,#56h
        mov     [hl+],a
        mov     a,#00h
        mov     [hl+],a
        mov     [hl+],a
        dbnz    c,vt1
        set1    scm.7                   ; transmitter on
        call    !lcdcold                ; (the display's delay, then lcdinit: behind all other code, so that no address moves)
        br      !c_ping                 ; hello message, then the command loop

; The test board's text display (an HD44780-type controller, 2 x 40, behind a buffer of the board: F840 = instruction,
; F841... = data, any write to F87F sends it): the controller's "initializing by instruction" sequence (38 38 38 38 08 01 06
; 0C) and a banner, so the display is not left in its power-on state. Fixed waits instead of the buffer's completion
; interrupt on INTE1 (interrupts stay off). Clobbers A, C, DE, HL, T1.
lcdinit:
        movw    hl,#lcdtab
li1:
        mov     a,[hl+]                 ; buffer length (0 = end of the table)
        cmp     a,#00h
        bz      li4
        mov     c,a
        movw    de,#0f840h
li2:
        mov     a,[hl+]
        mov     [de+],a
        dbnz    c,li2
        mov     !0f87fh,a               ; send the buffer
        mov     T1,#08h                 ; 8 x 256 loops of ~2.7 us, about 5.6 ms: longer than a 24-byte buffer transfer (40 us per byte)
                                        ; and the controller's slowest command (clear, 1.64 ms)
li3:
        dbnz    c,li3
        dbnz    T1,li3
        br      li1
li4:
        ret

lcdtab:
        db      1, 38h
        db      1, 38h
        db      1, 38h
        db      1, 38h
        db      1, 08h                  ; display off
        db      1, 01h                  ; clear
        db      1, 06h                  ; entry mode: increment
        db      1, 0ch                  ; display on, no cursor
        db      24, 80h, "78312 remote monitor v", "0"+MONVER
        db      24, 0c0h, "MIDI F0 7D 4D ...      "
        db      0

; ---- command loop -------------------------------------------------------------------------------------------------------
main:
        call    !recv
main1:
        cmp     a,#0f0h
        bnz     main
        call    !recv
        cmp     a,#7dh
        bnz     main1
        call    !recv
        cmp     a,#4dh
        bnz     main1
        call    !recv
        cmp     a,#80h
        bnc     main1
        mov     r6,a                    ; command
        movw    de,#BUF
        mov     r5,#00h
        mov     r4,#00h
pl:
        call    !recv
        cmp     a,#0f7h
        bz      exec
        cmp     a,#10h
        bnc     main1                   ; not a nibble: drop the message
        shl     a,4
        mov     r7,a
        call    !recv
        cmp     a,#10h
        bnc     main1
        or      a,r7
        mov     [de+],a
        add     r5,a
        inc     r4
        bnz     pl
        mov     a,#04h                  ; more than 255 bytes
        br      !nak
exec:
        mov     a,r5
        cmp     a,#00h
        bz      ex1
        mov     a,#01h
        br      !nak
ex1:
        mov     a,r4
        cmp     a,#00h
        bnz     ex2
        mov     a,#04h
        br      !nak
ex2:
        dec     r4                      ; payload bytes without the checksum
        movw    de,#BUF
        mov     a,r6
        cmp     a,#00h
        bnz     d1
        br      !c_ping
d1:
        cmp     a,#01h
        bnz     d2
        br      !c_read
d2:
        cmp     a,#02h
        bnz     d3
        br      !c_write
d3:
        cmp     a,#03h
        bnz     d4
        br      !c_poke
d4:
        cmp     a,#04h
        bnz     d5
        br      !c_call
d5:
        mov     a,#02h
        br      !nak

; ---- 00 ping --------------------------------------------------------------------------------------------------------------
c_ping:
        mov     a,#40h
        call    !rhead
        mov     a,#MONVER
        call    !txb8
        call    !rtail
        br      !main

; ---- 01 read --------------------------------------------------------------------------------------------------------------
c_read:
        mov     a,r4
        cmp     a,#03h
        bz      rd0
        mov     a,#04h
        br      !nak
rd0:
        call    !getadr
        mov     a,[de+]
        mov     c,a
        mov     a,#41h
        call    !rhead
        movw    ax,hl
        call    !txb8                   ; address high
        movw    ax,hl
        mov     a,x
        call    !txb8                   ; address low
rd1:
        mov     a,[hl+]
        call    !txb8
        dbnz    c,rd1
        call    !rtail
        br      !main

; ---- 02 write -------------------------------------------------------------------------------------------------------------
c_write:
        mov     a,r4
        cmp     a,#03h
        bnc     wr0
        mov     a,#04h
        br      !nak
wr0:
        call    !getadr
        mov     a,r4
        sub     a,#02h
        mov     c,a
        mov     r7,a
wr1:
        movw    ax,hl
        cmp     a,#80h
        bc      wr2
        cmp     a,#0c0h
        bnc     wr2
        mov     a,#03h
        br      !nak
wr2:
        mov     a,[de+]
        mov     [hl+],a
        dbnz    c,wr1
        mov     a,#42h
        call    !rhead
        mov     a,r7
        call    !txb8
        call    !rtail
        br      !main

; ---- 03 poke list ---------------------------------------------------------------------------------------------------------
c_poke:
        mov     NTMO,#00h
        mov     NRES,#00h
        mov     LAST,#00h
        mov     r7,#00h
pk1:
        mov     a,r4
        cmp     a,#03h
        bc      pkend
        sub     a,#03h
        mov     r4,a
        call    !getadr                 ; A = address high
        cmp     a,#80h
        bc      pk2
        cmp     a,#0c0h
        bnc     pk2
        mov     a,#03h
        br      !nak
pk2:
        cmp     a,#0f0h
        bnz     pk3
        call    !chwait
pk3:
        mov     a,[de+]
        mov     [hl],a
        inc     r7
        movw    ax,hl
        cmpw    ax,#0f804h
        bnz     pk1
        call    !rvwait
        br      pk1
pkend:
        mov     a,#43h
        call    !rhead
        mov     a,r7
        call    !txb8
        mov     a,NTMO
        call    !txb8
        mov     a,NRES
        call    !txb8
        mov     a,LAST
        call    !txb8
        call    !rtail
        br      !main

; ---- 04 call --------------------------------------------------------------------------------------------------------------
c_call:
        mov     a,r4
        cmp     a,#02h
        bz      ca0
        mov     a,#04h
        br      !nak
ca0:
        call    !getadr
        movw    ax,hl
        call    ax
        mov     RETA,a
        mov     a,x
        mov     RETX,a
        mov     a,#44h
        call    !rhead
        mov     a,RETA
        call    !txb8
        mov     a,RETX
        call    !txb8
        call    !rtail
        br      !tidy                   ; (in place of br !main: no address moves)

; ---- error reply, A = code ------------------------------------------------------------------------------------------------
nak:
        mov     r7,a
        mov     a,#7eh
        call    !rhead
        mov     a,r7
        call    !txb8
        call    !rtail
        br      !main

; ---- helpers --------------------------------------------------------------------------------------------------------------
; HL = the next two buffer bytes (high first); returns A = high byte. Clobbers B, X.
getadr:
        mov     a,[de+]
        mov     b,a
        mov     a,[de+]
        mov     x,a
        mov     a,b
        movw    hl,ax
        ret

; reply header, A = reply code; clears the checksum. Clobbers R6, B.
rhead:
        mov     r6,a
        mov     a,#0f0h
        call    !tx
        mov     a,#7dh
        call    !tx
        mov     a,#4dh
        call    !tx
        mov     a,r6
        call    !tx
        mov     r5,#00h
        ret

; send A as two nibbles and add it to the checksum. Clobbers X, B.
txb8:
        add     r5,a
        mov     x,a
        shr     a,4
        call    !tx
        mov     a,x
        and     a,#0fh
        call    !tx
        ret

; checksum byte and F7
rtail:
        mov     a,#00h
        sub     a,r5
        call    !txb8
        mov     a,#0f7h
        call    !tx
        ret

; receive one byte (waits for the receive request flag). A receive error (overrun, framing) sets only the error request flag;
; the receive buffer is then read and dropped, so that the receiver cannot stay blocked in the error state.
recv:
        bt      sric.7,recv1
        bf      seic.7,recv
        clr1    seic.7
        mov     a,rxb
        br      recv
recv1:
        clr1    sric.7
        clr1    seic.7
        mov     a,rxb
        ret

; send A; waits for the transmit request flag with a timeout. Clobbers B, T0.
tx:
        mov     T0,#10h
txw:
        mov     b,#00h
txw2:
        bt      stic.7,txgo
        dbnz    b,txw2
        dbnz    T0,txw
txgo:
        clr1    stic.7
        clr1    scm.7                   ; TXRDY cleared, the byte in, TXRDY set (SCM.7)
        mov     txb,a
        set1    scm.7
        ret

; the device at F000-F007: wait while F007.7 (busy) is set. Clobbers A, C.
chwait:
        mov     c,#00h
cw1:
        mov     a,!0f007h
        bf      a.7,cw2
        dbnz    c,cw1
        inc     NTMO
cw2:
        ret

; the serial device port at F800-F804: after the write to F804 (transfer start), until the board's status flag at F9BF
; reports done or resend. Clobbers A, C, T1.
rvwait:
        mov     c,#00h
rv0:
        dbnz    c,rv0                   ; short delay before looking at BUSY
        mov     T1,#00h
rv1:
        bf      p2.2,rv2                ; BUSY (P2.2) low
        dbnz    c,rv1
        dbnz    T1,rv1
        inc     NTMO
rv2:
        mov     T1,#00h
rv3:
        mov     a,!0f9bfh
        mov     LAST,a
        bt      a.1,rv5                 ; done
        bt      a.0,rv4                 ; resend requested
        dbnz    c,rv3
        dbnz    T1,rv3
        inc     NTMO
        br      rv6
rv4:
        inc     NRES
        br      rv6
rv5:
        mov     c,#00h
rv5a:
        mov     a,!0f9bfh               ; until the flag reads 0 again (bounded)
        bf      a.1,rv6
        dbnz    c,rv5a
rv6:
        mov     !0f800h,a               ; F800 written after every transfer, which ends the port's cycle
        ret

; After a cold power-on the display controller is not ready when the CPU leaves reset (HD44780: more than 15 ms after
; the supply is up; seen on the test board: a blank display after power-on, the banner after a warm reset). About 180 ms
; before the init: 256 x 256 loops of ~2.7 us. Placed behind all other code: the addresses of the monitor's routines
; (the call site of `call` is in the stored bus captures) stay as they were.
lcdcold:
        mov     T1,#00h
        mov     c,#00h
lcdw:
        dbnz    c,lcdw
        dbnz    T1,lcdw
        br      !lcdinit

; After every `call` (behind its reply): what loaded code may have left that can take the monitor down later. The RAM
; jump tables get their RETI / RET back (a test's `BR !handler` points into memory the next test overwrites), the
; interrupt sources other than the serial ones are masked with their request flags cleared, CCW (TPF, EOS) is 00H
; and IE is 0. The serial control registers are left alone: their request flags are the monitor's receive / send
; handshake. ISPR cannot be written: a test that leaves a bit set (a return with EOS = 1) has to reset it itself.
; Placed behind all other code: the addresses of the monitor's routines stay as they were.
tidy:
        di
        mov     0ff4eh,#00h             ; CCW
        movw    hl,#RAMVEC
        mov     c,#32
td0:    mov     a,#57h
        mov     [hl+],a
        mov     a,#00h
        mov     [hl+],a
        mov     [hl+],a
        dbnz    c,td0
        movw    hl,#RAMCT
        mov     c,#32
td1:    mov     a,#56h
        mov     [hl+],a
        mov     a,#00h
        mov     [hl+],a
        mov     [hl+],a
        dbnz    c,td1
        mov     0ffc0h,#47h             ; CRIC00, CRIC01, CRIC10, CRIC11
        mov     0ffc2h,#47h
        mov     0ffc4h,#47h
        mov     0ffc6h,#47h
        mov     0ffc8h,#47h             ; EXIC0 - EXIC2
        mov     0ffcah,#47h
        mov     0ffcch,#47h
        mov     0ffceh,#47h             ; TMIC0 - TMIC2
        mov     0ffd0h,#47h
        mov     0ffd2h,#47h
        mov     0ffe0h,#47h             ; ADIC, TBIC
        mov     0ffe2h,#47h
        br      !main

; catch-alls: every unused byte is 00 (NOP), so stray execution slides into one of these
        org     7ffdh
        br      !start
        org     8000h                   ; v3: tables for CCW.TPF = 1 (EPROM bank 4 in the window at 8000H, P0 = 28H)
        dw      start                   ; 8000: reset (unused)
        ; 8002-803E: vectors -> the RAM jump table entry of the same source as through 2003+3i (unused: entry 31)
        dw      RAMVEC+3*0, RAMVEC+3*1, RAMVEC+3*2, RAMVEC+3*3
        dw      RAMVEC+3*4, RAMVEC+3*5, RAMVEC+3*6, RAMVEC+3*7
        dw      RAMVEC+3*8, RAMVEC+3*31, RAMVEC+3*31, RAMVEC+3*31
        dw      RAMVEC+3*9, RAMVEC+3*10, RAMVEC+3*11, RAMVEC+3*12
        dw      RAMVEC+3*13, RAMVEC+3*14, RAMVEC+3*15, RAMVEC+3*16
        dw      RAMVEC+3*31, RAMVEC+3*31, RAMVEC+3*31, RAMVEC+3*31
        dw      RAMVEC+3*31, RAMVEC+3*31, RAMVEC+3*31, RAMVEC+3*31
        dw      RAMVEC+3*31, RAMVEC+3*31, RAMVEC+3*17
vi      set     0
        rept    32                      ; 8040-807E: CALLT entries -> RAMCT + 3k
        dw      RAMCT+3*vi
vi      set     vi+1
        endm
        org     0bffdh                  ; EPROM 0x8000-0xBFFF window
        br      !start
        org     0fffdh                  ; EPROM 0xC000-0xFFFF window
        br      !start
