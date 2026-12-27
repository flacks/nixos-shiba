#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the Shiba transport kernel helpers against host-only MSI and DMA models."""

import argparse
import os
from pathlib import Path
import resource
import shlex
import shutil
import subprocess
import tempfile


MODELS = Path(__file__).resolve().with_name("wlan-reference")
DRIVERS = Path("drivers/soc/samsung")


def prepare(kernel, work):
    # Keep the actual driver headers unchanged. Only their external includes
    # are empty since the models supply the relevant Linux and DWC interfaces.
    driver = work / DRIVERS
    driver.mkdir(parents=True)
    for kind in ("msi", "dma", "msi-preflight"):
        name = f"shiba-wlan-{kind}.h"
        shutil.copyfile(kernel / DRIVERS / name, driver / name)
    for name in ("bitmap", "dma-map-ops", "dma-mapping", "interrupt", "io",
                 "irqdomain", "of", "platform_device"):
        path = work / "linux" / f"{name}.h"
        path.parent.mkdir(exist_ok=True)
        path.touch()
    dwc = work / "drivers/pci/controller/dwc/pcie-designware.h"
    dwc.parent.mkdir(parents=True)
    dwc.touch()

    # Include the real start/stop path. The MSI model stubs link power,
    # enumeration and PCI removal so it can assert the order of teardown.
    host = (kernel / DRIVERS / "shiba-wlan-host.h").read_text()
    start = host.index("static bool shiba_host_active(")
    end = host.index("static ssize_t link_store(", start)
    # Exercise the client PM callback through the driver's actual ops table.
    pm = host.index("#ifdef CONFIG_SHIBA_WLAN_CLIENT\nstatic int shiba_host_prepare(", end)
    driver = host.index("static struct platform_driver shiba_host_driver", pm)
    (work / "host-lifetime.h").write_text(host[start:end] + host[pm:driver])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path, help="Linux source tree with the Shiba transport driver")
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    cc = shlex.split(os.environ.get("HOSTCC", "cc"))
    flags = ["-std=gnu11", "-O2", "-UNDEBUG", "-Wall", "-Wextra", "-Werror",
             "-Wno-unused-parameter", "-fsanitize=undefined", "-fno-sanitize-recover=undefined"]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        prepare(args.kernel, work)
        for kind, extra in (
            ("msi", []),
            ("msi", ["-DCONFIG_SHIBA_WLAN_CLIENT=1"]),
            ("dma", []),
            # The kernel compares signed IRQ results with unsigned mappings.
            ("msi-preflight", ["-Wno-sign-compare"]),
        ):
            binary = work / kind
            source = MODELS / f"{kind}-model.c"
            subprocess.run([*cc, *flags, *extra, "-I", work, "-I", work / DRIVERS,
                            source, "-o", binary], check=True)
            subprocess.run([binary], check=True, timeout=15)


if __name__ == "__main__":
    main()
