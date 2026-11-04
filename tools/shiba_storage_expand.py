#!/usr/bin/env python3
"""Generate private host GPT proposals; never open or modify a device."""

from pathlib import Path
import argparse
import hashlib
import json
import os
import stat
import struct
import uuid
import zlib

from shiba_storage_gpt import (BLOCK_BYTES, ENTRY, ENTRY_BYTES, TABLE_BYTES,
                               parse_copies, parse_header)
from shiba_storage_layout import build_proposal, require

ROOT_TYPE_GUID = uuid.UUID('ca7d7ccb-63ed-4c53-861c-1742536059cc')
TOTAL_BLOCKS = 62436352


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read_regular_file(path, maximum_bytes, *, exact_bytes=None):
    metadata = os.open(path, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC)
    descriptor = None
    try:
        before = os.fstat(metadata)
        require(stat.S_ISREG(before.st_mode) and 0 < before.st_size <= maximum_bytes
                and (exact_bytes is None or before.st_size == exact_bytes),
                'The source must be a regular file within its permitted size')
        expected_bytes = before.st_size
        descriptor = os.open('/proc/self/fd/' + str(metadata), os.O_RDONLY | os.O_CLOEXEC)
        raw = bytearray()
        while len(raw) <= expected_bytes:
            block = os.read(descriptor, min(65536, expected_bytes + 1 - len(raw)))
            if not block:
                break
            raw.extend(block)
        after = os.fstat(descriptor)
        fields = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns')
        require(len(raw) == expected_bytes
                and all(getattr(before, field) == getattr(after, field) for field in fields),
                'The source changed or returned an incomplete read')
        return bytes(raw)
    finally:
        if descriptor is not None:
            os.close(descriptor)
        os.close(metadata)


def read_source_snapshot(path, expected_bytes):
    return read_regular_file(path, expected_bytes, exact_bytes=expected_bytes)


def unique_root_guid(value, gpt):
    require(type(value) is str, 'A canonical root GUID is required')
    try:
        parsed = uuid.UUID(value)
    except ValueError:
        raise ValueError('Invalid root GUID') from None
    require(str(parsed) == value and parsed.int != 0, 'A canonical nonzero root GUID is required')
    used = {item['unique_guid'] for item in gpt['partitions']} | {gpt['disk_guid']}
    require(value not in used, 'The proposed root GUID collides with an existing identity')
    return parsed


def changed_blocks(before, after, start_lba):
    return [start_lba + offset // BLOCK_BYTES
            for offset in range(0, len(before), BLOCK_BYTES)
            if before[offset:offset + BLOCK_BYTES] != after[offset:offset + BLOCK_BYTES]]


def original_layout(primary, backup, inventory, assessment, android_gib, root_guid):
    require(type(primary) is bytes and type(backup) is bytes, 'Immutable snapshot bytes are required')
    layout = build_proposal(inventory, assessment, android_gib)
    disk = next(item for item in inventory['blocks'] if item['name'] == 'sda')
    require(disk['size512'] == TOTAL_BLOCKS * 8,
            'The inventory disk capacity differs from the captured header geometry')
    gpt = parse_copies(primary, backup, TOTAL_BLOCKS, profile='shiba-captured-34')
    actual = {f"sda{item['number']}": (item['partname'], item['first_lba'] * 8,
              (item['last_lba'] - item['first_lba'] + 1) * 8) for item in gpt['partitions']}
    expected = {item['name']: (item['partname'], item['start512'], item['size512'])
                for item in inventory['blocks']
                if item['name'].startswith('sda') and item['name'] != 'sda'}
    require(actual == expected, 'The supplied GPT differs from the qualified inventory')
    root_identity = unique_root_guid(root_guid, gpt)
    return layout, gpt, root_identity


def root_entry(root, root_identity):
    last = root['native_start_lba'] + root['native_blocks'] - 1
    return ENTRY.pack(ROOT_TYPE_GUID.bytes_le, root_identity.bytes_le,
                      root['native_start_lba'], last, 0, 'nixos-root'.encode('utf-16-le'))


def verify_expansion(primary, backup, proposed_primary, proposed_backup,
                     inventory, assessment, android_gib, root_guid):
    layout, unused_gpt, root_identity = original_layout(
        primary, backup, inventory, assessment, android_gib, root_guid)
    for before, after, header_offset, table_offset in (
        (primary, proposed_primary, BLOCK_BYTES, 2 * BLOCK_BYTES),
        (backup, proposed_backup, 4 * BLOCK_BYTES, 0),
    ):
        require(type(after) is bytes and len(after) == len(before), 'Proposed snapshot size or type changed')
        allowed = set()
        for start, count in ((header_offset + 16, 4), (header_offset + 80, 4),
                             (header_offset + 88, 4), (table_offset + 33 * ENTRY_BYTES + 40, 8),
                             (table_offset + 34 * ENTRY_BYTES, ENTRY_BYTES)):
            allowed.update(range(start, start + count))
        require(all(old == new or offset in allowed
                    for offset, (old, new) in enumerate(zip(before, after))),
                'A protected metadata byte changed')
    p = parse_header(proposed_primary[BLOCK_BYTES:2 * BLOCK_BYTES], 1, TOTAL_BLOCKS - 1,
                     2, TOTAL_BLOCKS, entry_count=128)
    b = parse_header(proposed_backup[-BLOCK_BYTES:], TOTAL_BLOCKS - 1, 1,
                     TOTAL_BLOCKS - 5, TOTAL_BLOCKS, entry_count=128)
    table = proposed_primary[2 * BLOCK_BYTES:]
    require(table == proposed_backup[:TABLE_BYTES], 'Proposed table mirrors differ')
    require(zlib.crc32(table) == p['table_crc'] == b['table_crc'], 'Proposed table CRC mismatch')
    userdata = layout['android_userdata']
    expected_last = (userdata['start512'] + userdata['size512']) // 8 - 1
    require(struct.unpack_from('<Q', table, 33 * ENTRY_BYTES + 40)[0] == expected_last,
            'Proposed userdata does not match the selected allocation')
    require(table[34 * ENTRY_BYTES:35 * ENTRY_BYTES] == root_entry(layout['linux_root'], root_identity),
            'Proposed root entry differs from its intended identity or extent')
    return {'proposed_pair_consistent': True, 'device_mutation_allowed': False,
            'firmware_compatibility_qualified': False,
            'changed_native_blocks': {
                'primary': changed_blocks(primary, proposed_primary, 0),
                'backup': changed_blocks(backup, proposed_backup, TOTAL_BLOCKS - 5),
            }}


def propose_expansion(primary, backup, inventory, assessment, android_gib, root_guid):
    layout, unused_gpt, root_identity = original_layout(
        primary, backup, inventory, assessment, android_gib, root_guid)
    userdata = layout['android_userdata']
    root = dict(layout['linux_root'], unique_guid=root_guid, type_guid=str(ROOT_TYPE_GUID))
    table = bytearray(primary[2 * BLOCK_BYTES:])
    userdata_last = (userdata['start512'] + userdata['size512']) // 8 - 1
    struct.pack_into('<Q', table, 33 * ENTRY_BYTES + 40, userdata_last)
    table[34 * ENTRY_BYTES:35 * ENTRY_BYTES] = root_entry(root, root_identity)
    proposed_primary, proposed_backup = bytearray(primary), bytearray(backup)
    proposed_primary[2 * BLOCK_BYTES:] = table
    proposed_backup[:TABLE_BYTES] = table
    for raw, header_offset in ((proposed_primary, BLOCK_BYTES), (proposed_backup, 4 * BLOCK_BYTES)):
        struct.pack_into('<I', raw, header_offset + 80, 128)
        struct.pack_into('<I', raw, header_offset + 88, zlib.crc32(table))
        struct.pack_into('<I', raw, header_offset + 16, 0)
        struct.pack_into('<I', raw, header_offset + 16,
                         zlib.crc32(raw[header_offset:header_offset + 92]))
    proposed_primary, proposed_backup = bytes(proposed_primary), bytes(proposed_backup)
    verified = verify_expansion(primary, backup, proposed_primary, proposed_backup,
                                inventory, assessment, android_gib, root_guid)
    manifest = {
        'kind': 'shiba-gpt-expansion-proposal-v1',
        'device_mutation_allowed': False,
        'firmware_compatibility_qualified': False,
        'root_installed': False,
        'proposed_pair_consistent': verified['proposed_pair_consistent'],
        'android_boot_requires_userdata_recreation': True,
        'entry_count_before': 34,
        'entry_count_after': 128,
        'native_logical_block_bytes': BLOCK_BYTES,
        'native_disk_blocks': TOTAL_BLOCKS,
        'android_gib': android_gib,
        'android_userdata': userdata,
        'linux_root': root,
        'alignment_gap_bytes': layout['alignment_gap_bytes'],
        'protected_partitions_preserved': len(layout['preserved_partitions']),
        'original_sha256': {'primary': sha(primary), 'backup': sha(backup)},
        'proposed_sha256': {'primary': sha(proposed_primary), 'backup': sha(proposed_backup)},
        'changed_native_blocks': verified['changed_native_blocks'],
        'blockers': [
            'Bootloader and controlled-update compatibility with the expanded table is unqualified.',
            'Affected-data backup, userdata recreation, owner restore and rollback require a reviewed procedure.',
            'The intended production UFS write policy and actual encrypted-root boot remain unqualified.',
            'No device-write or installation approval is supplied by this proposal.',
        ],
    }
    return proposed_primary, proposed_backup, manifest


def write_artifacts(path, primary, backup, manifest):
    path.mkdir(mode=0o700)
    directory = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        owned = os.fstat(directory)
        require(owned.st_uid == os.getuid() and stat.S_IMODE(owned.st_mode) == 0o700,
                'The proposal directory must be private and owned by the caller')
        encoded = (json.dumps(manifest, indent=2, sort_keys=True, allow_nan=False) + '\n').encode('ascii')
        for name, raw in (('primary.proposed.bin', primary), ('backup.proposed.bin', backup),
                          ('manifest.json', encoded)):
            descriptor = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                                 0o600, dir_fd=directory)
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
                'The proposal directory identity changed')
        return sha(encoded)
    finally:
        os.close(directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inventory', required=True, type=Path)
    parser.add_argument('--assessment', required=True, type=Path)
    parser.add_argument('--primary-gpt', required=True, type=Path)
    parser.add_argument('--backup-gpt', required=True, type=Path)
    parser.add_argument('--android-gib', type=int, choices=(16, 32), default=32)
    parser.add_argument('--root-guid', required=True)
    parser.add_argument('--output-directory', required=True, type=Path)
    args = parser.parse_args()
    try:
        primary, backup, manifest = propose_expansion(
            read_source_snapshot(args.primary_gpt, 6 * BLOCK_BYTES),
            read_source_snapshot(args.backup_gpt, 5 * BLOCK_BYTES),
            json.loads(read_regular_file(args.inventory, 1024 * 1024)),
            json.loads(read_regular_file(args.assessment, 1024 * 1024)),
            args.android_gib, args.root_guid)
        digest = write_artifacts(args.output_directory, primary, backup, manifest)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(json.dumps({'kind': manifest['kind'], 'device_mutation_allowed': False,
                      'firmware_compatibility_qualified': False, 'manifest_sha256': digest,
                      'output_directory': str(args.output_directory),
                      'linux_root_bytes': manifest['linux_root']['bytes']}))


if __name__ == '__main__':
    main()
