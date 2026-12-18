"""Execute the real root CDB predicate on the host; never open a device."""

import ctypes
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

KERNEL = Path(sys.argv.pop(1))
START, END = 10838528, 62436347


def write_frame(length=16, lba=START, count=16, flags=0):
    raw = bytearray(length)
    raw[0] = 0x2a if length == 10 else 0x8a
    raw[1] = flags
    if length == 10:
        raw[2:6] = lba.to_bytes(4, 'big')
        raw[7:9] = count.to_bytes(2, 'big')
    else:
        raw[2:10] = lba.to_bytes(8, 'big')
        raw[10:14] = count.to_bytes(4, 'big')
    return raw


def flush_frame(length=10):
    return bytearray([0x35 if length == 10 else 0x91] + [0] * (length - 1))


class RootPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        header = (KERNEL / 'include/linux/soc/samsung/shiba-ufs.h').read_text()
        function = re.search(r'static inline bool\s+shiba_ufs_root_command_allowed\(.*?\n\}', header, re.S)
        if function is None:
            raise AssertionError('A normal root needs its own armed, extent-limited CDB policy')
        constants = '\n'.join(re.findall(r'^#define SHIBA_UFS_ROOT_.*$', header, re.M))
        cls.temporary = tempfile.TemporaryDirectory(prefix='shiba-root-policy-')
        cls.addClassCleanup(cls.temporary.cleanup)
        home = Path(cls.temporary.name)
        source = home / 'policy.c'
        source.write_text('''#include <stdbool.h>
#include <stdint.h>
typedef uint64_t u64;
#define IS_ENABLED(x) (x)
#define DMA_TO_DEVICE 1
#define DMA_FROM_DEVICE 2
#define DMA_NONE 3
#define WRITE_10 0x2a
#define WRITE_16 0x8a
#define SYNCHRONIZE_CACHE 0x35
#define SYNCHRONIZE_CACHE_16 0x91
''' + constants + '\n' + function.group() + '''
int allowed(const unsigned char *c, unsigned length, int direction,
            uint64_t lun, unsigned lbs, unsigned payload,
            bool controller, bool passthrough, bool armed)
{
    return shiba_ufs_root_command_allowed(c, length, direction, lun, lbs,
                                         payload, controller, passthrough, armed);
}
''')
        cls.source = source
        cls.libraries = {}
        for enabled in (0, 1):
            library = home / f'root-{enabled}.so'
            subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                '-shared', '-fPIC', '-fsanitize=undefined', '-fno-sanitize-recover=undefined',
                f'-DCONFIG_SHIBA_UFS_ROOT_WRITE={enabled}', str(source), '-o', str(library)],
                check=True, capture_output=True, text=True, timeout=30)
            lib = ctypes.CDLL(str(library))
            lib.allowed.argtypes = [ctypes.POINTER(ctypes.c_ubyte), ctypes.c_uint, ctypes.c_int,
                ctypes.c_uint64, ctypes.c_uint, ctypes.c_uint, ctypes.c_bool, ctypes.c_bool, ctypes.c_bool]
            lib.allowed.restype = ctypes.c_int
            cls.libraries[enabled] = lib

    def allowed(self, raw, *, length=None, direction=1, lun=0, lbs=4096,
                payload=65536, controller=True, passthrough=False, armed=True, enabled=1):
        data = (ctypes.c_ubyte * 32)(*raw)
        return bool(self.libraries[enabled].allowed(data, len(raw) if length is None else length,
                    direction, lun, lbs, payload, controller, passthrough, armed))

    def flush(self, cdb_length=10, **kwargs):
        return self.allowed(flush_frame(cdb_length), direction=3, payload=0, **kwargs)

    def test_normal_root_writes_and_flushes_outlive_fixture_budgets(self):
        for length in (10, 16):
            self.assertTrue(self.flush(length))
            for unused in range(1300):
                self.assertTrue(self.allowed(write_frame(length, count=512, flags=8), payload=512 * 4096))
                self.assertTrue(self.flush(length))
            self.assertTrue(self.allowed(write_frame(length, END - 1, 1), payload=4096))

    def test_unarmed_or_unselected_mode_denies_every_write_and_flush(self):
        for enabled, armed in ((0, False), (0, True), (1, False)):
            for length in (10, 16):
                self.assertFalse(self.allowed(write_frame(length), enabled=enabled, armed=armed))
                self.assertFalse(self.flush(length, enabled=enabled, armed=armed))

    def test_native_extent_and_payload_are_checked_without_overflow(self):
        for length in (10, 16):
            for lba in (0, 153478, START - 1, START, START + 1, END - 16, END - 1, END,
                        2**32 - 1, *([2**64 - 1] if length == 16 else [])):
                for count in (0, 1, 16, 17, 65535, *([2**32 - 1] if length == 16 else [])):
                    with self.subTest(length=length, lba=lba, count=count):
                        payload = count * 4096 % 2**32
                        expected = START <= lba < END and 0 < count <= END - lba and count * 4096 == payload
                        self.assertEqual(self.allowed(write_frame(length, lba, count), payload=payload), expected)
            for payload in (0, 1, 4096, 65535, 65537, 2**32 - 1):
                self.assertFalse(self.allowed(write_frame(length), payload=payload))

    def test_other_controllers_luns_sector_sizes_and_passthrough_are_denied(self):
        for overrides in ({'controller': False}, {'lun': 1}, {'lun': 3}, {'lun': 0xc4},
                          {'lun': 2**64 - 1}, {'lbs': 512}, {'lbs': 8192}):
            with self.subTest(overrides=overrides):
                self.assertFalse(self.allowed(write_frame(), **overrides))
                self.assertFalse(self.flush(**overrides))
        self.assertFalse(self.allowed(write_frame(), passthrough=True))

    def test_driver_shutdown_can_issue_a_synchronous_passthrough_cache_flush(self):
        for length in (10, 16):
            self.assertTrue(self.flush(length, passthrough=True))
            self.assertFalse(self.flush(length, passthrough=True, armed=False))

    def test_only_normal_write_cdbs_and_all_zero_cache_flushes_are_admitted(self):
        for length in (10, 16):
            for opcode in range(256):
                raw = write_frame(length)
                raw[0] = opcode
                self.assertEqual(self.allowed(raw), opcode == (0x2a if length == 10 else 0x8a))
            for index in ((1, 6, 9) if length == 10 else (1, 14, 15)):
                for flag in (1, 2, 4, 16, 32, 64, 128, 255):
                    raw = write_frame(length)
                    raw[index] = flag
                    self.assertFalse(self.allowed(raw))
            for index in range(1, length):
                raw = flush_frame(length)
                raw[index] = 1
                self.assertFalse(self.allowed(raw, direction=3, payload=0))
            for direction in (0, 2, 3):
                self.assertFalse(self.allowed(write_frame(length), direction=direction))
            for direction in (0, 1, 2):
                self.assertFalse(self.allowed(flush_frame(length), direction=direction, payload=0))
            for size in (0, 6, 12, 32, 16 if length == 10 else 10):
                self.assertFalse(self.allowed(write_frame(length), length=size))
                self.assertFalse(self.flush(length, length=size))

    def test_transport_forwards_actual_metadata_and_filters_before_dma(self):
        core = (KERNEL / 'drivers/ufs/core/ufshcd.c').read_text()
        wrapper = re.search(r'static bool\s+ufshcd_shiba_root_write_allowed\([^;{}]*\)\s*\{.*?\n\}', core, re.S)
        self.assertIsNotNone(wrapper, 'The UFS transport has no root-policy binding')
        queue = core[core.index('static enum scsi_qc_status ufshcd_queuecommand('):]
        call = queue.index('!ufshcd_shiba_root_write_allowed(hba, cmd)')
        for operation in ('switch (hba->ufshcd_state)', 'ufshcd_hold(hba)', 'ufshcd_map_sg('):
            self.assertLess(call, queue.index(operation))
        shim = r'''
struct device { bool matches; };
struct ufs_hba { struct device *dev; };
struct request { bool passthrough; };
struct scsi_device { u64 lun; unsigned sector_size; };
struct scsi_cmnd { const unsigned char *cmnd; unsigned cmd_len; int sc_data_direction;
    struct scsi_device *device; unsigned bytes; struct request request; };
static bool armed_state;
static bool shiba_ufs_root_write_enabled(void) { return armed_state; }
static bool shiba_ufs_controller_matches(const struct device *dev) { return dev->matches; }
static bool blk_rq_is_passthrough(struct request *r) { return r->passthrough; }
#define scsi_cmd_to_rq(c) (&(c)->request)
#define scsi_bufflen(c) ((c)->bytes)
'''
        export = r'''
int routed(const unsigned char *c, unsigned length, int direction,
           uint64_t lun, unsigned lbs, unsigned payload,
           bool controller, bool passthrough, bool armed)
{
    struct device dev = { .matches = controller };
    struct ufs_hba hba = { .dev = &dev };
    struct scsi_device device = { .lun = lun, .sector_size = lbs };
    struct scsi_cmnd cmd = { .cmnd = c, .cmd_len = length, .sc_data_direction = direction,
        .device = &device, .bytes = payload, .request = { .passthrough = passthrough } };
    armed_state = armed;
    return ufshcd_shiba_root_write_allowed(&hba, &cmd);
}
'''
        home = Path(self.temporary.name)
        source = home / 'routing.c'
        source.write_text(self.source.read_text() + shim + wrapper.group() + export)
        library = home / 'routing.so'
        subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
            '-shared', '-fPIC', '-fsanitize=undefined', '-fno-sanitize-recover=undefined',
            '-DCONFIG_SHIBA_UFS_ROOT_WRITE=1', str(source), '-o', str(library)],
            check=True, capture_output=True, text=True, timeout=30)
        lib = ctypes.CDLL(str(library))
        lib.routed.argtypes = self.libraries[1].allowed.argtypes
        lib.routed.restype = ctypes.c_int
        cases = [
            (write_frame(), 1, 0, 4096, 65536, True, False, True, True),
            (write_frame(), 1, 0, 4096, 65536, True, False, False, False),
            (write_frame(), 1, 0, 4096, 65536, False, False, True, False),
            (write_frame(), 1, 1, 4096, 65536, True, False, True, False),
            (write_frame(), 1, 0, 512, 65536, True, False, True, False),
            (write_frame(), 1, 0, 4096, 65535, True, False, True, False),
            (write_frame(), 2, 0, 4096, 65536, True, False, True, False),
            (write_frame(), 1, 0, 4096, 65536, True, True, True, False),
            (write_frame(lba=153478), 1, 0, 4096, 65536, True, False, True, False),
            (flush_frame(), 3, 0, 4096, 0, True, False, True, True),
            (flush_frame(16), 3, 0, 4096, 0, True, True, True, True),
            (flush_frame(), 3, 0, 4096, 0, True, False, False, False),
        ]
        # A root write grant must never admit storageproxyd's UFS RPMB
        # passthrough on the RPMB well-known LUN or on the root LUN.
        for opcode, direction in ((0xa2, 2), (0xb5, 1)):
            cdb = bytes([opcode, 0xec, 0, 1, 0, 0, 0, 0, 2, 0, 0, 0])
            for lun in (0xc144, 0):
                cases.append((cdb, direction, lun, 4096, 512, True, True, True, False))
        for raw, direction, lun, lbs, payload, controller, passthrough, armed, expected in cases:
            with self.subTest(cdb=raw.hex(), lun=lun, payload=payload, armed=armed, passthrough=passthrough):
                data = (ctypes.c_ubyte * 32)(*raw)
                self.assertEqual(bool(lib.routed(data, len(raw), direction, lun, lbs,
                    payload, controller, passthrough, armed)), expected)


if __name__ == '__main__':
    unittest.main()
