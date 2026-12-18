#!/bin/sh
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
# compile the joined core and its test bench into build/hdl/cpu3 (GHDL, VHDL-2008)
#   GHDL=ghdl (default: the mcode backend) or GHDL=ghdl-gcc; the gates run the same command (tools/gate1.py simulate):
#   both backends take the test bench's generics at run time (-gNAME=VALUE). README workaround 11: ghdl-gcc 5.0.1 cannot run
#   this test bench (its external names give "NULL access dereferenced"); the runner then fails at once.
set -e
R=$(cd "$(dirname "$0")/../../.." && pwd)
WK=$(python3 "$R/model/tools/cpuroot.py" work)   # build/ and the inputs: the work tree (model/tools/cpuroot.py)
W=$WK/build/hdl/cpu3
D=${RTL:-$R/hdl/upd78312/rtl}
G=${GHDL:-ghdl}
# the tables: the committed rtl/upd78312_tab_pkg.vhd; with --plant NAME (gen_core.py's planted faults) the generator
# writes the planted package into $W/plant and that is compiled instead
TAB=$D/upd78312_tab_pkg.vhd
mkdir -p $W
if [ $# -gt 0 ]; then python3 $R/hdl/upd78312/tools/gen_core.py $W/plant "$@" > /dev/null; TAB=$W/plant/upd78312_tab_pkg.vhd; fi
python3 $R/hdl/upd78312/tools/phasemon.py gen $W
python3 $R/hdl/upd78312/tools/gen_maskrom.py $(python3 "$R/model/tools/cpuroot.py" irom) $W/upd78312_maskrom_pkg.vhd
cd $W
rm -f work-obj08.cf
rc=0
$G -a --std=08 -frelaxed $TAB upd78312_maskrom_pkg.vhd \
  $D/upd78312_dp.vhd $D/upd78312_seq.vhd $D/upd78312_biu.vhd \
  $D/upd78312_ic.vhd $D/upd78312_sys.vhd $D/upd78312_core.vhd \
  tb_phasemon.vhd $R/hdl/upd78312/tb/tb_core.vhd > ana.out 2>&1 || rc=$?
grep -v "hides\|^ \|^\s*\^" ana.out || true          # the warnings hidden, GHDL's own status kept
[ $rc -eq 0 ] || { echo "$(basename "$0"): ghdl -a failed (exit $rc), see ana.out"; exit 1; }
$G -e --std=08 -frelaxed tb_core
