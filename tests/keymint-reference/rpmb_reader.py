#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the unlinked Shiba RPMB read transaction with in-memory callbacks."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import ufs_queue


def ufs_headers(fixture, kernel):
    """Compile the kernel's response layout and lock transitions without an I/O path."""
    directory = fixture / "ufs"
    directory.mkdir()
    uapi = (kernel / "include/uapi/scsi/scsi_bsg_ufs.h").read_text()
    ufs = (kernel / "include/ufs/ufs.h").read_text()
    hci = (kernel / "include/ufs/ufshci.h").read_text()
    core = (kernel / "drivers/ufs/core/ufshcd.c").read_text()

    def structure(source, name):
        return ufs_queue.between(source, f"struct {name} {{", "\n};") + "\n};\n"

    # The host endian header defines both constants. The kernel defines
    # only the active one while declaring bitfields in the UAPI.
    header = structure(uapi, "utp_upiu_header")
    for order in ("__LITTLE_ENDIAN", "__BIG_ENDIAN"):
        header = header.replace(f"defined({order})", f"__BYTE_ORDER == {order}")
    names = ("UFS_UPIU_RPMB_WLUN", "UPIU_TRANSACTION_RESPONSE",
             "UPIU_RSP_FLAG_UNDERFLOW", "UPIU_RSP_FLAG_OVERFLOW")
    (directory / "ufs.h").write_text(
        "typedef uint8_t __u8;\n"
        + re.search(r"#define UFS_SENSE_SIZE\s+\d+", ufs)[0] + "\n"
        + "enum {\n"
        + "".join(re.search(rf"\b{name}\s*=\s*0x[0-9A-Fa-f]+,", ufs)[0] + "\n" for name in names)
        + "};\n" + header + structure(uapi, "utp_upiu_query") + structure(ufs, "utp_cmd_rsp")
        + structure(ufs, "utp_upiu_rsp"))
    (directory / "ufshci.h").write_text(
        "enum { " + re.search(r"\bOCS_SUCCESS\s*=\s*0x[0-9A-Fa-f]+", hci)[0] + " };\n")
    fields, steps = ufs_queue.owner_state(kernel, core)
    (fixture / "owner.h").write_text("struct ufs_hba {\n" + fields + "};\n" + steps)


def build(tmp, kernel, standalone=False):
    fixture = tmp / "reader"
    headers = fixture / "linux"
    headers.mkdir(parents=True)
    ufs_headers(fixture, kernel)
    # Use the kernel frame layout and operation numbers verbatim. The
    # host fixture supplies allocation, locking and byte-order helpers.
    rpmb = (kernel / "include/linux/rpmb.h").read_text()
    start = rpmb.index("struct rpmb_frame {")
    stop = rpmb.index("#if IS_ENABLED(CONFIG_RPMB)", start)
    (headers / "rpmb.h").write_text(rpmb[start:stop])
    for header in ("slab.h", "string.h", "mutex.h", "atomic.h"):
        (headers / header).touch()
    # Exercise the same sense normalization used by the kernel object.
    scsi = fixture / "scsi"
    scsi.mkdir()
    common = (kernel / "include/scsi/scsi_common.h").read_text()
    proto = (kernel / "include/scsi/scsi_proto.h").read_text()
    device = (kernel / "include/scsi/scsi_device.h").read_text()
    source = (kernel / "drivers/scsi/scsi_common.c").read_text()
    start = source.index("bool scsi_normalize_sense(")
    stop = source.index("\n}", start) + 2
    (scsi / "scsi_device.h").write_text(
        re.search(r"#define SCSI_SENSE_BUFFERSIZE\s+\d+", device)[0] + "\n")
    (scsi / "scsi_common.h").write_text(
        "enum { " + re.search(r"SAM_STAT_CHECK_CONDITION\s*=\s*0x[0-9a-f]+", proto)[0] + " };\n"
        + re.search(r"#define UNIT_ATTENTION\s+0x[0-9a-f]+", proto)[0] + "\n"
        + common[common.index("struct scsi_sense_hdr {"):common.index("extern bool scsi_normalize_sense")]
        + source[start:stop] + "\n")
    output = fixture / ("test" if standalone else "reader.o")
    subprocess.run([
        "cc", "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror", "-pthread",
        "-fsanitize=undefined", "-fno-sanitize-recover=all", "-I", fixture,
        "-I", kernel / "drivers/ufs/core", "-DREADER_TEST" if standalone else "-c",
        Path(__file__).with_name("rpmb-reader.c"), "-o", output,
    ], check=True)
    return output


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        subprocess.run([build(Path(work), Path(sys.argv[1]), True)], timeout=10, check=True)
