"""Real reopen shell and private file comparison; DM/mount responses modeled."""
from pathlib import Path
import argparse
import json
import shlex
import shutil
import subprocess
import tempfile

source=Path(__file__).resolve().parents[1]/'tools/ufs-reopen-transaction.sh'
assert source.is_file(), 'Cold-boot read-only reopen transaction is missing'
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--busybox',type=Path)
args=parser.parse_args()
shell=[str(args.busybox),'sh'] if args.busybox else [shutil.which('sh')]
with tempfile.TemporaryDirectory(prefix='shiba-ufs-reopen-',dir='/dev/shm') as temporary:
    root=Path(temporary)
    payload=b'SHIBA_RAM_CRYPTO_PUBLIC_FIXTURE_v1\n'*4096
    script=root/'case.sh'
    script.write_text('''set -u
ur_home=$1
ur_mount=$ur_home/mnt
ur_target=/dev/sda13
ur_mapper=/dev/mapper/shiba-ufs-reopen-v1
ur_name=shiba-ufs-reopen-v1
native_bb=$2
scenario=$3
mapped=0; mounted=0; checked=0; matched=0; calls=0
ur_crypto_attempted=0
if test "$scenario" = mapper-present; then mapped=1; fi
ufs_reopen_target_ok() { test "$scenario" != bad-target; }
ufs_reopen_map_absent() { test "$mapped" = 0; }
ufs_reopen_mount_absent() { test "$mounted" = 0; }
ufs_reopen_map_ok() { test "$mapped" = 1 && test "$scenario" != rw-map; }
ufs_reopen_mount_ok() { test "$mapped:$mounted" = 1:1 && test "$scenario" != rw-mount; }
ur_exec() {
    calls=$((calls+1))
    if test "$scenario" = "fail-$calls"; then return 37; fi
    case "$1" in
        /bin/cryptsetup)
            shift
            case "$1" in
                open)
                    test "$mapped" = 0 || return 91
                    test "$2:$3:$4:$5:$7:$8" = "--readonly:--type:luks2:--key-file:$ur_target:$ur_name" || return 92
                    if test "$6" = "$ur_home/wrong"; then
                        if test "$scenario" = wrong-accepted; then mapped=1; return 0; fi
                        if test "$scenario" = wrong-message; then printf 'Permission denied\n' >&2
                        else printf 'No key available with this passphrase.\n' >&2; fi
                        if test "$scenario" = wrong-status; then return 17; fi
                        return 2
                    fi
                    test "$6" = "$ur_home/key" || return 93
                    mapped=1 ;;
                close) test "$2" = "$ur_name" && test "$mounted:$mapped" = 0:1 || return 94; mapped=0 ;;
                *) return 95 ;;
            esac ;;
        /bin/e2fsck)
            test "$mapped:$mounted" = 1:0 && test "$2:$3:$4" = "-f:-n:$ur_mapper" || return 96
            checked=1 ;;
        /bin/busybox)
            shift
            case "$1" in
                mount)
                    test "$mapped:$mounted:$checked" = 1:0:1 || return 97
                    test "$2:$3:$4:$5:$6:$7" = "-t:ext4:-o:ro,noload,nodev,nosuid,noexec:$ur_mapper:$ur_mount" || return 98
                    if test "$scenario" = corrupt; then printf 'corrupt\n' >"$ur_mount/proof.dat"; fi
                    mounted=1 ;;
                umount) test "$2" = "$ur_mount" && test "$mounted" = 1 || return 99; mounted=0 ;;
                cmp)
                    test "$mounted" = 1 || return 100
                    if test -n "$native_bb"; then "$native_bb" "$@"; else "$@"; fi || return
                    matched=1 ;;
                grep) if test -n "$native_bb"; then "$native_bb" "$@"; else "$@"; fi ;;
                *) return 101 ;;
            esac ;;
        *) return 102 ;;
    esac
}
. SOURCE
if test "$scenario" = arguments; then
    if ufs_reopen_transaction unexpected; then exit 103; fi
    test "$calls" = 0 || exit 104
elif ufs_reopen_transaction; then
    test "$scenario" = success || exit 105
    test "$mapped:$mounted:$checked:$matched" = 0:0:1:1 || exit 106
    test "$ur_wrong_rejected:$ur_unlocked:$ur_fsck_ok:$ur_payload_match:$ur_closed" = 1:1:1:1:1 || exit 107
else
    test "$scenario" != success || exit 108
    case "$scenario" in fail-*) test "$calls" = "${scenario#fail-}" || exit 109 ;; esac
fi
if test "$calls" = 0; then
    test "$ur_crypto_attempted" = 0 || exit 110
else
    test "$ur_crypto_attempted" = 1 || exit 111
fi
printf '%s\n' "$calls"
'''.replace('SOURCE',shlex.quote(str(source))))
    def run(scenario):
        home=root/scenario;home.mkdir();(home/'mnt').mkdir()
        (home/'payload').write_bytes(payload);(home/'mnt/proof.dat').write_bytes(payload)
        (home/'key').write_text('shiba-public-disposable-fixture-v1\n')
        (home/'wrong').write_text('shiba-public-wrong-fixture-v1\n')
        result=subprocess.run([*shell,str(script),str(home),str(args.busybox or ''),scenario],
            capture_output=True,text=True,timeout=8)
        assert result.returncode==0,(scenario,result.returncode,result.stdout,result.stderr)
        return int(result.stdout)
    commands=run('success')
    cases=[f'fail-{index}' for index in range(1,commands+1)]+['wrong-accepted','wrong-status',
        'wrong-message','bad-target','mapper-present','rw-map','rw-mount','corrupt','arguments']
    for case in cases:run(case)
print(json.dumps({'passed':True,'cases':len(cases)+1,'commands':commands,'scope':'real shell/private payload compare; modeled read-only crypto/DM/ext4; no device'}))
