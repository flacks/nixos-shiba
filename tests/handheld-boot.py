# SPDX-License-Identifier: GPL-2.0-only
"""One-shot loader tests use a sealed synthetic file and simulated USB transports."""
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
active_a = (b"devinfo=3.19\n"
            b"slot=a active=1 successful=1 unbootable=0 retries=3 fastboot_ok=1\n"
            b"slot=b active=0 successful=1 unbootable=1 retries=2 fastboot_ok=1\n")
active_b = (b"devinfo=3.19\n"
            b"slot=a active=0 successful=1 unbootable=0 retries=3 fastboot_ok=1\n"
            b"slot=b active=1 successful=0 unbootable=0 retries=2 fastboot_ok=1\n")


def slot_report(argv, kw, report=active_a, code=0):
    assert argv[-1] == 'test "$(cat /proc/sys/kernel/random/boot_id)" = ' + "a" * 36 + ' && exec bash -s'
    assert kw["stdin"].read() == (tools / "shiba-slot-status.sh").read_bytes()
    assert not requested and not sent
    return subprocess.CompletedProcess(argv, code, report, b"")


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
    slots = {"on-b": active_b, "both": active_a.replace(b"b active=0", b"b active=1"),
             "neither": active_a.replace(b"a active=1", b"a active=0"),
             "unsuccessful": active_a.replace(b"successful=1", b"successful=0", 1),
             "unbootable": active_a.replace(b"unbootable=0", b"unbootable=1"),
             "truncated": active_a.split(b"slot=b")[0], "extra": active_a + active_a,
             "unknown": active_a.replace(b"3.19", b"4.19"), "read-failed": active_a}

    def machine(argv, **kw):
        if argv[0] == "fastboot":
            return fake(argv, **kw)
        if argv[0] == "ip":
            return subprocess.CompletedProcess(argv, 0, b'[{"dev":"test0"}]', b"")
        assert argv[0] == "ssh" and "StrictHostKeyChecking=yes" in argv
        assert "UserKnownHostsFile=" + str(pin) in argv and "BatchMode=yes" in argv
        cmd = argv[-1]
        if "stdin" in kw:
            return slot_report(argv, kw, slots.get(scenario, active_a), int(scenario == "read-failed"))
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
        for invalid in slots:
            run_case(invalid, preview=True)
            run_case(invalid)
        run_case("good", preview=True, ok=True)
        run_case("stale")
        run_case("good", ok=True)
        pin.chmod(0o644)
        run_case("public-pin")

    pin.chmod(0o400)
    binding["android"] = {"build": "2026121001", "release": "test-kernel",
                          "vbmeta": "d" * 64, "updater_sha256": "e" * 64}
    provision(header + b" reboot=warm")
    report = ["shiba", "_a", "1", "2026121001", "d" * 64, "test-kernel",
              "package:/system/priv-app/Updater/Updater.apk", "e" * 64,
              "package:app.seamlessupdate.client", "enabled=3", "no-updater-jobs"]

    def android_runner(argv, **kw):
        if argv[0] != "adb":
            return machine(argv, **kw)
        assert argv[:3] == ["adb", "-s", serial]
        if argv[3:] == ["get-state"]:
            answer = b"offline\n" if case == "offline" else b"device\n"
        elif argv[3:] == ["shell", boot["ANDROID"]]:
            assert "pm disable" not in argv[4] and "pm enable" not in argv[4]
            reports.append(True)
            lines = report.copy()
            if isinstance(case, int) and len(reports) == 2:
                lines[case] = "changed"
            answer = ("\n".join(lines) + "\n").encode()
            if case == "shell-error":
                return subprocess.CompletedProcess(argv, 1, answer, b"")
        else:
            assert argv[3:] == ["reboot", "bootloader"] and len(reports) == 2
            requested.append(True)
            if case == "reboot-error":
                return subprocess.CompletedProcess(argv, 1, b"", b"")
            answer = b""
        return subprocess.CompletedProcess(argv, 0, answer, b"")

    def android_usb(path, *args, **kwargs):
        if path == Path("/sys/bus/usb/devices/2-2/serial") and not requested:
            if case == "wrong" or (case == "swapped" and len(reports) == 2):
                return "3otherpixel"
            return serial
        return paired(path, *args, **kwargs)

    scenario = "good"
    with patch.object(Path, "read_text", android_usb), patch.object(Path, "exists", link):
        for case in ["offline", "wrong", "swapped", "shell-error", "reboot-error",
                     *range(len(report)), "pass"]:
            sent.clear()
            requested.clear()
            reports = []
            try:
                boot["launch"](root, False, android_runner, wait=0, from_android=True)
            except ValueError:
                assert case != "pass" and not sent
                assert requested == ([True] if case == "reboot-error" else [])
            else:
                assert case == "pass" and requested == sent == [True]
print("ADB return checked pairing, boot evidence and updater state before the single reboot.")
print("Restart checks passed for cold, conflicting, unavailable, preview, stale and new boots and unsafe pins.")

# Run the actual CLI against separate paired images. A restart must use
# the selected source twice and validate the destination on the next boot.
with tempfile.TemporaryDirectory() as private:
    home = Path(private)
    profiles = home / ".local/share/pixel8-shiba-usb"
    ordinary = profiles / "development-root-1"
    wlan = profiles / "wlan-client-1"
    images = {}
    bindings = {}

    def write(path, contents):
        path.unlink(missing_ok=True)
        path.write_bytes(contents)
        path.chmod(0o400)

    for directory, letter in ((ordinary, "a"), (wlan, "c")):
        directory.mkdir(parents=True, mode=0o700)
        images[directory] = (header + b" reboot=warm\0").ljust(8192, letter.encode())
        bindings[directory] = dict(binding, image=hashlib.sha256(images[directory]).hexdigest(),
                                   config_sha256=letter * 64)
        write(directory / "boot.img", images[directory])
        write(directory / "binding.json", json.dumps(bindings[directory]).encode())
        write(directory / "installed-known-hosts", b"synthetic peer\n")

    def cli(*args, source=None, target=None, reject=False, on_b=False):
        global payload
        requested.clear()
        sent.clear()
        checked = []
        slot_checks = []
        if target:
            payload = images[target]

        def endpoint(path, *a, **kw):
            if str(path).startswith("/sys/"):
                assert source or target
                if source:
                    return paired(path, *a, **kw)
                assert path == Path("/sys/bus/usb/devices/2-2/serial")
                return serial
            return real_read(path, *a, **kw)

        def command(argv, **kw):
            if argv[0] == "fastboot":
                assert target and (not source or requested == [True])
                return fake(argv, **kw)
            assert source
            if argv[0] == "ip":
                return subprocess.CompletedProcess(argv, 0, b'[{"dev":"test0"}]', b"")
            assert argv[0] == "ssh"
            if "stdin" in kw:
                assert checked == [source] and not slot_checks
                assert "UserKnownHostsFile=" + str(source / "installed-known-hosts") in argv
                slot_checks.append(True)
                return slot_report(argv, kw, active_b if on_b else active_a)
            if "shiba-station.service" in argv[-1]:
                assert target == wlan and sent and "--wait-wifi" in args
                assert "UserKnownHostsFile=" + str(target / "installed-known-hosts") in argv
                assert "b" * 36 in argv[-1] and "systemctl --no-block" not in argv[-1]
                return subprocess.CompletedProcess(argv, 0, b"online\n", b"")
            expected = target if sent else source
            checked.append(expected)
            assert "UserKnownHostsFile=" + str(expected / "installed-known-hosts") in argv
            assert bindings[expected]["config_sha256"] in argv[-1]
            if reject and not on_b:
                assert "systemctl --no-block" not in argv[-1]
                return subprocess.CompletedProcess(argv, 1, b"", b"")
            if "systemctl --no-block" in argv[-1]:
                assert target and not sent and not requested
                assert 'test "$boot" = ' + "a" * 36 in argv[-1]
                requested.append(True)
            current = b"b" if sent else b"a"
            return subprocess.CompletedProcess(argv, 0, current * 36 + b"\n", b"")

        with patch.object(Path, "read_text", endpoint), patch.object(Path, "exists", link), \
                patch.object(Path, "home", return_value=home), patch.object(sys, "argv", ["shiba-boot", *args]), \
                patch("shiba_ufs_fastboot.run", command):
            try:
                runpy.run_path(str(tools / "shiba-boot.py"), run_name="__main__")
            except SystemExit as exc:
                assert reject and str(exc).startswith("shiba-boot failed")
            else:
                assert not reject
        assert requested == ([True] if source and target else [])
        assert sent == ([True] if target else [])
        assert checked == ([source, source, target] if source and target else [source] if source else [])
        assert slot_checks == ([True] if source and (not reject or on_b) else [])

    for source, target, options in (
            (ordinary, wlan, ["--wlan-client"]),
            (wlan, wlan, ["--from-wlan", "--wlan-client"]),
            (wlan, ordinary, ["--from-wlan"])):
        cli(*options, "--ready", source=source)
        cli(*options, "--restart", source=source, target=target)
        cli(*options, "--ready", source=source, on_b=True, reject=True)
        cli(*options, "--restart", source=source, on_b=True, reject=True)

    cli("--wlan-client", "--restart", "--wait-wifi", source=ordinary, target=wlan)
    cli("--wait-wifi", "--restart", reject=True)
    cli("--wait-wifi", "--wlan-client", "--ready", reject=True)
    for code, reply in [(0, b""), (1, b"online\n"), (0, b"online\nextra")]:
        try:
            boot["wait_wifi"](wlan, "b" * 36,
                              lambda cmd, **kw: subprocess.CompletedProcess(cmd, code, reply))
        except ValueError:
            pass
        else:
            raise AssertionError("unconfirmed station accepted")

    def wifi_timeout(argv, *, timeout):
        assert timeout > 90 and argv[0] == "ssh"
        raise subprocess.TimeoutExpired(argv, timeout)

    try:
        boot["wait_wifi"](wlan, "b" * 36, wifi_timeout)
    except ValueError as error:
        assert "No retry" in str(error) and "b" * 36 not in str(error)
    else:
        raise AssertionError("Wi-Fi timeout ignored")

    # A failed config check must not retry using the other source.
    cli("--from-wlan", "--restart", source=wlan, reject=True)
    cli("--wlan-client", "--restart", source=ordinary, reject=True)
    cli("--wlan-client", "--check")
    cli("--wlan-client", target=wlan)
    for options in (["--from-wlan"], ["--from-wlan", "--check"], ["--from-android", "--wlan-client"],
                    ["--from-android", "--from-wlan"]):
        cli(*options, reject=True)

    def change_binding(**changes):
        write(wlan / "binding.json", json.dumps(dict(bindings[wlan], **changes)).encode())

    for change in (dict(usb_port="2-3"), dict(serial_sha256="d" * 64),
                   {"version-bootloader": "unexpected"}, dict(config_sha256="invalid"),
                   dict(config_sha256=bindings[ordinary]["config_sha256"])):
        change_binding(**change)
        cli("--wlan-client", "--restart", reject=True)
    change_binding()
    write(wlan / "installed-known-hosts", b"different peer\n")
    cli("--from-wlan", "--ready", reject=True)
    write(wlan / "installed-known-hosts", b"synthetic peer\n")
    write(wlan / "boot.img", images[ordinary])
    cli("--wlan-client", "--check", reject=True)
    cli("--wlan-client", "--restart", reject=True)
    cli("--check")
    cli("--from-wlan", "--restart", source=wlan, target=ordinary)
print("WLAN boot selection, source and destination checks, and mismatched pairings passed.")
