#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the installed Phosh freezer endpoint and radio interlock on the host."""

import argparse
import os
from pathlib import Path
import re
import resource
import shlex
import subprocess
import tempfile


MODEL = Path(__file__).resolve().with_name("wlan-reference") / "phosh-freezer-model.c"


def prepare(kernel, work):
    drivers = kernel / "drivers/soc/samsung"
    kconfig = (drivers / "Kconfig").read_text()
    assert re.search(r"^config SHIBA_UFS_FREEZER_TEST\s+def_bool "
                     r"SHIBA_WLAN_FREEZER_TEST \|\| SHIBA_PHOSH_FREEZER_TEST$", kconfig, re.M)
    cycle_config = re.search(r"^config SHIBA_PHOSH_IDLE_CYCLES_TEST\n(.*?)(?=^\S)",
                             kconfig, re.M | re.S)
    assert cycle_config and re.search(r"^\s*depends on SHIBA_PHOSH_POWER_WAKE_TEST\b",
                                      cycle_config[1], re.M)
    pcie_config = re.search(r"^config SHIBA_PHOSH_THAW_PCIE_TEST\n(.*?)(?=^\S)",
                            kconfig, re.M | re.S)
    assert pcie_config and re.search(r"^\s*depends on SHIBA_PHOSH_IDLE_CYCLES_TEST && SHIBA_WLAN_MSI\b",
                                     pcie_config[1], re.M)
    wifi_config = re.search(r"^config SHIBA_PHOSH_THAW_WIFI_TEST\n(.*?)(?=^\S)",
                            kconfig, re.M | re.S)
    assert wifi_config and re.search(r"^\s*depends on SHIBA_PHOSH_THAW_PCIE_TEST\b",
                                     wifi_config[1], re.M)
    assert re.search(r"^config SHIBA_PHOSH_WIFI_RESUME_TEST\s+def_bool "
                     r"SHIBA_PHOSH_IDLE_CYCLES_TEST && SHIBA_WLAN_AWAKE_TEST$", kconfig, re.M)
    wifi_cycles = re.search(r"^config SHIBA_PHOSH_WIFI_CYCLES_TEST\n(.*?)(?=^\S)",
                            kconfig, re.M | re.S)
    assert wifi_cycles and re.search(r"^\s*bool .*\n\s*depends on SHIBA_PHOSH_WIFI_RESUME_TEST$",
                                     wifi_cycles[1], re.M)
    endurance = re.search(r"^config SHIBA_PHOSH_WIFI_ENDURANCE_TEST\n(.*?)(?=^\S)",
                          kconfig, re.M | re.S)
    assert endurance and re.search(r"^\s*bool .*\n\s*depends on SHIBA_PHOSH_WIFI_CYCLES_TEST$",
                                   endurance[1], re.M)
    awake = re.search(r"^config SHIBA_WLAN_AWAKE_TEST\n(.*?)(?=^\S)", kconfig, re.M | re.S)
    assert awake and ("depends on !SHIBA_PHOSH_FREEZER_TEST || "
                      "(SHIBA_PHOSH_IDLE_CYCLES_TEST && !SHIBA_PHOSH_THAW_PCIE_TEST)") in awake[1]
    assert re.search(r"^config SHIBA_PHOSH_FREEZER_TEST\n[^\n]*\n\s*depends on SHIBA_WLAN_CLIENT\b",
                     kconfig, re.M)
    host = (drivers / "shiba-wlan-host.h").read_text()
    phy = (drivers / "shiba-wlan-pcie-snapshot.c").read_text()
    isolated = re.search(r"^#define SHIBA_PHY_ISOLATED\s+0x[0-9a-fA-F]+$", phy, re.M)
    assert isolated
    begin = host.index("int shiba_wlan_client_begin(")
    assert re.search(r"if \(IS_ENABLED\(CONFIG_SHIBA_PHOSH_THAW_PCIE_TEST\) &&\s+"
                     r"!IS_ENABLED\(CONFIG_SHIBA_PHOSH_THAW_WIFI_TEST\)\)\s+return -EOPNOTSUPP;",
                     host[begin:host.index("if (ep->bus->ops", begin)])

    def section(start, end):
        i = host.index(start)
        return host[i:host.index(end, i) + len(end)] + "\n"

    # Keep the guards around the real members, methods and sysfs registration.
    (work / "host.h").write_text(
        isolated[0] + "\n" + section("struct shiba_host {", "\n};")
        + host[host.index("static bool shiba_host_active("):host.index("static int shiba_host_stop(")]
        + section("static int shiba_host_start(", "static DEVICE_ATTR_WO(link);"))
    (work / "freezer.h").write_text(
        section("static DEVICE_ATTR_ADMIN_RO(chip_id);", "ATTRIBUTE_GROUPS(shiba_host);"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path, help="Linux source tree with the Phosh freezer trial")
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    cc = shlex.split(os.environ.get("HOSTCC", "cc"))
    flags = ["-std=gnu11", "-O2", "-UNDEBUG", "-Wall", "-Wextra", "-Werror",
             "-Wno-unused-parameter", "-fsanitize=undefined", "-fno-sanitize-recover=undefined"]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        prepare(args.kernel, work)
        freezer = ["-DCONFIG_SHIBA_PHOSH_FREEZER_TEST=1", "-DCONFIG_SHIBA_UFS_FREEZER_TEST=1",
                   "-DCONFIG_FREEZER=1"]
        power = freezer + ["-DCONFIG_SHIBA_PHOSH_POWER_WAKE_TEST=1"]
        cycles = power + ["-DCONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST=1"]
        pcie = cycles + ["-DCONFIG_SHIBA_PHOSH_THAW_PCIE_TEST=1"]
        wifi = pcie + ["-DCONFIG_SHIBA_PHOSH_THAW_WIFI_TEST=1"]
        resume = cycles + ["-DCONFIG_SHIBA_WLAN_AWAKE_TEST=1", "-DCONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST=1"]
        wifi_cycles = resume + ["-DCONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST=1"]
        endurance = wifi_cycles + ["-DCONFIG_SHIBA_PHOSH_WIFI_ENDURANCE_TEST=1"]
        for variant in ([], freezer, power, cycles, pcie, wifi, resume, wifi_cycles, endurance):
            binary = work / "model"
            subprocess.run([*cc, *flags, *variant, "-I", work, MODEL, "-o", binary], check=True)
            subprocess.run([binary], check=True, timeout=15)


if __name__ == "__main__":
    main()
