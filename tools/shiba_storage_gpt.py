"""Verify the bounded native-4K Shiba GPT snapshots without writing a disk."""

import hashlib
import os
import re
import stat
import struct
import uuid
import zlib


BLOCK_BYTES = 4096
ENTRY_BYTES = 128
ENTRY_COUNT = 128
TABLE_BYTES = ENTRY_BYTES * ENTRY_COUNT
FORMAT_PROFILES = ('uefi-native-128', 'shiba-captured-34')
HEADER = struct.Struct('<8sIIIIQQQQ16sQIII')
HEADER_FIELDS = ('signature', 'revision', 'header_bytes', 'header_crc', 'reserved',
                 'current_lba', 'alternate_lba', 'first_usable', 'last_usable',
                 'disk_guid', 'table_lba', 'entry_count', 'entry_bytes', 'table_crc')
ENTRY = struct.Struct('<16s16sQQQ72s')


class GPTError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise GPTError('GPT: ' + message)


def read_snapshot(path, expected_bytes):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    try:
        before = os.fstat(fd)
        require(stat.S_ISREG(before.st_mode) and before.st_size == expected_bytes,
                'snapshot must be a regular file of the exact captured size')
        raw = os.read(fd, expected_bytes + 1)
        after = os.fstat(fd)
        fields = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns')
        require(len(raw) == expected_bytes
                and all(getattr(before, key) == getattr(after, key) for key in fields),
                'snapshot changed or returned an incomplete read')
        return raw
    finally:
        os.close(fd)


def parse_header(block, current, alternate, table, total_blocks, *, entry_count=ENTRY_COUNT):
    header = dict(zip(HEADER_FIELDS, HEADER.unpack_from(block)))
    require(header['signature'] == b'EFI PART'
            and header['revision'] == 0x10000
            and header['header_bytes'] == HEADER.size
            and header['reserved'] == 0, 'unsupported header format')
    checked = bytearray(block[:HEADER.size])
    checked[16:20] = bytes(4)
    require(zlib.crc32(checked) == header['header_crc'], 'header CRC mismatch')
    require(header['current_lba'] == current and header['alternate_lba'] == alternate,
            'header location disagrees with native disk geometry')
    require(header['first_usable'] == 6 and header['last_usable'] == total_blocks-6,
            'usable native range disagrees with the bounded capture')
    require(header['table_lba'] == table and header['entry_count'] == entry_count
            and header['entry_bytes'] == ENTRY_BYTES, 'unsupported entry-array layout')
    require(header['disk_guid'] != bytes(16), 'zero disk GUID')
    return header


def parse_copies(primary, backup, total_native_blocks, *, profile='uefi-native-128'):
    require(type(profile) is str and profile in FORMAT_PROFILES,
            'unsupported explicit format profile')
    require(type(total_native_blocks) is int and 11 < total_native_blocks < 2**64,
            'invalid native disk size')
    observed = profile == 'shiba-captured-34'
    if observed:
        require(total_native_blocks == 62436352, 'captured format native disk size changed')
    entry_count = 34 if observed else ENTRY_COUNT
    declared_table_bytes = entry_count * ENTRY_BYTES
    require(len(primary) == 6 * BLOCK_BYTES and len(backup) == 5 * BLOCK_BYTES,
            'snapshots do not cover the exact bounded reserved regions')
    require(primary[510:512] == b'\x55\xaa', 'missing protective MBR signature')
    mbr_entries = [primary[446+i*16:462+i*16] for i in range(4)]
    protective = [entry for entry in mbr_entries if entry[4] == 0xee]
    require(len(protective) == 1 and all(entry[4] in (0, 0xee) for entry in mbr_entries),
            'missing or hybrid protective MBR')
    mbr_start, mbr_size = struct.unpack_from('<II', protective[0], 8)
    expected_mbr_size = 0xffffffff if observed else min(total_native_blocks-1, 0xffffffff)
    require(mbr_start == 1 and mbr_size == expected_mbr_size,
            'protective MBR extent differs from the explicit format profile')
    p = parse_header(primary[BLOCK_BYTES:2*BLOCK_BYTES], 1, total_native_blocks-1,
                     2, total_native_blocks, entry_count=entry_count)
    b = parse_header(backup[-BLOCK_BYTES:], total_native_blocks-1, 1,
                     total_native_blocks-5, total_native_blocks, entry_count=entry_count)
    p_table, b_table = primary[2*BLOCK_BYTES:], backup[:TABLE_BYTES]
    require(zlib.crc32(p_table[:declared_table_bytes]) == p['table_crc'], 'primary entry-array CRC mismatch')
    require(zlib.crc32(b_table[:declared_table_bytes]) == b['table_crc'], 'backup entry-array CRC mismatch')
    mirrored = ('disk_guid', 'first_usable', 'last_usable', 'entry_count',
                'entry_bytes', 'table_crc')
    require(all(p[key] == b[key] for key in mirrored) and p_table == b_table,
            'primary and backup mirrors disagree')
    require(p_table[34*ENTRY_BYTES:35*ENTRY_BYTES] == bytes(ENTRY_BYTES),
            'reserved entry 35 bytes are not entirely zero')
    if observed:
        require(p_table[declared_table_bytes:] == bytes(TABLE_BYTES-declared_table_bytes),
                'reserved bytes beyond the declared table are not zero')

    partitions, names, guids = [], set(), set()
    for index in range(entry_count):
        raw = p_table[index*ENTRY_BYTES:(index+1)*ENTRY_BYTES]
        type_guid, unique_guid, first, last, attributes, encoded_name = ENTRY.unpack(raw)
        if type_guid == bytes(16):
            continue
        require(unique_guid != bytes(16) and unique_guid not in guids,
                'zero or duplicate partition GUID')
        guids.add(unique_guid)
        require(p['first_usable'] <= first <= last <= p['last_usable'],
                'partition is outside the usable native range')
        try:
            name = encoded_name.decode('utf-16-le').rstrip('\0')
        except UnicodeDecodeError as error:
            raise GPTError('GPT: invalid UTF-16 partition label') from error
        require(re.fullmatch(r'[A-Za-z0-9_.-]{1,36}', name) and name not in names,
                'invalid or duplicate Shiba partition label')
        names.add(name)
        partitions.append({
            'number': index+1,
            'partname': name,
            'type_guid': str(uuid.UUID(bytes_le=type_guid)),
            'unique_guid': str(uuid.UUID(bytes_le=unique_guid)),
            'first_lba': first,
            'last_lba': last,
            'attributes': attributes,
        })
    require(not observed or len(partitions) == 34,
            'captured format requires all 34 original entries')
    previous_end = p['first_usable'] - 1
    for partition in sorted(partitions, key=lambda item: item['first_lba']):
        require(partition['first_lba'] > previous_end, 'partition extents overlap')
        previous_end = partition['last_lba']
    return {
        'logical_block_bytes': BLOCK_BYTES,
        'native_blocks': total_native_blocks,
        'disk_guid': str(uuid.UUID(bytes_le=p['disk_guid'])),
        'first_usable_lba': p['first_usable'],
        'last_usable_lba': p['last_usable'],
        'used_entries': len(partitions),
        'format_profile': profile,
        'declared_entry_count': entry_count,
        'declared_table_bytes': declared_table_bytes,
        'reserved_table_bytes': TABLE_BYTES,
        'candidate_entry_35_declared': entry_count >= 35,
        'candidate_entry_35_unused': entry_count >= 35,
        'reserved_entry_35_zero': True,
        'gpt_table_expansion_required': entry_count < 35,
        'pmbr_size_lba_recorded': mbr_size,
        'pmbr_extent_policy': ('observed-shiba-saturated' if observed else 'uefi-native-logical-blocks'),
        'primary_sha256': hashlib.sha256(primary).hexdigest(),
        'backup_sha256': hashlib.sha256(backup).hexdigest(),
        'partitions': partitions,
    }
