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

GEOMETRY = (
    ('backup', 'table', TOTAL_BLOCKS - 4, BLOCK_BYTES),
    ('backup', 'header', TOTAL_BLOCKS - 1, 4 * BLOCK_BYTES),
    ('primary', 'table', 3, 3 * BLOCK_BYTES),
    ('primary', 'header', 1, BLOCK_BYTES),
)
CONTRACT = {
    'kind': 'shiba-gpt-original-rewrite-v1',
    'device_mutation_allowed': False,
    'layout_change': False,
    'hardware_qualified': False,
    'fresh_original_pair_required': True,
    'all_lun0_partitions_unmounted_required': True,
    'separate_kernel_metadata_profile_required': True,
    'final_original_pair_readback_required': True,
    'on_uncertain_completion': 'stop_and_require_recovery',
    'maximum_payload_bytes': 4 * BLOCK_BYTES,
    'maximum_userspace_write_calls': 4,
    'maximum_userspace_whole_lun_flush_calls': 4,
    'kernel_dispatch_budget_qualified': False,
    'native_logical_block_bytes': BLOCK_BYTES,
    'native_disk_blocks': TOTAL_BLOCKS,
}


def encoded_json(value):
    try:
        return (json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + '\n').encode('ascii')
    except (TypeError, ValueError):
        raise ValueError('The manifest is not a supported JSON value') from None


def payload_operations(blocks):
    expected = {f'{sequence:02d}-{copy}-{role}.original.bin'
                for sequence, (copy, role, unused_lba, unused_offset) in enumerate(GEOMETRY, 1)}
    require(type(blocks) is dict and set(blocks) == expected,
            'Exactly the four fixed original payload filenames are required')
    operations = []
    for sequence, (copy, role, lba, unused_offset) in enumerate(GEOMETRY, 1):
        name = f'{sequence:02d}-{copy}-{role}.original.bin'
        payload = blocks[name]
        require(type(payload) is bytes and len(payload) == BLOCK_BYTES,
                'Each original payload must be one immutable complete native block')
        operations.append({
            'sequence': sequence, 'copy': copy, 'role': role,
            'native_lba': lba, 'native_blocks': 1, 'bytes': BLOCK_BYTES,
            'payload_file': name, 'payload_sha256': sha(payload),
            'after_write': ['checked_lun0_flush', 'direct_payload_readback',
                            'untouched_original_copy_readback'],
        })
    return operations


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
    sources = {'primary': primary, 'backup': backup}
    blocks = {f'{sequence:02d}-{copy}-{role}.original.bin': sources[copy][offset:offset + BLOCK_BYTES]
              for sequence, (copy, role, unused_lba, offset) in enumerate(GEOMETRY, 1)}
    manifest = {
        **CONTRACT,
        'original_sha256': {'primary': sha(primary), 'backup': sha(backup)},
        'proposed_sha256': {'primary': sha(proposed_primary), 'backup': sha(proposed_backup)},
        'proposal_manifest_canonical_sha256': sha(encoded_json(proposal)),
        'operations': payload_operations(blocks),
    }
    return blocks, manifest


def write_artifacts(path, blocks, manifest):
    require(type(blocks) is dict and type(manifest) is dict, 'A complete transaction packet is required')
    blocks = blocks.copy()
    encoded = encoded_json(manifest)
    manifest = json.loads(encoded)
    operations = payload_operations(blocks)
    require(set(manifest) == set(CONTRACT) | {'original_sha256', 'proposed_sha256',
            'proposal_manifest_canonical_sha256', 'operations'}, 'The transaction manifest fields changed')
    require(encoded_json(manifest.get('operations')) == encoded_json(operations),
            'The operation order, geometry or payload bindings changed')
    require(all(encoded_json(manifest.get(key)) == encoded_json(value)
                for key, value in CONTRACT.items()), 'The fixed transaction contract changed')
    def digest(value):
        return type(value) is str and len(value) == 64 and all(c in '0123456789abcdef' for c in value)
    for name in ('original_sha256', 'proposed_sha256'):
        value = manifest[name]
        require(type(value) is dict and set(value) == {'primary', 'backup'}
                and all(digest(item) for item in value.values()), 'The source digest bindings changed')
    require(digest(manifest['proposal_manifest_canonical_sha256']), 'The proposal digest binding changed')
    path.mkdir(mode=0o700)
    directory = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        owned = os.fstat(directory)
        require(owned.st_uid == os.getuid() and stat.S_IMODE(owned.st_mode) == 0o700,
                'The transaction directory must be private and owned by the caller')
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
