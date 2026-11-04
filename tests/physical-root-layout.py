"""Test the host encoding used to bind reviewed GPT structures to stage 1."""

from pathlib import Path
import hashlib
import importlib
import json
import runpy
import sys
import unittest

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))


class LayoutEncodingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = ROOT / 'tools/shiba_physical_root_layout.py'
        if not path.is_file():
            raise AssertionError('The reviewed-layout encoding is missing')
        cls.codec = importlib.import_module('shiba_physical_root_layout')
        captured = runpy.run_path(str(ROOT / 'tests/storage-gpt-captured.py'))['CapturedFormatTests']()
        primary, backup = captured.copies()
        fixture = json.loads((ROOT / 'tests/fixtures/shiba-storage-256gb.json').read_bytes())
        expansion = importlib.import_module('shiba_storage_expand')
        cls.primary, cls.backup, unused = expansion.propose_expansion(primary, backup,
            fixture['inventory'], fixture['assessment'], 32, 'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee')

    def test_encoding_covers_both_complete_interpreted_gpt_structures(self):
        expected = (b'shiba-physical-root-layout-v1\0' + self.primary[:512]
                    + self.primary[4096:4096 + 92] + self.primary[8192:]
                    + self.backup[:16384] + self.backup[16384:16384 + 92])
        self.assertEqual(self.codec.canonical_metadata(self.primary, self.backup), expected)
        self.assertEqual(self.codec.layout_fingerprint(self.primary, self.backup), hashlib.sha256(expected).hexdigest())

    def test_unspecified_padding_does_not_change_the_binding(self):
        expected = self.codec.layout_fingerprint(self.primary, self.backup)
        for side, start, end in [('primary', 512, 4096), ('primary', 4188, 8192),
                                 ('backup', 16476, 20480)]:
            with self.subTest(side=side, start=start):
                primary, backup = bytearray(self.primary), bytearray(self.backup)
                target = primary if side == 'primary' else backup
                target[start:end] = bytes(value ^ 255 for value in target[start:end])
                self.assertEqual(self.codec.layout_fingerprint(bytes(primary), bytes(backup)), expected)

    def test_each_interpreted_region_is_bound_including_crcs_and_attributes(self):
        expected = self.codec.layout_fingerprint(self.primary, self.backup)
        for side, offsets in [('primary', [0, 446, 510, 4096, 4112, 4184, 8192,
                                           8192 + 12 * 128 + 48, 8192 + 34 * 128 + 16, 24575]),
                              ('backup', [0, 33 * 128 + 40, 34 * 128, 16383,
                                          16384, 16400, 16472, 16475])]:
            for offset in offsets:
                with self.subTest(side=side, offset=offset):
                    primary, backup = bytearray(self.primary), bytearray(self.backup)
                    target = primary if side == 'primary' else backup
                    target[offset] ^= 1
                    self.assertNotEqual(self.codec.layout_fingerprint(bytes(primary), bytes(backup)), expected)

    def test_mutable_or_incomplete_snapshots_are_refused(self):
        for primary, backup in [(bytearray(self.primary), self.backup),
                                (self.primary, bytearray(self.backup)),
                                (self.primary[:-1], self.backup),
                                (self.primary, self.backup + b'\0')]:
            with self.subTest(primary_type=type(primary), backup_bytes=len(backup)), self.assertRaises(ValueError):
                self.codec.canonical_metadata(primary, backup)


if __name__ == '__main__':
    unittest.main()
