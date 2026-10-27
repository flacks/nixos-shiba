#!/usr/bin/env python3
"""Offline classifier tests; no MMIO or device protocol operations."""
from pathlib import Path
import importlib.util
import copy
import json
import subprocess
import sys
import unittest
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('descriptor_map', ROOT / 'tools/acpm_descriptor_map.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
class Mapping(unittest.TestCase):
    def setUp(self):
        self.snapshot = json.loads((ROOT / 'tests/fixtures/shiba-acpm-descriptors.json').read_text())
        self.reference = json.loads((ROOT / 'tests/fixtures/shiba-acpm-consumers.json').read_text())
    def test_zero_buffers_and_unresolved_payloads(self):
        result = m.describe(self.snapshot, self.reference)
        self.assertEqual(result['nonpoll_ids'], [3, 5, 6, 11, 12, 13, 15])
        self.assertEqual(result['reference_notification_ids'], [11, 12, 13, 15])
        self.assertEqual(result['unresolved_nonpoll_ids'], [3, 5, 6])
        self.assertEqual(result['channels'][11]['payload_kind'], 'notification-only-reference')
        self.assertFalse(result['activation_ready'])
        self.assertFalse(result['live_ownership_established'])
    def test_inconsistent_descriptor_id_is_rejected(self):
        self.snapshot['descriptor_words'][11][0] = 3
        with self.assertRaises(ValueError): m.describe(self.snapshot, self.reference)
    def test_malformed_descriptor_encoding_is_rejected(self):
        bad_rows = [[], [[0] * 18] * 17]
        for index, value in ((0, False), (1, 3), (3, 3), (14, -1), (14, 1 << 32), (17, 2)):
            rows = copy.deepcopy(self.snapshot['descriptor_words'])
            rows[0][index] = value
            bad_rows.append(rows)
        rows = copy.deepcopy(self.snapshot['descriptor_words'])
        rows[0].pop()
        bad_rows.append(rows)
        for rows in bad_rows:
            with self.subTest(rows=rows[:1]):
                bad = dict(self.snapshot, descriptor_words=rows)
                with self.assertRaises(ValueError): m.describe(bad, self.reference)
    def test_callback_requires_matching_reference_client_path_and_id(self):
        self.reference['callback_associations'][0]['path'] = '/not-the-slc-node'
        with self.assertRaises(ValueError): m.describe(self.snapshot, self.reference)
    def test_cli_emits_reference_only_map(self):
        result = subprocess.run([sys.executable, '-B', str(ROOT / 'tools/acpm_descriptor_map.py'),
                                 str(ROOT / 'tests/fixtures/shiba-acpm-descriptors.json'),
                                 str(ROOT / 'tests/fixtures/shiba-acpm-consumers.json')],
                                text=True, capture_output=True, check=True)
        self.assertTrue(result.stdout.strip(), 'CLI must emit a JSON map')
        result = json.loads(result.stdout)
        self.assertEqual(result['reference_notification_ids'], [11, 12, 13, 15])
        self.assertFalse(result['activation_ready'])
    def test_truthy_payload_annotation_cannot_qualify_notification(self):
        self.reference['callback_associations'][0]['payload_ignored'] = 'false'
        with self.assertRaises(ValueError): m.describe(self.snapshot, self.reference)
    def test_changed_geometry_or_lifecycle_stays_unqualified(self):
        # Negative controls for the classifier, not live firmware validation.
        for index, value in ((3, 1), (13, 2), (14, 16), (17, 1),
                             (1, (1 << 30) | (1 << 11)),
                             (1, (1 << 31) | (1 << 11))):
            with self.subTest(index=index, value=value):
                snapshot = copy.deepcopy(self.snapshot)
                snapshot['descriptor_words'][11][index] = value
                result = m.describe(snapshot, self.reference)
                self.assertNotIn(11, result['reference_notification_ids'])
                self.assertFalse(result['channels'][11]['mmio_access_allowed'])
                self.assertFalse(result['activation_ready'])
        self.reference['callback_associations'][0]['payload_ignored'] = False
        self.assertNotIn(11, m.describe(self.snapshot, self.reference)['reference_notification_ids'])
    def test_subword_buffers_are_not_reinterpreted_as_words(self):
        result = m.describe(self.snapshot, self.reference)
        for index in (7, 8):
            self.assertEqual(result['channels'][index]['raw_mlen'], 2)
            self.assertEqual(result['channels'][index]['payload_kind'], 'subword-buffer-unresolved')
        for channel in result['channels']:
            self.assertFalse(channel['mmio_access_allowed'])
        for index in (3, 11, 12, 13, 15):
            self.assertEqual(result['channels'][index]['raw_rx_base'], 1)
if __name__ == '__main__': unittest.main()
