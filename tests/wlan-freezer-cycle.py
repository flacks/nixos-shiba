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
        self.timing = self.folder / "timing"
        self.report = b"Locked\nThaw uptime=99.95\nStorage verified\n"
        self.times = [b"100.05", b"100.27", b"101.00"]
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
            os=SimpleNamespace(fsencode=os.fsencode, sync=self.sync, fchmod=os.fchmod),
            subprocess=SimpleNamespace(run=self.run_child, DEVNULL=subprocess.DEVNULL, PIPE=subprocess.PIPE))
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
        if s.fault == "remove-runner":
            (self.folder / "freezer").unlink()
        s.active = False
        s.flags.write_text("0x1002")
        s.station["ROUTED"].unlink()
        s.control.unlink()
        return b""

    def run_child(self, args, **kwargs):
        if args[0] != "systemd-inhibit":
            return self.radio(args, **kwargs)
        s = self.station
        options = {"phosh-cycle": ["--wifi-resume"], "phosh-power-cycle": ["--wifi-resume-power"],
                   "phosh-rejoin": ["--wifi-cycles", str(self.number)],
                   "phosh-wifi-callbacks": ["--wifi-callbacks", str(self.number)],
                   "phosh-wifi-callbacks-power": ["--wifi-callbacks-power", "1"],
                   "phosh-wifi-callbacks-unplugged": ["--wifi-callbacks-unplugged", str(self.number)],
                   "phosh-wifi-callbacks-unplugged-power": ["--wifi-callbacks-unplugged-power", str(self.number)],
                   "phosh-wifi-meter": ["--wifi-meter", str(self.number)],
                   "phosh-wifi-meter-long": ["--wifi-meter-long", str(self.number)],
                   "phosh-wifi-ticks": ["--wifi-ticks", str(self.number)],
                   "phosh-wifi-domains": ["--wifi-domains", str(self.number)],
                   "phosh-wifi-gpu-meter": ["--wifi-gpu-meter", str(self.number)],
                   "phosh-wifi-main-meter": ["--wifi-main-meter", str(self.number)],
                   "phosh-endurance": ["--wifi-endurance", str(self.number)],
                   "phosh-unplugged": ["--wifi-unplugged", str(self.number)],
                   "phosh-power-rejoin": ["--wifi-cycles-power", "1"]}
        capture = self.phosh.endswith("-rejoin") or self.phosh in (
            "phosh-endurance", "phosh-unplugged", "phosh-wifi-callbacks", "phosh-wifi-callbacks-power",
            "phosh-wifi-callbacks-unplugged", "phosh-wifi-callbacks-unplugged-power",
            "phosh-wifi-meter", "phosh-wifi-meter-long", "phosh-wifi-ticks", "phosh-wifi-domains",
            "phosh-wifi-gpu-meter", "phosh-wifi-main-meter")
        self.assertEqual(args, ["systemd-inhibit", "--what=handle-power-key", "--mode=block",
                                "--who=shiba-keys", "--why=WiFi-resume", "bash",
                                "-s", "--", *options[self.phosh]])
        self.assertEqual(kwargs, dict(check=True, timeout=255, input=b"run freezer\n",
                                      stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL))
        self.assertFalse(s.active or s.station["SYS"].exists() or self.bridge.exists())
        self.assertEqual(int((self.port / "ram_idle").read_text()), self.number)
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
        return SimpleNamespace(stdout=self.report if capture else None)

    def radio(self, args, *, input, pass_fds, check, timeout, stdout, stderr):
        s = self.station
        s.service.no_payload(args)
        action = args[5]
        self.assertEqual(args, ["timeout", "--kill-after=8s", "55s", "bash", "-c",
                                action, "shiba-freezer", "41", "42"])
        self.assertEqual(pass_fds, LOCKS)
        self.assertTrue(check and 63 < timeout <= 65)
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
        read = Path.read_bytes

        def read_attr(path):
            if path != s.proc / "uptime":
                return read(path)
            self.assertTrue(self.phosh.endswith("-rejoin"))
            self.assertEqual(s.history[-1], {3: "phosh", 2: "radio-start", 1: "launch"}[len(self.times)])
            if len(self.times) == 1 and s.fault == "existing-timing":
                self.timing.write_bytes(b"prior\n")
            return self.times.pop(0) + b" 900.05\n"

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
            with patch.object(Path, "read_bytes", read_attr), patch.object(
                    Path, "write_text", write_attr), patch.object(
                    Path, "is_socket", lambda p: p == s.control and p.exists()):
                self.worker["freezer_cycle"](s.boot, s.station, s.wifi, self.number,
                                             LOCKS, self.stream, self.folder, phosh=self.phosh)
        finally:
            self.assertEqual(self.timeout.read_text(), original)
            self.assertFalse(s.station["CONFIG"].exists())
            s.boot["crypt"].assert_not_called()
            s.boot["check_installed"].assert_not_called()
            if self.phosh not in ("phosh-rejoin", "phosh-power-rejoin"):
                self.assertFalse(self.timing.exists())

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
        (self.folder / "freezer").write_bytes(b"run freezer\n")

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

    def rejoin_trial(self, number, mode="phosh-rejoin"):
        self.phosh_trial(mode)
        self.number = number
        for i in range(1, number):
            self.log += (b"shiba-wlan-host 13120000.pcie: radio cycle=%d irq=1 drained=1 restored=1\n" % i +
                         b"[  23.123456] shiba-wlan-host 13120000.pcie: phosh idle cycle=%d begin\n" % i +
                         b"phosh freezer begin host idle\nphosh freezer thawed host idle\n"
                         b"phosh Wi-Fi restart after thaw\nshiba wlan: activation complete\n")

    def check_intervals(self, expected=b"100 220 730\n"):
        self.exercise()
        self.assertEqual(self.station.history, ["stop", "dns", "radio-stop", "phosh",
                                                "radio-start", "launch"])
        self.assertTrue(self.station.station["ready"]())
        self.assertFalse(self.proof.exists())
        self.assertEqual(self.times, [])
        self.assertEqual(self.timing.read_bytes(), expected)
        self.assertEqual(self.timing.stat().st_mode & 0o777, 0o600)

    def test_timed_first(self):
        self.rejoin_trial(1)
        self.check_intervals()

    def test_relay_removed_runner_after_stop(self):
        self.rejoin_trial(1)
        self.station.fault = "remove-runner"
        self.check_intervals()

    def test_empty_runner_before_stop(self):
        self.rejoin_trial(1)
        (self.folder / "freezer").write_bytes(b"")
        self.refused()
        self.assertTrue(self.station.active)
        self.assertEqual(self.station.history, [])

    def test_timed_power(self):
        self.rejoin_trial(1, "phosh-power-rejoin")
        self.check_intervals()

    def test_timed_second(self):
        self.rejoin_trial(2)
        self.times = [b"99.95"] * 3
        self.check_intervals(b"0 0 0\n")

    def test_timed_third(self):
        self.rejoin_trial(3)
        self.check_intervals()

    def test_cycle_arguments(self):
        parse = self.worker["cycle_arguments"]
        self.assertEqual(parse(["5"]), (None, 5))
        self.assertEqual(parse(["phosh-cycle"]), ("phosh-cycle", 1))
        self.assertEqual(parse(["phosh-rejoin", "3"]), ("phosh-rejoin", 3))
        self.assertEqual(parse(["phosh-power-rejoin", "1"]), ("phosh-power-rejoin", 1))
        for args in (["phosh-cycle", "1"], ["phosh-rejoin"], ["phosh-rejoin", "01"],
                     ["phosh-rejoin", "0"], ["phosh-rejoin", "4"], ["unknown", "3"],
                     ["phosh-power-rejoin", "2"], ["phosh-endurance", "1"], ["phosh-endurance", "30"],
                     ["phosh-unplugged", "1"], ["phosh-wifi-callbacks", "1"], ["phosh-wifi-callbacks-power", "1"],
                     ["phosh-wifi-callbacks-unplugged", "1"], ["phosh-wifi-callbacks-unplugged-power", "1"],
                     ["phosh-wifi-meter", "1"], ["phosh-wifi-meter-long", "1"], ["phosh-wifi-ticks", "1"],
                     ["phosh-wifi-domains", "1"], ["phosh-wifi-gpu-meter", "1"], ["phosh-wifi-main-meter", "1"]):
            with self.subTest(args=args), self.assertRaises(ValueError):
                parse(args)

    def test_timed_reject_bad_history(self):
        self.rejoin_trial(3)
        for marker in (b"activation complete", b"radio cycle=", b"irq=1", b"drained=1", b"restored=1",
                       b"phosh idle cycle=2 begin", b"phosh freezer thawed", b"phosh Wi-Fi restart"):
            with self.subTest(marker=marker), patch.object(self, "log", self.log.replace(marker, b"", 1)):
                self.refused()
        for extra in (b"task freezer cycle=1", b"phosh idle cycle=1 begin", b"phosh Wi-Fi restart after thaw",
                      b"phosh freezer thawed host idle", b"radio cycle=3 irq=1 drained=1 restored=1"):
            with self.subTest(extra=extra), patch.object(self, "log", self.log + extra):
                self.refused()
        self.assertTrue(self.station.active)
        self.assertEqual(self.station.history, [])

    def test_timed_reject_unsupported_round(self):
        for n, action in ((2, "phosh-power-rejoin"), (4, "phosh-rejoin"), (1, "phosh-endurance"),
                          (1, "phosh-unplugged"), (1, "phosh-wifi-callbacks"), (1, "phosh-wifi-callbacks-power"),
                          (1, "phosh-wifi-callbacks-unplugged"), (1, "phosh-wifi-callbacks-unplugged-power"),
                          (1, "phosh-wifi-meter"), (1, "phosh-wifi-meter-long"), (1, "phosh-wifi-ticks"),
                          (1, "phosh-wifi-domains"), (1, "phosh-wifi-gpu-meter"), (1, "phosh-wifi-main-meter")):
            self.rejoin_trial(n, action)
            self.refused()
        self.assertEqual(self.station.history, [])

    def test_timed_reject_stale_output(self):
        self.rejoin_trial(1)
        self.timing.touch()
        self.refused()
        self.timing.unlink()
        self.timing.symlink_to(self.folder / "missing")
        self.refused()
        self.assertEqual(self.station.history, [])

    def test_timed_exclusive_output(self):
        self.rejoin_trial(1)
        self.aborted("existing-timing", "launch")
        self.assertEqual(self.timing.read_bytes(), b"prior\n")

    def test_timed_reject_bad_thaw(self):
        for report in (b"", self.report * 2, b"Thaw uptime=3x73\n", b"Thaw uptime=45.1\n",
                       b"Thaw uptime=-1.20\n", b"Thaw uptime=33.234\n", self.report + b"Thaw uptime=?\n"):
            with self.subTest(report=report), self.assertRaises(ValueError):
                self.worker["thaw_timestamp"](report)
        self.rejoin_trial(1)
        self.report *= 2
        self.aborted(None, "phosh")
        self.assertFalse(self.timing.exists())

    def test_timed_reject_future_thaw(self):
        self.rejoin_trial(2)
        self.times[0] = b"99.94"
        self.aborted(None, "phosh")
        self.assertFalse(self.timing.exists())

    def test_timed_reject_bad_activation_time(self):
        self.rejoin_trial(2)
        self.times[1] = b"100.000"
        self.aborted(None, "radio-start")
        self.assertFalse(self.timing.exists())

    def test_timed_reject_early_ready(self):
        self.rejoin_trial(3)
        self.times[2] = b"100.26"
        self.aborted(None, "launch")
        self.assertFalse(self.timing.exists())

    def test_timed_missing_network(self):
        self.rejoin_trial(1)
        self.aborted("no-ap", "launch")
        self.assertFalse(self.timing.exists())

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
