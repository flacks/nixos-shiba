"""Actual one-use worker/report lifecycle; device operations are explicit models."""
from pathlib import Path
import argparse
import json
import os
import shlex
import subprocess
import tempfile

parser=argparse.ArgumentParser();parser.add_argument('--busybox');args=parser.parse_args()
shell=[args.busybox,'sh'] if args.busybox else ['/bin/sh']
native=shlex.quote(args.busybox) if args.busybox else 'command'
source=Path(__file__).resolve().parents[1]/'tools/ufs-reopen-device.sh'
assert source.is_file(), 'Cold-reopen device/one-use worker is missing'
with tempfile.TemporaryDirectory(prefix='shiba-reopen-worker-',dir='/dev/shm') as temporary:
    root=Path(temporary);script=root/'case.sh'
    script.write_text('''set -u
bb() { NATIVE "$@"; }
. SOURCE
events=
event() { events="$events $1"; }
ufs_reopen_paths() {
    ur_home=$REOPEN_HOME
    ur_work=$ur_home/work
    ur_mount=$ur_home/mnt
    ur_expected=$SHIBA_UFS_REOPEN_CIPHERTEXT_SHA256
}
ufs_reopen_gate() { event gate; test "$SCENARIO" != gate-fail; }
ufs_reopen_prepare() {
    event prepare; mkdir "$ur_work" "$ur_mount" || return
    test "$SCENARIO" != prepare-fail || return 37
}
ufs_reopen_hash() {
    event hash-$1; ur_last_sha=$ur_expected
    case "$SCENARIO:$1" in
        before-fail:before|after-fail:after) return 37 ;;
        before-mismatch:before|after-mismatch:after) ur_last_sha=dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd ;;
        before-invalid:before|after-invalid:after) ur_last_sha='bad"json' ;;
    esac
}
ufs_reopen_transaction() {
    event transaction
    test "$SCENARIO" != transaction-fail || return 37
    ur_wrong_rejected=1; ur_unlocked=1; ur_fsck_ok=1
    ur_payload_match=1; ur_closed=1
}
ufs_reopen_cleanup() {
    event cleanup
    test "$SCENARIO" != cleanup-fail || return 37
    ur_closed=1
}
ufs_reopen_work_cleanup() { event work-cleanup; test "$SCENARIO" != work-fail || return 37; }
if ufs_reopen_main; then rc=0; else rc=$?; fi
printf '%s\n' "$events"
exit "$rc"
'''.replace('SOURCE',shlex.quote(str(source))).replace('NATIVE',native))
    cases=['success','gate-fail','prepare-fail','before-fail','before-mismatch','before-invalid',
        'transaction-fail','cleanup-fail','after-fail','after-mismatch','after-invalid','work-fail']
    for scenario in cases:
        home=root/scenario
        env=dict(os.environ,REOPEN_HOME=str(home),SHIBA_UFS_REOPEN_CIPHERTEXT_SHA256='c'*64,SCENARIO=scenario)
        run=subprocess.run([*shell,str(script)],env=env,capture_output=True,text=True,timeout=8)
        assert run.returncode==(0 if scenario=='success' else 78 if scenario=='gate-fail' else 1),(
            scenario,run.returncode,run.stdout,run.stderr)
        events=run.stdout.split()
        if scenario=='gate-fail':
            assert not home.exists() and events==['gate'];continue
        raw=(home/'result.json').read_bytes();result=json.loads(raw)
        assert result['accepted'] is (scenario=='success') and result['write_commands']==0
        assert result['worker_pid']>0 and result['start_tick'].isdigit()
        assert (home/'result.json').stat().st_mode & 0o777==0o400
        assert 'cleanup' in events and events[-1]=='work-cleanup'
        if scenario in ('prepare-fail','before-fail','before-mismatch','before-invalid'):
            assert 'transaction' not in events and 'hash-after' not in events
        if scenario=='cleanup-fail':
            assert 'hash-after' not in events and result['mapping_closed']==0
        if scenario=='success':
            assert result['before_sha256']==result['after_sha256']=='c'*64
            assert result['cleanup_exit']==result['work_cleanup_exit']==0
            assert result['wrong_key_rejected']==result['unlocked']==result['fsck_ok']==result['payload_matches']==1
            assert result['mapping_closed']==1
        retry=subprocess.run([*shell,str(script)],env=env,capture_output=True,text=True,timeout=8)
        assert retry.returncode==78 and (home/'result.json').read_bytes()==raw
        assert retry.stdout.split()==['gate']
print(json.dumps({'passed':True,'cases':len(cases),'scope':'actual shell/claim/atomic report/private RAM; crypto/device/cleanup replies modeled; no block I/O'}))
