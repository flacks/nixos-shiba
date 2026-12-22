#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Wait for the pinned developer Pixel in fastboot and USB boot once."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time

from shiba_ufs_fastboot import _variable, run
from shiba_ufs_filesystem_host import sealed_asset

REQUIRED = {"product": "shiba", "is-userspace": "no", "current-slot": "a",
            "unlocked": "yes", "slot-successful:a": "yes", "slot-unbootable:a": "no",
            "snapshot-update-status": "none"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def transfer(directory, fd, binding, runner, *, wait=120):
    port = Path("/sys/bus/usb/devices") / binding["usb_port"] / "serial"
    deadline = time.monotonic() + wait

    def connected():
        try:
            serial = port.read_text().strip()
        except FileNotFoundError:
            return None
        if not re.fullmatch(r"3[A-Za-z0-9]{5,63}", serial):
            return None
        if hashlib.sha256(serial.encode()).hexdigest() != binding["serial_sha256"]:
            return None
        devices = runner(["fastboot", "devices"], timeout=6)
        entries = [line.split() for line in devices.stdout.splitlines()]
        if devices.returncode or entries.count([serial.encode(), b"fastboot"]) != 1:
            return None
        return serial

    while True:
        serial = connected()
        if serial:
            break
        require(time.monotonic() < deadline, "Timed out waiting for the pinned Pixel in fastboot")
        time.sleep(0.5)
    expected = dict(REQUIRED, **{"version-bootloader": binding["version-bootloader"]})
    for _ in range(2):
        for key, value in expected.items():
            require(_variable(serial, key, runner) == value, "Unexpected fastboot state for " + key)
        require(connected() == serial, "Pixel endpoint changed")
    with tempfile.NamedTemporaryFile(prefix="usb-boot-", dir=directory, delete=False) as record:
        record.write(b"Requested one USB boot\n")
        record.flush()
        os.fsync(record.fileno())
        result = runner(["fastboot", "-s", serial, "boot", "/proc/self/fd/" + str(fd)],
                        timeout=50, pass_fds=(fd,))
        output = result.stdout + result.stderr
        require(not result.returncode and b"OKAY" in output and b"FAILED" not in output,
                "USB boot failed or ambiguous. Check the handset before retrying.")
        record.write(b"Fastboot accepted image\n")


def launch(directory, check, runner=run, wait=120):
    for path, kind, mode in ((directory, stat.S_ISDIR, 0o700),
                             (directory / "binding.json", stat.S_ISREG, 0o400)):
        info = path.lstat()
        require(kind(info.st_mode) and info.st_uid == os.getuid() and
                stat.S_IMODE(info.st_mode) == mode, "Expected private configuration")
    binding = json.loads((directory / "binding.json").read_text())
    require(re.fullmatch(r"[0-9]+-[0-9]+(?:\.[0-9]+)*", binding["usb_port"]) and
            re.fullmatch(r"[0-9a-f]{64}", binding["serial_sha256"]) and
            re.fullmatch(r"[\w.+-]{1,96}", binding["version-bootloader"]) and
            4096 < binding["bytes"] < 32 << 20, "Invalid private binding")
    with sealed_asset(directory / "boot.img", binding["bytes"], binding["image"]) as fd:
        header = os.pread(fd, 4096, 0)
        require(header[:8] == b"ANDROID!" and int.from_bytes(header[40:44], "little") == 4
                and header.count(b"shiba.storage_follow=") == 1
                and b"shiba.storage_follow=7" in header[44:1580].split(b"\0")[0].split()
                and b"kvm-arm.mode=protected" in header, "Expected development root v4 image")
        if not check:
            transfer(directory, fd, binding, runner, wait=wait)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify the image offline and exit")
    args = parser.parse_args()
    try:
        launch(Path.home() / ".local/share/pixel8-shiba-usb/development-root-1", args.check)
    except (OSError, ValueError, TypeError, KeyError, subprocess.TimeoutExpired) as error:
        sys.exit("shiba-boot failed (" + str(error) + ")")
    print("Private image verified" if args.check else "Fastboot accepted the USB image. The Pixel is starting NixOS.")
