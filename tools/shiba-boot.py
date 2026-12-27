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


# Require the installed SSH identity, USB route and live driver binding on
# both sides of a restart. A connection to the earlier stage 1 is insufficient.
LIVE = r"""set -eu
test "$(cat /proc/1/comm)" = systemd
test "$(systemctl is-system-running)" = running
test "$(findmnt -nr -o SOURCE,FSTYPE /)" = "/dev/mapper/mobile-root ext4"
test "$(readlink -f /dev/disk/by-partlabel/nixos-root)" = /dev/sda35
test -e "/sys/class/block/$(basename "$(readlink -f /dev/mapper/mobile-root)")/slaves/sda35"
test "$(cat /sys/class/watchdog/watchdog0/state)" = active
test "$(cat /sys/kernel/reboot/mode)" = warm
test "$(cat /sys/bus/platform/devices/13200000.ufs/shiba_storage_ready)" = closed
grep -Fqw 'keymint=1' /sys/bus/platform/devices/13200000.ufs/shiba_storage_first
test "$(tr ' ' '\n' </proc/cmdline | grep '^shiba\.storage_follow=')" = shiba.storage_follow=7
test "$(tr ' ' '\n' </proc/cmdline | grep '^reboot=')" = reboot=warm
test "$(zcat /proc/config.gz | sha256sum | cut -d' ' -f1)" = @CONFIG@
base=/sys/firmware/devicetree/base
pmu=$base/system-controller@15460000
node=$pmu/reboot-mode
word() { od -An -tx1 "$1" | tr -d ' \n'; }
test "$(tr -d '\000' <"$base/pixel-reboot/status")" = disabled
test "$(tr -d '\000' <"$node/compatible")" = syscon-reboot-mode
test "$(word "$node/offset")" = 00000810
test "$(word "$node/mask")" = ffffffff
test "$(word "$node/mode-bootloader")" = 000000fc
test "$(readlink -f /sys/bus/platform/drivers/exynos-pmu/15460000.system-controller/of_node)" = "$pmu"
set -- /sys/bus/platform/drivers/syscon-reboot-mode/*/of_node
test "$#" = 1 && test "$(readlink -f "$1")" = "$node" || exit 1
test "$(tr -d '\000\n' </sys/class/reboot-mode/syscon-reboot-mode/reboot_modes)" = bootloader
boot=$(cat /proc/sys/kernel/random/boot_id)
"""


def installed_ssh(directory):
    pin = directory / "installed-known-hosts"
    return ["ssh", "-F", "/dev/null", "-T", "-b", "172.16.88.1",
            "-i", str(Path.home() / ".ssh/id_ed25519"), "-o", "IdentitiesOnly=yes",
            "-o", "BatchMode=yes", "-o", "ConnectTimeout=4", "-o", "StrictHostKeyChecking=yes",
            "-o", "HostKeyAlgorithms=ssh-ed25519", "-o", "GlobalKnownHostsFile=/dev/null",
            "-o", "UserKnownHostsFile=" + str(pin), "root@172.16.88.2"]


def installed(directory, binding, runner, *, restart_id=None):
    port = Path("/sys/bus/usb/devices") / binding["usb_port"]
    try:
        if ((port / "serial").read_text().strip() != "shiba-mobile" or
                (port / "product").read_text().strip() != "google-shiba"):
            return None
    except FileNotFoundError:
        return None
    route = runner(["ip", "-j", "-4", "route", "get", "172.16.88.2", "from", "172.16.88.1"], timeout=4)
    if route.returncode:
        return None
    routes = json.loads(route.stdout)
    if len(routes) != 1 or not (port / (port.name + ":1.0") / "net" / routes[0]["dev"]).exists():
        return None
    command = LIVE.replace("@CONFIG@", binding["config_sha256"])
    if restart_id is None:
        command += 'printf "%s\\n" "$boot"\n'
    else:
        require(re.fullmatch(r"[0-9a-f-]{36}", restart_id), "Invalid boot ID")
        command += ('test "$boot" = ' + restart_id + '\nsync\n'
                    'systemctl --no-block --reboot-argument=bootloader reboot\n')
    result = runner(installed_ssh(directory) + [command], timeout=25)
    if restart_id is not None:
        # SSH can drop on shutdown. Never reissue the request. Only a matching
        # fastboot device can advance this attempt.
        require(result.returncode in (0, 255), "Installed system refused the restart")
        return True
    if result.returncode:
        return None
    require(re.fullmatch(rb"[0-9a-f-]{36}\n", result.stdout), "Invalid installed boot ID")
    return result.stdout.decode().strip()


def check_restart_slot(directory, current, runner):
    # Fastboot transfer requires A. Entering fastboot first can already
    # consume an attempt on an unconfirmed B, even if we refuse transfer.
    require(re.fullmatch(r"[0-9a-f-]{36}", current), "Invalid boot ID")
    command = f'test "$(cat /proc/sys/kernel/random/boot_id)" = {current} && exec bash -s'
    with Path(__file__).resolve().with_name("shiba-slot-status.sh").open("rb") as reader:
        result = runner(installed_ssh(directory) + [command], stdin=reader, timeout=15)
    require(result.returncode == 0 and re.fullmatch(
        rb"devinfo=3\.19\n"
        rb"slot=a active=1 successful=1 unbootable=0 retries=[0-3] fastboot_ok=[01]\n"
        rb"slot=b active=0 successful=[01] unbootable=[01] retries=[0-3] fastboot_ok=[01]\n",
        result.stdout), "USB restart requires active, successful, bootable A. No restart requested.")


# The installed GrapheneOS reference may run the updater against the other
# slot. Only request a return on the reviewed build with the client paused.
# This does not establish the internal state of update_engine.
ANDROID = r"""set -eu
getprop ro.product.device
getprop ro.boot.slot_suffix
getprop sys.boot_completed
getprop ro.build.version.incremental
getprop ro.boot.vbmeta.digest
uname -r
pkg=app.seamlessupdate.client
apk=/system/priv-app/Updater/Updater.apk
pm path --user 0 "$pkg"
sha256sum "$apk" | cut -d' ' -f1
pm list packages -s -d --user 0 "$pkg"
dumpsys package "$pkg" | grep -E '^[[:space:]]*User 0:' | grep -Eo 'enabled=[0-9]+'
if pidof "$pkg" >/dev/null; then exit 1; fi
dumpsys jobscheduler | awk '
    /Job ?Scheduler|Registered .*jobs/ { seen=1 }
    /JOB #[^ ]+ .*app[.]seamlessupdate[.]client\// { found=1 }
    END { if (!seen || found) exit 1; print "no-updater-jobs" }'
"""


def android_bootloader(binding, runner):
    reference = binding["android"]
    require(re.fullmatch(r"[0-9]{10}", reference["build"])
            and re.fullmatch(r"[0-9a-f]{64}", reference["vbmeta"])
            and re.fullmatch(r"[0-9a-f]{64}", reference["updater_sha256"])
            and re.fullmatch(r"[a-zA-Z0-9._+-]{1,128}", reference["release"]),
            "Invalid GrapheneOS reference")
    expected = ["shiba", "_a", "1", reference["build"], reference["vbmeta"], reference["release"],
                "package:/system/priv-app/Updater/Updater.apk",
                reference["updater_sha256"],
                "package:app.seamlessupdate.client", "enabled=3", "no-updater-jobs"]
    port = Path("/sys/bus/usb/devices") / binding["usb_port"] / "serial"
    serial = port.read_text().strip()
    require(re.fullmatch(r"3[A-Za-z0-9]{5,63}", serial)
            and hashlib.sha256(serial.encode()).hexdigest() == binding["serial_sha256"],
            "Expected the paired Pixel in Android on its USB port")
    adb = ["adb", "-s", serial]
    for _ in range(2):
        require(port.read_text().strip() == serial, "Pixel USB endpoint changed")
        state = runner([*adb, "get-state"], timeout=8)
        require(not state.returncode and state.stdout.strip() == b"device", "Expected authorized USB ADB")
        result = runner([*adb, "shell", ANDROID], timeout=25)
        require(not result.returncode and result.stdout.decode().splitlines() == expected,
                "GrapheneOS A identity or paused System Updater checks failed")
    require(port.read_text().strip() == serial, "Pixel USB endpoint changed")
    print("GrapheneOS A and paused System Updater verified. Requesting fastboot.", flush=True)
    result = runner([*adb, "reboot", "bootloader"], timeout=40)
    require(result.returncode == 0, "Android restart unconfirmed. Check the phone before retrying.")


def installed_pin(directory, binding):
    require(re.fullmatch(r"[a-f0-9]{64}", binding["config_sha256"]), "Invalid kernel configuration pin")
    path = directory / "installed-known-hosts"
    pin = path.lstat()
    require(stat.S_ISREG(pin.st_mode) and pin.st_uid == os.getuid()
            and stat.S_IMODE(pin.st_mode) == 0o400, "Expected private installed SSH pin")
    return path


def return_image(directory, binding, header):
    require([x for x in header[44:1580].split(b"\0")[0].split() if x.startswith(b"reboot=")]
            == [b"reboot=warm"], "A warm reboot image is required")
    installed_pin(directory, binding)


def wait_installed(directory, binding, runner, old, seconds):
    deadline = time.monotonic() + seconds
    while True:
        current = installed(directory, binding, runner)
        if current and current != old:
            return current
        require(time.monotonic() < deadline,
                "New NixOS boot unconfirmed. Check the screen and USB link. No retry sent.")
        time.sleep(2)


def wait_wifi(directory, current, runner):
    require(re.fullmatch(r"[0-9a-f-]{36}", current), "Invalid boot ID")
    # Query readiness on the already verified boot. Never transmit a profile
    # or request another boot when the access point is out of range.
    probe = r"""
set -eu
test "$(cat /proc/sys/kernel/random/boot_id)" = @BOOT@
ready() {
    test -f /run/shiba-station/online &&
    test -s /run/shiba-station/routing &&
    systemctl is-active --quiet shiba-station.service &&
    test "$(cat /sys/class/net/wlan0/carrier)" = 1 &&
    test -n "$(ip -4 -o addr show dev wlan0 label wlan0:shiba)" &&
    test -n "$(ip -4 route show default dev wlan0)" &&
    test -n "$(resolvectl dns wlan0 | cut -d: -f2- | tr -d ' ')" &&
    resolvectl default-route wlan0 | grep -q ': yes$'
}
for i in $(seq 1 45); do
    if ready; then echo online; exit 0; fi
    sleep 2
done
exit 1
"""
    try:
        state = runner(installed_ssh(directory) + [probe.replace("@BOOT@", current)], timeout=105)
    except subprocess.TimeoutExpired:
        raise ValueError("NixOS booted, but the Wi-Fi check timed out. No retry sent.") from None
    require(state.returncode == 0 and state.stdout == b"online\n",
            "NixOS booted, but Wi-Fi routing and DNS are unconfirmed. No retry sent.")


def load_binding(directory):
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
    return binding


def launch(directory, check, runner=run, wait=120, *, restart=False, preflight=False, from_android=False):
    return launch_profile(directory, check, runner, wait, restart=restart, preflight=preflight,
                          from_android=from_android)


def launch_profile(directory, check, runner=run, wait=120, *, restart=False, preflight=False,
                   from_android=False, wlan_client=False, from_wlan=False, wait_for_wifi=False):
    require(not wait_for_wifi or (restart and wlan_client),
            "--wait-wifi requires --restart and --wlan-client")
    require(sum((check, restart, preflight, from_android)) <= 1, "Choose one action")
    require(not (from_android and (wlan_client or from_wlan)), "Android return uses the ordinary image")
    require(not from_wlan or restart or preflight, "--from-wlan requires --restart or --ready")

    binding = load_binding(directory)
    source, running = directory, binding
    if wlan_client or from_wlan:
        alternate = directory.with_name("wlan-client-1")
        client = load_binding(alternate)
        peer = ("usb_port", "serial_sha256", "version-bootloader")
        require(all(binding[key] == client[key] for key in peer), "WLAN pairing does not match the Pixel")
        pin = installed_pin(directory, binding).read_bytes()
        require(pin.strip() and pin == installed_pin(alternate, client).read_bytes(),
                "WLAN pairing does not match the installed SSH pin")
        require(binding["config_sha256"] != client["config_sha256"], "Expected distinct kernel configurations")
        if from_wlan:
            source, running = alternate, client
        if wlan_client:
            directory, binding = alternate, client

    with sealed_asset(directory / "boot.img", binding["bytes"], binding["image"]) as fd:
        header = os.pread(fd, 4096, 0)
        require(header[:8] == b"ANDROID!" and int.from_bytes(header[40:44], "little") == 4
                and header.count(b"shiba.storage_follow=") == 1
                and b"shiba.storage_follow=7" in header[44:1580].split(b"\0")[0].split()
                and b"kvm-arm.mode=protected" in header, "Expected development root v4 image")
        if wlan_client or restart or preflight or from_android:
            return_image(directory, binding, header)
        if check:
            return
        if from_android:
            android_bootloader(binding, runner)
            old = None
        elif restart or preflight:
            old = installed(source, running, runner)
            require(old, "Expected paired, healthy NixOS with the selected kernel and warm bootloader driver")
            check_restart_slot(source, old, runner)
            if preflight:
                return
            print("Image, USB, installed SSH and reboot driver verified. Requesting restart.", flush=True)
            require(installed(source, running, runner, restart_id=old), "USB endpoint changed")
        transfer(directory, fd, binding, runner, wait=wait)
        if restart or from_android:
            print("Fastboot accepted the image. Checking for a new installed NixOS boot.", flush=True)
            current = wait_installed(directory, binding, runner, old, wait)
            if wait_for_wifi:
                print("NixOS booted. Waiting for the provisioned station.", flush=True)
                wait_wifi(directory, current, runner)
                print("Wi-Fi IPv4 route and link DNS confirmed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--from-android", action="store_true",
                        help="return from the paired GrapheneOS A build over authorized USB ADB")
    action.add_argument("--restart", action="store_true", help="restart installed NixOS once and verify its return")
    action.add_argument("--ready", action="store_true", help="check restart prerequisites without rebooting")
    action.add_argument("--check", action="store_true", help="verify the image offline and exit")
    parser.add_argument("--wlan-client", action="store_true", help="select the paired WLAN client image")
    parser.add_argument("--from-wlan", action="store_true",
                        help="expect the WLAN kernel on the running Pixel for --restart or --ready")
    parser.add_argument("--wait-wifi", action="store_true",
                        help="wait for automatic Wi-Fi after --wlan-client --restart")
    args = parser.parse_args()
    try:
        launch_profile(Path.home() / ".local/share/pixel8-shiba-usb/development-root-1", args.check,
                       restart=args.restart, preflight=args.ready, from_android=args.from_android,
                       wlan_client=args.wlan_client, from_wlan=args.from_wlan,
                       wait_for_wifi=args.wait_wifi)
    except (OSError, ValueError, TypeError, KeyError, subprocess.TimeoutExpired) as error:
        sys.exit("shiba-boot failed (" + str(error) + ")")
    if args.restart or args.from_android:
        print("New installed NixOS boot verified over USB SSH.")
    elif args.ready:
        print("Restart prerequisites verified. No restart requested.")
    else:
        print("Private image verified" if args.check else "Fastboot accepted the USB image. The Pixel is starting NixOS.")
