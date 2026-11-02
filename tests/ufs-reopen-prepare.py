"""Actual public fixture creation on private RAM; tmpfs mount is modeled."""
from pathlib import Path
import argparse
import json
import shlex
import subprocess
import tempfile

parser=argparse.ArgumentParser();parser.add_argument('--busybox');args=parser.parse_args()
shell=[args.busybox,'sh'] if args.busybox else ['/bin/sh']
native=shlex.quote(args.busybox) if args.busybox else 'command'
source=Path(__file__).resolve().parents[1]/'tools/ufs-reopen-device.sh'
with tempfile.TemporaryDirectory(prefix='shiba-reopen-prepare-',dir='/dev/shm') as temporary:
    root=Path(temporary);home=root/'home';home.mkdir(mode=0o700);script=root/'check.sh'
    script.write_text('''set -u
umask 077
ur_home=$1
ur_work=$ur_home/work
ur_mount=$ur_home/mnt
bb() { NATIVE "$@"; }
. SOURCE
ufs_reopen_restore_idle() { return 0; }
ufs_reopen_target_ok() { return 0; }
ufs_reopen_work_mount_ok() { return 0; }
ur_exec() {
    test "$1:$2:$3:$4:$5:$6:$7:$8" = "/bin/busybox:mount:-t:tmpfs:-o:size=128m,mode=0700,nodev,nosuid,noexec:tmpfs:$ur_work" || return 90
}
command -v ufs_reopen_prepare >/dev/null || exit 91
ufs_reopen_prepare
'''.replace('SOURCE',shlex.quote(str(source))).replace('NATIVE',native))
    result=subprocess.run([*shell,str(script),str(home)],capture_output=True,text=True,timeout=5)
    assert result.returncode==0,(result.returncode,result.stdout,result.stderr)
    assert (home/'key').read_bytes()==b'shiba-public-disposable-fixture-v1\n'
    assert (home/'wrong').read_bytes()==b'shiba-public-wrong-fixture-v1\n'
    assert (home/'payload').read_bytes()==b'SHIBA_RAM_CRYPTO_PUBLIC_FIXTURE_v1\n'*4096
    for name in ['key','wrong','payload']:assert (home/name).stat().st_mode & 0o777==0o400
print(json.dumps({'passed':True,'scope':'actual private RAM key/payload generation; target guards and tmpfs mount modeled; no real mount or device'}))
