# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""Part 8: the priority between the two nonmaskable sources (WDM.PRC, bit 4 of
FF42H). The acceptance itself (the scan, the sequencer, the entry's states) is the CPU machine's (`m2.IntCtl`); this
part is the rule it must apply between NMI and the watchdog, measured in P27 / P27 m (g3/wdnmi_*, results/
bench_2026-11-28_g3_nmiwd.json):
- one priority bit: PRC = 0 NMI over the watchdog, PRC = 1 the watchdog over NMI [M: PDF 176];
- a nonmaskable source is accepted when it is pending and no source of its own or a higher priority is in service:
  the higher one nests into the lower one's routine (both directions measured; PDF 195's "other interrupts cannot be
  nested in the nonmaskable interrupt service routine" does not hold between the two);
- of two pending sources the higher goes first; the lower waits for the RETI of the higher one;
- an NMI is an edge request (one pending flag), the watchdog's request a pulse (overflow, or the window's write).
"""


NEST = True     # False: the refuted reading of PDF 195 (nothing nests into a nonmaskable routine)


class NMIArb:
    def __init__(self, prc):
        self.prc = prc
        self.pending = set()
        self.active = []                    # sources in service, innermost last

    def prio(self, s):
        return {'nmi': 1 - self.prc, 'wdt': self.prc}[s]

    def request(self, s):
        self.pending.add(s)

    def take(self):
        """the source the CPU enters next, or None"""
        ok = [s for s in self.pending if all(self.prio(s) > self.prio(a) for a in self.active)
              and (NEST or not self.active)]
        if not ok:
            return None
        s = max(ok, key=self.prio)
        self.pending.discard(s)
        self.active.append(s)
        return s

    def reti(self):
        self.active.pop()
