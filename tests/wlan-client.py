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
    begin = host.index("int shiba_wlan_client_begin(")
    latch = "static bool shiba_client_released;"
    if latch in host[:begin]:
        idle += ("\n#if defined(CONFIG_SHIBA_WLAN_CLIENT_PREFLIGHT) || defined(TEST_CLIENT)\n"
                 + latch + "\n#endif\n")
    # The per-wake radio budget depends on the preceding idle-cycle limit.
    # Keep both definitions and their real profile guards when present.
    for name in ("SHIBA_PHOSH_IDLE_CYCLES", "SHIBA_RAM_LINK_CYCLES"):
        define = f"#define {name} "
        if define not in host:
            continue
        limit = host.index(define)
        start_guard = host.rindex("\n#if", 0, limit)
        idle += host[start_guard:host.index("\n#endif", limit) + len("\n#endif")]
    (work / "client-checks.h").write_text(
        "#if defined(CONFIG_SHIBA_WLAN_CLIENT_PREFLIGHT) || defined(CONFIG_SHIBA_WLAN_CLIENT)\n"
        f"{idle}\n#endif\n"
        f"#ifdef CONFIG_SHIBA_WLAN_CLIENT\n{host[begin:start]}\n#endif\n"
        f"{host[start:end]}\n"
    )
    # The first repeat kernels only diagnosed pending PME at rollback.
    return "static bool shiba_ram_ack_pme(" in host[start:end]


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
        ack_pme = prepare(driver, work)
        preflight = ["-DCONFIG_SHIBA_WLAN_CLIENT_PREFLIGHT=1"]
        variants = {"preflight": preflight, "runtime": []}
        configs = (driver / "Kconfig").read_text().splitlines()
        ram = ["-DCONFIG_SHIBA_WLAN_CLIENT=1", "-DCONFIG_SHIBA_RAM_WLAN_TEST=1",
               "-DCONFIG_SHIBA_RAM_WLAN_RESTART=1"]
        if "config SHIBA_RAM_WLAN_ATTACH" in configs:
            variants["attach"] = preflight + ram + ["-DCONFIG_SHIBA_RAM_WLAN_ATTACH=1"]
        if "config SHIBA_RAM_WLAN_RADIO" in configs:
            variants["radio"] = ram + ["-DCONFIG_SHIBA_RAM_WLAN_RADIO=1"]
            if "config SHIBA_RAM_WLAN_STATION" in configs:
                variants["station"] = variants["radio"] + ["-DCONFIG_SHIBA_RAM_WLAN_STATION=1"]
                if "config SHIBA_RAM_WLAN_REPEAT" in configs:
                    variants["repeat"] = variants["station"] + ["-DCONFIG_SHIBA_RAM_WLAN_REPEAT=1"]
                    if ack_pme:
                        variants["repeat"].append("-DTEST_ACK_PME=1")
        if "config SHIBA_WLAN_AWAKE_TEST" in configs:
            variants["awake"] = ["-DCONFIG_SHIBA_WLAN_CLIENT=1", "-DCONFIG_SHIBA_WLAN_AWAKE_TEST=1",
                                 "-DTEST_ACK_PME=1"]
            if "config SHIBA_PHOSH_WIFI_RESUME_TEST" in configs:
                variants["resume"] = variants["awake"] + [
                    "-DCONFIG_SHIBA_WLAN_MSI=1", "-DCONFIG_SHIBA_PHOSH_FREEZER_TEST=1",
                    "-DCONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST=1", "-DCONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST=1"]
                if "config SHIBA_PHOSH_WIFI_CYCLES_TEST" in configs:
                    variants["cycles"] = variants["resume"] + ["-DCONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST=1"]
                    if "config SHIBA_PHOSH_WIFI_ENDURANCE_TEST" in configs:
                        variants["endurance"] = variants["cycles"] + ["-DCONFIG_SHIBA_PHOSH_WIFI_ENDURANCE_TEST=1"]
        if "config SHIBA_PHOSH_THAW_PCIE_TEST" in configs:
            variants["client"] = ["-DCONFIG_SHIBA_WLAN_CLIENT=1", "-DCONFIG_SHIBA_WLAN_MSI=1"]
            variants["thaw"] = variants["client"] + [
                "-DCONFIG_SHIBA_PHOSH_FREEZER_TEST=1", "-DCONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST=1",
                "-DCONFIG_SHIBA_PHOSH_THAW_PCIE_TEST=1"]
            if "config SHIBA_PHOSH_THAW_WIFI_TEST" in configs:
                variants["wifi"] = variants["thaw"] + ["-DCONFIG_SHIBA_PHOSH_THAW_WIFI_TEST=1"]
        for name, profile in variants.items():
            binary = work / name
            subprocess.run([*cc, *flags, *profile, "-I", work, "-I", driver,
                            MODEL, "-o", binary], check=True)
            subprocess.run([binary], check=True, timeout=15)


if __name__ == "__main__":
    main()
