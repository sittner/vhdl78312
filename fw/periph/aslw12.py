#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The check line of W12: fw/periph/aslw12.asm through the vendored ASL (periph.build:
assembled, then checked against MAME's disassembler) must give 10 42 / 10 44 / 09 42 7F 80 / 09 44 FF 00."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import periph as P

WANT = bytes.fromhex('1042 1044 09427f80 0944ff00')
code = bytes(P.build('aslw12'))[:len(WANT)]
ok = code == WANT
print(f'aslw12: {code.hex(" ")} {"= " if ok else "!= "}{WANT.hex(" ")}: MOV A,WDM / MOV A,STBC in the sfr form, '
      f'MOV WDM,# / MOV STBC,# special: {"ok" if ok else "FAIL"}')
sys.exit(0 if ok else 1)
