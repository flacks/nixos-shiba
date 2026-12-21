#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the maintenance kernel transaction on a synthetic 8 KiB device."""
from pathlib import Path
import subprocess
import sys
import tempfile

tree = Path(sys.argv[1])
driver = (tree / "drivers/scsi/sd-shiba-confirm.c").read_text()
ufs = (tree / "drivers/ufs/core/ufshcd.c").read_text()
queue = ufs[ufs.index("static enum scsi_qc_status ufshcd_queuecommand("):]
# Check the maintenance denial itself. The mutually exclusive readiness
# profile also has an earlier denial for unowned RPMB LUN requests.
guard = queue[queue.index("if (shiba_ufs_data_guard_active()"):queue.index("ufshcd_map_sg(")]
assert "!shiba_slot_admit(cmd)) {" in guard
assert guard.index("!shiba_slot_admit(cmd)") < guard.index("scsi_build_sense(cmd, 0, DATA_PROTECT")
assert guard.index("scsi_build_sense(") < guard.index("scsi_done(cmd)") < guard.index("return 0;")
with tempfile.TemporaryDirectory() as tmp:
    header = Path(tmp) / "driver.h"
    header.write_text(driver[driver.index("/* LUN 3"):driver.index("struct device_attribute dev_attr_")])
    exe = Path(tmp) / "test"
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O2",
                    "-fsanitize=undefined", "-fno-sanitize-recover=all", "-I", tmp,
                    Path(__file__).with_suffix(".c"), "-o", exe], check=True)
    subprocess.run([exe], timeout=12, check=True)
