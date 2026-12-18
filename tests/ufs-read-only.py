"""Compile the actual SCSI guard; cover passthrough opcodes and direction errors."""
import ctypes
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
header = root / "include/linux/soc/samsung/shiba-ufs.h"
source = header.read_text() if header.exists() else ""
match = re.search(r"static inline bool shiba_ufs_scsi_read_allowed\(.*?\n\}", source, re.S)
assert match, "missing transport-level read-only guard"
constants = """
#include <stdbool.h>
#include <stdint.h>
#define DMA_BIDIRECTIONAL 0
#define DMA_TO_DEVICE 1
#define DMA_FROM_DEVICE 2
#define DMA_NONE 3
#define TEST_UNIT_READY 0x00
#define REQUEST_SENSE 0x03
#define READ_6 0x08
#define INQUIRY 0x12
#define MODE_SENSE 0x1a
#define START_STOP 0x1b
#define READ_CAPACITY 0x25
#define READ_10 0x28
#define MODE_SENSE_10 0x5a
#define READ_16 0x88
#define SERVICE_ACTION_IN_16 0x9e
#define SAI_READ_CAPACITY_16 0x10
#define REPORT_LUNS 0xa0
#define READ_12 0xa8
"""
with tempfile.TemporaryDirectory(prefix="shiba-ufs-read-only-") as d:
    p = Path(d)
    (p / "guard.c").write_text(constants + match.group() + "\nint allowed(unsigned char *c, unsigned int n, int d) { return shiba_ufs_scsi_read_allowed(c,n,d); }\n")
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                    str(p / "guard.c"), "-o", str(p / "guard.so")], check=True)
    lib = ctypes.CDLL(str(p / "guard.so"))
    lib.allowed.argtypes = [ctypes.POINTER(ctypes.c_ubyte), ctypes.c_uint, ctypes.c_int]
    lib.allowed.restype = ctypes.c_int
    cases = 0

    def check(expected, opcode, length, direction, **fields):
        global cases
        cdb = (ctypes.c_ubyte * 32)()
        cdb[0] = opcode
        for index, value in fields.items():
            cdb[int(index[1:])] = value
        assert bool(lib.allowed(cdb, length, direction)) == expected, (opcode, length, direction, fields)
        cases += 1

    reads = {0x03: 6, 0x08: 6, 0x12: 6, 0x1a: 6, 0x25: 10, 0x28: 10,
             0x5a: 10, 0x88: 16, 0xa0: 12, 0xa8: 12}
    for opcode in range(256):
        for direction in range(4):
            for length in (0, 5, 6, 10, 12, 16, 32):
                expected = (direction == 2 and reads.get(opcode) == length)
                expected |= opcode == 0x00 and direction == 3 and length == 6
                check(expected, opcode, length, direction)
    # READ CAPACITY(16) is the only permitted service action.
    for action in range(256):
        check(action == 0x10, 0x9e, 16, 2, b1=action)
    # Only the exact UFS power-mode form, without eject/start bits, may pass.
    for mode in range(256):
        check(mode in (0x10, 0x20, 0x30), 0x1b, 6, 3, b4=mode)
    for field in (1, 2, 3, 5):
        check(False, 0x1b, 6, 3, **{f"b{field}": 1, "b4": 0x10})
    for direction in (0, 1, 2):
        check(False, 0x1b, 6, direction, b4=0x10)
    # UFS RPMB uses SECURITY PROTOCOL IN and OUT, even for a read request.
    for opcode, direction in ((0xa2, 2), (0xb5, 1)):
        check(False, opcode, 12, direction, b1=0xec, b3=1, b8=2)

core = (root / "drivers/ufs/core/ufshcd.c").read_text()
queue = core[core.index("static enum scsi_qc_status ufshcd_queuecommand("):]
assert queue.index("shiba_ufs_scsi_read_allowed(") < queue.index("ufshcd_hold(hba)")
assert queue.index("scsi_build_sense(") < queue.index("ufshcd_map_sg(")
sd = (root / "drivers/scsi/sd.c").read_text()
wp = sd[sd.index("sd_read_write_protect_flag("):sd.index("static void\nsd_read_cache_type(")]
assert wp.index("shiba_ufs_data_guard_active()") < wp.index("set_disk_ro(sdkp->disk, 0)")
print(json.dumps({"cases": cases, "boundary": "actual compiled C predicate; callers statically checked; no hardware"}))
