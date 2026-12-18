#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the real fixed-sink IRQ and handoff code with a simulated TCPC."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

kernel = Path(sys.argv[1])
src = (kernel / "drivers/soc/samsung/shiba-tcpm.c").read_text()
dwc = (kernel / "drivers/usb/dwc3/core.c").read_text()
tcpci = (kernel / "include/linux/usb/tcpci.h").read_text()


def section(text, start, end):
    i = text.index(start)
    return text[i:text.index(end, i)]


body = (section(src, "#define SHIBA_VENDOR_TOP", "static int shiba_usb_read")
        + section(src, "/* These are the configuration", "/* The disabled stock node")
        + section(src, "static ssize_t arm_store", "static DEVICE_ATTR_WO(arm)")
        + section(dwc, "static int dwc3_handoff_set_role", "static int dwc3_probe("))
registers = "".join(re.search(r"^#define " + name + r"\s+.*\n", tcpci, re.M)[0]
                    for name in sorted(set(re.findall(r"\bTCPC_[A-Z0-9_]+", body))))
with tempfile.TemporaryDirectory() as tmp:
    (Path(tmp) / "handoff.h").write_text(registers + body)
    exe = Path(tmp) / "handoff"
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter",
                    "-Wno-sign-compare", "-fsanitize=undefined", "-fno-sanitize-recover=all", "-I", tmp,
                    Path(__file__).with_suffix(".c"), "-o", exe], check=True)
    subprocess.run([exe], check=True, timeout=8)
