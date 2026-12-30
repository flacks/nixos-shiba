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
    host = (drivers / "shiba-wlan-host.h").read_text()
    phy = (drivers / "shiba-wlan-pcie-snapshot.c").read_text()
    isolated = re.search(r"^#define SHIBA_PHY_ISOLATED\s+0x[0-9a-fA-F]+$", phy, re.M)
    assert isolated

    def section(start, end):
        i = host.index(start)
        return host[i:host.index(end, i) + len(end)] + "\n"

    # Keep the guards around the real members, methods and sysfs registration.
    (work / "host.h").write_text(
        isolated[0] + "\n" + section("struct shiba_host {", "\n};")
        + section("static bool shiba_host_active(", "\n}")
        + section("static int shiba_host_start(", "\n}")
        + section("static ssize_t link_store(", "static DEVICE_ATTR_WO(link);"))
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
        for variant in ([], freezer, power, power + ["-DCONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST=1"]):
            binary = work / "model"
            subprocess.run([*cc, *flags, *variant, "-I", work, MODEL, "-o", binary], check=True)
            subprocess.run([binary], check=True, timeout=15)


if __name__ == "__main__":
    main()
