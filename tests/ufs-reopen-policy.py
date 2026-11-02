"""Actual shell/awk policies over private sysfs/mountinfo fixtures; no devices."""
from pathlib import Path
import argparse
import json
import shlex
import subprocess
import tempfile

parser=argparse.ArgumentParser();parser.add_argument('--busybox');args=parser.parse_args()
shell=[args.busybox,'sh'] if args.busybox else ['/bin/sh']
native=shlex.quote(args.busybox) if args.busybox else 'command'
source=Path(__file__).resolve().parents[1]/'tools/ufs-reopen-policy.sh'
assert source.is_file(), 'Cold-reopen read-only metadata policy is missing'
with tempfile.TemporaryDirectory(prefix='shiba-ro-policy-',dir='/dev/shm') as temporary:
    root=Path(temporary);disk=root/'sda';part=disk/'sda13';dm=root/'dm-0'
    part.mkdir(parents=True);(disk/'queue').mkdir();(dm/'dm').mkdir(parents=True);(dm/'slaves').mkdir()
    files={disk/'ro':'1',disk/'dev':'8:0',disk/'size':'499490816',
        disk/'queue/logical_block_size':'4096',disk/'queue/physical_block_size':'4096',
        part/'ro':'1',part/'partition':'13',part/'start':'1227824',part/'size':'131072',
        part/'dev':'8:13',part/'uevent':'PARTNAME=boot_a\n',dm/'ro':'1',
        dm/'dm/name':'shiba-ufs-reopen-v1',dm/'dm/uuid':'CRYPT-LUKS2-0123456789abcdef-shiba-ufs-reopen-v1'}
    for path,value in files.items():path.write_text(value+'\n')
    (dm/'slaves/sda13').symlink_to(part)
    mountinfo=root/'mountinfo'
    mountinfo.write_text('41 32 253:0 / /run/shiba-ufs-reopen/mnt ro,nodev,nosuid,noexec - ext4 /dev/mapper/shiba-ufs-reopen-v1 ro,noload\n')
    script=root/'check.sh'
    script.write_text('''set -eu
failure=$7
bb() {
    if test "$1" = cat && test "$failure" = "$2"; then
        native cat "$2"; return 37
    fi
    if test "$1" = readlink && test "$failure" = "$3"; then
        native readlink -f "$3"; return 37
    fi
    native "$@"
}
. SOURCE
ufs_reopen_target_metadata_ok "$1" "$2"
ufs_reopen_map_metadata_ok "$3" shiba-ufs-reopen-v1 "$1"
ufs_reopen_mount_metadata_ok "$4" /run/shiba-ufs-reopen/mnt 253:0
ufs_reopen_status_ok "$5" "$6"
'''.replace('SOURCE',shlex.quote(str(source))))
    script.write_text('native() { '+native+' "$@"; }\n'+script.read_text())
    checks=0
    def check(accepted,status='0 98304 crypt',length='98304',failure='none'):
        global checks
        result=subprocess.run([*shell,str(script),str(part),str(disk),str(dm),str(mountinfo),status,length,str(failure)],
            capture_output=True,text=True,timeout=5)
        assert (result.returncode==0) is accepted,(result.returncode,result.stdout,result.stderr)
        checks+=1
    check(True)
    for failed_read in [*files,part,disk,dm/'slaves/sda13']:
        check(False,failure=failed_read)
    for path,value in [(disk/'ro','0'),(part/'ro','0'),(part/'partition','14'),(part/'start','1227825'),
        (part/'size','131071'),(part/'dev','8:14'),(disk/'dev','8:16'),(disk/'size','499490817'),
        (disk/'queue/logical_block_size','512'),(disk/'queue/physical_block_size','512'),
        (part/'uevent','PARTNAME=boot_b\n'),(part/'uevent','PARTNAME=boot_a\nPARTNAME=boot_a\n'),
        (part/'uevent','PARTNAME=boot_a=extra\n'),(dm/'ro','0'),(dm/'dm/name','other'),
        (dm/'dm/uuid','CRYPT-LUKS1-0123-shiba-ufs-reopen-v1'),
        (dm/'dm/uuid','CRYPT-LUKS2-bad\nvalue-shiba-ufs-reopen-v1')]:
        before_data=path.read_bytes();path.write_text(value+'\n');check(False);path.write_bytes(before_data)
    slave=dm/'slaves/sda13'
    slave.unlink();check(False);slave.symlink_to(part)
    extra=dm/'slaves/sda14';extra.symlink_to(part);check(False);extra.unlink()
    other=root/'elsewhere';other.mkdir();slave.unlink();slave.symlink_to(other);check(False)
    slave.unlink();slave.symlink_to(part)
    normal=mountinfo.read_text()
    for changed in [normal.replace(' ro,nodev,',' rw,nodev,'),normal.replace(' ro,nodev,',' ro,rw,nodev,'),
        normal.replace(' ro,nodev,',' ro,ro,nodev,'),normal.replace(',noexec',''),
        normal.replace(' ext4 ',' ext3 '),normal.replace('253:0','253:1'),
        normal.replace(' / /run/',' /subdir /run/'),normal.replace(' ro,noload',' rw,noload'),
        normal+normal,normal.replace('/run/shiba-ufs-reopen/mnt','/run/other')]:
        mountinfo.write_text(changed);check(False)
    mountinfo.write_text(normal)
    for status,length in [('1 98304 crypt','98304'),('0 98303 crypt','98304'),
        ('0 98304 linear','98304'),('0 98304 crypt extra','98304'),
        ('0 98304 crypt\n0 98304 crypt','98304'),('0 0 crypt','0'),
        ('0 098304 crypt','098304'),('0 131073 crypt','131073')]:check(False,status,length)
    check(True)
print(json.dumps({'passed':True,'cases':checks,'scope':'real shell/awk/readlink on private metadata, no block or mapper operations'}))
