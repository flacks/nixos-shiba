"""Actual one-use controller/journal, modeled hardware and SSH only."""
from pathlib import Path
import importlib.util
import json
import tempfile

fixture=Path(__file__).with_name('ufs-host-session.py')
spec=importlib.util.spec_from_file_location('session_models',fixture)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class Model(m.ModelIO):
    def reopen(self,checkpoint):
        assert self.journal.consumed('restore-reopen') and checkpoint=='c'*64
        self.events.append('reopen')
        if self.scenario=='lost-response':raise TimeoutError('modeled lost foreground response')
        return {'worker_retired':self.scenario!='worker-live',
                'cleanup_verified':self.scenario!='cleanup-failed','result':self.report()}
    def report(self):
        result=dict(kind='ufs-reopen',trial='mainline-ufs-image-restore-v1',worker_pid=123,start_tick='456',
            preparation_exit=0,before_exit=0,transaction_exit=0,cleanup_exit=0,after_exit=0,work_cleanup_exit=0,
            wrong_key_rejected=1,unlocked=1,fsck_ok=1,payload_matches=1,mapping_closed=1,
            expected_sha256='c'*64,before_sha256='c'*64,after_sha256='c'*64,write_commands=0,
            ciphertext_unchanged=True,accepted=True)
        if self.scenario=='negative-clean':
            result.update(transaction_exit=1,payload_matches=0,accepted=False)
        return result

def refused(call):
    try:call()
    except (ValueError,FileExistsError):return
    raise AssertionError('Unsafe reopen/upload admitted')

checks=0
for scenario in ('success','negative-clean','lost-response','worker-live','cleanup-failed','omitted',
                 'missing-checkpoint','key-switch','after-upload'):
    with tempfile.TemporaryDirectory(prefix='shiba-reopen-workflow-') as tmp:
        root=Path(tmp)
        with m.HostJournal.create(root/'journal',m.PLAN) as journal:
            io=Model(journal);io.scenario=scenario
            controller=m.Controller(root,journal,m.APPROVAL,m.BINDING,io)
            assert callable(getattr(controller,'reopen',None)), 'No one-use reopen controller'
            controller.enter();controller.boot('gate-boot');controller.gate()
            controller.boot('filesystem-boot')
            if scenario!='missing-checkpoint':controller.filesystem()
            controller.boot('restore-boot')
            if scenario in ('omitted','after-upload'):controller.upload()
            elif scenario=='missing-checkpoint':
                refused(controller.reopen);controller.upload()
                assert not journal.consumed('restore-reopen')
            elif scenario=='lost-response':
                try:controller.reopen()
                except TimeoutError:pass
                else:raise AssertionError('Lost foreground response accepted')
                assert journal.consumed('restore-reopen') and journal.outcome('restore-reopen') is None
                refused(controller.upload);controller.fallback()
            else:
                controller.reopen();refused(controller.reopen)
                if scenario in ('worker-live','cleanup-failed'):
                    refused(controller.upload);controller.fallback()
                elif scenario=='key-switch':
                    cohort=io.cohort;io.cohort=lambda:cohort()|{'host_key_sha256':'e'*64}
                    refused(controller.upload)
                else:controller.upload()
            if scenario=='after-upload':refused(controller.reopen)
            if scenario not in ('lost-response','worker-live','cleanup-failed','key-switch'):
                assert any(isinstance(event,tuple) and event[0]=='upload' for event in io.events)
            assert io.events.count('reopen')<=1
            checks+=1
print(json.dumps({'passed':True,'controls':checks,'scope':'actual durable controller/phase policy; hardware, SSH, cleanup and retirement modeled'}))
