"""Actual cleanup ordering; mount/DM calls modeled, no devices opened."""
from pathlib import Path
import json
import shlex
import subprocess
import tempfile

source=Path(__file__).resolve().parents[1]/'tools/ufs-reopen-device.sh'
with tempfile.TemporaryDirectory(prefix='shiba-reopen-cleanup-',dir='/dev/shm') as temporary:
    script=Path(temporary)/'case.sh'
    script.write_text('''set -u
. SOURCE
command -v ufs_reopen_cleanup >/dev/null || exit 90
ur_mount=/run/shiba-ufs-reopen/mnt
ur_name=shiba-ufs-reopen-v1
scenario=$1
mapped=1; mounted=1; calls=0; ur_closed=1
ur_crypto_attempted=1
case "$scenario" in preexisting-map|preexisting-mount) ur_crypto_attempted=0 ;; esac
case "$scenario" in absent) mapped=0; mounted=0 ;; mapped) mounted=0 ;; esac
ufs_reopen_target_ok() { test "$scenario" != bad-target; }
ufs_reopen_mount_absent() { test "$mounted" = 0; }
ufs_reopen_map_absent() { test "$mapped" = 0; }
ufs_reopen_mount_ok() { test "$mapped:$mounted" = 1:1 && test "$scenario" != foreign-mount && test "$scenario" != foreign-map; }
ufs_reopen_map_ok() { test "$mapped" = 1 && test "$scenario" != foreign-map; }
ur_exec() {
    calls=$((calls+1))
    case "$1:$2:$3" in
        /bin/busybox:umount:"$ur_mount")
            test "$mapped:$mounted" = 1:1 || return 91
            test "$scenario" != unmount-fail || return 37
            mounted=0 ;;
        /bin/cryptsetup:close:"$ur_name")
            test "$mapped:$mounted" = 1:0 || return 92
            test "$scenario" != close-fail || return 37
            mapped=0 ;;
        *) return 93 ;;
    esac
}
if ufs_reopen_cleanup; then rc=0; else rc=$?; fi
case "$scenario" in
    absent|mapped|mounted)
        test "$rc:$mapped:$mounted:$ur_closed" = 0:0:0:1 || exit 94 ;;
    *) test "$rc" != 0 && test "$ur_closed" = 0 || exit 95 ;;
esac
case "$scenario" in
    absent|foreign-mount|foreign-map|bad-target|preexisting-map|preexisting-mount) test "$calls" = 0 || exit 96 ;;
    mapped|unmount-fail) test "$calls" = 1 || exit 97 ;;
    mounted|close-fail) test "$calls" = 2 || exit 98 ;;
esac
'''.replace('SOURCE',shlex.quote(str(source))))
    cases=['absent','mapped','mounted','foreign-mount','foreign-map','bad-target','unmount-fail','close-fail',
           'preexisting-map','preexisting-mount']
    for case in cases:
        result=subprocess.run(['/bin/sh',str(script),case],capture_output=True,text=True,timeout=5)
        assert result.returncode==0,(case,result.returncode,result.stdout,result.stderr)
print(json.dumps({'passed':True,'cases':len(cases),'scope':'actual cleanup control flow; target/DM/mount replies modeled; no device'}))
