"""Exercise the actual bounded filesystem/restore C policy; no phone access."""
import ctypes
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
header = (root / "include/linux/soc/samsung/shiba-ufs.h").read_text()
function = re.search(r"static inline bool\s+shiba_ufs_extent_command_allowed\(.*?\n\}", header, re.S)
assert function, "Filesystems need a bounded policy independent of legacy flush phases"
state = re.search(r"struct shiba_ufs_extent_state\s*\{.*?\n\};", header, re.S)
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
    _fields_ = [("native_blocks", ctypes.c_uint), ("flushes", ctypes.c_uint)]

start, end, budget, chunk = 153478, 169862, 65536, 256
cases = 0

def write(length=16, lba=start, count=chunk, flags=0):
    c = bytearray(length)
    c[0] = 0x2a if length == 10 else 0x8a
    c[1] = flags
    if length == 10:
        c[2:6] = lba.to_bytes(4, "big")
        c[7:9] = count.to_bytes(2, "big")
    else:
        c[2:10] = lba.to_bytes(8, "big")
        c[10:14] = count.to_bytes(4, "big")
    return c

def flush_frame(length=10):
    return bytearray([0x35 if length == 10 else 0x91] + [0] * (length - 1))

with tempfile.TemporaryDirectory(prefix="shiba-ufs-extent-") as tmp:
    p = Path(tmp)
    source = p / "policy.c"
    source.write_text(constants + state.group() + "\n" + function.group() + """
int allowed(struct shiba_ufs_extent_state *s, const unsigned char *c,
            unsigned n, int d, uint64_t lun, unsigned lbs, unsigned bytes,
            bool controller, bool passthrough) {
    return shiba_ufs_extent_command_allowed(s,c,n,d,lun,lbs,bytes,controller,passthrough);
}
""")
    for fs, restore in ((0, 0), (1, 0), (0, 1), (1, 1)):
        out = p / f"policy-{fs}-{restore}.so"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                        "-fsanitize=undefined", "-fno-sanitize-recover=undefined",
                        f"-DCONFIG_SHIBA_UFS_FILESYSTEM_TEST={fs}",
                        f"-DCONFIG_SHIBA_UFS_IMAGE_RESTORE_TEST={restore}", str(source), "-o", str(out)], check=True)
        lib = ctypes.CDLL(str(out))
        lib.allowed.argtypes = [ctypes.POINTER(State), ctypes.POINTER(ctypes.c_ubyte), ctypes.c_uint,
                                ctypes.c_int, ctypes.c_uint64, ctypes.c_uint, ctypes.c_uint,
                                ctypes.c_bool, ctypes.c_bool]
        lib.allowed.restype = ctypes.c_int
        raw = bool(restore)

        def allow(s, c, length=None, direction=1, lun=0, lbs=4096,
                  payload=chunk * 4096, controller=True, passthrough=None):
            global cases
            data = (ctypes.c_ubyte * 32)()
            for i, value in enumerate(c):
                data[i] = value
            before = bytes(s)
            result = bool(lib.allowed(ctypes.byref(s), data, len(c) if length is None else length,
                                      direction, lun, lbs, payload, controller,
                                      raw if passthrough is None else passthrough))
            if not result:
                assert bytes(s) == before, "Denied requests consumed or rearmed a budget"
            cases += 1
            return result

        def flush(s, length=10, **kwargs):
            return allow(s, flush_frame(length), direction=3, payload=0, **kwargs)

        if fs == restore:
            for length in (10, 16):
                for passthrough in (False, True):
                    assert not allow(State(), write(length), passthrough=passthrough)
                    assert not flush(State(chunk, 0), length, passthrough=passthrough)
            continue

        # Both modes constrain all data to the same backed-up partition.
        for length in (10, 16):
            for lba in (0, start - 1, start, start + 1, start + chunk,
                        end - chunk, end - 1, end, 2**32 - 1,
                        *([2**64 - 1] if length == 16 else [])):
                for count in (0, 1, chunk - 1, chunk, chunk + 1, end - start,
                              0xffff, *([2**32 - 1] if length == 16 else [])):
                    for flags in (0, 8):
                        expected = start <= lba < end and 0 < count <= end - lba
                        if raw:
                            expected = (expected and length == 16 and not flags and
                                        count == chunk and (lba - start) % chunk == 0)
                        assert allow(State(), write(length, lba, count, flags),
                                     payload=(count * 4096) % 2**32) == expected
            for direction in (0, 2, 3):
                assert not allow(State(), write(length), direction=direction)
            for n in (0, 5, 6, 12, 32, 16 if length == 10 else 10):
                assert not allow(State(), write(length), length=n)
            for byte in (1, 6, 9) if length == 10 else (1, 14, 15):
                for value in (1, 2, 4, 0x10, 0x20, 0x40, 0x80, 0xff):
                    c = write(length); c[byte] = value
                    assert not allow(State(), c)
            for opcode in range(256):
                c = write(length); c[0] = opcode
                expected = opcode == (0x2a if length == 10 else 0x8a) and (not raw or length == 16)
                assert allow(State(), c) == expected
            for payload in (0, 4096, chunk * 4096 - 1, chunk * 4096 + 1, 2**32 - 1):
                assert not allow(State(), write(length), payload=payload)
        for lun in (1, 2, 3, 0xc4, 2**64 - 1):
            assert not allow(State(), write(), lun=lun)
        for lbs in (0, 512, 2048, 8192):
            assert not allow(State(), write(), lbs=lbs)
        assert not allow(State(), write(), controller=False)
        assert not allow(State(), write(), passthrough=not raw)
        for native, flushes in ((budget + 1, 0), (2**32 - 1, 0),
                                (0, 129 if fs else 9), (0, 2**32 - 1)):
            s = State(native, flushes)
            assert not allow(s, write())
            assert not flush(s)

        # A whole partition stream and conservative redispatch consume the same
        # finite lifetime budget. Flushes neither refill it nor create a phase.
        s = State()
        for _ in range(budget // chunk):
            assert allow(s, write())
        assert s.native_blocks == budget
        assert not allow(s, write())
        assert not allow(State(budget - chunk + 1, 0), write())
        assert allow(State(budget - chunk, 0), write())
        for i in range(128 if fs else 8):
            assert flush(s, 10 if i % 2 else 16)
        assert not flush(s)
        assert not allow(s, write())
        assert not allow(State(0, 128 if fs else 8), write())

        # Filesystem preflush, journal commit, more data, repeated flush, etc.
        # Raw restoration instead closes writes at its first flush admission.
        s = State()
        assert flush(s) == bool(fs)
        assert allow(s, write())
        assert flush(s, 16)
        assert allow(s, write()) == bool(fs)
        if fs:
            assert allow(State(budget - 1, 0), write(count=1), payload=4096)
            assert not allow(State(budget, 0), write(count=1), payload=4096)
            # Every valid native starting block, including the partition tail.
            for lba in range(start, end):
                assert allow(State(), write(lba=lba, count=1), payload=4096)
        else:
            for lba in range(start, end, chunk):
                assert allow(State(), write(lba=lba))
            assert not flush(State())
            assert not flush(State(chunk, 0), passthrough=False)

        for length in (10, 16):
            for byte in range(1, length):
                c = flush_frame(length); c[byte] = 1
                assert not allow(State(chunk, 0), c, direction=3, payload=0)
            for direction in (0, 1, 2):
                assert not allow(State(chunk, 0), flush_frame(length), direction=direction, payload=0)
            for payload in (1, 4096):
                assert not allow(State(chunk, 0), flush_frame(length), direction=3, payload=payload)
            for n in (0, 6, 12, 32, 16 if length == 10 else 10):
                assert not allow(State(chunk, 0), flush_frame(length), length=n, direction=3, payload=0)
            assert not flush(State(chunk, 0), length, controller=False)
            assert not flush(State(chunk, 0), length, lun=1)
            assert not flush(State(chunk, 0), length, lbs=512)

core = (root / "drivers/ufs/core/ufshcd.c").read_text()
wrapper = re.search(r"static bool ufshcd_shiba_extent_write_allowed\(.*?\n\}", core, re.S)
assert wrapper, "The transport must invoke the new policy using actual request metadata"
body = wrapper.group()
for binding in ("shiba_ufs_controller_matches(hba->dev)", "cmd->cmnd", "cmd->cmd_len",
                "cmd->sc_data_direction", "cmd->device->lun", "cmd->device->sector_size",
                "scsi_bufflen(cmd)", "blk_rq_is_passthrough(scsi_cmd_to_rq(cmd))"):
    assert binding in body, binding
assert body.index("spin_lock_irqsave(") < body.index("shiba_ufs_extent_command_allowed(")
assert body.index("shiba_ufs_extent_command_allowed(") < body.index("spin_unlock_irqrestore(")
assert "static struct shiba_ufs_extent_state shiba_extent_state;" in core
assert not re.search(r"shiba_extent_state(?:\.\w+)?\s*=(?!=)", core), "No reset/rearm assignment"
queue = core[core.index("static enum scsi_qc_status ufshcd_queuecommand("):]
for gate in ("switch (hba->ufshcd_state)", "ufshcd_hold(hba)", "ufshcd_map_sg("):
    assert queue.index("ufshcd_shiba_extent_write_allowed(") < queue.index(gate)
assert "scsi_build_sense(cmd, 0, DATA_PROTECT, 0x27, 0);" in queue
# Execute the actual wrapper too. Only the kernel metadata/locking/logging
# adapters are modeled; this proves argument wiring, not real DMA/concurrency.
shim = """
struct device { bool matches; };
struct ufs_hba { struct device *dev; };
struct request { bool passthrough; };
struct scsi_device { u64 lun; unsigned int sector_size; };
struct scsi_cmnd {
    const unsigned char *cmnd;
    unsigned int cmd_len;
    int sc_data_direction;
    struct scsi_device *device;
    unsigned int bytes;
    struct request request;
};
static bool shiba_ufs_controller_matches(const struct device *d) { return d->matches; }
static bool blk_rq_is_passthrough(struct request *r) { return r->passthrough; }
#define scsi_cmd_to_rq(c) (&(c)->request)
#define scsi_bufflen(c) ((c)->bytes)
#define spin_lock_irqsave(lock, flags) do { (void)(lock); (flags) = 0; } while (0)
#define spin_unlock_irqrestore(lock, flags) do { (void)(lock); (void)(flags); } while (0)
#define pr_info(...) do {} while (0)
static int shiba_extent_lock;
static struct shiba_ufs_extent_state shiba_extent_state;
"""
export = """
int routed(struct shiba_ufs_extent_state *s, const unsigned char *c,
           unsigned n, int d, uint64_t lun, unsigned lbs, unsigned bytes,
           bool controller, bool passthrough) {
    struct device dev = { .matches = controller };
    struct ufs_hba hba = { .dev = &dev };
    struct scsi_device device = { .lun = lun, .sector_size = lbs };
    struct scsi_cmnd cmd = { .cmnd = c, .cmd_len = n, .sc_data_direction = d,
        .device = &device, .bytes = bytes, .request = { .passthrough = passthrough } };
    shiba_extent_state = *s; /* Reset only the modeled test fixture. */
    int result = ufshcd_shiba_extent_write_allowed(&hba, &cmd);
    *s = shiba_extent_state;
    return result;
}
"""
routed_cases = 0
with tempfile.TemporaryDirectory(prefix="shiba-ufs-extent-caller-") as tmp:
    p = Path(tmp)
    source = p / "caller.c"
    source.write_text(constants + state.group() + "\n" + function.group() + shim + body + export)
    for fs, restore in ((1, 0), (0, 1)):
        out = p / f"caller-{fs}-{restore}.so"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                        "-fsanitize=undefined", "-fno-sanitize-recover=undefined",
                        f"-DCONFIG_SHIBA_UFS_FILESYSTEM_TEST={fs}",
                        f"-DCONFIG_SHIBA_UFS_IMAGE_RESTORE_TEST={restore}", str(source), "-o", str(out)], check=True)
        lib = ctypes.CDLL(str(out))
        lib.routed.argtypes = [ctypes.POINTER(State), ctypes.POINTER(ctypes.c_ubyte), ctypes.c_uint,
                               ctypes.c_int, ctypes.c_uint64, ctypes.c_uint, ctypes.c_uint,
                               ctypes.c_bool, ctypes.c_bool]
        lib.routed.restype = ctypes.c_int
        checks = [
            (write(), 1, 0, 4096, chunk * 4096, True, bool(restore), True),
            (write(), 1, 0, 4096, chunk * 4096, True, not restore, False),
            (write(), 1, 1, 4096, chunk * 4096, True, bool(restore), False),
            (write(), 1, 0, 512, chunk * 4096, True, bool(restore), False),
            (write(), 1, 0, 4096, chunk * 4096 - 1, True, bool(restore), False),
            (write(), 2, 0, 4096, chunk * 4096, True, bool(restore), False),
            (write(), 1, 0, 4096, chunk * 4096, False, bool(restore), False),
            (write(flags=0xff), 1, 0, 4096, chunk * 4096, True, bool(restore), False),
            (flush_frame(), 3, 0, 4096, 0, True, bool(restore), True),
            (flush_frame(), 3, 0, 4096, 0, True, False, bool(fs)),
        ]
        for c, direction, lun, lbs, payload, controller, passthrough, expected in checks:
            s = State(chunk, 0)
            before = bytes(s)
            data = (ctypes.c_ubyte * len(c))(*c)
            result = bool(lib.routed(ctypes.byref(s), data, len(c), direction, lun,
                                     lbs, payload, controller, passthrough))
            assert result == expected, (fs, restore, c.hex(), direction, lun, lbs, payload,
                                        controller, passthrough, result, expected)
            if not result:
                assert bytes(s) == before
            elif direction == 1:
                assert (s.native_blocks, s.flushes) == (2 * chunk, 0)
            else:
                assert (s.native_blocks, s.flushes) == (chunk, 1)
            routed_cases += 1

print(json.dumps({"cases": cases, "actual_C_policy": True, "native_interval": [start, end],
                  "native_block_admission_limit": budget, "payload_byte_limit": budget * 4096,
                  "filesystem_flush_admissions": 128, "restore_flush_admissions": 8,
                  "restore_chunk_bytes": chunk * 4096,
                  "actual_caller_cases": routed_cases,
                  "scope": "host UBSan, modeled request metadata and static pre-DMA binding; no ARM build or phone qualification"}))
