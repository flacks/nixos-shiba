"""Actual private-work mount guard/cleanup; kernel mount table is modeled."""
from pathlib import Path
import json
import shlex
import subprocess
import tempfile

tools=Path(__file__).resolve().parents[1]/'tools'
with tempfile.TemporaryDirectory(prefix='shiba-reopen-work-',dir='/dev/shm') as temporary:
    root=Path(temporary);work=root/'work';work.mkdir(mode=0o700);proc=root/'proc';(proc/'self').mkdir(parents=True)
    mountinfo=proc/'self/mountinfo';normal=f'41 32 0:55 / {work} rw,nodev,nosuid,noexec - tmpfs tmpfs rw\n'
    script=root/'check.sh'
    script.write_text('''set -u
ur_work=$1
ur_proc=$2
scenario=$3
calls=0
bb() {
    case "$1:$2" in
        stat:-c) echo 0:700 ;;
        *) "$@" ;;
    esac
}
. POLICY
. DEVICE
ur_exec() {
    test "$1:$2:$3" = "/bin/busybox:umount:$ur_work" || return 91
    calls=$((calls+1))
    test "$scenario" != unmount-fail || return 37
    : >"$ur_proc/self/mountinfo"
}
command -v ufs_reopen_work_mount_ok >/dev/null || exit 92
command -v ufs_reopen_work_cleanup >/dev/null || exit 93
if ufs_reopen_work_cleanup; then rc=0; else rc=$?; fi
case "$scenario" in
    success) test "$rc:$calls" = 0:1 || exit 94 ;;
    absent) test "$rc:$calls" = 0:0 || exit 95 ;;
    unmount-fail) test "$rc" != 0 && test "$calls" = 1 || exit 96 ;;
    *) test "$rc" != 0 && test "$calls" = 0 || exit 97 ;;
esac
'''.replace('POLICY',shlex.quote(str(tools/'ufs-reopen-policy.sh')))
        .replace('DEVICE',shlex.quote(str(tools/'ufs-reopen-device.sh'))))
    cases={'success':normal,'absent':'','unmount-fail':normal,
        'readonly':normal.replace('rw,nodev','ro,nodev'),
        'readonly-super':normal.replace('tmpfs tmpfs rw','tmpfs tmpfs ro'),
        'wrong-fs':normal.replace('tmpfs tmpfs','ext4 /dev/other'),
        'bind-root':normal.replace(' / '+str(work),' /subdir '+str(work)),
        'duplicate':normal+normal}
    for case,table in cases.items():
        mountinfo.write_text(table)
        result=subprocess.run(['/bin/sh',str(script),str(work),str(proc),case],capture_output=True,text=True,timeout=5)
        assert result.returncode==0,(case,result.returncode,result.stdout,result.stderr)
print(json.dumps({'passed':True,'cases':len(cases),'scope':'actual shell/metadata/cleanup; RAM mount table and umount are modeled; no mount or device'}))
