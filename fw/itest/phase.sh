#!/bin/sh
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
# Counter-unit phase test (fw/itest/phase.py): monitor v3 through the EPROM emulator, timer set, then the bus traces
# (probe set w15 of model/tools/cpubus.py). Run from the repository root; the devices are on the bench host
# (model/tools/benchhost.py).
D=build/itest/phase
B=$(python3 model/tools/benchhost.py host) || exit 1   # scope, EPROM emulator and MIDI are on the bench host
H="ssh -o BatchMode=yes $B"
MIDI=/dev/snd/midiC1D0
reload() {
  python3 model/tools/benchhost.py eprom build/remon/remon.bin > /dev/null 2>&1
  sleep 2
  $H "cd ~/itest && python3 remon.py --dev $MIDI ping"
}
scp -q -o BatchMode=yes fw/remon/remon.py fw/itest/itest.py $D/p_time_b.json $D/p_trace_b.json $B:itest/
echo "== monitor $(date +%T)"; reload
echo "== timer $(date +%T)"
$H "cd ~/itest && python3 itest.py run p_time_b.json --dev $MIDI -o res_p_time.json > log_p_time.txt 2>&1; tail -1 log_p_time.txt"
scp -q -o BatchMode=yes $B:itest/res_p_time.json $D/p_time_dev.json || echo "timer: no results"
$H "cd ~/itest && python3 remon.py --dev $MIDI ping" > /dev/null 2>&1 || { echo "monitor not answering, reload"; reload; }
echo "== bus traces $(date +%T)"
python3 model/tools/cpubus.py run $D/p_trace_b.json --wiring w15 -o $D/trace 2>&1 | tail -3
echo "== done $(date +%T)"
