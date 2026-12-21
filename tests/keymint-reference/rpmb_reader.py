#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the unlinked Shiba RPMB read transaction with in-memory callbacks."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import ufs_queue
import ufs_ready


def completion_fixture(fixture, kernel, core):
    """Compile only the response side of the UFS and SCSI paths."""
    ufs_queue.prepare(fixture, kernel, ready=True)
    (fixture / "ready-status.h").write_text(ufs_ready.status_header(kernel, core))
    # The Linux RPMB caller requests no residual. Flag a change to that
    # caller instead of silently testing an obsolete return convention.
    rpmb = (kernel / "drivers/ufs/core/ufs-rpmb.c").read_text()
    submit = ufs_ready.function(rpmb, "static int ufs_sec_submit(")
    assert re.search(r"return scsi_execute_cmd\([^;]+,\s*0,\s*NULL\);\s*}", submit)
    scsi = (kernel / "drivers/scsi/scsi_lib.c").read_text()
    execute = ufs_ready.function(scsi, "int scsi_execute_cmd(")
    assert re.search(r"if \(!args\)\s*args = &default_args;", execute)
    # No request allocation, retries, queue, DMA or device access.
    tail = ufs_queue.between(execute, "if (unlikely(scmd->resid_len", "\n out:")
    assert tail.endswith("ret = scmd->result;")
    device = (kernel / "include/scsi/scsi_device.h").read_text()
    args = ufs_queue.between(device, "struct scsi_exec_args {", "\n};")
    (fixture / "return-args.h").write_text(args + "\n};\n")
    (fixture / "return-tail.h").write_text(tail + "\n")
    return Path(__file__).with_name("ufs-return.c")


def build(tmp, kernel, standalone=False):
    fixture = tmp / "reader"
    headers = fixture / "linux"
    headers.mkdir(parents=True)
    core = (kernel / "drivers/ufs/core/ufshcd.c").read_text()
    extra = []
    if standalone:
        extra.append(completion_fixture(fixture, kernel, core))
    else:
        ufs_queue.response_headers(fixture, kernel)
    fields, steps = ufs_queue.owner_state(kernel, core)
    markers = ufs_queue.between(core, "static u8 shiba_ready_marker(",
                                "static void shiba_ready_log_marker(")
    (fixture / "owner.h").write_text("struct ufs_hba {\n" + fields + "};\n" + steps + markers)
    if standalone:
        # Replay the SCSI path's response-slot initialization before each short copy.
        prepare = ufs_queue.between(core, "static void ufshcd_prepare_utp_scsi_cmd_upiu(", "\n}")
        clear, = re.findall(r"^\s*memset\(lrbp->ucd_rsp_ptr, [^;]+;", prepare, re.MULTILINE)
        (fixture / "prepare.h").write_text(
            "static void prepare_response(struct utp_upiu_rsp *rsp)\n{\n"
            + clear.replace("lrbp->ucd_rsp_ptr", "rsp") + "\n}\n")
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
        Path(__file__).with_name("rpmb-reader.c"), *extra, "-o", output,
    ], check=True)
    return output


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        subprocess.run([build(Path(work), Path(sys.argv[1]), True)], timeout=10, check=True)
