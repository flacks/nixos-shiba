"""Small, public synthetic GPT images for read-only parser tests.

This module accepts no disk paths, real metadata, GUID inputs or image bytes.
It returns immutable bytes and has no file, device or command-line writer.
The geometry is deliberately tiny and does not reproduce a phone layout.
"""
from dataclasses import dataclass
import struct
import uuid
import zlib

DISK_GUID = uuid.UUID('11111111-2222-4333-8444-555555555555')
LINUX_TYPE = uuid.UUID('0fc63daf-8483-4772-8e79-3d69d8477de4')
TOTAL_LBAS = 256
RESERVED_TABLE_BYTES = 16384
CASES = ('healthy', 'bad-primary-header', 'bad-primary-table', 'bad-backup-header', 'bad-backup-table',
         'both-bad-headers', 'both-bad-tables', 'bad-pmbr', 'different-tables', 'bad-geometry',
         'out-of-range-tables', 'oversized-tables')


@dataclass(frozen=True)
class Partition:
    number: int
    start_lba: int
    end_lba: int
    name: str
    unique_guid: str


@dataclass(frozen=True)
class Fixture:
    image: bytes
    block_size: int
    entry_count: int
    partitions: tuple[Partition, ...]


def _header(block_size, entries, my_lba, alternate, table_lba, first, last, table):
    header = bytearray(struct.pack(
        '<8sIIIIQQQQ16sQIII', b'EFI PART', 0x10000, 92, 0, 0,
        my_lba, alternate, first, last, DISK_GUID.bytes_le,
        table_lba, entries, 128, zlib.crc32(table)))
    struct.pack_into('<I', header, 16, zlib.crc32(header))
    return bytes(header) + bytes(block_size - len(header))


def make_fixture(*, block_size=4096, entry_count=128, damage='healthy'):
    if type(block_size) is not int or block_size not in (512, 4096):
        raise ValueError('Synthetic logical block size must be 512 or 4096')
    if type(entry_count) is not int or entry_count not in (34, 128):
        raise ValueError('Synthetic table must declare 34 or 128 entries')
    if type(damage) is not str or damage not in CASES:
        raise ValueError('Unknown synthetic GPT case')
    reserved = RESERVED_TABLE_BYTES // block_size
    first = 2 + reserved
    last = TOTAL_LBAS - reserved - 2
    partitions = []
    table = bytearray(entry_count * 128)
    for number in range(1, min(entry_count, 35) + 1):
        start = first + (number - 1) * 2
        end = start + 1
        name = f'synthetic-{number:02d}'
        if number == 34:
            start, end, name = first + 66, first + 97, 'synthetic-userdata'
        elif number == 35:
            start, end, name = first + 98, last - 8, 'synthetic-root'
        unique = uuid.UUID(f'22222222-3333-4444-8555-{number:012x}')
        partitions.append(Partition(number, start, end, name, str(unique)))
        struct.pack_into('<16s16sQQQ72s', table, (number - 1) * 128,
                         LINUX_TYPE.bytes_le, unique.bytes_le, start, end, 0,
                         name.encode('utf-16-le').ljust(72, b'\0'))
    image = bytearray(TOTAL_LBAS * block_size)
    struct.pack_into('<B3sB3sII', image, 446, 0, bytes(3), 0xee, bytes(3),
                     1, len(image) // 512 - 1)
    image[510:512] = b'\x55\xaa'
    alternate = TOTAL_LBAS - 1
    backup_table = alternate - reserved
    backup_data = bytearray(table)
    if damage == 'different-tables':
        last_partition = partitions[-1]
        struct.pack_into('<Q', backup_data, (last_partition.number - 1) * 128 + 32,
                         last_partition.start_lba + 1)
    image[2 * block_size:2 * block_size + len(table)] = table
    image[backup_table * block_size:backup_table * block_size + len(backup_data)] = backup_data
    header_first, header_last = (last + 1, first) if damage == 'bad-geometry' else (first, last)
    primary_location, backup_location = (TOTAL_LBAS, TOTAL_LBAS) if damage == 'out-of-range-tables' else (2, backup_table)
    declared_entries = 0xffffffff if damage == 'oversized-tables' else entry_count
    image[block_size:2 * block_size] = _header(
        block_size, declared_entries, 1, alternate, primary_location, header_first, header_last, table)
    image[alternate * block_size:] = _header(
        block_size, declared_entries, alternate, 1, backup_location, header_first, header_last, backup_data)
    if damage in ('bad-primary-header', 'both-bad-headers'):
        image[block_size + 16] ^= 1
    if damage in ('bad-backup-header', 'both-bad-headers'):
        image[alternate * block_size + 16] ^= 1
    if damage in ('bad-primary-table', 'both-bad-tables'):
        image[2 * block_size] ^= 1
    if damage in ('bad-backup-table', 'both-bad-tables'):
        image[backup_table * block_size] ^= 1
    if damage == 'bad-pmbr':
        image[510] ^= 1
    return Fixture(bytes(image), block_size, entry_count, tuple(partitions))
