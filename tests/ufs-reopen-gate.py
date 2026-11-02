"""Actual startup gate over private proc/sys/RAM metadata; identity calls modeled."""
from pathlib import Path
import json
import shlex
import subprocess
import tempfile

tools=Path(__file__).resolve().parents[1]/'tools'
with tempfile.TemporaryDirectory(prefix='shiba-reopen-gate-',dir='/dev/shm') as temporary:
    root=Path(temporary);sys=root/'sys';proc=root/'proc';run=root/'run';restore=run/'ufs-image-restore'
    (sys/'class/watchdog/watchdog0').mkdir(parents=True);(proc/'1/fd').mkdir(parents=True)
    (proc/'self').mkdir();restore.mkdir(parents=True);(run/'watchdog').mkdir()
    (proc/'1/fd/3').symlink_to('/dev/watchdog0');(proc/'uptime').write_text('30.00 45.00\n')
    for key,value in [('state','active'),('timeout','60'),('nowayout','1')]:
        (sys/'class/watchdog/watchdog0'/key).write_text(value+'\n')
    (run/'watchdog/status').write_text('owner_pid=1\nowned=1\nfeeding=1\nfeeds=2\n')
    mountinfo=proc/'self/mountinfo'
    mountinfo.write_text(f'41 32 0:55 / {restore} rw,nodev,nosuid,noexec - tmpfs tmpfs rw\n')
    script=root/'check.sh'
    script.write_text('''set -u
ur_sys=$1
ur_proc=$2
ur_run=$3
ur_restore=$ur_run/ufs-image-restore
ur_home=$ur_run/shiba-ufs-reopen
ur_mapper=$ur_run/mapper
ur_name=shiba-ufs-reopen-v1
ur_mount=$ur_home/mnt
SHIBA_DEBUG_TRIAL=mainline-ufs-image-restore-v1
scenario=$4
if test "$scenario" = wrong-trial; then SHIBA_DEBUG_TRIAL=other; fi
bb() {
    case "$1:$2" in
        id:-u)
            if test "$scenario" = wrong-uid; then echo 1000; else echo 0; fi
            test "$scenario" != uid-error ;;
        uname:-r)
            if test "$scenario" = wrong-kernel; then echo other; else echo 7.3.0-rc7-shiba-ufs-restore1; fi
            test "$scenario" != kernel-error ;;
        stat:-c)
            if test "$scenario" = wrong-owner; then printf '1000:700\n'; else printf '0:700\n'; fi
            test "$scenario" != metadata-error ;;
        stat:-f) "$@" && test "$scenario" != ram-error ;;
        readlink:*) "$@" && test "$scenario" != link-error ;;
        awk:*) "$@" && test "$scenario" != awk-error ;;
        *) "$@" ;;
    esac
}
. POLICY
. DEVICE
command -v ufs_reopen_gate >/dev/null || exit 90
ufs_reopen_gate
'''.replace('POLICY',shlex.quote(str(tools/'ufs-reopen-policy.sh')))
        .replace('DEVICE',shlex.quote(str(tools/'ufs-reopen-device.sh'))))
    checks=0
    def check(accepted,scenario='normal'):
        global checks
        result=subprocess.run(['/bin/sh',str(script),str(sys),str(proc),str(run),scenario],capture_output=True,text=True,timeout=5)
        assert (result.returncode==0) is accepted,(result.returncode,result.stdout,result.stderr)
        checks+=1
    check(True)
    for bad in ['30.0:1 45.00\n','240.00 45.00\n','030.00 45.00\n','30.bad 45.00\n']:
        (proc/'uptime').write_text(bad);check(False)
    (proc/'uptime').write_text('30.00 45.00\n');check(True)
    normal_mount=mountinfo.read_text()
    mountinfo.write_text(normal_mount.replace('tmpfs tmpfs rw','tmpfs tmpfs ro'));check(False)
    mountinfo.write_text(normal_mount)
    for case in ['wrong-trial','wrong-uid','wrong-kernel','wrong-owner','uid-error','kernel-error',
                 'metadata-error','ram-error','link-error','awk-error']:check(False,case)
    status=run/'watchdog/status';normal_status=status.read_text()
    for bad in ['owner_pid=2\nowned=1\nfeeding=1\n',normal_status+'feeding=0\n',
                normal_status+' OWNER_PID =0\n',normal_status.replace('owned=1','owned=0')]:
        status.write_text(bad);check(False)
    status.write_text(normal_status)
    for field,value in [('state','inactive'),('timeout','30'),('nowayout','0')]:
        path=sys/'class/watchdog/watchdog0'/field;old=path.read_text();path.write_text(value+'\n')
        check(False);path.write_text(old)
    for name in ['receive-once','boot-a.incoming','boot-a.original','ciphertext.incoming','ciphertext.sha256','ready.incoming','ready']:
        path=restore/name;path.touch();check(False);path.unlink()
    (restore/'ready').symlink_to(root/'absent');check(False);(restore/'ready').unlink()
    home=run/'shiba-ufs-reopen';home.mkdir();check(False);home.rmdir()
    for changed in [normal_mount+normal_mount,normal_mount.replace('tmpfs tmpfs','ext4 /dev/other'),
                    normal_mount.replace('rw,nodev','ro,nodev')]:
        mountinfo.write_text(changed);check(False)
    mountinfo.write_text(normal_mount);check(True)
    mapper=run/'mapper';mapper.touch();check(False);mapper.unlink()
    mountinfo.write_text(normal_mount+f'42 32 253:0 / {home}/mnt ro,nodev,nosuid,noexec - ext4 /dev/mapper/shiba-ufs-reopen-v1 ro,noload\n')
    check(False);mountinfo.write_text(normal_mount)
    assert not (run/'shiba-ufs-reopen').exists()
print(json.dumps({'passed':True,'cases':checks,'scope':'real read-only gate/private kernel metadata; uid/release/owner metadata modeled; no device'}))
