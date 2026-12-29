#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the unbound peripheral inventory on an isolated sysfs fixture."""
from pathlib import Path
import shutil
import subprocess
import tempfile


source = Path(__file__).resolve().parents[1] / "pkgs/kernel-ram-sleep"
init = (source / "init.c").read_text()
reader = init[init.index("static bool read_attr("):init.index("static bool write_attr(")]
program = r"""
#include <assert.h>
#include <dirent.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static int logfd = STDOUT_FILENO, step, waits;
static bool deferred;

static const char *local(const char *path)
{
    assert(!strncmp(path, "/sys/", 5));
    return path + 1;
}
static void delay(unsigned int us)
{
    assert(!step && us == 10000 && ++waits <= 200);
    if (deferred && waits == 199)
        assert(!rename("late", "sys/class/udc/11210000.usb"));
}

#define stat(p, s) stat(local(p), s)
#define lstat(p, s) lstat(local(p), s)
#define access(p, f) access(local(p), f)
#define opendir(p) opendir(local(p))
#define open(p, f) (assert((f) == O_RDONLY), open(local(p), f))
#define usleep delay
#define SHIBA_CORE_WATCHDOG 1
#define SHIBA_PINCTRL 1
#define SHIBA_UFS 1
#define SHIBA_UFS_HIBERN8 1
#define SHIBA_UFS_DEVICE_SLEEP 1
#define SHIBA_RAM_USB_UDC 1
""" + reader + r"""
#include "usb-udc.h"
int main(int argc, char **argv)
{
    deferred = argc == 2 && !strcmp(argv[1], "defer");
    for (step = 0; step <= 6; step++) {
        if (argc == 3 && step == atoi(argv[1])) {
            assert(!rename(argv[2], "old"));
            assert(!rename("replacement", argv[2]));
        }
        if (!check_udc(step)) {
            if (argc == 2 && !strcmp(argv[1], "absent"))
                assert(waits == 200);
            return 1;
        }
    }
    assert(waits == (deferred ? 199 : 0));
    return 0;
}
"""

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    probe = root / "probe"
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-fsanitize=undefined",
                    "-fno-sanitize-recover=all", "-I", source, "-x", "c", "-", "-o", probe],
                   input=program, text=True, check=True)
    bus = root / "sys/devices/platform/shiba-usb-handoff"
    drivers = root / "sys/bus/platform/drivers"
    devices = root / "sys/bus/gadget/devices"
    controllers = root / "sys/class/udc"
    phys = root / "sys/class/phy"
    dwc, link, hs = (bus / name for name in ("11210000.usb", "11100000.phy", "11110000.phy"))
    udc = dwc / "udc" / dwc.name
    gadget = dwc / "gadget.3"
    usb_link = link / "phy/phy-11100000.phy.2"
    usb_hs = hs / "phy/phy-11110000.phy.7"
    for path in (devices, controllers, phys, udc, gadget, usb_link, usb_hs, dwc / "power"):
        path.mkdir(parents=True)
    # Other PHY providers, e.g. UFS, coexist with the two USB providers.
    (phys / "phy-ufs.0").mkdir()
    aliases = {
        controllers / dwc.name: udc, udc / "device": dwc, udc / "gadget": gadget,
        devices / gadget.name: gadget, usb_link / "device": link, usb_hs / "device": hs,
        phys / usb_link.name: usb_link, phys / usb_hs.name: usb_hs,
    }
    for part, name in ((dwc, "dwc3"), (hs, "snps-eusb2-hsphy"), (link, "exynos5_usb3drd_phy")):
        driver = drivers / name
        driver.mkdir(parents=True)
        aliases[driver / part.name] = part
        aliases[part / "driver"] = driver
    for path, target in aliases.items():
        path.symlink_to(target)
    attrs = {
        udc / "state": ("not attached\n", "configured\n"),
        udc / "function": ("", "\n"),
        udc / "is_otg": ("0\n", "1\n"),
        udc / "maximum_speed": ("high-speed\n", "super-speed\n"),
        udc / "current_speed": ("UNKNOWN\n", "unknown\n"),
        dwc / "power/runtime_status": ("active\n", "suspended\n"),
        dwc / "power/control": ("on\n", "auto\n"),
    }
    for path, (value, _) in attrs.items():
        path.write_text(value)

    def run(*args, passed=0):
        result = subprocess.run([probe, *args], cwd=root, capture_output=True,
                                text=True, timeout=4)
        assert result.returncode == int(passed != 7), result
        successes = [f"<5>shiba-ram-init: udc step={i} devices=1 bound=0 active=1"
                     for i in range(passed)]
        output = result.stdout.splitlines()
        assert output[:passed] == successes, result
        if passed < 7:
            assert len(output) == passed + 1, result
            assert (output[-1] == f"<5>shiba-ram-init: UDC inventory failed step={passed}"
                    or output[-1].startswith("<5>shiba-ram-init: read mismatch /sys/")), result
        else:
            assert output == successes, result

    run(passed=7)
    (controllers / dwc.name).rename(root / "late")
    run("absent")
    run("defer", passed=7)
    for path, target in aliases.items():
        path.unlink()
        run()
        path.symlink_to(usb_hs if target == usb_link else usb_link)
        run()
        path.unlink()
        path.symlink_to(target)
    for path, (value, wrong) in attrs.items():
        path.unlink()
        run()
        for bad in (wrong, value + "x", value.rstrip("\n") or "gadget\n"):
            path.write_text(bad)
            run()
        path.write_text(value)
    for path in (controllers / "other", devices / "gadget.4", gadget / "driver",
                 usb_hs.parent / "phy-11110000.phy.8", usb_link.parent / "phy-11100000.phy.1"):
        for target in (root / "missing", udc):
            path.symlink_to(target)
            run()
            path.unlink()
    # Replace devices with fully consistent replicas at the same paths.
    # Successful steps before replacement must not mask a changed identity.
    for i, path in enumerate((dwc, link, hs, udc, usb_link, usb_hs, gadget)):
        step = i % 6 + 1
        shutil.copytree(path, root / "replacement", symlinks=True)
        run(str(step), path.relative_to(root), passed=step)
        shutil.rmtree(path)
        (root / "old").rename(path)
    run(passed=7)
print("Passed UDC discovery, PHY bindings, unbound gadget and six wake inventory checks.")
