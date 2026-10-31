"""Actual dedicated init assembly with private configfs and explicit OS adapters."""
import argparse
import json
import re
from pathlib import Path
import shlex
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument('--busybox', type=Path, required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
entry = root / 'tools/ufs-debug-init.sh'
assert entry.is_file(), 'Missing dedicated UFS diagnostic init'
source = entry.read_text()
cases = ('filesystem', 'restore', 'wrong-release', 'old-trial', 'rndis-failure')
for case in cases:
    with tempfile.TemporaryDirectory(prefix='shiba-ufs-init-', dir='/dev/shm') as tmp:
        p = Path(tmp)
        for path in ('dev', 'proc/self', 'sys/class/udc/11210000.usb',
                     'sys/class/net/usb0/statistics', 'sys/kernel/config/usb_gadget/shiba/functions/rndis.usb0',
                     'run', 'etc/shiba'):
            (p / path).mkdir(parents=True, exist_ok=True)
        (p / 'proc/self/stat').write_text('1 (init) S 0\n')
        (p / 'proc/uptime').write_text('20.00 0.00\n')
        (p / 'sys/class/udc/11210000.usb/state').write_text('configured\n')
        for name in ('rx_packets', 'tx_packets'): (p / 'sys/class/net/usb0/statistics' / name).write_text('1\n')
        (p / 'sys/kernel/config/usb_gadget/shiba/functions/rndis.usb0/ifname').write_text('usb0\n')
        (p / 'etc/shiba/authorized_keys').write_text('PUBLIC-TEST-FIXTURE\n')
        sshd = p / 'sshd.sh'; sshd.write_text('exit 0\n')
        code = re.sub(r'/(dev|proc|sys|run|etc|tmp)(?=/|\b)', lambda m: str(p / m.group(1)), source)
        for name in ('ram-debug-runtime', 'watchdog-runtime', 'ufs-debug-runtime'):
            code = code.replace('/lib/' + name + '.sh', str(root / 'tools' / (name + '.sh')))
        code = code.replace('/libexec/ram-debug-sshd.sh', str(sshd))
        code = code.replace('/bin/sh ', shlex.quote(str(args.busybox)) + ' sh ')
        prefix = '\n'.join(f'{key}={shlex.quote(str(value))}' for key, value in {
            'native_bb': args.busybox, 'scenario': case, 'record': p / 'events', 'fixture': p,
        }.items()) + '\n'
        restore = case == 'restore'
        trial = 'mainline-ufs-image-restore-v1' if restore else 'mainline-ram-crypto-80' if case == 'old-trial' else 'mainline-ufs-filesystem-v1'
        prefix += f'export SHIBA_DEBUG_TRIAL={shlex.quote(trial)} SHIBA_DEBUG_WATCHDOG=core_ufs1\n'
        callbacks = r'''
cycles=0
bb() {
    for arg in "$@"; do case "$arg" in "$fixture"/*) ;; /dev|/dev/*|/proc|/proc/*|/sys|/sys/*|/run|/run/*|/etc|/etc/*|/tmp|/tmp/*) return 99 ;; esac; done
    case "$1" in
        id) echo 0 ;;
        uname) if [ "$scenario" = wrong-release ]; then echo wrong; elif [ "$scenario" = restore ]; then echo 7.3.0-rc7-shiba-ufs-restore1; else echo 7.3.0-rc7-shiba-ufs-fs1; fi ;;
        mount) case "$*:$scenario" in *configfs*:rndis-failure) return 37 ;; esac ;;
        ip) printf 'ip %s\n' "$*" >>"$record" ;;
        httpd) return 0 ;;
        sleep) cycles=$((cycles+1)); [ "$cycles" -lt 2 ] || exit 0 ;;
        *) "$native_bb" "$@" ;;
    esac
}
emit() { printf '%s\n' "$*" >>"$record"; }
ufs_restore_prepare() { printf 'restore.prepare\n' >>"$record"; }
watchdog_begin() {
    [ "$netif" = usb0 ] || exit 91
    printf 'wd.begin\n' >>"$record"
    wdt_owned=1; wdt_feeding=1
}
watchdog_tick() { printf 'wd.tick\n' >>"$record"; }
ufs_runtime_init() {
    [ "$wdt_owned:$wdt_feeding" = 1:1 ] || exit 92
    printf 'ufs.init\n' >>"$record"; ufs_worker_pid=12345
}
ufs_runtime_tick() { printf 'ufs.tick\n' >>"$record"; }
start_host_probe() { printf 'probe\n' >>"$record"; }
snapshot_process() { :; }
'''
        anchor = 'if ! ufs_debug_main "$@"; then'
        assert code.count(anchor) == 1, 'Init test adapter entry moved'
        code = code.replace(anchor, callbacks + '\n' + anchor)
        r = subprocess.run([str(args.busybox), 'sh', '-c', prefix + code], capture_output=True, text=True, timeout=10)
        assert r.returncode == 0, (case, r.returncode, r.stdout, r.stderr)
        events = (p / 'events').read_text().splitlines()
        good = case in ('filesystem', 'restore')
        assert ('wd.begin' in events) == good and ('ufs.init' in events) == good, (case, events, r.stderr)
        if good:
            ssh = next(i for i, line in enumerate(events) if 'SHIBA_DEBUG_SSH_STARTED' in line)
            assert ssh < events.index('wd.begin') < events.index('ufs.init') < events.index('wd.tick') < events.index('ufs.tick'), events
            assert events.count('wd.begin') == 1 and events.count('ufs.init') == 1 and events.count('wd.tick') == 2
            assert ('restore.prepare' in events) == restore
            assert 'probe' in events
        else:
            assert any('SHIBA_UFS_INIT_ERROR' in line for line in events), (case, events)
print(json.dumps({'cases': len(cases), 'actual_init_assembly': True,
                  'scope': 'private configfs/files, model mount/network/watchdog/process boundaries; no device or network action'}))
