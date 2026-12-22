# SPDX-License-Identifier: GPL-2.0-only
"""One-shot loader tests use only a sealed synthetic file and fake fastboot."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
from unittest.mock import patch

tools = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(tools))
boot = runpy.run_path(str(tools / "shiba-boot.py"))
serial = "3testdevice"
header = b"ANDROID!".ljust(40, b"\0") + b"\4\0\0\0kvm-arm.mode=protected shiba.storage_follow=7"
payload = header.ljust(8192, b"\0")
binding = dict(usb_port="2-2", serial_sha256=hashlib.sha256(serial.encode()).hexdigest(),
               image=hashlib.sha256(payload).hexdigest(), bytes=len(payload))
binding["version-bootloader"] = "test-version"
values = {**boot["REQUIRED"], "version-bootloader": binding["version-bootloader"]}
sent = []


def fake(argv, **kwargs):
    if argv == ["fastboot", "devices"]:
        output = "other fastboot\n" + serial + " fastboot\n"
    else:
        assert argv[:3] == ["fastboot", "-s", serial] and len(argv) == 5
        if argv[3] == "getvar":
            output = argv[4] + ": " + values[argv[4]] + "\n"
        else:
            assert argv[3] == "boot"
            fd, = kwargs["pass_fds"]
            assert argv[4] == "/proc/self/fd/" + str(fd)
            assert os.read(fd, len(payload)) == payload
            sent.append(True)
            output = "OKAY\n"
    return subprocess.CompletedProcess(argv, 0, output.encode(), b"")


real_read = Path.read_text


def usb(path, *args, **kwargs):
    if path == Path("/sys/bus/usb/devices/2-2/serial"):
        return connected
    return real_read(path, *args, **kwargs)


def refused():
    try:
        boot["launch"](root, False, fake, wait=0)
    except ValueError:
        assert not sent
    else:
        raise AssertionError("Unexpected USB boot")


with tempfile.TemporaryDirectory() as private, patch.object(Path, "read_text", usb):
    root = Path(private)
    conf = root / "binding.json"
    conf.write_text(json.dumps(binding))
    conf.chmod(0o400)
    image = root / "boot.img"
    image.write_bytes(payload)
    image.chmod(0o400)
    boot["launch"](root, True, None)
    connected = "3anotherphone"
    refused()
    connected = serial
    for field, changed in (("current-slot", "b"), ("snapshot-update-status", "merging"),
                           ("version-bootloader", "other"), ("product", "other"),
                           ("unlocked", "no"), ("is-userspace", "yes")):
        saved, values[field] = values[field], changed
        refused()
        values[field] = saved
    image.chmod(0o600)
    image.write_bytes(payload[:-1] + b"x")
    image.chmod(0o400)
    refused()
    image.chmod(0o600)
    image.write_bytes(payload)
    image.chmod(0o400)
    boot["launch"](root, False, fake, wait=0)
    assert sent == [True]
print("USB loader rejected changed endpoint, boot state and image. One verified boot sent.")
