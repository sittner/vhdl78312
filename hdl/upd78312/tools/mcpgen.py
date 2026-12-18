#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The multicycle constraint generated from phases.txt, and its proof on the netlist (a system's build generates
it for the core's instance through `xdc`; there is no out-of-context proof run of the core alone).

  mcpgen.py xdc OUT.xdc [--top TOP]
      TOP = core (default), mcu (upd78312_mcu: the core under dut/core, the serial interface dut/ser, the ports
      dut/prt), chip (upd78312_chip: the mcu under dut/mcu, the timer side's units dut/ext, dut/tbs, dut/tmr, dut/cnt,
      the A/D converter dut/adc), serial, ports, timer, count, extint, tbase or adc (the unit alone as dut). Writes the constraint for that synthesis: the multicycle set `en` = every register phases.txt lists at H or S, each
      by its own cell-name pattern (`dut/INST/SIG_reg` with its bit index, its replication suffix `_rep`, or the LUT
      RAM's `_reg_A_B_C_D`); 8 (setup) / 7 (hold) between them; the held inputs by name (two-phase.md 10.3). A Tcl
      proc `mcp_en` builds the set again on the netlist as it stands (a per-block build script can use it after routing).
  mcpgen.py check DUMP [--plant CELL]
      DUMP is syn/mcp_dump.tcl's netlist_dump.txt. Fails (exit 1, naming the cells) when
        - a sequential cell of the multicycle set can load while both phase enables are 0: a flip-flop's CE is not 0
          and its D does not follow its own Q when ph1_ce = ph2_ce = 0; a block RAM's EN / REGCE / WE, a LUT RAM's
          WE, an SRL's CE is not 0 then. The enables' logic is evaluated through the LUTs that drive the pin (their
          INIT; an input that is neither an enable, a constant nor the cell's own Q is free). A synchronous reset /
          set pin that is 0 once /RESET is inactive is allowed and counted ("reset at any clock", phases.txt's note);
        - a sequential cell maps to no register of phases.txt and is not in syn/single_cycle.txt;
        - the constraint's set `en` (the dump's E lines) differs from the cells that map to H / S registers.
      With --plant CELL it must fail and name CELL (the planted fault's check).
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
PH = os.path.join(ROOT, 'hdl', 'upd78312', 'phases.txt')
SC = os.path.join(ROOT, 'hdl', 'upd78312', 'syn', 'single_cycle.txt')
HELD = """# Inputs another block holds (two-phase.md 10.3, by name): the EA strap (r_e: a pin tied outside, static); the
# read data bus_din (r_d: taken at H of a read's last state only, held by the logic outside from that state's start,
# half a state before the H); the peripherals' read data p_rd (r_p: their registers at the address CA, loaded at S) and their
# flag sets p_flag (r_f: S events).
set hin [get_cells {r_e_reg* r_d_reg* r_p_reg* r_f_reg*}]
set_multicycle_path 8 -setup -from $hin -to $en
set_multicycle_path 7 -hold -from $hin -to $en
"""


def table():
    rows = {}
    for ln in open(PH):
        ln = ln.split('#', 1)[0].split()
        if len(ln) == 3:
            rows[('' if ln[0] == 'core' else ln[0], ln[1])] = ln[2].split(',')
    return rows


CORE = ('', 'sys', 'seq', 'dp', 'biu', 'ic')
# per synthesis top: instance -> its cell path prefix, and the held inputs' text
HELD_MCU = """# Inputs another block holds (two-phase.md 10.3, by name): the EA strap (r_e: the P0.4 net, static outside);
# the read data bus_din (r_d: taken at H of a read's last state only). The peripherals' read data and request sets are
# the units' S registers inside: in the set `en`.
set hin [get_cells {r_e_reg* r_d_reg*}]
set_multicycle_path 8 -setup -from $hin -to $en
set_multicycle_path 7 -hold -from $hin -to $en
"""
HELD_UNIT = """# A unit alone: its SFR port and system control's signals come from the core's S / H registers (the wrapper's
# r_a, r_wd, r_we, r_wide, r_re, r_tbc, r_rst stand for them); the pins' registers are single-cycle.
set hin [get_cells -quiet {r_a_reg* r_wd_reg* r_we_reg* r_wide_reg* r_re_reg* r_tbc_reg* r_rst_reg*}]
set_multicycle_path 8 -setup -from $hin -to $en
set_multicycle_path 7 -hold -from $hin -to $en
"""
HELD_TS = HELD_UNIT.replace('r_tbc_reg* r_rst_reg*}', 'r_tbc_reg* r_rst_reg* r_e3_reg* r_e6_reg* r_tbf_reg* '
                                                       'r_x_reg* r_x2_reg*}').replace(
    "r_tbc, r_rst stand for them)", "r_tbc, r_rst, the chain's r_e3 / r_e6, the other\n# units' set pulses r_tbf, r_x, r_x2 stand for them)")
TOPS = {'core': ({i: 'dut/' + (i + '/' if i else '') for i in CORE}, None),
        'mcu': (dict({i: 'dut/core/' + (i + '/' if i else '') for i in CORE}, ser='dut/ser/', prt='dut/prt/'),
                HELD_MCU),
        'serial': ({'ser': 'dut/'}, HELD_UNIT),
        'ports': ({'prt': 'dut/'}, HELD_UNIT),
        'timer': ({'tmr': 'dut/'}, HELD_TS),
        'count': ({'cnt': 'dut/'}, HELD_TS),
        'extint': ({'ext': 'dut/'}, HELD_TS),
        'tbase': ({'tbs': 'dut/'}, HELD_TS),
        'adc': ({'adc': 'dut/'}, HELD_TS),
        'chip': (dict({i: 'dut/mcu/core/' + (i + '/' if i else '') for i in CORE}, ser='dut/mcu/ser/',
                      prt='dut/mcu/prt/', ext='dut/ext/', tbs='dut/tbs/', tmr='dut/tmr/', cnt='dut/cnt/',
                      adc='dut/adc/'), HELD_MCU)}


def path(inst, sig, top='core'):
    return TOPS[top][0][inst] + sig


# (an index is a number or a record field's name: a register of record type, e.g. the count unit's write slots wq, is
# named SIG_reg[1][a][5] by Vivado)
CELL = re.compile(r'^dut/(?:(\w+)/)?(\w+?)_reg(?:\[\w+\])*(?:_rep(?:__\d+)?)?(?:_\d+)*(?:\[\w+\])*$')


def xdc(out, top='core'):
    rows = table()
    mc = sorted(k for k, e in rows.items() if set(e) <= {'H', 'S'} and k[0] in TOPS[top][0])
    w = ['# Generated by hdl/upd78312/tools/mcpgen.py from hdl/upd78312/phases.txt: do not edit.',
         '# The joined core\'s one constraint (two-phase.md 1.2): every register phases.txt lists at H or S loads under one of',
         '# the two phase enables, and two enable edges are at least one crystal period (8 clocks) apart: from every such',
         '# register to every such register 8 (setup) / 7 (hold). Every other register is single-cycle (syn/single_cycle.txt).',
         '# The proof that each of these cells loads under a phase enable: mcpgen.py check, on the dump of syn/mcp_dump.tcl.',
         'proc mcp_en {} {',
         '  set s {}']
    for inst, sig in mc:
        p = path(inst, sig, top)
        w.append(f'  set s [concat $s [get_cells -quiet -regexp {{{p}_reg(\\[[0-9A-Za-z_]+\\])*(_rep(__[0-9]+)?)?(_[0-9]+)*(\\[[0-9A-Za-z_]+\\])*}}]]')
    w += ['  # a LUT RAM macro\'s primitives (RAMD64E ...) are the timing paths\' endpoints: they join the set with it',
          '  foreach c $s { set s [concat $s [get_cells -quiet $c/*]] }',
          '  return $s', '}', 'set en [mcp_en]', 'set_multicycle_path 8 -setup -from $en -to $en',
          'set_multicycle_path 7 -hold -from $en -to $en', TOPS[top][1] or HELD]
    open(out, 'w').write('\n'.join(w))
    print(f'mcpgen: {len(mc)} registers of phases.txt at H or S in the multicycle set ({out})')


def lut_eval(init, vals):
    """the LUT's output for the input values vals (I0 first)"""
    idx = sum(v << i for i, v in enumerate(vals))
    return (init >> idx) & 1


def check(dump, plant=None):
    rows = table()
    sc = [(re.compile(ln.split()[0]), ' '.join(ln.split()[1:])) for ln in open(SC)
          if ln.strip() and not ln.startswith('#')]
    luts, seq, en, en_raw, prims = {}, [], set(), set(), []
    for ln in open(dump):
        p = [x.strip('{}') for x in ln.replace('={', '=').replace('}', '').split()]
        if p[0] == 'L':
            m = re.match(r"\d+'h([0-9A-Fa-f]+)", p[2])
            luts[p[3]] = (int(m.group(1), 16), p[4:])
        elif p[0] == 'S':
            seq.append((p[1], p[2], dict(x.split('=', 1) for x in p[3:])))
        elif p[0] == 'E':
            en_raw.add(p[1])
            en.add(re.sub(r'/([A-Z0-9]+\.[A-Z0-9_]+|RAM[A-H])$', '', p[1]))   # a LUT RAM primitive: its macro
    enables = re.compile(r'^dut/sys/[hs]_ce_reg[^/]*/Q$')
    resets = re.compile(r'^dut/sys/rst_r_reg[^/]*/Q$')              # the core's /RESET state (active high)
    resetn = re.compile(r'^r_rst_reg[^/]*/Q$')                      # the wrapper's /RESET pin register (active low)
    memo = {}

    def val(d, own, rst0):
        """the value of driver pin d while both enables are 0: 0, 1, 'Q' (the cell's own output) or 'U' (free)"""
        if d == '<const0>' or d.endswith('/GND/G') or enables.match(d) or (rst0 and resets.match(d)):
            return 0
        if d == '<const1>' or d.endswith('/VCC/P') or (rst0 and resetn.match(d)):
            return 1
        if own and d == own:
            return 'Q'
        k = (d, own, rst0)
        if k in memo:
            return memo[k]
        memo[k] = 'U'
        if d in luts:
            init, ins = luts[d]
            iv = [val(x, own, rst0) for x in ins]
            free = sorted({x for x, v in zip(ins, iv) if v == 'U'})
            outs, follows = set(), True
            for qv in (0, 1):
                for n in range(1 << len(free)):
                    fv = {x: (n >> j) & 1 for j, x in enumerate(free)}
                    o = lut_eval(init, [qv if v == 'Q' else fv[x] if v == 'U' else v for x, v in zip(ins, iv)])
                    outs.add(o)
                    follows = follows and o == qv
            r = outs.pop() if len(outs) == 1 else 'Q' if follows else 'U'
            memo[k] = r
        return memo[k]

    bad, mapped, single, resetany, unmapped_sc, renamed = [], set(), [], [], [], 0
    macro = 0
    for cell0, ref, pins in seq:
        # a LUT RAM's primitives (RAMD64E: .../DP.HIGH, SP.LOW, ...) belong to the macro cell the constraint names
        cell = re.sub(r'/([A-Z0-9]+\.[A-Z0-9_]+|RAM[A-H])$', '', cell0)
        macro += cell != cell0
        m = CELL.match(cell)
        key = (m.group(1) or '', m.group(2)) if m else None
        if key and '_rep' in cell:
            renamed += 1
        if key not in rows or not set(rows[key]) <= {'H', 'S'}:
            why = next((r for rx, r in sc if rx.match(cell)), None)
            if why is None:
                bad.append(f'{cell} ({ref}): in neither phases.txt (at H / S) nor single_cycle.txt')
            else:
                single.append(cell)
            continue
        mapped.add(cell)
        prims.append(cell0)
        own = cell0 + '/Q' if ref.startswith('FD') else None
        problems = []
        if ref.startswith('FD'):
            # loads while both enables are 0? (the CE is 0, or the D follows Q); a /RESET term in the CE or the D
            # (a register the RTL sets or clears while /RESET is active) is allowed and counted
            ok = False
            for rst0 in (False, True):
                ce = val(pins.get('CE', '<const1>'), own, rst0)
                dv = val(pins.get('D', '<open>'), own, rst0) if ce != 0 else 'Q'
                if ce == 0 or dv == 'Q':
                    ok = True
                    if rst0:
                        resetany.append(cell)
                    break
            if not ok:
                problems.append(f'CE {ce}, D {dv} with the enables (and /RESET) at 0')
            for rp in ('R', 'S', 'CLR', 'PRE'):
                if rp in pins and val(pins[rp], own, False) != 0:
                    if val(pins[rp], own, True) == 0:
                        resetany.append(cell)
                    else:
                        problems.append(f'{rp} not 0 with the enables at 0')
        else:
            for pn, d in pins.items():
                if re.match(r'^(EN|ENARDEN|ENBWREN|REGCE|REGCEAREGCE|REGCEB|WE|WEA|WEBWE|CE)(\[\d+\])?$', pn):
                    v = val(d, None, False)
                    if v != 0:
                        problems.append(f'{pn} {v} with the enables at 0')
        if problems:
            bad.append(f'{cell0} ({ref}): ' + '; '.join(problems))
    # the constraint's set against the mapped cells
    if en:
        for c in sorted(mapped - en):
            bad.append(f'{c}: an H / S register outside the constraint\'s set')
        for c in sorted(en - mapped):
            bad.append(f'{c}: in the constraint\'s set but no H / S register (or not sequential)')
        # the timing paths end at the primitives: each one (a LUT RAM macro's included) must be in the set itself
        for c in sorted(set(prims) - en_raw):
            bad.append(f'{c}: a primitive of an H / S register the constraint\'s set does not name')
    print(f'mcp check: {len(mapped)} cells in the multicycle set (of {sum(1 for k, e in rows.items() if set(e) <= {"H", "S"})} '
          f'registers of phases.txt), {len(single)} single-cycle by syn/single_cycle.txt, {renamed} replicated cells '
          f'(_rep) mapped to their register, {macro} LUT RAM primitives mapped to their macro, {len(set(resetany))} with a synchronous reset that acts at any clock '
          f'while /RESET is active; the constraint\'s set: {len(en)} cells')
    for b in bad[:40]:
        print(f'  FAIL {b}')
    if plant:
        hit = [b for b in bad if b.startswith(plant)]
        print(f'mcp check (plant {plant}): {"CAUGHT" if hit else "MISSED"}: {len(bad)} failures')
        return 0 if hit else 1
    print(f'mcp check: {"PASS" if not bad else "FAIL"}: {len(bad)} failures')
    return 0 if not bad else 1


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[0] == 'xdc':
        xdc(a[1], a[a.index('--top') + 1] if '--top' in a else 'core')
    else:
        sys.exit(check(a[1], a[a.index('--plant') + 1] if '--plant' in a else None))
