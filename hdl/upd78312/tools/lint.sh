#!/bin/sh
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
# the lint of the RTL (make check-hdl-cpu-lint; README 2.17): GHDL's analysis, then its synthesis of the whole chip in
# both settings of MANUAL_ONLY, with every warning on and an error; then Verilator on the netlist the synthesis wrote.
# The analysis finds an incomplete sensitivity list, the synthesis a latch, an undriven signal, a signal with two
# drivers and unequal widths, Verilator a combinational loop (GHDL 5.0.1 has -Wlogic-loop but reports none).
#   RTL = another RTL directory (the planted faults); GHDL = the simulator (default: ghdl)
# Off, each for a reason:
#   hide                 a function's argument has the name of the port it is called with (upd78312_seq: form, bcond)
#   unhandled-attribute  rom_style and keep_hierarchy are for Vivado; GHDL does not know them
#   Verilator's DECLFILENAME, VARHIDDEN, PINCONNECTEMPTY, UNUSEDSIGNAL: they judge the form of the netlist GHDL
#   writes (one file, its own names, whole buses into every unit), not the RTL
set -e
R=$(cd "$(dirname "$0")/../../.." && pwd)
WK=$(python3 "$R/model/tools/cpuroot.py" work)
W=$WK/build/hdl/lint
D=$(cd "${RTL:-$R/hdl/upd78312/rtl}" && pwd)
G=${GHDL:-ghdl}
O="--std=08 -frelaxed -Wall -Werror -Wno-hide -Wno-unhandled-attribute"
V="--lint-only -Wall -Wno-DECLFILENAME -Wno-VARHIDDEN -Wno-PINCONNECTEMPTY -Wno-UNUSEDSIGNAL"
command -v verilator > /dev/null || { echo "lint: FAIL: verilator is not installed (README.md \"What to bring\")"; exit 1; }
mkdir -p "$W"
cd "$W"
rm -f work-obj08.cf
L=
for u in tab_pkg dp seq biu ic sys core periph_pkg serial ports mcu extint tbase timer count adc chip; do
  L="$L $D/upd78312_$u.vhd"
done
n=$(ls "$D"/*.vhd | wc -l)
[ "$n" -eq "$(echo $L | wc -w)" ] || { echo "lint: FAIL: $D holds $n .vhd files, the list in lint.sh $(echo $L | wc -w)"; exit 1; }
run() { # WHAT COMMAND...: its output only when it fails ("found ROM / RAM" notes are no finding)
  what=$1; shift; rc=0
  "$@" > lint.out 2>&1 || rc=$?
  if [ $rc -ne 0 ]; then
    grep -A2 -E 'error|warning|raised|^%(Error|Warning)' lint.out || cat lint.out
    echo "lint: FAIL: $what (exit $rc; $W/lint.out)"; exit 1
  fi
}
run "analysis" $G -a $O $L
for m in false true; do
  run "synthesis of upd78312_chip, MANUAL_ONLY = $m" \
    sh -c '"$@" > chip.v' sh $G --synth $O --out=verilog -gMANUAL_ONLY=$m upd78312_chip
  run "Verilator on the netlist, MANUAL_ONLY = $m" verilator $V --top-module upd78312_chip chip.v
done
echo "lint: $n files analysed, upd78312_chip synthesised in both settings: no warning; PASS"
