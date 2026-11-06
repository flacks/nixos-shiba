"""Actual GPT runtime functions; UID, mount syscalls and mountinfo are adapted."""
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
entry = root / 'tools/gpt-debug-runtime.sh'
assert entry.is_file(), 'Missing dedicated GPT diagnostic runtime library'
source = entry.read_text()


def shell(code):
    return subprocess.run([str(args.busybox), 'sh', '-c', code],
                          capture_output=True, text=True, timeout=10)


r = shell('set -u\nbb() { exit 91; }\nemit() { exit 92; }\n' + source + '\nprintf "sourced\\n"\n')
assert (r.returncode, r.stdout, r.stderr) == (0, 'sourced\n', ''), r

accepted = ('core_gpt1', 'mainline-gpt-original-v1', '1', '7.3.0-rc7-shiba-gpt-original1')
profiles = [(accepted, True)]
for index, values in enumerate((('', 'core_ufs1', 'core80'),
                                ('', 'mainline-ufs-image-restore-v1', 'mainline-ram-crypto-80'),
                                ('', '2', '01'),
                                ('', '7.3.0-rc7-shiba-ufs-restore1', '7.3.0-rc7-shiba-gpt-original2'))):
    for value in values:
        profile = list(accepted)
        profile[index] = value
        profiles.append((profile, False))
profiles += [(accepted[:3], False), (accepted + ('extra',), False)]
for profile, expected in profiles:
    r = shell(source + '\ngpt_debug_profile_allowed ' + ' '.join(map(shlex.quote, profile)))
    assert (r.returncode == 0) == expected, (profile, r.returncode, r.stdout, r.stderr)

cases = ('success', 'existing-directory', 'existing-file', 'symlink', 'dangling-symlink',
         'nonroot', 'wrong-trial', 'arguments', 'wrong-parent-fs', 'parent-file', 'parent-symlink',
         'mount-failure', 'wrong-directory-mode', 'wrong-directory-owner', 'wrong-directory-fs',
         'not-mount-root', 'wrong-mount-fs', 'missing-mount', 'duplicate-mount',
         'unsafe-options', 'readonly', 'dirty-mount', 'uid-producer-failure',
         'parent-fs-producer-failure', 'directory-mode-producer-failure', 'directory-fs-producer-failure')
early = {'existing-directory', 'existing-file', 'symlink', 'dangling-symlink', 'nonroot',
         'wrong-trial', 'arguments', 'wrong-parent-fs', 'parent-file', 'parent-symlink',
         'uid-producer-failure', 'parent-fs-producer-failure'}
for case in cases:
    with tempfile.TemporaryDirectory(prefix='shiba-gpt-prepare-', dir='/dev/shm') as tmp:
        p = Path(tmp)
        run = p / 'run'
        home = run / 'shiba-gpt-original'
        proc = p / 'proc/self'
        run.mkdir()
        proc.mkdir(parents=True)
        (proc / 'mountinfo').write_text('')
        if case == 'existing-directory':
            home.mkdir()
        elif case == 'existing-file':
            home.write_text('occupied\n')
        elif case in ('symlink', 'dangling-symlink'):
            target = p / 'elsewhere'
            if case == 'symlink':
                target.mkdir()
            home.symlink_to(target)
        elif case == 'parent-file':
            run.rmdir()
            run.write_text('occupied\n')
        elif case == 'parent-symlink':
            run.rmdir()
            (p / 'other-run').mkdir()
            run.symlink_to(p / 'other-run')
        code = source.replace('/run', str(run)).replace('/proc/', str(p / 'proc') + '/')
        prefix = '\n'.join(f'{key}={shlex.quote(str(value))}' for key, value in {
            'native_bb': args.busybox, 'scenario': case, 'run': run, 'fixture_home': home,
            'mountinfo': proc / 'mountinfo', 'record': p / 'calls', 'fixture': p,
        }.items()) + '\n'
        harness = r'''
set -u
umask 077
bb() {
    for arg in "$@"; do
        case "$arg" in
            "$fixture"/*) ;;
            /run|/run/*|/proc|/proc/*|/sys|/sys/*|/dev|/dev/*) return 99 ;;
        esac
    done
    if [ "$1 $2" = 'id -u' ]; then
        [ "$scenario" = nonroot ] && echo 1000 || echo 0
        if [ "$scenario" = uid-producer-failure ]; then
            printf '37\n' >"$fixture/producer-status"
            return 37
        fi
        return 0
    fi
    if [ "$1" = stat ] && [ "$2" = -c ] && [ "$3" = '%u:%a' ]; then
        value=$("$native_bb" "$@") || return
        owner=0
        [ "$scenario" != wrong-directory-owner ] || owner=1000
        printf '%s:%s\n' "$owner" "${value#*:}"
        if [ "$scenario" = directory-mode-producer-failure ]; then
            printf '37\n' >"$fixture/producer-status"
            return 37
        fi
        return 0
    fi
    if [ "$1" = stat ] && [ "$2" = -f ]; then
        case "$scenario:$5" in
            wrong-parent-fs:"$run"|wrong-directory-fs:"$fixture_home") echo ef53; return ;;
            parent-fs-producer-failure:"$run"|directory-fs-producer-failure:"$fixture_home")
                "$native_bb" "$@" || return
                printf '37\n' >"$fixture/producer-status"
                return 37
                ;;
        esac
    fi
    if [ "$1" = mount ]; then
        printf 'mount\n' >>"$record"
        [ "$*" = "mount -t tmpfs -o size=2m,mode=0700,nodev,nosuid,noexec tmpfs $fixture_home" ] || exit 91
        [ "$scenario" != mount-failure ] || return 37
        mount_root=/; mount_fs=tmpfs; mount_options=rw,nodev,nosuid,noexec
        case "$scenario" in
            wrong-directory-mode) "$native_bb" chmod 0755 "$fixture_home" ;;
            not-mount-root) mount_root=/subdir ;;
            wrong-mount-fs) mount_fs=ext4 ;;
            unsafe-options) mount_options=rw,nodev,nosuid ;;
            readonly) mount_options=ro,nodev,nosuid,noexec ;;
            dirty-mount) printf 'unexpected\n' >"$fixture_home/.unexpected" ;;
        esac
        [ "$scenario" != missing-mount ] || return 0
        printf '66 60 0:111 %s %s %s - %s tmpfs rw,size=2048k,mode=700\n' \
            "$mount_root" "$fixture_home" "$mount_options" "$mount_fs" >"$mountinfo"
        if [ "$scenario" = duplicate-mount ]; then
            printf '67 60 0:112 / %s rw,nodev,nosuid,noexec - tmpfs tmpfs rw\n' "$fixture_home" >>"$mountinfo"
        fi
        return 0
    fi
    "$native_bb" "$@"
}
SOURCE
trial=mainline-gpt-original-v1
[ "$scenario" != wrong-trial ] || trial=mainline-ufs-image-restore-v1
if [ "$scenario" = arguments ]; then
    if gpt_original_prepare extra; then status=0; else status=$?; fi
else
    if gpt_original_prepare; then status=0; else status=$?; fi
fi
printf '%s\n' "$status"
'''
        r = shell(prefix + harness.replace('SOURCE', code))
        assert r.returncode == 0 and (r.stdout.strip() == '0') == (case == 'success'), (case, r.stdout, r.stderr)
        called = (p / 'calls').exists()
        assert called == (case not in early), (case, called, r.stderr)
        if called:
            assert (p / 'calls').read_text() == 'mount\n', case
        if case.endswith('-producer-failure'):
            assert (p / 'producer-status').read_text() == '37\n', case
        if case == 'success':
            assert home.stat().st_mode & 0o777 == 0o700
            assert not list(home.iterdir()), 'Startup RAM asset directory must be empty'

print(json.dumps({'profile_cases': len(profiles), 'source_only': True,
                  'prepare_cases': len(cases),
                  'scope': 'actual host BusyBox and private tmpfs files; UID, mount syscall and mountinfo adapted'}))
