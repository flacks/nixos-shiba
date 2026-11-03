"""Validate and dispatch an immutable, independently reviewed UFS packet.

The generated launcher checks plan/code bytes before importing this module.
`check` reads host files only; every live mode additionally requires the exact
owner approval and accepted frozen-packet review. No operation runs on import.
"""
from pathlib import Path
import argparse
from contextlib import ExitStack
import hashlib
import json
import os
import re
import stat
import sys
import time

from shiba_ufs_filesystem_host import (_require, _sha, _unique, _constant, _record,
    ORIGINAL_BYTES, ORIGINAL_SHA256, sealed_asset)
from shiba_ufs_fastboot import IMAGES
from shiba_ufs_live import ANDROID, read_private, private_json, private_bytes, LiveIO
from shiba_ufs_host_journal import HostJournal
from shiba_ufs_session import Controller, operation_lock
from shiba_ufs_workflow import BOOT_PROFILES, COHORT_BOOTS
from shiba_ufs_backup import sync_directory
from shiba_uart_proof import _directory as uart_directory, _metadata as uart_metadata

CODE=('shiba_ufs_packet.py','shiba_ufs_session.py','shiba_ufs_live.py','shiba_ufs_workflow.py','shiba_ufs_reopen.py',
      'shiba_ufs_host_journal.py','shiba_ufs_filesystem_host.py','shiba_ufs_fastboot.py',
      'shiba_ufs_rndis.py','shiba_ufs_observe.py','shiba_ufs_readback.py','shiba_ufs_backup.py',
      'shiba_watchdog_host.py','shiba_watchdog_observe.py','shiba_uart_capture.py',
      'shiba_uart_proof.py','ufs-host-readback.sh')
STAGE81_PLAN='189332754d62fd65ff99a871405f46239c63fe0f20185dd4d2fc73861ec2a988'
STAGE81_IMAGE='c7cfcd2c73bc587943851ec238778b07f0901b578a959498386f259f3c9b468a'
LIMITS={'normal_ram_boots':3,'maximum_ram_boots':4,'adb_bootloader_entries':1,
        'read_only_reopen_attempts':1,
        'original_uploads':1,'firmware_boot_a_flashes':1,'uart_receive_seconds':5400,
        'uart_byte_limit':67108864,'per_boot_host_seconds':550,'pid1_feed_seconds':900,
        'filesystem_write_budget_bytes':268435456,'raw_restore_write_commands':1024,
        'raw_restore_payload_bytes':67108864,'raw_restore_flushes':1,'automatic_retries':0,
        'slot_changes':0,'userdata_changes':0,'other_partition_writes':0,
        'serial_bytes_written':0,'firmware_or_modem_changes':0}
MODES=('check','init','enter','gate-boot','gate','filesystem-boot','filesystem','restore-boot',
       'reopen','upload','observe','readback','fallback','rescue-boot','rescue-readback','return-b','final','stop')


def sha(raw):return hashlib.sha256(raw).hexdigest()


def document(raw):
    value=json.loads(raw.decode('ascii'),object_pairs_hook=_unique,parse_constant=_constant)
    _require(type(value) is dict,'Expected a JSON object')
    return value


def directory(path,mode):
    info=path.lstat()
    _require(stat.S_ISDIR(info.st_mode) and info.st_uid==os.getuid() and stat.S_IMODE(info.st_mode)==mode,
             'Packet directory metadata changed')


class FrozenPacket:
    schema = 'shiba-ufs-persistence-v1'
    code = CODE
    limits = LIMITS
    modes = MODES
    controller_type = Controller
    success_fields = ('filesystem_reboot_persistent', 'filesystem_reopened',
                      'ssh_pty_verified', 'original_independently_verified')

    def __init__(self,folder,plan_sha256):
        self.folder=Path(folder).absolute();self.plan_sha=plan_sha256
        _require(_sha(plan_sha256),'Invalid frozen plan SHA256')
        directory(self.folder,0o700);directory(self.folder/'code',0o500)
        raw=read_private(self.folder/'plan.json',65536)
        _require(sha(raw)==plan_sha256,'Frozen plan digest changed')
        plan=self.plan=document(raw)
        _require(set(plan)=={'schema','target_binding','code','evidence','limits','images','originals','capture'} and
                 plan['schema']==self.schema and _sha(plan['target_binding']),
                 'Frozen plan schema/target changed')
        _require(plan['limits']==self.limits and type(plan['limits']) is dict and
                 all(type(plan['limits'][key]) is int for key in self.limits),'Frozen operation limits changed')
        _require(type(plan['code']) is dict and set(plan['code'])==set(self.code),'Frozen code set changed')
        _require(set(path.name for path in (self.folder/'code').iterdir())==set(self.code),'Extra frozen code entry')
        for name,digest in plan['code'].items():
            _require(_sha(digest) and sha(read_private(self.folder/'code'/name,2*1024*1024))==digest,
                     'Frozen source changed: '+name)
        _require(Path(__file__).resolve().parent==(self.folder/'code').resolve(),
                 'Run the frozen packet code, not a working checkout')
        _require(type(plan['images']) is dict and set(plan['images'])=={'filesystem','restore'} and
                 all(type(path) is str and Path(path).is_absolute() for path in plan['images'].values()),
                 'Frozen image paths changed')
        _require(type(plan['originals']) is list and len(plan['originals'])==2 and
                 all(type(path) is str and Path(path).is_absolute() for path in plan['originals']) and
                 len(set(plan['originals']))==2,'Two distinct absolute original paths are required')
        capture=plan['capture']
        _require(type(capture) is dict and set(capture)=={'device','seconds','byte_limit'} and
                 type(capture['device']) is str and re.fullmatch(r'/dev/ttyUSB[0-9]+',capture['device']) and
                 type(capture['seconds']) is int and capture['seconds']==5400 and
                 type(capture['byte_limit']) is int and capture['byte_limit']==67108864,
                 'Physical receive-only capture scope changed')
        evidence=plan['evidence'];self.evidence={}
        _require(type(evidence) is dict and 4<=len(evidence)<=64,'Invalid frozen evidence set')
        for name,digest in evidence.items():
            _require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,95}',name) and _sha(digest),
                     'Invalid frozen evidence filename/digest')
            data=read_private(self.folder/name,2*1024*1024)
            _require(sha(data)==digest,'Frozen evidence changed: '+name)
            self.evidence[name]=document(data)
        android=self.evidence['stage81-android-final.json']
        approval=self.evidence['stage81-approval.json']
        closeout=self.evidence['stage81-recovery-closeout.json']
        hardware=self.evidence['stage81-hardware-assessment.json']
        _require(all(android.get('properties',{}).get(key)==value for key,value in ANDROID.items()) and
                 approval.get('approved_by_owner') is True and approval.get('target_binding')==plan['target_binding'] and
                 approval.get('plan_sha256')==STAGE81_PLAN and closeout.get('stage')==81 and
                 closeout.get('android_b_verified') is True and closeout.get('plan_sha256')==STAGE81_PLAN and
                 closeout.get('android_final_sha256')==evidence['stage81-android-final.json'] and
                 hardware.get('accepted') is True and hardware.get('findings')==[] and
                 hardware.get('plan_sha256')==STAGE81_PLAN and hardware.get('candidate_sha256')==STAGE81_IMAGE,
                 'Stage81 RAM qualification and final Android B recovery are not bound')

    def approval(self):
        approval=document(read_private(self.folder/'approval.json'))
        _require(set(approval)=={'approved_by_owner','plan_sha256','target_binding','runner_sha256','review_sha256'} and
                 approval['approved_by_owner'] is True and approval['plan_sha256']==self.plan_sha and
                 approval['target_binding']==self.plan['target_binding'] and
                 approval['runner_sha256']==sha(read_private(self.folder/'run.py',65536)),
                 'Owner approval does not bind this frozen runner/plan/target')
        review_raw=read_private(self.folder/'frozen-review.json',65536);review=document(review_raw)
        _require(approval['review_sha256']==sha(review_raw) and review.get('accepted') is True and
                 review.get('findings')==[] and review.get('plan_sha256')==self.plan_sha and
                 review.get('runner_sha256')==approval['runner_sha256'] and review.get('code')==self.plan['code'],
                 'Frozen packet review is absent, rejected or stale')
        return {key:approval[key] for key in ('approved_by_owner','plan_sha256','target_binding')}

    def dispatch(self,mode):
        _require(mode in self.modes,'Unknown packet mode')
        if mode=='check':return {'plan_and_code_verified':True,'device_operations':0}
        approval=self.approval();runtime=self.folder/'runtime'
        if mode=='init':return self.initialize(runtime)
        directory(runtime,0o700)
        host=document(read_private(runtime/'host.json'))
        _require(host=={'host_boot_id':self.host_boot_id(),'plan_sha256':self.plan_sha},
                 'Host reboot or runtime/plan identity changed')
        with HostJournal.open(runtime/'journal',self.plan_sha) as journal:
            io=LiveIO(runtime,self.plan,self.plan_sha,mode,journal)
            controller=self.controller_type(runtime,journal,approval,self.plan['target_binding'],io)
            if mode in ('gate-boot','filesystem-boot','restore-boot','rescue-boot'):
                return controller.boot(mode)
            if mode=='rescue-readback':return controller.readback(rescue=True)
            if mode=='return-b':return controller.return_b()
            if mode=='stop':
                with operation_lock(runtime):return self.finish(runtime,controller)
            return getattr(controller,mode)()

    @staticmethod
    def host_boot_id():
        # This is racecar's identity; the target has no boot_id/sysctl contract.
        value=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        _require(re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}',value),
                 'Host boot identity unavailable')
        return value

    def initialize(self,runtime):
        if os.path.lexists(runtime):raise FileExistsError('Existing runtime is never reset')
        with ExitStack() as assets:
            for role,spec in IMAGES.items():
                assets.enter_context(sealed_asset(self.plan['images'][role],spec['bytes'],spec['sha256']))
            for path in self.plan['originals']:
                assets.enter_context(sealed_asset(path,ORIGINAL_BYTES,ORIGINAL_SHA256))
            runtime.mkdir(mode=0o700);sync_directory(self.folder)
            (runtime/'uart').mkdir(mode=0o700)
            private_json(runtime/'host.json',{'host_boot_id':self.host_boot_id(),'plan_sha256':self.plan_sha})
            with HostJournal.create(runtime/'journal',self.plan_sha):pass
        scope=self.plan['capture']
        return {'runtime_created':True,'host_assets_verified':4,'capture_argv':[
            'rtk','proxy','sudo','-n','python3','-B',str(self.folder/'code'/'shiba_uart_capture.py'),
            str(runtime/'uart'),scope['device'],'--seconds',str(scope['seconds']),
            '--byte-limit',str(scope['byte_limit']),'--plan-sha256',self.plan_sha]}

    def finish(self,runtime,controller):
        journal=controller.journal
        final=journal.outcome('android-final')
        _require(type(final) is dict and final.get('observation',{}).get('android_b_verified') is True,
                 'Final GrapheneOS B is not verified')
        private_bytes(runtime/'uart'/'uart-stop',b'')
        result=None
        for unused in range(100):
            try:
                with uart_directory(runtime/'uart') as (descriptor,owned):
                    result=uart_metadata(descriptor,'uart-reader-result.json',owned.st_uid)
                break
            except FileNotFoundError:time.sleep(.1)
        _require(type(result) is dict and result.get('plan_sha256')==self.plan_sha,
                 'No bound terminal UART receipt')
        # The qualified collector closes both descriptors before publishing.
        uart_closed=(result.get('reason')=='stop-request' and result.get('errors')==[] and
                     result.get('serial_opened') is True and result.get('serial_bytes_written')==0)
        cleanup=[]
        required={action for action in COHORT_BOOTS if journal.consumed(action)}
        present={folder.name[len('network-'):] for folder in runtime.glob('network-*')}
        for action in sorted(required|present):
            try:
                _require(action in COHORT_BOOTS,'Unknown host network attempt')
                folder=runtime/('network-'+action);directory(folder,0o700)
                record=document(read_private(folder/'network-result.json'))
                boot=COHORT_BOOTS[action];context=journal.context(boot)
                cleanup.append(type(context) is dict and _sha(context.get('boot_nonce')) and
                    record.get('action')==action and record.get('role')==BOOT_PROFILES[boot] and
                    record.get('boot_nonce')==context['boot_nonce'] and record.get('closed') is True and
                    record.get('cleanup_errors')==[])
            except (ValueError,OSError,KeyError):cleanup.append(False)
        summary=dict(self.experiment_summary(controller), plan_sha256=self.plan_sha,
                     android_b_verified=True, host_network_cleanup_verified=bool(cleanup) and all(cleanup),
                     uart_closed=uart_closed)
        summary['accepted']=all(summary[key] for key in (*self.success_fields,
            'android_b_verified','host_network_cleanup_verified','uart_closed'))
        private_json(runtime/'final-summary.json',summary)
        return summary

    def experiment_summary(self,controller):
        journal=controller.journal
        observed=journal.outcome('restore-observe')
        persistent=(type(observed) is dict and observed.get('observation',{}).get('filesystem_persistent') is True)
        reopen=controller.workflow._result('restore-reopen')
        reopened=(controller.workflow._reopen_ready() and reopen['result']['accepted'] is True and
                  reopen['result']['expected_sha256']==controller.workflow._checkpoint())
        gate=controller.workflow._result('gate-read')
        pty=(type(gate) is dict and gate.get('pty_verified') is True)
        original=(controller.workflow._original('restore-readback') or
                  controller.workflow._original('rescue-readback',unused=True))
        return {'filesystem_reboot_persistent':persistent,
                 'filesystem_reopened':reopened,'ssh_pty_verified':pty,
                 'original_independently_verified':original,
                 'power_loss_durability_qualified':False,'mobile_nixos_root_installed':False}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder');parser.add_argument('--plan-sha256',required=True)
    parser.add_argument('mode',choices=MODES);args=parser.parse_args()
    try:result=FrozenPacket(args.folder,args.plan_sha256).dispatch(args.mode)
    except (ValueError,OSError,KeyError) as error:
        print(str(error) if isinstance(error,ValueError) else type(error).__name__,file=sys.stderr);return 1
    print(json.dumps(result,separators=(',',':'),sort_keys=True));return 0


if __name__=='__main__':raise SystemExit(main())
