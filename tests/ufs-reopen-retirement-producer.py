"""Execute the retirement query over private proc files; target guards modeled."""
from pathlib import Path
import argparse
import json
import os
import shlex
import subprocess
import sys
import tempfile

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from shiba_ufs_reopen import retirement_query, parse_retirement
from shiba_ufs_observe import HELPER_DIRECTORY

parser=argparse.ArgumentParser();parser.add_argument('--busybox');args=parser.parse_args()
shell=[args.busybox,'sh'] if args.busybox else ['/bin/sh']
native=shlex.quote(args.busybox) if args.busybox else 'command'
checks=0
for scenario in ('absent','zombie-worker','live-worker','active-helper','zombie-helper','unreadable-live-helper','guard-failed'):
    with tempfile.TemporaryDirectory(prefix='shiba-retirement-producer-',dir='/dev/shm') as tmp:
        root=Path(tmp);proc=root/'proc';proc.mkdir()
        guards=root/'guards.sh';events=root/'events'
        guards.write_text('''ufs_reopen_paths() { ur_work=private-work; }
ufs_reopen_target_ok() { printf 'target\\n' >>EVENTS; test SCENARIO != guard-failed; }
ufs_reopen_map_absent() { printf 'map\\n' >>EVENTS; }
ufs_reopen_mount_absent() { printf 'mount\\n' >>EVENTS; }
ufs_reopen_path_mount_absent() { test "$1" = private-work; printf 'work\\n' >>EVENTS; }
ufs_reopen_restore_idle() { printf 'receiver\\n' >>EVENTS; }
'''.replace('EVENTS',shlex.quote(str(events))).replace('SCENARIO',shlex.quote(scenario)))
        if scenario in ('zombie-worker','live-worker'):
            worker=proc/'123';worker.mkdir();(worker/'comm').write_text('sh\n')
            fields=['0']*50;fields[0]='Z' if scenario=='zombie-worker' else 'S';fields[1]='1';fields[19]='456'
            (worker/'stat').write_text('123 (sh) '+' '.join(fields)+'\n')
        if 'helper' in scenario:
            helper=proc/'45';helper.mkdir();(helper/'comm').write_text('cryptsetup\n')
            if scenario=='active-helper':(helper/'exe').symlink_to(HELPER_DIRECTORY+'/cryptsetup')
            state='Z' if scenario=='zombie-helper' else 'S'
            (helper/'status').write_text('State:\t'+state+' (public model)\n')
        code=retirement_query(123).replace('/proc/',str(proc)+'/')
        if not args.busybox:
            code=code.replace('export PATH=/bin ', 'export PATH='+shlex.quote(os.environ['PATH'])+' ')
        code=code.replace('. /lib/ufs-reopen-policy.sh', ':')
        code=code.replace('. /lib/ufs-reopen-device.sh','. '+shlex.quote(str(guards)))
        code=code.replace('/bin/sh /libexec/ufs-image-restore-preflight.sh >/dev/null',
                          "printf 'preflight\\n' >>"+shlex.quote(str(events)))
        adapter='''bb() {
    case "$1:$2" in
        id:-u) printf '0\\n' ;;
        uname:-r) printf '7.3.0-rc7-shiba-ufs-restore1\\n' ;;
        readlink:-f) case "$3" in /bin/cryptsetup|/bin/e2fsck|/bin/dmsetup) printf '%s/%s\\n' QUALIFIED "${3##*/}" ;; *) return 99 ;; esac ;;
        *) NATIVE "$@" ;;
    esac
}'''.replace('QUALIFIED',shlex.quote(HELPER_DIRECTORY)).replace('NATIVE',native)
        code=code.replace('bb() { /bin/busybox "$@"; }',adapter)
        run=subprocess.run([*shell,'-c',code],capture_output=True,timeout=5)
        if scenario=='guard-failed':
            assert run.returncode!=0 and not run.stdout
            assert events.read_text()=='target\n'
        else:
            assert run.returncode==0,(scenario,run.returncode,run.stdout,run.stderr)
            assert parse_retirement(run.stdout,123,'456') is (scenario in ('absent','zombie-worker','zombie-helper'))
            assert events.read_text().splitlines()==['target','map','mount','work','receiver','preflight']
        checks+=1
print(json.dumps({'passed':True,'controls':checks,'scope':'actual query process scan/frame on private proc files; device guards/release/uid modeled; no target'}))
