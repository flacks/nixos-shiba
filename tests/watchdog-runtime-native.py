"""Real shell library as native PID1, with harmless modeled device responses.

Root/aarch64 only. Every case gets private mount/net/PID namespaces. No real
watchdog/phone is opened; /dev/null, /dev/full and no-controlling-tty model I/O.
"""
from pathlib import Path
import json
import os
import platform
import re
import shlex
import subprocess
import sys
import tempfile

library = Path(sys.argv[1]); busybox = Path(sys.argv[2]); init = Path(sys.argv[3])
assert library.is_file(), 'PID1 watchdog library is missing'
step = re.search(r'watchdog_runtime_step\(\) \{.*?\n\}', init.read_text(), re.S)
assert step, 'Actual init watchdog dispatcher is missing'
assert os.geteuid() == 0 and platform.machine() == 'aarch64'
assert busybox.is_file()
assert os.getsid(0) == os.getpid() and os.getpgrp() == os.getpid(), 'Run under the owned native supervisor session'
checks = []

with tempfile.TemporaryDirectory(prefix='shiba-watchdog-native-', dir='/dev/shm') as temporary:
    root = Path(temporary)

    def case(name, body, updates=None, device=(1, 3), regular_device=False):
        directory = root / name; directory.mkdir(mode=0o700)
        sysfs = directory / 'sys'; sysfs.mkdir()
        for key, value in dict(identity='S3C2410 Watchdog', nowayout='1', timeout='60',
                              timeleft='60', state='active', dev=f'{device[0]}:{device[1]}').items():
            (sysfs / key).write_text(value + '\n')
        node = sysfs / 'device/of_node'; node.mkdir(parents=True)
        (node / 'compatible').write_bytes(b'google,zuma-wdt\0')
        driver = directory / 'driver/s3c2410-wdt'; driver.mkdir(parents=True)
        (sysfs / 'device/driver').symlink_to(driver)
        for key, value in (updates or {}).items():
            if value is None: (sysfs / key).unlink()
            else: (sysfs / key).write_text(value + '\n')
        devdir = directory / 'dev'; devdir.mkdir()
        dev = devdir / 'watchdog0'
        script = directory / 'case.sh'
        script.write_text(f'''set -eu
bb() {{ {shlex.quote(str(busybox))} "$@"; }}
emit() {{ echo "$*" >>{shlex.quote(str(directory/'markers'))}; }}
# /dev/shm is nodev on the builder. Enable devices only on this private mount;
# never remount the builder's shared-memory filesystem or touch its /dev.
bb mount -t tmpfs -o mode=0700 tmpfs {shlex.quote(str(devdir))}
{'bb touch ' + shlex.quote(str(dev)) if regular_device else 'bb mknod ' + shlex.quote(str(dev)) + f' c {device[0]} {device[1]}'}
. {shlex.quote(str(library))}
{step.group()}
sys={shlex.quote(str(sysfs))}
dev={shlex.quote(str(dev))}
run={shlex.quote(str(directory/'run'))}
test "$$" = 1
test ! -e /proc/1/fd/3
clock={shlex.quote(str(directory/'uptime'))}
command printf '0.00 0.00\\n' >"$clock"
bb mount --bind "$clock" /proc/uptime
begin() {{ command printf '%s 0.00\\n' "$4" >"$clock"; watchdog_begin "$@"; }}
tick() {{ command printf '%s 0.00\\n' "${{2:-$1}}" >"$clock"; watchdog_tick "$1"; }}
observe() {{ command printf '%s 0.00\\n' "$1" >"$clock"; watchdog_observe_after_stop; }}
model_writes=0
model_reload=1
model_value=60
# Model the hardware response only after the real ash builtin writes to the
# harmless character node. Other printf calls retain their real behavior.
printf() {{
    if [ "$#" = 2 ] && [ "$1" = '%s' ] && [ "$2" = '.' ]; then
        command printf "$@" || return 1
        model_writes=$((model_writes + 1))
        if [ "$model_reload" = 1 ]; then command printf '%s\\n' "$model_value" >"$sys/timeleft"; fi
    else
        command printf "$@"
    fi
}}
{body}
# Builtin read avoids creating a child just to inspect the children list.
children=
IFS= read -r children </proc/1/task/1/children || :
test -z "$children"
''')
        command = ['unshare', '--mount', '--net', '--pid', '--fork', '--mount-proc',
                   '--propagation', 'private', '--kill-child', str(busybox), 'sh', str(script)]
        # Stay in the owned supervisor group; setsid here would escape its
        # timeout cleanup. The supervisor's new session already has no TTY.
        result = subprocess.run(command, capture_output=True, text=True, timeout=8)
        assert result.returncode == 0, (name, result.returncode, result.stdout, result.stderr,
                                       (directory/'markers').read_text() if (directory/'markers').exists() else '')
        checks.append(name)

    case('owner-and-regression', '''
begin "$sys" "$dev" "$run" 0.00
test "$wdt_owned" = 1 && test -e /proc/1/fd/3
tick 1.00
command printf '55\n' >"$sys/timeleft"
tick 6.00
test "$model_writes" = 2 && test "$wdt_feeds" = 2
test "$(bb readlink /proc/1/fd/3)" = "$dev"
if tick 5.99; then exit 90; fi
test "$model_writes" = 2 && test "$wdt_feeding" = 0 && test "$wdt_owned" = 1
test -e /proc/1/fd/3
bb grep -qx 'feeding=0' "$run/status"
bb grep -qx 'owner_pid=1' "$run/status"
''')
    case('deadline', '''
begin "$sys" "$dev" "$run" 5.00
tick 904.99
if tick 905.00; then exit 90; fi
test "$model_writes" = 1 && test "$wdt_feeding" = 0 && test -e /proc/1/fd/3
bb grep -qx 'reason=deadline' "$run/status"
''')
    case('fresh-deadline-before-feed', '''
begin "$sys" "$dev" "$run" 0.00
if tick 899.99 900.00; then exit 90; fi
test "$model_writes" = 0 && test "$wdt_feeding" = 0 && test -e /proc/1/fd/3
bb grep -qx 'reason=deadline' "$run/status"
''')
    case('dispatcher-crosses-fresh-deadline', '''
begin "$sys" "$dev" "$run" 0.00
watchdog_mode=core79
command printf '900.00 0.00\n' >"$clock"
watchdog_runtime_step 899.99
test "$wdt_reason" = deadline && test "$wdt_observation_failed" = 0
test "$wdt_observation_count" = 1
command printf '905.00 0.00\n' >"$clock"
watchdog_runtime_step 905.00
test "$wdt_observation_failed" = 0 && test "$wdt_observation_count" = 2
test "$model_writes" = 0 && test "$wdt_feeding" = 0 && test -e /proc/1/fd/3
test "$(bb grep -c '^SHIBA_WATCHDOG_OBSERVE ' "${run%/run}/markers")" = 2
''')
    case('post-stop-observation', '''
begin "$sys" "$dev" "$run" 0.00
tick 895.00
if tick 900.00; then exit 90; fi
command printf '55\n' >"$sys/timeleft"
observe 901.00
command printf '0\n' >"$sys/timeleft"
observe 906.00
test "$model_writes" = 1 && test "$wdt_feeding" = 0 && test -e /proc/1/fd/3
bb grep -q 'SHIBA_WATCHDOG_OBSERVE .*timeleft=0' "${run%/run}/markers"
bb grep -qx 'reason=deadline' "$run/status"
''')
    case('post-stop-observation-limit', '''
begin "$sys" "$dev" "$run" 0.00
if tick 900.00; then exit 90; fi
i=0
while [ "$i" -lt 36 ]; do observe 901.00; i=$((i+1)); done
bb rm "$sys/timeleft"
if observe 906.00; then exit 90; fi
test "$wdt_observation_count" = 36 && test "$model_writes" = 0 && test -e /proc/1/fd/3
test "$(bb grep -c '^SHIBA_WATCHDOG_OBSERVE ' "${run%/run}/markers")" = 36
test "$(bb grep -c '^SHIBA_WATCHDOG_OBSERVE_ERROR ' "${run%/run}/markers" || :)" = 0
''')
    case('observation-requires-deadline-stop', '''
begin "$sys" "$dev" "$run" 0.00
if observe 5.00; then exit 90; fi
if watchdog_stop other; then exit 90; fi
if observe 901.00; then exit 90; fi
test "$wdt_observation_count" = 0 && test "$model_writes" = 0 && test -e /proc/1/fd/3
''')
    case('subshell-cannot-observe', '''
begin "$sys" "$dev" "$run" 0.00
if tick 900.00; then exit 90; fi
if ( observe 901.00 ); then exit 90; fi
test "$wdt_observation_count" = 0 && test "$model_writes" = 0 && test -e /proc/1/fd/3
test "$(bb grep -c '^SHIBA_WATCHDOG_OBSERVE ' "${run%/run}/markers" || :)" = 0
''')
    case('observation-read-failure-latches', '''
begin "$sys" "$dev" "$run" 0.00
if tick 900.00; then exit 90; fi
bb rm "$sys/timeleft"
if observe 901.00; then exit 90; fi
command printf '0\n' >"$sys/timeleft"
if observe 906.00; then exit 90; fi
test "$wdt_observation_failed" = 1 && test "$wdt_observation_count" = 1
test "$model_writes" = 0 && test -e /proc/1/fd/3
''')
    case('observation-class-failure-latches', '''
begin "$sys" "$dev" "$run" 0.00
if tick 900.00; then exit 90; fi
command printf 'inactive\n' >"$sys/state"
if observe 901.00; then exit 90; fi
test "$wdt_observation_failed" = 1 && test "$model_writes" = 0 && test -e /proc/1/fd/3
''')
    case('observation-emit-failure-latches', '''
begin "$sys" "$dev" "$run" 0.00
if tick 900.00; then exit 90; fi
emit() { return 1; }
if observe 901.00; then exit 90; fi
if observe 906.00; then exit 90; fi
test "$wdt_observation_failed" = 1 && test "$wdt_observation_count" = 1
test "$model_writes" = 0 && test -e /proc/1/fd/3
''')
    case('observation-regression-latches', '''
begin "$sys" "$dev" "$run" 0.00
if tick 900.00; then exit 90; fi
observe 906.00
if observe 905.99; then exit 90; fi
test "$wdt_observation_failed" = 1 && test "$model_writes" = 0 && test -e /proc/1/fd/3
''')
    for n, value in enumerate(['bad', '055', '61', '-1', '1000']):
        case(f'observation-bad-value-{n}', f'''
begin "$sys" "$dev" "$run" 0.00
if tick 900.00; then exit 90; fi
command printf '%s\\n' {shlex.quote(value)} >"$sys/timeleft"
if observe 901.00; then exit 90; fi
test "$wdt_observation_failed" = 1 && test "$model_writes" = 0 && test -e /proc/1/fd/3
''')
    case('caller-state', '''
saved_ifs=$IFS
trial=mainline-ufs-read-only-71
count=17
netif=usb0
begin "$sys" "$dev" "$run" 0.00
test "$IFS" = "$saved_ifs" && test "$trial" = mainline-ufs-read-only-71
test "$count" = 17 && test "$netif" = usb0
tick 5.00
test "$IFS" = "$saved_ifs" && test "$count" = 17
''')
    case('subshell-cannot-own', '''
if ( begin "$sys" "$dev" "$run" 0.00 ); then exit 90; fi
test ! -e /proc/1/fd/3 && test "$model_writes" = 0
''')
    case('subshell-cannot-feed', '''
begin "$sys" "$dev" "$run" 0.00
if ( tick 5.00 ); then exit 90; fi
test "$model_writes" = 0 && test -e /proc/1/fd/3
bb grep -qx 'feeds=0' "$run/status"
''')
    case('subshell-cannot-stop', '''
begin "$sys" "$dev" "$run" 0.00
if ( watchdog_stop child ); then exit 90; fi
bb grep -qx 'feeding=1' "$run/status"
test -e /proc/1/fd/3
''')
    case('coarse-timeleft', '''
begin "$sys" "$dev" "$run" 0.00
model_value=59
tick 0.01
test "$model_writes" = 1 && test "$wdt_feeding" = 1
''')
    for before, after in [(59, 58), (59, 55), (60, 55)]:
        case(f'falling-readback-{before}-{after}', f'''
begin "$sys" "$dev" "$run" 0.00
command printf '{before}\\n' >"$sys/timeleft"
model_value={after}
if tick 5.00; then exit 90; fi
test "$model_writes" = 1 && test "$wdt_feeding" = 0 && test -e /proc/1/fd/3
bb grep -qx 'reason=readback' "$run/status"
''')
    case('occupied-fd', '''
command exec 3>"$run-occupied"
if begin "$sys" "$dev" "$run" 0.00; then exit 90; fi
test "$wdt_owned" = 0 && test "$(bb readlink /proc/1/fd/3)" = "$run-occupied"
test "$model_writes" = 0
''')
    case('failed-open-marker', '''
emit() { return 1; }
if begin "$sys" "$dev" "$run" 0.00; then exit 90; fi
test "$wdt_feeding" = 0 && test -e /proc/1/fd/3
if tick 5.00; then exit 90; fi
test "$model_writes" = 0
bb grep -qx 'reason=emit' "$run/status"
''')
    case('failed-feed-marker', '''
begin "$sys" "$dev" "$run" 0.00
emit() { return 1; }
if tick 5.00; then exit 90; fi
test "$wdt_feeding" = 0 && test -e /proc/1/fd/3
if tick 10.00; then exit 90; fi
test "$model_writes" = 1
bb grep -qx 'reason=emit' "$run/status"
''')
    for key, value in [('identity', 'other'), ('nowayout', '0'), ('timeout', '30'),
                       ('dev', '1:7'), ('timeleft', None)]:
        case('preflight-' + key, '''
if begin "$sys" "$dev" "$run" 0.00; then exit 90; fi
test "$model_writes" = 0 && test "$wdt_owned" = 0
test ! -e /proc/1/fd/3
''', {key: value})
    case('regular-device', '''
if begin "$sys" "$dev" "$run" 0.00; then exit 90; fi
test "$wdt_owned" = 0 && test ! -e /proc/1/fd/3
''', regular_device=True)
    case('nonfatal-open', '''
if begin "$sys" "$dev" "$run" 0.00; then exit 90; fi
test "$wdt_owned" = 0 && test ! -e /proc/1/fd/3
test "$$" = 1
''', device=(5, 0))
    case('post-open-state', '''
if begin "$sys" "$dev" "$run" 0.00; then exit 90; fi
test "$wdt_owned" = 1 && test "$wdt_feeding" = 0 && test -e /proc/1/fd/3
test "$model_writes" = 0
''', {'state': 'inactive'})
    case('post-open-timeleft', '''
if begin "$sys" "$dev" "$run" 0.00; then exit 90; fi
test "$wdt_owned" = 1 && test "$wdt_feeding" = 0 && test -e /proc/1/fd/3
''', {'timeleft': '12'})
    case('failed-write', '''
begin "$sys" "$dev" "$run" 0.00
if tick 5.00; then exit 90; fi
test "$model_writes" = 0 && test "$wdt_feeding" = 0 && test -e /proc/1/fd/3
bb grep -qx 'reason=write' "$run/status"
''', device=(1, 7))
    case('failed-reload-observation', '''
begin "$sys" "$dev" "$run" 0.00
command printf '55\n' >"$sys/timeleft"
model_reload=0
if tick 5.00; then exit 90; fi
test "$model_writes" = 1 && test "$wdt_feeding" = 0 && test -e /proc/1/fd/3
bb grep -qx 'reason=readback' "$run/status"
''')
    case('second-begin', '''
begin "$sys" "$dev" "$run" 0.00
if begin "$sys" "$dev" "$run" 10.00; then exit 90; fi
test "$wdt_owned" = 1 && test "$wdt_feeding" = 0 && test -e /proc/1/fd/3
test "$model_writes" = 0
''')
    for n, value in enumerate(['bad', '-1.00', '1.2', '1..00', '01.00', '1.000', '0.99']):
        case(f'bad-time-{n}', f'''
begin "$sys" "$dev" "$run" 1.00
if tick {shlex.quote(value)}; then exit 90; fi
test "$model_writes" = 0 && test "$wdt_feeding" = 0 && test -e /proc/1/fd/3
''')
    for n, value in enumerate(['0', '61', '055', 'bad']):
        case(f'bad-timeleft-{n}', f'''
begin "$sys" "$dev" "$run" 0.00
command printf '%s\\n' {shlex.quote(value)} >"$sys/timeleft"
if tick 5.00; then exit 90; fi
test "$model_writes" = 0 && test "$wdt_feeding" = 0 && test -e /proc/1/fd/3
''')
print(json.dumps({'accepted': True, 'checks': checks, 'count': len(checks),
                  'scope': 'actual native packed ash PID1/FD behavior; modeled watchdog class/device responses'}, indent=2))
