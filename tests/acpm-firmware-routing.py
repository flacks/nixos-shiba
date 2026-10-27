#!/usr/bin/env python3
"""Execute pinned firmware routing instructions on the host; no device access."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest
import copy
import itertools
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = Path(sys.argv.pop(1))
TOOL = ROOT / 'tools/acpm_firmware_routing.py'


def module():
    spec = importlib.util.spec_from_file_location('routing', TOOL)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


class Routing(unittest.TestCase):
    def test_packaged_instructions_route_unresolved_channels(self):
        proc = subprocess.run([sys.executable, '-B', str(TOOL), str(BUNDLE)],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout)
        channels = {c['channel_id']: c for c in result['channels']}
        for channel, index, name in [(3, 4, 'dvfs'), (5, 2, 'fvp'), (6, 2, 'fvp')]:
            self.assertEqual((channels[channel]['plugin_index'],
                              channels[channel]['plugin_name']), (index, name))
            self.assertFalse(channels[channel]['live_consumer_qualified'])
        self.assertFalse(result['activation_ready'])
        self.assertFalse(result['installed_binary_match_proven'])
        self.assertEqual(result['execution']['single_channel_cases'], 16)

    def test_observed_inventory_is_required_for_association(self):
        m = module()
        original = json.loads((ROOT / 'tests/fixtures/shiba-acpm-inventory.json').read_text())
        for field, value in [('name', 'wrong'), ('id', 77), ('index', 1),
                             ('name_offset', 0), ('attached', 0), ('stay', 0)]:
            changed = copy.deepcopy(original)
            changed['plugins'][4][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                m.describe(BUNDLE, inventory=changed)

    def test_all_owner_bits_and_invalid_masks_execute_packaged_decoder(self):
        m = module()
        window = m.load_window(BUNDLE)
        for owner in list(range(256)) + [1 << n for n in range(8, 32)]:
            with self.subTest(owner=owner):
                result = m.route(window, 1, 1 << 6, owners={6: owner})
                valid = owner != 0 and owner < 256 and owner & (owner - 1) == 0
                expected = owner.bit_length() - 1 if valid else 0
                self.assertEqual((result['channel_index'], result['plugin_index']), (6, expected))

    def test_inventory_provenance_cannot_be_relabelled(self):
        m = module()
        inventory = json.loads((ROOT / 'tests/fixtures/shiba-acpm-inventory.json').read_text())
        inventory['capture_sha256'] = '0' * 64
        with self.assertRaises(ValueError):
            m.describe(BUNDLE, inventory=inventory)

    def test_empty_high_bits_and_multiple_pending_channel_priority(self):
        m = module()
        window = m.load_window(BUNDLE)
        for status in [0, 1 << 30, 1 << 31, 3 << 30]:
            result = m.route(window, 1, status)
            self.assertIsNone(result['channel_index'])
        for first, second in itertools.combinations(range(16), 2):
            result = m.route(window, 1, (1 << first) | (1 << second))
            self.assertEqual(result['channel_index'], first)
        # Return zero alone is ambiguous: framework slot0 versus no match.
        self.assertEqual(m.route(window, 1, 1 << 4)['plugin_index'], 0)
        self.assertEqual(m.route(window, 1, 1 << 4)['channel_index'], 4)

    def test_bundle_identity_covers_bytes_outside_router(self):
        m = module()
        original = BUNDLE.read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'changed.img'
            for data in [original[:-1], original + b'\0',
                         bytes([original[0] ^ 1]) + original[1:]]:
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    m.load_window(path)


if __name__ == '__main__':
    unittest.main()
