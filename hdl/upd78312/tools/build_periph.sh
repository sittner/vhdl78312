#!/bin/sh
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
# compile the peripherals' test benches into build/hdl/periph (GHDL mcode, VHDL-2008; README 2.12): the units alone
# (tb_serial, tb_ports) and the joined chip (tb_mcu: the core, the serial interface, the ports), each with its phase
# monitor (tools/phasemon.py gen --tb ...). RTL = another RTL directory (the planted faults).
set -e
R=$(cd "$(dirname "$0")/../../.." && pwd)
WK=$(python3 "$R/model/tools/cpuroot.py" work)   # build/ and the inputs: the work tree (model/tools/cpuroot.py)
W=$WK/build/hdl/periph
C=$WK/build/hdl/cpu3
D=${RTL:-$R/hdl/upd78312/rtl}
G=${GHDL:-ghdl}
mkdir -p $W $C
python3 $R/hdl/upd78312/tools/gen_maskrom.py $(python3 "$R/model/tools/cpuroot.py" irom) $C/upd78312_maskrom_pkg.vhd
for tb in tb_serial tb_ports tb_mcu tb_timers tb_adc; do python3 $R/hdl/upd78312/tools/phasemon.py gen $W --tb $tb > /dev/null; done
cd $W
rm -f work-obj08.cf
rc=0
$G -a --std=08 -frelaxed $D/upd78312_tab_pkg.vhd $C/upd78312_maskrom_pkg.vhd \
  $D/upd78312_dp.vhd $D/upd78312_seq.vhd $D/upd78312_biu.vhd $D/upd78312_ic.vhd $D/upd78312_sys.vhd \
  $D/upd78312_core.vhd $D/upd78312_periph_pkg.vhd $D/upd78312_serial.vhd $D/upd78312_ports.vhd $D/upd78312_mcu.vhd \
  $D/upd78312_extint.vhd $D/upd78312_tbase.vhd $D/upd78312_timer.vhd $D/upd78312_count.vhd $D/upd78312_adc.vhd $D/upd78312_chip.vhd \
  tb_serial_phasemon.vhd tb_ports_phasemon.vhd tb_mcu_phasemon.vhd tb_timers_phasemon.vhd tb_adc_phasemon.vhd \
  $R/hdl/upd78312/tb/tb_serial.vhd $R/hdl/upd78312/tb/tb_ports.vhd $R/hdl/upd78312/tb/tb_mcu.vhd \
  $R/hdl/upd78312/tb/tb_trep.vhd $R/hdl/upd78312/tb/tb_timers.vhd $R/hdl/upd78312/tb/tb_adc.vhd > ana.out 2>&1 || rc=$?
grep -v "hides\|Wshared\|^ \|^\s*\^" ana.out || true          # the warnings hidden, GHDL's own status kept
[ $rc -eq 0 ] || { echo "$(basename "$0"): ghdl -a failed (exit $rc), see ana.out"; exit 1; }
for tb in tb_serial tb_ports tb_mcu tb_trep tb_timers tb_adc; do $G -e --std=08 -frelaxed $tb; done
