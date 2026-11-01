#!/usr/bin/env python3
"""Actual adapter parsing/files; device responses are explicit byte models."""
from pathlib import Path
from contextlib import contextmanager
import hashlib
import base64
import json
import os
import subprocess
import sys
import tempfile

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
try:
    from shiba_ufs_live import LiveIO, ANDROID, private_json, uart_mux_record
except ImportError:
    raise AssertionError('The frozen workflow has no live transport adapter') from None

SERIAL='PUBLICSHIBA123'
BINDING=hashlib.sha256(SERIAL.encode()).hexdigest()


def main():
    checks=0
    def refuse(call):
        try:call()
        except (ValueError,FileExistsError):return
        raise AssertionError('Invalid live transport evidence was accepted')
    calls=[]
    def runner(argv,timeout,**kwargs):
        calls.append(argv)
        if argv==['adb','devices']:
            return subprocess.CompletedProcess(argv,0,b'List of devices attached\n01234567\tdevice\n'+SERIAL.encode()+b'\tdevice\n\n',b'')
        if argv[:4]==['adb','-s',SERIAL,'shell']:
            assert argv[4:6]==['-T','getprop'] and argv[6] in ANDROID
            return subprocess.CompletedProcess(argv,0,(ANDROID[argv[6]]+'\n').encode(),b'')
        raise AssertionError('Unexpected device operation: '+repr(argv))
    with tempfile.TemporaryDirectory(prefix='shiba-live-adapter-model-') as temp:
        root=Path(temp)
        io=LiveIO(root,{'target_binding':BINDING},'a'*64,'android-final',None,runner=runner)
        assert io.android_final()=={'android_b_verified':True,'properties':ANDROID}
        assert len(calls)==8
        assert not any('gsm.' in arg or 'reboot'==arg for call in calls for arg in call)
        checks+=1
    for scenario in ('unauthorized','wrong-device','duplicate','changed-build'):
        with tempfile.TemporaryDirectory(prefix='shiba-adb-negative-model-') as temp:
            def bad_runner(argv,timeout,**kwargs):
                if argv==['adb','devices']:
                    row=(SERIAL+'\tunauthorized\n' if scenario=='unauthorized' else
                         'DIFFERENTSHIBA\tdevice\n' if scenario=='wrong-device' else
                         SERIAL+'\tdevice\nEXTRASHIBA12\tdevice\n' if scenario=='duplicate' else SERIAL+'\tdevice\n')
                    raw=('List of devices attached\n'+row+'\n').encode()
                else:
                    key=argv[-1];raw=((ANDROID[key] if key!='ro.build.version.incremental' else 'changed')+'\n').encode()
                return subprocess.CompletedProcess(argv,0,raw,b'')
            io=LiveIO(Path(temp),{'target_binding':BINDING},'a'*64,'android-final',None,runner=bad_runner)
            refuse(io.android_final);checks+=1
    # Exercise the composed SSH readback command without a network or block device.
    from shiba_ufs_live import Connection
    with tempfile.TemporaryDirectory(prefix='shiba-ssh-adapter-model-') as temp:
        root=Path(temp)
        io=LiveIO(root,{'target_binding':BINDING},'a'*64,'gate-read',None,clock=lambda:100)
        io.boot_uart=lambda context:b'modeled live UART; observer framing tested separately\n'
        class Lease:
            deadline=550
            def ssh(self,command,**kwargs):
                assert command.startswith('/bin/busybox timeout -s KILL 60 /bin/sh -c ')
                assert 'ufs_host_readback gate' in command
                assert 'iflag=direct' in command and '/dev/sda13' in command
                return subprocess.CompletedProcess([],0,(json.dumps(dict(original_sha256='e'*64,
                    bytes=67108864,read_only=True,receiver_unused=True))+'\n').encode(),b'')
        connection=Connection(io,Lease(),{'role':'restore','boot_nonce':'c'*64},'gate-read')
        assert connection.readback(unused=True)['original_sha256']=='e'*64
        checks+=1
    with tempfile.TemporaryDirectory(prefix='shiba-upload-adapter-model-') as temp:
        root=Path(temp);public=b'-'*64+b'\nPUBLIC MODEL BODY; original sealing is qualified separately'
        io=LiveIO(root,{'target_binding':BINDING,'originals':['public-model']},'a'*64,'restore-upload',None,clock=lambda:100)
        io.boot_uart=lambda context:b'modeled current UART\n'
        @contextmanager
        def packet_loader(path,checkpoint):
            assert path=='public-model' and checkpoint is None
            fd=os.memfd_create('public-controller-model',os.MFD_CLOEXEC)
            try:os.write(fd,public);os.lseek(fd,0,os.SEEK_SET);yield fd
            finally:os.close(fd)
        class Receiver:
            deadline=550
            def ssh(self,command,**kwargs):
                if kwargs.get('before_submit') is not None:kwargs['before_submit']()
                assert command=='export SHIBA_DEBUG_TRIAL=mainline-ufs-image-restore-v1; exec /bin/shiba-ufs-image-receive'
                assert kwargs['stdin'] is not None and not kwargs.get('tty',False)
                assert os.read(kwargs['stdin'],4096)==public and os.read(kwargs['stdin'],1)==b''
                return subprocess.CompletedProcess([],0,b'{"ready_published":1}\n',b'')
        connection=Connection(io,Receiver(),{'role':'restore'},'restore-upload',packet_loader=packet_loader)
        connection.feed_remaining=30000
        connection.feed_checked_monotonic=100
        assert connection.upload(None)=={'exit':0}
        checks+=1
        connection.feed_remaining=100
        refuse(lambda:connection.upload(None));checks+=1
        for delayed,feed in ((500,30000),(101,13050)):
            io.clock=lambda:100
            @contextmanager
            def delayed_loader(path,checkpoint):
                with packet_loader(path,checkpoint) as descriptor:
                    io.clock=lambda:delayed
                    yield descriptor
            connection.packet_loader=delayed_loader;connection.feed_remaining=feed
            refuse(lambda:connection.upload(None));checks+=1
    with tempfile.TemporaryDirectory(prefix='shiba-preboot-adapter-model-') as temp:
        root=Path(temp);uart=root/'uart';uart.mkdir(mode=0o700)
        log=uart/'uart-screen.private.log';log.write_bytes(b'old kernel bytes\n');log.chmod(0o600)
        info=log.stat()
        proof=dict(kind='shiba-uart-live-v1',live=True,plan_sha256='a'*64,pid=999,start_tick='123',
            log_dev=info.st_dev,log_inode=info.st_ino,log_owner=os.getuid(),end_offset=info.st_size,
            checked_monotonic=100.0,deadline_monotonic=5000.0,byte_limit=67108864)
        preboot_calls=[]
        def fb_runner(argv,timeout,**kwargs):
            preboot_calls.append(argv)
            assert argv[:4]==['fastboot','-s',SERIAL,'oem']
            if argv[4:]==['uart']:
                output=b'(bootloader) enabled\n'
            else:
                assert argv[4:]==['uart','mux']
                with log.open('ab') as stream:stream.write(b'[FB] Accept cmd:oem uart mux\n')
                output=b'(bootloader) [*] apc\n'
            return subprocess.CompletedProcess(argv,0,b'',output)
        io=LiveIO(root,{'target_binding':BINDING},'a'*64,'gate-boot',None,runner=fb_runner,clock=lambda:100)
        io.firmware=type('Firmware',(),{'serial':SERIAL})()
        def snapshot(minimum_remaining=0):return proof|{'end_offset':log.stat().st_size}
        io.capture=snapshot
        nonce=io.prepare_boot('gate-boot')
        context=json.loads((root/'gate-boot.json').read_text())
        assert len(nonce)==64 and context['boot_nonce']==nonce and context['start_offset']>info.st_size
        assert context['monotonic']==100 and context['role']=='restore'
        assert io.slice(context['start_offset'])[1]==b''
        try:io.prepare_boot('gate-boot')
        except FileExistsError:pass
        else:raise AssertionError('A preboot context was overwritten')
        assert len(preboot_calls)==2,'Repeated boot preparation issued extra firmware queries'
        checks+=1
    for status,mux,query_uart,accepted in (
        (b'(bootloader) enabled\r\n',b'(bootloader) [*] apc\r\n',b'[FB] Accept cmd:oem uart mux\r\n',True),
        (b'(bootloader) enabled\r\n',b'(bootloader) [*] apc\r\n',b'[ 715.742778] [I] [FB] Accept cmd:oem uart mux\r\n',True),
        (b'(bootloader) enabled\n(bootloader) disabled\n',b'(bootloader) [*] apc\n',b'[FB] Accept cmd:oem uart mux\n',False),
        (b'(bootloader) enabled\n',b'(bootloader) [*] apc\n(bootloader) [*] aoc\n',b'[FB] Accept cmd:oem uart mux\n',False),
        (b'(bootloader) enabled\n',b'(bootloader) [*] apc\n',b'[FB] Accept cmd:oem uart mux aoc\n',False),
        (b'(bootloader) enabled\n',b'(bootloader) [*] apc\n',b'[FB] Accept cmd:oem uart muxjunk\n',False)):
        with tempfile.TemporaryDirectory(prefix='shiba-uart-query-model-') as temp:
            root=Path(temp)
            def query(argv,**kwargs):
                return subprocess.CompletedProcess(argv,0,b'',mux if argv[-1]=='mux' else status)
            io=LiveIO(root,{'target_binding':BINDING},'a'*64,'gate-boot',None,runner=query,clock=lambda:100)
            io.firmware=type('Firmware',(),{'serial':SERIAL})()
            io.capture=lambda *args,**kwargs:proof
            io.slice=lambda *args,**kwargs:(proof,query_uart)
            try:io.prepare_boot('gate-boot')
            except ValueError:assert not accepted
            else:assert accepted
            checks+=1
    query=b'[FB] Accept cmd:oem uart mux'
    for raw in (query+b'\n',query+b'\r\n',b'[0.000001] [I] '+query+b'\n',
                b'other status\n[ 715.742778] [I] '+query+b'\r\ntrailer\n'):
        assert uart_mux_record(raw) is not None;checks+=1
    for raw in (query+b' aoc\n',query+b'junk\n',query+b'\n'+query+b'\n',
                b'[ 715.74277] [I] '+query+b'\n',b'[ 715.742778] [i] '+query+b'\n',
                b'garbage '+query+b'\n',query,b'[ 715.742778] [I] '+query+b' extra\r\n'):
        refuse(lambda:uart_mux_record(raw));checks+=1
    assert uart_mux_record(b'') is None and uart_mux_record(b'other status\n') is None;checks+=1
    with tempfile.TemporaryDirectory(prefix='shiba-delayed-uart-query-model-') as temp:
        root=Path(temp);pending=[b'',b'other status\n',b'[ 715.742778] [I] '+query+b'\r\n']
        calls=[]
        def delayed_query(argv,**kwargs):
            calls.append(argv)
            return subprocess.CompletedProcess(argv,0,b'',
                b'(bootloader) [*] apc\n' if argv[-1]=='mux' else b'(bootloader) enabled\n')
        io=LiveIO(root,{'target_binding':BINDING},'a'*64,'gate-boot',None,runner=delayed_query,clock=lambda:100)
        io.firmware=type('Firmware',(),{'serial':SERIAL})()
        io.capture=lambda *args,**kwargs:proof
        io.slice=lambda *args,**kwargs:(proof,pending.pop(0))
        io.prepare_boot('gate-boot')
        context=json.loads((root/'gate-boot.json').read_text())
        assert not pending and len(calls)==2
        assert context['wire_query_sha256']==hashlib.sha256(b'[ 715.742778] [I] '+query+b'\r\n').hexdigest()
        checks+=1
    for fail_cleanup in (False,True):
        with tempfile.TemporaryDirectory(prefix='shiba-live-lease-model-') as temp:
            root=Path(temp);nonce='d'*64
            private_json(root/'gate-boot.json',dict(boot_nonce=nonce,role='restore',monotonic=100))
            journal=type('Journal',(),{'context':lambda self,action:{'boot_nonce':nonce}})()
            class LeaseModel:
                def __init__(self,*args,**kwargs):
                    self.closed=False;self.cleanup_errors=[];self.events=[];self.identity=(7,'public-model')
                def __enter__(self):return self
                def __exit__(self,*args):
                    self.closed=True
                    if fail_cleanup:
                        self.cleanup_errors.append('address:ValueError');raise ValueError('modeled cleanup failure')
            io=LiveIO(root,{'target_binding':BINDING},'a'*64,'gate-read',journal,clock=lambda:100,lease_factory=LeaseModel)
            io.boot_uart=lambda context:b'positive UART key modeled in this composition control\n'
            try:
                with io.connect('gate-read','gate-boot'):pass
            except ValueError:
                assert fail_cleanup
            else:assert not fail_cleanup
            receipt=json.loads((root/'network-gate-read'/'network-result.json').read_text())
            assert receipt['action']=='gate-read'
            assert receipt['closed'] and bool(receipt['cleanup_errors'])==fail_cleanup
            assert receipt['completed'] is (not fail_cleanup)
            checks+=1
    with tempfile.TemporaryDirectory(prefix='shiba-report-adapter-model-') as temp:
        from shiba_ufs_observe import PROFILES
        root=Path(temp);profile=PROFILES['restore']
        key='ssh-ed25519 '+base64.b64encode(b'\0\0\0\x0bssh-ed25519\0\0\0\x20'+b'\1'*32).decode()
        uart=('Linux version '+profile['release']+' fixture\nSHIBA_MAINLINE_VARIANT variant='+profile['trial']+
            '\nSHIBA_MAINLINE_INIT_REACHED trial='+profile['trial']+' release='+profile['release']+
            '\nSHIBA_DEBUG_SSH_HOST_KEY trial='+profile['trial']+' key='+key+
            '\nSHIBA_UFS_WORKER_STARTED trial='+profile['trial']+' pid=23\n').encode()
        terminal=b'{"kind":"transaction","phase":"preflight","gate":"cohort","accepted":false,"write_commands":0}\n'
        calls=[]
        class Reports:
            deadline=550
            def ssh(self,command,**kwargs):
                calls.append(command)
                if 'tail -n 1' in command:raw=terminal
                elif 'SHIBA_UFS_HOST_RETIRED_V1' in command:
                    raw=('SHIBA_UFS_HOST_RETIRED_V1\n'+profile['release']+'\nabsent\nactive_helpers=0\nSHIBA_UFS_HOST_RETIRED_END\n').encode()
                else:
                    assert command=='/bin/busybox head -c 2097153 /run/ufs-image-restore-worker.log'
                    raw=terminal
                return subprocess.CompletedProcess([],0,raw,b'')
        io=LiveIO(root,{'target_binding':BINDING},'a'*64,'restore-observe',None,clock=lambda:100)
        io.boot_uart=lambda context:uart
        connection=Connection(io,Reports(),{'role':'restore'},'restore-observe')
        assert connection.restore_report()==(terminal,True)
        assert len(calls)==3
        checks+=1
        context={'role':'restore','monotonic':100,'start_offset':0,
                 'capture_identity':{k:proof[k] for k in ('pid','start_tick','log_dev','log_inode','log_owner')}}
        del io.boot_uart
        for extra in (b'',b'Linux version 6.1.177-android fixture\n',b'Linux version\n'):
            io.slice=lambda *args,**kwargs:(proof,uart+extra)
            if extra:refuse(lambda:io.boot_uart(context))
            else:assert io.boot_uart(context)==uart
            checks+=1
    print(json.dumps({'controls_passed':checks,'scope':'actual adapter parser/private receipts/log offsets; ADB/fastboot replies and capture liveness modeled'}))


if __name__=='__main__':main()
