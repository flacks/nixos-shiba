#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the workstation handoff with an isolated fake SSH endpoint."""
import hashlib
import json
from pathlib import Path
import runpy
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock, patch

wifi = runpy.run_path(str(Path(__file__).resolve().parents[1] / "tools/shiba-wifi.py"))
CLIENT = Path("/nix/store/" + "a" * 32 + "-shiba-station-tools/bin/shiba-station")
NOTES = b"N" * 84
INTERPRETER = b"/nix/store/" + b"c" * 32 + b"-python3-minimal-3.14.8/bin/python3"
TIMINGS = {f"cpu{cpu}_{work}_ns": 1 for cpu in (0, 4, 8) for work in ("loop", "small", "large")}


class Relay(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        (self.root / "Image").write_bytes(b"ARM" + NOTES)
        (self.root / "config").write_bytes(
            b"CONFIG_PACKET=y\nCONFIG_SHIBA_BCM4398=y\nCONFIG_SHIBA_WLAN_CLIENT=y\n")
        self.get = Mock(return_value=b"synthetic-profile")
        self.client = Mock(spec=Path)
        self.client.__str__ = Mock(return_value=str(CLIENT))
        self.client.read_bytes.return_value = b"station"
        self.check = Mock(return_value="5" * 36)
        self.endpoint = Mock(side_effect=self.reply)

    def reply(self, argv, data):
        self.assertEqual(argv[0], "fake-ssh")
        self.assertNotIn("synthetic-profile", str(argv))
        self.assertIn("5" * 36, argv[-1])
        self.assertIn(hashlib.sha256(b"station").hexdigest(), argv[-1])
        if argv[-1].endswith("/sys/kernel/notes"):
            self.assertFalse(data)
            self.get.assert_not_called()
            return NOTES
        self.assertTrue(argv[-1].endswith("/bin/shiba-station launch"))
        self.assertEqual(data, b"synthetic-profile")
        return b'{"ok":true,"active":true,"associated":true,"ipv4":true}'

    def remote(self, action):
        boot = {"installed": self.check, "installed_ssh": lambda _: ["fake-ssh"], "run": None}
        return wifi["remote_action"](boot, self.root, {"usb_port": "1-2.1"},
                                     self.root, self.client, action, self.get, self.endpoint)

    def launch(self):
        return self.remote("launch")

    def test_paired_paths(self):
        pair = self.root / "wlan-client-1"
        pair.mkdir(mode=0o700)
        def command(**options):
            args = dict(operation="activate", country="US", kernel=None, tools=None,
                        firmware=None, regdb=None)
            args.update(options)
            return SimpleNamespace(**args)
        for item in ("kernel", "tools", "regdb"):
            (pair / item).symlink_to(self.root)
        args = command()
        wifi["paired_paths"](args, pair)
        self.assertEqual((args.kernel, args.tools, args.regdb), (self.root.resolve(),) * 3)
        self.assertEqual(args.firmware, pair / "firmware")
        for op in ("phosh-cycle", "phosh-power-cycle", "phosh-rejoin", "phosh-power-rejoin"):
            with self.assertRaises(ValueError):
                wifi["paired_paths"](command(operation=op), pair)
            paths = dict(kernel=self.root, tools=self.root, regdb=self.root, firmware=pair / "firmware")
            wifi["paired_paths"](command(operation=op, **paths), pair)
            for missing in (*paths, "country"):
                with self.assertRaises(ValueError):
                    wifi["paired_paths"](command(operation=op, **(paths | {missing: None})), pair)
        (pair / "regdb").unlink()
        args = command(operation="launch", country=None)
        wifi["paired_paths"](args, pair)
        self.assertIsNone(args.firmware)
        self.assertIsNone(args.regdb)
        for op in ("stop-timed", "rejoin-stop-associating", "rejoin-stop-completed"):
            with self.assertRaises(ValueError):
                wifi["paired_paths"](command(operation=op, country=None), pair)
            wifi["paired_paths"](command(operation=op, country=None, kernel=self.root,
                                         tools=self.root), pair)
        with self.assertRaises(FileNotFoundError):
            wifi["paired_paths"](command(), pair)
        for options in (dict(country=None), dict(operation="stop"), dict(kernel=self.root),
                        dict(kernel=self.root, tools=self.root), dict(regdb=self.root)):
            with self.assertRaises(ValueError):
                wifi["paired_paths"](command(**options), pair)
        pair.chmod(0o755)
        with self.assertRaises(ValueError):
            wifi["paired_paths"](command(operation="status", country=None), pair)
        explicit = command(kernel=self.root, tools=self.root, regdb=self.root, firmware=self.root)
        wifi["paired_paths"](explicit, pair)
        self.assertEqual(explicit.firmware, self.root)

    def test_verified(self):
        self.assertTrue(self.launch()["associated"])
        self.get.assert_called_once_with()
        self.assertEqual(self.endpoint.call_count, 2)
        self.assertEqual(self.check.call_args.args[1]["config_sha256"],
                         hashlib.sha256((self.root / "config").read_bytes()).hexdigest())

    def test_unreachable(self):
        self.check.return_value = None
        with self.assertRaises(ValueError):
            self.launch()
        self.endpoint.assert_not_called()
        self.get.assert_not_called()

    def test_invalid_boot(self):
        self.check.return_value = "untrusted text"
        with self.assertRaises(ValueError):
            self.launch()
        self.get.assert_not_called()

    def test_image_mismatch(self):
        for image in (NOTES * 2, b"other"):
            (self.root / "Image").write_bytes(image)
            with self.assertRaises(ValueError):
                self.launch()
        self.get.assert_not_called()

    def test_awake_launch_checks_attempt_marker(self):
        with (self.root / "config").open("a") as out:
            out.write("CONFIG_SHIBA_WLAN_AWAKE_TEST=y\n")
        self.launch()
        self.assertEqual(self.endpoint.call_count, 2)
        for call in self.endpoint.call_args_list:
            self.assertIn("test ! -e /run/shiba-station/awake-attempt\n", call.args[0][-1])

    def test_wrong_profile(self):
        (self.root / "config").write_text("CONFIG_PACKET=y\n")
        with self.assertRaises(ValueError):
            self.launch()
        self.get.assert_not_called()

    def test_preflight_never_receives_profile(self):
        with (self.root / "config").open("a") as out:
            out.write("CONFIG_SHIBA_WLAN_CLIENT_PREFLIGHT=y\n")
        with self.assertRaises(ValueError):
            self.launch()
        self.get.assert_not_called()

    def baseline(self, timings, interpreter=INTERPRETER):
        self.client.read_bytes.return_value = b"#!" + interpreter + b" -IB\n"
        self.endpoint.reset_mock()
        self.endpoint.side_effect = [NOTES, json.dumps(timings).encode()]
        return self.remote("baseline")

    def early(self, report, marker=b"shiba_wifi_rejoin\0", operation="rejoin-early"):
        (self.root / "Image").write_bytes(NOTES + marker)
        self.client.read_bytes.return_value = b"#!" + INTERPRETER + b" -IB\n"
        self.endpoint.reset_mock()
        self.endpoint.side_effect = [NOTES, json.dumps(report).encode()]
        return self.remote(operation)

    def test_require_join_count(self):
        data = dict(ok=True, polls=3, elapsed_ms=12, issue_us=5300)
        for bad in [data, dict(data, join_checks=0), dict(data, join_checks=201)]:
            with self.assertRaises(ValueError):
                self.early(bad, operation="rejoin-wait")
        result = self.early(dict(data, join_checks=2), operation="rejoin-wait")
        self.assertEqual(result["join_checks"], 2)
        self.assertTrue(self.endpoint.call_args.args[0][-1].endswith(str(CLIENT) + " --joined"))
        self.get.assert_not_called()

    def test_stop_reports(self):
        ready = dict(ok=True, stop_us=1000, stopped_us=8000)
        fast = dict(ready, polls=3, elapsed_ms=12, issue_us=100)
        for op, data, flag in [("rejoin-stop-ready", ready, " --stop-ready"),
                               ("rejoin-stop-pending", fast, " --stop-pending"),
                               ("rejoin-stop", fast, " --stop")]:
            for bad in (dict(data, stop_us=0), dict(data, stopped_us=999),
                        dict(data, stopped_us=True), dict(data, extra=0)):
                with self.assertRaises(ValueError):
                    self.early(bad, operation=op)
            with self.assertRaises(ValueError):
                self.early(data, marker=b"", operation=op)
            self.assertEqual(self.early(data, operation=op)["stop_us"], 1000)
            self.assertTrue(self.endpoint.call_args.args[0][-1].endswith(str(CLIENT) + flag))
        self.get.assert_not_called()

    def test_supplicant_stop_times(self):
        record = dict(ok=True, polls=50, elapsed_ms=300, issue_us=105,
                      supplicant_us=980000, stop_us=990000, stopped_us=1700000)
        for mode, extra in [("stop-sample", {}), ("stop-sample-wait", dict(join_checks=1, join_seen=1))]:
            op = "rejoin-" + mode
            data = record | extra
            for value in (0, True, 990001, -1, 1, 990000.0):
                with self.assertRaises(ValueError):
                    self.early(dict(data, supplicant_us=value), operation=op)
            self.assertEqual(self.early(data, operation=op)["supplicant_us"], 980000)
            self.assertTrue(self.endpoint.call_args.args[0][-1].endswith(" --" + mode))
        self.get.assert_not_called()

    def test_timed_stop_guard_and_report(self):
        data = dict(ok=True, stop_us=1000, stopped_us=8000)
        with self.assertRaises(ValueError):
            self.early(data, operation="stop-timed")
        for bad in [dict(data, polls=1), dict(data, stopped_us=1000)]:
            with self.assertRaises(ValueError):
                self.early(bad, marker=b"", operation="stop-timed")
        self.assertEqual(self.early(data, marker=b"", operation="stop-timed"),
                         dict(stop_us=1000, stopped_us=8000))
        self.assertTrue(self.endpoint.call_args.args[0][-1].endswith(str(CLIENT) + " --stop-timed"))
        self.get.assert_not_called()

    def test_untraced_stop_guards_and_timestamps(self):
        data = dict(ok=True, polls=2, elapsed_ms=11, issue_us=40,
                    supplicant_us=81000, stop_us=81200, stopped_us=381200)
        for mode in ("stop-associating", "stop-completed"):
            action = "rejoin-" + mode
            with self.assertRaises(ValueError):
                self.early(data, operation=action)
            self.assertEqual(self.endpoint.call_count, 1)
            for bad in (dict(data, supplicant_us=0), dict(data, supplicant_us=True),
                        dict(data, supplicant_us=81201), dict(data, other="private"),
                        dict(data, elapsed_ms=90), dict(data, issue_us=201),
                        dict(data, stopped_us=data["stop_us"]),
                        {k: v for k, v in data.items() if k != "supplicant_us"}):
                with self.subTest(mode=mode, bad=bad), self.assertRaises(ValueError):
                    self.early(bad, marker=b"", operation=action)
            result = self.early(data, marker=b"", operation=action)
            self.assertEqual(result, {k: v for k, v in data.items() if k != "ok"})
            command, worker = self.endpoint.call_args.args
            self.assertIn("test ! -e /sys/kernel/shiba_wifi_rejoin", command[-1])
            self.assertIn('test -z "$(cat /sys/power/state)"', command[-1])
            self.assertIn('shiba-wifi-boot.service -p LoadState --value)" = masked', command[-1])
            self.assertTrue(command[-1].endswith(str(CLIENT) + " --" + mode))
            self.assertEqual(worker, Path(wifi["__file__"]).with_name("shiba-wlan-rejoin.py").read_bytes())
        self.get.assert_not_called()

    def test_untraced_stop_rejects_unsafe_kernel(self):
        config = self.root / "config"
        original = config.read_bytes()
        for option in (b"CONFIG_SHIBA_WLAN_AWAKE_TEST=y", b"CONFIG_SUSPEND=y"):
            config.write_bytes(original + option + b"\n")
            with self.assertRaises(ValueError):
                self.early({}, marker=b"", operation="rejoin-stop-associating")
            self.assertEqual(self.endpoint.call_count, 1)
        self.get.assert_not_called()

    def test_wait_stop_report(self):
        op = "rejoin-stop-wait"
        data = dict(ok=True, polls=50, elapsed_ms=300, issue_us=140000,
                    join_checks=27, join_seen=1, stop_us=990000, stopped_us=1700000)
        for bad in (dict(join_seen=2), dict(join_seen=True), dict(join_checks=0),
                    dict(join_seen=0), dict(join_checks=201)):
            with self.assertRaises(ValueError):
                self.early(data | bad, operation=op)
        self.assertEqual(self.early(data, operation=op)["join_seen"], 1)
        self.assertTrue(self.endpoint.call_args.args[0][-1].endswith(" --stop-wait"))
        timeout = dict(data, join_seen=0, issue_us=751000)
        self.assertEqual(self.early(timeout, operation=op)["join_seen"], 0)
        self.get.assert_not_called()

    def test_early_rejoin_only_on_observer(self):
        data = dict(ok=True, polls=3, elapsed_ms=12, issue_us=40)
        for marker in (b"", b"shiba_wifi_rejoin\0" * 2):
            with self.assertRaises(ValueError):
                self.early(data, marker)
            self.assertEqual(self.endpoint.call_count, 1)
        self.assertEqual(self.early(data), dict(polls=3, elapsed_ms=12, issue_us=40))
        cmd, worker = self.endpoint.call_args.args
        self.assertIn("test -r /sys/kernel/shiba_wifi_rejoin", cmd[-1])
        self.assertIn("shiba-wifi-boot.service -p LoadState --value)\" = masked", cmd[-1])
        self.assertIn("5" * 36, cmd[-1])
        self.assertTrue(cmd[-1].endswith(" -IB - " + str(CLIENT)))
        self.assertEqual(worker, Path(wifi["__file__"]).with_name("shiba-wlan-rejoin.py").read_bytes())
        self.get.assert_not_called()

    def test_early_rejoin_report(self):
        for bad in (dict(ok=1), dict(polls=False), dict(polls=0), dict(polls=12001),
                    dict(extra=0), dict(elapsed_ms=60000), dict(issue_us=-1), dict(issue_us=10**6)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.early(dict(ok=True, polls=1, elapsed_ms=0, issue_us=1) | bad)

    def test_baseline_sends_only_worker(self):
        timings = dict(TIMINGS, cpu8_small_ns=2**53 - 1)
        self.assertEqual(self.baseline(timings), timings)
        self.get.assert_not_called()
        self.assertEqual(self.endpoint.call_count, 2)
        probe, worker = self.endpoint.call_args_list
        self.assertTrue(probe.args[0][-1].endswith("cat /sys/kernel/notes"))
        self.assertEqual(probe.args[1], b"")
        argv, data = worker.args
        self.assertEqual(data, Path(wifi["__file__"]).with_name("shiba-wlan-baseline.py").read_bytes())
        self.assertIn("5" * 36, argv[-1])
        self.assertIn(hashlib.sha256(self.client.read_bytes.return_value).hexdigest(), argv[-1])
        self.assertIn("exec " + INTERPRETER.decode() + " -IB -", argv[-1])
        self.assertNotIn("synthetic-profile", str(argv))

    def test_baseline_rejects_wrong_interpreter(self):
        for interpreter in (b"/usr/bin/python3", INTERPRETER + b" -c command"):
            with self.subTest(interpreter=interpreter), self.assertRaises(ValueError):
                self.baseline(TIMINGS, interpreter)
            self.assertEqual(self.endpoint.call_count, 1)
        self.get.assert_not_called()

    def test_baseline_rejects_invalid_timings(self):
        missing = TIMINGS.copy()
        del missing["cpu4_large_ns"]
        for timings in (missing, dict(TIMINGS, name="private"), list(TIMINGS),
                        {"ok": True, "active": True, "associated": True, "ipv4": True}):
            with self.subTest(timings=timings), self.assertRaises(ValueError):
                self.baseline(timings)
        for value in (0, -1, True, 1.0, "1", 2**53):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.baseline(dict(TIMINGS, cpu4_large_ns=value))
        self.get.assert_not_called()

    def test_station_cycle(self):
        worker = Path(wifi["__file__"]).with_name("shiba-station-cycle.py").read_bytes()
        programs = {
            CLIENT: b"#!" + INTERPRETER + b" -IB\n",
            CLIENT.with_name("shiba-wifi-boot"): b"boot",
            CLIENT.parents[1] / "libexec/shiba-wifi.py": b"library",
        }
        read = Path.read_bytes

        def contents(path):
            return programs[path] if path in programs else read(path)

        def cycle(client):
            boot = {"installed": self.check, "installed_ssh": lambda _: ["fake-ssh"], "run": None}
            return wifi["remote_action"](boot, self.root, {"usb_port": "1-2.1"},
                                         self.root, client, "cycle", self.get, self.endpoint)

        self.endpoint.side_effect = [NOTES, b'{"ok":true,"active":true,"ipv4":true,"associated":true}']
        with patch.object(Path, "read_bytes", contents):
            self.assertTrue(cycle(CLIENT)["associated"])
            self.get.assert_not_called()
            self.assertEqual(self.endpoint.call_count, 2)
            argv, data = self.endpoint.call_args.args
            self.assertEqual(data, worker)
            self.assertIn("systemd-run --unit=shiba-station-cycle --wait", argv[-1])
            self.assertIn(INTERPRETER.decode() + ' -IB "$worker"', argv[-1])
            self.assertNotIn("shiba_wifi_activate", argv[-1])
            self.assertNotIn("synthetic-profile", str(argv))
            for blob in (*programs.values(), worker):
                self.assertIn(hashlib.sha256(blob).hexdigest(), argv[-1])

            programs[CLIENT] = b"#!/bin/other-python -IB\n"
            self.endpoint.reset_mock()
            self.endpoint.side_effect = [NOTES]
            with self.assertRaises(ValueError):
                cycle(CLIENT)
            self.assertEqual(self.endpoint.call_count, 1)
            self.get.assert_not_called()

    def test_reports_match_requested_operation(self):
        status = b'{"ok":true,"active":true,"associated":true,"ipv4":false}'
        traffic = b'{"ok":true,"tx_bytes":1,"rx_bytes":1,"tx_bits_per_second":2,"rx_bits_per_second":3}'
        parse = wifi["checked_report"]
        self.assertFalse(parse(status)["ipv4"])
        self.assertEqual(parse(traffic, "traffic")["rx_bytes"], 1)
        for action in ("traffic", "launch", "reconnect", "cycle", "stop"):
            with self.assertRaises(ValueError):
                parse(status, action)
        with self.assertRaises(ValueError):
            parse(traffic)
        with self.assertRaises(ValueError):
            parse(traffic.replace(b":3", b":0"), "traffic")

    def test_invalid_command(self):
        self.client.__str__.return_value += " --extra"
        with self.assertRaises(ValueError):
            self.launch()
        self.get.assert_not_called()

    def test_reject_extra_or_private_output(self):
        for raw in [b'{"ok":true,"name":"private"}',
                    b'{"active":true,"ok":false}',
                    b'{"ok":true,"active":1,"associated":false,"ipv4":false}',
                    b'{"ok":true,"tx_bytes":1,"rx_bytes":1,"tx_bits_per_second":0,"rx_bits_per_second":"secret"}']:
            with self.assertRaises(ValueError):
                wifi["checked_report"](raw)


if __name__ == "__main__":
    unittest.main()
