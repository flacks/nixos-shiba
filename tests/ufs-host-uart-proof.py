"""Actual owned-PTY reader liveness/slices; kernel records remain public models."""
from pathlib import Path
import json
import os
import pty
import signal
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

assert os.geteuid()==0,'Private PTY/proc fixture requires sudo -n'
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import shiba_uart_proof as proof

checks=[]


def refused(label,call):
    try:call()
    except (ValueError,OSError):checks.append(label)
    else:raise AssertionError('Accepted invalid UART proof: '+label)


with tempfile.TemporaryDirectory(prefix='shiba-uart-proof-',dir='/dev/shm') as temporary:
    folder=Path(temporary)
    owner=int(os.environ.get('SUDO_UID',os.getuid()));group=int(os.environ.get('SUDO_GID',os.getgid()))
    folder.chmod(0o700);os.chown(folder,owner,group)
    master,slave=pty.openpty();device=os.ttyname(slave);os.close(slave)
    collector=Path(__file__).resolve().parents[1]/'tools'/'shiba_uart_capture.py'
    process=subprocess.Popen([sys.executable,'-B',str(collector),str(folder),device,
        '--seconds','10','--byte-limit','4096','--plan-sha256','a'*64,'--test-pty'],
        stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    def wait_for(predicate):
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            if process.poll() is not None:raise AssertionError(process.communicate())
            value=predicate()
            if value:return value
            time.sleep(.02)
        raise AssertionError('Live proof fixture timed out')
    def inspect(**kwargs):return proof.inspect_capture(folder,'a'*64,test_pty=True,**kwargs)
    try:
        wait_for(lambda:(folder/'uart-state.json').exists())
        observed=inspect(minimum_remaining=2)
        assert observed['live'] is True and observed['pid']==process.pid and observed['end_offset']==0
        checks.append('live PID/start/FD/log/parent/deadline from actual reader')
        identity_path=folder/'uart-reader.json';saved=identity_path.read_bytes()
        changed=json.loads(saved);changed['process_group']+=1
        identity_path.write_text(json.dumps(changed)+'\n')
        refused('declared process group must match live job',lambda:inspect())
        identity_path.write_bytes(saved)
        real_flags=proof._flags
        def delayed_flags(path):
            time.sleep(.08)
            return real_flags(path)
        required=observed['deadline_monotonic']-time.monotonic()-.04
        with patch.object(proof,'_flags',delayed_flags):
            refused('remaining budget must still hold at return',lambda:inspect(minimum_remaining=required))
        def stale_flags(path):
            if path.name==str(json.loads(saved)['fd']):time.sleep(3.1)
            return real_flags(path)
        with patch.object(proof,'_flags',stale_flags):
            refused('state freshness must still hold at return',lambda:inspect())
        refused('private PTY cannot masquerade as physical UART',lambda:proof.inspect_capture(folder,'a'*64))
        refused('plan mismatch',lambda:proof.inspect_capture(folder,'b'*64,test_pty=True))
        refused('insufficient remaining capture budget',lambda:inspect(minimum_remaining=20))
        first=b'public epoch one\n'
        os.write(master,first)
        wait_for(lambda:(folder/'uart-screen.private.log').stat().st_size==len(first))
        observed=inspect()
        assert proof.read_slice(folder,observed,0)==first
        checks.append('exact owned inode snapshot prefix')
        second=b'public epoch two\n'
        os.write(master,second)
        wait_for(lambda:(folder/'uart-screen.private.log').stat().st_size==len(first+second))
        observed=inspect()
        assert proof.read_slice(folder,observed,len(first))==second
        refused('offset past snapshot',lambda:proof.read_slice(folder,observed,len(first+second)+1))
        refused('boolean offset',lambda:proof.read_slice(folder,observed,True))
        checks.append('fresh per-boot byte offset')
        log=folder/'uart-screen.private.log';old=folder/'old-log'
        log.rename(old);log.write_bytes(first+second);log.chmod(0o600);os.chown(log,owner,group)
        refused('same-content path replacement',lambda:proof.read_slice(folder,observed,0))
        refused('reader no longer owns named log inode',lambda:inspect())
        log.unlink();old.rename(log)
        process.send_signal(signal.SIGSTOP)
        refused('stopped reader cannot qualify',lambda:inspect())
        process.send_signal(signal.SIGCONT)
        (folder/'uart-stop').touch()
        process.communicate(timeout=3);assert process.returncode==0
        refused('terminal reader receipt is not liveness',lambda:inspect())
    finally:
        if process.poll() is None:process.kill()
        process.communicate(timeout=3);os.close(master)

restore='7.3.0-rc7-shiba-ufs-restore1';filesystem='7.3.0-rc7-shiba-ufs-fs1'
def banners(*releases):return ''.join('Linux version '+release+' fixture\n' for release in releases).encode()
assert proof.kernel_sequence(banners(restore,filesystem,restore),['restore','filesystem','restore'])==[restore,filesystem,restore]
assert proof.kernel_sequence(banners(restore,restore),['restore','filesystem','restore'])==[restore,restore]
checks.append('observed kernels follow submitted roles, including a failed boot without a banner')
for label,raw,roles in (
    ('stock kernel',banners(restore,'6.1.99-android'),['restore','filesystem']),
    ('extra boot',banners(restore,filesystem,restore,restore),['restore','filesystem','restore']),
    ('wrong order',banners(restore,restore,filesystem),['restore','filesystem','restore']),
    ('malformed producer',banners(restore)+b' junk Linux version '+filesystem.encode()+b'\n',['restore','filesystem']),
    ('partial producer',banners(restore)+b'Linux version ',['restore','filesystem']),
    ('missing gate',banners(filesystem),['restore','filesystem']),
    ('bare banner stem',banners(restore)+b'Linux version\n',['restore','filesystem']),
    ('tab after stem',banners(restore)+b'Linux version\t6.1.177-android\n',['restore','filesystem']),
    ('tab in stem',banners(restore)+b'Linux\tversion 6.1.177-android\n',['restore','filesystem']),
    ('control in stem',banners(restore)+b'Linux\x1fversion 6.1.177-android\n',['restore','filesystem']),
    ('case altered stem',banners(restore)+b'LINUX VERSION 6.1.177-android\n',['restore','filesystem']),
    ('collapsed stem',banners(restore)+b'Linuxversion 6.1.177-android\n',['restore','filesystem']),
):refused(label,lambda raw=raw,roles=roles:proof.kernel_sequence(raw,roles))
print(json.dumps({'controls_passed':len(checks),
                  'scope':'actual private rootPTY/PID+FD liveness/log slices; kernel release sequence modeled; no physical UART/device'}))
