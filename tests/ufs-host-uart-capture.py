"""Actual root-owned PTY RX/log/bounds; never opens a physical serial device."""
from pathlib import Path
import json
import os
import pty
import select
import signal
import subprocess
import sys
import tempfile
import time

assert os.geteuid()==0,'Run only this private PTY fixture via sudo -n'
script=Path(__file__).resolve().parents[1]/'tools'/'shiba_uart_capture.py'
assert script.is_file(),'Missing bounded UART capture'
checks=[]
children=[];descriptors=[];pidfds=[]


def until(predicate,seconds=5):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        value=predicate()
        if value:return value
        time.sleep(.02)
    raise AssertionError('Private UART fixture timed out')


with tempfile.TemporaryDirectory(prefix='shiba-uart-fixture-',dir='/dev/shm') as temporary:
    fixture_home=Path(temporary)
    owner=int(os.environ.get('SUDO_UID',os.getuid()));group=int(os.environ.get('SUDO_GID',os.getgid()))
    def prepared(name,seconds=3,byte_limit=4096,hold_slave=False):
        folder=fixture_home/name;folder.mkdir(mode=0o700);os.chown(folder,owner,group)
        master,slave=pty.openpty();descriptors.append(master)
        device=os.ttyname(slave)
        if hold_slave:descriptors.append(slave)
        else:os.close(slave)
        argv=[sys.executable,'-B',str(script),str(folder),device,'--seconds',str(seconds),
              '--byte-limit',str(byte_limit),'--plan-sha256','a'*64,'--test-pty']
        return folder,master,argv
    def spawn(argv):
        process=subprocess.Popen(argv,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        children.append(process)
        return process
    def ready(process,folder):
        def observed():
            if process.poll() is not None:
                raise AssertionError(('Reader exited before ready',process.communicate()))
            path=folder/'uart-reader.json'
            return json.loads(path.read_text()) if path.exists() else None
        value=until(observed)
        assert value['pid']==process.pid and value['plan_sha256']=='a'*64
        lines=Path('/proc/'+str(process.pid)+'/fdinfo/'+str(value['fd'])).read_text().splitlines()
        flags=int(next(line.split()[1] for line in lines if line.startswith('flags:')),8)
        assert flags & os.O_ACCMODE == os.O_RDONLY
        return value
    def finish(process,folder,reason,expected_exit):
        output,error=process.communicate(timeout=4)
        assert process.returncode==expected_exit,(reason,error,output)
        result=json.loads((folder/'uart-reader-result.json').read_text())
        assert result['reason']==reason and result['serial_bytes_written']==0,result
        assert (folder/'uart-screen.private.log').stat().st_uid==owner
        assert (folder/'uart-screen.private.log').stat().st_mode & 0o777 == 0o600
        return result
    try:
        folder,master,argv=prepared('raw-stop')
        process=spawn(argv);identity=ready(process,folder)
        payload=b'public RX\x00\xff\r\n\x11\x13\x03\x1a\n'
        os.write(master,payload)
        until(lambda:(folder/'uart-screen.private.log').stat().st_size==len(payload))
        os.set_blocking(master,False)
        try:echo=os.read(master,4096)
        except BlockingIOError:echo=b''
        assert not echo,'Collector echoed or transmitted on the PTY'
        process.send_signal(signal.SIGTERM)
        result=finish(process,folder,'signal-stop',0)
        assert (folder/'uart-screen.private.log').read_bytes()==payload and result['bytes']==len(payload)
        checks.append('raw binary RX, actual O_RDONLY FD, no echo/TX, delegated private log, graceful signal')
        old=(folder/'uart-reader-result.json').read_bytes()
        repeated=spawn(argv);output,error=repeated.communicate(timeout=3)
        assert repeated.returncode!=0 and (folder/'uart-reader-result.json').read_bytes()==old
        assert (folder/'uart-screen.private.log').read_bytes()==payload
        checks.append('one-use capture directory cannot restart or overwrite')

        folder,master,argv=prepared('time-limit',seconds=.3)
        process=spawn(argv);ready(process,folder)
        result=finish(process,folder,'time-limit',1)
        assert .3<=result['elapsed_seconds']<2
        checks.append('intrinsic finite reader time limit')

        folder,master,argv=prepared('byte-limit',byte_limit=16)
        process=spawn(argv);ready(process,folder);os.write(master,b'x'*128)
        result=finish(process,folder,'byte-limit',1)
        assert result['bytes']==16 and (folder/'uart-screen.private.log').read_bytes()==b'x'*16
        checks.append('intrinsic exact byte cap without extra serial reads')

        folder,master,argv=prepared('stop-request')
        process=spawn(argv);ready(process,folder)
        (folder/'uart-stop').touch()
        finish(process,folder,'stop-request',0)
        checks.append('explicit stop request retires reader')

        folder,master,argv=prepared('held-slave',hold_slave=True)
        process=spawn(argv);output,error=process.communicate(timeout=4)
        assert process.returncode!=0 and not (folder/'uart-reader.json').exists()
        result=json.loads((folder/'uart-reader-result.json').read_text())
        assert result['serial_opened'] is False and result['bytes']==0,result
        checks.append('existing reader refused before serial open/configuration')

        for index,option,bad in ((0,'--seconds','0'),(1,'--seconds','nan'),(2,'--seconds','5401'),
                                 (3,'--byte-limit','0'),(4,'--byte-limit','67108865'),
                                 (5,'--plan-sha256','A'*64),(6,'device','/dev/null')):
            folder,master,argv=prepared('invalid-'+str(index))
            argv[4 if option=='device' else argv.index(option)+1]=bad
            process=spawn(argv);output,error=process.communicate(timeout=3)
            assert process.returncode==2 and not (folder/'capture-attempt.json').exists(),(option,bad,error)
            checks.append('invalid scope refused before reservation: '+option+'='+bad)
        folder,master,argv=prepared('shared-folder')
        folder.chmod(0o755)
        process=spawn(argv);output,error=process.communicate(timeout=3)
        assert process.returncode==2 and not (folder/'capture-attempt.json').exists()
        checks.append('nonprivate capture folder refused')

        folder,master,argv=prepared('parent-death')
        parent_code='''from pathlib import Path
import os,subprocess,time
p=subprocess.Popen(ARGV,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
deadline=time.monotonic()+5
while not Path(READY).exists():
    assert p.poll() is None
    assert time.monotonic()<deadline
    time.sleep(.01)
while not Path(PERMIT).exists():
    assert time.monotonic()<deadline
    time.sleep(.01)
os._exit(0)
'''.replace('ARGV',repr(argv)).replace('READY',repr(str(folder/'uart-reader.json'))).replace('PERMIT',repr(str(folder/'permit-parent-exit')))
        parent=spawn([sys.executable,'-B','-c',parent_code])
        until(lambda:(folder/'uart-reader.json').exists())
        reader=json.loads((folder/'uart-reader.json').read_text())
        pidfd=os.pidfd_open(reader['pid']);pidfds.append(pidfd)
        (folder/'permit-parent-exit').touch()
        parent.communicate(timeout=3);assert parent.returncode==0
        assert select.select([pidfd],[],[],3)[0],'Reader survived its direct parent'
        result=json.loads((folder/'uart-reader-result.json').read_text())
        assert result['reason']=='parent-exit' and result['serial_bytes_written']==0,result
        checks.append('kernel parent-death signal retires orphan reader')
    finally:
        for process in children:
            if process.poll() is None:process.kill()
            process.communicate(timeout=3)
        for descriptor in pidfds:
            if not select.select([descriptor],[],[],0)[0]:signal.pidfd_send_signal(descriptor,signal.SIGKILL)
            os.close(descriptor)
        for descriptor in descriptors:os.close(descriptor)
print(json.dumps({'controls_passed':len(checks),
                  'scope':'actual root-owned private PTY/proc FD ownership/raw RX/no echo/time+byte limits/parent death; no physical UART or device'}))
