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
assert queue.index("!shiba_slot_admit(cmd)") < queue.index("scsi_build_sense(cmd, 0, DATA_PROTECT")
assert queue.index("scsi_build_sense(cmd, 0, DATA_PROTECT") < queue.index("ufshcd_map_sg(")
with tempfile.TemporaryDirectory() as tmp:
    header = Path(tmp) / "driver.h"
    header.write_text(driver[driver.index("/* LUN 3"):driver.index("struct device_attribute dev_attr_")])
    exe = Path(tmp) / "test"
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O2",
                    "-fsanitize=undefined", "-fno-sanitize-recover=all", "-I", tmp,
                    Path(__file__).with_suffix(".c"), "-o", exe], check=True)
    subprocess.run([exe], timeout=12, check=True)
