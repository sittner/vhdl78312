# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The vendored, patched ASL (asm/asl-current) for the Python tools: its paths, and a stop with the build instruction
when it is not built in this checkout. No fallback to a system ASL: stock ASL lacks the project's fixes (W12:
MOVW sfr,#imm16; the address overflow errors check-fw names) and fails on some sources only, in the middle of a run."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ASL = os.path.join(ROOT, 'asm', 'asl-current', 'asl')
P2BIN = os.path.join(ROOT, 'asm', 'asl-current', 'p2bin')
INC = os.path.join(ROOT, 'asm', 'asl-current', 'include')


def need(who):
    """stop (sys.exit) when asl or p2bin is not built; who names the tool in the message"""
    miss = [os.path.relpath(p, ROOT) for p in (ASL, P2BIN) if not os.access(p, os.X_OK)]
    if miss:
        sys.exit(f'{who}: the vendored assembler is not built ({", ".join(miss)}). Build it: make -C asm/asl-current '
                 'asl p2bin (a new worktree first needs asm/asl-current/Makefile.def, which is not in git: copy it from '
                 'an existing checkout)')
