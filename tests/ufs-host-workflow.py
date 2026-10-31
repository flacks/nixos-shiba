"""Actual durable phase dispatch with modeled target observations/actuators."""
from pathlib import Path
import json
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import shiba_ufs_workflow as workflow
from shiba_ufs_host_journal import HostJournal
from shiba_ufs_filesystem_host import ORIGINAL_SHA256

checks = []
plan = 'a' * 64
binding = 'b' * 64
approval = {'approved_by_owner': True, 'plan_sha256': plan, 'target_binding': binding}
endpoint = {'target_binding': binding, 'product': 'shiba', 'unlocked': True, 'slot': 'b',
            'userspace': False, 'boot_a_bytes': 67108864, 'download_bytes': 67108864}
interval = {'closed': True, 'unexpected_android': False, 'capture_gap': False}
calls = []


def context(role, boot, key):
    return {'profile': role, 'boot_nonce': boot, 'host_key_sha256': key,
            'uptime_seconds': 100, 'pid1_start_tick': 1}


def refused(label, invoke, exceptions=(ValueError, FileExistsError, BlockingIOError)):
    before = len(calls)
    try:
        invoke()
    except exceptions:
        pass
    else:
        raise AssertionError('Accepted unsafe phase: ' + label)
    assert len(calls) == before, 'Actuator ran on refusal: ' + label
    checks.append(label)


def run(machine, action, outcome, **proof):
    if action in workflow.BOOT_PROFILES and 'boot_nonce' in outcome:
        proof['boot_nonce'] = outcome['boot_nonce']
    def perform():
        calls.append(action)
        return outcome
    return machine.dispatch(action, perform, **proof)


with tempfile.TemporaryDirectory(prefix='shiba-workflow-', dir='/dev/shm') as temporary:
    fixture_home = Path(temporary)
    with HostJournal.create(fixture_home/'duplicate-nonce', plan) as journal:
        machine = workflow.Workflow(journal, approval, binding)
        run(machine, 'gate-entry', {'android_b_verified':True, 'stage81_final_verified':True})
        run(machine, 'gate-boot', {'boot_nonce':'1'*64}, endpoint=endpoint)
        run(machine, 'gate-read', {'original_sha256':ORIGINAL_SHA256,'bytes':67108864,
            'read_only':True,'receiver_unused':True}, cohort=context('restore','1'*64,'4'*64))
        run(machine, 'filesystem-boot', {'boot_nonce':'2'*64}, endpoint=endpoint, interval=interval)
        refused('distinct boot actions require distinct nonces', lambda: run(
            machine, 'restore-boot', {'boot_nonce':'1'*64}, endpoint=endpoint, interval=interval))
    with HostJournal.create(fixture_home/'main', plan) as journal:
        machine = workflow.Workflow(journal, approval, binding)
        refused('filesystem cannot precede original gate', lambda: run(
            machine, 'filesystem-boot', {}, endpoint=endpoint, interval=interval))
        refused('unapproved cannot enter', lambda: workflow.Workflow(
            journal, dict(approval, approved_by_owner=False), binding).dispatch('gate-entry', lambda: calls.append('bad')))
        refused('wrong target cannot enter', lambda: workflow.Workflow(journal, approval, 'c'*64))
        refused('wrong plan cannot enter', lambda: workflow.Workflow(journal, dict(approval, plan_sha256='c'*64), binding))
        refused('truthy approval refused', lambda: workflow.Workflow(journal, dict(approval, approved_by_owner=1), binding))
        run(machine, 'gate-entry', {'android_b_verified': True, 'stage81_final_verified': True})
        refused('gate boot requires firmware identity', lambda: run(machine, 'gate-boot', {'boot_nonce':'1'*64}))
        for field, value in (('slot','a'), ('unlocked',False), ('userspace',True),
                             ('product','instantnoodle'), ('target_binding','c'*64),
                             ('boot_a_bytes',33554432), ('download_bytes',33554432)):
            refused('endpoint '+field, lambda field=field,value=value: run(
                machine, 'gate-boot', {'boot_nonce':'1'*64}, endpoint=dict(endpoint, **{field:value})))
        run(machine, 'gate-boot', {'boot_nonce':'1'*64}, endpoint=endpoint)
        gate_cohort = context('restore', '1'*64, '4'*64)
        original = {'original_sha256': ORIGINAL_SHA256, 'bytes':67108864,
                    'read_only':True, 'receiver_unused':True}
        run(machine, 'gate-read', original, cohort=gate_cohort)
        refused('replay consumes before target', lambda: run(machine, 'gate-read', original, cohort=gate_cohort))
        for field in interval:
            changed = dict(interval, **{field:not interval[field]})
            refused('closed interval validator '+field, lambda changed=changed: workflow.validate_interval(changed))
        run(machine, 'filesystem-boot', {'boot_nonce':'2'*64}, endpoint=endpoint, interval=interval)
        # A lost filesystem result never prevents known-original recovery.
        run(machine, 'restore-boot', {'boot_nonce':'3'*64}, endpoint=endpoint, interval=interval)
        refused('old restore UART instance refused', lambda: run(
            machine, 'restore-upload', {}, cohort=gate_cohort, interval=interval))
        reused_key = context('restore', '3'*64, '4'*64)
        refused('reused gate host key refused', lambda: run(
            machine, 'restore-upload', {}, cohort=reused_key, interval=interval))
        restore_cohort = context('restore', '3'*64, '6'*64)
        for field,value in (('profile','filesystem'), ('uptime_seconds',851), ('pid1_start_tick',0)):
            refused('upload cohort '+field, lambda field=field,value=value: run(
                machine, 'restore-upload', {}, cohort=dict(restore_cohort, **{field:value}), interval=interval))
        def lost_upload():
            calls.append('restore-upload')
            raise TimeoutError('modeled transport response lost after possible EOF')
        try:
            machine.dispatch('restore-upload', lost_upload, cohort=restore_cohort, interval=interval)
        except TimeoutError:
            pass
        else:
            raise AssertionError('Lost response was hidden')
        assert journal.consumed('restore-upload') and journal.outcome('restore-upload') is None
        checks.append('lost upload is durably consumed without claiming retirement')
        refused('lost response retains admitted host key', lambda: run(
            machine, 'restore-observe', {}, cohort=dict(restore_cohort,host_key_sha256='9'*64), interval=interval))
        with HostJournal.open(fixture_home/'main', plan) as reopened:
            restarted = workflow.Workflow(reopened, approval, binding)
            refused('reopening after lost upload retains admitted key', lambda: run(
                restarted, 'restore-observe', {}, cohort=dict(restore_cohort,host_key_sha256='9'*64), interval=interval))
        critical = fixture_home/'main'/'restore-upload.intent.json'
        damaged = json.loads(critical.read_text())
        damaged['context']['cohort'] = {}
        critical.chmod(0o600)
        critical.write_text(json.dumps(damaged)+'\n')
        critical.chmod(0o400)
        refused('damaged required upload context fails closed', lambda: run(
            machine, 'restore-observe', {}, cohort=restore_cohort, interval=interval))
        refused('lost upload never resubmitted', lambda: run(
            machine, 'restore-upload', {}, cohort=restore_cohort, interval=interval))
        refused('failure fallback needs fresh full bootloader', lambda: run(
            machine, 'fallback-flash', {}, interval=interval))
        run(machine, 'fallback-flash', {'acknowledged':True}, endpoint=endpoint, interval=interval)
        run(machine, 'rescue-boot', {'boot_nonce':'7'*64}, endpoint=endpoint, interval=interval)
        refused('rescue never uploads again', lambda: run(
            machine, 'rescue-upload', {}, cohort=context('restore','7'*64,'8'*64), interval=interval))
        run(machine, 'rescue-readback', original, cohort=context('restore','7'*64,'8'*64), interval=interval)
        run(machine, 'return-b-entry', {}, endpoint=endpoint)
        run(machine, 'return-b-start', {}, endpoint=endpoint)
        run(machine, 'android-final', {'android_b_verified':True})
        refused('closed workflow cannot format', lambda: run(
            machine, 'filesystem-observe', {}, cohort=context('filesystem','2'*64,'5'*64), interval=interval))
        checks.append('fallback is one firmware flash plus one read-only RAM boot')

    with HostJournal.create(fixture_home/'bad-gate', plan) as journal:
        machine = workflow.Workflow(journal, approval, binding)
        run(machine, 'gate-entry', {'android_b_verified':True, 'stage81_final_verified':True})
        run(machine, 'gate-boot', {'boot_nonce':'1'*64}, endpoint=endpoint)
        run(machine, 'gate-read', dict(original, original_sha256='0'*64), cohort=gate_cohort)
        refused('changed original prevents experiment', lambda: run(
            machine, 'filesystem-boot', {'boot_nonce':'2'*64}, endpoint=endpoint, interval=interval))
        run(machine, 'return-b-entry', {}, endpoint=endpoint)
        checks.append('failed preimage gate still permits Android recovery without writes')
    with HostJournal.create(fixture_home/'lost-boot', plan) as journal:
        machine = workflow.Workflow(journal, approval, binding)
        run(machine, 'gate-entry', {'android_b_verified':True, 'stage81_final_verified':True})
        def lost_boot():
            calls.append('gate-boot')
            raise TimeoutError('modeled boot ACK lost')
        try:
            machine.dispatch('gate-boot', lost_boot, endpoint=endpoint, boot_nonce='1'*64)
        except TimeoutError:
            pass
        assert journal.outcome('gate-boot') is None
        run(machine, 'gate-read', original, cohort=gate_cohort)
        checks.append('authenticated new cohort binds boot intent despite lost ACK')
    for index,field in enumerate(interval):
        with HostJournal.create(fixture_home/('interval-'+str(index)), plan) as journal:
            machine = workflow.Workflow(journal, approval, binding)
            run(machine, 'gate-entry', {'android_b_verified':True, 'stage81_final_verified':True})
            run(machine, 'gate-boot', {'boot_nonce':'1'*64}, endpoint=endpoint)
            run(machine, 'gate-read', original, cohort=gate_cohort)
            changed = dict(interval, **{field:not interval[field]})
            refused('interval incident '+field, lambda: run(
                machine, 'filesystem-boot', {'boot_nonce':'2'*64}, endpoint=endpoint, interval=changed))
            assert journal.consumed('interval-violation')
            refused('later telemetry cannot erase '+field, lambda: run(
                machine, 'filesystem-boot', {'boot_nonce':'2'*64}, endpoint=endpoint, interval=interval))
    with HostJournal.create(fixture_home/'normal', plan) as journal:
        machine = workflow.Workflow(journal, approval, binding)
        run(machine, 'gate-entry', {'android_b_verified':True, 'stage81_final_verified':True})
        run(machine, 'gate-boot', {'boot_nonce':'1'*64}, endpoint=endpoint)
        run(machine, 'gate-read', original, cohort=gate_cohort)
        run(machine, 'filesystem-boot', {'boot_nonce':'2'*64}, endpoint=endpoint, interval=interval)
        run(machine, 'filesystem-observe', {'optional_checkpoint':'malformed'},
            cohort=context('filesystem','2'*64,'5'*64), interval=interval)
        # A syntactically valid but damaged optional journal record must not
        # crash recovery before the valid current cohort can be authenticated.
        optional = fixture_home/'normal'/'filesystem-observe.intent.json'
        damaged = json.loads(optional.read_text())
        damaged['context']['cohort'] = {'profile':'filesystem'}
        optional.chmod(0o600)
        optional.write_text(json.dumps(damaged)+'\n')
        optional.chmod(0o400)
        checks.append('damaged optional cohort does not suppress mandatory recovery')
        run(machine, 'restore-boot', {'boot_nonce':'3'*64}, endpoint=endpoint, interval=interval)
        run(machine, 'restore-upload', {'receiver_acknowledged':True}, cohort=restore_cohort, interval=interval)
        refused('SSH host key change within boot', lambda: run(
            machine, 'restore-observe', {}, cohort=dict(restore_cohort,host_key_sha256='f'*64), interval=interval))
        run(machine, 'restore-observe', {'worker_retired':True,'original_reported_restored':True},
            cohort=restore_cohort, interval=interval)
        run(machine, 'restore-readback', dict(original,receiver_unused=False), cohort=restore_cohort, interval=interval)
        refused('verified restoration needs no fallback write', lambda: run(
            machine, 'fallback-flash', {}, endpoint=endpoint, interval=interval))
        run(machine, 'return-b-entry', {}, endpoint=endpoint)
        run(machine, 'return-b-start', {}, endpoint=endpoint)
        run(machine, 'android-final', {'android_b_verified':True})
        checks.append('normal three-boot restoration tolerates malformed optional evidence')
    with HostJournal.create(fixture_home/'locked', plan) as first:
        with HostJournal.open(fixture_home/'locked', plan) as second:
            with first.exclusive():
                refused('same instance cannot reenter a phase', lambda: workflow.Workflow(
                    first, approval, binding).dispatch('gate-entry', lambda:calls.append('bad')))
                refused('concurrent workflow cannot actuate', lambda: workflow.Workflow(
                    second, approval, binding).dispatch('gate-entry', lambda:calls.append('bad')))
        checks.append('workflow lock released on exit')
print(json.dumps({'controls_passed':len(checks),
                  'scope':'actual private RAM journal/dispatch; cohort, approval and target commands modeled; no phone/network'}))
