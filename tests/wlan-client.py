#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Test Shiba's PCI client, release and DMA drain policies without hardware."""

import argparse
import os
from pathlib import Path
import resource
import shlex
import subprocess
import tempfile


MODEL = Path(__file__).resolve().with_name("wlan-reference") / "client-model.c"


def prepare(driver, work):
    # The model includes the complete runtime and quiesce headers. Pull only
    # the client verification helpers from the larger host and DMA headers.
    dma = (driver / "shiba-wlan-dma.h").read_text()
    start = dma.index("static bool shiba_dma_idle(")
    end = dma.index("\n}", start) + 2
    idle = dma[start:end]
    host = (driver / "shiba-wlan-host.h").read_text()
    start = host.index("void shiba_wlan_client_block_irq(")
    end = host.index("\n}", host.index("void shiba_wlan_client_end(", start)) + 2
    (work / "client-checks.h").write_text(
        f"#ifdef CONFIG_SHIBA_WLAN_CLIENT_PREFLIGHT\n{idle}\n#endif\n\n{host[start:end]}\n"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path, help="Linux source tree with Shiba WLAN client support")
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    cc = shlex.split(os.environ.get("HOSTCC", "cc"))
    flags = ["-std=gnu11", "-O2", "-UNDEBUG", "-Wall", "-Wextra", "-Werror",
             "-Wno-unused-parameter", "-fsanitize=undefined", "-fno-sanitize-recover=undefined"]
    driver = args.kernel / "drivers/soc/samsung"
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        prepare(driver, work)
        for preflight in (1, 0):
            binary = work / ("preflight" if preflight else "runtime")
            profile = ["-DCONFIG_SHIBA_WLAN_CLIENT_PREFLIGHT=1"] if preflight else []
            subprocess.run([*cc, *flags, *profile, "-I", work, "-I", driver,
                            MODEL, "-o", binary], check=True)
            subprocess.run([binary], check=True, timeout=15)


if __name__ == "__main__":
    main()
