#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run Shiba RPMB transactions and the UFS adapter against memory fixtures."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import ufs_queue
import ufs_ready


def block_fixture(fixture, kernel):
    """Use Linux's alignment decision, bounce allocation and completion copy."""
    limits = (kernel / "include/linux/blkdev.h").read_text()
    mapping = (kernel / "block/blk-map.c").read_text()
    (fixture / "block-map.h").write_text(
        ufs_ready.function(limits, "static inline unsigned int\nblk_lim_dma_alignment_and_pad(")
        + ufs_ready.function(limits, "static inline bool blk_rq_aligned(")
        + ufs_ready.function(mapping, "static void bio_copy_kern_endio(")
        + ufs_ready.function(mapping, "static void bio_copy_kern_endio_read(")
        + ufs_ready.function(mapping, "static struct bio *bio_copy_kern(")
        + ufs_ready.function(mapping, "int blk_rq_map_kern("))


def completion_fixture(fixture, kernel, core):
    """Compile the guarded UFS queue and both response paths."""
    ufs_queue.prepare(fixture, kernel, adapter=True)
    block_fixture(fixture, kernel)
    (fixture / "ready-status.h").write_text(ufs_ready.status_header(kernel, core))
    for path in ("linux/blk-mq.h", "linux/soc/samsung/shiba-ufs.h", "linux/unaligned.h",
                 "scsi/scsi.h", "ufs/ufshcd.h"):
        (fixture / path).parent.mkdir(parents=True, exist_ok=True)
        (fixture / path).touch()
    header = (kernel / "include/scsi/scsi_cmnd.h").read_text()
    (fixture / "scsi/scsi_cmnd.h").write_text(
        ufs_ready.function(header, "static inline unsigned int scsi_get_resid("))
    completion = ufs_queue.between(core, "cmd->result = ufshcd_transfer_rsp_status(",
                                   "ufshcd_release_scsi_cmd(")
    assert "shiba_ufs_rpmb_complete(hba, cmd, ufshcd_get_tr_ocs(lrbp, cqe));" in completion
    (fixture / "adapter-completion.h").write_text(completion)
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


def storage_headers(fixture, kernel):
    """Use the same message decoder and RPMB types on both sides of the bridge."""
    headers = fixture / "linux"
    headers.mkdir(exist_ok=True)
    ipc = (kernel / "drivers/trusty/trusty-ipc.c").read_text()
    (fixture / "tipc-header.h").write_text(
        ufs_queue.between(ipc, "struct tipc_msg_hdr {", "enum tipc_ctrl_msg_types"))
    (fixture / "ufs").mkdir(exist_ok=True)
    (fixture / "ufs/shiba-rpmb.h").write_bytes((kernel / "include/ufs/shiba-rpmb.h").read_bytes())
    rpmb = (kernel / "include/linux/rpmb.h").read_text()
    start = rpmb.index("struct rpmb_frame {")
    stop = rpmb.index("#if IS_ENABLED(CONFIG_RPMB)", start)
    (headers / "rpmb.h").write_text(rpmb[start:stop])
    for header in ("build_bug.h", "stddef.h", "string.h", "unaligned.h"):
        (headers / header).touch()


def build(tmp, kernel, standalone=False, counter=False, third=False, last=False, pair=False, walk=False, open_probe=False, missing=False, fallback=False, ready=False, generate=False, follow=False):
    fixture = tmp / "reader"
    headers = fixture / "linux"
    headers.mkdir(parents=True)
    core = (kernel / "drivers/ufs/core/ufshcd.c").read_text()
    adapter = completion_fixture(fixture, kernel, core)
    fields, steps = ufs_queue.owner_state(kernel, core)
    markers = ufs_ready.marker(kernel) + ufs_ready.function(core, "static void shiba_ready_init_response(")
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
    storage_headers(fixture, kernel)
    for header in ("slab.h", "mutex.h", "atomic.h", "highmem.h", "capability.h"):
        (headers / header).touch()
    # Exercise the same sense normalization used by the kernel object.
    scsi = fixture / "scsi"
    scsi.mkdir(exist_ok=True)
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
        + ufs_queue.sense_key(kernel, "UNIT_ATTENTION")
        + ufs_queue.structure(common, "scsi_sense_hdr")
        + ufs_ready.function(common, "static inline bool scsi_sense_valid(")
        + source[start:stop] + "\n")
    flags = [
        "cc", "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror", "-pthread",
        "-fsanitize=undefined", "-fno-sanitize-recover=all", "-I", fixture,
        "-I", kernel / "drivers/ufs/core", "-I", kernel / "drivers/trusty",
    ]
    reader = Path(__file__).with_name("rpmb-reader.c")
    if standalone:
        output = fixture / "test"
        if counter or third or last or pair or walk or open_probe or missing or fallback or ready or generate or follow:
            flags.append("-DCONFIG_SHIBA_STORAGE_COUNTER_TEST=1")
        if third or last or pair or walk or open_probe or missing or fallback or ready or generate or follow:
            flags.append("-DCONFIG_SHIBA_STORAGE_THIRD_TEST=1")
        if last or pair or walk or open_probe or missing or fallback or ready or generate or follow:
            flags.append("-DCONFIG_SHIBA_STORAGE_LAST_TEST=1")
        if pair or walk or open_probe or missing or fallback or ready or generate or follow:
            flags.append("-DCONFIG_SHIBA_STORAGE_PAIR_TEST=1")
        if walk or open_probe or missing or fallback or ready or generate or follow:
            flags.append("-DCONFIG_SHIBA_STORAGE_WALK_TEST=1")
        if open_probe or missing or fallback or ready or generate or follow:
            flags.append("-DCONFIG_SHIBA_STORAGE_OPEN_TEST=1")
        if follow:
            flags.append("-DCONFIG_SHIBA_STORAGE_FOLLOW_TEST=1")
        if generate or follow:
            flags.append("-DCONFIG_SHIBA_STORAGE_GENERATE_TEST=1")
        if ready or generate or follow:
            flags.append("-DCONFIG_SHIBA_STORAGE_READY_TEST=1")
        if fallback or ready or generate or follow:
            flags.append("-DCONFIG_SHIBA_STORAGE_FALLBACK_TEST=1")
        if missing or fallback or ready or generate or follow:
            flags.append("-DCONFIG_SHIBA_STORAGE_MISSING_TEST=1")
        subprocess.run([*flags, "-DREADER_TEST", reader, adapter, "-o", output], check=True)
        return output
    objects = []
    for source in (reader, adapter):
        obj = fixture / (source.stem + ".o")
        subprocess.run([*flags, "-c", source, "-o", obj], check=True)
        objects.append(obj)
    return objects


if __name__ == "__main__":
    for options in (tuple(i < j for i in range(11)) for j in range(12)):
        with tempfile.TemporaryDirectory() as work:
            binary = build(Path(work), Path(sys.argv[1]), True, *options)
            subprocess.run([binary], timeout=10, check=True)
