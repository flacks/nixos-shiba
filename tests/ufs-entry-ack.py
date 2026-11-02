#!/usr/bin/env python3
"""Real entry adapter/controller/journal; public modeled USB/ADB/UART replies."""
from pathlib import Path
import hashlib
import json
import subprocess
import sys
import tempfile

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from shiba_ufs_live import LiveIO, ANDROID
from shiba_ufs_host_journal import HostJournal
from shiba_ufs_session import Controller

SERIAL='PUBLICSHIBA123'
BINDING=hashlib.sha256(SERIAL.encode()).hexdigest()
PLAN='a'*64
APPROVAL={'approved_by_owner':True,'plan_sha256':PLAN,'target_binding':BINDING}


def main():
    checks=0
    for scenario in ('delayed','timeout','ok','failedack','absent','different','slot-a','locked',
                     'wrong-version','small-partition','duplicate','reader-replaced','other-error',
                     'late-enumeration','slow-probe','probe-timeout','late-capture','stale-session',
                     'short-capture-budget'):
        with tempfile.TemporaryDirectory(prefix='shiba-entry-ack-model-') as temp:
            root=Path(temp);calls=[];captures=[];now=[100.0];sleeps=[]
            values={'product':'shiba','current-slot':'b','unlocked':'yes','is-userspace':'no',
                    'has-slot:boot':'yes','slot-count':'2','snapshot-update-status':'none',
                    'slot-unbootable:b':'no','version-bootloader':ANDROID['ro.boot.bootloader'],
                    'partition-size:boot_a':'0x04000000','max-download-size':'0x10000000'}
            if scenario=='slot-a':values['current-slot']='a'
            if scenario=='locked':values['unlocked']='no'
            if scenario=='wrong-version':values['version-bootloader']='other'
            if scenario=='small-partition':values['partition-size:boot_a']='0x02000000'
            with HostJournal.create(root/'journal',PLAN) as journal:
                def runner(argv,timeout,**kwargs):
                    calls.append(argv)
                    if argv==['adb','devices']:
                        raw=b'List of devices attached\n'+SERIAL.encode()+b'\tdevice\n01234567\tdevice\n'
                    elif argv[:3]==['adb','-s',SERIAL]:
                        if argv[3:]==['reboot','bootloader']:
                            assert journal.consumed('gate-entry')
                            if scenario=='other-error':raise OSError('public transport failure')
                            if scenario!='ok' and scenario!='failedack':raise subprocess.TimeoutExpired(argv,timeout)
                            return subprocess.CompletedProcess(argv,1 if scenario=='failedack' else 0,b'',b'')
                        if argv[3:]==['shell','-T','dumpsys','battery']:raw=b'level: 80\ntemperature: 263\n'
                        else:
                            assert argv[3:6]==['shell','-T','getprop'];raw=(ANDROID[argv[-1]]+'\n').encode()
                    elif argv==['fastboot','devices']:
                        if scenario=='late-enumeration':now[0]=131
                        raw=(b'' if scenario in ('absent','stale-session') or (scenario=='delayed' and sum(c==['fastboot','devices'] for c in calls)==1) else b'DIFFERENTSHIBA\tfastboot\n' if scenario=='different' else
                             SERIAL.encode()+b'\tfastboot\nEXTRASHIBA12\tfastboot\n' if scenario=='duplicate' else
                             SERIAL.encode()+b'\tfastboot\n')
                    else:
                        assert argv[:4]==['fastboot','-s',SERIAL,'getvar']
                        if scenario=='probe-timeout':raise subprocess.TimeoutExpired(argv,timeout)
                        if scenario=='slow-probe':now[0]+=31
                        if scenario=='short-capture-budget' and argv[-1]=='max-download-size':now[0]=129.75
                        raw=(argv[-1]+': '+values[argv[-1]]+'\n').encode()
                    return subprocess.CompletedProcess(argv,0,raw,b'')
                def sleep(seconds):
                    sleeps.append(seconds);now[0]+=seconds
                io=LiveIO(root,{'target_binding':BINDING},PLAN,'enter',journal,
                    runner=runner,clock=lambda:now[0],sleeper=sleep)
                def capture(minimum_remaining=0,*,command_timeout=5):
                    captures.append(minimum_remaining)
                    if scenario=='short-capture-budget' and len(captures)>1:assert command_timeout==.25
                    if scenario=='reader-replaced' and len(captures)>1:raise ValueError('reader replaced')
                    if scenario=='late-capture' and len(captures)>1:now[0]+=31
                    return dict(pid=999,start_tick='123',log_dev=55,log_inode=123,log_owner=0)
                io.capture=capture
                if scenario=='stale-session':
                    io.firmware=type('StaleFirmware',(),{'serial':SERIAL,'endpoint':{'stale':True}})()
                controller=Controller(root,journal,APPROVAL,BINDING,io)
                accepted=scenario in ('delayed','timeout','ok','failedack','short-capture-budget')
                try:result=controller.enter()
                except (ValueError,OSError,subprocess.TimeoutExpired):
                    assert not accepted,scenario
                    assert journal.state('gate-entry')!='new'
                else:
                    assert accepted,scenario
                    assert result['android_b_verified'] and result['stage81_final_verified']
                    assert result['entry_acknowledged'] is (scenario=='ok')
                    if scenario!='ok':
                        assert result['physical_fastboot_verified'] is True
                        assert len(captures)==2
                        assert 3<=len([c for c in calls if c==['fastboot','devices']])<=64
                    record=json.loads((root/'entry-transport.json').read_text())
                    assert record['acknowledged'] is (scenario=='ok')
                assert len([c for c in calls if c==['adb','-s',SERIAL,'reboot','bootloader']])==1
                before=len(calls)
                try:controller.enter()
                except ValueError:pass
                else:raise AssertionError('Entry submitted twice')
                assert len(calls)==before
                assert not any('boot' in c or 'flash' in c for c in calls)
                assert all(0<s<=.5 for s in sleeps)
                if scenario not in ('late-enumeration','slow-probe','late-capture'):assert now[0]<=130
                if scenario=='delayed':assert now[0]>100
                if scenario in ('different','duplicate'):assert not sleeps
                checks+=1
    print(json.dumps({'controls_passed':checks,'scope':'actual adapter/controller/private journal; modeled target and capture replies; no device effects'}))


if __name__=='__main__':main()
