"""Actual fixed-profile gate and tmpfs preparation with private mount adapters."""
import argparse
import json
from pathlib import Path
import shlex
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument('--busybox', type=Path, required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
source = (root / 'tools/ufs-debug-runtime.sh').read_text()
profiles = (
    ('core_ufs1', 'mainline-ufs-filesystem-v1', '1', '7.3.0-rc7-shiba-ufs-fs1', True),
    ('core_ufs1', 'mainline-ufs-image-restore-v1', '1', '7.3.0-rc7-shiba-ufs-restore1', True),
    ('', 'mainline-ufs-filesystem-v1', '1', '7.3.0-rc7-shiba-ufs-fs1', False),
    ('core80', 'mainline-ufs-filesystem-v1', '1', '7.3.0-rc7-shiba-ufs-fs1', False),
    ('core_ufs1', 'mainline-ram-crypto-80', '1', '7.3.0-rc7-shiba-crypto-ram1', False),
    ('core_ufs1', 'mainline-ufs-filesystem-v1', '2', '7.3.0-rc7-shiba-ufs-fs1', False),
    ('core_ufs1', 'mainline-ufs-filesystem-v1', '1', '7.3.0-rc7-shiba-ufs-restore1', False),
    ('core_ufs1', 'mainline-ufs-image-restore-v1', '1', '7.3.0-rc7-shiba-ufs-fs1', False),
)
for mode, trial, pid, release, expected in profiles:
    command = source + '\nufs_debug_profile_allowed ' + ' '.join(map(shlex.quote, (mode, trial, pid, release)))
    r = subprocess.run([str(args.busybox), 'sh', '-c', command], capture_output=True, text=True)
    assert (r.returncode == 0) == expected, (mode, trial, pid, release, r.returncode, r.stderr)

cases = ('success', 'existing', 'wrong-fs', 'mount-failure', 'nonroot')
for case in cases:
    with tempfile.TemporaryDirectory(prefix='shiba-ufs-prepare-', dir='/dev/shm') as tmp:
        p = Path(tmp); run = p / 'run'; fixture_home = run / 'ufs-image-restore'; proc = p / 'proc/self'
        run.mkdir(); proc.mkdir(parents=True); (proc / 'mountinfo').write_text('')
        if case == 'existing': fixture_home.mkdir()
        code = source.replace('/run', str(run)).replace('/proc/', str(p / 'proc') + '/')
        prefix = '\n'.join(f'{key}={shlex.quote(str(value))}' for key, value in {
            'native_bb': args.busybox, 'scenario': case, 'run': run, 'fixture_home': fixture_home,
            'mountinfo': proc / 'mountinfo', 'record': p / 'calls',
        }.items()) + '\n'
        harness = r'''
set -u
umask 077
bb() {
    for arg in "$@"; do case "$arg" in /run|/run/*|/proc|/proc/*|/sys|/sys/*) return 99 ;; esac; done
    if [ "$1 $2" = 'id -u' ]; then [ "$scenario" = nonroot ] && echo 1000 || echo 0; return; fi
    if [ "$1" = stat ] && [ "$2" = -c ] && [ "$3" = '%u:%a' ]; then
        value=$("$native_bb" "$@"); printf '0:%s\n' "${value#*:}"; return
    fi
    if [ "$1" = stat ] && [ "$2" = -f ] && [ "$scenario" = wrong-fs ]; then echo ef53; return; fi
    if [ "$1" = mount ]; then
        printf 'mount\n' >>"$record"
        [ "$*" = "mount -t tmpfs -o size=128m,mode=0700,nodev,nosuid,noexec tmpfs $fixture_home" ] || exit 91
        [ "$scenario" != mount-failure ] || return 37
        printf '66 60 0:111 / %s rw - tmpfs tmpfs rw\n' "$fixture_home" >"$mountinfo"
        return
    fi
    "$native_bb" "$@"
}
SOURCE
trial=mainline-ufs-image-restore-v1
if ufs_restore_prepare; then status=0; else status=$?; fi
printf '%s\n' "$status"
'''
        r = subprocess.run([str(args.busybox), 'sh', '-c', prefix + harness.replace('SOURCE', code)], capture_output=True, text=True)
        assert r.returncode == 0 and (r.stdout.strip() == '0') == (case == 'success'), (case, r.stdout, r.stderr)
        called = (p / 'calls').exists()
        assert called == (case in ('success', 'mount-failure')), case
        if case == 'success': assert fixture_home.stat().st_mode & 0o777 == 0o700
print(json.dumps({'profile_cases': len(profiles), 'prepare_cases': len(cases),
                  'scope': 'actual shell; UID and mount syscall adapted, real private tmpfs metadata'}))
