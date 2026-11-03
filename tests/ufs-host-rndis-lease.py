"""Actual RNDIS lease control flow with private sysfs and modeled ip/SSH calls."""
from pathlib import Path
import base64
import json
import math
import os
import stat
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import shiba_ufs_rndis as lease
from shiba_watchdog_host import find_interface
from shiba_ufs_observe import PROFILES

checks=[]
blob=b'\0\0\0\x0bssh-ed25519\0\0\0\x20'+b'x'*32
key='ssh-ed25519 '+base64.b64encode(blob).decode()
profile=PROFILES['restore']
uart=('Linux version '+profile['release']+' fixture\nSHIBA_MAINLINE_VARIANT variant='+profile['trial']+'\n'+
      'SHIBA_MAINLINE_INIT_REACHED trial='+profile['trial']+' release='+profile['release']+'\n'+
      'SHIBA_DEBUG_SSH_HOST_KEY trial='+profile['trial']+' key='+key+'\n').encode()
cases = (
    'initial-delay', 'never-attached', 'initial-deadline', 'late-identification',
    'absent-after-pin', 'ambiguous-initial',
    'success', 'pty', 'initially-up', 'rename-before-address', 'rename-after-address',
    'applied-timeout', 'renamed-applied-timeout', 'different-index', 'different-device',
    'ipv4-collision', 'selected-ipv4', 'wrong-route', 'ssh-failure', 'command-expired',
    'cleanup-failure', 'changed-key', 'tty-upload', 'admission-expired', 'admission-accepted',
)
with tempfile.TemporaryDirectory(prefix='shiba-rndis-lease-',dir='/dev/shm') as temporary:
    fixture_home=Path(temporary)
    for kind in cases:
        folder=fixture_home/kind;folder.mkdir(mode=0o700)
        net=folder/'net';net.mkdir()
        usb=folder/'usb';usb.mkdir()
        other=folder/'other-usb';other.mkdir()
        for device in (usb,other):
            for name,value in {'idVendor':'1d6b','idProduct':'0104','serial':'shiba-ufs-restore1'}.items():
                (device/name).write_text(value+'\n')
            (device/'interface').mkdir()
        current=[net/'shiba'];current[0].mkdir()
        (current[0]/'address').write_text('02:68:00:00:00:01\n')
        (current[0]/'ifindex').write_text('42\n')
        (current[0]/'device').symlink_to(usb/'interface')
        clock=[100.0];active=[];up=[kind=='initially-up'];mutations=[];ssh=[];calls=[];in_ssh=[False];admissions=[]
        preselected=[{'family':'inet','local':'192.0.2.1','prefixlen':24}] if kind=='selected-ipv4' else []
        discovery_calls = []
        sleeps = []
        if kind == 'ambiguous-initial':
            duplicate = net / 'duplicate'
            duplicate.mkdir()
            (duplicate / 'address').write_text('02:68:00:00:00:01\n')
            (duplicate / 'ifindex').write_text('43\n')
            (duplicate / 'device').symlink_to(other / 'interface')
        def identify(**kwargs):
            discovery_calls.append(clock[0])
            if kind == 'initial-delay' and len(discovery_calls) <= 2:
                return None
            if kind in ('never-attached', 'initial-deadline'):
                return None
            if kind == 'absent-after-pin' and len(discovery_calls) > 1:
                return None
            if kind == 'late-identification' and len(discovery_calls) == 1:
                clock[0] += 31
            return find_interface(net, **kwargs)
        def sleep(seconds):
            assert 0 < seconds <= 0.1
            sleeps.append(seconds)
            clock[0] += seconds
        def rename():
            target=current[0].with_name('renamed');current[0].rename(target);current[0]=target
        def address():
            return dict(ifindex=int((current[0]/'ifindex').read_text()),ifname=current[0].name,
                        flags=['UP'] if up[0] else [],addr_info=preselected+[
                            {'family':'inet','local':'172.16.88.1','prefixlen':30} for unused in active])
        def runner(argv,timeout,**kwargs):
            assert timeout>0;calls.append(list(argv));out=b'';code=0
            if argv==['ip','-j','address','show']:
                extra=[dict(ifindex=99,ifname='other',flags=['UP'],addr_info=[
                    dict(family='inet',local='172.16.88.1',prefixlen=30)])] if kind=='ipv4-collision' else []
                out=json.dumps([address(),*extra]).encode()
            elif argv[:5]==['ip','-j','address','show','dev']:
                assert argv[-1]==current[0].name
                out=json.dumps([address()]).encode()
                if kind=='rename-before-address' and not mutations: rename()
                if kind=='different-index' and not mutations: (current[0]/'ifindex').write_text('43\n')
                if kind=='different-device' and not mutations:
                    (current[0]/'device').unlink();(current[0]/'device').symlink_to(other/'interface')
            elif argv[:4]==['ip','-j','route','get']:
                if kind=='admission-expired' and in_ssh[0]:clock[0]+=30
                out=json.dumps([dict(dst='172.16.88.2',dev='other' if kind=='wrong-route' else current[0].name,
                                     **{'from':'172.16.88.1'})]).encode()
            elif argv[:3]==['sudo','-n','ip']:
                assert argv[argv.index('dev')+1]==current[0].name,('stale mutation name',kind,argv,current[0].name)
                mutations.append(list(argv))
                if argv[3:5]==['link','set']:
                    up[0]=argv[-1]=='up'
                elif argv[3:5]==['address','add']:
                    active.append(True)
                    if kind in ('rename-after-address','renamed-applied-timeout'): rename()
                    if kind in ('applied-timeout','renamed-applied-timeout'):
                        raise subprocess.TimeoutExpired(argv,timeout)
                elif argv[3:5]==['address','del']:
                    if kind=='cleanup-failure':code=1
                    else:active.clear()
                else:raise AssertionError(argv)
            elif argv[0]=='ssh':
                ssh.append(list(argv));assert active and up[0]
                assert 'StrictHostKeyChecking=yes' in argv and 'ForwardAgent=no' in argv
                if kind=='pty':
                    assert '-tt' in argv and stat.S_ISFIFO(os.fstat(kwargs['stdin']).st_mode)
                else:assert '-T' in argv
                assert 'HostKeyAlias=shiba-ufs-restore-'+('a'*64) in argv
                assert (folder/'ssh-known_hosts').read_text()=='shiba-ufs-restore-'+('a'*64)+' '+key+'\n'
                if kind=='ssh-failure':code=255
                if kind=='command-expired':clock[0]=951
                out=b'fixture-authenticated-response\n'
            else:raise AssertionError(argv)
            return subprocess.CompletedProcess(argv,code,out,b'')
        error=None
        deadline = 100.25 if kind == 'initial-deadline' else 950
        transport = lease.RNDISLease(
            folder, 'restore', 'a' * 64, uart, deadline,
            runner=runner, identify=identify, clock=lambda: clock[0],
        )
        transport.sleep = sleep
        try:
            with transport:
                if kind=='changed-key':
                    path=folder/'ssh-known_hosts';path.chmod(0o600);path.write_text('changed\n');path.chmod(0o400)
                reader=None
                try:
                    if kind=='tty-upload': reader=os.open('/dev/null',os.O_RDONLY)
                    options={}
                    if kind.startswith('admission-'):
                        in_ssh[0]=True;clock[0]=800
                        def admission():
                            admissions.append(transport.deadline-clock[0])
                            if transport.deadline-clock[0]<130:raise ValueError('Original-upload reserve expired')
                        options['before_submit']=admission
                    response=transport.ssh('fixture-command',stdin=reader,tty=kind in ('pty','tty-upload'),**options)
                    assert response.stdout==b'fixture-authenticated-response\n'
                finally:
                    if reader is not None:os.close(reader)
        except (ValueError,RuntimeError,OSError,subprocess.TimeoutExpired) as exception:
            error=type(exception).__name__
        success = kind in (
            'initial-delay', 'success', 'pty', 'initially-up',
            'rename-before-address', 'rename-after-address', 'admission-accepted',
        )
        assert (error is None)==success,(kind,error,transport.events)
        assert not active or kind=='cleanup-failure',(kind,active)
        if kind not in ('different-index','different-device','cleanup-failure'):
            assert up[0]==(kind=='initially-up'),(kind,up)
        if kind in ('different-index','different-device','ipv4-collision','selected-ipv4'):
            assert not mutations and not ssh,kind
        if kind in ('never-attached', 'initial-deadline', 'late-identification',
                    'absent-after-pin', 'ambiguous-initial'):
            assert not calls and not mutations and not ssh, kind
        if kind == 'initial-delay':
            assert sleeps == [0.1, 0.1]
            assert math.isclose(clock[0], 100.2)
        if kind == 'never-attached':
            assert math.isclose(clock[0], 130)
        if kind == 'initial-deadline':
            assert math.isclose(clock[0], deadline)
        if kind in ('late-identification', 'absent-after-pin', 'ambiguous-initial'):
            assert not sleeps, kind
        if kind in ('wrong-route','changed-key','tty-upload'):assert not ssh,kind
        if kind=='ssh-failure':
            failures=[response for response in transport.responses if response.returncode==255]
            assert len(failures)==1 and failures[0].stdout==b'fixture-authenticated-response\n'
        if kind=='command-expired':assert transport.cleanup_errors==[],transport.cleanup_errors
        if kind=='cleanup-failure':assert transport.cleanup_errors
        if kind=='admission-expired':assert not ssh and admissions==[120] and not transport.cleanup_errors
        if kind=='admission-accepted':assert len(ssh)==1 and admissions==[150]
        if success:
            count=len(calls)
            try:
                with lease.RNDISLease(folder,'restore','a'*64,uart,950,runner=runner,identify=identify,clock=lambda:clock[0]):
                    raise AssertionError('Reused network attempt accepted')
            except FileExistsError:pass
            assert len(calls)==count
        checks.append(kind)
    for bad in (float('inf'),float('nan'),10000,99,True):
        try: lease.RNDISLease(fixture_home,'restore','a'*64,uart,bad,clock=lambda:100)
        except ValueError:checks.append('finite bounded deadline '+repr(bad))
        else:raise AssertionError('Accepted unbounded/expired deadline')
print(json.dumps({'controls_passed':len(checks),
                  'scope':'actual lease/cleanup/key files and real finder on private sysfs; ip/SSH/time modeled; no live host network/device'}))
