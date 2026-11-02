"""Real adapter/policy on private sysfs/proc; device numbers/DM status modeled."""
from pathlib import Path
import json
import shlex
import subprocess
import tempfile

tools=Path(__file__).resolve().parents[1]/'tools'
with tempfile.TemporaryDirectory(prefix='shiba-reopen-device-',dir='/dev/shm') as temporary:
    root=Path(temporary);sys=root/'sys';proc=root/'proc'
    disk=sys/'devices/platform/ufs/block/sda';part=disk/'sda13';dm=sys/'devices/virtual/block/dm-0'
    for p in [part,disk/'queue',dm/'dm',dm/'slaves',sys/'class/block',sys/'block',sys/'dev/block',proc/'self']:
        p.mkdir(parents=True,exist_ok=True)
    for path,data in {disk/'ro':'1',disk/'dev':'8:0',disk/'size':'499490816',
        disk/'queue/logical_block_size':'4096',disk/'queue/physical_block_size':'4096',
        part/'ro':'1',part/'dev':'8:13',part/'partition':'13',part/'start':'1227824',
        part/'size':'131072',part/'uevent':'PARTNAME=boot_a',dm/'ro':'1',dm/'dev':'253:0',
        dm/'size':'98304',dm/'dm/name':'shiba-ufs-reopen-v1',
        dm/'dm/uuid':'CRYPT-LUKS2-0123456789abcdef-shiba-ufs-reopen-v1'}.items():path.write_text(data+'\n')
    for link,target in [(sys/'class/block/sda',disk),(sys/'class/block/sda13',part),
        (sys/'block/dm-0',dm),(sys/'dev/block/253:0',dm),(dm/'slaves/sda13',part)]:link.symlink_to(target)
    mount=root/'mnt';mount.mkdir()
    (proc/'self/mountinfo').write_text(f'41 32 253:0 / {mount} ro,nodev,nosuid,noexec - ext4 /dev/mapper/shiba-ufs-reopen-v1 ro,noload\n')
    script=root/'check.sh'
    script.write_text('''set -u
ur_sys=$1
ur_proc=$2
ur_mount=$3
ur_target=/dev/sda13
ur_mapper=$4
ur_name=shiba-ufs-reopen-v1
scenario=$5
bb() {
    if test "$scenario:$1" = link-fail:readlink && test "$3" = "$ur_sys/dev/block/253:0"; then
        readlink -f "$3"; return 37
    fi
    if test "$scenario:$1" = size-fail:cat && test "$2" = "$ur_sys/devices/virtual/block/dm-0/size"; then
        cat "$2"; return 37
    fi
    "$@"
}
. POLICY
. DEVICE
command -v ufs_reopen_dev_number >/dev/null || exit 91
if ufs_reopen_dev_number "$ur_mount/private-regular-file"; then exit 92; fi
ufs_reopen_dev_number() {
    case "$1" in
        /dev/sda13) echo 8:13; test "$scenario" != target-number-fail ;;
        "$ur_mapper") echo 253:0; test "$scenario" != mapper-number-fail ;;
        *) return 1 ;;
    esac
}
ur_exec() {
    test "$1:$2:$3" = "/bin/dmsetup:status:$ur_name" || return 1
    printf '0 98304 crypt\n'
    test "$scenario" != status-fail
}
ufs_reopen_target_ok && ufs_reopen_map_ok && ufs_reopen_mount_ok || exit 94
if ufs_reopen_map_absent; then exit 95; fi
if ufs_reopen_mount_absent; then exit 96; fi
'''.replace('POLICY',shlex.quote(str(tools/'ufs-reopen-policy.sh')))
        .replace('DEVICE',shlex.quote(str(tools/'ufs-reopen-device.sh'))))
    cases=['success','link-fail','size-fail','target-number-fail','mapper-number-fail','status-fail']
    for scenario in cases:
        result=subprocess.run(['/bin/sh',str(script),str(sys),str(proc),str(mount),str(root/'mapper'),scenario],
            capture_output=True,text=True,timeout=5)
        assert (result.returncode==0) is (scenario=='success'),(scenario,result.returncode,result.stdout,result.stderr)
print(json.dumps({'passed':True,'cases':len(cases),'scope':'real adapter/readlink/policy over private metadata; block types/numbers and dmsetup status modeled; no device'}))
