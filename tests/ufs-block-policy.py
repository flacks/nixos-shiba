"""Exercise actual ordinary-block admissions without enabling any phone writes."""
import ctypes
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
text = (root / "include/linux/soc/samsung/shiba-ufs.h").read_text()
match = re.search(r"static inline bool\s+shiba_ufs_block_command_allowed\(.*?\n\}", text, re.S)
assert match, "Normal block commands need their own default-off, extent-bounded policy"
state = re.search(r"enum shiba_ufs_prefix_phase\s*\{.*?struct shiba_ufs_prefix_state\s*\{.*?\n\};", text, re.S)
assert state
constants = """#include <stdbool.h>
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
"""

class State(ctypes.Structure):
    _fields_ = [("phase", ctypes.c_uint), ("writes", ctypes.c_uint * 2), ("flushes", ctypes.c_uint * 2)]

start, end = 153478, 153494
cases = 0

def write(length=10, lba=start, count=16, fua=False):
    c = bytearray(length)
    c[0] = 0x2a if length == 10 else 0x8a
    c[1] = 8 if fua else 0
    if length == 10:
        c[2:6] = lba.to_bytes(4, "big")
        c[7:9] = count.to_bytes(2, "big")
    else:
        c[2:10] = lba.to_bytes(8, "big")
        c[10:14] = count.to_bytes(4, "big")
    return c

def flush_frame(length=10):
    return bytearray([0x35 if length == 10 else 0x91] + [0] * (length - 1))

with tempfile.TemporaryDirectory(prefix="shiba-block-policy-") as tmp:
    p = Path(tmp)
    source = p / "policy.c"
    source.write_text(constants + state.group() + "\n" + match.group() + """
int allowed(struct shiba_ufs_prefix_state *s, const unsigned char *c,
            unsigned n, int d, uint64_t lun, unsigned lbs, unsigned bytes,
            bool controller) {
    return shiba_ufs_block_command_allowed(s,c,n,d,lun,lbs,bytes,controller);
}
""")
    for enabled in (0, 1):
        out = p / ("policy" + str(enabled) + ".so")
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                        "-fsanitize=undefined", "-DCONFIG_SHIBA_UFS_BLOCK_WRITE_TEST=" + str(enabled),
                        str(source), "-o", str(out)], check=True)
        lib = ctypes.CDLL(str(out))
        lib.allowed.argtypes = [ctypes.POINTER(State), ctypes.POINTER(ctypes.c_ubyte), ctypes.c_uint,
                                ctypes.c_int, ctypes.c_uint64, ctypes.c_uint, ctypes.c_uint, ctypes.c_bool]
        lib.allowed.restype = ctypes.c_int

        def allow(s, c, length=None, direction=1, lun=0, lbs=4096, payload=65536, controller=True):
            global cases
            data = (ctypes.c_ubyte * 32)()
            for i, value in enumerate(c):
                data[i] = value
            before = bytes(s)
            result = bool(lib.allowed(ctypes.byref(s), data, len(c) if length is None else length,
                                      direction, lun, lbs, payload, controller))
            if not result:
                assert bytes(s) == before, "Rejected command changed the reserved restore budget"
            cases += 1
            return result

        def flush(s, length=10, **kw):
            return allow(s, flush_frame(length), direction=3, payload=0, **kw)

        if not enabled:
            for length in (10, 16):
                assert not allow(State(), write(length))
                s = State(); s.writes[0] = 1
                assert not flush(s, length)
            continue

        for length in (10, 16):
            for fua in (False, True):
                # Native-sector boundaries, one-block splits, and whole-prefix writes.
                for lba in range(start - 2, end + 2):
                    for count in range(0, 19):
                        expected = start <= lba < end and 0 < count <= end - lba
                        assert allow(State(), write(length, lba, count, fua), payload=count * 4096) == expected
                for lba in (0, 2**32 - 1, *([2**64 - 1] if length == 16 else [])):
                    assert not allow(State(), write(length, lba, 1, fua), payload=4096)
            for direction in (0, 2, 3):
                assert not allow(State(), write(length), direction=direction)
            for n in (0, 5, 6, 12, 32, 16 if length == 10 else 10):
                assert not allow(State(), write(length), length=n)
            for byte in (1, 6, 9) if length == 10 else (1, 14, 15):
                for value in (1, 2, 4, 0x10, 0x20, 0x40, 0x80, 0xff):
                    c = write(length); c[byte] = value
                    assert not allow(State(), c)
            for payload in (0, 4096, 65535, 65537, 2**32 - 1):
                assert not allow(State(), write(length), payload=payload)
            for count in (0xffff, *([2**32 - 1] if length == 16 else [])):
                assert not allow(State(), write(length, count=count))
            for opcode in range(256):
                c = write(length); c[0] = opcode
                assert allow(State(), c) == (opcode == (0x2a if length == 10 else 0x8a))
            for lun in (1, 2, 3, 0xc4, 2**64 - 1):
                assert not allow(State(), write(length), lun=lun)
            for lbs in (0, 512, 2048, 8192):
                assert not allow(State(), write(length), lbs=lbs)
            assert not allow(State(), write(length), controller=False)

        # A single pwrite may split into 16 native-block requests. Each phase
        # reserves 64 native-block admission units, including every redispatch.
        s = State()
        for _ in range(4):
            assert allow(s, write())
        assert not allow(s, write())
        assert not allow(s, write(count=1), payload=4096)
        s = State()
        assert not flush(s)
        for _ in range(4):
            for lba in range(start, end):
                assert allow(s, write(lba=lba, count=1), payload=4096)
        assert not allow(s, write())
        for n in (10, 16, 10, 16):
            assert flush(s, n)
        assert not flush(s)
        assert s.phase == 1 and tuple(s.writes) == (64, 0)
        for _ in range(4):
            for lba in range(start, end):
                assert allow(s, write(16, lba, 1, True), payload=4096)
        assert not allow(s, write())
        for n in (16, 10, 16, 10):
            assert flush(s, n)
        assert not flush(s) and not allow(s, write())
        assert s.phase == 2 and tuple(s.writes) == (64, 64) and tuple(s.flushes) == (4, 4)

        for length in (10, 16):
            for byte in range(1, length):
                s = State(); assert allow(s, write())
                c = flush_frame(length); c[byte] = 1
                assert not allow(s, c, direction=3, payload=0)
            for direction in (0, 1, 2):
                s = State(); assert allow(s, write())
                assert not allow(s, flush_frame(length), direction=direction, payload=0)
            for payload in (1, 4096):
                s = State(); assert allow(s, write())
                assert not allow(s, flush_frame(length), direction=3, payload=payload)
        s = State(); assert allow(s, write()) and flush(s)
        assert allow(s, write(16)) and flush(s, 16)
        assert not allow(s, write())  # An early final flush cannot leave a rearm path.
        for phase in (2, 3, 2**32 - 1):
            s = State(); s.phase = phase
            assert not allow(s, write())
        # Deliberately retain the exclusivity counterexample: kernel state cannot
        # tell a late first-pattern redispatch from a restore after an early flush.
        s = State(); assert allow(s, write()) and flush(s)
        assert allow(s, write()) and s.writes[1] == 16

core = (root / "drivers/ufs/core/ufshcd.c").read_text()
queue = core[core.index("static enum scsi_qc_status ufshcd_queuecommand("):]
assert queue.index("ufshcd_shiba_block_write_allowed(") < queue.index("ufshcd_hold(hba)")
assert queue.index("ufshcd_shiba_block_write_allowed(") < queue.index("ufshcd_map_sg(")
assert "static struct shiba_ufs_prefix_state shiba_block_state;" in core
print(json.dumps({"cases": cases, "actual_C_policy": True, "native_interval": [start, end],
                  "write_admission_limit": 128, "flush_admission_limit": 8,
                  "native_block_admission_units": 128, "write_payload_byte_limit": 524288,
                  "exclusive_synchronous_direct_IO_producer_required": True,
                  "scope": "host UBSan plus static caller bindings; no hardware or normal-I/O qualification"}))
