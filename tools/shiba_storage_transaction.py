#!/usr/bin/env python3
"""Prepare private original-GPT rewrite artifacts; never open a device for I/O."""

from pathlib import Path
import argparse
import json
import os
import stat

from shiba_storage_expand import (BLOCK_BYTES, TOTAL_BLOCKS, propose_expansion,
                                  read_regular_file, read_source_snapshot, sha)
from shiba_storage_layout import require


def encoded_json(value):
    try:
        return (json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + '\n').encode('ascii')
    except (TypeError, ValueError):
        raise ValueError('The manifest is not a supported JSON value') from None


def prepare_original_rewrite(primary, backup, proposed_primary, proposed_backup,
                             proposal, inventory, assessment):
    require(type(proposal) is dict and type(proposal.get('linux_root')) is dict,
            'A complete expansion proposal manifest is required')
    require(type(proposal.get('android_gib')) is int and proposal['android_gib'] == 32,
            'The transaction requires the selected 32 GiB Android allocation')
    expected_primary, expected_backup, expected_manifest = propose_expansion(
        primary, backup, inventory, assessment, proposal['android_gib'],
        proposal['linux_root'].get('unique_guid'))
    require(type(proposed_primary) is bytes and type(proposed_backup) is bytes
            and proposed_primary == expected_primary and proposed_backup == expected_backup,
            'The proposed copies differ from the regenerated expansion')
    require(encoded_json(proposal) == encoded_json(expected_manifest),
            'The proposal manifest differs from the regenerated expansion')
    blocks, operations = {}, []
    for copy, role, lba, source, offset in (
        ('backup', 'table', TOTAL_BLOCKS - 4, backup, BLOCK_BYTES),
        ('backup', 'header', TOTAL_BLOCKS - 1, backup, 4 * BLOCK_BYTES),
        ('primary', 'table', 3, primary, 3 * BLOCK_BYTES),
        ('primary', 'header', 1, primary, BLOCK_BYTES),
    ):
        sequence = len(operations) + 1
        name = f'{sequence:02d}-{copy}-{role}.original.bin'
        payload = source[offset:offset + BLOCK_BYTES]
        require(len(payload) == BLOCK_BYTES, 'An original native block is incomplete')
        blocks[name] = payload
        operations.append({
            'sequence': sequence, 'copy': copy, 'role': role,
            'native_lba': lba, 'native_blocks': 1, 'bytes': BLOCK_BYTES,
            'payload_file': name, 'payload_sha256': sha(payload),
            'after_write': ['checked_lun0_flush', 'direct_payload_readback',
                            'untouched_original_copy_readback'],
        })
    manifest = {
        'kind': 'shiba-gpt-original-rewrite-v1',
        'device_mutation_allowed': False,
        'layout_change': False,
        'hardware_qualified': False,
        'fresh_original_pair_required': True,
        'all_lun0_partitions_unmounted_required': True,
        'separate_kernel_metadata_profile_required': True,
        'on_uncertain_completion': 'stop_and_require_recovery',
        'maximum_payload_bytes': 4 * BLOCK_BYTES,
        'maximum_userspace_write_calls': 4,
        'maximum_userspace_whole_lun_flush_calls': 4,
        'kernel_dispatch_budget_qualified': False,
        'native_logical_block_bytes': BLOCK_BYTES,
        'native_disk_blocks': TOTAL_BLOCKS,
        'original_sha256': {'primary': sha(primary), 'backup': sha(backup)},
        'proposed_sha256': {'primary': sha(proposed_primary), 'backup': sha(proposed_backup)},
        'proposal_manifest_canonical_sha256': sha(encoded_json(proposal)),
        'operations': operations,
    }
    return blocks, manifest


def write_artifacts(path, blocks, manifest):
    path.mkdir(mode=0o700)
    directory = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        owned = os.fstat(directory)
        require(owned.st_uid == os.getuid() and stat.S_IMODE(owned.st_mode) == 0o700,
                'The transaction directory must be private and owned by the caller')
        encoded = encoded_json(manifest)
        for name, raw in (*blocks.items(), ('manifest.json', encoded)):
            descriptor = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                                 | os.O_CLOEXEC, 0o600, dir_fd=directory)
            try:
                pending = memoryview(raw)
                while pending:
                    count = os.write(descriptor, pending)
                    require(count > 0, 'Incomplete private artifact write')
                    pending = pending[count:]
                os.fchmod(descriptor, 0o400)
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        os.fsync(directory)
        named = path.lstat()
        require((named.st_dev, named.st_ino) == (owned.st_dev, owned.st_ino),
                'The transaction directory identity changed')
        return sha(encoded)
    finally:
        os.close(directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('inventory', 'assessment', 'primary-gpt', 'backup-gpt',
                 'proposed-primary-gpt', 'proposed-backup-gpt', 'proposal-manifest',
                 'output-directory'):
        parser.add_argument('--' + name, required=True, type=Path)
    args = parser.parse_args()
    try:
        blocks, manifest = prepare_original_rewrite(
            read_source_snapshot(args.primary_gpt, 6 * BLOCK_BYTES),
            read_source_snapshot(args.backup_gpt, 5 * BLOCK_BYTES),
            read_source_snapshot(args.proposed_primary_gpt, 6 * BLOCK_BYTES),
            read_source_snapshot(args.proposed_backup_gpt, 5 * BLOCK_BYTES),
            json.loads(read_regular_file(args.proposal_manifest, 1024 * 1024)),
            json.loads(read_regular_file(args.inventory, 1024 * 1024)),
            json.loads(read_regular_file(args.assessment, 1024 * 1024)))
        digest = write_artifacts(args.output_directory, blocks, manifest)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(json.dumps({'kind': manifest['kind'], 'device_mutation_allowed': False,
                      'layout_change': False, 'manifest_sha256': digest}))


if __name__ == '__main__':
    main()
