"""Actual PID1 handoff with private metadata/process adapters and a real C receipt."""
import argparse
import json
from pathlib import Path
import shlex
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument('--busybox', type=Path, required=True)
parser.add_argument('--openssl-dev', type=Path)
parser.add_argument('--openssl-lib', type=Path)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
library = root / 'tools/ufs-debug-runtime.sh'
assert library.is_file(), 'Missing PID1 UFS one-shot handoff'
source = library.read_text()
flags = ['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-O2']
if args.openssl_dev:
    flags += ['-I' + str(args.openssl_dev / 'include')]
if args.openssl_lib:
    flags += ['-L' + str(args.openssl_lib / 'lib'), '-Wl,-rpath,' + str(args.openssl_lib / 'lib')]
with tempfile.TemporaryDirectory(prefix='shiba-ufs-handoff-tools-') as tmp:
    producer = Path(tmp) / 'produce'
    subprocess.run(flags + [str(root / 'tests/ufs-image-receive-fixture.c'),
                           str(root / 'tools/shiba-ufs-receive-core.c'), '-lcrypto', '-o', str(producer)], check=True)
    cases = ('filesystem', 'restore-wait', 'bad-marker', 'bad-mode', 'short-original',
             'symlink-original', 'bad-directory', 'not-owner', 'not-feeding', 'not-owned', 'exec-failure')
    for case in cases:
        with tempfile.TemporaryDirectory(prefix='shiba-ufs-handoff-', dir='/dev/shm') as fixture:
            p = Path(fixture); run = p / 'run'; fixture_home = run / 'ufs-image-restore'; proc = p / 'proc/self'
            fixture_home.mkdir(parents=True, mode=0o700); fixture_home.chmod(0o700); proc.mkdir(parents=True)
            (proc / 'mountinfo').write_text(f'66 60 0:111 / {fixture_home} rw - tmpfs tmpfs rw\n')
            if case != 'filesystem':
                subprocess.run([str(producer), str(fixture_home)], check=True)
            if case == 'bad-marker': (fixture_home / 'ready').chmod(0o600); (fixture_home / 'ready').write_bytes(b'X' * 27 + b'\n'); (fixture_home / 'ready').chmod(0o400)
            if case == 'bad-mode': (fixture_home / 'ready').chmod(0o600)
            if case == 'short-original': (fixture_home / 'boot-a.original').chmod(0o600); (fixture_home / 'boot-a.original').write_bytes(b'short'); (fixture_home / 'boot-a.original').chmod(0o400)
            if case == 'symlink-original': (fixture_home / 'boot-a.original').rename(fixture_home / 'foreign'); (fixture_home / 'boot-a.original').symlink_to(fixture_home / 'foreign')
            if case == 'bad-directory': fixture_home.chmod(0o755)
            fake = p / 'worker.sh'
            fake.write_text('test "$("$native_bb" readlink /proc/self/fd/3)" != "$capability" || exit 91\nprintf "started\\n" >>"$record"\n')
            capability = p / 'watchdog-capability'; capability.touch()
            code = source.replace('/run', str(run)).replace('/proc/', str(p / 'proc') + '/')
            code = code.replace('/libexec/ufs-filesystem-worker.sh', str(fake))
            restore_command = shlex.quote(str(p / 'missing')) if case == 'exec-failure' else shlex.quote(str(args.busybox)) + ' sh ' + shlex.quote(str(fake))
            code = code.replace('/bin/shiba-ufs-image-restore', restore_command)
            code = code.replace('/bin/sh ', shlex.quote(str(args.busybox)) + ' sh ')
            prefix = '\n'.join(f'{key}={shlex.quote(str(value))}' for key, value in {
                'native_bb': args.busybox, 'scenario': case, 'fixture_home': fixture_home,
                'record': p / 'record', 'capability': capability,
            }.items()) + '\n'
            harness = r'''
set -u
export native_bb record capability
bb() {
    for arg in "$@"; do case "$arg" in /run|/run/*|/proc|/proc/*|/sys|/sys/*) printf 'unadapted host metadata: %s\n' "$arg" >&2; return 99 ;; esac; done
    if [ "$1" = stat ] && [ "${2:-}" = -c ]; then
        value=$("$native_bb" "$@") || return
        case "$3" in '%u:%a'|'%u:%a:%h:%s') printf '0:%s\n' "${value#*:}"; return ;; esac
    fi
    "$native_bb" "$@"
}
emit() { :; }
watchdog_is_owner() { [ "$scenario" != not-owner ]; }
watchdog_mode=core_ufs1
trial=mainline-ufs-image-restore-v1
[ "$scenario" != filesystem ] || trial=mainline-ufs-filesystem-v1
wdt_owned=1; wdt_feeding=1
[ "$scenario" != not-feeding ] || wdt_feeding=0
[ "$scenario" != not-owned ] || wdt_owned=0
SOURCE
exec 3>"$capability"
if [ "$scenario" = restore-wait ]; then
    "$native_bb" mv "$fixture_home/ready" "$fixture_home/held"
fi
ufs_runtime_init || :
if [ "$scenario" = restore-wait ]; then
    [ "$ufs_worker_started" = 0 ] && [ -z "$ufs_worker_pid" ] || exit 92
    "$native_bb" mv "$fixture_home/held" "$fixture_home/ready"
    ufs_runtime_tick || exit 93
fi
first_pid=$ufs_worker_pid
if [ -n "$first_pid" ]; then wait "$first_pid"; child_exit=$?; else child_exit=-1; fi
ufs_runtime_tick || :
[ "$ufs_worker_pid" = "$first_pid" ] || exit 94
if ufs_runtime_init; then exit 95; fi
printf '%s:%s\n' "$ufs_worker_started" "$child_exit"
'''
            result = subprocess.run([str(args.busybox), 'sh', '-c', prefix + harness.replace('SOURCE', code)],
                                    capture_output=True, text=True, timeout=10)
            assert result.returncode == 0, (case, result.returncode, result.stdout, result.stderr)
            started = case in ('filesystem', 'restore-wait', 'exec-failure')
            assert result.stdout.strip() == ('1:127' if case == 'exec-failure' else '1:0' if started else '0:-1'), (case, result.stdout, result.stderr)
            assert (p / 'record').exists() == (started and case != 'exec-failure'), case
            if (p / 'record').exists(): assert (p / 'record').read_text() == 'started\n'
print(json.dumps({'cases': len(cases), 'actual_one_shot_shell': True,
                  'scope': 'actual C receipt/private tmpfs files and child processes; UID/watchdog/mount metadata and worker bodies adapted'}))
