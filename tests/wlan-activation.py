#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the USB activation command on a synthetic filesystem without a radio."""
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

TOOLS = Path(__file__).resolve().parents[1] / "tools"
wifi = runpy.run_path(str(TOOLS / "shiba-wifi.py"))
files = runpy.run_path(str(TOOLS / "shiba-wlan-firmware.py"))["VARIANTS"]["4398-d0-na"]
store = "/nix/store/" + "a" * 32
client = Path(store + "-shiba-station-tools/bin/shiba-station")
regdb = Path(store + "-wireless-regdb-2026.09.03")
notes = b"N" * 84

# All absolute sysfs/procfs/run paths are redirected into our fixture first.
# Writes to the control attributes create and remove synthetic PCI functions.
MODEL = r"""
set -eu
id() { echo 0; }
stat() {
    if [[ $1 == -c && $2 == %u:%a && $3 == */shiba-phosh-thawed ]]; then
        echo "0:$(command stat -c %a "$3")"
        return
    fi
    if test "$1" = -fc; then echo tmpfs; else command stat "$@"; fi
}
dmesg() {
    echo 'phosh freezer thawed host idle'
    echo 'phosh freezer thawed host idle'
    if test "$fault" != early; then
        echo 'phosh idle cycle=3 begin'
        echo 'phosh freezer thawed host idle'
    fi
    if test "$fault" != incomplete; then echo 'phosh PCIe stopped after thaw'; fi
    echo 'MSI receiver ready hwirq=471 target=60ffe000 domains=4 masked=1 mapped=0'
    if test "$fault" != country; then echo 'shiba wlan: firmware country verified'; fi
    echo 'shiba wlan: activation complete'
    echo 'MSI receiver stopped hwirq=471 mapped=0 restored=1'
}
iw() {
    test "$*" = 'reg reload'
    test "$fault" != reload
}
printf() {
    case "$1" in
        '13120000.pcie\n') ln -s "$driver" "$port/driver" ;;
        'start\n')
            test "$fault" != start
            ln -s "$root/bridge" "$pci/0001:00:00.0"
            ln -s "$root/radio" "$pci/0001:01:00.0" ;;
        'US\n')
            test "$fault" != probe
            test -n "$fw" && test "$(cat "$param")" = "$fw"
            test "$(stat -c %a "$fw")" = 700
            test "$(find "$fw" -type f -perm 0400 | wc -l)" = 5
            test "$(find "$fw" -type l | wc -l)" = 2
            ln -s "$root/sys/bus/pci/drivers/pcieh" "$root/radio/driver"
            ln -s "$root/phy" "$root/sys/class/net/wlan0" ;;
        'stop\n')
            rm -f "$pci"/0001:* "$root/sys/class/net/wlan0" ;;
    esac
    command printf "$@"
}
"""


class Activation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.src = self.mkdir("private")
        for name, size in files.items():
            self.write(self.src / name, b"x" * size, 0o400)
        self.db = self.mkdir(str(regdb).lstrip("/") + "/lib/firmware")
        for name in ("regulatory.db", "regulatory.db.p7s"):
            self.write(self.db / name, name.encode())
        fake = Mock(spec=Path)
        fake.__str__ = Mock(return_value=str(regdb))
        fake.__truediv__ = Mock(return_value=self.db)
        self.args = SimpleNamespace(country="US", firmware=self.src, regdb=fake, round=None)
        self.write("config", b"CONFIG_PACKET=y\nCONFIG_SHIBA_BCM4398=y\nCONFIG_SHIBA_WLAN_CLIENT=y\n"
                             b"CONFIG_CFG80211_REQUIRE_SIGNED_REGDB=y\n"
                             b"CONFIG_CFG80211_USE_KERNEL_REGDB_KEYS=y\n")
        self.write("Image", b"ARM" + notes)
        self.get = Mock(side_effect=AssertionError)
        self.remote = Mock(side_effect=self.reply)

    def mkdir(self, path):
        out = self.root / path
        out.mkdir(parents=True, mode=0o700)
        return out

    def write(self, path, data=b"", mode=0o600):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod(mode)
        return path

    def reply(self, argv, payload):
        self.assertNotIn("xxxx", argv[-1])
        if argv[-1].endswith("/sys/kernel/notes"):
            self.assertFalse(payload)
            return notes
        if argv[-1].endswith("/bin/shiba-station status"):
            self.assertFalse(payload)
            return b'{"ok":true,"active":false,"associated":false,"ipv4":false}'
        self.assertIn('printf \'US\\n\'', argv[-1])
        self.assertEqual(len(payload), sum(files.values()) + 7 * 64)
        return b""

    def activate(self, action="activate"):
        script = Mock(spec=Path)
        script.__str__ = Mock(return_value=str(client))
        script.read_bytes.return_value = b"station"
        script.with_name.return_value = client.with_name("iw")
        boot = {"installed": lambda *_: "5" * 36, "installed_ssh": lambda _: ["fake"], "run": None}
        return wifi["remote_action"](boot, self.root, {"usb_port": "1-2.1"}, self.root,
                                     script, action, self.get, self.remote, args=self.args)

    def test_thaw_profile(self):
        with self.assertRaises(ValueError):
            self.activate("thaw-start")
        config = (self.root / "config").read_bytes() + (
            b"CONFIG_SHIBA_PHOSH_THAW_WIFI_TEST=y\nCONFIG_SHIBA_PHOSH_THAW_PCIE_TEST=y\n"
            b"CONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST=y\nCONFIG_SHIBA_PHOSH_FREEZER_TEST=y\nCONFIG_PM_SLEEP=y\n")
        self.write("config", config)
        with self.assertRaises(ValueError):
            self.activate("thaw-start")
        self.write("Image", notes + b"phosh Wi-Fi client accepted after thaw\n")
        for action in ("activate", "provision", "deactivate", "cycle", "awake-start"):
            self.args.round = 1 if action == "awake-start" else None
            with self.assertRaises(ValueError):
                self.activate(action)
        self.args.round = None
        self.assertTrue(self.activate("thaw-start")["activated"])
        self.assertIn("rmdir /run/shiba-phosh-thawed", self.remote.call_args.args[0][-1])
        self.write("config", config + b"CONFIG_SUSPEND=y\n")
        with self.assertRaises(ValueError):
            self.activate("thaw-start")
        self.get.assert_not_called()

    def test_relay_no_credentials(self):
        self.assertTrue(self.activate()["activated"])
        self.assertEqual(self.remote.call_count, 3)
        self.get.assert_not_called()

    def test_refused_before_transfer(self):
        self.write("Image", b"other")
        with self.assertRaises(ValueError):
            self.activate()
        self.assertEqual(self.remote.call_count, 1)
        self.write("Image", notes)
        self.remote.side_effect = [notes, b'{"ok":true,"active":true,"associated":false,"ipv4":false}']
        with self.assertRaises(ValueError):
            self.activate()
        self.get.assert_not_called()

    def test_refuse_input(self):
        for country, db in (("CA", self.args.regdb), ("US", Path("not-a-store-path"))):
            self.args.country, self.args.regdb = country, db
            with self.assertRaises(ValueError):
                self.activate()

    def test_files(self):
        name = next(iter(files))
        source = self.src / name
        other = self.root / name
        source.chmod(0o600)
        with self.assertRaises(ValueError):
            wifi["firmware_files"](self.src)
        source.chmod(0o400)
        os.link(source, other)
        with self.assertRaises(ValueError):
            wifi["firmware_files"](self.src)
        source.unlink()
        source.symlink_to(other)
        with self.assertRaises((OSError, ValueError)):
            wifi["firmware_files"](self.src)
        with self.assertRaises(ValueError):
            wifi["firmware_files"](self.mkdir("empty"))

    def fixture(self):
        self.mkdir("sys/bus/pci/devices")
        self.mkdir("sys/bus/pci/drivers")
        self.mkdir("sys/bus/platform/drivers/shiba-wlan-host")
        self.link = self.write("sys/bus/platform/devices/13120000.pcie/link")
        self.write(self.link.with_name("chip_id"), b"60034398\n")
        self.write("sys/kernel/shiba_wifi_activate", mode=0o200)
        self.mkdir("sys/class/net")
        self.mkdir("run/shiba-station")
        self.mkdir("phy/phy80211")
        self.write("phy/flags", b"0x1002\n")
        self.write("proc/sys/kernel/tainted", b"0\n")
        self.write("proc/cmdline", b"pcie_aspm=off\n")
        self.write("proc/interrupts", b"GICv3 471 Level\n")
        self.write("radio/vendor", b"0x14e4\n")
        self.write("radio/device", b"0x4444\n")
        self.write("radio/msi_irqs/1")
        for dev in ("radio", "bridge"):
            self.write(dev + "/config", b"\x00" * 4 + b"\x02\x00")
        original = self.mkdir((store + "-firmware/lib/firmware").lstrip("/"))
        self.path = self.write("sys/module/firmware_class/parameters/path", str(original).encode())
        self.original = self.path.read_bytes()

    def script(self, fault="", stop=False, thaw=False):
        if stop:
            body, payload = wifi["THAW_STOP" if thaw else "DEACTIVATE"], b""
        else:
            body, payload = wifi["activation"](self.args, client, thaw=thaw)
        if fault == "short":
            payload = payload[:200]
        elif fault == "checksum":
            payload[65] ^= 1
        command = wifi["RADIO_GUARD"] + body.replace(str(client.with_name("iw")), "iw")
        command = re.sub(r"(?<!\w)/(sys|run|proc|nix)(?=/|\))",
                         lambda m: str(self.root) + m[0], command)
        result = subprocess.run(["bash", "-c", MODEL + command], input=payload,
                                env={"root": str(self.root), "fault": fault, "PATH": os.environ["PATH"]},
                                capture_output=True, timeout=10)
        self.assertEqual(result.stdout, b"")
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertFalse(list((self.root / "run").glob("shiba-fw.*")))
        return result.returncode

    def test_activate_and_deactivate(self):
        self.fixture()
        self.assertEqual(self.script(), 0)
        self.assertEqual(self.link.read_bytes(), b"start\n")
        self.write("phy/flags", b"0x1003\n")
        self.assertNotEqual(self.script(stop=True), 0)
        self.assertEqual(self.link.read_bytes(), b"start\n")
        self.write("phy/flags", b"0x1002\n")
        self.assertEqual(self.script(stop=True), 0)
        self.assertEqual(self.link.read_bytes(), b"stop\n")

    def thaw_fixture(self):
        self.fixture()
        self.link.with_name("driver").symlink_to(self.root / "sys/bus/platform/drivers/shiba-wlan-host")
        self.write(self.link.with_name("driver_override"), b"shiba-wlan-host\n")
        self.write(self.link.with_name("freezer_test"))
        self.write("sys/power/state", b"\n")
        self.write("sys/power/pm_freeze_timeout", b"20000\n")
        self.write("proc/cmdline", b"pcie_aspm=off shiba.phosh_thaw_wifi=1 systemd.mask=shiba-wifi-boot.service\n")

    def test_thaw_activation(self):
        self.thaw_fixture()
        self.assertNotEqual(self.script(thaw=True), 0)
        token = self.mkdir("run/shiba-phosh-thawed")
        self.assertNotEqual(self.script("early", thaw=True), 0)
        token.chmod(0o755)
        self.assertNotEqual(self.script(thaw=True), 0)
        token.chmod(0o700)
        self.assertNotEqual(self.script(), 0)
        self.assertEqual(self.link.read_bytes(), b"")
        self.assertEqual(self.script(thaw=True), 0)
        self.assertFalse(token.exists())
        self.assertEqual(self.script(stop=True, thaw=True), 0)
        self.assertEqual(self.link.read_bytes(), b"stop\n")
        self.assertNotEqual(self.script(thaw=True), 0)

    def test_thaw_rollback(self):
        self.thaw_fixture()
        token = self.mkdir("run/shiba-phosh-thawed")
        self.assertNotEqual(self.script("country", thaw=True), 0)
        self.assertFalse(token.exists())
        self.assertEqual(self.link.read_bytes(), b"stop\n")

    def test_thaw_incomplete_shutdown(self):
        self.thaw_fixture()
        self.mkdir("run/shiba-phosh-thawed")
        self.assertEqual(self.script(thaw=True), 0)
        self.assertNotEqual(self.script("incomplete", stop=True, thaw=True), 0)

    def test_rollbacks(self):
        for fault in ("start", "short", "checksum", "reload", "probe", "country"):
            with self.subTest(fault=fault):
                self.fixture()
                self.assertNotEqual(self.script(fault), 0)
                self.assertEqual(self.link.read_bytes(), b"" if fault == "start" else b"stop\n")
                for name in ("sys", "run", "phy", "bridge", "radio", "proc"):
                    shutil.rmtree(self.root / name)
                (self.root / (store + "-firmware/lib/firmware").lstrip("/")).rmdir()

    def test_swap_and_prior_use_refused(self):
        self.fixture()
        occupied = self.write(Path(self.original.decode()) / "nonempty")
        self.assertNotEqual(self.script(), 0)
        occupied.unlink()
        swap = self.write("proc/swaps", b"header\nactive\n")
        self.assertNotEqual(self.script(), 0)
        swap.unlink()
        self.write("run/shiba-station/ifindex", b"1")
        self.assertNotEqual(self.script(), 0)
        self.assertEqual(self.link.read_bytes(), b"")


if __name__ == "__main__":
    unittest.main()
