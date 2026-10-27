#!/usr/bin/env python3
"""Check exact packaged FVP state transformations without device access."""
import json
import importlib.util
import random
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = Path(sys.argv.pop(1))


def module():
    sys.path.insert(0, str(ROOT / 'tools'))
    spec = importlib.util.spec_from_file_location('state', ROOT / 'tools/acpm_fvp_state.py')
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


class State(unittest.TestCase):
    def test_cli_distinguishes_extra5_input_from_reduced_output(self):
        run = subprocess.run([sys.executable, '-B', str(ROOT / 'tools/acpm_fvp_state.py'),
                              str(BUNDLE)], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        result = json.loads(run.stdout)
        case = result['cases']['maximum']
        self.assertEqual(case['after'], [900, 100, 200, 900, 400, 500, 600, 700, 0xfeedface])
        self.assertEqual(case['return_value'], 1)
        self.assertEqual(case['extra5_second_word'], 200)
        self.assertFalse(result['activation_ready'])
        self.assertFalse(result['hardware_executed'])
        self.assertEqual([case['bank'] for case in result['peer_stores']], [1,2,3,4,26])

    def test_cap_return_does_not_mean_effective_value_changed(self):
        run = subprocess.run([sys.executable, '-B', str(ROOT / 'tools/acpm_fvp_state.py'),
                              str(BUNDLE)], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        result = json.loads(run.stdout)
        case = result['cases']['cap_without_net_change']
        self.assertEqual(case['before'][0], case['after'][0])
        self.assertEqual(case['word0_writes'], [900, 700])
        self.assertEqual(case['return_value'], 1)
        self.assertEqual(case['extra5_second_word'], 200)
        same = result['cases']['unchanged']
        self.assertEqual(same['return_value'], 0)
        self.assertEqual(same['word0_writes'], [])
        unsigned = result['cases']['unsigned']
        self.assertEqual(unsigned['after'][0], 0xffffffff)

    def test_peer_banks_write_distinct_slots_and_only_bank1_updates_extra5_source(self):
        m = module()
        image = m.routing.load_image(BUNDLE)
        window = image[m.routing.BASE:m.routing.BASE + 0x58000]
        for index in [0, 19]:
            for bank, slot in [(1,2), (2,3), (3,4), (4,0), (26,6)]:
                case = m.store_peer(window, index, bank, 0x12345678)
                expected = list(range(0x10, 0x19))
                expected[slot] = 0x12345678
                self.assertEqual(case['after'], expected, (index, bank))
                self.assertEqual(len(case['writes']), 1)
        for bank in [0, 5, 25, 27]:
            with self.assertRaises(ValueError):
                m.store_peer(window, 0, bank, 1)

    def test_reducer_corpus_matches_unsigned_max_and_optional_cap(self):
        m = module()
        image = m.routing.load_image(BUNDLE)
        window = image[m.routing.BASE:m.routing.BASE + 0x58000]
        rng = random.Random(52)
        for index in range(20):
            for enabled in [0, 1, 0xffffffff]:
                for _ in range(4):
                    words = [rng.getrandbits(32) for _ in range(9)]
                    raw = max(words[1:7])
                    capped = enabled != 0 and raw > words[7]
                    expected = list(words)
                    expected[0] = words[7] if capped else raw
                    run = m.reduce_state(window, index, words, enabled)
                    self.assertEqual(run['after'], expected)
                    self.assertEqual(run['return_value'], int(raw != words[0] or capped))
                    self.assertTrue(run['input_slots_unchanged'])
        for index in [-1, 20, True]:
            with self.assertRaises(ValueError):
                m.reduce_state(window, index, [0]*9, 0)

    def test_instruction_mutations_expose_unsigned_comparison_and_logging_guard(self):
        m = module()
        image = m.routing.load_image(BUNDLE)
        window = bytearray(image[m.routing.BASE:m.routing.BASE + 0x58000])
        window[0x1e2d7] = 0xdd  # BLS unsigned becomes BLE signed.
        run = m.reduce_state(bytes(window), 0, [0,0xffffffff,0,0,0,0,0,0,0], 0)
        self.assertNotEqual(run['after'][0], 0xffffffff)
        window = bytearray(image[m.routing.BASE:m.routing.BASE + 0x58000])
        window[0x1e2e6:0x1e2e8] = b'\x00\xbf'  # NOP must not be silently skipped as logging.
        with self.assertRaises(ValueError):
            m.reduce_state(bytes(window), 0, [0,1,0,0,0,0,0,0,0], 0)


if __name__ == '__main__':
    unittest.main()
