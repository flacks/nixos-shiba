#!/usr/bin/env python3
"""Behavioral controls for the read-only Shiba layout proposal CLI."""

from pathlib import Path
import copy
import hashlib
import json
import struct
import subprocess
import sys
import tempfile
import unittest
import uuid
import zlib


ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / 'tools/shiba_storage_layout.py'
FIXTURE = ROOT / 'tests/fixtures/shiba-storage-256gb.json'


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.fixture = json.loads(FIXTURE.read_bytes())

    def invoke(self, inventory=None, assessment=None, android_gib=32,
               primary_gpt=None, backup_gpt=None, inventory_raw=None, assessment_raw=None):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            (base / 'inventory.json').write_bytes(inventory_raw if inventory_raw is not None
                else json.dumps(self.fixture['inventory'] if inventory is None else inventory).encode())
            (base / 'assessment.json').write_bytes(assessment_raw if assessment_raw is not None
                else json.dumps(self.fixture['assessment'] if assessment is None else assessment).encode())
            command = [
                sys.executable, '-B', str(TOOL),
                '--inventory', str(base / 'inventory.json'),
                '--assessment', str(base / 'assessment.json'),
                '--android-gib', str(android_gib),
            ]
            for option, payload in (('--primary-gpt', primary_gpt),
                                    ('--backup-gpt', backup_gpt)):
                if payload is not None:
                    path = base / (option[2:] + '.bin')
                    path.write_bytes(payload)
                    command.extend((option, str(path)))
            return subprocess.run(command, capture_output=True, text=True, timeout=5)

    def synthetic_gpt_copies(self):
        # Independently encode the documented UEFI format around captured geometry.
        total_blocks = 62_436_352
        disk_guid = uuid.UUID('11111111-2222-3333-4444-555555555555')
        type_guid = uuid.UUID('0fc63daf-8483-4772-8e79-3d69d8477de4')
        entries = bytearray(16_384)
        for item in self.fixture['inventory']['blocks']:
            if item['name'].startswith('sda') and item['name'] != 'sda':
                number = int(item['name'][3:])
                first = item['start512'] // 8
                last = first + item['size512'] // 8 - 1
                encoded = struct.pack('<16s16sQQQ72s', type_guid.bytes_le,
                                      uuid.UUID(int=number).bytes_le, first, last, 0,
                                      item['partname'].encode('utf-16-le'))
                entries[(number-1)*128:number*128] = encoded

        def header(current, alternate, table):
            block = bytearray(4096)
            struct.pack_into('<8sIIIIQQQQ16sQIII', block, 0, b'EFI PART',
                             0x10000, 92, 0, 0, current, alternate, 6,
                             total_blocks-6, disk_guid.bytes_le, table, 128, 128,
                             zlib.crc32(entries))
            struct.pack_into('<I', block, 16, zlib.crc32(block[:92]))
            return block

        pmbr = bytearray(4096)
        struct.pack_into('<B3sB3sII', pmbr, 446, 0, bytes(3), 0xee,
                         bytes(3), 1, total_blocks-1)
        pmbr[510:512] = b'\x55\xaa'
        primary = pmbr + header(1, total_blocks-1, 2) + entries
        backup = entries + header(total_blocks-1, 1, total_blocks-5)
        return bytes(primary), bytes(backup)

    @staticmethod
    def refresh_gpt_checksums(primary, backup):
        for image, header_offset, table_offset in ((primary, 4096, 8192),
                                                   (backup, 16384, 0)):
            struct.pack_into('<I', image, header_offset+88,
                             zlib.crc32(image[table_offset:table_offset+16384]))
            struct.pack_into('<I', image, header_offset+16, 0)
            struct.pack_into('<I', image, header_offset+16,
                             zlib.crc32(image[header_offset:header_offset+92]))

    def test_captured_32_gib_layout_preserves_every_other_partition(self):
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        proposal = json.loads(result.stdout)
        self.assertFalse(proposal['device_mutation_allowed'])
        self.assertFalse(proposal['raw_gpt_verified'])
        self.assertEqual(proposal['android_userdata']['start512'], 19_599_152)
        self.assertEqual(proposal['android_userdata']['size512'], 67_108_864)
        self.assertEqual(proposal['linux_root']['start512'], 86_708_224)
        self.assertEqual(proposal['linux_root']['size512'], 412_782_552)
        self.assertEqual(proposal['linux_root']['native_start_lba'], 10_838_528)
        self.assertEqual(proposal['linux_root']['native_blocks'], 51_597_819)
        self.assertEqual(proposal['linux_root']['bytes'], 211_344_666_624)
        self.assertEqual(proposal['alignment_gap_bytes'], 106_496)
        expected = [item for item in self.fixture['inventory']['blocks']
                    if item['partname'] != '-' and item['name'] != 'sda34']
        self.assertEqual(proposal['preserved_partitions'], expected)
        self.assertTrue(proposal['blockers'])

    def test_rejects_inconsistent_or_unqualified_maps(self):
        def partition(inventory, name):
            return next(item for item in inventory['blocks'] if item['name'] == name)

        cases = []
        for label in ('unaligned', 'overlap', 'outside', 'boolean', 'duplicate',
                      'wrong_label', 'missing_partition', 'unqualified', 'writable'):
            inventory = copy.deepcopy(self.fixture['inventory'])
            userdata = partition(inventory, 'sda34')
            if label == 'unaligned':
                userdata['start512'] += 1
            elif label == 'overlap':
                userdata['start512'] -= 8
            elif label == 'outside':
                userdata['size512'] += 4096
            elif label == 'boolean':
                userdata['size512'] = True
            elif label == 'duplicate':
                partition(inventory, 'sda1')['partname'] = 'userdata'
            elif label == 'wrong_label':
                userdata['partname'] = 'other'
            elif label == 'missing_partition':
                inventory['blocks'].remove(partition(inventory, 'sda1'))
            elif label == 'unqualified':
                inventory['accepted'] = False
            elif label == 'writable':
                userdata['ro'] = 0
            cases.append((label, inventory, self.fixture['assessment']))

        for label in ('wrong_native_units', 'missing_queue', 'unqualified_native'):
            assessment = copy.deepcopy(self.fixture['assessment'])
            if label == 'wrong_native_units':
                assessment['lun_queue_geometry']['sda']['logical_block_size'] = 512
            elif label == 'missing_queue':
                del assessment['lun_queue_geometry']['sda']
            else:
                assessment['read_only_pass'] = False
            cases.append((label, self.fixture['inventory'], assessment))

        for label, inventory, assessment in cases:
            with self.subTest(label=label):
                result = self.invoke(inventory, assessment)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertNotIn('Traceback', result.stderr)

    def test_rejects_android_allocation_outside_owner_range(self):
        result = self.invoke(android_gib=64)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, '')

    def test_checks_both_raw_gpt_copies_against_captured_native_geometry(self):
        primary, backup = self.synthetic_gpt_copies()
        result = self.invoke(primary_gpt=primary, backup_gpt=backup)
        self.assertEqual(result.returncode, 0, result.stderr)
        proposal = json.loads(result.stdout)
        self.assertTrue(proposal['raw_gpt_verified'])
        self.assertFalse(proposal['device_mutation_allowed'])
        self.assertEqual(proposal['gpt']['logical_block_bytes'], 4096)
        self.assertEqual(proposal['gpt']['used_entries'], 34)
        self.assertEqual(proposal['gpt'].get('pmbr_extent_policy'),
                         'uefi-native-logical-blocks')
        self.assertTrue(proposal['gpt']['candidate_entry_35_unused'])
        self.assertEqual(proposal['gpt']['disk_guid'],
                         '11111111-2222-3333-4444-555555555555')
        self.assertEqual(proposal['gpt']['primary_sha256'], hashlib.sha256(primary).hexdigest())
        self.assertEqual(proposal['gpt']['backup_sha256'], hashlib.sha256(backup).hexdigest())

    def test_refuses_corrupt_or_inconsistent_gpt_snapshots(self):
        for label in ('primary_header_crc', 'backup_header_crc', 'primary_table_crc',
                      'backup_table_crc', 'mirror_disagreement', 'geometry_mismatch',
                      'occupied_candidate_entry', 'truncated', 'excessive_entry_count'):
            with self.subTest(label=label):
                p, b = (bytearray(raw) for raw in self.synthetic_gpt_copies())
                if label == 'primary_header_crc':
                    p[4096+16] ^= 1
                elif label == 'backup_header_crc':
                    b[16384+16] ^= 1
                elif label == 'primary_table_crc':
                    p[8192+1000] ^= 1
                elif label == 'backup_table_crc':
                    b[1000] ^= 1
                elif label == 'mirror_disagreement':
                    b[48] ^= 1
                    self.refresh_gpt_checksums(p, b)
                elif label == 'geometry_mismatch':
                    for image, offset in ((p, 8192), (b, 0)):
                        struct.pack_into('<Q', image, offset+33*128+32, 2_449_895)
                    self.refresh_gpt_checksums(p, b)
                elif label == 'occupied_candidate_entry':
                    p[8192+34*128+16] = b[34*128+16] = 1
                    self.refresh_gpt_checksums(p, b)
                elif label == 'truncated':
                    del p[-1]
                else:
                    struct.pack_into('<I', p, 4096+80, 0xffffffff)
                    struct.pack_into('<I', b, 16384+80, 0xffffffff)
                    self.refresh_gpt_checksums(p, b)
                result = self.invoke(primary_gpt=bytes(p), backup_gpt=bytes(b))
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertIn('GPT', result.stderr)
                self.assertNotIn('Traceback', result.stderr)

    def test_captured_16_gib_candidate_keeps_the_same_protected_end(self):
        result = self.invoke(android_gib=16)
        self.assertEqual(result.returncode, 0, result.stderr)
        proposal = json.loads(result.stdout)
        self.assertEqual(proposal['linux_root']['start512'], 53_153_792)
        self.assertEqual(proposal['linux_root']['bytes'], 228_524_535_808)
        self.assertEqual(proposal['linux_root']['start512'] + proposal['linux_root']['size512'],
                         499_490_776)
        self.assertFalse(proposal['device_mutation_allowed'])

    def test_reserves_primary_and_backup_gpt_regions_on_every_lun(self):
        for disk in ('sda', 'sdb', 'sdc', 'sdd'):
            for boundary in ('primary_overlap', 'backup_overlap', 'last_usable_edge'):
                with self.subTest(disk=disk, boundary=boundary):
                    inventory = copy.deepcopy(self.fixture['inventory'])
                    parent = next(item for item in inventory['blocks'] if item['name'] == disk)
                    parts = [item for item in inventory['blocks']
                             if item['name'].startswith(disk) and item['name'] != disk]
                    first = min(parts, key=lambda item: item['start512'])
                    last = max(parts, key=lambda item: item['start512'] + item['size512'])
                    if boundary == 'primary_overlap':
                        first['start512'] = 16
                    else:
                        reserve = 0 if boundary == 'backup_overlap' else 40
                        last['size512'] = parent['size512'] - reserve - last['start512']
                    result = self.invoke(inventory=inventory)
                    self.assertEqual(result.returncode,
                                     0 if boundary == 'last_usable_edge' else 2,
                                     result.stderr)

    def test_refuses_noncanonical_protective_mbr_sizes(self):
        for size in (0, 1, 62_436_350, 62_436_352, 499_490_815, 0xffffffff):
            with self.subTest(size=size):
                primary, backup = self.synthetic_gpt_copies()
                primary = bytearray(primary)
                struct.pack_into('<I', primary, 458, size)
                result = self.invoke(primary_gpt=bytes(primary), backup_gpt=backup)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertIn('GPT', result.stderr)

    def test_invalid_input_encoding_uses_the_ordinary_refusal(self):
        for field in ('inventory_raw', 'assessment_raw'):
            with self.subTest(field=field):
                result = self.invoke(**{field: b'\xff'})
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertNotIn('Traceback', result.stderr)


if __name__ == '__main__':
    unittest.main()
