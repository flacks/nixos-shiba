#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the wired and unplugged Phosh USB retention checks on the host."""

import argparse
import os
from pathlib import Path
import re
import resource
import shlex
import subprocess
import tempfile


MODEL = Path(__file__).resolve().with_name("wlan-reference") / "phosh-unplugged-model.c"


def prepare(kernel, work):
    drivers = kernel / "drivers"
    dwc3 = (drivers / "usb/dwc3/core.c").read_text()
    client = (drivers / "soc/samsung/shiba-tcpm.c").read_text()
    policy = (drivers / "usb/typec/tcpm/tcpm.c").read_text()
    registers = (kernel / "include/linux/usb/tcpci.h").read_text()
    registers += (drivers / "usb/dwc3/core.h").read_text()
    names = (r"TCPC_POWER_STATUS_\w+|TCPC_CC_STATUS_(?:TERM|TOGGLING)|DWC3_(?:DCTL|DCTL_RUN_STOP|"
             r"DSTS|DSTS_DEVCTRLHLT|DEVTEN|GEVNTCOUNT|GEVNTCOUNT_MASK|EVENT_PENDING)")
    constants = re.findall(rf"^#define (?:{names})\b.*$", registers, re.M)
    (work / "registers.h").write_text("\n".join(constants) + "\n")

    def guarded(source, function, config, following):
        start = source.rindex("#ifdef CONFIG_SHIBA_PHOSH_" + config, 0, source.index(function))
        end = source.index(following, start)
        return source[start:end]

    (work / "drivers.h").write_text(
        guarded(dwc3, "static int dwc3_shiba_retain(", "DEVPM_TEST", "static int dwc3_plat_suspend(")
        + guarded(policy, "bool shiba_tcpm_unplugged_idle(", "WIFI_UNPLUGGED_TEST",
                  "static void tcpm_state_machine_work(")
        + guarded(client, "int shiba_tcpm_quiesce(", "NOIRQ_TEST", "MODULE_DESCRIPTION("))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path)
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    cc = shlex.split(os.environ.get("HOSTCC", "cc"))
    flags = ["-std=gnu11", "-O2", "-UNDEBUG", "-Wall", "-Wextra", "-Werror",
             "-fsanitize=undefined", "-fno-sanitize-recover=undefined"]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        prepare(args.kernel, work)
        binary = work / "model"
        for mode in ([], ["-DCONFIG_SHIBA_PHOSH_WIFI_UNPLUGGED_TEST=1"]):
            subprocess.run([*cc, *flags, *mode, "-I", work, MODEL, "-o", binary], check=True)
            subprocess.run([binary], check=True, timeout=15)
    print("Phosh USB retention passed for the wired control, three detached cycles "
          "and all 65,536 CC and power byte pairs.")


if __name__ == "__main__":
    main()
