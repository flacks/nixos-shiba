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


def prepare(kernel, work, prepared):
    drivers = (prepared or kernel) / "drivers/soc/samsung"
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
    if not prepared or endurance:
        assert endurance and re.search(r"^\s*bool .*\n\s*depends on SHIBA_PHOSH_WIFI_CYCLES_TEST$",
                                       endurance[1], re.M)
    callbacks = re.search(r"^config SHIBA_PHOSH_CALLBACKS_TEST\n(.*?)(?=^\S)", kconfig, re.M | re.S)
    # The numbered parser is compiled for IDLE_CYCLES, which depends on POWER_WAKE.
    assert callbacks and re.search(r"^\s*depends on !SHIBA_PHOSH_POWER_WAKE_TEST \|\| "
                                   r"SHIBA_PHOSH_WIFI_CYCLES_TEST$", callbacks[1], re.M)
    awake = re.search(r"^config SHIBA_WLAN_AWAKE_TEST\n(.*?)(?=^\S)", kconfig, re.M | re.S)
    assert awake and ("depends on !SHIBA_PHOSH_FREEZER_TEST || "
                      "(SHIBA_PHOSH_IDLE_CYCLES_TEST && !SHIBA_PHOSH_THAW_PCIE_TEST)") in awake[1]
    assert re.search(r"^config SHIBA_PHOSH_FREEZER_TEST\n[^\n]*\n\s*depends on SHIBA_WLAN_CLIENT\b",
                     kconfig, re.M)
    host = (drivers / "shiba-wlan-host.h").read_text()
    phy = (kernel / "drivers/soc/samsung/shiba-wlan-pcie-snapshot.c").read_text()
    helpers = (kernel / "lib/string_helpers.c").read_text()
    streq = re.search(r"^bool sysfs_streq\(.*?^\}", helpers, re.M | re.S)
    assert streq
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
        isolated[0] + "\n" + streq[0] + "\n" + section("struct shiba_host {", "\n};")
        + host[host.index("static bool shiba_host_active("):host.index("static int shiba_host_stop(")]
        + section("static int shiba_host_start(", "static DEVICE_ATTR_WO(link);"))
    (work / "freezer.h").write_text(
        section("static DEVICE_ATTR_ADMIN_RO(chip_id);", "ATTRIBUTE_GROUPS(shiba_host);"))
    unplugged = "config SHIBA_PHOSH_WIFI_UNPLUGGED_TEST\n" in kconfig
    meter = "config SHIBA_PHOSH_METER_TEST\n" in kconfig
    if meter:
        assert unplugged
        assert "depends on SHIBA_PHOSH_WIFI_UNPLUGGED_TEST && SHIBA_PHOSH_CALLBACKS_TEST" in kconfig
        assert "depends on SHIBA_MAX77759_AUTO" in kconfig
    long_meter = "config SHIBA_PHOSH_METER_LONG_TEST\n" in kconfig
    if long_meter:
        assert meter and re.search(r"^config SHIBA_PHOSH_METER_LONG_TEST\n[^\n]*\n\s*"
                                   r"depends on SHIBA_PHOSH_METER_TEST && SHIBA_WDT_DIAGNOSTICS$", kconfig, re.M)
        watchdog = ((prepared or kernel) / "drivers/watchdog/s3c2410_wdt.c").read_text()
        sleep = re.search(r"^static int s3c2410wdt_zuma_sleep\(.*?^\}", watchdog, re.M | re.S)
        before = re.search(r"^int shiba_cl0_before_thaw\(void\)\n\{.*?^\}", watchdog, re.M | re.S)
        assert sleep and before
        (work / "cl0.h").write_text(sleep[0] + "\n#ifdef CONFIG_SHIBA_PHOSH_METER_LONG_TEST\n"
                                    + before[0] + "\n#endif\n")
    return bool(endurance), unplugged, meter, long_meter


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path, help="Linux source tree with the Phosh freezer trial")
    parser.add_argument("--prepared", type=Path, help="Use the Nix-prepared Kconfig, WLAN host and watchdog")
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    cc = shlex.split(os.environ.get("HOSTCC", "cc"))
    flags = ["-std=gnu11", "-O2", "-UNDEBUG", "-Wall", "-Wextra", "-Werror",
             "-Wno-unused-parameter", "-fsanitize=undefined", "-fno-sanitize-recover=undefined"]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        has_endurance, has_unplugged, has_meter, has_long = prepare(args.kernel, work, args.prepared)
        if not has_endurance:
            # The short Nix patch stack uses a literal three-round limit.
            flags.append("-DSHIBA_PHOSH_IDLE_CYCLES=3U")
        freezer = ["-DCONFIG_SHIBA_PHOSH_FREEZER_TEST=1", "-DCONFIG_SHIBA_UFS_FREEZER_TEST=1",
                   "-DCONFIG_FREEZER=1"]
        power = freezer + ["-DCONFIG_SHIBA_PHOSH_POWER_WAKE_TEST=1"]
        cycles = power + ["-DCONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST=1"]
        pcie = cycles + ["-DCONFIG_SHIBA_PHOSH_THAW_PCIE_TEST=1"]
        wifi = pcie + ["-DCONFIG_SHIBA_PHOSH_THAW_WIFI_TEST=1"]
        resume = cycles + ["-DCONFIG_SHIBA_WLAN_AWAKE_TEST=1", "-DCONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST=1"]
        wifi_cycles = resume + ["-DCONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST=1"]
        callbacks = ["-DCONFIG_SHIBA_PHOSH_CALLBACKS_TEST=1"]
        variants = [[], freezer, freezer + callbacks, power, cycles, pcie, wifi, resume,
                    wifi_cycles, wifi_cycles + callbacks]
        if has_endurance:
            variants.append(wifi_cycles + ["-DCONFIG_SHIBA_PHOSH_WIFI_ENDURANCE_TEST=1"])
        if has_unplugged:
            variants.append(wifi_cycles + callbacks + ["-DCONFIG_SHIBA_PHOSH_WIFI_UNPLUGGED_TEST=1"])
        if has_meter:
            variants.append(variants[-1] + ["-DCONFIG_SHIBA_PHOSH_METER_TEST=1"])
        if has_long:
            variants.append(variants[-1] + ["-DCONFIG_SHIBA_PHOSH_METER_LONG_TEST=1"])
            # Check the extended resume window and the original floor on the same driver.
            for variant in variants[-2:]:
                binary = work / "cl0"
                subprocess.run([*cc, *flags, *variant, "-DCONFIG_SHIBA_PHOSH_DEVPM_TEST=1",
                                "-I", work, MODEL.with_name("phosh-cl0-model.c"), "-o", binary], check=True)
                subprocess.run([binary], check=True, timeout=15)
        for variant in variants:
            binary = work / "model"
            subprocess.run([*cc, *flags, *variant, "-I", work, MODEL, "-o", binary], check=True)
            subprocess.run([binary], check=True, timeout=15)


if __name__ == "__main__":
    main()
