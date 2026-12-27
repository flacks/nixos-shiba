#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the real RAM init provider check on a temporary sysfs model."""
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile


root = Path(__file__).resolve().parents[1]
helper = root / "tools/shiba-ram-pins.py"
header = root / "pkgs/kernel-ram-sleep"
main = """
#include <stdbool.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

static int logfd = STDERR_FILENO;
#include "pinctrl.h"

int main(int argc, char **argv)
{
    return argc == 2 && check_pins(argv[1], 0) ? 0 : 1;
}
"""

with tempfile.TemporaryDirectory() as folder:
    work = Path(folder)
    driver = work / "samsung-pinctrl"
    driver.mkdir()
    (work / "pin-map.inc").write_bytes(subprocess.check_output([sys.executable, "-IB", helper]))
    exe = work / "check-pins"
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-fsanitize=undefined",
                    "-fno-sanitize-recover=all", "-I", header, "-I", work,
                    "-x", "c", "-", "-o", exe], input=main, text=True, check=True)

    def check(success):
        result = subprocess.run([exe, driver], capture_output=True)
        assert result.returncode == (0 if success else 1), result.stderr
        assert (b"controllers=13 banks=56" if success else b"bad provider") in result.stderr

    links = []
    for device, banks in runpy.run_path(str(helper))["providers"]().items():
        controller = work / device
        controller.mkdir()
        (driver / device).symlink_to(controller)
        tree = work / ("node-" + device)
        tree.mkdir()
        (controller / "of_node").symlink_to(tree)
        # The order of device creation and dynamic GPIO numbers may change.
        for name in reversed(banks):
            bank = tree / name
            bank.mkdir()
            chip = controller / f"gpiochip{200 - len(links)}"
            chip.mkdir()
            link = chip / "of_node"
            link.symlink_to(bank)
            links.append(link)

    check(True)
    first, other, last = links[0], links[1], links[-1]
    original = first.resolve()
    first.unlink()
    check(False)
    for wrong in (other.resolve(), last.resolve(), work / "missing"):
        first.symlink_to(wrong)
        check(False)
        first.unlink()
    first.symlink_to(original)
    extra = first.parent.parent / "gpiochip999"
    extra.mkdir()
    (extra / "of_node").symlink_to(original)
    check(False)
    extra.rename(extra.with_name("unrelated"))
    check(True)
    (driver / "extra.pinctrl").mkdir()
    check(False)
    (driver / "extra.pinctrl").rmdir()
    (driver / "154d0000.pinctrl").unlink()
    check(False)
print("Provider inventory passed with reordered GPIO banks and rejected seven broken layouts.")
