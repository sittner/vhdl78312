#!/bin/sh
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
# Hardware campaign (fw/itest/README.md, "Campaign"): monitor v3 through the EPROM emulator, then the result, timing,
# instruction-test and bus-trace sets in order. Each step saves its results; a step that hangs the monitor is
# followed by a monitor reload. Run from the repository root; scope, EPROM emulator and MIDI are on the bench
# host (model/tools/benchhost.py).
D=build/itest/camp
B=$(python3 model/tools/benchhost.py host) || exit 1   # scope, EPROM emulator and MIDI are on the bench host
H="ssh -o BatchMode=yes $B"
MIDI=/dev/snd/midiC1D0
reload() {
  python3 model/tools/benchhost.py eprom build/remon/remon.bin > /dev/null 2>&1
  sleep 1
  $H "cd ~/itest && python3 remon.py --dev $MIDI ping"
}
step() {   # name batches-file
  echo "== $1 $(date +%T)"
  $H "cd ~/itest && python3 itest.py run $2 --dev $MIDI -o res_$1.json > log_$1.txt 2>&1; tail -1 log_$1.txt"
  scp -q -o BatchMode=yes $B:itest/res_$1.json $D/$1_dev.json || echo "$1: no results"
  $H "cd ~/itest && python3 remon.py --dev $MIDI ping" > /dev/null 2>&1 || { echo "$1: monitor not answering, reload"; reload; }
}
scp -q -o BatchMode=yes fw/remon/remon.py fw/itest/itest.py $D/c_res_b.json $D/c_time_b.json $D/c_trace_b.json \
    $D/c_callt_b.json $D/t2_b.json $B:itest/
echo "== monitor v3 $(date +%T)"; reload
step c_res c_res_b.json
step c_time c_time_b.json
step t2 t2_b.json
echo "== bus traces $(date +%T)"
python3 model/tools/cpubus.py run $D/c_trace_b.json -o $D/trace 2>&1 | grep -c "bus cycles"
$H "cd ~/itest && python3 remon.py --dev $MIDI ping" > /dev/null 2>&1 || { echo "traces: monitor not answering, reload"; reload; }
step c_callt c_callt_b.json
$H "cd ~/itest && python3 remon.py --dev $MIDI ping" > /dev/null 2>&1 || reload
echo "== done $(date +%T)"
