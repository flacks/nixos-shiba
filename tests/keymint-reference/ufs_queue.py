#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Build the handheld UFS admission path on the host, ending before controller I/O."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1] / "pkgs/kernel-handheld/config"
REQUIRED = {"SHIBA_UFS_HANDOFF", "SHIBA_UFS_ROOT_WRITE", "SCSI_UFSHCD"}
DISABLED = {
    "MODULES", "CHR_DEV_SG", "BLK_DEV_BSG", "BLK_DEV_BSGLIB", "SCSI_UFS_BSG", "RPMB",
    "SHIBA_SLOT_CONFIRM", "SHIBA_UFS_GPT_ROLLBACK_TEST", "SHIBA_UFS_TRUSTY_READ",
    "SHIBA_UFS_PREFIX_WRITE_TEST", "SHIBA_UFS_BLOCK_WRITE_TEST", "SHIBA_UFS_FILESYSTEM_TEST",
    "SHIBA_UFS_IMAGE_RESTORE_TEST", "SHIBA_UFS_GPT_TEST", "SHIBA_UFS_GPT_REPAIR_TEST",
}


def profile(text):
    values = {}
    for line in text.splitlines():
        active = re.fullmatch(r"CONFIG_(\w+)=(.*)", line)
        inactive = re.fullmatch(r"# CONFIG_(\w+) is not set", line)
        if not (active or inactive):
            continue
        name, value = active.groups() if active else (inactive[1], "n")
        if name in values:
            raise ValueError(f"repeated CONFIG_{name}")
        values[name] = value
    for name in sorted(REQUIRED | DISABLED):
        if values.get(name, "n") != ("y" if name in REQUIRED else "n"):
            raise ValueError(f"unexpected CONFIG_{name} for handheld queue test")
    return "".join(f"#define CONFIG_{name} 1\n" for name in sorted(values)
                   if values[name] in ("y", "m"))


def between(text, start, stop):
    pos = text.index(start)
    return text[pos:text.index(stop, pos)]


def structure(source, name):
    # The host defines both endian constants, the kernel only the active one.
    decl = between(source, f"struct {name} {{", "\n};") + "\n};\n"
    for order in ("__LITTLE_ENDIAN", "__BIG_ENDIAN"):
        decl = decl.replace(f"defined({order})", f"__BYTE_ORDER == {order}")
    return decl


def response_headers(fixture, kernel):
    """Compile the kernel's response layout without an I/O path."""
    directory = fixture / "ufs"
    directory.mkdir()
    uapi = (kernel / "include/uapi/scsi/scsi_bsg_ufs.h").read_text()
    ufs = (kernel / "include/ufs/ufs.h").read_text()
    hci = (kernel / "include/ufs/ufshci.h").read_text()

    header = structure(uapi, "utp_upiu_header")
    names = ("UFS_UPIU_RPMB_WLUN", "UPIU_RSP_FLAG_UNDERFLOW", "UPIU_RSP_FLAG_OVERFLOW")
    (directory / "ufs.h").write_text(
        "#pragma once\ntypedef uint8_t __u8;\n"
        + re.search(r"#define UFS_SENSE_SIZE\s+\d+", ufs)[0] + "\n"
        + between(ufs, "enum upiu_response_transaction {", "\n};") + "\n};\n"
        + "enum {\n"
        + "".join(re.search(rf"\b{name}\s*=\s*0x[0-9A-Fa-f]+,", ufs)[0] + "\n" for name in names)
        + "};\n" + header + structure(uapi, "utp_upiu_query") + structure(ufs, "utp_cmd_rsp")
        + structure(ufs, "utp_upiu_rsp"))
    host = (kernel / "include/ufs/ufshcd.h").read_text()
    (directory / "ufshci.h").write_text(
        "typedef uint16_t __le16;\ntypedef uint32_t __le32;\ntypedef uint64_t __le64;\n"
        + between(hci, "enum utp_ocs {", "\n};") + "\n};\n"
        + "enum {\n" + re.search(r"\bMASK_OCS\s*=\s*0x[0-9A-Fa-f]+,", hci)[0] + "\n"
        + re.search(r"\bALIGNED_UPIU_SIZE\s*=\s*\d+,", hci)[0] + "\n"
        + re.search(r"\bUFSHCD_QUIRK_PRDT_BYTE_GRAN\s*=\s*1 << \d+,", host)[0] + "\n};\n"
        + structure(hci, "request_desc_header") + structure(hci, "utp_transfer_req_desc")
        + structure(hci, "cq_entry"))


def owner_state(kernel, core):
    """Use the same adapter state and transitions for the queue and memory reader."""
    host = (kernel / "include/ufs/ufshcd.h").read_text()
    fields = between(host, "#if IS_ENABLED(CONFIG_SHIBA_UFS_READY_TEST)\n\tstruct {",
                     "#endif").split("\n", 1)[1]
    steps = (between(core, "enum shiba_ready_phase {", "static void shiba_ready_revoke(")
             + between(core, "static void shiba_ready_revoke(", "\n}") + "\n}\n"
             + between(core, "static bool shiba_ready_change(", "static bool shiba_ready_admit("))
    return fields, steps


def sense_key(kernel, name):
    """Extract the selected kernel's sense key from either header layout."""
    headers = kernel / "include/scsi"
    proto = (headers / "scsi_proto.h").read_text()
    if "#include <scsi/scsi_sense.h>" in proto:
        text = between((headers / "scsi_sense.h").read_text(), "enum scsi_sense_key {", "\n};")
        values = re.findall(rf"^\s*{name}\s*=\s*(0x[0-9a-fA-F]+),", text, re.M)
    else:
        values = re.findall(rf"^#define\s+{name}\s+(0x[0-9a-fA-F]+)\b", proto, re.M)
    value, = values
    return f"#define {name} {value}\n"


def prepare(tmp, kernel, config=BASE, *, ready=False, adapter=False):
    policy = (kernel / "include/linux/soc/samsung/shiba-ufs.h").read_text()
    core = (kernel / "drivers/ufs/core/ufshcd.c").read_text()
    scsi = (kernel / "include/scsi/scsi_proto.h").read_text()
    dma = (kernel / "include/linux/dma-direction.h").read_text()
    opcodes = """
        TEST_UNIT_READY REQUEST_SENSE READ_6 INQUIRY MODE_SENSE START_STOP READ_CAPACITY
        READ_10 WRITE_10 MODE_SENSE_10 READ_12 READ_16 WRITE_16 REPORT_LUNS SERVICE_ACTION_IN_16
        SAI_READ_CAPACITY_16 SYNCHRONIZE_CACHE SYNCHRONIZE_CACHE_16 SECURITY_PROTOCOL_OUT
        SECURITY_PROTOCOL_IN
    """
    definitions = "".join(re.search(rf"^#define\s+{name}\s+0x[0-9A-Fa-f]+\b", scsi, re.M)[0] + "\n"
                          for name in opcodes.split())
    definitions += sense_key(kernel, "DATA_PROTECT")
    entry = core.index("static enum scsi_qc_status ufshcd_queuecommand(")
    queue = core[entry:core.index("\n}", entry)]
    cutoff = queue.index("switch (hba->ufshcd_state)")
    assert queue.index("scsi_done(cmd)") < cutoff < queue.index("ufshcd_hold(hba)")
    assert cutoff < queue.index("ufshcd_map_sg(")
    options = profile(config.read_text())
    if ready and "#define CONFIG_SHIBA_UFS_READY_TEST " not in options:
        options += "#define CONFIG_SHIBA_UFS_READY_TEST 1\n"
    if adapter:
        assert "#define CONFIG_SHIBA_UFS_READY_TEST " not in options
        options += "#define CONFIG_SHIBA_UFS_TRUSTY_READ 1\n"
    owner = ""
    fields = ""
    if adapter or "#define CONFIG_SHIBA_UFS_READY_TEST " in options:
        response_headers(tmp, kernel)
        private = (kernel / "drivers/ufs/core/ufshcd-priv.h").read_text()
        scsi_lun = (kernel / "include/scsi/scsi.h").read_text()
        owner = (
            between(scsi_lun, "static inline int scsi_is_wlun(", "\n}") + "\n}\n"
            + between(private, "static inline u8 ufshcd_scsi_to_upiu_lun(", "\n}") + "\n}\n"
            + between(core, "static inline u16 ufshcd_upiu_wlun_to_scsi_wlun(", "\n}") + "\n}\n"
        )
        if adapter:
            host = (kernel / "include/ufs/ufshcd.h").read_text()
            fields = between(host, "#if IS_ENABLED(CONFIG_SHIBA_UFS_TRUSTY_READ)\n\tstruct {",
                             "#endif").split("\n", 1)[1]
            owner += '#include "shiba-rpmb-ufs.h"\n'
            assert queue.index("!shiba_ufs_rpmb_admit(") < cutoff
            assert queue.index("shiba_ufs_rpmb_prepare(") < queue.index("ufshcd_map_sg(")
        else:
            fields, steps = owner_state(kernel, core)
            owner += steps + between(core, "static bool shiba_ready_admit(", "\n}") + "\n}\n"
            assert queue.index("!shiba_ready_admit(hba, cmd)") < queue.index("shiba_ufs_data_guard_active()")
    (tmp / "queue-config.h").write_text(options)
    (tmp / "queue-fields.h").write_text(fields)
    # Both the flake input and the handheld worktree are supported. The
    # latter includes the slot hook, disabled on every non-maintenance boot.
    (tmp / "queue-ops.h").write_text(
        definitions
        + between(dma, "enum dma_data_direction {", "static inline int valid_dma_direction")
        + between(policy, "static inline bool shiba_ufs_data_guard_active(",
                  "#if IS_ENABLED(CONFIG_SHIBA_UFS_GPT_TEST)")
        + between(policy, "static inline bool shiba_ufs_scsi_read_allowed(",
                  "/*\n * Optional raw-SCSI experiment")
        + owner
        + core[core.index("#if IS_ENABLED(CONFIG_SHIBA_UFS_PREFIX_WRITE_TEST)"):entry]
        + queue[:cutoff] + "return REACHED_CONTROLLER;\n}\n"
    )
    return HERE / "ufs-queue.c"


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit("usage: ufs_queue.py linux-shiba-tree [normalized-config]")
    config = Path(sys.argv[2]) if len(sys.argv) == 3 else BASE
    text = config.read_text()
    profile(text)
    for name in REQUIRED | DISABLED:
        for value in ("n", "m") if name in REQUIRED else ("y", "m"):
            changed = re.sub(rf"^(?:# )?CONFIG_{name}(?:=.*| is not set)$", "", text, flags=re.M)
            try:
                profile(changed + f"\nCONFIG_{name}={value}\n")
            except ValueError as error:
                assert str(error).startswith(f"unexpected CONFIG_{name} ")
            else:
                raise AssertionError(name)
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        unit = prepare(tmp, Path(sys.argv[1]), config)
        subprocess.run(["cc", "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror",
                        "-Wno-unused-parameter", "-fsanitize=undefined", "-fno-sanitize-recover=all",
                        "-I", tmp, "-pthread", "-DQUEUE_STANDALONE", unit, "-o", tmp / "queue"], check=True)
        subprocess.run([tmp / "queue"], timeout=5, check=True)
