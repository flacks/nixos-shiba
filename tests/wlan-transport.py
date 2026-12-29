#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the Shiba transport kernel helpers against host-only MSI and DMA models."""

import argparse
import os
from pathlib import Path
import re
import resource
import shlex
import shutil
import subprocess
import tempfile


MODELS = Path(__file__).resolve().with_name("wlan-reference")
DRIVERS = Path("drivers/soc/samsung")


def prepare(kernel, work, cycles, restart, preflight):
    # Keep the actual driver headers unchanged. Only their external includes
    # are empty since the models supply the relevant Linux and DWC interfaces.
    driver = work / DRIVERS
    driver.mkdir(parents=True)
    # The installed client patch stack excludes the separate MSI
    # preflight. Still require its header whenever Kconfig offers it.
    for kind in ["msi", "dma"] + (["msi-preflight"] if preflight else []):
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
    # Exercise the PM callback through the actual ops and registration guards.
    pm = host.rindex("\n#if", end, host.index("static int shiba_host_prepare(", end)) + 1
    driver = host.index("static struct platform_driver shiba_host_driver", pm)
    bind = host.rindex("\n#if", driver, host.index(".pm = &shiba_host_pm,", driver)) + 1
    finish = host.index("#endif", bind) + len("#endif")
    attrs = ""
    if cycles:
        # Keep the kernel's own guard around the idle counter. In particular
        # an awake build must expose it without any RAM options defined.
        link = re.search(r"^static ssize_t link_store\(.*?\n\}", host, re.S | re.M)
        idle = re.search(r"^#if[^\n]+\nstatic ssize_t ram_idle_show\(.*?\n\}", host, re.S | re.M)
        assert link and idle
        attrs = link[0] + "\n" + idle[0] + "\n#endif\n"
        if "static ssize_t freezer_test_store(" in host:
            guard = "#ifdef CONFIG_SHIBA_WLAN_FREEZER_TEST"
            if "CONFIG_SHIBA_RAM_WLAN_COMPARE" in host:
                gate = ("CONFIG_SHIBA_UFS_FREEZER_TEST" if "CONFIG_SHIBA_UFS_FREEZER_TEST" in host
                        else "CONFIG_SHIBA_WLAN_FREEZER_TEST")
                guard = f"#if defined({gate}) || defined(CONFIG_SHIBA_RAM_WLAN_COMPARE)"
            begin = host.rindex(guard, 0, host.index("static int shiba_freeze_tasks("))
            finish_attr = host.index("static DEVICE_ATTR_WO(freezer_test);", begin)
            attrs += host[begin:finish_attr] + "#endif\n"
            assert re.search(re.escape(guard) + r"\s+"
                             r"&dev_attr_freezer_test\.attr,\s+#endif", host[finish_attr:])
    if restart:
        idle = (kernel / DRIVERS / "shiba-ram-s2idle.c").read_text()
        count = re.search(r"^#define MAX_ATTEMPTS\s+\d+", idle, re.M)
        ready = re.search(r"^bool shiba_ram_wakes_ready\(void\).*?\n\}", idle, re.S | re.M)
        assert count and ready
        helpers = ready[0]
        if "CONFIG_SHIBA_RAM_WLAN_INTERLEAVE" in idle:
            interleave = re.search(r"^bool shiba_ram_wakes_ready\(unsigned int .*?\n\}", idle, re.S | re.M)
            assert interleave
            helpers = ("#ifdef CONFIG_SHIBA_RAM_WLAN_INTERLEAVE\n" + interleave[0]
                       + "\n#else\n" + helpers + "\n#endif")
        (work / "wakes.h").write_text(count[0] + "\n" + helpers + "\n")
    (work / "host-lifetime.h").write_text(
        host[start:end] + host[pm:driver] +
        "static const struct { const struct dev_pm_ops *pm; } registration = {\n" +
        host[bind:finish] + "\n};\n#ifdef TEST_CYCLES\n" + attrs + "#endif\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path, help="Linux source tree with the Shiba transport driver")
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    cc = shlex.split(os.environ.get("HOSTCC", "cc"))
    flags = ["-std=gnu11", "-O2", "-UNDEBUG", "-Wall", "-Wextra", "-Werror",
             "-Wno-unused-parameter", "-fsanitize=undefined", "-fno-sanitize-recover=undefined"]
    configs = (args.kernel / DRIVERS / "Kconfig").read_text().splitlines()
    ram = "config SHIBA_RAM_WLAN_TEST" in configs
    restart = "config SHIBA_RAM_WLAN_RESTART" in configs
    resources = "config SHIBA_RAM_WLAN_RESOURCES" in configs
    attach = "config SHIBA_RAM_WLAN_ATTACH" in configs
    radio = "config SHIBA_RAM_WLAN_RADIO" in configs
    awake = "config SHIBA_WLAN_AWAKE_TEST" in configs
    preflight = "config SHIBA_WLAN_MSI_PREFLIGHT" in configs
    dma_variants = [[]]
    variants = [[], ["-DCONFIG_SHIBA_WLAN_CLIENT=1"]]
    if ram:
        stop = ["-DCONFIG_SHIBA_RAM_WLAN_TEST=1"]
        variants.append(stop)
        if restart:
            retrain = stop + ["-DCONFIG_SHIBA_RAM_WLAN_RESTART=1"]
            variants.append(retrain)
            if resources:
                resource_flags = ["-DCONFIG_SHIBA_RAM_WLAN_RESOURCES=1"]
                variants.append(retrain + resource_flags)
                dma_variants.append(resource_flags)
            if attach:
                variants.append(retrain + ["-DCONFIG_SHIBA_WLAN_CLIENT=1",
                                           "-DCONFIG_SHIBA_WLAN_CLIENT_PREFLIGHT=1",
                                           "-DCONFIG_SHIBA_RAM_WLAN_ATTACH=1"])
            if radio:
                radio_flags = retrain + ["-DCONFIG_SHIBA_WLAN_CLIENT=1",
                                         "-DCONFIG_SHIBA_RAM_WLAN_RADIO=1"]
                variants.append(radio_flags)
                if "config SHIBA_RAM_WLAN_STATION" in configs:
                    station = radio_flags + ["-DCONFIG_SHIBA_RAM_WLAN_STATION=1"]
                    variants.append(station)
                    if "config SHIBA_RAM_WLAN_REPEAT" in configs:
                        repeat = station + ["-DCONFIG_SHIBA_RAM_WLAN_REPEAT=1"]
                        variants.append(repeat)
                        if "config SHIBA_RAM_WLAN_INTERLEAVE" in configs:
                            variants.append(repeat + ["-DCONFIG_SHIBA_RAM_WLAN_INTERLEAVE=1"])
                        if "config SHIBA_RAM_WLAN_COMPARE" in configs:
                            variants.append(repeat + ["-DCONFIG_SHIBA_RAM_WLAN_COMPARE=1",
                                                      "-DCONFIG_FREEZER=1"])
    if awake:
        handheld = ["-DCONFIG_SHIBA_WLAN_CLIENT=1", "-DCONFIG_SHIBA_WLAN_AWAKE_TEST=1"]
        variants.append(handheld)
        if "config SHIBA_WLAN_FREEZER_TEST" in configs:
            freezer = handheld + ["-DCONFIG_SHIBA_WLAN_FREEZER_TEST=1", "-DCONFIG_FREEZER=1"]
            if "config SHIBA_UFS_FREEZER_TEST" in configs:
                freezer.append("-DCONFIG_SHIBA_UFS_FREEZER_TEST=1")
            # The original task freezer called msleep directly.
            if "shiba_ufs_check_freeze(" in (args.kernel / "include/linux/soc/samsung/shiba-ufs.h").read_text():
                freezer.append("-DTEST_UFS_FREEZE")
            variants.append(freezer)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        prepare(args.kernel, work, ram or awake, restart, preflight)
        models = [
            *(("msi", defines) for defines in variants),
            *(("dma", defines) for defines in dma_variants),
        ]
        if preflight:
            # The kernel compares signed IRQ results with unsigned mappings.
            models.append(("msi-preflight", ["-Wno-sign-compare"]))
        for kind, extra in models:
            binary = work / kind
            source = MODELS / f"{kind}-model.c"
            subprocess.run([*cc, *flags, *extra, "-I", work, "-I", work / DRIVERS,
                            source, "-o", binary], check=True)
            subprocess.run([binary], check=True, timeout=15)


if __name__ == "__main__":
    main()
