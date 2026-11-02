#!/usr/bin/env python3
"""Freeze real host code; evidence/device/image paths are public models."""
from pathlib import Path
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
import runpy
import subprocess
import sys
import tempfile

sys.dont_write_bytecode=True
TOOLS=Path(__file__).resolve().parents[1]/'tools'
sys.path.insert(0,str(TOOLS))
try:
    from shiba_ufs_packet import CODE, LIMITS, STAGE81_PLAN
except ImportError:
    raise AssertionError('The frozen packet validator/dispatcher is missing') from None
from shiba_ufs_live import ANDROID, private_json, private_bytes
from shiba_ufs_workflow import BOOT_PROFILES, COHORT_BOOTS


def digest(data):return hashlib.sha256(data).hexdigest()


def fixture(root):
    code=root/'code';code.mkdir(mode=0o700)
    hashes={}
    for name in CODE:
        data=(TOOLS/name).read_bytes();private_bytes(code/name,data);hashes[name]=digest(data)
    code.chmod(0o500)
    android=(json.dumps({'properties':ANDROID})+'\n').encode()
    evidence={
        'stage81-android-final.json':android,
        'stage81-approval.json':(json.dumps(dict(approved_by_owner=True,target_binding='b'*64,plan_sha256=STAGE81_PLAN))+'\n').encode(),
        'stage81-recovery-closeout.json':(json.dumps(dict(stage=81,android_b_verified=True,
            android_final_sha256=digest(android),plan_sha256=STAGE81_PLAN))+'\n').encode(),
        'stage81-hardware-assessment.json':(json.dumps(dict(accepted=True,findings=[],plan_sha256=STAGE81_PLAN,
            candidate_sha256='c7cfcd2c73bc587943851ec238778b07f0901b578a959498386f259f3c9b468a'))+'\n').encode()}
    for name,data in evidence.items():private_bytes(root/name,data)
    plan=dict(schema='shiba-ufs-persistence-v1',target_binding='b'*64,code=hashes,
        evidence={name:digest(data) for name,data in evidence.items()},limits=LIMITS,
        images={role:'/public/model/'+role+'.img' for role in ('filesystem','restore')},
        originals=['/public/model/original-one','/public/model/original-two'],
        capture=dict(device='/dev/ttyUSB0',seconds=5400,byte_limit=67108864))
    private_json(root/'plan.json',plan)
    return plan,digest((root/'plan.json').read_bytes())


def approval_fixture(root,plan,sha,scenario='valid'):
    private_bytes(root/'run.py',b'# public launcher fixture; no device command\n')
    review=dict(accepted=scenario!='review-rejected',findings=[],plan_sha256=sha,
                runner_sha256=digest((root/'run.py').read_bytes()),code=plan['code'])
    if scenario=='review-code':review['code']={}
    private_json(root/'frozen-review.json',review)
    approval=dict(approved_by_owner=True,plan_sha256=sha,target_binding=plan['target_binding'],
        runner_sha256=review['runner_sha256'],review_sha256=digest((root/'frozen-review.json').read_bytes()))
    field={'approval-plan':'plan_sha256','approval-target':'target_binding',
           'approval-review':'review_sha256','approval-runner':'runner_sha256'}.get(scenario)
    if field:approval[field]='f'*64
    private_json(root/'approval.json',approval)


def main():
    checks=0
    for scenario in ('check','unapproved-init','modified-code','wrong-plan','special-record','recovery-missing',
                     'approval-plan','approval-target','approval-review','approval-runner','review-rejected','review-code'):
        with tempfile.TemporaryDirectory(prefix='shiba-frozen-packet-model-') as temp:
            root=Path(temp);plan,sha=fixture(root)
            action='init' if scenario=='unapproved-init' or scenario.startswith(('approval-','review-')) else 'check'
            if scenario.startswith(('approval-','review-')):approval_fixture(root,plan,sha,scenario)
            if scenario=='modified-code':
                path=root/'code'/'shiba_ufs_live.py';path.chmod(0o600);path.write_bytes(path.read_bytes()+b'\n');path.chmod(0o400)
            elif scenario=='wrong-plan':sha='f'*64
            elif scenario=='special-record':
                path=root/'stage81-android-final.json';path.unlink();path.symlink_to('/dev/zero')
            elif scenario=='recovery-missing':
                path=root/'stage81-recovery-closeout.json';path.chmod(0o600);path.write_text('{}\n');path.chmod(0o400)
            result=subprocess.run(['rtk','proxy','python3','-B',str(root/'code'/'shiba_ufs_packet.py'),
                str(root),'--plan-sha256',sha,action],capture_output=True,timeout=15)
            assert (result.returncode==0)==(scenario=='check'),(scenario,result.stdout,result.stderr)
            assert not (root/'runtime').exists(),'Read-only/unapproved validation created runtime'
            checks+=1
    for network_case in ('complete','cleanup-error','missing-folder','missing-receipt','wrong-action','wrong-nonce','wrong-role',
                         'reopen-missing','reopen-negative','pty-missing'):
      with tempfile.TemporaryDirectory(prefix='shiba-frozen-init-model-') as temp:
        root=Path(temp);plan,sha=fixture(root)
        approval_fixture(root,plan,sha)
        spec=importlib.util.spec_from_file_location('public_frozen_packet_fixture',root/'code'/'shiba_ufs_packet.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        seals=[]
        @contextmanager
        def modeled_seal(path,size,digest):
            seals.append((path,size,digest));yield -1
        module.sealed_asset=modeled_seal  # Asset authenticity is explicitly modeled.
        packet=module.FrozenPacket(root,sha)
        assert packet.dispatch('init')['runtime_created']
        assert len(seals)==4 and (root/'runtime'/'journal'/'anchor.json').is_file()
        assert (root/'runtime'/'uart').is_dir()
        try:packet.dispatch('init')
        except FileExistsError:pass
        else:raise AssertionError('Existing runtime was reset')
        model=runpy.run_path(str(TOOLS.parent/'tests'/'ufs-host-session.py'))
        runtime=root/'runtime'
        with module.HostJournal.open(runtime/'journal',sha) as journal:
            io=model['ModelIO'](journal)
            io.pty=lambda:network_case!='pty-missing'
            report=dict(kind='ufs-reopen',trial='mainline-ufs-image-restore-v1',worker_pid=123,start_tick='456',
                preparation_exit=0,before_exit=0,transaction_exit=0,cleanup_exit=0,after_exit=0,work_cleanup_exit=0,
                wrong_key_rejected=1,unlocked=1,fsck_ok=1,payload_matches=1,mapping_closed=1,
                expected_sha256='c'*64,before_sha256='c'*64,after_sha256='c'*64,write_commands=0,
                ciphertext_unchanged=True,accepted=True)
            if network_case=='reopen-negative':report.update(transaction_exit=1,payload_matches=0,accepted=False)
            io.reopen=lambda checkpoint:{'result':report,'worker_retired':True,'cleanup_verified':True}
            controller=module.Controller(runtime,journal,packet.approval(),plan['target_binding'],io)
            controller.enter();controller.boot('gate-boot');controller.gate()
            controller.boot('filesystem-boot');controller.filesystem();controller.boot('restore-boot')
            if network_case!='reopen-missing':controller.reopen()
            controller.upload();controller.observe();controller.readback();controller.return_b();controller.final()
            records={action:dict(action=action,role=BOOT_PROFILES[boot],
                boot_nonce=journal.context(boot)['boot_nonce'],closed=True,cleanup_errors=[])
                for action,boot in COHORT_BOOTS.items() if journal.consumed(action)}
        for action,record in records.items():
            if action=='restore-readback' and network_case=='missing-folder':continue
            network=runtime/('network-'+action);network.mkdir(mode=0o700)
            if action=='restore-readback':
                if network_case=='missing-receipt':continue
                if network_case=='cleanup-error':record['cleanup_errors']=['address:model']
                if network_case=='wrong-action':record['action']='rescue-readback'
                if network_case=='wrong-nonce':record['boot_nonce']='e'*64
                if network_case=='wrong-role':record['role']='filesystem'
            private_json(network/'network-result.json',record)
        terminal=dict(plan_sha256=sha,reason='stop-request',errors=[],serial_opened=True,serial_bytes_written=0)
        descriptor=os.open(runtime/'uart'/'uart-reader-result.json',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        try:os.write(descriptor,(json.dumps(terminal)+'\n').encode())
        finally:os.close(descriptor)
        result=packet.dispatch('stop')
        assert result['accepted'] is (network_case=='complete') and result['original_independently_verified'],network_case
        assert result['filesystem_reboot_persistent'] and result['uart_closed']
        assert result['filesystem_reopened'] is (network_case not in ('reopen-missing','reopen-negative'))
        assert result['ssh_pty_verified'] is (network_case!='pty-missing')
        assert not result['mobile_nixos_root_installed'] and not result['power_loss_durability_qualified']
        try:packet.dispatch('stop')
        except FileExistsError:pass
        else:raise AssertionError('Closed capture/summary was reused')
        host=root/'runtime'/'host.json';host.chmod(0o600)
        host.write_text('{"host_boot_id":"changed","plan_sha256":"'+sha+'"}\n');host.chmod(0o400)
        try:packet.dispatch('gate-boot')
        except ValueError:pass
        else:raise AssertionError('Host reboot did not invalidate live dispatch')
        checks+=1
    print(json.dumps({'controls_passed':checks,'scope':'actual frozen code/files/CLI/runtime/summary and controller; evidence, asset sealing, terminal UART, endpoint/image/worker data modeled; no device/network'}))


if __name__=='__main__':main()
