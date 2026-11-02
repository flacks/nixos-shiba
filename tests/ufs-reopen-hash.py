"""Actual fixed64MiB direct copy/hash on private RAM files; device guards modeled."""
from pathlib import Path
import hashlib
import json
import os
import shlex
import subprocess
import tempfile

source=Path(__file__).resolve().parents[1]/'tools/ufs-reopen-device.sh'
capacity=os.statvfs('/dev/shm')
assert capacity.f_bavail*capacity.f_frsize>160*1024*1024,'Need private RAM space for64MiB copy/hash test'
with tempfile.TemporaryDirectory(prefix='shiba-reopen-hash-',dir='/dev/shm') as temporary:
    root=Path(temporary)
    expected=hashlib.sha256(bytes(1024*1024)*64).hexdigest()
    script=root/'check.sh'
    script.write_text('''set -u
umask 077
ur_target=$1
ur_work=$2
scenario=$3
bb() {
    if test "$scenario:$1" = hash-fail:sha256sum; then "$@"; return 37; fi
    if test "$scenario:$1" = stat-fail:stat; then "$@"; return 37; fi
    "$@"
}
. SOURCE
ufs_reopen_target_ok() { test "$scenario" != bad-target; }
ufs_reopen_map_absent() { return 0; }
ufs_reopen_mount_absent() { return 0; }
ufs_reopen_work_mount_ok() { return 0; }
ufs_reopen_restore_idle() { return 0; }
ur_exec() {
    case "$1:$2" in
        /bin/sh:/libexec/ufs-image-restore-preflight.sh) test "$scenario" != preflight-fail ;;
        /bin/busybox:dd)
            shift; "$@" || return
            if test "$scenario" = linked-image; then ln "$ur_work/before.full" "$ur_work/alias"; fi
            test "$scenario" != dd-fail ;;
        /bin/busybox:rm) shift; "$@" && test "$scenario" != rm-fail ;;
        *) return 90 ;;
    esac
}
command -v ufs_reopen_hash >/dev/null || exit 91
mode=before
if test "$scenario" = invalid-mode; then mode=other; fi
if ufs_reopen_hash "$mode"; then rc=0; else rc=$?; fi
printf '%d:%s\n' "$rc" "$ur_last_sha"
'''.replace('SOURCE',shlex.quote(str(source))))
    cases=['success','bad-target','preflight-fail','dd-fail','hash-fail','stat-fail',
           'rm-fail','short-read','linked-image','preexisting-file','invalid-mode']
    for case in cases:
        home=root/case;home.mkdir();target=home/'public-image';work=home/'work';work.mkdir(mode=0o700)
        with target.open('wb') as stream:stream.truncate(67108864-4096 if case=='short-read' else 67108864)
        if case=='preexisting-file':(work/'before.full').write_text('do not overwrite\n')
        result=subprocess.run(['/bin/sh',str(script),str(target),str(work),case],capture_output=True,text=True,timeout=15)
        assert result.returncode==0,(case,result.returncode,result.stdout,result.stderr)
        status,digest=result.stdout.strip().split(':',1)
        if case=='success':assert status=='0' and digest==expected and not (work/'before.full').exists()
        else:assert status!='0' and digest=='',(case,status,digest)
        if case=='preexisting-file':assert (work/'before.full').read_text()=='do not overwrite\n'
        for path in work.iterdir():path.unlink()
print(json.dumps({'passed':True,'cases':len(cases),'bytes_per_read':67108864,'scope':'real private RAM directcopy/metadata/hash/removal; device and mount guards modeled; no block device'}))
