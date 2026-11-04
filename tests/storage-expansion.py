#!/usr/bin/env python3
"""Exercise host-only proposal generation with synthetic GPT identities."""

from pathlib import Path
import hashlib
import importlib
import json
import os
import runpy
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import uuid
import zlib

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
TOOL = ROOT / 'tools/shiba_storage_expand.py'
ROOT_GUID = 'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee'


class ExpansionTests(unittest.TestCase):
    def setUp(self):
        model = runpy.run_path(str(ROOT / 'tests/storage-gpt-captured.py'))['CapturedFormatTests']()
        self.primary, self.backup = model.copies()
        self.fixture = json.loads((ROOT / 'tests/fixtures/shiba-storage-256gb.json').read_bytes())

    def propose(self, android_gib=32, root_guid=ROOT_GUID):
        module = importlib.import_module('shiba_storage_expand')
        return module.propose_expansion(self.primary, self.backup,
            self.fixture['inventory'], self.fixture['assessment'], android_gib, root_guid)

    def test_16_gib_proposal_is_deterministic_and_uses_only_reserved_metadata_blocks(self):
        first = self.propose(16)
        self.assertEqual(first, self.propose(16))
        manifest = first[2]
        self.assertEqual(manifest['linux_root']['bytes'], 228524535808)
        self.assertEqual(manifest['linux_root']['native_start_lba'], 6644224)
        self.assertEqual(manifest['changed_native_blocks'], {
            'primary': [1, 3], 'backup': [62436348, 62436351]})
        self.assertEqual(manifest['protected_partitions_preserved'], 61)
        self.assertTrue(manifest['android_boot_requires_userdata_recreation'])
        self.assertFalse(manifest['device_mutation_allowed'])
        self.assertFalse(manifest['firmware_compatibility_qualified'])

    def test_invalid_identity_or_allocation_is_refused(self):
        for value in ('bad', '00000000-0000-0000-0000-000000000000',
                      '11111111-2222-3333-4444-555555555555',
                      str(uuid.UUID(int=1)), ROOT_GUID.upper(), True):
            with self.subTest(root_guid=value), self.assertRaises(ValueError):
                self.propose(root_guid=value)
        for value in (8, 64, True):
            with self.subTest(android_gib=value), self.assertRaises(ValueError):
                self.propose(android_gib=value)

    def test_output_symlink_or_existing_directory_is_not_replaced(self):
        module = importlib.import_module('shiba_storage_expand')
        primary, backup, manifest = self.propose()
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            existing = home / 'existing'
            existing.mkdir()
            sentinel = existing / 'sentinel'
            sentinel.write_bytes(b'preserve')
            link = home / 'link'
            link.symlink_to(existing)
            for path in (existing, link, sentinel):
                with self.subTest(path=path.name), self.assertRaises(FileExistsError):
                    module.write_artifacts(path, primary, backup, manifest)
                self.assertEqual(sentinel.read_bytes(), b'preserve')
                self.assertEqual(set(p.name for p in existing.iterdir()), {'sentinel'})

    def test_inventory_disk_capacity_must_match_the_captured_headers(self):
        module = importlib.import_module('shiba_storage_expand')
        for delta in (-1, 1):
            with self.subTest(native_block_delta=delta):
                inventory = json.loads(json.dumps(self.fixture['inventory']))
                for item in inventory['blocks']:
                    if item['name'] in ('sda', 'sda34'):
                        item['size512'] += delta * 8
                copies = []
                for source, header, table in ((self.primary, 4096, 8192), (self.backup, 16384, 0)):
                    raw = bytearray(source)
                    old_end = struct.unpack_from('<Q', raw, table + 33 * 128 + 40)[0]
                    struct.pack_into('<Q', raw, table + 33 * 128 + 40, old_end + delta)
                    struct.pack_into('<I', raw, header + 88, zlib.crc32(raw[table:table + 34 * 128]))
                    struct.pack_into('<I', raw, header + 16, 0)
                    struct.pack_into('<I', raw, header + 16, zlib.crc32(raw[header:header + 92]))
                    copies.append(bytes(raw))
                with self.assertRaises(ValueError):
                    module.propose_expansion(*copies, inventory, self.fixture['assessment'], 32, ROOT_GUID)

    def test_cli_json_inputs_refuse_fifo_symlink_and_oversized_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            (home / 'primary').write_bytes(self.primary)
            (home / 'backup').write_bytes(self.backup)
            for name in ('inventory', 'assessment'):
                (home / name).write_text(json.dumps(self.fixture[name]))
            fifo = home / 'fifo'
            os.mkfifo(fifo)
            for field in ('inventory', 'assessment'):
                link = home / (field + '-link')
                link.symlink_to(home / field)
                huge = home / (field + '-huge')
                raw = (home / field).read_bytes()
                huge.write_bytes(raw + b' ' * (1024 * 1024 + 1 - len(raw)))
                for invalid in (fifo, link, huge):
                    with self.subTest(field=field, source=invalid.name):
                        output = home / (field + '-' + invalid.name + '-proposal')
                        command = [sys.executable, '-B', str(TOOL), '--inventory',
                            str(invalid if field == 'inventory' else home / 'inventory'),
                            '--assessment', str(invalid if field == 'assessment' else home / 'assessment'),
                            '--primary-gpt', str(home / 'primary'), '--backup-gpt', str(home / 'backup'),
                            '--root-guid', ROOT_GUID, '--output-directory', str(output)]
                        result = subprocess.run(command, capture_output=True, text=True, timeout=2)
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn('regular file', result.stderr)
                        self.assertFalse(output.exists())

    def test_special_snapshot_is_refused_before_a_data_open(self):
        module = importlib.import_module('shiba_storage_expand')
        self.assertTrue(hasattr(module, 'read_source_snapshot'), 'Metadata-first snapshot opening is missing')
        actual_open = os.open
        opened = []
        def observed_open(path, flags, *args, **kwargs):
            opened.append((str(path), flags))
            if str(path) == '/dev/null' and not flags & os.O_PATH:
                raise AssertionError('A device was opened for data before file-type refusal')
            return actual_open(path, flags, *args, **kwargs)
        with mock.patch.object(module.os, 'open', side_effect=observed_open):
            with self.assertRaises(ValueError):
                module.read_source_snapshot(Path('/dev/null'), 24576)
        self.assertEqual(len(opened), 1)
        self.assertTrue(opened[0][1] & os.O_PATH)

    def test_snapshot_link_fifo_and_wrong_size_are_refused(self):
        module = importlib.import_module('shiba_storage_expand')
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            regular = home / 'snapshot'
            regular.write_bytes(self.primary)
            link = home / 'link'
            link.symlink_to(regular)
            fifo = home / 'fifo'
            os.mkfifo(fifo)
            short = home / 'short'
            short.write_bytes(self.primary[:-1])
            for path in (link, fifo, short):
                with self.subTest(path=path.name), self.assertRaises(ValueError):
                    module.read_source_snapshot(path, 24576)
            self.assertEqual(module.read_source_snapshot(regular, 24576), self.primary)

    def test_independent_sfdisk_reads_the_synthetic_expanded_pair(self):
        program = shutil.which('sfdisk')
        if program is None:
            self.skipTest('sfdisk is unavailable; the synthetic decoder controls still run')
        primary, backup, manifest = self.propose()
        with tempfile.TemporaryDirectory(prefix='shiba-gpt-model-', dir='/dev/shm') as temporary:
            path = Path(temporary) / 'sparse-lun'
            with path.open('xb') as stream:
                stream.truncate(62436352 * 4096)
                stream.write(primary)
                stream.seek(62436347 * 4096)
                stream.write(backup)
            result = subprocess.run(['rtk', 'proxy', program, '--sector-size', '4096', '--json', str(path)],
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            table = json.loads(result.stdout)['partitiontable']
            self.assertEqual(table['sectorsize'], 4096)
            self.assertEqual(len(table['partitions']), 35)
            root = next(item for item in table['partitions'] if item.get('name') == 'nixos-root')
            self.assertEqual(root['start'], 10838528)
            self.assertEqual(root['size'] * 4096, manifest['linux_root']['bytes'])
            self.assertEqual(root['type'].lower(), 'ca7d7ccb-63ed-4c53-861c-1742536059cc')
            with path.open('rb') as stream:
                self.assertEqual(stream.read(len(primary)), primary)
                stream.seek(62436347 * 4096)
                self.assertEqual(stream.read(len(backup)), backup)

    def test_verifier_refuses_changes_outside_the_exact_proposal(self):
        module = importlib.import_module('shiba_storage_expand')
        self.assertTrue(hasattr(module, 'verify_expansion'), 'Independent proposal verification is missing')
        proposed_primary, proposed_backup, unused = module.propose_expansion(
            self.primary, self.backup, self.fixture['inventory'], self.fixture['assessment'], 32, ROOT_GUID)
        valid = module.verify_expansion(self.primary, self.backup, proposed_primary, proposed_backup,
            self.fixture['inventory'], self.fixture['assessment'], 32, ROOT_GUID)
        self.assertTrue(valid['proposed_pair_consistent'])
        self.assertFalse(valid['device_mutation_allowed'])

        def refresh(raw, header_offset, table_offset):
            count = struct.unpack_from('<I', raw, header_offset + 80)[0]
            struct.pack_into('<I', raw, header_offset + 88,
                             zlib.crc32(raw[table_offset:table_offset + count * 128]))
            struct.pack_into('<I', raw, header_offset + 16, 0)
            struct.pack_into('<I', raw, header_offset + 16,
                             zlib.crc32(raw[header_offset:header_offset + 92]))

        for change in ('pmbr', 'disk-guid', 'boot-attributes', 'userdata-start', 'userdata-end',
                       'root-guid', 'root-type', 'root-start', 'root-attributes', 'header-crc',
                       'mirror', 'reserved', 'entry-count'):
            with self.subTest(change=change):
                primary, backup = bytearray(proposed_primary), bytearray(proposed_backup)
                if change == 'pmbr':
                    primary[0] ^= 1
                elif change == 'header-crc':
                    primary[4096 + 16] ^= 1
                else:
                    for raw, header_offset, table_offset in ((primary, 4096, 8192), (backup, 16384, 0)):
                        if change == 'disk-guid':
                            raw[header_offset + 56] ^= 1
                        elif change == 'boot-attributes':
                            raw[table_offset + 12 * 128 + 48] ^= 1
                        elif change == 'userdata-start':
                            raw[table_offset + 33 * 128 + 32] ^= 1
                        elif change == 'userdata-end':
                            raw[table_offset + 33 * 128 + 40] ^= 1
                        elif change == 'root-guid':
                            raw[table_offset + 34 * 128 + 16] ^= 1
                        elif change == 'root-type':
                            raw[table_offset + 34 * 128] ^= 1
                        elif change == 'root-start':
                            raw[table_offset + 34 * 128 + 32] ^= 1
                        elif change == 'root-attributes':
                            raw[table_offset + 34 * 128 + 48] ^= 1
                        elif change == 'mirror' and raw is backup:
                            raw[table_offset + 33 * 128 + 40] ^= 1
                        elif change == 'reserved':
                            raw[table_offset + 16383] ^= 1
                        elif change == 'entry-count':
                            struct.pack_into('<I', raw, header_offset + 80, 35)
                        refresh(raw, header_offset, table_offset)
                with self.assertRaises(ValueError):
                    module.verify_expansion(self.primary, self.backup, bytes(primary), bytes(backup),
                        self.fixture['inventory'], self.fixture['assessment'], 32, ROOT_GUID)

    def test_cli_generates_a_private_proposal_without_changing_originals(self):
        self.assertTrue(TOOL.exists(), 'The host-only GPT expansion proposal tool is missing')
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            for name, data in [('primary.bin', self.primary), ('backup.bin', self.backup)]:
                (home / name).write_bytes(data)
            for name in ('inventory', 'assessment'):
                (home / (name + '.json')).write_text(json.dumps(self.fixture[name]))
            out = home / 'proposal'
            command = [sys.executable, '-B', str(TOOL), '--inventory', str(home / 'inventory.json'),
                       '--assessment', str(home / 'assessment.json'), '--primary-gpt', str(home / 'primary.bin'),
                       '--backup-gpt', str(home / 'backup.bin'), '--android-gib', '32',
                       '--root-guid', ROOT_GUID, '--output-directory', str(out)]
            result = subprocess.run(command, capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr)
            summary = json.loads(result.stdout)
            self.assertFalse(summary['device_mutation_allowed'])
            self.assertFalse(summary['firmware_compatibility_qualified'])
            self.assertNotIn(ROOT_GUID, result.stdout)
            manifest_raw = (out / 'manifest.json').read_bytes()
            manifest = json.loads(manifest_raw)
            self.assertEqual(summary['manifest_sha256'], hashlib.sha256(manifest_raw).hexdigest())
            self.assertEqual(manifest['entry_count_before'], 34)
            self.assertEqual(manifest['entry_count_after'], 128)
            self.assertEqual(manifest['linux_root']['bytes'], 211344666624)
            self.assertEqual((home / 'primary.bin').read_bytes(), self.primary)
            self.assertEqual((home / 'backup.bin').read_bytes(), self.backup)
            proposed_primary = (out / 'primary.proposed.bin').read_bytes()
            proposed_backup = (out / 'backup.proposed.bin').read_bytes()
            self.assertEqual(manifest['proposed_sha256'], {
                'primary': hashlib.sha256(proposed_primary).hexdigest(),
                'backup': hashlib.sha256(proposed_backup).hexdigest()})
            self.assertEqual(proposed_primary[:4096], self.primary[:4096])
            self.assertEqual(proposed_primary[8192:], proposed_backup[:16384])
            for raw, header_offset, table_offset in ((proposed_primary, 4096, 8192), (proposed_backup, 16384, 0)):
                self.assertEqual(struct.unpack_from('<I', raw, header_offset + 80)[0], 128)
                checked = bytearray(raw[header_offset:header_offset + 92])
                checked[16:20] = bytes(4)
                self.assertEqual(zlib.crc32(checked), struct.unpack_from('<I', raw, header_offset + 16)[0])
                self.assertEqual(zlib.crc32(raw[table_offset:table_offset + 16384]),
                                 struct.unpack_from('<I', raw, header_offset + 88)[0])
            for index in range(33):
                self.assertEqual(proposed_primary[8192 + index * 128:8192 + (index + 1) * 128],
                                 self.primary[8192 + index * 128:8192 + (index + 1) * 128])
            new = struct.unpack_from('<16s16sQQQ72s', proposed_primary, 8192 + 34 * 128)
            self.assertEqual(str(uuid.UUID(bytes_le=new[0])), 'ca7d7ccb-63ed-4c53-861c-1742536059cc')
            self.assertEqual(str(uuid.UUID(bytes_le=new[1])), ROOT_GUID)
            self.assertEqual(new[2:5], (10838528, 62436346, 0))
            self.assertEqual(new[5].decode('utf-16-le').rstrip('\0'), 'nixos-root')
            self.assertEqual(out.stat().st_mode & 0o777, 0o700)
            for name in ('primary.proposed.bin', 'backup.proposed.bin', 'manifest.json'):
                self.assertEqual((out / name).stat().st_mode & 0o777, 0o400)
            repeated = subprocess.run(command, capture_output=True, text=True, timeout=5)
            self.assertNotEqual(repeated.returncode, 0)
            self.assertEqual((out / 'primary.proposed.bin').read_bytes(), proposed_primary)


if __name__ == '__main__':
    unittest.main()
