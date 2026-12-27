#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise a provisioned station restart without real keys, services or radios."""

from contextlib import redirect_stderr, redirect_stdout
import io
from ipaddress import IPv4Interface
import os
from pathlib import Path
import runpy
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
LEASE = ("wlan0", "wlan0:shiba", IPv4Interface("198.51.100.2/24"))
ROUTED = '{"ip":"198.51.100.2"}'


class StationCycle(unittest.TestCase):
    def setUp(self):
        # Reuse the same synthetic provisioning, credential and firmware
        # boundaries that the boot service tests exercise.
        self.service = runpy.run_path(str(ROOT / "tests/wlan-boot-service.py"))["Service"]()
        self.addCleanup(self.service.doCleanups)
        self.service.setUp()
        self.service.install()
        self.boot = self.service.boot
        self.wifi = self.service.wifi
        self.station = self.service.station["execute"].__globals__
        self.cycle = runpy.run_path(str(ROOT / "tools/shiba-station-cycle.py"))["cycle"]

        root = self.service.root
        paths = {"RUN": "private", "INDEX": "private/ifindex", "CONTROL": "private/control",
                 "CONFIG": "private/profile", "ONLINE": "private/online", "ROUTED": "private/routing",
                 "SYS": "net", "NO6": "disable_ipv6", "OTHER": "external"}
        self.station.update({name: root / path for name, path in paths.items()})
        for key in ("RUN", "CONTROL", "SYS"):
            self.station[key].mkdir(mode=0o700)
        self.flags = self.station["SYS"] / "flags"
        self.control = self.station["CONTROL"] / "wlan0"
        self.station.update(
            run=self.command, identity=lambda: self.index, active=lambda: self.active,
            associated=lambda: self.active, guard_ssh=Mock(),
            addresses=lambda: [LEASE] if self.active or self.fault == "address" else [],
            defaults=lambda: [object()] if self.active or self.fault == "route" else [],
            routed=lambda spec: self.fault != "unrouted",
            time=SimpleNamespace(monotonic=lambda: self.clock, sleep=self.tick),
            socket=SimpleNamespace(), subprocess=SimpleNamespace())
        self.proc = root / "proc"
        self.cycle.__globals__.update(time=SimpleNamespace(sleep=self.pause), PROC=self.proc)
        for pid in ("101", "202"):
            path = self.proc / pid
            path.mkdir(parents=True)
            args = [b"python3", b"-IB", os.fsencode(self.station["SELF"]), b"_serve", b""]
            (path / "cmdline").write_bytes(b"\0".join(args))
        self.connected()

    def connected(self):
        self.station["INDEX"].write_text("4")
        self.station["ONLINE"].touch()
        self.station["ROUTED"].write_text(ROUTED)
        self.flags.write_text("0x1003")
        self.control.touch()
        self.index = 4
        self.active = True
        self.invocation = b"a" * 32
        self.pid = b"101"
        self.history = []
        self.fault = None
        self.clock = 0

    def tick(self, seconds):
        self.clock += seconds

    def pause(self, seconds):
        self.assertFalse(self.active)
        self.assertEqual(seconds, 5)
        self.history.append("pause")
        if self.fault == "index":
            self.index += 1
        if self.fault == "up":
            self.flags.write_text("0x1003")
        if self.fault == "late":
            self.station["ROUTED"].touch()

    def command(self, *args, **kwargs):
        # Exercise the installed stop, launch and wait logic. Model the
        # service's teardown and consumption of the temporary profile.
        self.service.no_payload((args, kwargs))
        s = self.station
        if args == ("systemctl", "show", "-p", "InvocationID", "--value", s["UNIT"]):
            self.assertTrue(self.active)
            return self.invocation + b"\n"
        if args == ("systemctl", "show", "-p", "MainPID", "--value", s["UNIT"]):
            self.assertTrue(self.active)
            return self.pid + b"\n"
        if args == ("systemctl", "stop", s["UNIT"]):
            self.assertTrue(self.active)
            self.assertIn("systemd-creds", self.service.calls)
            self.history.append("stop")
            if self.fault == "stop":
                raise s["Refused"]
            self.active = False
            self.flags.write_text("0x1002")
            s["ROUTED"].unlink()
            if self.fault != "control":
                self.control.unlink()
            return b""
        if args == ("resolvectl", "dns", "wlan0"):
            self.assertFalse(self.active)
            self.history.append("dns")
            return b"Link 4 (wlan0):" + (b" 198.51.100.3" if self.fault == "dns" else b"")
        self.assertEqual(args[0], "systemd-run")
        self.assertIn("--unit=" + s["UNIT"], args)
        self.assertFalse(self.active)
        self.assertTrue(s["ONLINE"].is_file())
        self.assertEqual(s["CONFIG"].read_bytes(), s["validate"](self.service.profile))
        self.history.append("launch")
        if self.fault == "launch":
            raise s["Refused"]
        self.active = True
        self.pid = b"202"
        self.flags.write_text("0x1003")
        if self.fault != "same":
            self.invocation = b"b" * 32
        if self.fault == "new-interface":
            self.index += 1
            s["INDEX"].write_text(str(self.index))
        s["CONFIG"].unlink()
        self.control.touch()
        if self.fault != "no-ap":
            s["ROUTED"].write_text(ROUTED)
        return b""

    def exercise(self):
        log = io.StringIO()
        try:
            with redirect_stderr(log), redirect_stdout(log), patch.object(
                    Path, "is_socket", lambda path: path == self.control and path.exists()):
                self.cycle(self.boot, self.station, self.wifi)
        finally:
            self.assertEqual(log.getvalue(), "")
            self.assertFalse(self.station["CONFIG"].exists())

    def test_cycle(self):
        self.exercise()
        self.assertEqual(self.service.calls, ["systemd-creds"])
        self.assertEqual(self.history, ["stop", "dns", "pause", "dns", "launch"])
        self.assertTrue(self.station["ready"]())
        self.assertEqual(self.station["guard_ssh"].call_count, 4)

    def refused_before_stop(self):
        with self.assertRaises((ValueError, OSError, subprocess.CalledProcessError,
                                self.station["Refused"])):
            self.exercise()
        self.assertEqual(self.history, [])

    def test_kernel_pin(self):
        self.service.notes.write_bytes(b"K" * 84)
        self.refused_before_stop()
        self.assertFalse(self.service.calls)

    def test_foreign_install(self):
        self.boot["GC"].unlink()
        self.boot["GC"].symlink_to(self.service.root / "other")
        self.refused_before_stop()
        self.assertFalse(self.service.calls)

    def test_not_provisioned(self):
        self.service.operate("unprovision")
        self.refused_before_stop()

    def test_unusable_profile(self):
        for fault in ("decrypt", "mismatch"):
            with self.subTest(fault=fault):
                self.service.fault = fault
                self.refused_before_stop()

    def test_change_during_decryption(self):
        decrypt = self.boot["crypt"]

        def change(*args):
            profile = decrypt(*args)
            if fault == "replacement":
                self.invocation = b"c" * 32
            elif fault == "lease":
                self.station["ROUTED"].unlink()
            elif fault == "lan":
                self.station["ONLINE"].unlink()
            else:
                self.index += 1
                self.station["INDEX"].write_text(str(self.index))
            return profile

        self.boot["crypt"] = change
        for fault in ("replacement", "lease", "lan", "index"):
            with self.subTest(fault=fault):
                self.connected()
                self.refused_before_stop()

    def test_inactive_or_unrouted(self):
        self.active = False
        self.refused_before_stop()
        self.active = True
        self.fault = "unrouted"
        self.refused_before_stop()
        self.assertFalse(self.service.calls)

    def test_foreign_process(self):
        (self.proc / "101/cmdline").write_bytes(b"python3\0-IB\0/other/client\0_serve\0")
        self.refused_before_stop()
        self.assertFalse(self.service.calls)

    def test_stop_failure(self):
        self.fault = "stop"
        with self.assertRaises(self.station["Refused"]):
            self.exercise()
        self.assertEqual(self.history, ["stop"])

    def test_offline_guards(self):
        for fault in ("address", "route", "control", "dns", "index", "up", "late"):
            with self.subTest(fault=fault):
                self.connected()
                self.fault = fault
                with self.assertRaises(ValueError):
                    self.exercise()
                self.assertNotIn("launch", self.history)

    def test_launch_failure(self):
        self.fault = "launch"
        with self.assertRaises(self.station["Refused"]):
            self.exercise()
        self.assertEqual(self.history.count("launch"), 1)
        self.assertFalse(self.active)
        self.assertFalse(self.station["INDEX"].exists())

    def test_same_invocation(self):
        self.fault = "same"
        with self.assertRaises(ValueError):
            self.exercise()
        self.assertTrue(self.active)

    def test_foreign_replacement(self):
        (self.proc / "202/cmdline").write_bytes(
            b"python3\0-IB\0" + os.fsencode(self.station["SELF"]) + b"\0status\0")
        with self.assertRaises(ValueError):
            self.exercise()
        self.assertTrue(self.active)

    def test_interface_replaced(self):
        self.fault = "new-interface"
        with self.assertRaises(ValueError):
            self.exercise()
        self.assertTrue(self.active)

    def test_missing_ap_keeps_new_service(self):
        self.fault = "no-ap"
        with self.assertRaises(self.station["Refused"]):
            self.exercise()
        self.assertTrue(self.active)
        self.assertEqual(self.history.count("stop"), 1)
        self.assertEqual(self.clock, 60)


if __name__ == "__main__":
    unittest.main()
