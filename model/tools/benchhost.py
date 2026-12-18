#!/usr/bin/env python3
# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
"""The bench host: the small computer the test board's bench devices hang on (docs/upd78312/test-board.md; here a
Raspberry Pi with the scope, an
MSO-X 3014A on /dev/usbtmc0, the EPROM emulator on /dev/ttyUSB0, and an audio interface with its MIDI port, a
UMC404HD: hw:1,0, /dev/snd/midiC1D0). Every bench tool takes the host from here; the tools themselves run in the
repository and reach the devices over ssh (the scope through the relay of scope.py).

The host is the environment variable BENCH_HOST (user@host, an ssh target that logs in without a password); there is
no default: a tool that needs the bench and finds it unset ends with a message. Folders on the host, below its home
(made by `sync`):
  .             remon.py (the monitor's host side: `python3 remon.py …`)
  itest         remon.py, monwatch.py, itest.py (the instruction tests of fw/itest, the peripheral jobs of fw/periph)
  DIR           the tools in DIR/model/tools (BENCH_DIR; the default name is the variable DIR below): scope.py, gpiopulse.c (built there),
                and the EPROM emulator's loader eprom-emu.py as its vendor ships it (not part of this repository:
                EPROM_EMU_LOADER=PATH names your copy, `sync` copies it; `eprom` ends with a message without it).
                A superproject's bench tools add their files through sync's EXTRA.
It needs python3-serial and python3-numpy (Debian packages).

  benchhost.py host            print user@host (for shell scripts)
  benchhost.py sync            copy the tools listed above to the host
  benchhost.py check           sync, then test every link: packages, scope identity, emulator port, MIDI port, audio
                               device, no sound server holding the audio device
  benchhost.py eprom IMAGE     load IMAGE (27512) through the EPROM emulator; this holds the CPU in reset meanwhile
  benchhost.py ssh CMD         run CMD on the host
  benchhost.py nmi init        GPIO17 as an output, low: the transistor on the CPU's NMI pin is off (NMI high). `check`
                               does this too: after a boot of the host the GPIO is an input and the base floats
  benchhost.py nmi pulse [MS]  one falling edge on NMI (pin 17 of the CPU): low for MS milliseconds (default 1), high again
  benchhost.py pin hold | release | pulse T [GAP_US SURE_US]   the same GPIO through gpiopulse (model/tools/gpiopulse.c,
                               built on the host by `sync`): the pin low / high / a HIGH pulse of T loop turns (the GPIO
                               low; behind the BC548's storage time of about 2.5 us) and a second one of SURE_US
                               GAP_US later. The transistor's collector goes to the CPU pin under test: pin 17 (NMI) or
                               pin 20 (INTE2)
"""
import os
import subprocess
import sys

MISSING = ('the bench host is not set: export BENCH_HOST=user@host (the computer your bench devices hang on, an ssh '
           'target that logs in without a password; model/tools/benchhost.py)')
MIDI = '/dev/snd/midiC1D0'
AUDIO = 'hw:1,0'
EPROM_PORT = '/dev/ttyUSB0'
# the tools' folder on the host, below its home
DIR = os.environ.get('BENCH_DIR', 'bench')
# NMI: GPIO17 -> 2.2 k -> base of a BC548, emitter to ground, collector on CPU pin 17 (P2.0 / NMI, pull-up to 5 V on
# the board). GPIO high = NMI low. No pull-down on the base: the GPIO has to be driven (nmi_init)
NMI_GPIO = 17
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from cpuroot import WORK  # noqa: E402  build/ and the inputs: the work tree (model/tools/cpuroot.py)
# prefix for a recording command: a host with PulseAudio has to let go of the audio device (the Pi has none)
NOPULSE = '$(command -v pasuspender > /dev/null && echo "pasuspender --") '
# the EPROM emulator's loader, as its vendor ships it (third party, not part of this repository): the reader's copy,
# EPROM_EMU_LOADER=PATH (default: beside this file); copied to the host by sync, run there by eprom
LOADER = 'eprom-emu.py'
EPROM_EMU = os.environ.get('EPROM_EMU_LOADER') or os.path.join(ROOT, 'model', 'tools', LOADER)
NO_LOADER = (f'the EPROM emulator\'s loader is missing: set EPROM_EMU_LOADER=PATH to your copy of {LOADER} (its vendor\'s '
             'script, not part of this repository), then benchhost.py sync')
SYNC = [                                            # (files relative to the repository, directory on the host)
    (['fw/remon/remon.py'], ''),
    (['fw/remon/remon.py', 'fw/remon/monwatch.py', 'fw/itest/itest.py'], 'itest/'),
    (['model/tools/scope.py', 'model/tools/gpiopulse.c'], DIR + '/model/tools/'),
]


def host():
    """user@host of the bench host (BENCH_HOST, or what a tool set as HOST); ends the program when it is not set"""
    h = globals().get('HOST') or os.environ.get('BENCH_HOST')
    if not h:
        sys.exit(MISSING)
    return h


def ssh():
    return ['ssh', '-o', 'BatchMode=yes', host()]


def __getattr__(name):
    """HOST and SSH are read when a tool uses them (an import alone needs no bench host)"""
    if name == 'HOST':
        return host()
    if name == 'SSH':
        return ssh()
    raise AttributeError(name)


def run(cmd, **kw):
    """CMD in a shell on the host; keywords as subprocess.run"""
    return subprocess.run(ssh() + [cmd], **kw)


def out(cmd):
    """stdout + stderr of CMD on the host, stripped"""
    r = run(cmd, capture_output=True, text=True)
    return (r.stdout + r.stderr).strip()


def put(files, remote):
    """copy local files (one path or a list) to REMOTE, a path relative to the host's home"""
    subprocess.run(['scp', '-q', '-o', 'BatchMode=yes', *([files] if isinstance(files, str) else files),
                    f'{host()}:{remote}'], check=True)


def get(remote, local):
    subprocess.run(['scp', '-q', '-o', 'BatchMode=yes', f'{host()}:{remote}', local], check=True)


def sync(extra=()):
    """copy SYNC and EXTRA (more (files, directory) pairs: a superproject's tools) to the host; build
    gpiopulse there"""
    lists = SYNC + list(extra)
    run('mkdir -p ' + ' '.join(sorted({d for _, d in lists if d})), check=True)
    for files, d in lists:
        # a relative name: a file of this tree (SYNC), else of the work tree (the caller's EXTRA, the build products)
        put([f if os.path.isabs(f) else os.path.join(ROOT, f) if os.path.exists(os.path.join(ROOT, f))
             else os.path.join(WORK, f) for f in files], d)
    if os.path.exists(EPROM_EMU):
        put(EPROM_EMU, f'{DIR}/model/tools/{LOADER}')
    else:
        print('note: ' + NO_LOADER)
    run(f'cd {DIR}/model/tools && gcc -O2 -Wall -o gpiopulse gpiopulse.c', check=True)


GP = DIR + '/model/tools/gpiopulse'


def pin_hold():
    """the stimulus's GPIO high: the CPU pin LOW (the transistor on)"""
    return out(f'{GP} hold')


def pin_release():
    return out(f'{GP} release')


def pin_pulse(turns, gap=30.0, sure=8.0):
    """from hold: the GPIO low for TURNS turns of gpiopulse's loop (a HIGH pulse on the pin), and GAP us later for SURE
    us; ends in hold. Returns gpiopulse's line (the turns and the GPIO's low times as the host's counter saw them)"""
    return out(f'{GP} pulse {turns} {gap} {sure}')


def eprom_start(image, port=EPROM_PORT, timeout=90):
    """start loading IMAGE through the EPROM emulator; returns the Popen of the loader (stdout = its text). The CPU is
    in reset from the moment the port opens until the load ends (about 12 s)."""
    if not os.path.exists(EPROM_EMU):
        sys.exit(NO_LOADER)
    put(image, DIR + '/eprom.bin')
    return subprocess.Popen(ssh() + [f'timeout {timeout} python3 {DIR}/model/tools/{LOADER} -mem 27512 -map n '
                                     f'{DIR}/eprom.bin {port}'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True)


def eprom(image, port=EPROM_PORT, timeout=90):
    """load IMAGE through the EPROM emulator; (ok, the loader's output)"""
    p = eprom_start(image, port, timeout)
    text = p.communicate()[0]
    return 'Finished' in text, text


def nmi_init():
    return out(f'pinctrl set {NMI_GPIO} op dl && pinctrl get {NMI_GPIO}')


def nmi_pulse(ms=1.0):
    """NMI low for ms milliseconds (one falling edge, the valid one with INTM = 00H), then high"""
    return out(f'python3 -c "import subprocess, time; subprocess.run([\'pinctrl\', \'set\', \'{NMI_GPIO}\', \'op\', \'dh\']); '
               f'time.sleep({ms / 1000}); subprocess.run([\'pinctrl\', \'set\', \'{NMI_GPIO}\', \'op\', \'dl\'])" && pinctrl get {NMI_GPIO}')


def check(extra=()):
    """sync (with EXTRA, as sync), then test every link"""
    sync(extra)
    print('ok     NMI transistor off (GPIO driven low): ' + nmi_init())
    tests = [
        ('packages', 'python3 -c "import serial, numpy; print(\'pyserial\', serial.__version__, \'numpy\', numpy.__version__)"',
         'pyserial'),
        # the host's copies must run alone (an itest.py that imported the assembler's module at its head, which is not
        # on the host, failed at its first `load`)
        ('host tools', 'cd itest && python3 itest.py --help > /dev/null && python3 remon.py --help > /dev/null && echo tools-run', 'tools-run'),
        ('scope', f'python3 {DIR}/model/tools/scope.py idn --dev /dev/usbtmc0', 'MSO-X'),
        # an entry here was left by an earlier command (the queue is read, one entry per check, not cleared)
        ('scope error queue', f'python3 {DIR}/model/tools/scope.py err --dev /dev/usbtmc0', '+0,'),
        # never OPEN the emulator's port here: an open raises DTR / RTS, the emulator's controller restarts and the CPU
        # fetches FFH into the CALLT [7EH] loop (seen twice on the bench: the monitor was silent after such a check).
        # Only the device node is tested
        ('EPROM emulator port', f'test -c {EPROM_PORT} -a -r {EPROM_PORT} -a -w {EPROM_PORT} && echo {EPROM_PORT} read / write, not opened',
         'not opened'),
        ('MIDI port', f'test -r {MIDI} -a -w {MIDI} && echo {MIDI} read / write', 'read / write'),
        ('audio device', 'arecord -l | grep -i -m 1 UMC', 'UMC'),
        ('sound server', 'pgrep -l "pulseaudio|pipewire" || echo "no sound server: the audio device is free"', 'no sound server'),
    ]
    bad = 0
    for name, cmd, want in tests:
        text = out(cmd)
        ok = want in text
        bad += not ok
        print(f'{"ok    " if ok else "FAILED"} {name}: {text.splitlines()[-1] if text else "no answer"}')
    print(f'bench host {host()}: ' + ('all links answer' if not bad else f'{bad} FAILED'))
    return bad


def main():
    a = sys.argv[1:]
    if a == ['host']:
        print(host())
    elif a == ['sync']:
        sync()
    elif a == ['check']:
        sys.exit(1 if check() else 0)
    elif len(a) == 2 and a[0] == 'eprom':
        ok, text = eprom(a[1])
        print('\n'.join(text.strip().splitlines()[-2:]))
        sys.exit(0 if ok else 1)
    elif a == ['nmi', 'init']:
        print(nmi_init())
    elif a[:1] == ['pin'] and a[1:2] in (['hold'], ['release']):
        print(pin_hold() if a[1] == 'hold' else pin_release())
    elif a[:2] == ['pin', 'pulse']:
        print(pin_pulse(int(a[2]), *(float(x) for x in a[3:5])))
    elif a[:2] == ['nmi', 'pulse']:
        print(nmi_pulse(float(a[2]) if len(a) > 2 else 1.0))
    elif len(a) >= 2 and a[0] == 'ssh':
        sys.exit(run(' '.join(a[1:])).returncode)
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main()
