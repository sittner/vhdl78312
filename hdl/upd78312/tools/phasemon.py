#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The phase monitor (docs/upd78312/two-phase.md 10.1 step 0 (a), 10.2): every register of the core with the edges
it may load at, from hdl/upd78312/phases.txt, checked in the test bench.

  phasemon.py gen OUT_DIR [--tb TB]
                               static check + VHDL monitor: TB = tb_core (default; OUT_DIR/tb_phasemon.vhd, the core's
                               registers), tb_mcu (the core and the peripherals in upd78312_chip), tb_serial, tb_ports
                               (one unit alone), tb_timers (the timer side's four units), tb_adc (the A/D converter alone): OUT_DIR/TB_phasemon.vhd, entity TB_phasemon
  phasemon.py report LOG       the monitor's log -> the table (register, listed edges, observed edges); exit 1 on a
                               violation or a missing / incomplete log

The static check parses the RTL (hdl/upd78312/rtl/*.vhd): every signal assigned inside a clocked process
(rising_edge) is a register. It fails when a register is not listed in phases.txt or a listed one does not exist.
The generated monitor (event-driven, hdl/upd78312/README.md 2.10) has one process per listed register that
wakes when the register's value changes (a register loads only at a rising clock edge) and names that edge by the
code the edge source gave at the falling edge before it; a change at an edge not listed for that register is a
violation (counted, the first 20 logged). The same changes as sampling every register at every falling edge, without
the cost in the clocks in which a register keeps its value.

phases.txt: '#' comments; one header line 'edges <kind>' (ph16: today's 16-step counter, the edge = ph 0 ... 15 of
the clock that ends at it, 'S' = 15 (state_ce: a state's start and end, cpu.md 2.2), 'H' = 7 (its middle); 2ph: the
two enables of system control, 'H' = ph1_ce (the end of phase 1), 'S' = ph2_ce (the end of phase 2), 'X' = a
crystal-period edge without either); then per register 'INSTANCE SIGNAL EDGES' with EDGES a comma list of edge
names, or 'clk' (any edge: listed as not yet on a phase)."""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
RTL = os.path.join(ROOT, 'hdl', 'upd78312', 'rtl')
TABLE = os.path.join(ROOT, 'hdl', 'upd78312', 'phases.txt')
# entity -> instance path in tb_core (the core's own registers: '')
INST = {'upd78312_sys': 'sys', 'upd78312_seq': 'seq', 'upd78312_dp': 'dp', 'upd78312_biu': 'biu',
        'upd78312_ic': 'ic', 'upd78312_core': '', 'upd78312_serial': 'ser', 'upd78312_ports': 'prt',
        'upd78312_mcu': 'mcu', 'upd78312_extint': 'ext', 'upd78312_tbase': 'tbs', 'upd78312_timer': 'tmr',
        'upd78312_count': 'cnt', 'upd78312_adc': 'adc', 'upd78312_chip': 'chip'}
CORE = ('', 'sys', 'seq', 'dp', 'biu', 'ic')
# per test bench: the instance -> its path, the two edge sources (H, S), the monitor's entity name
TBS = {
    'tb_core': ({i: '.tb_core.dut.' + (i + '.' if i else '') for i in CORE},
                '.tb_core.dut.sys.ph1_ce', '.tb_core.dut.sys.ph2_ce', 'tb_phasemon'),
    'tb_mcu': (dict({i: '.tb_mcu.dut.mcu.core.' + (i + '.' if i else '') for i in CORE},
                    ser='.tb_mcu.dut.mcu.ser.', prt='.tb_mcu.dut.mcu.prt.', mcu='.tb_mcu.dut.mcu.',
                    ext='.tb_mcu.dut.ext.', tbs='.tb_mcu.dut.tbs.', tmr='.tb_mcu.dut.tmr.', cnt='.tb_mcu.dut.cnt.',
                    adc='.tb_mcu.dut.adc.', chip='.tb_mcu.dut.'),
               '.tb_mcu.dut.mcu.core.sys.ph1_ce', '.tb_mcu.dut.mcu.core.sys.ph2_ce', 'tb_mcu_phasemon'),
    'tb_timers': ({'ext': '.tb_timers.ext.', 'tbs': '.tb_timers.tbs.', 'tmr': '.tb_timers.tmr.',
                   'cnt': '.tb_timers.cnt.'}, '.tb_timers.h_ce', '.tb_timers.s_ce', 'tb_timers_phasemon'),
    'tb_serial': ({'ser': '.tb_serial.dut.'}, '.tb_serial.h_ce', '.tb_serial.s_ce', 'tb_serial_phasemon'),
    'tb_ports': ({'prt': '.tb_ports.dut.'}, '.tb_ports.h_ce', '.tb_ports.s_ce', 'tb_ports_phasemon'),
    'tb_adc': ({'adc': '.tb_adc.dut.'}, '.tb_adc.h_ce', '.tb_adc.s_ce', 'tb_adc_phasemon'),
}


def strip_comments(t):
    return re.sub(r'--[^\n]*', '', t)


def registers():
    """{(instance, signal): type} of every signal assigned in a clocked process"""
    regs = {}
    for fn in sorted(os.listdir(RTL)):
        if not fn.endswith('.vhd'):
            continue
        txt = strip_comments(open(os.path.join(RTL, fn)).read())
        for m in re.finditer(r'architecture\s+\w+\s+of\s+(\w+)\s+is(.*?)\nend\s+architecture', txt, re.S | re.I):
            ent, body = m.group(1), m.group(2)
            if ent not in INST:
                continue
            decl = body.split('\nbegin', 1)[0]
            subt = {s.group(1): s.group(2).strip() for s in re.finditer(r'subtype\s+(\w+)\s+is\s+([^;]+);', decl)}
            types = {}
            for s in re.finditer(r'\bsignal\s+([\w\s,]+?)\s*:\s*([^;]+?)\s*(?::=[^;]*)?;', decl):
                ty = s.group(2).strip()
                ty = subt.get(ty, ty)
                for n in s.group(1).split(','):
                    types[n.strip()] = ty
            for p in re.finditer(r'\bprocess\s*\(([^)]*)\)(.*?)\bend\s+process', body, re.S | re.I):
                pb = p.group(2)
                if 'rising_edge' not in pb:
                    continue
                for st in pb.split(';'):
                    for a in re.finditer(r'(?:^|\bthen\b|\belse\b|=>|\bbegin\b|\bloop\b)\s*([A-Za-z]\w*)\s*'
                                         r'(?:\([^;<]*?\))*\s*(?:\.\w+)?\s*<=', st):
                        n = a.group(1)
                        if n in types:
                            regs[(INST[ent], n)] = types[n]
                        elif n not in ('if', 'elsif', 'when', 'case'):
                            sys.exit(f'phasemon: {fn}: {n} is assigned in a clocked process but not a signal of {ent}')
    return regs


def table():
    kind, rows = None, {}
    for ln in open(TABLE):
        ln = ln.split('#', 1)[0].strip()
        if not ln:
            continue
        p = ln.split()
        if p[0] == 'edges':
            kind = p[1]
            continue
        if len(p) != 3:
            sys.exit(f'phasemon: bad line in phases.txt: {ln}')
        inst = '' if p[0] == 'core' else p[0]
        rows[(inst, p[1])] = p[2].split(',')
    if kind not in ('ph16', '2ph'):
        sys.exit('phasemon: phases.txt has no edges line')
    return kind, rows


EDGES = {'ph16': [str(i) for i in range(16)] + ['H', 'S'], '2ph': ['H', 'S', 'X']}


def codes(kind, names):
    """edge names -> the monitor's edge codes (ph16: 0 .. 15; 2ph: 0 = X, 1 = H, 2 = S)"""
    out = set()
    for n in names:
        if n == 'clk':
            return None
        if n not in EDGES[kind]:
            sys.exit(f'phasemon: edge {n} is not one of {EDGES[kind]}')
        if kind == 'ph16':
            out.add(15 if n == 'S' else 7 if n == 'H' else int(n))
        else:
            out.add({'X': 0, 'H': 1, 'S': 2}[n])
    return out


def gen(od, tb='tb_core'):
    paths, e_h, e_s, ent = TBS[tb]
    regs = registers()
    kind, rows = table()
    miss = sorted(k for k in regs if k not in rows)
    extra = sorted(k for k in rows if k not in regs)
    if miss or extra:
        sys.exit('phasemon: STATIC CHECK FAILED: '
                 + (f'registers not in phases.txt: {", ".join(i + "." + s for i, s in miss)}' if miss else '')
                 + ('; ' if miss and extra else '')
                 + (f'listed but not registers: {", ".join(i + "." + s for i, s in extra)}' if extra else ''))
    keys = sorted(k for k in rows if k[0] in paths)
    n = len(keys)
    # Event-driven (README 2.10): one process per register wakes only when the register's value changes and checks
    # the edge code the falling clock edge before that change sampled (e_s). Equal to sampling every register at
    # every falling edge and comparing it with the sample before (an earlier form of this monitor), but it costs
    # nothing in the clocks in which a register keeps its value: that monitor took half of a gate's simulation time.
    w = []
    w.append('-- generated by hdl/upd78312/tools/phasemon.py from hdl/upd78312/phases.txt: do not edit\n'
             'library ieee;\nuse ieee.std_logic_1164.all;\nuse ieee.numeric_std.all;\nuse std.textio.all;\n'
             'use work.upd78312_tab_pkg.all;\n' + ('' if tb == 'tb_core' else 'use work.upd78312_periph_pkg.all;\n') +
             '\n'
             f'entity {ent} is\n  generic (LOG : string := "phases.log");\n'
             '  port (clk : in std_logic; fin : in boolean);\nend entity;\n\n'
             f'architecture sim of {ent} is\n'
             '  -- the edge code of the coming rising edge (sampled at the falling edge before it); on from the first\n'
             '  -- falling edge; the falling edges counted while fin is false\n'
             '  signal e_s : natural := 0;\n  signal on_s : boolean := false;\n  signal clks_s : natural := 0;\n'
             f'  type seen_t is array (0 to {n - 1}) of std_logic_vector(15 downto 0);\n'
             f'  type cnt_t is array (0 to {n - 1}) of natural;\n'
             '  signal seen_s : seen_t := (others => (others => \'0\'));   -- element j driven by register j\'s process\n'
             '  signal bad_s : cnt_t := (others => 0);\n'
             '  type count_t is protected\n    impure function next_n return natural;\n  end protected;\n'
             '  type count_t is protected body\n    variable n : natural := 0;\n'
             '    impure function next_n return natural is\n    begin\n      n := n + 1;\n      return n;\n'
             '    end function;\n  end protected body;\n'
             '  shared variable nbv : count_t;                -- the violations so far (the first 20 are logged)\n'
             '  file fl : text open write_mode is LOG;\n'
             'begin\n'
             '  edges : process\n')
    if kind == 'ph16':
        w.append('    alias e_ph is << signal .tb_core.dut.sys.ph_r : unsigned(3 downto 0) >>;\n')
        upd = '      e_s <= to_integer(e_ph);\n'
    else:
        w.append(f'    alias e_m is << signal {e_h} : std_logic >>;\n'
                 f'    alias e_b is << signal {e_s} : std_logic >>;\n')
        upd = '      if e_m = \'1\' then e_s <= 1; elsif e_b = \'1\' then e_s <= 2; else e_s <= 0; end if;\n'
    w.append('    variable c : natural := 0;\n  begin\n    wait until falling_edge(clk);\n' + upd +
             '    on_s <= true;\n    while not fin loop\n      wait until falling_edge(clk) or fin;\n'
             '      exit when fin;\n      c := c + 1;\n      clks_s <= c;\n' + upd + '    end loop;\n    wait;\n'
             '  end process;\n')
    for j, k in enumerate(keys):
        path = paths[k[0]] + k[1]
        c = codes(kind, rows[k])
        ok = 'true' if c is None else ' or '.join(f'e_s = {x}' for x in sorted(c))
        nm = (k[0] or 'core') + '.' + k[1]
        w.append(f'  r{j} : process\n    alias s is << signal {path} : {regs[k]} >>;\n'
                 '    variable bad : natural := 0;\n    variable seen : std_logic_vector(15 downto 0) := (others => \'0\');\n'
                 '    variable lo : line;\n  begin\n    loop\n      wait on s;\n'
                 '      if on_s and not fin then\n'
                 f'        if seen(e_s) = \'0\' then seen(e_s) := \'1\'; seen_s({j}) <= seen; end if;\n'
                 f'        if not ({ok}) then\n          bad := bad + 1;\n          bad_s({j}) <= bad;\n'
                 '          if nbv.next_n <= 20 then\n'
                 f'            write(lo, string\'("violation {nm} at edge ") & integer\'image(e_s) & " clock " &\n'
                 '                  integer\'image(clks_s + 1));\n            writeline(fl, lo);\n'
                 '          end if;\n        end if;\n      end if;\n    end loop;\n  end process;\n')
    w.append('  report_p : process\n    variable lo : line;\n    variable nb : natural := 0;\n  begin\n'
             '    wait until fin;\n    wait for 0 ns;\n')
    for j, k in enumerate(keys):
        w.append(f'    write(lo, "reg {(k[0] or "core")} {k[1]} " & integer\'image(bad_s({j})) & " ");\n'
                 f'    for i in 0 to 15 loop if seen_s({j})(i) = \'1\' then write(lo, integer\'image(i) & ","); end if; end loop;\n'
                 f'    writeline(fl, lo);\n    nb := nb + bad_s({j});\n')
    w.append('    write(lo, "phases " & integer\'image(nb) & " violations, " & integer\'image(clks_s) & " clocks");\n'
             '    writeline(fl, lo);\n    file_close(fl);\n    wait;\n  end process;\nend architecture;\n')
    os.makedirs(od, exist_ok=True)
    open(os.path.join(od, ent + '.vhd'), 'w').write(''.join(w))
    print(f'phasemon: {len(regs)} registers, all listed in phases.txt ({kind}); {n} in {tb}\'s monitor')


def name_of(kind, c):
    if kind == 'ph16':
        return 'S' if c == 15 else 'H' if c == 7 else str(c)
    return {0: 'X', 1: 'H', 2: 'S'}[c]


def report(log, quiet=False):
    kind, rows = table()
    if not os.path.exists(log):
        print(f'phasemon: no log {log}')
        return 1
    lines = open(log).read().split('\n')
    tail = [ln for ln in lines if ln.startswith('phases ')]
    if not tail:
        print(f'phasemon: the log {log} is incomplete')
        return 1
    nviol = int(tail[0].split()[1])
    if not quiet:
        print('| Register | Listed | Observed | Violations |')
        print('|---|---|---|---|')
        for ln in lines:
            if ln.startswith('reg '):
                p = ln.split()
                inst = '' if p[1] == 'core' else p[1]
                obs = [name_of(kind, int(x)) for x in (p[4].rstrip(',').split(',') if len(p) > 4 and p[4] else [])]
                print(f'| {p[1]}.{p[2]} | {",".join(rows[(inst, p[2])])} | {",".join(obs) or "-"} | {p[3]} |')
    for ln in lines:
        if ln.startswith('violation'):
            print('  ' + ln)
    print(f'phase monitor: {tail[0]}')
    return 0 if nviol == 0 else 1


if __name__ == '__main__':
    if sys.argv[1] == 'gen':
        gen(sys.argv[2], sys.argv[sys.argv.index('--tb') + 1] if '--tb' in sys.argv else 'tb_core')
    elif sys.argv[1] == 'list':
        for (i, s), t in sorted(registers().items()):
            print(i or 'core', s, t)
    else:
        sys.exit(report(sys.argv[2], '--quiet' in sys.argv))
