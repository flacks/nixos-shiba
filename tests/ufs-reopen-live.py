"""Actual live-adapter command/result wiring with public SSH response models."""
from pathlib import Path
import json
import subprocess
import sys

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from shiba_ufs_live import Connection

report=dict(kind='ufs-reopen',trial='mainline-ufs-image-restore-v1',worker_pid=123,start_tick='456',
    preparation_exit=0,before_exit=0,transaction_exit=0,cleanup_exit=0,after_exit=0,work_cleanup_exit=0,
    wrong_key_rejected=1,unlocked=1,fsck_ok=1,payload_matches=1,mapping_closed=1,
    expected_sha256='c'*64,before_sha256='c'*64,after_sha256='c'*64,write_commands=0,
    ciphertext_unchanged=True,accepted=True)
claim=dict(kind='ufs-reopen-claim',worker_pid=123,start_tick='456',expected_sha256='c'*64)
def encode(value):return (json.dumps(value)+'\n').encode('ascii')

class IO:
    def __init__(self):self.now=100
    def clock(self):return self.now
    def boot_uart(self,context):return b'public current UART model'

class Lease:
    deadline=550
    def __init__(self,scenario,io):self.calls=[];self.scenario=scenario;self.io=io
    def ssh(self,command,**options):
        if self.scenario=='delayed-preflight':self.io.now=151
        if options.get('before_submit'):options['before_submit']()
        self.calls.append((command,options))
        if options.get('tty'):
            assert 'test -t 0' in command and 'test -t 1' in command
            raw=b'SHIBA_UFS_HOST_PTY_V1\r\n/dev/pts/0\r\nSHIBA_UFS_HOST_PTY_END\r\n'
            if self.scenario=='bad-pty':raw=raw.replace(b'/dev/pts/0',b'not a tty')
        elif len(self.calls)==1:
            assert '/libexec/ufs-reopen-worker.sh' in command and 'c'*64 in command
            assert not any(word in command for word in ('timeout','kill ','luksFormat','pwrite','&\n'))
            value=dict(report)
            if self.scenario=='negative-clean':value.update(transaction_exit=1,payload_matches=0,accepted=False)
            if self.scenario=='wrong-checkpoint':value.update(expected_sha256='d'*64)
            rc=0 if value['accepted'] else 1
            if self.scenario=='bad-exit':rc=137
            raw=b'SHIBA_UFS_REOPEN_RESULT_V1\n'+f'exit={rc}\n'.encode()+encode(claim)+encode(value)+b'SHIBA_UFS_REOPEN_RESULT_END\n'
        else:
            assert '/proc/123/stat' in command and 'ufs_reopen_map_absent' in command
            active=1 if self.scenario=='active-helper' else 0
            raw=f'SHIBA_UFS_REOPEN_RETIRED_V1\n7.3.0-rc7-shiba-ufs-restore1\nabsent\nactive_helpers={active}\nSHIBA_UFS_REOPEN_RETIRED_END\n'.encode()
        return subprocess.CompletedProcess([],0,raw,b'')

checks=0
for scenario in ('success','negative-clean','short-window','delayed-preflight','wrong-checkpoint','bad-exit','active-helper'):
    io=IO();lease=Lease(scenario,io)
    connection=Connection(io,lease,{'role':'restore'},'restore-reopen')
    assert callable(getattr(connection,'reopen',None)), 'Missing bounded live reopen adapter'
    connection.feed_remaining=70000;connection.feed_checked_monotonic=100
    if scenario=='short-window':io.now=151
    try:result=connection.reopen('c'*64)
    except ValueError:
        assert scenario not in ('success','negative-clean')
        if scenario in ('short-window','delayed-preflight'):assert lease.calls==[]
    else:
        assert scenario in ('success','negative-clean')
        assert result['worker_retired'] and result['cleanup_verified']
        assert result['result']['accepted'] is (scenario=='success')
        assert len(lease.calls)==2
    checks+=1
for scenario in ('success','bad-pty'):
    io=IO();lease=Lease(scenario,io);connection=Connection(io,lease,{'role':'restore'},'gate-read')
    try:result=connection.pty()
    except ValueError:assert scenario=='bad-pty'
    else:assert scenario=='success' and result is True
    checks+=1
print(json.dumps({'passed':True,'controls':checks,'scope':'actual adapter/frame/retirement/PTY parser; SSH/UART/network responses modeled, no device'}))
