#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the USB radio scripts against synthetic sysfs, firmware and services."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import re
import runpy
import subprocess
import unittest
from unittest.mock import Mock


ROOT = Path(__file__).resolve().parents[1]
activation = runpy.run_path(str(ROOT / "tests/wlan-activation.py"))
awake = runpy.run_path(str(ROOT / "tools/shiba-wlan-awake.py"))
wifi = activation["wifi"]
client = activation["client"]
regdb = activation["regdb"]
DRAIN_MARKER = (b"shiba wlan: packet drain refs=%d packets=%d pool=%u pending=%u "
                b"maps=%lld unmaps=%lld tx_bytes=%lld bidir_bytes=%lld errors=%d\n")
DRAIN = ("[  104.706330] shiba wlan: packet drain refs=1 packets=1024 pool=1024 pending=0 "
         "maps=3456 unmaps=3456 tx_bytes=0 bidir_bytes=0 errors=0\n")

# The host fixture never touches real system services, controls or firmware.
MODEL = r"""
set -eu
id() { echo 0; }
stat() {
    case "$2" in
        %T) echo tmpfs ;;
        %u:%a) echo 0:700 ;;
        *) command stat "$@" ;;
    esac
}
dmesg() { cat "$root/log"; }
systemctl() {
    if test "$fault" = busy; then echo active; else echo inactive; fi
}
iw() {
    test "$*" = 'reg reload'
    test "$fault" != reload
}
printf() {
    case "$1" in
        '13120000.pcie\n')
            ln -s "$driver" "$port/driver"
            echo bind >>"$root/ops" ;;
        'start\n'|'restart\n')
            test "$fault" != train
            ln -s "$root/bridge" "$pci/0000:00:00.0"
            ln -s "$root/radio" "$pci/0000:01:00.0"
            echo "${1:0:-2}" >>"$root/ops"
            echo 'MSI receiver ready hwirq=471 target=60ffe000 domains=4 masked=1 mapped=0' >>"$root/log" ;;
        'US\n')
            test "$fault" != probe
            test "$(cat "$param")" = "$fw"
            test "$(stat -c %a "$fw")" = 700
            test "$(find "$fw" -type f -perm 0400 | wc -l)" = 5
            test "$(find "$fw" -type l | wc -l)" = 2
            mkdir "$root/sys/bus/pci/drivers/pcieh"
            ln -s "$root/sys/bus/pci/drivers/pcieh" "$root/radio/driver"
            ln -s "$root/phy" "$root/sys/class/net/wlan0"
            touch "$root/radio/msi_irqs/1"
            echo US >>"$root/ops"
            if test "$fault" != country; then echo 'shiba wlan: firmware country verified' >>"$root/log"; fi
            echo 'shiba wlan: activation complete' >>"$root/log" ;;
        'stop\n')
            if test /proc/self/fd/1 -ef "$radio"; then
                echo release >>"$root/ops"
                test "$fault" != release || return 1
                rmdir "$root/sys/bus/pci/drivers/pcieh"
                rm "$root/radio/driver" "$root/sys/class/net/wlan0"
                if test "$fault" != irq; then rm "$root/radio/msi_irqs/1"; fi
                command printf '%s' "$drain" >>"$root/log"
                echo 'shiba wlan: radio released' >>"$root/log"
            else
                test /proc/self/fd/1 -ef "$port/link"
                echo stop >>"$root/ops"
                rm "$pci"/0000:*
                echo 'MSI receiver stopped hwirq=471 mapped=0 restored=1' >>"$root/log"
                if test "$fault" != drain; then
                    echo "radio cycle=$number irq=1 drained=1 restored=1" >>"$root/log"
                fi
                if test "$fault" != idle; then echo "$number" >"$port/ram_idle"; fi
            fi ;;
    esac
    command printf "$@"
}
"""


class Awake(unittest.TestCase):
    def setUp(self):
        self.base = activation["Activation"]()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        self.base.fixture()
        self.root = self.base.root
        (self.root / "sys/kernel/shiba_wifi_activate").rename(self.root / "sys/kernel/shiba_wifi_awake")
        (self.root / "radio/msi_irqs/1").unlink()
        self.base.mkdir("sys/class/ieee80211")
        self.base.write("bridge/vendor", b"0x144d\n")
        self.base.write("bridge/device", b"0xa5a5\n")
        self.log = self.base.write("log")
        self.ops = self.base.write("ops")
        self.payload = wifi["activation"](self.base.args, client)[1]

    def run_script(self, action, number=1, *, fault="", fail=False, locks=(), drain=DRAIN):
        guard = wifi["HELD_RADIO_GUARD" if locks else "RADIO_GUARD"]
        stage = wifi["activation_stage"](regdb, client) if action == "start" else ""
        command = awake["operation"](action, number, guard, stage, held=bool(locks))
        command = command.replace(str(client.with_name("iw")), "iw")
        command = re.sub(r"(?<!\w)/(sys|run|proc|nix)(?=/|\))",
                         lambda m: str(self.root) + m[0], command)
        # Only the two inherited descriptor identity tests use real procfs.
        for arg in ("$1", "$2"):
            path = "/proc/self/fd/" + arg
            command = command.replace(str(self.root) + path, path)
        fds = tuple(lock.fileno() for lock in locks)
        payload = self.payload if action == "start" else b""
        result = subprocess.run(["bash", "-c", MODEL + command, "shiba-freezer", *map(str, fds)],
                                pass_fds=fds, input=payload, timeout=15,
                                env={"root": str(self.root), "fault": fault, "drain": drain,
                                     "PATH": os.environ["PATH"]},
                                capture_output=True)
        self.assertEqual(result.stdout, b"")
        self.assertEqual(self.base.path.read_bytes(), self.base.original)
        self.assertFalse(list((self.root / "run").glob("shiba-fw.*")))
        self.assertEqual(bool(result.returncode), fail, result.stderr)

    def relay(self, action, number=1):
        script = Mock(spec=Path)
        script.__str__ = Mock(return_value=str(client))
        script.read_bytes.return_value = b"station"
        script.with_name.return_value = client.with_name("iw")
        boot = {"installed": lambda *_: "5" * 36, "installed_ssh": lambda _: ["fake"], "run": None}
        self.base.args.round = number
        return wifi["remote_action"](boot, self.root, {"usb_port": "1-2.1"}, self.root,
                                     script, action, self.base.get, self.base.remote, args=self.base.args)

    def test_relay(self):
        with (self.root / "config").open("a") as stream:
            stream.write("CONFIG_SHIBA_WLAN_AWAKE_TEST=y\n")
        self.base.write("Image", activation["notes"] + DRAIN_MARKER)
        self.assertTrue(self.relay("awake-start", 2)["activated"])
        command, data = self.base.remote.call_args.args
        self.assertEqual(data, self.payload)
        self.assertIn("number=2", command[-1])
        self.assertIn("shiba_wifi_awake", command[-1])
        self.base.remote.side_effect = [
            activation["notes"], b'{"ok":true,"active":false,"associated":false,"ipv4":false}', b""]
        self.assertFalse(self.relay("awake-stop", 2)["activated"])
        command, data = self.base.remote.call_args.args
        self.assertFalse(data)
        self.assertIn("ram_idle", command[-1])
        self.assertNotIn("reg reload", command[-1])
        self.base.get.assert_not_called()

    def test_relay_requires_one_packet_drain_marker(self):
        with (self.root / "config").open("a") as stream:
            stream.write("CONFIG_SHIBA_WLAN_AWAKE_TEST=y\n")
        for marker in (b"", DRAIN_MARKER * 2, DRAIN_MARKER.rstrip(),
                       DRAIN_MARKER.replace(b"pool=%u", b"pool=%d"),
                       DRAIN_MARKER + b"shiba wlan: packet drain old\n"):
            self.base.write("Image", activation["notes"] + marker)
            for action in ("awake-start", "awake-stop"):
                with self.subTest(action=action, marker=marker):
                    self.base.remote.reset_mock()
                    with self.assertRaises(ValueError):
                        self.relay(action)
                    self.assertEqual(self.base.remote.call_count, 1)
                    self.base.get.assert_not_called()

    def test_relay_separation(self):
        for action in ("awake-start", "awake-stop"):
            with self.assertRaises(ValueError):
                self.relay(action)
        with (self.root / "config").open("a") as stream:
            stream.write("CONFIG_SHIBA_WLAN_AWAKE_TEST=y\n")
        for action in ("provision", "unprovision", "cycle", "activate", "deactivate"):
            with self.assertRaises(ValueError):
                self.relay(action)
        with (self.root / "config").open("a") as stream:
            stream.write("CONFIG_SUSPEND=y\n")
        with self.assertRaises(ValueError):
            self.relay("awake-start")
        self.base.get.assert_not_called()
        self.base.remote.assert_not_called()

    def test_repeat(self):
        for n in range(1, 9):
            self.run_script("start", n)
            self.run_script("stop", n)
        self.assertEqual(self.ops.read_text().split(),
                         ["bind", "start", "US", "release", "stop"] +
                         ["restart", "US", "release", "stop"] * 7)

    @contextmanager
    def worker_locks(self):
        state = self.root / "run/shiba-station"
        with (state / "provision.lock").open("a") as provision, (state / "lock").open("a") as operation:
            locks = provision, operation
            for lock in locks:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield locks

    def test_held_locks_survive_stop_and_restart(self):
        self.run_script("start")
        with self.worker_locks() as locks:
            for action, number in (("stop", 1), ("start", 2)):
                self.run_script(action, number, locks=locks)
                for lock in locks:
                    with open(lock.name, "a") as other, self.assertRaises(BlockingIOError):
                        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.run_script("stop", 2)
        self.assertEqual(self.ops.read_text().split(),
                         ["bind", "start", "US", "release", "stop", "restart", "US", "release", "stop"])

    def test_held_locks_verify_both_files_and_exclusivity(self):
        self.run_script("start")
        with self.worker_locks() as locks:
            for i, lock in enumerate(locks):
                # Neither an unrelated file nor a separate open of a busy
                # lock may stand in for the worker's open file description.
                for path in (self.root / "unrelated", Path(lock.name)):
                    with self.subTest(slot=i, file=path.name), path.open("a") as other:
                        supplied = list(locks)
                        supplied[i] = other
                        self.run_script("stop", locks=supplied, fail=True)
                        self.assertEqual(self.ops.read_text().split(), ["bind", "start", "US"])

    def test_input(self):
        for args in (("other", 1), ("start", 0), ("stop", 9), ("start", True), ("start", 1.5)):
            with self.assertRaises(ValueError):
                awake["operation"](*args, "", "stage")
        with self.assertRaises(ValueError):
            awake["operation"]("start", 1, "", "")

    def test_boot_profile_mismatch(self):
        self.base.write("sys/kernel/shiba_wifi_activate", mode=0o200)
        self.run_script("start", fail=True)
        self.assertFalse(self.ops.read_bytes())

    def test_drain_sequence(self):
        self.run_script("start")
        self.run_script("stop")
        self.log.write_bytes(self.log.read_bytes().replace(b"cycle=1", b"cycle=3"))
        self.run_script("start", 2, fail=True)
        self.assertEqual(self.ops.read_text().split(), ["bind", "start", "US", "release", "stop"])

    def test_empty_packet_pool(self):
        self.run_script("start")
        self.run_script("stop", drain=DRAIN.split("] ")[1].replace("1024", "0").replace("3456", "1"))
        self.run_script("start", 2)
        self.run_script("stop", 2, drain=DRAIN.replace("packets=1024", "packets=-5"))

    def test_freezer_stop_requires_packet_drain(self):
        self.run_script("start")
        with self.worker_locks() as locks:
            self.run_script("stop", locks=locks, drain="", fail=True)
        self.assertTrue((self.root / "run/shiba-station/awake-attempt").is_dir())

    def test_packet_drain_fields(self):
        self.run_script("start")
        self.run_script("stop")
        log = self.log.read_text()
        for bad in (
            "", DRAIN * 2, DRAIN.rstrip() + " extra\n", DRAIN.replace(" pending=0", ""),
            DRAIN.replace("refs=1", "refs=2"), DRAIN.replace("packets=1024", "packets=x"),
            DRAIN.replace("1024", "-1"), DRAIN.replace("3456", "0"), DRAIN.replace("3456", "x"),
            DRAIN.replace("unmaps=3456", "unmaps=3455"),
            DRAIN.replace("maps=3456 unmaps=3456", "maps=9007199254740992 unmaps=9007199254740993"),
            DRAIN + DRAIN.replace("refs=1", "refs=0"),
            *(DRAIN.replace(field + "=0", field + "=1")
              for field in ("pending", "tx_bytes", "bidir_bytes", "errors")),
        ):
            with self.subTest(report=bad):
                self.log.write_text(log.replace(DRAIN, bad))
                self.run_script("start", 2, fail=True)

    def test_packet_drain_order(self):
        for n in (1, 2):
            self.run_script("start", n)
            self.run_script("stop", n)
        log = self.log.read_text()
        active = "shiba wlan: activation complete\n"
        released = "shiba wlan: radio released\n"
        for bad in (
            log.replace(active + DRAIN, DRAIN + active, 1),
            log.replace(DRAIN + released, released + DRAIN, 1),
            log.replace(DRAIN, "", 1).replace(DRAIN, DRAIN * 2),
        ):
            with self.subTest(log=bad):
                self.log.write_text(bad)
                self.run_script("start", 3, fail=True)

    def test_wrong_order(self):
        self.run_script("start", 2, fail=True)
        self.run_script("stop", fail=True)
        self.run_script("start")
        self.run_script("stop", 2, fail=True)
        self.run_script("stop")
        self.run_script("start", fail=True)
        self.assertEqual(self.ops.read_text().split(), ["bind", "start", "US", "release", "stop"])

    def test_profile_and_station(self):
        self.run_script("start", fault="busy", fail=True)
        self.base.write("run/shiba-station/profile")
        self.run_script("start", fail=True)
        self.assertFalse(self.ops.read_bytes())

    def test_active_network(self):
        self.run_script("start")
        self.base.write("phy/flags", b"0x1003\n")
        self.run_script("stop", fail=True)
        self.assertEqual(self.ops.read_text().split(), ["bind", "start", "US"])

    def test_bad_upload(self):
        self.payload[65] ^= 1
        self.run_script("start", fail=True)
        self.assertFalse(self.ops.read_bytes())

    def test_failed_country_check_unwinds_and_latches(self):
        self.run_script("start", fault="country", fail=True)
        self.run_script("start", 2, fail=True)
        self.assertEqual(self.ops.read_text().split(), ["bind", "start", "US", "release", "stop"])

    def test_failed_reload(self):
        self.run_script("start", fault="reload", fail=True)
        self.run_script("start", fail=True)
        self.assertFalse(self.ops.read_bytes())

    def test_failed_release(self):
        self.run_script("start")
        self.run_script("stop", fault="release", fail=True)
        self.run_script("stop", fail=True)
        self.assertEqual(self.ops.read_text().split(), ["bind", "start", "US", "release"])

    def test_leftover_irq(self):
        self.run_script("start")
        self.run_script("stop", fault="irq", fail=True)
        self.assertEqual(self.ops.read_text().split(), ["bind", "start", "US", "release"])

    def test_missing_drain(self):
        self.run_script("start")
        self.run_script("stop", fault="drain", fail=True)

    def test_idle_count(self):
        self.run_script("start")
        self.run_script("stop", fault="idle", fail=True)


if __name__ == "__main__":
    unittest.main()
