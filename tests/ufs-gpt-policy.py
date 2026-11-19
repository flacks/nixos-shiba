"""Compile and execute the real bounded GPT predicate without a device."""

import ctypes
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

KERNEL = Path(sys.argv.pop(1))
LBAS = (62436348, 62436351, 3, 1)
HEADER_FIRST_LBAS = (62436351, 1, 62436348, 3)


def write_frame(lba=LBAS[0]):
    cdb = bytearray(16)
    cdb[0] = 0x8a
    cdb[2:10] = lba.to_bytes(8, 'big')
    cdb[13] = 1
    return cdb


class State(ctypes.Structure):
    _fields_ = [('used', ctypes.c_bool), ('armed', ctypes.c_bool),
                ('step', ctypes.c_uint), ('writes', ctypes.c_uint * 4),
                ('flushes', ctypes.c_uint * 4)]


class GptPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        header = (KERNEL / 'include/linux/soc/samsung/shiba-ufs.h').read_text()
        cls.region = re.search(r'/\* Bounded original GPT experiment\. \*/.*?/\* End original GPT experiment\. \*/',
                               header, re.S)
        if cls.region is None:
            raise AssertionError('The separate bounded original GPT policy is missing')
        cls.temporary = tempfile.TemporaryDirectory(prefix='shiba-gpt-policy-')
        cls.addClassCleanup(cls.temporary.cleanup)
        home = Path(cls.temporary.name)
        source = home / 'policy.c'
        source.write_text('''#include <stdbool.h>
#include <stdint.h>
typedef uint64_t u64;
#define IS_ENABLED(x) (x)
#define DMA_TO_DEVICE 1
#define DMA_NONE 3
#define WRITE_16 0x8a
#define SYNCHRONIZE_CACHE 0x35
''' + cls.region.group() + '''
int arm(struct shiba_ufs_gpt_state *s) { return shiba_ufs_gpt_arm_state(s); }
void close_grant(struct shiba_ufs_gpt_state *s) { shiba_ufs_gpt_close_state(s); }
int allowed(struct shiba_ufs_gpt_state *s, const unsigned char *c, unsigned n,
            int direction, uint64_t lun, unsigned lbs, unsigned payload,
            bool controller, bool passthrough)
{ return shiba_ufs_gpt_command_allowed(s, c, n, direction, lun, lbs,
                                      payload, controller, passthrough); }
''')
        cls.libraries = {}
        for profile, enabled, header_first in (('disabled', 0, 0), ('original', 1, 0), ('header-first', 1, 1)):
            library = home / f'policy-{profile}.so'
            subprocess.run(['rtk', 'proxy', 'cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                '-shared', '-fPIC', '-fsanitize=undefined', '-fno-sanitize-recover=undefined',
                f'-DCONFIG_SHIBA_UFS_GPT_TEST={enabled}',
                f'-DCONFIG_SHIBA_UFS_GPT_HEADER_FIRST={header_first}', str(source), '-o', str(library)],
                check=True, capture_output=True, text=True, timeout=30)
            lib = ctypes.CDLL(str(library))
            lib.arm.argtypes = [ctypes.POINTER(State)]
            lib.arm.restype = ctypes.c_int
            lib.close_grant.argtypes = [ctypes.POINTER(State)]
            lib.allowed.argtypes = [ctypes.POINTER(State), ctypes.POINTER(ctypes.c_ubyte),
                ctypes.c_uint, ctypes.c_int, ctypes.c_uint64, ctypes.c_uint, ctypes.c_uint,
                ctypes.c_bool, ctypes.c_bool]
            lib.allowed.restype = ctypes.c_int
            cls.libraries[profile] = lib

    def allow(self, state, raw, *, length=None, direction=1, lun=0, lbs=4096,
              payload=4096, controller=True, passthrough=True, profile='original'):
        data = (ctypes.c_ubyte * 32)(*raw)
        return bool(self.libraries[profile].allowed(ctypes.byref(state), data,
                    len(raw) if length is None else length, direction, lun, lbs,
                    payload, controller, passthrough))

    def test_one_use_grant_and_exact_four_step_transaction(self):
        state = State()
        self.assertFalse(self.allow(state, write_frame()))
        self.assertTrue(self.libraries['original'].arm(ctypes.byref(state)))
        self.assertFalse(self.libraries['original'].arm(ctypes.byref(state)))
        for lba in LBAS:
            self.assertTrue(self.allow(state, write_frame(lba)))
            self.assertTrue(self.flush(state))
            self.assertFalse(self.allow(state, write_frame(lba)))
        self.libraries['original'].close_grant(ctypes.byref(state))
        self.assertFalse(state.armed)
        self.assertFalse(self.libraries['original'].arm(ctypes.byref(state)))

    def armed(self, profile='original'):
        state = State()
        self.assertTrue(self.libraries[profile].arm(ctypes.byref(state)))
        return state

    def flush(self, state, **kwargs):
        return self.allow(state, bytearray([0x35] + [0] * 9), direction=3, payload=0, **kwargs)

    def test_redispatch_consumes_finite_budgets_without_refill(self):
        for profile, order in (('original', LBAS), ('header-first', HEADER_FIRST_LBAS)):
            with self.subTest(profile=profile):
                state = self.armed(profile)
                lib = self.libraries[profile]
                self.assertFalse(self.flush(state, profile=profile))
                for step, lba in enumerate(order):
                    for other in (0, 2, 5, 6, *order):
                        if other != lba:
                            self.assertFalse(self.allow(state, write_frame(other), profile=profile))
                    for unused in range(4):
                        self.assertTrue(self.allow(state, write_frame(lba), profile=profile))
                    self.assertFalse(self.allow(state, write_frame(lba), profile=profile))
                    if step + 1 < len(order):
                        self.assertFalse(self.allow(state, write_frame(order[step + 1]), profile=profile))
                    for unused in range(4):
                        self.assertTrue(self.flush(state, profile=profile))
                    self.assertFalse(self.flush(state, profile=profile))
                    self.assertFalse(self.allow(state, write_frame(lba), profile=profile))
                    self.assertFalse(lib.arm(ctypes.byref(state)))
                self.assertEqual(tuple(state.writes), (4, 4, 4, 4))
                self.assertEqual(tuple(state.flushes), (4, 4, 4, 4))
                lib.close_grant(ctypes.byref(state))
                self.assertFalse(self.flush(state, profile=profile))
                self.assertEqual(tuple(state.writes), (4, 4, 4, 4))

    def test_disabled_unarmed_and_closed_grants_reject_data_and_flush(self):
        for state, profile in ((State(), 'original'), (self.armed(), 'disabled')):
            for lba in LBAS:
                self.assertFalse(self.allow(state, write_frame(lba), profile=profile))
            self.assertFalse(self.flush(state, profile=profile))
        state = State()
        self.libraries['original'].close_grant(ctypes.byref(state))
        self.assertFalse(self.libraries['original'].arm(ctypes.byref(state)))
        self.assertFalse(self.allow(state, write_frame()))
        self.assertFalse(self.libraries['disabled'].arm(ctypes.byref(State())))

    def test_wrong_offsets_shapes_and_routing_do_not_consume_state(self):
        state = self.armed()
        for overrides in ({'controller': False}, {'passthrough': False}, {'lun': 1},
                          {'lun': 2**64 - 1}, {'lbs': 512}, {'lbs': 8192},
                          {'payload': 0}, {'payload': 4095}, {'payload': 8192},
                          {'direction': 0}, {'direction': 2}, {'direction': 3}):
            with self.subTest(overrides=overrides):
                self.assertFalse(self.allow(state, write_frame(), **overrides))
        for lba in (0, 2, 4, 6, 153478, LBAS[0] - 1, *LBAS[1:], 2**64 - 1):
            self.assertFalse(self.allow(state, write_frame(lba)))
        for length in (0, 6, 10, 12, 15, 17, 32):
            self.assertFalse(self.allow(state, write_frame(), length=length))
        for opcode in range(256):
            if opcode == 0x8a:
                continue
            frame = write_frame()
            frame[0] = opcode
            self.assertFalse(self.allow(state, frame))
        for index in (1, 10, 11, 12, 13, 14, 15):
            for value in (0, 1, 2, 8, 255):
                if index != 13 and value == 0 or index == 13 and value == 1:
                    continue
                frame = write_frame()
                frame[index] = value
                self.assertFalse(self.allow(state, frame))
        self.assertEqual(tuple(state.writes), (0, 0, 0, 0))
        self.assertEqual(tuple(state.flushes), (0, 0, 0, 0))
        self.assertTrue(self.allow(state, write_frame()))
        for index in range(1, 10):
            frame = bytearray([0x35] + [0] * 9)
            frame[index] = 1
            self.assertFalse(self.allow(state, frame, direction=3, payload=0))
        self.assertFalse(self.allow(state, bytearray([0x91] + [0] * 15), direction=3, payload=0))
        for overrides in ({'controller': False}, {'passthrough': False}, {'lun': 1}, {'lbs': 512}):
            self.assertFalse(self.flush(state, **overrides))
        self.assertEqual(tuple(state.flushes), (0, 0, 0, 0))

    def test_geometry_accepts_only_original_full_userdata_extent(self):
        header = (KERNEL / 'include/linux/soc/samsung/shiba-ufs.h').read_text()
        function = re.search(r'static inline bool\s+shiba_ufs_gpt_geometry_valid\([^;{}]*\)\s*\{.*?\n\}',
                             header, re.S)
        self.assertIsNotNone(function, 'The original GPT grant has no independent geometry gate')
        home = Path(self.temporary.name)
        source = home / 'geometry.c'
        source.write_text('#include <stdbool.h>\n#include <stdint.h>\ntypedef uint64_t u64;\n'
                          + function.group() + '\nint geometry(u64 d, u64 a, u64 b) '
                          '{ return shiba_ufs_gpt_geometry_valid(d,a,b); }\n')
        library = home / 'geometry.so'
        subprocess.run(['rtk', 'proxy', 'cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                        '-shared', '-fPIC', str(source), '-o', str(library)], check=True, timeout=30)
        lib = ctypes.CDLL(str(library))
        lib.geometry.argtypes = [ctypes.c_uint64] * 3
        lib.geometry.restype = ctypes.c_int
        original = (499490816, 19599152, 479891624)
        self.assertTrue(lib.geometry(*original))
        for index in range(3):
            for value in (0, original[index] - 1, original[index] + 1, 2**64 - 1):
                values = list(original)
                values[index] = value
                self.assertFalse(lib.geometry(*values))
        self.assertFalse(lib.geometry(original[0], original[1], 67108864))


if __name__ == '__main__':
    unittest.main()
