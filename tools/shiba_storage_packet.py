#!/usr/bin/env python3
"""Dispatch a frozen one-boot read-only Shiba storage snapshot packet."""

import argparse
import hashlib
import json
import sys

from shiba_ufs_packet import FrozenPacket, document
from shiba_ufs_packet import CODE as UFS_CODE, LIMITS as UFS_LIMITS
from shiba_ufs_session import Controller, operation_lock
from shiba_ufs_live import read_private
from shiba_ufs_filesystem_host import _require, ORIGINAL_BYTES, ORIGINAL_SHA256
from shiba_storage_snapshot import collect_snapshot, inventory_rows

CODE = (*UFS_CODE, 'shiba_storage_packet.py', 'shiba_storage_snapshot.py',
        'shiba_storage_layout.py', 'shiba_storage_gpt.py', 'storage-snapshot.sh')
LIMITS = dict(UFS_LIMITS, normal_ram_boots=1, maximum_ram_boots=1,
              read_only_reopen_attempts=0, original_uploads=0,
              firmware_boot_a_flashes=0, filesystem_write_budget_bytes=0,
              raw_restore_write_commands=0, raw_restore_payload_bytes=0,
              raw_restore_flushes=0, metadata_read_commands=6,
              metadata_read_bytes=221184, boot_a_gate_read_bytes=67108864,
              startup_boot_b_read_bytes=131072)
MODES = ('check', 'init', 'enter', 'gate-boot', 'gate', 'return-b', 'final', 'stop')


class StorageController(Controller):
    def boot(self, action):
        _require(action == 'gate-boot', 'Only the one read-only gate boot is available')
        return super().boot(action)

    def gate(self):
        def acquire(connection):
            original = connection.readback(unused=True)
            _require(original.get('original_sha256') == ORIGINAL_SHA256
                     and type(original.get('bytes')) is int and original['bytes'] == ORIGINAL_BYTES
                     and original.get('read_only') is True and original.get('receiver_unused') is True,
                     'The full original boot_a gate did not pass')
            _require(connection.pty() is True, 'Authenticated SSH PTY is not verified')
            evidence = []
            for name in ('storage-inventory.json', 'storage-assessment.json'):
                raw = read_private(self.runtime.parent / name, 2 * 1024 * 1024)
                _require(hashlib.sha256(raw).hexdigest() == self.io.plan['evidence'][name],
                         'Frozen storage evidence changed')
                evidence.append(document(raw))
            captured = collect_snapshot(connection, *evidence, self.runtime)
            return dict(original, pty_verified=True, storage_snapshot=captured)
        with operation_lock(self.runtime):
            return self._network('gate-read', 'gate-boot', acquire)


class FrozenStoragePacket(FrozenPacket):
    schema = 'shiba-storage-snapshot-v1'
    code = CODE
    limits = LIMITS
    modes = MODES
    controller_type = StorageController
    success_fields = ('metadata_capture_verified', 'raw_gpt_verified', 'worker_retired',
                      'ssh_pty_verified', 'original_independently_verified')

    def __init__(self, folder, plan_sha256):
        super().__init__(folder, plan_sha256)
        inventory_rows(self.evidence['storage-inventory.json'], self.evidence['storage-assessment.json'])

    def experiment_summary(self, controller):
        gate = controller.workflow._result('gate-read')
        snapshot = gate.get('storage_snapshot', {}) if type(gate) is dict else {}
        return {
            'metadata_capture_verified': snapshot.get('metadata_capture_verified') is True,
            'raw_gpt_verified': snapshot.get('raw_gpt_verified') is True,
            'worker_retired': snapshot.get('worker_retired') is True,
            'ssh_pty_verified': type(gate) is dict and gate.get('pty_verified') is True,
            'original_independently_verified': controller.workflow._original('gate-read', unused=True),
            'mobile_nixos_root_installed': False,
            'device_mutation_allowed': False,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder')
    parser.add_argument('--plan-sha256', required=True)
    parser.add_argument('mode', choices=MODES)
    args = parser.parse_args()
    try:
        result = FrozenStoragePacket(args.folder, args.plan_sha256).dispatch(args.mode)
    except (ValueError, OSError, KeyError) as error:
        print(str(error) if isinstance(error, ValueError) else type(error).__name__, file=sys.stderr)
        return 1
    print(json.dumps(result, separators=(',', ':'), sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
