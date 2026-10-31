"""Run the real shell transaction with modeled physical-target/DM/mount command boundaries.

File copy/content comparisons are real private RAM-file I/O. No device is opened.
"""
from pathlib import Path
import argparse
import json
import shlex
import shutil
import subprocess
import tempfile

source = Path(__file__).resolve().parents[1] / 'tools/ufs-filesystem-transaction.sh'
assert source.is_file(), 'Physical filesystem transaction is missing'
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--busybox', type=Path)
args = parser.parse_args()
shell = [str(args.busybox), 'sh'] if args.busybox else [shutil.which('sh')]

with tempfile.TemporaryDirectory(prefix='shiba-ufs-fs-flow-', dir='/dev/shm') as temporary:
    root = Path(temporary)
    script = root / 'case.sh'
    script.write_text('''set -u
fc_home=$1
fc_backing=$fc_home/backing.luks
fc_mount=$fc_home/mnt
fc_target=/dev/sda13
fc_mapper=/dev/mapper/shiba-ufs-filesystem-v1
fc_name=shiba-ufs-filesystem-v1
scenario=$2
native_bb=$3
fc_format_attempted=0
mkdir "$fc_mount"
printf 'SHIBA_RAM_CRYPTO_PUBLIC_FIXTURE_v1\n' >"$fc_home/payload"
printf 'public-test-password\n' >"$fc_home/key"
printf 'wrong-test-password\n' >"$fc_home/wrong"
target=1; mapped=0; mounted=0; formatted=0; reopened=0; checked=0; calls=0; mounts=0
fscrypto_target_ok() { test "$target" = 1; }
fscrypto_can_format() { test "$target" = 1 && test "$mapped" = 0; }
fscrypto_map_ok() { test "$mapped" = 1; }
fscrypto_mount_ok() { test "$mounted" = 1 && test "$mapped" = 1; }
fscrypto_mount_absent() { test "$mounted" = 0; }
fscrypto_map_absent() { test "$mapped" = 0; }
fc_exec() {
    calls=$((calls+1))
    if test "$scenario" = "fail-$calls"; then return 37; fi
    case "$1" in
        /bin/cryptsetup)
            shift
            case "$1" in
                luksFormat) test "$target" = 1 && test "$mapped" = 0 && test "$fc_format_attempted" = 1 || return 91; last=; for arg in "$@"; do last=$arg; done; test "$last" = /dev/sda13 || return 91; formatted=1 ;;
                open)
                    test "$formatted" = 1 && test "$target" = 1 && test "$mapped" = 0 || return 92
                    case " $* " in
                        *" $fc_home/wrong "*)
                            if test "$scenario" = wrong-accepted; then mapped=1; return 0; fi
                            if test "$scenario" = wrong-error; then printf 'Device access denied\n' >&2
                            else printf 'No key available with this passphrase.\n' >&2; fi
                            return 2 ;;
                    esac
                    mapped=1; reopened=$((reopened+1)) ;;
                close) test "$mounted" = 0 && test "$mapped" = 1 || return 93; mapped=0 ;;
                *) return 94 ;;
            esac ;;
        /bin/mke2fs)
            test "$mapped" = 1 && test "$formatted" = 1 || return 95
            case " $* " in *" -E nodiscard,lazy_itable_init=0,lazy_journal_init=0 "*) ;; *) return 95 ;; esac ;;
        /bin/e2fsck) test "$mapped" = 1 && test "$mounted" = 0 || return 96; checked=1 ;;
        /bin/busybox)
            shift
            case "$1" in
                mount)
                    test "$mapped" = 1 && test "$mounted" = 0 || return 97
                    mounted=1; mounts=$((mounts+1))
                    if test "$scenario:$mounts" = corrupt:2; then
                        printf 'corrupt\n' >"$fc_mount/proof.dat"
                    fi ;;
                umount) test "$mounted" = 1 || return 98; mounted=0 ;;
                cp|cmp|grep)
                    if test -n "$native_bb"; then "$native_bb" "$@"; else "$@"; fi ;;
                sync) test "$mounted" = 1 && test "$2" = -f || return 99 ;;
                *) return 100 ;;
            esac ;;
        *) return 101 ;;
    esac
}
. SOURCE
if fscrypto_transaction; then status=0; else status=$?; fi
case "$scenario" in
    success)
        test "$status" = 0 && test "$fc_format_attempted" = 1 && test "$mapped" = 0 && test "$mounted" = 0 &&
            test "$reopened" = 2 && test "$checked" = 1 || exit 103
        printf '%s\n' "$calls" ;;
    fail-*)
        test "$status" != 0 && test "$calls" = "${scenario#fail-}" || exit 104 ;;
    wrong-accepted|wrong-error|corrupt) test "$status" != 0 || exit 105 ;;
    *) exit 106 ;;
esac
'''.replace('SOURCE', shlex.quote(str(source))))
    def run(name):
        case = root / name; case.mkdir()
        result = subprocess.run([*shell, str(script), str(case), name, str(args.busybox or '')], capture_output=True,
                                text=True, timeout=8)
        assert result.returncode == 0, (name, result.returncode, result.stdout, result.stderr)
        return result
    commands = int(run('success').stdout)
    for index in range(1, commands + 1): run(f'fail-{index}')
    run('wrong-accepted'); run('wrong-error'); run('corrupt')
print(json.dumps(dict(passed=True, cases=commands+4,
                     scope='modeled kernel boundaries; real private payload copy/compare; no mapper or mount')))
