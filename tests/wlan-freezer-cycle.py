#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Model USB station teardown, task freezing and a fresh radio lifetime."""

from io import BytesIO
import os
from pathlib import Path
import runpy
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


fixture = runpy.run_path(str(Path(__file__).with_name("wlan-station-cycle.py")))
LOCKS = (41, 42)


class FreezerCycle(unittest.TestCase):
    def setUp(self):
        self.station = s = fixture["StationCycle"]()
        self.addCleanup(s.doCleanups)
        s.setUp()
        self.worker = worker = s.cycle.__globals__
        self.folder = s.service.root
        self.phosh = None
        self.proof = worker["THAWED"] = self.folder / "shiba-phosh-thawed"
        for name in ("PORT", "PCI", "POWER", "WATCHDOG"):
            worker[name] = self.folder / name
            worker[name].mkdir()
        self.bridge = worker["PCI"] / "bridge"
        self.bridge.touch()
        self.port = worker["PORT"]
        self.attr = self.port / "freezer_test"
        self.attr.touch()
        self.timeout = worker["POWER"] / "pm_freeze_timeout"
        self.timeout.write_text("20000\n")
        (worker["POWER"] / "state").touch()
        self.left = worker["WATCHDOG"] / "timeleft"
        self.left.write_text("35\n")
        (worker["WATCHDOG"] / "state").write_text("active\n")
        for action in ("stop", "start"):
            (self.folder / action).write_text(action)
        self.seconds = 1
        self.number = 7
        self.log = b"shiba wlan: activation complete\n"
        for n in range(1, self.number):
            self.log += f"task freezer cycle={n} thawed host idle\n".encode()
            self.log += b"shiba wlan: activation complete\n"
        self.payload = s.service.payload
        worker.update(
            time=SimpleNamespace(monotonic=lambda: s.clock),
            os=SimpleNamespace(fsencode=os.fsencode, sync=self.sync),
            subprocess=SimpleNamespace(run=self.run_child, DEVNULL=subprocess.DEVNULL))
        s.station["run"] = self.command
        # The USB worker must never fall back to B's stored credentials.
        s.boot["crypt"] = Mock(side_effect=AssertionError)
        s.boot["check_installed"] = Mock(side_effect=AssertionError)
        self.errors = (ValueError, OSError, subprocess.CalledProcessError,
                       s.station["Refused"])

    def command(self, *args, **kwargs):
        s = self.station
        if args == ("dmesg",):
            self.assertTrue(s.active)
            self.assertEqual(self.stream.read(), b"")
            return self.log
        if args != ("systemctl", "stop", s.station["UNIT"]):
            return s.command(*args, **kwargs)
        # The ordinary fixture expects a prior systemd-creds invocation.
        # The freezer worker instead consumes a complete request over stdin.
        self.assertEqual(self.stream.read(), b"")
        self.assertTrue(s.active)
        s.history.append("stop")
        s.active = False
        s.flags.write_text("0x1002")
        s.station["ROUTED"].unlink()
        s.control.unlink()
        return b""

    def run_child(self, args, **kwargs):
        if args[0] != "systemd-inhibit":
            return self.radio(args, **kwargs)
        s = self.station
        option = {"phosh-cycle": "--wifi-resume", "phosh-power-cycle": "--wifi-resume-power"}
        self.assertEqual(args, ["systemd-inhibit", "--what=handle-power-key", "--mode=block",
                                "--who=shiba-keys", "--why=WiFi-resume", "bash",
                                str(self.folder / "freezer"), option[self.phosh]])
        self.assertEqual(kwargs, dict(check=True, timeout=255, stdin=subprocess.DEVNULL,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        self.assertFalse(s.active or s.station["SYS"].exists() or self.bridge.exists())
        self.assertFalse(self.proof.exists())
        s.history.append("phosh")
        if s.fault == "phosh":
            raise subprocess.CalledProcessError(1, args)
        if s.fault == "no-proof":
            return
        if s.fault == "linked-proof":
            self.proof.symlink_to(self.folder)
            return
        self.proof.mkdir(mode=0o700)
        if s.fault == "busy-after":
            self.bridge.touch()
        if s.fault == "low-after":
            self.left.write_text("34")

    def radio(self, args, *, input, pass_fds, check, timeout, stdout, stderr):
        s = self.station
        s.service.no_payload(args)
        action = args[2]
        self.assertEqual(args, ["bash", "-c", action, "shiba-freezer", "41", "42"])
        self.assertEqual(pass_fds, LOCKS)
        self.assertTrue(check and 0 < timeout <= 65)
        self.assertEqual((stdout, stderr), (subprocess.DEVNULL,) * 2)
        self.assertFalse(s.active)
        self.assertFalse(s.station["INDEX"].exists())
        s.history.append("radio-" + action)
        if s.fault == "radio-" + action:
            raise subprocess.CalledProcessError(1, args)
        if action == "stop":
            self.assertFalse(input)
            if s.fault != "busy-pci":
                self.bridge.unlink()
            s.flags.unlink()
            s.station["SYS"].rmdir()
            (self.port / "ram_idle").write_text("2" if s.fault == "wrong-round" else str(self.number))
        else:
            self.assertEqual(action, "start")
            self.assertEqual(input, s.service.frames)
            self.assertEqual(self.timeout.read_text(), "20000\n")
            if self.phosh and s.fault != "unused-proof":
                self.proof.rmdir()
            s.station["SYS"].mkdir()
            self.bridge.touch()
            if s.fault != "stale-index":
                s.index += 1

    def sync(self):
        self.station.history.append("sync")
        if self.station.fault == "low-before":
            self.left.write_text("34")

    def exercise(self):
        s = self.station
        self.stream = BytesIO(self.payload)
        write = Path.write_text

        def write_attr(path, value):
            if path == self.timeout and value == "2000\n" and s.fault == "readback":
                return write(path, "2001\n")
            if path != self.attr:
                return write(path, value)
            self.assertEqual(value, "freeze\n")
            self.assertEqual(self.timeout.read_text(), "2000\n")
            self.assertFalse(s.active or s.station["SYS"].exists() or self.bridge.exists())
            s.history.append("freeze")
            s.tick(self.seconds)
            if s.fault == "write":
                raise OSError
            if s.fault == "short":
                return 6
            if s.fault == "low-after":
                self.left.write_text("34")
            if s.fault == "wrong-after":
                (self.port / "ram_idle").write_text("2")
            return len(value)

        original = self.timeout.read_text()
        try:
            with patch.object(Path, "write_text", write_attr), patch.object(
                    Path, "is_socket", lambda p: p == s.control and p.exists()):
                self.worker["freezer_cycle"](s.boot, s.station, s.wifi, self.number,
                                             LOCKS, self.stream, self.folder, phosh=self.phosh)
        finally:
            self.assertEqual(self.timeout.read_text(), original)
            self.assertFalse(s.station["CONFIG"].exists())
            s.boot["crypt"].assert_not_called()
            s.boot["check_installed"].assert_not_called()

    def test_rejoin(self):
        self.exercise()
        s = self.station
        self.assertEqual(s.history, ["stop", "dns", "radio-stop", "sync", "freeze",
                                     "radio-start", "launch"])
        self.assertEqual(s.index, 5)
        self.assertEqual(s.invocation, b"b" * 32)
        self.assertTrue(s.station["ready"]())

    def test_rejoin_after_writeback_interval(self):
        self.seconds = 6
        self.exercise()
        self.assertTrue(self.station.station["ready"]())

    def phosh_trial(self, mode="phosh-cycle"):
        self.phosh = mode
        self.number = 1
        self.log = b"shiba wlan: activation complete\n"
        (self.folder / "freezer").touch()

    def test_phosh_rejoin(self):
        self.phosh_trial()
        self.exercise()
        self.assertEqual(self.station.history, ["stop", "dns", "radio-stop", "phosh",
                                                "radio-start", "launch"])
        self.assertTrue(self.station.station["ready"]())
        self.assertFalse(self.proof.exists())

    def test_phosh_power_rejoin(self):
        self.phosh_trial("phosh-power-cycle")
        self.exercise()
        self.assertTrue(self.station.station["ready"]())
        self.assertFalse(self.proof.exists())

    def test_phosh_stale_or_incomplete(self):
        self.phosh_trial("unknown")
        self.refused()
        self.phosh = "phosh-cycle"
        for extra in (b"phosh idle cycle=1 begin", b"phosh freezer thawed host idle",
                      b"phosh Wi-Fi restart after thaw", b"radio cycle=1",
                      b"shiba wlan: activation complete"):
            with self.subTest(extra=extra), patch.object(self, "log", self.log + extra):
                self.refused()
        self.proof.mkdir()
        self.refused()
        self.proof.rmdir()
        self.proof.symlink_to(self.folder / "absent")
        self.refused()
        self.proof.unlink()
        (self.folder / "freezer").unlink()
        self.refused()
        self.assertTrue(self.station.active)
        self.assertEqual(self.station.history, [])

    def test_phosh_first_round_only(self):
        self.phosh = "phosh-cycle"
        (self.folder / "freezer").touch()
        self.refused()
        self.assertTrue(self.station.active)
        self.assertEqual(self.station.history, [])

    def test_phosh_failed_runner(self):
        self.phosh_trial()
        self.aborted("phosh", "phosh")

    def test_phosh_missing_proof(self):
        self.phosh_trial()
        self.aborted("no-proof", "phosh")

    def test_phosh_linked_proof(self):
        self.phosh_trial()
        self.aborted("linked-proof", "phosh")

    def test_phosh_unused_proof(self):
        self.phosh_trial()
        self.aborted("unused-proof", "radio-start")

    def test_phosh_busy_after(self):
        self.phosh_trial()
        self.aborted("busy-after", "phosh")

    def test_phosh_low_after(self):
        self.phosh_trial()
        self.aborted("low-after", "phosh")

    def refused(self):
        with self.assertRaises(self.errors):
            self.exercise()

    def test_stale_request_preserves_station(self):
        for extra in (b"shiba wlan: activation complete\n",
                      b"task freezer cycle=7 thawed host idle\n"):
            with self.subTest(extra=extra), patch.object(self, "log", self.log + extra):
                self.refused()
                self.assertTrue(self.station.active)
                self.assertEqual(self.station.history, [])

    def test_preflight(self):
        s = self.station
        for number in (0, 8):
            self.number = number
            self.refused()
        self.number = 1
        for bad in (b"", s.service.frames, b"x" * len(self.payload),
                    s.service.frames + b"invalid", s.service.frames + b"x" * 512):
            self.payload = bad
            self.refused()
        self.payload = s.service.payload
        for path, value in ((self.left, "34"), (self.timeout, "1000"),
                            (self.worker["POWER"] / "state", "freeze mem"),
                            (self.worker["WATCHDOG"] / "state", "inactive")):
            with self.subTest(path=path.name):
                old = path.read_text()
                path.write_text(value)
                self.refused()
                path.write_text(old)
        (s.station["RUN"] / "awake-attempt").mkdir()
        self.refused()
        self.assertEqual(s.history, [])
        self.assertTrue(s.active)

    def test_missing_ap_preserves_station(self):
        self.station.fault = "no-ap"
        self.refused()
        self.assertTrue(self.station.active)
        self.assertEqual(self.station.clock, self.seconds + 60)
        self.assertEqual(self.station.history.count("launch"), 1)

    def aborted(self, fault, last, seconds=1):
        self.station.fault = fault
        self.seconds = seconds
        self.refused()
        self.assertEqual(self.station.history[-1], last)

    def test_stale_dns(self):
        self.aborted("dns", "dns")

    def test_radio_stop_failure(self):
        self.aborted("radio-stop", "radio-stop")

    def test_wrong_idle_round(self):
        self.aborted("wrong-round", "radio-stop")

    def test_pci_still_active(self):
        self.aborted("busy-pci", "radio-stop")

    def test_watchdog_low_after_sync(self):
        self.aborted("low-before", "sync")

    def test_timeout_readback(self):
        self.aborted("readback", "sync")

    def test_freeze_write_error(self):
        self.aborted("write", "freeze")

    def test_short_freeze_write(self):
        self.aborted("short", "freeze")

    def test_premature_thaw(self):
        self.aborted(None, "freeze", 0.99)

    def test_delayed_thaw(self):
        self.aborted(None, "freeze", 12)

    def test_watchdog_low_after_thaw(self):
        self.aborted("low-after", "freeze")

    def test_idle_round_changed(self):
        self.aborted("wrong-after", "freeze")

    def test_retrain_failure(self):
        self.aborted("radio-start", "radio-start")

    def test_reused_interface(self):
        self.aborted("stale-index", "radio-start")

    def test_reused_service(self):
        self.aborted("same", "launch")


if __name__ == "__main__":
    unittest.main()
