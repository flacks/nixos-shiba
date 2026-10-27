#!/usr/bin/env python3
"""Host replay of pinned producer fragments; no phone or real MMIO access."""
import json
from pathlib import Path
import subprocess
import sys
import unittest
import importlib.util
import struct

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = Path(sys.argv.pop(1))


def module():
    sys.path.insert(0, str(ROOT / 'tools'))
    spec = importlib.util.spec_from_file_location('producers', ROOT / 'tools/acpm_firmware_producers.py')
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


class Producers(unittest.TestCase):
    def test_fragment_store_footprints_and_doorbells(self):
        run = subprocess.run([sys.executable, '-B', str(ROOT / 'tools/acpm_firmware_producers.py'),
                              str(BUNDLE)], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        result = json.loads(run.stdout)
        cases = result['cases']
        for name, length, advertised, bit in [('dvfs_completion', 0, 0, 8),
                                               ('fvp_extra5', 8, 0, 32),
                                               ('fvp_response6', 16, 16, 64)]:
            self.assertEqual(cases[name]['payload_bytes_written'], length)
            self.assertEqual(cases[name]['advertised_mlen'], advertised)
            self.assertEqual(cases[name]['doorbells'], [bit])
            self.assertEqual(cases[name]['queue_index_accesses'], 0)
        self.assertFalse(result['activation_ready'])
        self.assertFalse(result['full_handler_executed'])
        self.assertEqual(cases['fvp_extra5']['payload_prefix'], '5500341255667788')
        self.assertEqual(cases['fvp_response6']['payload_prefix'], '550034124433221188776655ccbbaa99')
        for case in cases.values():
            self.assertTrue(case['payload_tail_unchanged'])
            doorbell = next(i for i, e in enumerate(case['events'])
                            if e['kind'] == 'register' and e['address'] == 0xa5100020)
            self.assertEqual(case['events'][doorbell - 1]['kind'], 'barrier')

    def test_dvfs_magic_stops_before_control_calls(self):
        m = module()
        image = m.routing.load_image(BUNDLE)
        window = image[m.routing.BASE:m.routing.BASE + 0x58000]
        for magic in [0, 0xffffffff, 0x1234abcd, 0xabcd1234]:
            gate = m.gate(window, magic)
            self.assertEqual(gate['reached_control_boundary'], magic == 0xabcd1234)
            self.assertEqual(gate['doorbells'], [])
            self.assertEqual(gate['payload_bytes_written'], 0)

    def test_extra5_requires_non_ap_bank_and_zero_request_field(self):
        m = module()
        image = m.routing.load_image(BUNDLE)
        window = image[m.routing.BASE:m.routing.BASE + 0x58000]
        for bank in [0, 1, 2, 3, 4, 26]:
            for value in [0, 1, 0xffff]:
                result = m.extra_condition(window, bank, value)
                self.assertEqual(result['extra5_reached'], bank != 0 and value == 0)

    def test_bank_set_matches_actual_mailbox_selector(self):
        m = module()
        image = m.routing.load_image(BUNDLE)
        window = image[m.routing.BASE:m.routing.BASE + 0x58000]
        self.assertTrue(m.extra_condition(window, 26, 0)['extra5_reached'])
        with self.assertRaises(ValueError):
            m.extra_condition(window, 5, 0)

    def test_buffer_helpers_ignore_index_and_clear_non_field_bits(self):
        m = module()
        image = m.routing.load_image(BUNDLE)
        window = image[m.routing.BASE:m.routing.BASE + 0x58000]
        for index in [0, 1, 0xfeedface, 0xffffffff]:
            model = m.Model(window, 6)
            model.word(m.STACK + 0x1c, index)
            model.word(model.descriptor + 4, 0x40000040)
            model.run(0x78fc, m.HALT, m.GET,
                      [(m.UC_ARM_REG_R0, 6), (m.UC_ARM_REG_R1, m.STACK + 0x1c)])
            self.assertEqual(model.cpu.reg_read(m.UC_ARM_REG_R0), m.PAYLOAD)
            self.assertEqual(struct.unpack('<I', model.cpu.mem_read(m.STACK + 0x1c, 4))[0], index)
            model.run(0x7720, m.HALT, m.PUBLISH,
                      [(m.UC_ARM_REG_R0, 6), (m.UC_ARM_REG_R1, index)])
            self.assertEqual(model.result()['doorbells'], [64])

    def test_queue_sacpm_and_unexpected_destination_abort_model(self):
        m = module()
        image = m.routing.load_image(BUNDLE)
        window = image[m.routing.BASE:m.routing.BASE + 0x58000]
        for offset, value in [(12, 1), (4, 0x80000040), (48, m.PAYLOAD + 64)]:
            model = m.Model(window, 6)
            model.word(model.descriptor + offset, value)
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                model.run(0x78fc, m.HALT, m.GET,
                          [(m.UC_ARM_REG_R0, 6), (m.UC_ARM_REG_R1, m.STACK + 0x1c)])
                model.run(0x1e5a0, 0x1e5b2, [(0x1e5a0, 0x1e5b2)])

    def test_barrier_event_requires_actual_dsb_instruction(self):
        m = module()
        image = m.routing.load_image(BUNDLE)
        window = bytearray(image[m.routing.BASE:m.routing.BASE + 0x58000])
        window[0x773a:0x773e] = b'\x00\xbf\x00\xbf'  # Two NOPs, not a DSB.
        model = m.Model(bytes(window), 6)
        with self.assertRaises(ValueError):
            model.run(0x7720, m.HALT, m.PUBLISH, [(m.UC_ARM_REG_R0, 6)])


if __name__ == '__main__':
    unittest.main()
