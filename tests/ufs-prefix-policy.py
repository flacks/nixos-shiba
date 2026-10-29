"""Compile the actual bounded-prefix admission policy, including redispatch state."""
import ctypes
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
text = (root / "include/linux/soc/samsung/shiba-ufs.h").read_text()
match = re.search(r"enum shiba_ufs_prefix_phase\s*\{.*?static inline bool shiba_ufs_prefix_command_allowed\(.*?\n\}", text, re.S)
assert match, "Missing default-off prefix command policy and reserved restore budget"
constants = """
#include <stdbool.h>
#include <stdint.h>
typedef uint64_t u64;
#define IS_ENABLED(x) (x)
#define DMA_BIDIRECTIONAL 0
#define DMA_TO_DEVICE 1
#define DMA_FROM_DEVICE 2
#define DMA_NONE 3
#define WRITE_16 0x8a
#define SYNCHRONIZE_CACHE 0x35
"""
class State(ctypes.Structure):
    _fields_ = [("phase", ctypes.c_uint), ("writes", ctypes.c_uint * 2), ("flushes", ctypes.c_uint * 2)]

native_lba, remainder = divmod(1227824 * 512, 4096)
assert native_lba == 153478 and remainder == 0
native_count = 65536 // 4096
cases = 0

def write_frame(lba=native_lba, count=native_count):
    c = bytearray(16)
    c[0] = 0x8a
    c[2:10] = lba.to_bytes(8, "big")
    c[10:14] = count.to_bytes(4, "big")
    return c

def flush_frame():
    return bytearray([0x35] + [0] * 9)

with tempfile.TemporaryDirectory(prefix="shiba-prefix-policy-") as tmp:
    p = Path(tmp)
    source = p / "policy.c"
    source.write_text(constants + match.group() + """
int allowed(struct shiba_ufs_prefix_state *s, const unsigned char *c,
            unsigned n, int d, uint64_t lun, unsigned lbs, unsigned bytes,
            bool controller) {
    return shiba_ufs_prefix_command_allowed(s,c,n,d,lun,lbs,bytes,controller);
}
""")
    for enabled in (0, 1):
        output = p / ("policy" + str(enabled) + ".so")
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                        "-fsanitize=undefined", "-DCONFIG_SHIBA_UFS_PREFIX_WRITE_TEST=" + str(enabled),
                        str(source), "-o", str(output)], check=True)
        lib = ctypes.CDLL(str(output))
        lib.allowed.argtypes = [ctypes.POINTER(State), ctypes.POINTER(ctypes.c_ubyte), ctypes.c_uint,
                                ctypes.c_int, ctypes.c_uint64, ctypes.c_uint, ctypes.c_uint, ctypes.c_bool]
        lib.allowed.restype = ctypes.c_int
        def allow(s, c, length=None, direction=1, lun=0, lbs=4096, payload=65536, controller=True):
            global cases
            data = (ctypes.c_ubyte * 32)()
            for i, value in enumerate(c): data[i] = value
            before = bytes(s)
            result = bool(lib.allowed(ctypes.byref(s), data, len(c) if length is None else length,
                                      direction, lun, lbs, payload, controller))
            if not result: assert bytes(s) == before, "Rejected request mutated policy state"
            cases += 1
            return result
        def flush(s, **kw):
            return allow(s, flush_frame(), direction=3, payload=0, **kw)
        if not enabled:
            s = State()
            assert not allow(s, write_frame())
            s.writes[0] = 1
            assert not flush(s)
            continue
        for opcode in range(256):
            for direction in range(4):
                for length in (0, 5, 6, 10, 12, 16, 32):
                    c = write_frame(); c[0] = opcode
                    expected = opcode == 0x8a and direction == 1 and length == 16
                    assert allow(State(), c, length=length, direction=direction) == expected
        for lba in (0, native_lba - 1, native_lba + 1, native_lba + 16, 2**64 - 1):
            assert not allow(State(), write_frame(lba=lba))
        for count in (0, 1, 15, 17, 2**31, 2**32 - 1):
            assert not allow(State(), write_frame(count=count))
        for payload in (0, 4096, 65535, 65537, 2**32 - 1):
            assert not allow(State(), write_frame(), payload=payload)
        for lun in (1, 2, 3, 0xc4, 2**64 - 1):
            assert not allow(State(), write_frame(), lun=lun)
        for lbs in (0, 512, 2048, 8192):
            assert not allow(State(), write_frame(), lbs=lbs)
        assert not allow(State(), write_frame(), controller=False)
        for byte in (1, 14, 15):
            for value in (1, 8, 0xff):
                c = write_frame(); c[byte] = value
                assert not allow(State(), c)
        for byte in range(1, 10):
            s = State(); assert allow(s, write_frame())
            c = flush_frame(); c[byte] = 1
            assert not allow(s, c, direction=3, payload=0)
        for direction in (0, 1, 2):
            s = State(); assert allow(s, write_frame())
            assert not allow(s, flush_frame(), direction=direction, payload=0)
        s = State(); assert not flush(s)  # No first flush may skip the write phase.
        for _ in range(4): assert allow(s, write_frame())
        assert not allow(s, write_frame())
        for _ in range(4): assert flush(s)
        assert not flush(s)
        assert s.phase == 1 and tuple(s.writes) == (4, 0)
        # Even completely exhausted first buckets leave restoration capacity.
        for _ in range(4): assert allow(s, write_frame())
        assert not allow(s, write_frame())
        for _ in range(4): assert flush(s)
        assert not flush(s) and not allow(s, write_frame())
        assert s.phase == 2 and tuple(s.writes) == (4, 4) and tuple(s.flushes) == (4, 4)
        s = State(); assert allow(s, write_frame()) and flush(s)
        assert allow(s, write_frame()) and flush(s)
        assert not allow(s, write_frame())  # Unused counters cannot rearm after final flush.
        for phase in (2, 3, 2**32 - 1):
            s = State(); s.phase = phase
            assert not allow(s, write_frame())
        # Explicit counterexample: phase inference does not enforce producer exclusivity.
        s = State(); assert allow(s, write_frame()) and flush(s)
        assert allow(s, write_frame()) and s.writes[1] == 1
        # That last CDB could be a concurrent old-pattern redispatch. The activation
        # contract must serialize one SG_IO command and forbid any other producer.

core = (root / "drivers/ufs/core/ufshcd.c").read_text()
queue = core[core.index("static enum scsi_qc_status ufshcd_queuecommand("):]
assert queue.index("ufshcd_shiba_prefix_write_allowed(") < queue.index("ufshcd_hold(hba)")
assert queue.index("ufshcd_shiba_prefix_write_allowed(") < queue.index("ufshcd_map_sg(")
assert 'static struct shiba_ufs_prefix_state shiba_prefix_state;' in core
assert 'cmd->device->sector_size' in core and 'scsi_bufflen(cmd)' in core
kconfig = (root / "drivers/soc/samsung/Kconfig").read_text()
option = kconfig.split("config SHIBA_UFS_PREFIX_WRITE_TEST\n", 1)[1].split("\nconfig ", 1)[0]
assert "default n" in option and "SHIBA_UFS_READ_ONLY" in option and "SCSI_UFSHCD=y" in option
print(json.dumps(dict(cases=cases, actual_C_predicate=True, default_off_rejected=True,
                      max_write_admissions=8, max_whole_lun_flush_admissions=8,
                      native_interval=[native_lba,native_lba+native_count],
                      exclusive_serialized_producer_required=True,
                      concurrency_counterexample_demonstrated=True,
                      scope="host-compiled actual policy/UBSan; caller bindings static; no hardware")))
