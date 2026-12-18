#!/bin/sh
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
# Every test must run to the harness's done: the EPROM images on the emulator never leave the image and end in the idle
# loop. Run before tests go to the chip (a wild jump there can take the monitor down).
set -e
T=${1:-build/itest/tests.json}; PER=${2:-250}
N=$(python3 -c "import json; print(len(json.load(open('$T'))['tests']))")
i=0; fail=0
IROM=$(python3 model/tools/cpuroot.py irom)          # the internal ROM image: the test ROM (model/tools/cpuroot.py)
EMU=$(python3 model/tools/cpuroot.py emu)            # the system emulator ($SYS_EMU, model/tools/cpuroot.py)
while [ $i -lt $N ]; do
  b=build/itest/chk_$i
  python3 fw/itest/itest.py eprom $T --first $i --count $PER -o $b.bin > /dev/null
  "$EMU" --irom "$IROM" --eprom $b.bin --steps 400000 --trace $b.emu > /dev/null 2>&1 || true
  end=$(grep "dend:" $b.lst | head -1 | sed 's/.*\/\([0-9A-F]*\) .*/\1/')
  python3 - $b.emu $end <<'P' || fail=1
import sys
end = int(sys.argv[2], 16)
for l in open(sys.argv[1]):
    pc = int(l.split()[1], 16)
    if pc == 0x2022:
        sys.exit(0)
    if not (0x2000 <= pc < end) and pc >= 0x2000:              # the internal ROM's reset path, then the image
        print('left the image:', l.rstrip()); sys.exit(1)
print('no idle loop'); sys.exit(1)
P
  i=$((i + PER))
done
[ $fail = 0 ] && echo "all $N tests run to the end"
exit $fail
