#!/usr/bin/env python3
"""Synthetic copies reproduce the observed format without private GPT data."""

from pathlib import Path
import json
import runpy
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from shiba_storage_gpt import GPTError, parse_copies


class CapturedFormatTests(unittest.TestCase):
    @staticmethod
    def refresh(raw, header_offset, table_offset):
        count = struct.unpack_from('<I', raw, header_offset + 80)[0]
        struct.pack_into('<I', raw, header_offset + 88,
                         zlib.crc32(raw[table_offset:table_offset + count * 128]))
        struct.pack_into('<I', raw, header_offset + 16, 0)
        struct.pack_into('<I', raw, header_offset + 16,
                         zlib.crc32(raw[header_offset:header_offset + 92]))

    def copies(self):
        model = runpy.run_path(str(ROOT / 'tests/storage-layout.py'))['LayoutTests']()
        model.setUp()
        primary, backup = map(bytearray, model.synthetic_gpt_copies())
        struct.pack_into('<I', primary, 458, 0xffffffff)
        for raw, header_offset, table_offset in ((primary, 4096, 8192), (backup, 16384, 0)):
            struct.pack_into('<I', raw, header_offset + 80, 34)
            struct.pack_into('<I', raw, header_offset + 88,
                             zlib.crc32(raw[table_offset:table_offset + 34 * 128]))
            struct.pack_into('<I', raw, header_offset + 16, 0)
            struct.pack_into('<I', raw, header_offset + 16,
                             zlib.crc32(raw[header_offset:header_offset + 92]))
        return bytes(primary), bytes(backup)

    def test_explicit_observed_profile_preserves_the_actual_declared_capacity(self):
        primary, backup = self.copies()
        with self.assertRaises(GPTError):
            parse_copies(primary, backup, 62436352)
        try:
            result = parse_copies(primary, backup, 62436352, profile='shiba-captured-34')
        except TypeError:
            self.fail('The explicit captured GPT format profile is missing')
        self.assertEqual(result['used_entries'], 34)
        self.assertEqual(result['declared_entry_count'], 34)
        self.assertFalse(result['candidate_entry_35_declared'])
        self.assertFalse(result['candidate_entry_35_unused'])
        self.assertTrue(result['reserved_entry_35_zero'])
        self.assertTrue(result['gpt_table_expansion_required'])
        self.assertEqual(result['pmbr_size_lba_recorded'], 0xffffffff)
        self.assertEqual(result['format_profile'], 'shiba-captured-34')

    def test_observed_profile_refuses_a_missing_original_entry(self):
        primary, backup = map(bytearray, self.copies())
        for raw, header_offset, table_offset in ((primary, 4096, 8192), (backup, 16384, 0)):
            raw[table_offset + 33 * 128:table_offset + 34 * 128] = bytes(128)
            self.refresh(raw, header_offset, table_offset)
        with self.assertRaises(GPTError):
            parse_copies(bytes(primary), bytes(backup), 62436352, profile='shiba-captured-34')

    def test_observed_profile_refuses_unobserved_or_corrupt_copies(self):
        for change in ('native-pmbr', 'zero-pmbr', 'different-size', 'unknown-profile',
                       'boolean-profile', 'entry-count', 'table-crc', 'padding', 'mirror'):
            with self.subTest(change=change):
                primary, backup = map(bytearray, self.copies())
                blocks, profile = 62436352, 'shiba-captured-34'
                if change == 'native-pmbr':
                    struct.pack_into('<I', primary, 458, 62436351)
                elif change == 'zero-pmbr':
                    struct.pack_into('<I', primary, 458, 0)
                elif change == 'different-size':
                    blocks += 1
                elif change == 'unknown-profile':
                    profile = 'other-format'
                elif change == 'boolean-profile':
                    profile = True
                elif change == 'entry-count':
                    for raw, header_offset, table_offset in ((primary, 4096, 8192), (backup, 16384, 0)):
                        struct.pack_into('<I', raw, header_offset + 80, 35)
                        self.refresh(raw, header_offset, table_offset)
                elif change == 'table-crc':
                    primary[8192] ^= 1
                elif change == 'padding':
                    primary[8192 + 16383] = backup[16383] = 1
                elif change == 'mirror':
                    primary[8192 + 12 * 128 + 48] ^= 1
                    self.refresh(primary, 4096, 8192)
                with self.assertRaises(GPTError):
                    parse_copies(bytes(primary), bytes(backup), blocks, profile=profile)

    def test_cli_qualifies_copies_without_treating_reserved_padding_as_a_free_entry(self):
        primary, backup = self.copies()
        fixture = json.loads((ROOT / 'tests/fixtures/shiba-storage-256gb.json').read_bytes())
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            for name, value in [('inventory', fixture['inventory']), ('assessment', fixture['assessment'])]:
                (home / (name + '.json')).write_text(json.dumps(value))
            (home / 'primary.bin').write_bytes(primary)
            (home / 'backup.bin').write_bytes(backup)
            command = [sys.executable, '-B', str(ROOT / 'tools/shiba_storage_layout.py'),
                       '--inventory', str(home / 'inventory.json'),
                       '--assessment', str(home / 'assessment.json'), '--android-gib', '32',
                       '--gpt-profile', 'shiba-captured-34']
            missing = subprocess.run(command, capture_output=True, text=True, timeout=5)
            self.assertNotEqual(missing.returncode, 0)
            result = subprocess.run(command + ['--primary-gpt', str(home / 'primary.bin'),
                                              '--backup-gpt', str(home / 'backup.bin')],
                                    capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr)
            value = json.loads(result.stdout)
            self.assertTrue(value['raw_gpt_verified'])
            self.assertFalse(value['device_mutation_allowed'])
            self.assertTrue(value['gpt_table_expansion_required'])
            self.assertFalse(value['gpt']['candidate_entry_35_declared'])
            self.assertTrue(any('expansion' in item for item in value['blockers']))


if __name__ == '__main__':
    unittest.main()
