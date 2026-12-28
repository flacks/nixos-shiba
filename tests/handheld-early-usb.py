#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the early USB policy without a handset or a live sysfs."""
from pathlib import Path
import re
import subprocess
import tempfile

source = Path("tools/shiba-handheld-usb.sh").read_text()
legacy = "7.3.0-rc7-shiba-mobile-root1"
stable = "7.3.11-shiba-mobile-root1"
assert source.count(legacy) == 1
bus = "sys/bus/i2c/devices/i2c-20"
tc = "sys/bus/i2c/devices/20-0025"
irq = "sys/kernel/irq/92"
udc = "sys/class/udc/11210000.usb"
carrier = "sys/class/net/usb0/carrier"
trial = "shiba_trial=usb-reconnect-2"
initial = "new irq=92 enabled=0 threads=0 cc=0 power=0 errors=0 faulted=0"
armed = initial.replace("new", "armed").replace("enabled=0", "enabled=1")
files = {
    "proc/cmdline": trial,
    "run/stage1-sshd/pid": "31",
    "sys/class/watchdog/watchdog0/state": "active",
    carrier: "1",
    udc + "/state": "configured",
    udc + "/current_speed": "high-speed",
    bus + "/name": "zuma-hsi2c-adapter-only",
    irq + "/hwirq": "3",
    irq + "/chip_name": "gpa8",
    irq + "/actions": "shiba-max77759-alert",
    tc + "/name": "shiba-tcpm",
    tc + "/link": initial,
    tc + "/status": "cc=0x13 power=0x0d detect=1 present=1",
    tc + "/data_path": "switch=0x09 role=0x0a bc_ctrl=0x81 bc_status=0x01",
}


def check(error=None, *, probe=False, arm=False, release=legacy, running=legacy, **overrides):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name, value in {**files, **overrides}.items():
            path = root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text(value + "\n")
        # Model synchronous driver probe and arm callbacks at the two sysfs writes.
        (root / tc).rename(root / "device")
        cmd = re.sub(r"/(sys|proc|run|dev)/", r"./\1/", source.replace(legacy, release))
        cmd = cmd.replace("$(uname -r)", running)
        cmd = cmd.replace('>"$bus/new_device"', '>"$bus/new_device" && mv device "$tc"')
        if not error:
            cmd = cmd.replace('>"$tc/arm"', '>"$tc/arm" && echo "' + armed + '" >"$tc/link"')
        result = subprocess.run(["sh", "-s", "--", "early"], input=cmd, cwd=root,
                                text=True, capture_output=True, timeout=5)
        assert (root / bus / "new_device").exists() == probe, result
        assert (root / tc / "arm").exists() == arm, result
        if probe:
            assert (root / bus / "new_device").read_text() == "shiba-tcpm 0x25\n"
        if arm:
            assert (root / tc / "arm").read_text() == "arm\n"
        if error:
            assert result.returncode and result.stderr.endswith("failed at " + error + "\n"), result
        else:
            assert result.returncode == 0 and result.stdout.endswith(armed + "\n"), result


for expected, other in ((legacy, stable), (stable, legacy)):
    check(probe=True, arm=True, release=expected, running=expected)
    check("kernel release", release=expected, running=other)
check(probe=True, arm=True, **{tc + "/status": "cc=0x1c power=0x0d detect=1 present=1"})
check("inherited sink", probe=True, **{tc + "/status": "cc=0x1f power=0x0d detect=1 present=1"})
check("trial", **{"proc/cmdline": "shiba_trial=usb-reconnect-1"})
check("trial", **{"proc/cmdline": trial + " " + trial})
check("locked stage 1", **{"dev/mapper/mobile-root": "open"})
check("locked stage 1", **{"sys/class/block/dm-0": "open"})
check("no host", **{carrier: "0", udc + "/state": "not attached"})
check("carrier timeout", **{carrier: "0"})
check("USB speed", **{udc + "/current_speed": "full-speed"})
check("IRQ bank", probe=True, **{irq + "/chip_name": "gpa7"})
check("inactive port", probe=True, **{tc + "/link": armed})
check("inherited sink", probe=True, **{tc + "/status": "cc=0x13 power=0x00 detect=0 present=0"})
check("inherited USB data path", probe=True, **{tc + "/data_path": "switch=0x00"})
check("armed port", probe=True, arm=True)
print("Early USB release binding, activation, refusal paths and readback verified")
