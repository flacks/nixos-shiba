"""One-use phase policy for a frozen UFS experiment, without live transports.

The packet adapters authenticate the endpoint, UART/cohort and observations.
This module orders those proofs and consumes intent before calling an adapter.
Observed outcomes never substitute for command retirement or full readback.
"""
import json
from shiba_ufs_filesystem_host import (ORIGINAL_BYTES, ORIGINAL_SHA256, _require, _sha, _integer,
                                     ciphertext_checkpoint)
from shiba_ufs_reopen import parse_result as parse_reopen_result

BOOT_PROFILES = {'gate-boot':'restore', 'filesystem-boot':'filesystem',
                 'restore-boot':'restore', 'rescue-boot':'restore'}
COHORT_BOOTS = {'gate-read':'gate-boot', 'filesystem-observe':'filesystem-boot',
                'restore-reopen':'restore-boot',
                'restore-upload':'restore-boot', 'restore-observe':'restore-boot',
                'restore-readback':'restore-boot', 'rescue-readback':'rescue-boot'}
INTERVAL_ACTIONS = frozenset(('filesystem-boot', 'filesystem-observe', 'restore-boot',
                             'restore-reopen',
                             'restore-upload', 'restore-observe', 'restore-readback',
                             'fallback-flash', 'rescue-boot', 'rescue-readback'))


def _cohort_shape(value):
    if type(value) is not dict or set(value) != {'profile','boot_nonce','host_key_sha256',
                                               'uptime_seconds','pid1_start_tick'}:
        return False
    return (type(value['profile']) is str and value['profile'] in {'restore','filesystem'} and
            _sha(value['boot_nonce']) and _sha(value['host_key_sha256']) and
            type(value['uptime_seconds']) is int and 0 <= value['uptime_seconds'] <= 850 and
            type(value['pid1_start_tick']) is int and 1 <= value['pid1_start_tick'] < 2**64)


def validate_interval(value):
    _require(type(value) is dict and set(value) == {'closed','unexpected_android','capture_gap'} and
             all(type(item) is bool for item in value.values()), 'Malformed interval evidence')
    _require(value == {'closed':True,'unexpected_android':False,'capture_gap':False},
             'Closed original-to-restoration interval is not proven')


class Workflow:
    def __init__(self, journal, approval, target_binding):
        _require(_sha(target_binding), 'Invalid target binding')
        _require(type(approval) is dict and set(approval) == {
            'approved_by_owner','plan_sha256','target_binding'}, 'Approval envelope changed')
        _require(approval['approved_by_owner'] is True and
                 approval['plan_sha256'] == journal.plan_sha256 and
                 approval['target_binding'] == target_binding, 'Approval does not bind this run')
        self.journal = journal
        self.binding = target_binding

    def _observed(self, action):
        try:
            return self.journal.outcome(action)
        except (ValueError, OSError):
            # A damaged optional record cannot prevent known-original recovery.
            return None

    def _result(self, action):
        value = self._observed(action)
        return value.get('observation') if type(value) is dict else None

    def _context(self, action):
        try:
            return self.journal.context(action)
        except (ValueError, OSError):
            return None

    def _checkpoint(self):
        value=self._result('filesystem-observe')
        try:return ciphertext_checkpoint((json.dumps(value['result'])+'\n').encode('ascii'))
        except (ValueError,TypeError,KeyError,UnicodeError):return None

    def _reopen_ready(self):
        value=self._result('restore-reopen')
        try:
            report=parse_reopen_result((json.dumps(value['result'])+'\n').encode('ascii'))
            return (value['worker_retired'] is True and value['cleanup_verified'] is True and
                    report['cleanup_exit']==report['work_cleanup_exit']==0 and report['mapping_closed']==1)
        except (ValueError,TypeError,KeyError,UnicodeError):return False

    def _endpoint(self, value):
        _require(type(value) is dict and set(value) == {'target_binding','product','unlocked','slot',
                 'userspace','boot_a_bytes','download_bytes'}, 'Missing full bootloader identity')
        _require(value['target_binding'] == self.binding and value['product'] == 'shiba' and
                 value['slot'] == 'b' and value['unlocked'] is True and value['userspace'] is False,
                 'Bootloader target, slot or capability changed')
        _integer(value['boot_a_bytes'], ORIGINAL_BYTES, ORIGINAL_BYTES)
        _integer(value['download_bytes'], ORIGINAL_BYTES, 2**32-1)

    def _original(self, action, *, unused=False):
        value = self._result(action)
        proof = self._context(action)
        cohort = proof.get('cohort') if type(proof) is dict else None
        boot = self._context(COHORT_BOOTS[action])
        return (_cohort_shape(cohort) and cohort['profile'] == 'restore' and type(boot) is dict and
                _sha(boot.get('boot_nonce')) and cohort['boot_nonce'] == boot['boot_nonce'] and
                type(value) is dict and value.get('original_sha256') == ORIGINAL_SHA256 and
                type(value.get('bytes')) is int and value['bytes'] == ORIGINAL_BYTES and
                value.get('read_only') is True and (not unused or value.get('receiver_unused') is True))

    def _cohort(self, action, value):
        _require(_cohort_shape(value), 'Incomplete authenticated cohort')
        boot = COHORT_BOOTS[action]
        record = self._context(boot)
        _require(type(record) is dict and _sha(record.get('boot_nonce')) and
                 record['boot_nonce'] == value['boot_nonce'] and
                 value['profile'] == BOOT_PROFILES[boot], 'Stale or wrong boot cohort')
        _require(_sha(value['host_key_sha256']), 'Malformed host key fingerprint')
        _integer(value['uptime_seconds'], 0, 850)
        _integer(value['pid1_start_tick'], 1, 2**64-1)
        for prior in COHORT_BOOTS:
            observed = self._context(prior)
            old = observed.get('cohort') if type(observed) is dict else None
            if not _cohort_shape(old):
                if prior == 'restore-upload' and action in {'restore-observe','restore-readback'}:
                    raise ValueError('Admitted original-upload cohort is missing or ambiguous')
                if prior=='restore-reopen' and action=='restore-upload' and self.journal.consumed(prior):
                    raise ValueError('Admitted reopen cohort is missing or ambiguous')
                continue
            if old['boot_nonce'] != value['boot_nonce']:
                _require(old['host_key_sha256'] != value['host_key_sha256'], 'SSH host key reused across boots')
            else:
                _require(all(old[key] == value[key] for key in (
                    'profile','host_key_sha256','pid1_start_tick')), 'Cohort changed inside boot')
                _require(old['uptime_seconds'] <= value['uptime_seconds'], 'Cohort uptime moved backwards')

    def _interval(self, value):
        _require(not self.journal.consumed('interval-violation'), 'Interval violation was already recorded')
        try:
            validate_interval(value)
        except ValueError:
            # Latch only a well-shaped negative observation. Later clean-looking
            # telemetry cannot erase an observed stock boot or missing interval.
            if type(value) is dict and set(value) == {'closed','unexpected_android','capture_gap'} and all(
                    type(item) is bool for item in value.values()):
                self.journal.consume('interval-violation')
                self.journal.record_outcome('interval-violation', value)
            raise

    def _admit(self, action, endpoint, cohort, interval, boot_nonce):
        _require(action in set(BOOT_PROFILES) | set(COHORT_BOOTS) | {
            'gate-entry','fallback-flash','return-b-entry','return-b-start','android-final'}, 'Unknown workflow action')
        _require(self.journal.state(action) == 'new', 'Action already consumed or ambiguous')
        _require(not self.journal.consumed('android-final'), 'Workflow is closed')
        if action != 'android-final':
            _require(not self.journal.consumed('return-b-start'), 'Android return already cued')
        if action not in {'return-b-entry','return-b-start','android-final'}:
            _require(not self.journal.consumed('return-b-entry'), 'Android recovery already entered')
        if action in INTERVAL_ACTIONS:
            self._interval(interval)
            _require(self._original('gate-read', unused=True), 'Fresh full original gate did not pass')
        if action in BOOT_PROFILES or action in {'fallback-flash','return-b-entry','return-b-start'}:
            self._endpoint(endpoint)
        if action in BOOT_PROFILES:
            _require(_sha(boot_nonce), 'Missing pre-generated boot nonce')
            for prior in BOOT_PROFILES:
                proof = self._context(prior)
                if type(proof) is dict:
                    _require(proof.get('boot_nonce') != boot_nonce, 'Boot nonce reused across actions')
        if action in COHORT_BOOTS:
            self._cohort(action, cohort)
        if action == 'gate-entry':
            _require(not self.journal.consumed('gate-boot'), 'Gate boot already attempted')
        elif action == 'gate-boot':
            entry = self._result('gate-entry')
            _require(type(entry) is dict and entry.get('android_b_verified') is True and
                     entry.get('stage81_final_verified') is True, 'Starting GrapheneOS B is not verified')
        elif action == 'filesystem-boot':
            _require(not self.journal.consumed('restore-boot'), 'Restore already attempted')
        elif action == 'filesystem-observe':
            _require(not self.journal.consumed('restore-boot'), 'Filesystem boot has ended')
        elif action == 'restore-boot':
            _require(self.journal.consumed('filesystem-boot'), 'No filesystem boot attempt')
        elif action in {'restore-reopen','restore-upload','restore-observe','restore-readback'}:
            _require(not self.journal.consumed('fallback-flash'), 'Restore boot has ended')
            if action=='restore-reopen':
                _require(not self.journal.consumed('restore-upload'),'Original upload already attempted')
                _require(self._checkpoint() is not None,'No successful encrypted checkpoint to reopen')
            elif action=='restore-upload' and self.journal.consumed('restore-reopen'):
                _require(self._reopen_ready(),'Reopen retirement/cleanup is unproven; use firmware recovery')
            if action in {'restore-observe','restore-readback'}:
                _require(self.journal.consumed('restore-upload'), 'No original upload attempt')
            if action == 'restore-readback':
                result = self._result('restore-observe')
                _require(type(result) is dict and result.get('worker_retired') is True and
                         result.get('original_reported_restored') is True, 'Writer retirement/restoration is not proven')
        elif action == 'fallback-flash':
            _require(self.journal.consumed('restore-boot') and not self._original('restore-readback'),
                     'Firmware fallback requires an unresolved restore attempt')
        elif action == 'rescue-boot':
            _require(self.journal.consumed('fallback-flash'), 'No firmware restore attempt')
        elif action == 'return-b-entry':
            _require(not self.journal.consumed('filesystem-boot') or self._original('restore-readback') or
                     self._original('rescue-readback', unused=True), 'Original restoration is not independently verified')
        elif action == 'return-b-start':
            _require(self.journal.consumed('return-b-entry'), 'No firmware recovery entry')
        elif action == 'android-final':
            _require(self.journal.consumed('return-b-start'), 'No Android return cue')

    def dispatch(self, action, perform, *, endpoint=None, cohort=None, interval=None, boot_nonce=None):
        with self.journal.exclusive():
            self._admit(action, endpoint, cohort, interval, boot_nonce)
            proof = {}
            if boot_nonce is not None:
                proof['boot_nonce'] = boot_nonce
            if cohort is not None:
                proof['cohort'] = dict(cohort)
            if endpoint is not None:
                proof['endpoint'] = dict(endpoint)
            # A lost response leaves this consumed even if the adapter raised.
            # The admitted key/tick/nonce survive that loss in the same durable
            # intent, before the adapter can submit any target command.
            self.journal.consume(action, context=proof)
            outcome = perform()
            _require(type(outcome) is dict, 'Adapter observation must be an object')
            record = {'observation':outcome}
            self.journal.record_outcome(action, record)
            return outcome
