#!/usr/bin/env python3
"""Actual controller/journal ordering, with transport observations modeled."""

from pathlib import Path
import hashlib
import json
import os
import runpy
import sys
import tempfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import shiba_storage_packet as packet
from shiba_ufs_live import private_json
from shiba_ufs_host_journal import HostJournal


def main():
    assert hasattr(packet, 'StorageController'), 'The storage capture controller is missing'
    model = runpy.run_path(str(ROOT / 'tests/ufs-host-session.py'))
    fixture = json.loads((ROOT / 'tests/fixtures/shiba-storage-256gb.json').read_bytes())
    checks = 0
    for scenario in ('complete', 'unknown-gpt', 'lost-response', 'wrong-original', 'no-pty'):
        with tempfile.TemporaryDirectory(prefix='shiba-storage-session-') as temporary:
            home = Path(temporary)
            runtime = home / 'runtime'
            runtime.mkdir(mode=0o700)
            evidence = {}
            for name, field in [('storage-inventory.json', 'inventory'),
                                ('storage-assessment.json', 'assessment')]:
                private_json(home / name, fixture[field])
                evidence[name] = hashlib.sha256((home / name).read_bytes()).hexdigest()
            with HostJournal.create(runtime / 'journal', model['PLAN']) as journal:
                io = model['ModelIO'](journal)
                io.plan = {'evidence': evidence}
                if scenario == 'no-pty':
                    io.pty = lambda: False
                if scenario == 'wrong-original':
                    readback = io.readback
                    io.readback = lambda **kwargs: dict(readback(**kwargs), original_sha256='f' * 64)
                captures = []
                def capture(connection, inventory, assessment, actual_runtime):
                    assert journal.consumed('gate-read')
                    assert inventory == fixture['inventory'] and assessment == fixture['assessment']
                    assert actual_runtime == runtime
                    captures.append('once')
                    if scenario == 'lost-response':
                        raise TimeoutError('Modeled response loss')
                    return {'metadata_capture_verified': True, 'raw_gpt_verified': scenario != 'unknown-gpt',
                            'worker_retired': True, 'receiver_unused': True}
                original_capture = packet.collect_snapshot
                packet.collect_snapshot = capture
                try:
                    controller = packet.StorageController(runtime, journal, model['APPROVAL'], model['BINDING'], io)
                    controller.enter()
                    controller.boot('gate-boot')
                    for action in ('filesystem-boot', 'restore-boot', 'rescue-boot'):
                        try:
                            controller.boot(action)
                        except ValueError:
                            pass
                        else:
                            raise AssertionError('Read-only controller admitted ' + action)
                    expected_failure = scenario in ('lost-response', 'wrong-original', 'no-pty')
                    try:
                        controller.gate()
                    except (ValueError, TimeoutError):
                        assert expected_failure
                    else:
                        assert not expected_failure
                    count = len(captures)
                    try:
                        controller.gate()
                    except ValueError:
                        pass
                    else:
                        raise AssertionError('Consumed metadata acquisition repeated')
                    assert len(captures) == count
                    assert count == (0 if scenario in ('wrong-original', 'no-pty') else 1)
                    controller.return_b()
                    controller.final()
                    result = packet.FrozenStoragePacket.experiment_summary(None, controller)
                    assert result['metadata_capture_verified'] is (not expected_failure)
                    assert result['raw_gpt_verified'] is (scenario == 'complete')
                    assert not result['mobile_nixos_root_installed']
                    assert journal.outcome('android-final')['observation']['android_b_verified']
                    assert io.events.count('gate-boot') == 1
                    # Exercise the shared closure and this profile's result hook.
                    (runtime / 'uart').mkdir(mode=0o700)
                    terminal = dict(plan_sha256=model['PLAN'], reason='stop-request', errors=[],
                                    serial_opened=True, serial_bytes_written=0)
                    descriptor = os.open(runtime / 'uart/uart-reader-result.json',
                                         os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    try:
                        os.write(descriptor, (json.dumps(terminal) + '\n').encode())
                    finally:
                        os.close(descriptor)
                    network = runtime / 'network-gate-read'
                    network.mkdir(mode=0o700)
                    private_json(network / 'network-result.json', {
                        'action': 'gate-read', 'role': 'restore',
                        'boot_nonce': journal.context('gate-boot')['boot_nonce'],
                        'closed': True, 'cleanup_errors': []})
                    frozen = object.__new__(packet.FrozenStoragePacket)
                    frozen.plan_sha = model['PLAN']
                    summary = frozen.finish(runtime, controller)
                    assert summary['accepted'] is (scenario == 'complete')
                    assert summary['uart_closed'] and summary['host_network_cleanup_verified']
                finally:
                    packet.collect_snapshot = original_capture
                checks += 1
    print(json.dumps({'controls_passed': checks,
                      'scope': 'Controller, real one-use journal, read gate and return policy; transport modeled'}))


if __name__ == '__main__':
    main()
