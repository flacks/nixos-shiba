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
PKTID_MARKER = b"shiba wlan: pktid map=%s posted=%u returned=%u reclaimed=%u errors=%u\n"
BATCH_MARKER = b"shiba wlan: rx batch mapped=%u empty=%u tail=%u\n"
DRAIN_MARKER = (b"shiba wlan: packet drain refs=%d packets=%d pool=%u pending=%u "
                b"maps=%lld unmaps=%lld tx_bytes=%lld bidir_bytes=%lld errors=%d\n")
PACKET_MARKERS = (PKTID_MARKER, BATCH_MARKER, DRAIN_MARKER)
CTRL = "[  104.706300] shiba wlan: pktid map=ctrl posted=100 returned=30 reclaimed=70 errors=0\n"
BATCH = "[  104.706305] shiba wlan: rx batch mapped=2048 empty=0 tail=0\n"
RX = "[  104.706310] shiba wlan: pktid map=rx posted=2048 returned=0 reclaimed=2048 errors=0\n"
TX = "[  104.706320] shiba wlan: pktid map=tx posted=5376 returned=5376 reclaimed=0 errors=0\n"
MAPS = CTRL + BATCH + RX + TX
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

    def run_script(self, action, number=1, *, fault="", fail=False, locks=(), maps=MAPS, drain=DRAIN,
                   resume=False, endurance=False):
        guard = wifi["HELD_RADIO_GUARD" if locks else "RADIO_GUARD"]
        stage = wifi["activation_stage"](regdb, client) if action == "start" else ""
        command = awake["operation"](action, number, guard, stage, held=bool(locks), endurance=endurance)
        if resume:
            self.base.args.round = number
            command, frames = wifi["awake_radio"]("awake-" + action, self.base.args, client, resume=True)
            self.assertEqual(frames, self.payload if action == "start" else b"")
            command = wifi["RESUME_BOOT"] + command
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
                                env={"root": str(self.root), "fault": fault, "drain": maps + drain,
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
        self.base.write("Image", activation["notes"] + b"\0".join(PACKET_MARKERS))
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

    def test_relay_requires_one_of_each_packet_marker(self):
        with (self.root / "config").open("a") as stream:
            stream.write("CONFIG_SHIBA_WLAN_AWAKE_TEST=y\n")
        for marker in PACKET_MARKERS:
            for bad in (b"", marker * 2, marker.rstrip(), marker.replace(b"%u", b"%d"),
                        marker + marker.split(b"=")[0] + b"=old\n"):
                image = b"\0".join(PACKET_MARKERS).replace(marker, bad)
                self.base.write("Image", activation["notes"] + image)
                for action in ("awake-start", "awake-stop"):
                    with self.subTest(action=action, image=image):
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

    def test_resume_relay(self):
        config = self.root / "config"
        added = (b"CONFIG_SHIBA_WLAN_AWAKE_TEST=y\nCONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST=y\n"
                 b"CONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST=y\nCONFIG_SHIBA_PHOSH_FREEZER_TEST=y\n"
                 b"CONFIG_PM_SLEEP=y\nCONFIG_FW_CACHE=y\nCONFIG_SHIBA_WLAN_MSI=y\n")
        self.base.write(config, config.read_bytes() + added)
        original = activation["notes"] + b"\0".join(PACKET_MARKERS)
        self.base.write("Image", original)
        with self.assertRaises(ValueError):
            self.relay("awake-start")
        self.base.write("Image", original + b"phosh Wi-Fi restart after thaw\n")
        for n in (1, 2):
            self.assertTrue(self.relay("awake-start", n)["activated"])
            script = self.base.remote.call_args.args[0][-1]
            self.assertIn("shiba.phosh_wifi_resume=1", script)
            self.assertEqual("rmdir /run/shiba-phosh-thawed" in script, n == 2)
        for action in ("awake-start", "awake-stop", "cycle", "provision", "activate"):
            with self.assertRaises(ValueError):
                self.relay(action, 3)
        self.base.get.assert_not_called()

    def test_resume_needs_third_thaw(self):
        self.run_script("start", resume=True, fail=True)
        self.base.write("proc/cmdline", b"pcie_aspm=off shiba.phosh_wifi_resume=1 systemd.mask=shiba-wifi-boot.service\n")
        self.run_script("start", resume=True)
        self.run_script("stop", resume=True)
        self.base.write(self.base.link.with_name("freezer_test"))
        self.base.write("sys/power/state", b"\n")
        self.base.write("sys/power/pm_freeze_timeout", b"20000\n")
        self.run_script("start", 2, resume=True, fail=True)
        token = self.base.mkdir("run/shiba-phosh-thawed")
        self.run_script("start", 2, resume=True, fail=True)
        with self.log.open("a") as stream:
            stream.write("phosh freezer thawed host idle\n" * 2)
            stream.write("phosh idle cycle=3 begin\nphosh freezer thawed host idle\n")
        self.run_script("start", 2, resume=True)
        self.assertFalse(token.exists())
        self.run_script("stop", 2, resume=True)
        self.assertEqual(self.ops.read_text().split(),
                         ["bind", "start", "US", "release", "stop", "restart", "US", "release", "stop"])

    def test_repeat(self):
        for n in range(1, 9):
            self.run_script("start", n)
            self.run_script("stop", n)
        self.assertEqual(self.ops.read_text().split(),
                         ["bind", "start", "US", "release", "stop"] +
                         ["restart", "US", "release", "stop"] * 7)

    def test_endurance(self):
        for n in range(1, 32):
            self.run_script("start", n, endurance=True)
            self.run_script("stop", n, endurance=True)
        self.assertEqual(self.ops.read_text().split(),
                         ["bind", "start", "US", "release", "stop"] +
                         ["restart", "US", "release", "stop"] * 30)
        for n, endurance in ((9, False), (31, False), (31, 1), (32, True)):
            with self.assertRaises(ValueError):
                awake["operation"]("stop", n, "", "", endurance=endurance)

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

    def test_freezer_stop_requires_all_packet_maps(self):
        self.run_script("start")
        with self.worker_locks() as locks:
            self.run_script("stop", locks=locks, maps=CTRL + BATCH + RX, fail=True)
        self.assertTrue((self.root / "run/shiba-station/awake-attempt").is_dir())

    def test_freezer_stop_requires_rx_batch(self):
        self.run_script("start")
        with self.worker_locks() as locks:
            self.run_script("stop", locks=locks, maps=CTRL + RX + TX, fail=True)
        self.assertTrue((self.root / "run/shiba-station/awake-attempt").is_dir())

    def test_packet_map_limits(self):
        self.run_script("start")
        maps = (CTRL.split("] ")[1] + BATCH + RX + TX).replace("2048", "4294967295").replace("5376", "4294967295")
        self.run_script("stop", maps=maps)

    def test_unused_tx_table(self):
        self.run_script("start")
        empty = TX.replace("5376", "0")
        self.run_script("stop", maps=CTRL + BATCH + RX + empty)
        log = self.log.read_text()
        for bad in (empty.replace("returned=0", "returned=1"),
                    empty.replace("posted=0", "posted=00")):
            self.log.write_text(log.replace(empty, bad))
            self.run_script("start", 2, fail=True)
        self.log.write_text(log.replace(RX, RX.replace("2048", "0")))
        self.run_script("start", 2, fail=True)

    def test_rx_batch_cleanup(self):
        # If the second buffer of an aggregate fails, return the first ID.
        rollback = RX.replace("returned=0 reclaimed=2048", "returned=1 reclaimed=2047")
        for n, (counts, rx) in enumerate((
            ("mapped=2051 empty=1 tail=2", RX),
            ("mapped=2050 empty=1 tail=2", rollback),
            ("mapped=2049 empty=2 tail=0", rollback),
        ), 1):
            self.run_script("start", n)
            self.run_script("stop", n, maps=CTRL + "shiba wlan: rx batch " + counts + "\n" + rx + TX)

    def test_impossible_rx_rollback(self):
        self.run_script("start")
        self.run_script("stop")
        log = self.log.read_text()
        returned = RX.replace("returned=0 reclaimed=2048", "returned=2048 reclaimed=0")
        for counts, rx in (
            ("mapped=2050 empty=1 tail=2", RX),          # No ID returned.
            ("mapped=2048 empty=0 tail=2", returned),   # Two IDs for one failed pair.
            ("mapped=2049 empty=1 tail=1", returned),   # Neither group has a pair.
            ("mapped=4096 empty=0 tail=4096", returned),  # No successful post.
        ):
            with self.subTest(report=counts):
                self.log.write_text(log.replace(BATCH + RX, "shiba wlan: rx batch " + counts + "\n" + rx))
                self.run_script("start", 2, fail=True)

    def test_rx_batch_fields(self):
        self.run_script("start")
        self.run_script("stop")
        log = self.log.read_text()
        for bad in (
            "", BATCH * 2, "noise " + BATCH, BATCH.rstrip() + " extra\n",
            BATCH.replace(" empty=0", ""), BATCH + "shiba wlan: rx batch invalid\n",
            BATCH.replace("2048", "02048"), BATCH.replace("empty=0", "empty=00"),
            BATCH.replace("tail=0", "tail=-1"), BATCH.replace("2048", "0"),
            BATCH.replace("2048", "2047"), BATCH.replace("2048", "2049"),
            BATCH.replace("2048", "2052").replace("empty=0 tail=0", "empty=1 tail=2"),
            BATCH.replace("empty=0 tail=0", "empty=1024 tail=1025"),
            BATCH.replace("2048", "4294967296").replace("tail=0", "tail=4294967295"),
            BATCH.replace("2048", "4294967295").replace("empty=0 tail=0", "empty=4294967295 tail=1"),
            BATCH.replace("empty=0", "empty=4294967296"), BATCH.replace("tail=0", "tail=4294967296"),
        ):
            with self.subTest(report=bad):
                self.log.write_text(log.replace(BATCH, bad))
                self.run_script("start", 2, fail=True)

    def test_packet_map_fields(self):
        self.run_script("start")
        self.run_script("stop")
        log = self.log.read_text()
        for bad in (
            "noise " + CTRL, CTRL.rstrip() + " more\n", CTRL.replace("ctrl", "other"),
            CTRL.replace("returned=30 ", ""), CTRL.replace("errors=0", "errors=1"),
            CTRL.replace("posted=100", "posted=0100"), CTRL.replace("returned=30", "returned=+30"),
            CTRL.replace("reclaimed=70", "reclaimed=070"), CTRL.replace("errors=0", "errors=00"),
            CTRL.replace("100", "99"), CTRL.replace("100", "101"),
            CTRL.replace("100", "0").replace("30", "0").replace("70", "0"),
            CTRL.replace("100", "4294967296").replace("returned=30", "returned=4294967226"),
            CTRL + "shiba wlan: pktid invalid\n",
        ):
            with self.subTest(report=bad):
                self.log.write_text(log.replace(CTRL, bad))
                self.run_script("start", 2, fail=True)

    def test_packet_map_order(self):
        for n in (1, 2):
            self.run_script("start", n)
            self.run_script("stop", n)
        log = self.log.read_text()
        active = "shiba wlan: activation complete\n"
        for bad in (
            log.replace(MAPS, "", 1),
            log.replace(RX, "", 1),
            log.replace(TX, TX * 2, 1),
            log.replace(MAPS, RX + BATCH + CTRL + TX, 1),
            log.replace(MAPS, CTRL + BATCH + TX + RX, 1),
            log.replace(CTRL + BATCH, BATCH + CTRL, 1),
            log.replace(BATCH + RX, RX + BATCH, 1),
            log.replace(BATCH, "", 1).replace(BATCH, BATCH * 2),
            log.replace(active + CTRL, CTRL + active, 1),
            log.replace(TX + DRAIN, DRAIN + TX, 1),
            log.replace(RX, "", 1).replace(RX, RX * 2),
        ):
            with self.subTest(log=bad):
                self.log.write_text(bad)
                self.run_script("start", 3, fail=True)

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
        released = "shiba wlan: radio released\n"
        for bad in (
            log.replace(MAPS + DRAIN, DRAIN + MAPS, 1),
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
