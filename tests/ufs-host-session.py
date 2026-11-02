#!/usr/bin/env python3
"""Real private journal/controller tests; endpoint/UART/SSH effects are models."""
from pathlib import Path
from contextlib import contextmanager
import hashlib
import json
import os
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
from shiba_ufs_host_journal import HostJournal
from shiba_ufs_filesystem_host import ORIGINAL_BYTES, ORIGINAL_SHA256
try:
    from shiba_ufs_session import Controller, operation_lock
except ImportError:
    raise AssertionError('The multi-boot controller is not implemented') from None

PLAN='a'*64
BINDING='b'*64
APPROVAL={'approved_by_owner':True,'plan_sha256':PLAN,'target_binding':BINDING}
ENDPOINT={'target_binding':BINDING,'product':'shiba','unlocked':True,'slot':'b',
          'userspace':False,'boot_a_bytes':ORIGINAL_BYTES,'download_bytes':ORIGINAL_BYTES}


class ModelIO:
    def __init__(self,journal):
        self.journal=journal;self.events=[];self.nonces={};self.current=None

    def enter(self):
        assert self.journal.consumed('gate-entry')
        self.events.append('adb-entry')
        return {'android_b_verified':True,'stage81_final_verified':True}

    def endpoint(self):return dict(ENDPOINT)

    def prepare_boot(self,action):
        nonce=hashlib.sha256(action.encode()).hexdigest()
        self.nonces[action]=nonce
        return nonce

    def boot(self,action,role):
        assert self.journal.context(action)['boot_nonce']==self.nonces[action]
        self.events.append(action);self.current=action
        return {'exit':0}

    def interval(self):
        return {'closed':True,'unexpected_android':False,'capture_gap':False}

    @contextmanager
    def connect(self,action,boot):
        assert self.current==boot
        self.events.append('connect:'+action)
        self.active_boot=boot
        yield self

    def cohort(self):
        return {'profile':'filesystem' if self.active_boot=='filesystem-boot' else 'restore',
                'boot_nonce':self.nonces[self.active_boot],
                'host_key_sha256':hashlib.sha256(('key:'+self.active_boot).encode()).hexdigest(),
                'uptime_seconds':25,'pid1_start_tick':1}

    def readback(self,*,unused):
        action='gate-read' if unused and self.current=='gate-boot' else (
            'rescue-readback' if unused else 'restore-readback')
        assert self.journal.consumed(action)
        self.events.append(action)
        return {'original_sha256':ORIGINAL_SHA256,'bytes':ORIGINAL_BYTES,
                'read_only':True,'receiver_unused':unused}

    def pty(self):return True

    def filesystem(self):
        self.events.append('filesystem-report')
        return (json.dumps(dict(trial='mainline-ufs-filesystem-v1',preparation_exit=0,
            transaction_exit=0,cleanup_exit=0,format_attempted=1,flush_exit=0,after_exit=0,
            ciphertext_sha256='c'*64,restoration_required=True,accepted=True))+'\n').encode()

    def upload(self,checkpoint):
        assert self.journal.consumed('restore-upload')
        self.events.append(('upload',checkpoint))
        return {'exit':0}

    def restore_report(self):
        # Public modeled CDB/completion stream; no SG device or original bytes.
        rows=[]
        for phase,count in [('before-read',1024),('restore-write',1024),('restore-flush',1),('after-read',1024)]:
            for index in range(count):
                cdb=('35000000000000000000' if phase=='restore-flush' else
                    (bytes([0x8a if phase=='restore-write' else 0x88,0])+
                     (153478+index*16).to_bytes(8,'big')+(16).to_bytes(4,'big')+b'\0\0').hex())
                rows.append(dict(kind='sg-io',phase=phase,cdb=cdb,ioctl_rc=0,errno=0,
                    status=0,masked_status=0,msg_status=0,host_status=0,driver_status=0,
                    info=0,residual=0,sense_bytes=0,duration_ms=1,sense=''))
        rows.append(dict(kind='transaction',partition='boot_a',native_lba=153478,bytes=ORIGINAL_BYTES,
            chunk_bytes=65536,original_verified=1,expected_status=1,before_read_ok=1,before_matches=1,
            persistence_proven=1,write_commands=1024,write_successes=1024,flush_ok=1,after_read_ok=1,
            after_matches=1,restored=1,interrupted=0,before_sha256='c'*64,after_sha256=ORIGINAL_SHA256,accepted=True))
        return b''.join((json.dumps(row,separators=(',',':'))+'\n').encode() for row in rows),True

    def flash(self):
        assert self.journal.consumed('fallback-flash')
        self.events.append('flash-original')
        return {'exit':0}

    def return_entry(self):return {'physical_fastboot_verified':True}
    def return_start(self):return {'physical_start_cued':True}
    def android_final(self):return {'android_b_verified':True}


def main():
    checks=0
    with tempfile.TemporaryDirectory(prefix='shiba-controller-model-') as temp:
        root=Path(temp)
        with HostJournal.create(root/'journal',PLAN) as journal:
            io=ModelIO(journal);controller=Controller(root,journal,APPROVAL,BINDING,io)
            controller.enter();controller.boot('gate-boot');controller.gate()
            assert io.events==['adb-entry','gate-boot','connect:gate-read','gate-read']
            assert journal.outcome('gate-read')['observation']['original_sha256']==ORIGINAL_SHA256
            assert not journal.consumed('filesystem-boot')
            checks+=1
            controller.boot('filesystem-boot');controller.filesystem()
            controller.boot('restore-boot');controller.upload()
            assert ('upload','c'*64) in io.events
            assert journal.context('restore-upload')['cohort']['boot_nonce']==io.nonces['restore-boot']
            checks+=1
            controller.observe();controller.readback();controller.return_b();controller.final()
            result=journal.outcome('restore-observe')['observation']
            assert result['filesystem_persistent'] and result['worker_retired'] and result['original_reported_restored']
            assert journal.outcome('android-final')['observation']['android_b_verified']
            assert not journal.consumed('fallback-flash')
            checks+=1
    def refused(call):
        try:call()
        except (ValueError,FileExistsError,BlockingIOError):return
        raise AssertionError('Forbidden phase reached an adapter')

    for scenario in ('missing-fs','lost-fs-boot','lost-upload','cohort-switch',
                     'writer-live','interval-gap','gap-during-preparation','wrong-original','stage81-missing'):
        with tempfile.TemporaryDirectory(prefix='shiba-controller-failure-') as temp:
            root=Path(temp)
            with HostJournal.create(root/'journal',PLAN) as journal:
                io=ModelIO(journal);controller=Controller(root,journal,APPROVAL,BINDING,io)
                if scenario=='stage81-missing':
                    io.enter=lambda:{'android_b_verified':True,'stage81_final_verified':False}
                    controller.enter();refused(lambda:controller.boot('gate-boot'))
                    assert 'gate-boot' not in io.events;checks+=1;continue
                controller.enter();controller.boot('gate-boot')
                if scenario=='wrong-original':
                    read=io.readback
                    io.readback=lambda **kw:read(**kw)|{'original_sha256':'e'*64}
                    controller.gate();refused(lambda:controller.boot('filesystem-boot'))
                    assert 'filesystem-boot' not in io.events;checks+=1;continue
                controller.gate()
                if scenario=='gap-during-preparation':
                    prepare=io.prepare_boot
                    def changed_prepare(action):
                        nonce=prepare(action)
                        io.interval=lambda:{'closed':False,'unexpected_android':True,'capture_gap':False}
                        return nonce
                    io.prepare_boot=changed_prepare
                    refused(lambda:controller.boot('filesystem-boot'))
                    assert journal.consumed('interval-violation') and 'filesystem-boot' not in io.events
                    checks+=1;continue
                if scenario=='lost-fs-boot':
                    boot=io.boot
                    def lost_boot(action,role):boot(action,role);raise TimeoutError('modeled lost RAM boot ACK')
                    io.boot=lost_boot
                    try:controller.boot('filesystem-boot')
                    except TimeoutError:pass
                    else:raise AssertionError('Lost boot response was accepted')
                    assert journal.consumed('filesystem-boot') and journal.outcome('filesystem-boot') is None
                    io.boot=boot
                else:controller.boot('filesystem-boot')
                if scenario=='interval-gap':
                    io.interval=lambda:{'closed':False,'unexpected_android':False,'capture_gap':True}
                    refused(lambda:controller.boot('restore-boot'))
                    assert journal.consumed('interval-violation') and 'restore-boot' not in io.events
                    io.interval=lambda:{'closed':True,'unexpected_android':False,'capture_gap':False}
                    refused(lambda:controller.boot('restore-boot'))
                    checks+=1;continue
                # Missing optional filesystem evidence must not suppress recovery.
                controller.boot('restore-boot')
                if scenario=='lost-upload':
                    upload=io.upload
                    def lost_upload(checkpoint):upload(checkpoint);raise TimeoutError('modeled lost SSH response')
                    io.upload=lost_upload
                    try:controller.upload()
                    except TimeoutError:pass
                    else:raise AssertionError('Lost upload response was accepted')
                    assert journal.context('restore-upload')['cohort']['boot_nonce']==io.nonces['restore-boot']
                    assert journal.outcome('restore-upload') is None
                    reopened=Controller(root,journal,APPROVAL,BINDING,io)
                    refused(reopened.upload)
                else:controller.upload()
                assert ('upload',None) in io.events
                if scenario=='cohort-switch':
                    cohort=io.cohort
                    io.cohort=lambda:cohort()|{'host_key_sha256':'e'*64}
                    refused(controller.observe)
                    assert not journal.consumed('restore-observe');checks+=1;continue
                if scenario=='writer-live':
                    report=io.restore_report
                    io.restore_report=lambda:(report()[0],False)
                    controller.observe();refused(controller.readback);refused(controller.return_b)
                    controller.fallback();refused(controller.fallback)
                    controller.boot('rescue-boot');controller.readback(rescue=True)
                    controller.return_b();controller.final()
                    assert io.events.count('flash-original')==1
                    assert len([x for x in io.events if isinstance(x,tuple) and x[0]=='upload'])==1
                else:
                    controller.observe();controller.readback();controller.return_b();controller.final()
                    assert not journal.outcome('restore-observe')['observation']['filesystem_persistent']
                checks+=1
    with tempfile.TemporaryDirectory(prefix='shiba-controller-lock-') as temp:
        root=Path(temp)
        with HostJournal.create(root/'journal',PLAN) as journal:
            io=ModelIO(journal);controller=Controller(root,journal,APPROVAL,BINDING,io)
            with operation_lock(root):refused(controller.enter)
            assert io.events==[] and not journal.consumed('gate-entry');checks+=1
        (root/'operation.lock').unlink();os.mkfifo(root/'operation.lock',0o600)
        refused(lambda:operation_lock(root).__enter__());checks+=1
    print(json.dumps({'controls_passed':checks,'scope':'actual private journal/controller; all device/transport effects modeled'}))


if __name__=='__main__':main()
