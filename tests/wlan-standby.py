#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the detached station cycle with a real FIFO and simulated keys."""
from io import BytesIO
from concurrent.futures import Future
import json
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
        self.callbacks = False
        self.meter = None
        self.unplugged = False
        self.detached_cc = 0x10
        self.rounds = 3
        self.readers = []
        self.worker = w = b.worker
        self.pending = False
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
        if path.name == "network.tmp":
            self.assertTrue(self.meter and self.unplugged)
            self.assertEqual(self.station.history.count("https"), 3)
            self.assertLess(len(data), 512)
            return
        if path.name in ("progress.tmp", "unplugged.tmp"):
            self.assertTrue(self.unplugged)
            self.assertLess(len(data), 512)
            return
        if path == self.ready:
            self.assertEqual(self.base.number, 0)
            self.assertEqual(len(self.readers), int(self.power and not self.unplugged))
            self.validate.assert_called_once()
            self.assertTrue(self.station.active)
            # No further access to inputs or the relay is possible.
            for script in self.folder.iterdir():
                if script != self.ready and script != self.folder / "progress.json":
                    script.unlink()
        else:
            self.assertEqual(path, self.result)
            self.assertEqual(self.station.history.count("https"), self.rounds)

    def listener(self, args, **kwargs):
        power = bool(self.readers)
        limit, option, label = (("120", "--power-only", b"Power") if power else
                                ("600", "--volume-up-only", b"Volume Up"))
        self.assertEqual(args, ["systemd-inhibit", "--what=handle-power-key", "--mode=block",
                                "--who=shiba-keys", "--why=WiFi-resume", "timeout",
                                "--foreground", limit, "perl", "-", option])
        self.assertEqual(kwargs, dict(stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, start_new_session=True))
        self.assertEqual(self.ready.exists(), power or self.unplugged)
        if self.unplugged:
            self.assertEqual(self.ready.read_bytes(), b"unplugged-power\n")
            self.assertEqual(json.loads(self.snapshot.read_bytes())["settle_ms"], 8000)
            self.assertEqual(json.loads(self.progress.read_bytes())["stage"],
                             "radio-stop" if power else "settle")
            if self.station.fault == "cable-at-key" and not power:
                self.usb(True)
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
        if self.unplugged:
            self.assertEqual(self.ready.read_bytes(), b"unplugged-power\n" if self.power else b"unplugged\n")
            self.assertIn(seconds, (0.25, 1))
            self.station.tick(seconds)
            if self.station.fault != "timeout" and self.station.clock == 0.5:
                self.usb(False)
            if self.station.fault == "settle" and self.station.clock > 4:
                self.link.write_text(self.link.read_text().replace("threads=4", "threads=5"))
            return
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
            self.assertEqual(args.pop(), "--observe-reload")
            margin = 42 if self.pending else 59
            b.left.write_text(str(margin))
            after = 36 if self.meter in ("phosh-wifi-meter-long", "phosh-wifi-ticks", "phosh-wifi-domains",
                                         "phosh-wifi-gpu-meter", "phosh-wifi-main-meter") else 50
            b.report = (f"Watchdog seconds before=59 after={after} handoff={margin}\n".encode() +
                        b"Thaw uptime=100.00\nVerified uptime=100.10\nHandoff uptime=101.00\n")
            if self.station.fault == "early-reload":
                b.report = b.report.replace(b"101.00", b"100.04")
            self.times = [101020, 101420, 103000, 103000 + 10 * b.number]
            if self.pending:
                self.times.insert(2, 101430)
            return b.run_child(args, **kwargs)
        if args[5].startswith("stop"):
            b.number += 1
            b.phosh = "phosh-power-rejoin" if self.power and b.number == 1 else "phosh-rejoin"
            if self.rounds == 30:
                b.phosh = "phosh-endurance"
            if self.callbacks:
                b.phosh = "phosh-wifi-callbacks-power" if self.power and b.number == 1 else "phosh-wifi-callbacks"
            if self.unplugged:
                b.phosh = "phosh-wifi-callbacks-unplugged" if self.callbacks else "phosh-unplugged"
                if self.power:
                    b.phosh = "phosh-wifi-callbacks-unplugged-power"
                if self.meter:
                    b.phosh = self.meter
                self.assertEqual(json.loads(self.snapshot.read_bytes())["settle_ms"], 8000)
            self.assertEqual(args[5], f"stop{b.number}")
            self.assertEqual(len(self.readers), 2 if self.power else 0)
            if self.stats.exists():
                for path in self.stats.iterdir():
                    path.unlink()
                self.stats.rmdir()
            args[5] = "stop"
            return b.run_child(args, **kwargs)
        self.assertEqual(args[5], f"start{b.number+1}")
        if self.pending:
            self.assertEqual((args[2], kwargs["timeout"]), ("12s", 22))
            if self.station.fault == "activation-timeout":
                raise subprocess.CalledProcessError(124, args)
            # The generic worker fixture checks the ordinary upper bound.
            args[2], kwargs["timeout"] = "55s", 65
        args[5] = "start"
        b.run_child(args, **kwargs)
        if self.station.fault == "low-after-radio":
            b.left.write_text("34")
        self.stats.mkdir()
        for field in ("rx_errors", "tx_errors", "rx_dropped", "tx_dropped"):
            (self.stats / field).write_text("0")
        b.log += (b"radio cycle=%d irq=1 drained=1 restored=1\nphosh idle cycle=%d begin\n"
                  b"phosh freezer thawed host idle\nphosh Wi-Fi restart after thaw\n"
                  b"shiba wlan: activation complete\n" % (b.number, b.number))
        if self.station.fault == "history" and b.number == 2:
            b.log = b.log.replace(b"radio cycle=2", b"radio cycle=1")
        if self.station.fault == "truncated" and b.number == 30:
            b.log = b.log.split(b"\n", 1)[1]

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
                if s.fault == "replug" and self.base.number == 3:
                    self.usb(True)
                if s.fault == "irq-change" and self.base.number == 2:
                    self.link.write_text(self.link.read_text().replace("threads=4", "threads=6"))
            if s.fault == args[0]:
                raise s.station["Refused"]
            if s.fault == "dropped" and self.base.number == 2:
                (self.stats / "tx_dropped").write_text("1")
            return b"private"
        result = self.base.command(*args, **kwargs)
        if args[0] == "systemd-run":
            s.invocation = f"{self.base.number:032x}".encode()
            if s.fault == "reuse" and self.base.number == 2:
                s.invocation = b"a" * 32
        return result

    def exercise(self):
        s = self.station
        mode = "phosh-power-standby" if self.power else "phosh-standby"
        if self.rounds == 30:
            mode = "phosh-endurance"
        if self.callbacks:
            mode = "phosh-wifi-callbacks-power" if self.power else "phosh-wifi-callbacks"
        if self.unplugged:
            mode = "phosh-wifi-callbacks-unplugged" if self.callbacks else "phosh-unplugged"
            if self.power:
                mode = "phosh-wifi-callbacks-unplugged-power"
            if self.meter:
                mode = self.meter
        try:
            with patch.object(Path, "is_socket", lambda p: p == s.control and p.exists()):
                self.worker["standby"](s.boot, s.station, s.wifi, mode, fixture["LOCKS"], self.folder)
        finally:
            for child in self.readers:
                self.assertIsNotNone(child.poll())
            s.boot["crypt"].assert_not_called()
            s.boot["check_installed"].assert_not_called()
        line = b"power\n" if self.power else b"timer\n"
        if self.unplugged:
            line = b"unplugged-power\n" if self.power else b"unplugged\n"
        self.assertEqual(self.ready.read_bytes(), line)
        suffix = "3500 42" if self.pending else "1000 59"
        self.assertEqual(self.result.read_bytes(), "".join(
            f"100 900 20 400 1580 {10 * n} {suffix}\n" for n in range(1, self.rounds + 1)).encode())
        self.assertEqual(s.history, ["stop", "radio-stop", "phosh", "radio-start",
                                    "launch", "resolve", "https"] * self.rounds)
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

    def test_callbacks(self):
        self.callbacks = True
        self.exercise()

    def test_callbacks_power(self):
        self.callbacks = self.power = True
        self.exercise()

    def test_callbacks_power_wrong_round(self):
        with self.assertRaises(ValueError):
            self.worker["preflight"](self.station.station, 2, "phosh-wifi-callbacks-power", detached=True)

    def test_callbacks_power_extra_key(self):
        self.callbacks = self.power = True
        self.fail_at("extra-key", 1)
        self.assertNotIn("radio-start", self.station.history)

    def test_callbacks_abort_before_radio_restart(self):
        self.callbacks = True
        self.fail_at("phosh", 1)
        self.assertNotIn("radio-start", self.station.history)

    def usb(self, connected=True):
        self.unplugged = True
        self.snapshot = self.folder / "unplugged.json"
        self.progress = self.folder / "progress.json"
        root = self.worker["SYS"] = self.base.folder / "sys"
        self.udc = root / "class/udc/11210000.usb"
        self.carrier = root / "class/net/usb0/carrier"
        self.port = root / "class/typec/port0"
        self.chip = root / "bus/i2c/devices/20-0025"
        self.link = self.chip / "link"
        for path in (self.udc, self.carrier.parent, self.port.parent, self.chip):
            path.mkdir(parents=True, exist_ok=True)
        if connected:
            self.link.write_text("armed irq=42 enabled=1 threads=0 cc=0 power=0 errors=0 faulted=0\n")
            (self.chip / "status").write_text("cc=0x13 power=0x0d detect=1 present=1\n")
            (self.chip / "data_path").write_text("switch=0x09 role=0x0a bc_ctrl=0x81 bc_status=0x01\n")
            (self.udc / "state").write_text("configured\n")
            (self.udc / "current_speed").write_text("high-speed\n")
            self.carrier.write_text("1\n")
        else:
            self.link.write_text("managing irq=42 enabled=1 threads=4 cc=1 power=3 errors=0 faulted=0\n")
            (self.chip / "status").write_text(f"cc=0x{self.detached_cc:02x} power=0x08 detect=1 present=0\n")
            (self.chip / "data_path").write_text("switch=0x00 role=0x0a bc_ctrl=0x81 bc_status=0x00\n")
            (self.udc / "state").write_text("not attached\n")
            (self.udc / "current_speed").write_text("UNKNOWN\n")
            self.carrier.write_text("0\n")
            self.port.mkdir(exist_ok=True)

    def test_unplugged(self):
        self.check_unplugged_run()

    def test_unplugged_toggling(self):
        self.detached_cc = 0x30
        self.check_unplugged_run()

    def test_callbacks_unplugged(self):
        self.callbacks = True
        self.detached_cc = 0x30
        self.check_unplugged_run()
        self.assertEqual(self.readers, [])

    def test_meter_samples(self):
        self.check_meter_samples("phosh-wifi-meter")

    def test_long_meter_samples(self):
        self.check_meter_samples("phosh-wifi-meter-long")

    def test_tick_samples(self):
        self.check_meter_samples("phosh-wifi-ticks")

    def test_domain_samples(self):
        self.check_meter_samples("phosh-wifi-domains")

    def test_gpu_meter_samples(self):
        self.check_meter_samples("phosh-wifi-gpu-meter")

    def test_main_meter_samples(self):
        self.check_meter_samples("phosh-wifi-main-meter")

    def check_meter_samples(self, mode):
        self.callbacks = True
        self.meter = mode
        self.usb()
        gauge = self.worker["SYS"] / "class/power_supply/shiba-battery"
        gauge.mkdir(parents=True)
        (gauge / "current_now").write_text("-350000\n")
        (gauge / "current_avg").write_text("-175000\n")
        (gauge / "voltage_now").write_text("4023000\n")
        self.exercise()
        self.assertEqual(self.readers, [])
        self.assertEqual(json.loads((self.folder / "network.json").read_bytes()),
                         [dict(current_ua=-350000, avg_ua=-175000, voltage_uv=4023000)] * 3)
        for raw in ("9999999\n", "4023000\nextra\n", "-1\n", "0\n", "4.2\n"):
            (gauge / "voltage_now").write_text(raw)
            with self.assertRaises(ValueError):
                self.worker["network_sample"]()

    def test_callbacks_unplugged_round_limit(self):
        for mode in ("phosh-wifi-meter", "phosh-wifi-meter-long", "phosh-wifi-ticks", "phosh-wifi-domains",
                     "phosh-wifi-gpu-meter", "phosh-wifi-main-meter"):
            with self.assertRaises(ValueError):
                self.worker["preflight"](self.station.station, 4, mode, detached=True)
        with self.assertRaises(ValueError):
            self.worker["preflight"](self.station.station, 4, "phosh-wifi-callbacks-unplugged", detached=True)
        with self.assertRaises(ValueError):
            self.worker["preflight"](self.station.station, 4, "phosh-wifi-callbacks-unplugged-power", detached=True)

    def test_callbacks_unplugged_power(self):
        self.callbacks = self.power = True
        self.detached_cc = 0x30
        self.check_unplugged_run()
        self.assertEqual(len(self.readers), 2)

    def test_callbacks_unplugged_power_replug_at_start(self):
        self.callbacks = self.power = True
        self.usb()
        self.fail_at("cable-at-key", 0)
        self.assertTrue(self.station.active)
        self.assertEqual(json.loads(self.progress.read_bytes()),
                         dict(stage="wait-volume", round=0, completed=0, failed=True))

    def test_callbacks_unplugged_power_extra_key(self):
        self.callbacks = self.power = True
        self.usb()
        self.fail_at("extra-key", 1)
        self.assertNotIn("radio-start", self.station.history)

    def test_callbacks_unplugged_settle(self):
        self.callbacks = True
        self.usb()
        self.fail_at("settle", 0)
        self.assertTrue(self.station.active)

    def test_callbacks_unplugged_freeze_failure(self):
        self.callbacks = True
        self.usb()
        self.fail_at("phosh", 1)
        self.assertNotIn("radio-start", self.station.history)
        self.assertEqual(json.loads(self.progress.read_bytes()),
                         dict(stage="freeze", round=1, completed=0, failed=True))

    def test_callbacks_unplugged_replug(self):
        self.callbacks = True
        self.usb()
        self.fail_at("replug", 3)
        self.assertEqual(json.loads(self.progress.read_bytes()),
                         dict(stage="after-round", round=3, completed=2, failed=True))

    def check_unplugged_run(self):
        self.usb()
        self.exercise()
        self.assertEqual(json.loads(self.progress.read_bytes()),
                         dict(stage="complete", round=3, completed=3, failed=False))
        self.assertEqual(json.loads(self.snapshot.read_bytes()),
                         dict(link=self.link.read_text().strip(),
                              status=f"cc=0x{self.detached_cc:02x} power=0x08 detect=1 present=0",
                              data_path="switch=0x00 role=0x0a bc_ctrl=0x81 bc_status=0x00",
                              udc_state="not attached", udc_speed="UNKNOWN", carrier=0, partner=False, settle_ms=8000))

    def test_unplugged_cc_and_power_bytes(self):
        self.usb(False)
        snapshot = self.worker["usb_snapshot"]()
        check = self.worker["check_unplugged"]
        for cc in range(256):
            for power in range(256) if cc in (0x10, 0x30) else (0x08,):
                snapshot["status"] = f"cc=0x{cc:02x} power=0x{power:02x} detect=1 present=0"
                with self.subTest(cc=cc, power=power):
                    if cc in (0x10, 0x30) and power == 0x08:
                        self.assertEqual(check(snapshot, "42", None), snapshot["link"])
                    else:
                        with self.assertRaises(ValueError):
                            check(snapshot, "42", None)

    def test_unplugged_deadline(self):
        self.usb()
        self.fail_at("timeout", 0)
        self.assertEqual(self.station.clock, 600)
        self.assertEqual(json.loads(self.progress.read_bytes()),
                         dict(stage="wait-unplug", round=0, completed=0, failed=True))
        self.assertFalse(self.snapshot.exists())

    def test_unplugged_requires_armed(self):
        self.usb()
        self.carrier.write_text("0\n")
        self.fail_at(None, 0)
        self.assertFalse(self.ready.exists())

    def test_unplugged_reject_movement_during_settle(self):
        self.usb()
        self.fail_at("settle", 0)
        self.assertEqual(json.loads(self.progress.read_bytes())["stage"], "settle")

    def test_unplugged_reject_changed_irq_counts(self):
        self.usb()
        self.fail_at("irq-change", 2)
        self.assertEqual(json.loads(self.progress.read_bytes()),
                         dict(stage="after-round", round=2, completed=1, failed=True))

    def test_unplugged_reject_replug_in_final_probe(self):
        self.usb()
        self.fail_at("replug", 3)
        self.assertEqual(json.loads(self.progress.read_bytes()),
                         dict(stage="after-round", round=3, completed=2, failed=True))

    def test_unplugged_failure_status(self):
        self.usb()
        self.fail_at("curl", 1)
        self.assertEqual(json.loads(self.progress.read_bytes()),
                         dict(stage="network", round=1, completed=0, failed=True))

    def test_unplugged_failure_inside_freezer(self):
        self.usb()
        self.fail_at("phosh", 1)
        self.assertEqual(json.loads(self.progress.read_bytes()),
                         dict(stage="freeze", round=1, completed=0, failed=True))
        self.assertEqual(json.loads(self.snapshot.read_bytes())["settle_ms"], 8000)

    def test_unplugged_require_detached(self):
        self.usb(False)
        read = self.worker["usb_snapshot"]
        check = self.worker["check_unplugged"]
        baseline = check(read(), "42", None)
        for key, wrong in (("threads=4", "threads=0"), ("threads=4", "threads=4294967296"),
                           ("irq=42", "irq=41"), ("power=3", "power=5"), ("cc=1", "cc=0"),
                           ("enabled=1", "enabled=0"), ("faulted=0", "faulted=1"), ("errors=0", "errors=1")):
            self.link.write_text(baseline.replace(key, wrong) + "\n")
            with self.subTest(key=key, wrong=wrong), self.assertRaises(ValueError):
                check(read(), "42", None)
        self.link.write_text(baseline + "\n")
        for path, old, new in ((self.chip / "status", "cc=0x10", "cc=0x13"),
                               (self.chip / "status", "power=0x08", "power=0x18"),
                               (self.chip / "status", "detect=1", "detect=0"),
                               (self.chip / "status", "present=0", "present=1"),
                               (self.chip / "data_path", "switch=0x00", "switch=0x09"),
                               (self.chip / "data_path", "role=0x0a", "role=0x0b"),
                               (self.chip / "data_path", "bc_ctrl=0x81", "bc_ctrl=0x80"),
                               (self.chip / "data_path", "bc_status=0x00", "bc_status=0x40"),
                               (self.carrier, "0", "1"), (self.udc / "state", "not attached", "configured"),
                               (self.udc / "current_speed", "UNKNOWN", "full-speed")):
            content = path.read_text()
            path.write_text(content.replace(old, new))
            with self.subTest(new=new), self.assertRaises(ValueError):
                check(read(), "42", baseline)
            path.write_text(content)
        self.port.with_name("port0-partner").symlink_to(self.folder / "missing")
        with self.assertRaises(ValueError):
            check(read(), "42", baseline)

    def endurance(self):
        self.rounds = 30
        for i in range(4, 31):
            for name in (f"stop{i}", f"start{i+1}"):
                (self.folder / name).write_text(name)

    def test_endurance(self):
        self.endurance()
        self.exercise()
        self.assertEqual(self.base.number, 30)
        self.assertEqual(self.readers, [])

    def test_endurance_requires_complete_scripts_before_first_stop(self):
        self.endurance()
        (self.folder / "start31").unlink()
        self.fail_at(None, 0)
        self.assertFalse(self.ready.exists())
        self.assertTrue(self.station.active)

    def test_endurance_reject_truncated_last_history(self):
        self.endurance()
        self.fail_at("truncated", 30)
        self.assertEqual(self.station.history.count("https"), 29)

    def test_endurance_bounds(self):
        for n in (0, 31):
            with self.assertRaises(ValueError):
                self.worker["preflight"](self.station.station, n, "phosh-endurance", detached=True)

    def test_watchdog_feed(self):
        self.station.fault = "feed"
        self.exercise()

    def test_overlap_through_ipv4(self):
        self.pending = True
        ready = threading.Event()
        wait = self.station.station["wait_for"]

        def notify(check, seconds):
            wait(check, seconds)
            if check is self.station.station["ready"]:
                ready.set()

        def observe(after, verified):
            self.assertEqual((after, verified), (50, 100100))
            self.assertTrue(ready.wait(2))
            ready.clear()
            self.base.left.write_text("59")
            return 103500

        self.worker["observe_reload"] = observe
        self.station.station["wait_for"] = notify
        self.exercise()
        self.assertEqual(signal.alarm(0), 0)

    def test_no_network_checks_after_failed_observation(self):
        self.pending = True
        self.worker["observe_reload"] = Mock(side_effect=ValueError)
        self.fail_at("missing-feed", 1)
        self.assertNotIn("https", self.station.history)
        self.assertNotIn("resolve", self.station.history)

    def test_pending_radio_timeout(self):
        self.pending = True
        self.worker["observe_reload"] = Mock(return_value=102100)
        self.fail_at("activation-timeout", 1)
        self.assertNotIn("launch", self.station.history)

    def test_low_after_radio_even_with_confirmed_feed(self):
        self.fail_at("low-after-radio", 1)
        self.assertNotIn("launch", self.station.history)

    def test_reload_sample_bounds(self):
        w = self.worker
        self.times = [101000, 101250, 101500]
        w["timeleft"] = Mock(side_effect=[50, 49, 51])
        w["time"].sleep = Mock()
        self.assertEqual(w["observe_reload"](50, 100100), 101500)
        self.assertEqual(w["time"].sleep.call_count, 2)
        for stamp in (100090, 136110):
            self.times = [stamp]
            w["timeleft"] = Mock(return_value=60)
            with self.assertRaises(ValueError):
                w["observe_reload"](50, 100100)

    def test_invalid_watchdog(self):
        for value in ("0", "61", "-1", "+59", "42.0", "42 seconds", ""):
            self.base.left.write_text(value)
            with self.assertRaises(ValueError):
                self.worker["timeleft"]()
        self.base.left.write_text("49")
        (self.worker["WATCHDOG"] / "state").write_text("inactive")
        with self.assertRaises(ValueError):
            self.worker["timeleft"]()

    def test_handoff_bounds(self):
        parse = self.worker["handoff"]
        template = b"Watchdog seconds before=59 after=50 handoff="
        for raw in (b"42", b"50"):
            self.assertEqual(parse(template + raw), 50)
        self.assertIsNone(parse(template + b"51"))
        for raw in (b"41", b"61", b"0", b"42x", b"51\n" + template + b"51"):
            with self.assertRaises(ValueError):
                parse(template + raw)

    def test_meter_pre_thaw_handoff(self):
        parse = self.worker["handoff"]
        def sample(after, left):
            return f"Watchdog seconds before=59 after={after} handoff={left}".encode()
        for after, left in ((31, 35), (36, 59), (41, 42)):
            self.assertIsNone(parse(sample(after, left), pre_thaw=True))
        for after, left in ((30, 60), (31, 34), (41, 41), (42, 59), (50, 59), (40, 61)):
            with self.subTest(after=after, left=left), self.assertRaises(ValueError):
                parse(sample(after, left), pre_thaw=True)

    def test_stalled_launch_deadline(self):
        pending = Future()
        old = signal.getsignal(signal.SIGALRM)
        self.times = [120000]
        with self.assertRaises(ValueError), self.worker["join_deadline"](pending, 100000):
            signal.raise_signal(signal.SIGALRM)
        self.assertEqual(signal.alarm(0), 0)
        self.assertEqual(signal.getsignal(signal.SIGALRM), old)

    def test_feed_error_cannot_be_swallowed_by_station_poll(self):
        pending = Future()
        pending.set_exception(OSError())
        self.times = [120000]
        with self.assertRaises(ValueError), self.worker["join_deadline"](pending, 100000):
            try:
                signal.raise_signal(signal.SIGALRM)
            except OSError:
                self.fail("Station could continue polling after observer failure")

    def test_absolute_deadline_includes_activation(self):
        self.times = [120500]
        with patch.object(signal, "alarm") as alarm:
            with self.worker["join_deadline"](Future(), 100000):
                alarm.assert_called_once_with(15)
            alarm.assert_called_with(0)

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
