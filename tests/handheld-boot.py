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

# A restart must arrive back at the pinned installed system with a new
# boot ID. The cold image and diagnostics are never allowed to restart it.
with tempfile.TemporaryDirectory() as private:
    root = Path(private)
    binding["config_sha256"] = "a" * 64
    conf = root / "binding.json"
    pin = root / "installed-known-hosts"
    pin.write_text("synthetic\n")
    pin.chmod(0o400)
    image = root / "boot.img"

    def provision(contents):
        global payload
        payload = contents.ljust(8192, b"\0")
        for f in (image, conf):
            f.unlink(missing_ok=True)
        image.write_bytes(payload)
        image.chmod(0o400)
        binding["image"] = hashlib.sha256(payload).hexdigest()
        conf.write_text(json.dumps(binding))
        conf.chmod(0o400)

    def paired(path, *args, **kwargs):
        if path == Path("/sys/bus/usb/devices/2-2/serial"):
            return serial if requested and not sent else "shiba-mobile"
        if path == Path("/sys/bus/usb/devices/2-2/product"):
            return "google-shiba"
        return real_read(path, *args, **kwargs)

    real_exists = Path.exists

    def link(path):
        if path == Path("/sys/bus/usb/devices/2-2/2-2:1.0/net/test0"):
            return True
        return real_exists(path)

    requested = []

    def machine(argv, **kw):
        if argv[0] == "fastboot":
            return fake(argv, **kw)
        if argv[0] == "ip":
            return subprocess.CompletedProcess(argv, 0, b'[{"dev":"test0"}]', b"")
        assert argv[0] == "ssh" and "StrictHostKeyChecking=yes" in argv
        assert "UserKnownHostsFile=" + str(pin) in argv and "BatchMode=yes" in argv
        cmd = argv[-1]
        assert binding["config_sha256"] in cmd and "reboot_modes" in cmd
        assert "mode-bootloader" in cmd and "mobile-root" in cmd and "reboot=warm" in cmd
        if "systemctl --no-block" in cmd:
            assert 'test "$boot" = ' + "a"*36 in cmd
            assert cmd.endswith("systemctl --no-block --reboot-argument=bootloader reboot\n")
            requested.append(True)
            return subprocess.CompletedProcess(argv, 255, b"", b"")
        status = 1 if scenario == "unready" else 0
        current = b"b" if sent and scenario == "good" else b"a"
        return subprocess.CompletedProcess(argv, status, current * 36 + b"\n", b"")

    def run_case(case, *, ok=False, preview=False):
        global scenario
        scenario = case
        sent.clear()
        requested.clear()
        try:
            boot["launch"](root, False, machine, wait=0, restart=not preview, preflight=preview)
        except ValueError:
            assert not ok
        else:
            assert ok
        expected = [True] if case in ("good", "stale") and not preview else []
        assert sent == requested == expected

    with patch.object(Path, "read_text", paired), patch.object(Path, "exists", link):
        provision(header)
        run_case("cold")
        provision(header + b" reboot=warm reboot=cold")
        run_case("ambiguous")
        provision(header + b" reboot=warm")
        run_case("unready")
        run_case("good", preview=True, ok=True)
        run_case("stale")
        run_case("good", ok=True)
        pin.chmod(0o644)
        run_case("public-pin")
print("Restart checks passed for cold, conflicting, unavailable, preview, stale and new boots and unsafe pins.")
