#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the detached station cycle with a real FIFO and simulated keys."""
from io import BytesIO
import os
from pathlib import Path
import runpy
import signal
import subprocess
import sys
import threading
import unittest
from unittest.mock import Mock, patch


fixture = runpy.run_path(str(Path(__file__).with_name("wlan-freezer-cycle.py")))


class Standby(unittest.TestCase):
    def setUp(self):
        self.base = b = fixture["FreezerCycle"]()
        self.addCleanup(b.doCleanups)
        b.setUp()
        b.stream = BytesIO()
        b.number = 0
        b.log = b"shiba wlan: activation complete\n"
        self.station = s = b.station
        self.folder = b.folder / "standby"
        self.folder.mkdir(mode=0o700)
        self.fifo = self.folder / "input"
        os.mkfifo(self.fifo, 0o600)
        self.ready = self.folder / "ready"
        self.result = self.folder / "result"
        for name in ("keys", "freezer", "stop1", "stop2", "stop3", "start2", "start3", "start4"):
            (self.folder / name).write_bytes(b"run freezer\n" if name == "freezer" else name.encode())
        self.stats = s.station["SYS"] / "statistics"
        self.power = False
        self.readers = []
        self.worker = w = b.worker
        self.times = []
        w["subprocess"].Popen = self.listener
        w["subprocess"].run = self.child
        w["os"] = os
        w["time"].sleep = self.sleep
        w["uptime"] = lambda: self.times.pop(0)
        self.read = w["detached_inputs"]
        w["detached_inputs"] = self.feed
        self.publish = w["publish"]
        w["publish"] = self.store
        s.station["run"] = self.command
        self.validate = s.boot["validate_frames"] = Mock(wraps=s.boot["validate_frames"])

    def feed(self, *args):
        def write():
            with self.fifo.open("wb") as writer:
                writer.write(self.base.payload)

        thread = threading.Thread(target=write, daemon=True)
        thread.start()
        try:
            return self.read(*args)
        finally:
            thread.join(timeout=2)
            self.assertFalse(thread.is_alive())

    def store(self, path, data):
        self.publish(path, data)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        if path == self.ready:
            self.assertEqual(self.base.number, 0)
            self.assertEqual(len(self.readers), int(self.power))
            self.validate.assert_called_once()
            self.assertTrue(self.station.active)
            # No further access to inputs or the relay is possible.
            for script in self.folder.iterdir():
                if script != self.ready:
                    script.unlink()
        else:
            self.assertEqual(path, self.result)
            self.assertEqual(self.station.history.count("https"), 3)

    def listener(self, args, **kwargs):
        power = bool(self.readers)
        limit, option, label = (("120", "--power-only", b"Power") if power else
                                ("600", "--volume-up-only", b"Volume Up"))
        self.assertEqual(args, ["systemd-inhibit", "--what=handle-power-key", "--mode=block",
                                "--who=shiba-keys", "--why=WiFi-resume", "timeout",
                                "--foreground", limit, "perl", "-", option])
        self.assertEqual(kwargs, dict(stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, start_new_session=True))
        self.assertEqual(self.ready.exists(), power)
        reply = label + b" capture ready\n"
        if self.station.fault == "bad-ready":
            reply = b"unexpected\n"
        hang = self.station.fault == "radio-stop" and power
        if not hang:
            reply += b"".join(label + x + b"\n" for x in (b" pressed", b" released", b" pressed and released"))
        if self.station.fault == "extra-key" and power:
            reply += b"Power pressed\n"
        code = ("import signal,sys; assert sys.stdin.buffer.read()==b'keys'; "
                f"sys.stdout.buffer.write({reply!r}); sys.stdout.flush()")
        child = subprocess.Popen([sys.executable, "-IB", "-c", code + ("; signal.pause()" if hang else "")],
                                 **kwargs)
        self.readers.append(child)
        return child

    def sleep(self, seconds):
        self.assertEqual(self.ready.read_bytes(), b"timer\n")
        if seconds == 8 and self.station.fault == "feed":
            self.base.left.write_text("32")
        elif seconds == 1:
            self.assertEqual(self.station.fault, "feed")
            self.base.left.write_text("60")
        else:
            self.assertEqual(seconds, 8)

    def child(self, args, **kwargs):
        b = self.base
        if args[0] == "systemd-inhibit":
            b.report = (b"Thaw uptime=100.00\nVerified uptime=100.10\nReload uptime=101.00\n")
            if self.station.fault == "early-reload":
                b.report = b.report.replace(b"101.00", b"100.04")
            self.times = [101020, 101420, 103000, 103000 + 10 * b.number]
            return b.run_child(args, **kwargs)
        if args[5].startswith("stop"):
            b.number += 1
            b.phosh = "phosh-power-rejoin" if self.power and b.number == 1 else "phosh-rejoin"
            self.assertEqual(args[5], f"stop{b.number}")
            self.assertEqual(len(self.readers), 2 if self.power else 0)
            if self.stats.exists():
                for path in self.stats.iterdir():
                    path.unlink()
                self.stats.rmdir()
            args[5] = "stop"
            return b.run_child(args, **kwargs)
        self.assertEqual(args[5], f"start{b.number+1}")
        args[5] = "start"
        b.run_child(args, **kwargs)
        self.stats.mkdir()
        for field in ("rx_errors", "tx_errors", "rx_dropped", "tx_dropped"):
            (self.stats / field).write_text("0")
        b.log += (b"radio cycle=%d irq=1 drained=1 restored=1\nphosh idle cycle=%d begin\n"
                  b"phosh freezer thawed host idle\nphosh Wi-Fi restart after thaw\n"
                  b"shiba wlan: activation complete\n" % (b.number, b.number))
        if self.station.fault == "history" and b.number == 2:
            b.log = b.log.replace(b"radio cycle=2", b"radio cycle=1")

    def command(self, *args, **kwargs):
        s = self.station
        if args == ("resolvectl", "dns", "wlan0"):
            return f"Link {s.index} (wlan0):\n".encode()
        if args[0] in ("resolvectl", "curl"):
            s.service.no_payload(args)
            if args[0] == "resolvectl":
                self.assertEqual(args[1:], ("query", "--interface=wlan0", "github.com"))
                s.history.append("resolve")
            else:
                self.assertEqual(args[1:], ("--interface", "wlan0", "--connect-timeout", "8",
                                            "--max-time", "15", "-fsSI", "https://github.com"))
                s.history.append("https")
            if s.fault == args[0]:
                raise s.station["Refused"]
            if s.fault == "dropped" and self.base.number == 2:
                (self.stats / "tx_dropped").write_text("1")
            return b"private"
        result = self.base.command(*args, **kwargs)
        if args[0] == "systemd-run":
            s.invocation = bytes([97 + self.base.number]) * 32
            if s.fault == "reuse" and self.base.number == 2:
                s.invocation = b"a" * 32
        return result

    def exercise(self):
        s = self.station
        mode = "phosh-power-standby" if self.power else "phosh-standby"
        try:
            with patch.object(Path, "is_socket", lambda p: p == s.control and p.exists()):
                self.worker["standby"](s.boot, s.station, s.wifi, mode, fixture["LOCKS"], self.folder)
        finally:
            for child in self.readers:
                self.assertIsNotNone(child.poll())
            s.boot["crypt"].assert_not_called()
            s.boot["check_installed"].assert_not_called()
        self.assertEqual(self.ready.read_bytes(), b"power\n" if self.power else b"timer\n")
        self.assertEqual(self.result.read_bytes(), b"100 900 20 400 1580 10\n"
                         b"100 900 20 400 1580 20\n100 900 20 400 1580 30\n")
        self.assertEqual(s.history, ["stop", "radio-stop", "phosh", "radio-start",
                                    "launch", "resolve", "https"] * 3)
        self.validate.assert_called_once()
        self.assertTrue(s.station["ready"]())

    def fail_at(self, fault, count):
        self.station.fault = fault
        with self.assertRaises(self.base.errors):
            self.exercise()
        self.assertFalse(self.result.exists())
        self.assertEqual(self.base.number, count)

    def test_timer(self):
        self.exercise()

    def test_watchdog_feed(self):
        self.station.fault = "feed"
        self.exercise()

    def test_power(self):
        self.power = True
        self.exercise()

    def test_bad_ready(self):
        self.power = True
        self.fail_at("bad-ready", 0)
        self.assertFalse(self.ready.exists())

    def test_extra_key(self):
        self.power = True
        self.fail_at("extra-key", 1)
        self.assertNotIn("radio-start", self.station.history)

    def test_cleanup_key_reader(self):
        self.power = True
        self.fail_at("radio-stop", 1)
        self.assertEqual(self.readers[-1].returncode, -signal.SIGKILL)

    def test_bounded_input(self):
        s = self.station
        alarm = signal.alarm
        with patch.object(signal, "alarm", lambda n: alarm(1 if n else 0)), self.assertRaises(TimeoutError):
            self.read(s.boot, s.station, s.wifi, self.fifo)

    def test_preflight(self):
        for name in ("ready", "result"):
            path = self.folder / name
            path.touch()
            with self.assertRaises(ValueError):
                self.exercise()
            path.unlink()
        for name in ("keys", "freezer", "stop2", "start4"):
            path = self.folder / name
            original = path.read_bytes()
            path.write_bytes(b"")
            self.fail_at(None, 0)
            path.write_bytes(original)
        self.base.payload = self.station.service.frames
        self.fail_at(None, 0)
        self.assertFalse(self.ready.exists())
        self.assertTrue(self.station.active)

    def test_incorrect_timestamps(self):
        self.fail_at("early-reload", 1)

    def test_dns(self):
        self.fail_at("resolvectl", 1)

    def test_https(self):
        self.fail_at("curl", 1)

    def test_drops(self):
        self.fail_at("dropped", 2)

    def test_stale_service(self):
        self.fail_at("reuse", 2)

    def test_stale_log(self):
        self.fail_at("history", 2)


if __name__ == "__main__":
    unittest.main()
