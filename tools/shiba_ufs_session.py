"""Compose the reviewed UFS phase policy with a frozen packet's live adapters.

No I/O runs on import. Controller tests model device effects explicitly; the
packet must separately freeze and review its actual adapter and approval.
"""
from pathlib import Path
from contextlib import contextmanager
import fcntl
import json
import os
import stat

from shiba_ufs_filesystem_host import (_require, parse_filesystem_result, ciphertext_checkpoint,
    parse_restore_log, reported_filesystem_persistent)
from shiba_ufs_workflow import Workflow, BOOT_PROFILES
from shiba_ufs_reopen import parse_result as parse_reopen_result


@contextmanager
def operation_lock(folder):
    """Serialize the complete mode, including network setup and cleanup.

    This is a distinct inode from the journal's per-action directory lock.
    Existing special files are inspected with O_PATH before opening for data.
    """
    directory=os.open(folder,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC)
    descriptor=metadata=None
    try:
        info=os.fstat(directory)
        _require(info.st_uid==os.getuid() and stat.S_IMODE(info.st_mode)==0o700,
                 'Session runtime directory is not private')
        try:
            descriptor=os.open('operation.lock',os.O_RDWR|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,
                               0o600,dir_fd=directory)
            os.fsync(descriptor);os.fsync(directory)
        except FileExistsError:
            metadata=os.open('operation.lock',os.O_PATH|os.O_NOFOLLOW|os.O_CLOEXEC,dir_fd=directory)
            info=os.fstat(metadata)
            _require(stat.S_ISREG(info.st_mode) and info.st_uid==os.getuid() and
                     stat.S_IMODE(info.st_mode)==0o600 and info.st_nlink==1 and info.st_size==0,
                     'Session lock identity changed')
            descriptor=os.open('/proc/self/fd/'+str(metadata),os.O_RDWR|os.O_CLOEXEC)
        fcntl.flock(descriptor,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:
        if descriptor is not None:os.close(descriptor)
        if metadata is not None:os.close(metadata)
        os.close(directory)


class Controller:
    def __init__(self,runtime,journal,approval,target_binding,io):
        self.runtime=Path(runtime)
        self.journal=journal
        self.workflow=Workflow(journal,approval,target_binding)
        self.io=io

    def enter(self):
        with operation_lock(self.runtime):
            return self.workflow.dispatch('gate-entry',self.io.enter)

    def boot(self,action):
        _require(action in BOOT_PROFILES,'Unknown boot phase')
        with operation_lock(self.runtime):
            endpoint=self.io.endpoint()
            nonce=self.io.prepare_boot(action)
            interval=None if action=='gate-boot' else self.io.interval()
            def submit():
                if action!='gate-boot':self.workflow._interval(self.io.interval())
                return self.io.boot(action,BOOT_PROFILES[action])
            result=self.workflow.dispatch(action,submit,
                     endpoint=endpoint,interval=interval,boot_nonce=nonce)
            _require(type(result.get('exit')) is int and result['exit']==0,
                     'RAM boot did not acknowledge; intent remains consumed')
            return result

    def _network(self,action,boot,perform,*,interval=False):
        # No network lease for an unattempted, ended, repeated or closed phase.
        _require(self.journal.consumed(boot) and self.journal.state(action)=='new' and
                 not self.journal.consumed('return-b-entry'),'Network phase is unavailable')
        order=list(BOOT_PROFILES)
        _require(not any(self.journal.consumed(later) for later in order[order.index(boot)+1:]),
                 'Network boot has ended')
        if boot=='restore-boot':
            _require(not self.journal.consumed('fallback-flash'),'Restore boot has ended')
        with self.io.connect(action,boot) as connection:
            cohort=connection.cohort()
            return self.workflow.dispatch(action,lambda:perform(connection),cohort=cohort,
                     interval=self.io.interval() if interval else None)

    def gate(self):
        with operation_lock(self.runtime):
            return self._network('gate-read','gate-boot',lambda connection:
                dict(connection.readback(unused=True),pty_verified=connection.pty()))

    def filesystem(self):
        with operation_lock(self.runtime):
            return self._network('filesystem-observe','filesystem-boot',
                lambda connection:{'result':parse_filesystem_result(connection.filesystem())},interval=True)

    def _filesystem_raw(self):
        try:
            result=self.journal.outcome('filesystem-observe')['observation']['result']
            return (json.dumps(result,separators=(',',':'))+'\n').encode('ascii')
        except (TypeError,KeyError,ValueError,OSError):
            return b''

    def upload(self):
        with operation_lock(self.runtime):
            checkpoint=ciphertext_checkpoint(self._filesystem_raw())
            return self._network('restore-upload','restore-boot',
                lambda connection:connection.upload(checkpoint),interval=True)

    def reopen(self):
        with operation_lock(self.runtime):
            checkpoint=ciphertext_checkpoint(self._filesystem_raw())
            _require(checkpoint is not None,'No successful encrypted checkpoint to reopen')
            def collect(connection):
                value=connection.reopen(checkpoint)
                _require(type(value) is dict and set(value)=={'result','worker_retired','cleanup_verified'} and
                         type(value['worker_retired']) is bool and type(value['cleanup_verified']) is bool,
                         'Malformed reopen observation')
                report=parse_reopen_result((json.dumps(value['result'])+'\n').encode('ascii'))
                _require(report['expected_sha256']==checkpoint,'Reopen used a different checkpoint')
                return dict(value,result=report)
            return self._network('restore-reopen','restore-boot',collect,interval=True)

    def observe(self):
        def collect(connection):
            raw,retired=connection.restore_report()
            _require(type(retired) is bool,'Retirement observation is not boolean')
            result=parse_restore_log(raw)
            terminal=(json.dumps(result,separators=(',',':'))+'\n').encode('ascii')
            return {'worker_retired':retired,'original_reported_restored':result.get('restored')==1,
                    'filesystem_persistent':reported_filesystem_persistent(self._filesystem_raw(),terminal),
                    'restore_result':result}
        with operation_lock(self.runtime):
            return self._network('restore-observe','restore-boot',collect,interval=True)

    def readback(self,*,rescue=False):
        _require(type(rescue) is bool,'Invalid recovery readback mode')
        action,boot=('rescue-readback','rescue-boot') if rescue else ('restore-readback','restore-boot')
        with operation_lock(self.runtime):
            return self._network(action,boot,lambda connection:connection.readback(unused=rescue),interval=True)

    def fallback(self):
        with operation_lock(self.runtime):
            return self.workflow.dispatch('fallback-flash',self.io.flash,
                endpoint=self.io.endpoint(),interval=self.io.interval())

    def return_b(self):
        with operation_lock(self.runtime):
            endpoint=self.io.endpoint()
            self.workflow.dispatch('return-b-entry',self.io.return_entry,endpoint=endpoint)
            return self.workflow.dispatch('return-b-start',self.io.return_start,endpoint=endpoint)

    def final(self):
        with operation_lock(self.runtime):
            return self.workflow.dispatch('android-final',self.io.android_final)
