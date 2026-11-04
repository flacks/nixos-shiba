#!/usr/bin/env python3
"""Prepare original GPT writes using synthetic, non-private identities."""

from pathlib import Path
import hashlib
import importlib
import json
import os
import runpy
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zlib

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
TOOL = ROOT / 'tools/shiba_storage_transaction.py'


class TransactionTests(unittest.TestCase):
    def setUp(self):
        model = runpy.run_path(str(ROOT / 'tests/storage-gpt-captured.py'))['CapturedFormatTests']()
        self.primary, self.backup = model.copies()
        self.fixture = json.loads((ROOT / 'tests/fixtures/shiba-storage-256gb.json').read_bytes())
        expand = importlib.import_module('shiba_storage_expand')
        self.proposed_primary, self.proposed_backup, self.proposal = expand.propose_expansion(
            self.primary, self.backup, self.fixture['inventory'], self.fixture['assessment'],
            32, 'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee')

    def prepare(self):
        self.assertTrue(TOOL.exists(), 'The host original-GPT transaction preparer is missing')
        module = importlib.import_module('shiba_storage_transaction')
        return module.prepare_original_rewrite(
            self.primary, self.backup, self.proposed_primary, self.proposed_backup,
            self.proposal, self.fixture['inventory'], self.fixture['assessment'])

    def test_prepares_exact_original_blocks_in_copy_preserving_order(self):
        blocks, plan = self.prepare()
        expected = [
            ('backup', 'table', 62436348, self.backup[4096:8192]),
            ('backup', 'header', 62436351, self.backup[16384:20480]),
            ('primary', 'table', 3, self.primary[12288:16384]),
            ('primary', 'header', 1, self.primary[4096:8192]),
        ]
        self.assertEqual(len(plan['operations']), 4)
        self.assertEqual(len(blocks), 4)
        for operation, (copy, role, lba, payload) in zip(plan['operations'], expected):
            self.assertEqual((operation['copy'], operation['role'], operation['native_lba']),
                             (copy, role, lba))
            self.assertEqual(operation['native_blocks'], 1)
            self.assertEqual(operation['bytes'], 4096)
            self.assertEqual(blocks[operation['payload_file']], payload)
            self.assertEqual(operation['payload_sha256'], hashlib.sha256(payload).hexdigest())
        self.assertFalse(plan['device_mutation_allowed'])
        self.assertFalse(plan['layout_change'])
        self.assertFalse(plan['hardware_qualified'])

    def test_each_write_requires_checked_flush_readback_and_other_copy_validation(self):
        unused, plan = self.prepare()
        self.assertTrue(plan.get('fresh_original_pair_required'))
        self.assertTrue(plan.get('all_lun0_partitions_unmounted_required'))
        self.assertTrue(plan.get('separate_kernel_metadata_profile_required'))
        self.assertTrue(plan.get('final_original_pair_readback_required'))
        self.assertEqual(plan.get('on_uncertain_completion'), 'stop_and_require_recovery')
        self.assertEqual(plan.get('maximum_payload_bytes'), 16384)
        self.assertEqual(plan.get('maximum_userspace_write_calls'), 4)
        self.assertEqual(plan.get('maximum_userspace_whole_lun_flush_calls'), 4)
        self.assertFalse(plan.get('kernel_dispatch_budget_qualified', True))
        for operation in plan['operations']:
            self.assertEqual(operation.get('after_write'), [
                'checked_lun0_flush', 'direct_payload_readback', 'untouched_original_copy_readback'])

    @staticmethod
    def valid_copy(raw, copy):
        header_offset, table_offset = (4096, 8192) if copy == 'primary' else (16384, 0)
        header = bytearray(raw[header_offset:header_offset + 92])
        if len(header) != 92 or header[:8] != b'EFI PART':
            return False
        recorded = struct.unpack_from('<I', header, 16)[0]
        struct.pack_into('<I', header, 16, 0)
        if zlib.crc32(header) != recorded:
            return False
        count, stride, crc = struct.unpack_from('<III', header, 80)
        if count not in (34, 128) or stride != 128:
            return False
        return zlib.crc32(raw[table_offset:table_offset + count * stride]) == crc

    def test_completed_original_writes_and_single_corrupted_inflight_block_keep_original_copy(self):
        blocks, plan = self.prepare()
        originals = {'primary': self.primary, 'backup': self.backup}
        current = {name: bytearray(raw) for name, raw in originals.items()}
        starts = {'primary': 0, 'backup': 62436347}
        for operation in plan['operations']:
            copy = operation['copy']
            other = 'primary' if copy == 'backup' else 'backup'
            offset = (operation['native_lba'] - starts[copy]) * 4096
            corrupted = bytearray(current[copy])
            corrupted[offset:offset + 4096] = b'\xff' * 4096
            self.assertFalse(self.valid_copy(corrupted, copy))
            self.assertTrue(self.valid_copy(current[other], other))
            self.assertEqual(bytes(current[other]), originals[other])
            current[copy][offset:offset + 4096] = blocks[operation['payload_file']]
            for name in current:
                self.assertTrue(self.valid_copy(current[name], name))
                self.assertEqual(bytes(current[name]), originals[name])

    def test_expansion_can_expose_smaller_userdata_before_primary_commit(self):
        primary, backup = bytearray(self.primary), bytearray(self.backup)
        backup[4096:8192] = self.proposed_backup[4096:8192]
        self.assertFalse(self.valid_copy(backup, 'backup'))
        self.assertTrue(self.valid_copy(primary, 'primary'))
        backup[16384:20480] = self.proposed_backup[16384:20480]
        self.assertTrue(self.valid_copy(backup, 'backup'))
        primary[12288:16384] = self.proposed_primary[12288:16384]
        self.assertFalse(self.valid_copy(primary, 'primary'))
        self.assertTrue(self.valid_copy(backup, 'backup'))
        first, last = struct.unpack_from('<QQ', backup, 33 * 128 + 32)
        self.assertEqual((last - first + 1) * 4096, 32 * 1024 ** 3)

    def test_cli_creates_private_readonly_payloads_without_printing_identities(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            output = home / 'packet'
            result = subprocess.run(self.command(home, output), capture_output=True,
                                    text=True, timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(output.is_dir(), 'The CLI did not create the original rewrite packet')
            blocks, plan = self.prepare()
            self.assertEqual(json.loads((output / 'manifest.json').read_bytes()), plan)
            self.assertEqual(os.stat(output).st_mode & 0o777, 0o700)
            self.assertEqual(set(p.name for p in output.iterdir()), set(blocks) | {'manifest.json'})
            for name, raw in blocks.items():
                self.assertEqual((output / name).read_bytes(), raw)
            for path in output.iterdir():
                self.assertEqual(path.stat().st_mode & 0o777, 0o400)
            self.assertNotIn(self.proposal['linux_root']['unique_guid'], result.stdout + result.stderr)
            self.assertEqual(json.loads(result.stdout)['manifest_sha256'],
                             hashlib.sha256((output / 'manifest.json').read_bytes()).hexdigest())

    def test_refuses_changed_sources_proposals_and_manifest_fields(self):
        module = importlib.import_module('shiba_storage_transaction')
        arguments = [self.primary, self.backup, self.proposed_primary, self.proposed_backup,
                     self.proposal, self.fixture['inventory'], self.fixture['assessment']]
        for index in range(4):
            changed = arguments.copy()
            raw = bytearray(changed[index])
            raw[4096] ^= 1
            changed[index] = bytes(raw)
            with self.subTest(snapshot=index), self.assertRaises(ValueError):
                module.prepare_original_rewrite(*changed)
        for field, value in (('device_mutation_allowed', True), ('root_installed', True),
                             ('protected_partitions_preserved', True), ('android_gib', 16),
                             ('android_gib', True), ('unknown_field', 'ignored'),
                             ('proposed_pair_consistent', 1), ('linux_root', None)):
            changed = arguments.copy()
            changed[4] = dict(self.proposal, **{field: value})
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                module.prepare_original_rewrite(*changed)
        changed = arguments.copy()
        changed[4] = None
        with self.assertRaises(ValueError):
            module.prepare_original_rewrite(*changed)

    def test_complete_native_header_padding_is_preserved(self):
        primary, backup = bytearray(self.primary), bytearray(self.backup)
        primary[4096 + 92:8192] = b'\x51' * (4096 - 92)
        backup[16384 + 92:20480] = b'\xa7' * (4096 - 92)
        self.primary, self.backup = bytes(primary), bytes(backup)
        expand = importlib.import_module('shiba_storage_expand')
        self.proposed_primary, self.proposed_backup, self.proposal = expand.propose_expansion(
            self.primary, self.backup, self.fixture['inventory'], self.fixture['assessment'],
            32, self.proposal['linux_root']['unique_guid'])
        blocks, plan = self.prepare()
        for operation in plan['operations']:
            if operation['role'] == 'header':
                expected = b'\x51' if operation['copy'] == 'primary' else b'\xa7'
                self.assertEqual(blocks[operation['payload_file']][92:], expected * (4096 - 92))

    def test_cli_refuses_special_link_truncated_and_oversized_sources_before_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            command = self.command(home, home / 'unused')
            fifo = home / 'fifo'
            os.mkfifo(fifo)
            for name in ('inventory', 'assessment', 'primary-gpt', 'backup-gpt',
                         'proposed-primary-gpt', 'proposed-backup-gpt', 'proposal-manifest'):
                source = home / name
                link = home / (name + '-link')
                link.symlink_to(source)
                short = home / (name + '-short')
                short.write_bytes(b'')
                huge = home / (name + '-huge')
                huge.write_bytes(b' ' * (1024 * 1024 + 1))
                for invalid in (fifo, link, short, huge, Path('/dev/null')):
                    output = home / (name + '-' + invalid.name + '-output')
                    current = command.copy()
                    current[current.index('--' + name) + 1] = str(invalid)
                    current[-1] = str(output)
                    with self.subTest(field=name, source=invalid.name):
                        result = subprocess.run(current, capture_output=True, text=True, timeout=3)
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn('regular file', result.stderr)
                        self.assertFalse(output.exists())

    def test_existing_output_and_symlinks_are_not_replaced(self):
        module = importlib.import_module('shiba_storage_transaction')
        blocks, plan = self.prepare()
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            existing = home / 'existing'
            existing.mkdir()
            sentinel = existing / 'sentinel'
            sentinel.write_bytes(b'preserve')
            link = home / 'link'
            link.symlink_to(existing)
            for path in (existing, link, sentinel):
                with self.subTest(output=path.name), self.assertRaises(FileExistsError):
                    module.write_artifacts(path, blocks, plan)
                self.assertEqual(sentinel.read_bytes(), b'preserve')
                self.assertEqual(set(p.name for p in existing.iterdir()), {'sentinel'})

    def test_failed_payload_write_does_not_publish_a_manifest(self):
        module = importlib.import_module('shiba_storage_transaction')
        blocks, plan = self.prepare()
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / 'packet'
            with mock.patch.object(module.os, 'write', return_value=0):
                with self.assertRaises(ValueError):
                    module.write_artifacts(output, blocks, plan)
            self.assertFalse((output / 'manifest.json').exists())

    def test_library_refuses_escaped_names_and_unbound_payloads_before_creating_output(self):
        module = importlib.import_module('shiba_storage_transaction')
        blocks, plan = self.prepare()
        first = next(iter(blocks))
        variants = []
        escaped = dict(blocks)
        escaped['../escaped.bin'] = escaped.pop(first)
        variants.append(('escaped', escaped, plan))
        corrupted = dict(blocks)
        corrupted[first] = b'\xff' * 4096
        variants.append(('unbound', corrupted, plan))
        short = dict(blocks)
        short[first] = blocks[first][:-1]
        variants.append(('short', short, plan))
        mutable = dict(blocks)
        mutable[first] = bytearray(blocks[first])
        variants.append(('mutable', mutable, plan))
        for field, value in (('native_lba', 6), ('native_blocks', True),
                             ('payload_file', '../escape.bin'), ('sequence', 2),
                             ('payload_sha256', '0' * 64), ('after_write', [])):
            changed = json.loads(json.dumps(plan))
            changed['operations'][0][field] = value
            variants.append((field, blocks, changed))
        changed = json.loads(json.dumps(plan))
        changed['operations'].reverse()
        variants.append(('order', blocks, changed))
        for field, value in (('layout_change', True), ('maximum_userspace_write_calls', 5),
                             ('final_original_pair_readback_required', False),
                             ('original_sha256', None), ('proposed_sha256', {'primary': 'bad'}),
                             ('proposal_manifest_canonical_sha256', 'bad'), ('extra', True)):
            changed = dict(plan, **{field: value})
            variants.append((field, blocks, changed))
        for label, values, manifest in variants:
            with self.subTest(change=label), tempfile.TemporaryDirectory() as temporary:
                output = Path(temporary) / 'packet'
                with self.assertRaises(ValueError):
                    module.write_artifacts(output, values, manifest)
                self.assertFalse(output.exists())
                self.assertEqual(list(Path(temporary).iterdir()), [])

    def command(self, home, output):
        inputs = {
            'inventory': json.dumps(self.fixture['inventory']).encode(),
            'assessment': json.dumps(self.fixture['assessment']).encode(),
            'primary-gpt': self.primary, 'backup-gpt': self.backup,
            'proposed-primary-gpt': self.proposed_primary,
            'proposed-backup-gpt': self.proposed_backup,
            'proposal-manifest': json.dumps(self.proposal).encode(),
        }
        command = [sys.executable, '-B', str(TOOL)]
        for name, raw in inputs.items():
            path = home / name
            path.write_bytes(raw)
            command.extend(['--' + name, str(path)])
        return command + ['--output-directory', str(output)]


if __name__ == '__main__':
    unittest.main()
