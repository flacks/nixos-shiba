#!/usr/bin/env python3
"""Verify pinned bootloader handshake fragments in synthetic MMIO storage."""
import json
import importlib.util
import struct
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = Path(sys.argv.pop(1))


def module():
    sys.path.insert(0, str(ROOT / 'tools'))
    spec = importlib.util.spec_from_file_location('peer', ROOT / 'tools/acpm_bootloader_peer.py')
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


class Peer(unittest.TestCase):
    def test_el3_sequence_has_initial_broad_clear_then_request_ack_and_magic_clear(self):
        run = subprocess.run([sys.executable, '-B', str(ROOT / 'tools/acpm_bootloader_peer.py'),
                              str(BUNDLE)], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        result = json.loads(run.stdout)
        case = result['cases']['completed']
        self.assertTrue(case['reached_end'])
        self.assertEqual(case['writes'], [
            [0x15040040, 0], [0x100d0100, 0x80000001],
            [0x15110024, 0xffff], [0x1511008c, 0xabcd1234],
            [0x15110040, 8], [0x15110024, 8]])
        self.assertEqual(case['reads'][-1], [0x1511008c, 0])
        self.assertFalse(result['hardware_executed'])
        self.assertFalse(result['activation_ready'])

    def test_status_requires_exact_bit3_and_magic_clear_is_a_second_wait(self):
        run = subprocess.run([sys.executable, '-B', str(ROOT / 'tools/acpm_bootloader_peer.py'),
                              str(BUNDLE)], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        cases = json.loads(run.stdout)['cases']
        extra = cases['status_with_other_bit']
        self.assertFalse(extra['reached_end'])
        self.assertNotIn([0x15110024,8], extra['writes'])
        self.assertNotIn(0x1511008c, [address for address,value in extra['reads']])
        stuck = cases['magic_not_cleared']
        self.assertFalse(stuck['reached_end'])
        self.assertIn([0x15110024,8], stuck['writes'])
        self.assertFalse(stuck['firmware_timeout_inferred'])
        self.assertTrue(cases['other_bit_then_exact']['reached_end'])

    def test_bl2_waits_for_reverse_ready_magic_with_a_finite_iteration_counter(self):
        run = subprocess.run([sys.executable, '-B', str(ROOT / 'tools/acpm_bootloader_peer.py'),
                              str(BUNDLE)], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        cases = json.loads(run.stdout)['bl2_ready_cases']
        ready = cases['observed']
        self.assertTrue(ready['reached_end'])
        self.assertEqual(ready['writes'], [])
        self.assertEqual(ready['reads'], [[0x1511008c,0], [0x1511008c,0x1234abcd]])
        self.assertEqual(ready['w8'], 10000000 - 1)
        self.assertFalse(cases['not_observed']['reached_end'])
        self.assertGreater(cases['not_observed']['w8'], 0)

    def test_pmu_rmw_preserves_other_bits_for_varied_initial_values(self):
        m = module()
        image = m.routing.load_image(BUNDLE)
        blob = image[m.BL31[0]:m.BL31[0]+m.BL31[1]]
        for seed in [0,1,2,0xffffffff] + [1 << n for n in range(32)]:
            case = m.handshake(blob, [8], [0], seed)
            self.assertTrue(case['reached_end'])
            self.assertEqual(case['writes'][1], [0x100d0100,seed | 1])
        for bad in [[], [True], [-1], [1 << 32]]:
            with self.assertRaises(ValueError):
                m.handshake(blob, bad, [0])

    def test_unexpected_register_destination_and_out_of_fragment_branch_abort(self):
        m = module()
        image = m.routing.load_image(BUNDLE)
        blob = bytearray(image[m.BL31[0]:m.BL31[0]+m.BL31[1]])
        instruction = struct.unpack_from('<I',blob,0xad0c)[0]
        struct.pack_into('<I',blob,0xad0c,(instruction & ~(0xfff << 10)) | (6 << 10))
        with self.assertRaises(ValueError):
            m.handshake(bytes(blob), [8], [0])
        blob = bytearray(image[m.BL31[0]:m.BL31[0]+m.BL31[1]])
        struct.pack_into('<I',blob,0xacc8,0x14000000 | ((0xadc0-0xacc8)//4))
        with self.assertRaises(ValueError):
            m.handshake(bytes(blob), [8], [0])


if __name__ == '__main__':
    unittest.main()
