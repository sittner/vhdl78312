#!/bin/sh
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
# One set of fw/itest/bench.py on the test board (docs/upd78312/test-board.md): generate, pack, dry run in the emulator, captures (probe set w16 = w15 +
# /RESET on D11, or WIRING=w15; probe
# check per capture), comparison. Run from the repository root (the devices are on the bench host, model/tools/benchhost.py); needs the monitor EPROM (reloaded through the
# EPROM emulator when it does not answer). Usage: fw/itest/bench.sh <set> [first [count]]
# WIRING=w17: with A8 / A9 / A12 / A13 on D12-D15 and ALE / A8 on CH1 / CH3 (cpubus.py). A set that has captures is
# never written over (cpubus.py and bench.py refuse): to take a set again, give it a new name in bench.py (q18r = q18).
S=$1
D=build/itest/bq
B=$(python3 model/tools/benchhost.py host) || exit 1   # scope, EPROM emulator and MIDI are on the bench host
H="ssh -o BatchMode=yes $B"
MIDI=/dev/snd/midiC1D0
O=$D/$S
mkdir -p $O
# ITEST_BENCH: another generator of the set (one outside this repository, with the same arguments)
python3 ${ITEST_BENCH:-fw/itest/bench.py} build/itest/tests2.json $D $S || exit 1
python3 fw/itest/itest.py pack $D/${S}_trace.json -o $D/${S}_trace_b.json || exit 1
# NODRY=1: the dry run is left out (to resume a set whose dry run passed and whose captures were interrupted)
[ "$NODRY" = 1 ] || {
echo "== emulator dry run"
# (the system emulator, $SYS_EMU of model/tools/cpuroot.py, built from its source first: a stale build once ran the
# q56 / q57 dry runs without a newer option)
: "${SYS_EMU:?set SYS_EMU to the system emulator's binary (model/tools/cpuroot.py)}"
make -s "${SYS_EMU#$PWD/}" > /dev/null 2>&1 || { echo "the system emulator $SYS_EMU does not build"; exit 1; }
python3 fw/itest/itest.py run $D/${S}_trace_b.json --emu -o $D/${S}_emu.json > $D/${S}_emu.log 2>&1 || { tail -3 $D/${S}_emu.log; echo "the emulator does not run this set: not sent to the chip"; exit 1; }
tail -1 $D/${S}_emu.log
}
[ "$DRY" = 1 ] && exit 0
scp -q -o BatchMode=yes fw/remon/remon.py fw/itest/itest.py $D/${S}_trace_b.json $B:itest/
$H "cd ~/itest && python3 remon.py --dev $MIDI ping" > /dev/null 2>&1 || {
  echo "monitor not answering, reload"
  python3 model/tools/benchhost.py eprom build/remon/remon.bin > /dev/null 2>&1
  sleep 2; $H "cd ~/itest && python3 remon.py --dev $MIDI ping"; }
echo "== captures"
python3 model/tools/cpubus.py run $D/${S}_trace_b.json --wiring ${WIRING:-w16} --first ${2:-0} --count ${3:-100000} -o $O 2>&1 | tee -a ${O}_capture.log | grep -v "probe check OK" 
grep -c "probe check OK" ${O}_capture.log
