#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the workstation handoff with an isolated fake SSH endpoint."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock, patch

wifi = runpy.run_path(str(Path(__file__).resolve().parents[1] / "tools/shiba-wifi.py"))
CLIENT = Path("/nix/store/" + "a" * 32 + "-shiba-station-tools/bin/shiba-station")
NOTES = b"N" * 84
INTERPRETER = b"/nix/store/" + b"c" * 32 + b"-python3-minimal-3.14.8/bin/python3"
TIMINGS = {f"cpu{cpu}_{work}_ns": 1 for cpu in (0, 4, 8) for work in ("loop", "small", "large")}
WIRED_CALLBACKS = ("phosh-wifi-callbacks", "phosh-wifi-callbacks-power")
CALLBACK_UNPLUGGED = "phosh-wifi-callbacks-unplugged"
CALLBACK_UNPLUGGED_POWER = "phosh-wifi-callbacks-unplugged-power"
UNPLUGGED_CALLBACKS = (CALLBACK_UNPLUGGED, CALLBACK_UNPLUGGED_POWER)
CALLBACK_ACTIONS = (*WIRED_CALLBACKS, *UNPLUGGED_CALLBACKS)
STANDBY = ("phosh-standby", "phosh-power-standby", "phosh-endurance", "phosh-unplugged", *CALLBACK_ACTIONS)
STANDBY_CLI = (*STANDBY, "phosh-wifi-meter", "phosh-wifi-meter-long", "phosh-wifi-ticks", "phosh-wifi-domains",
               "phosh-wifi-gpu-meter", "phosh-wifi-main-meter")
STANDBY_OPS = STANDBY + ("standby-result",)
ENDURANCE = b"CONFIG_SHIBA_PHOSH_WIFI_ENDURANCE_TEST=y\nCONFIG_LOG_BUF_SHIFT=22\n"
UNPLUGGED = b"CONFIG_SHIBA_PHOSH_WIFI_UNPLUGGED_TEST=y\nCONFIG_LOG_BUF_SHIFT=22\n"
CALLBACKS = b"CONFIG_SHIBA_PHOSH_CALLBACKS_TEST=y\n"
CALLBACK_MARKER = b"shiba-callbacks: pmu=1/1 i2c=1/1 usi=2 buses=4/4\n"
POWER_MARKER = b"freeze-1-power\0"
EXTRA = {"phosh-endurance": ENDURANCE, "phosh-unplugged": UNPLUGGED, **dict.fromkeys(WIRED_CALLBACKS, CALLBACKS),
         **dict.fromkeys(UNPLUGGED_CALLBACKS, CALLBACKS + UNPLUGGED)}
RESTART = b"phosh Wi-Fi restart after thaw\n"
ONLINE = b'{"ok":true,"active":true,"associated":true,"ipv4":true}'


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

    def remote(self, action, *, args=None):
        boot = {"installed": self.check, "installed_ssh": lambda _: ["fake-ssh"], "run": None}
        return wifi["remote_action"](boot, self.root, {"usb_port": "1-2.1"},
                                     self.root, self.client, action, self.get, self.endpoint, args=args)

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
        for op in ("phosh-cycle", "phosh-power-cycle", "phosh-rejoin", "phosh-power-rejoin", *STANDBY_CLI):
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
        with self.assertRaises(ValueError):
            wifi["paired_paths"](command(operation="awake-stop", round=31, country=None), pair)
        for op in ("stop-timed", "rejoin-stop-associating", "rejoin-stop-completed", "standby-result"):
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

    def test_standby_arguments(self):
        # Exercise the real parser and path checks, stopping before USB access.
        main = wifi["main"]
        relay = Mock(return_value={"ok": True})

        def run(op, *flags):
            relay.reset_mock()
            with (patch.object(sys, "argv", ["shiba-wifi", "run", op, *flags]),
                  patch.object(Path, "home", return_value=self.root),
                  patch.dict(main.__globals__, relay=relay, resource=Mock(), os=Mock()),
                  redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO())):
                main()

        paths = ("--kernel", "image", "--tools", "station")
        assets = ("--country", "US", "--firmware", "radio", "--regdb", "rules")
        for op in (*STANDBY_CLI, "standby-result"):
            args = paths + (assets if op in STANDBY_CLI else ())
            run(op, *args)
            relay.assert_called_once()
            parsed = relay.call_args.args[0]
            self.assertEqual(parsed.operation, op)
            self.assertIsNone(parsed.round)
            self.assertEqual(bool(parsed.firmware and parsed.regdb and parsed.country), op in STANDBY_CLI)
            for invalid in (args + ("--round", "1"), args[2:], args[:2] + args[4:],
                            paths + assets[2:], paths if op in STANDBY_CLI else paths + assets):
                with self.subTest(op=op, flags=invalid), self.assertRaises(SystemExit):
                    run(op, *invalid)
                relay.assert_not_called()
        run("awake-stop", *paths, "--round", "31")
        self.assertEqual(relay.call_args.args[0].round, 31)
        for op, number in (("awake-stop", 30), ("awake-stop", 32), ("awake-start", 31),
                           ("phosh-rejoin", 31), ("freezer-cycle", 31)):
            args = paths if op == "awake-stop" else paths + assets
            with self.subTest(op=op, number=number), self.assertRaises(SystemExit):
                run(op, *args, "--round", str(number))
            relay.assert_not_called()

    def standby_config(self):
        return ((self.root / "config").read_bytes() +
                b"CONFIG_CFG80211_REQUIRE_SIGNED_REGDB=y\nCONFIG_CFG80211_USE_KERNEL_REGDB_KEYS=y\n"
                b"CONFIG_SHIBA_WLAN_AWAKE_TEST=y\nCONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST=y\n"
                b"CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST=y\nCONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST=y\n"
                b"CONFIG_SHIBA_PHOSH_FREEZER_TEST=y\nCONFIG_SHIBA_PHOSH_POWER_WAKE_TEST=y\n"
                b"CONFIG_PM_SLEEP=y\nCONFIG_FW_CACHE=y\nCONFIG_SHIBA_WLAN_MSI=y\n")

    def test_standby_requires_individual_kernel(self):
        config = self.root / "config"
        valid = self.standby_config()
        # Include the ordinary station and the older single-restart image.
        for invalid in (config.read_bytes(), valid.replace(b"CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST=y\n", b""),
                        valid.replace(b"CONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST=y\n", b""),
                        valid.replace(b"CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST=y\n", b""),
                        valid + b"CONFIG_SUSPEND=y\n", valid + b"CONFIG_SHIBA_WLAN_FREEZER_TEST=y\n"):
            config.write_bytes(invalid)
            for op in STANDBY_OPS:
                with self.subTest(op=op, config=invalid), self.assertRaises(ValueError):
                    self.remote(op, args=SimpleNamespace(round=None))
        self.check.assert_not_called()
        self.endpoint.assert_not_called()
        self.get.assert_not_called()

    def test_standby_checks_boot_before_profile(self):
        base = self.standby_config()
        for image in (NOTES, NOTES + RESTART * 2, NOTES * 2 + RESTART):
            (self.root / "Image").write_bytes(image)
            for op in STANDBY_OPS:
                (self.root / "config").write_bytes(base + EXTRA.get(op, b""))
                self.endpoint.reset_mock()
                with self.subTest(op=op, image=image), self.assertRaises(ValueError):
                    self.remote(op, args=SimpleNamespace(round=None))
                self.endpoint.assert_called_once()
                guard = self.endpoint.call_args.args[0][-1]
                self.assertIn("shiba.phosh_wifi_resume=1", guard)
                self.assertIn("shiba.phosh_wifi_cycles=1", guard)
                self.assertIn("systemd.mask=shiba-wifi-boot.service", guard)
                if op in CALLBACK_ACTIONS:
                    self.assertIn("shiba.phosh_callbacks=1", guard)
                if op in WIRED_CALLBACKS:
                    self.assertNotIn("printk: log buffer data", guard)
                elif op in EXTRA:
                    flag = "endurance" if op == "phosh-endurance" else "unplugged"
                    self.assertIn(f"shiba.phosh_wifi_{flag}=1", guard)
                    self.assertIn("printk: log buffer data", guard)
                    self.assertIn("4194304", guard)
                    self.assertNotIn("log_buf_len", guard)
        self.get.assert_not_called()

    def standby_image(self):
        observer = runpy.run_path(str(Path(__file__).with_name("wlan-freezer-relay.py")))["observer_image"]
        (self.root / "config").write_bytes(self.standby_config())
        (self.root / "Image").write_bytes(observer() + RESTART)

    def test_standby_armed(self):
        self.standby_image()
        base = (self.root / "config").read_bytes()
        image = (self.root / "Image").read_bytes()
        args = SimpleNamespace(round=None, country="US",
                               regdb=Path("/nix/store/" + "a" * 32 + "-wireless-regdb-2026.09.03"))
        self.client = CLIENT
        read = Path.read_bytes

        def contents(path):
            if path == CLIENT:
                return b"#!" + INTERPRETER + b" -IB\n"
            return b"helper" if path.is_relative_to(CLIENT.parents[1]) else read(path)

        # The activation frames are synthetic. Exercise the actual profile
        # handoff and require the acknowledgement for the requested mode.
        with (patch.object(Path, "read_bytes", contents),
              patch.dict(wifi["freezer_cycle"].__globals__, activation_frames=lambda _: b"frames:")):
            for op in STANDBY:
                power = op in ("phosh-power-standby", "phosh-wifi-callbacks-power", CALLBACK_UNPLUGGED_POWER)
                (self.root / "config").write_bytes(base + EXTRA.get(op, b""))
                markers = CALLBACK_MARKER if op in CALLBACK_ACTIONS else b""
                if op in ("phosh-wifi-callbacks-power", CALLBACK_UNPLUGGED_POWER):
                    markers += POWER_MARKER
                (self.root / "Image").write_bytes(image + markers)
                mode = b"power\n" if power else b"timer\n"
                expected = {"armed": True, "power": power}
                if op in ("phosh-unplugged", *UNPLUGGED_CALLBACKS):
                    mode = b"unplugged-power\n" if power else b"unplugged\n"
                    expected["unplugged"] = True
                self.get.reset_mock()
                self.endpoint.side_effect = [NOTES, ONLINE.replace(b'"associated":true', b'"associated":false')]
                with self.assertRaises(ValueError):
                    self.remote(op, args=args)
                self.get.assert_not_called()
                self.endpoint.side_effect = [NOTES, ONLINE, mode]
                self.assertEqual(self.remote(op, args=args), expected)
                self.get.assert_called_once_with()
                command, payload = self.endpoint.call_args.args
                self.assertNotIn("synthetic-profile", str(command))
                self.assertTrue(payload.endswith(b"frames:synthetic-profile"))
                self.assertLess(len(command[-1].encode()), 128 * 1024)
                if op == "phosh-endurance":
                    self.assertIn('> "$dir/start31"', command[-1])
                    self.assertIn('> "$dir/stop30"', command[-1])
                    self.assertNotIn('> "$dir/stop31"', command[-1])
                    self.assertGreater(len(payload), 128 * 1024)
                for bad in (b"", mode.rstrip(), mode * 2, b"timer\n", b"power\n", b"unplugged\n", b"unplugged-power\n"):
                    if bad == mode:
                        continue
                    self.endpoint.side_effect = [NOTES, ONLINE, bad]
                    with self.assertRaises(ValueError):
                        self.remote(op, args=args)

    def test_callbacks_kernel_and_rounds(self):
        self.standby_image()
        config = self.root / "config"
        short = config.read_bytes()
        trial = short + CALLBACKS
        for invalid in (short, short + ENDURANCE, short + UNPLUGGED,
                        trial + CALLBACKS, trial + ENDURANCE, trial + UNPLUGGED,
                        trial.replace(CALLBACKS, CALLBACKS.replace(b"=y", b"=m")),
                        trial.replace(CALLBACKS, CALLBACKS.replace(b"=y", b"=n")),
                        trial.replace(b"CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST=y\n", b""),
                        trial.replace(b"CONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST=y\n", b""),
                        trial.replace(b"CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST=y\n", b"")):
            config.write_bytes(invalid)
            for op in WIRED_CALLBACKS:
                with self.subTest(invalid=invalid, op=op), self.assertRaises(ValueError):
                    self.remote(op, args=SimpleNamespace(round=None))
        config.write_bytes(trial)
        for op, number in (("phosh-standby", None), ("phosh-power-standby", None),
                           ("phosh-endurance", None), ("phosh-unplugged", None),
                           ("phosh-cycle", None), ("phosh-power-cycle", None), ("freezer-cycle", 1),
                           ("phosh-rejoin", 1), ("phosh-power-rejoin", 1),
                           ("awake-start", 2), ("awake-start", 4),
                           ("awake-stop", 2), ("awake-stop", 3), ("awake-stop", 31)):
            with self.subTest(op=op, number=number), self.assertRaises(ValueError):
                self.remote(op, args=SimpleNamespace(round=number))
        self.check.assert_not_called()
        self.endpoint.assert_not_called()
        self.get.assert_not_called()

    def test_callbacks_unplugged_kernel_and_rounds(self):
        self.standby_image()
        config = self.root / "config"
        short = config.read_bytes()
        trial = short + CALLBACKS + UNPLUGGED
        for invalid in (short, short + UNPLUGGED, short + CALLBACKS, short + ENDURANCE,
                        trial + b"CONFIG_SHIBA_PHOSH_WIFI_ENDURANCE_TEST=y\n", trial + CALLBACKS,
                        trial + b"CONFIG_SHIBA_PHOSH_WIFI_UNPLUGGED_TEST=y\n",
                        trial.replace(b"CONFIG_LOG_BUF_SHIFT=22", b"CONFIG_LOG_BUF_SHIFT=17"),
                        trial.replace(b"CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST=y\n", b""),
                        trial.replace(b"CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST=y\n", b"")):
            config.write_bytes(invalid)
            for op in UNPLUGGED_CALLBACKS:
                with self.subTest(invalid=invalid, op=op), self.assertRaises(ValueError):
                    self.remote(op, args=SimpleNamespace(round=None))
        config.write_bytes(trial)
        for op in (*WIRED_CALLBACKS, "phosh-standby", "phosh-power-standby", "phosh-unplugged",
                   "phosh-endurance", "phosh-cycle", "phosh-power-cycle", "phosh-rejoin", "phosh-power-rejoin"):
            with self.subTest(op=op), self.assertRaises(ValueError):
                self.remote(op, args=SimpleNamespace(round=1 if op.endswith("rejoin") else None))
        for op, number in (("awake-start", 2), ("awake-stop", 2), ("awake-stop", 3), ("awake-stop", 31)):
            with self.subTest(op=op, number=number), self.assertRaises(ValueError):
                self.remote(op, args=SimpleNamespace(round=number))
        self.check.assert_not_called()
        self.endpoint.assert_not_called()
        self.get.assert_not_called()

    def test_callbacks_unplugged_image(self):
        self.standby_image()
        config = self.root / "config"
        config.write_bytes(config.read_bytes() + CALLBACKS + UNPLUGGED)
        image = self.root / "Image"
        base = image.read_bytes()
        for marker in (b"", CALLBACK_MARKER * 2, CALLBACK_MARKER + POWER_MARKER * 2):
            image.write_bytes(base + marker)
            for op in (*UNPLUGGED_CALLBACKS, "standby-result", "launch"):
                self.endpoint.reset_mock()
                with self.subTest(op=op, marker=marker), self.assertRaises(ValueError):
                    self.remote(op, args=SimpleNamespace(round=None, country="US"))
                self.endpoint.assert_called_once()
        for marker in (b"", POWER_MARKER[:-1], b"freeze-1-power-extra\0", b"freeze-2-power\0"):
            image.write_bytes(base + CALLBACK_MARKER + marker)
            self.endpoint.reset_mock()
            with self.subTest(marker=marker), self.assertRaises(ValueError):
                self.remote(CALLBACK_UNPLUGGED_POWER, args=SimpleNamespace(round=None, country="US"))
            self.endpoint.assert_called_once()
        image.write_bytes(base + CALLBACK_MARKER + POWER_MARKER)
        self.endpoint.side_effect = [NOTES, b'{"ok":true,"active":false,"associated":false,"ipv4":false}', b""]
        self.assertEqual(self.remote("awake-stop", args=SimpleNamespace(round=4)), {"activated": False})
        command, payload = self.endpoint.call_args.args
        self.assertIn("shiba.phosh_callbacks=1", command[-1])
        self.assertIn("shiba.phosh_wifi_unplugged=1", command[-1])
        self.assertFalse(payload)
        self.get.assert_not_called()

    def test_callbacks_power_marker_before_profile(self):
        self.standby_image()
        config = self.root / "config"
        config.write_bytes(config.read_bytes() + CALLBACKS)
        image = self.root / "Image"
        base = image.read_bytes() + CALLBACK_MARKER
        for marker in (b"", POWER_MARKER * 2, POWER_MARKER[:-1], b"freeze-1-power-extra\0", b"freeze-2-power\0"):
            image.write_bytes(base + marker)
            self.endpoint.reset_mock()
            with self.subTest(marker=marker), self.assertRaises(ValueError):
                self.remote("phosh-wifi-callbacks-power", args=SimpleNamespace(round=None, country="US"))
            self.endpoint.assert_called_once()
            self.assertTrue(self.endpoint.call_args.args[0][-1].endswith("/sys/kernel/notes"))
        self.get.assert_not_called()

    def test_callbacks_image_and_station(self):
        self.standby_image()
        config = self.root / "config"
        image = self.root / "Image"
        base = image.read_bytes()
        image.write_bytes(base + CALLBACK_MARKER)
        with self.assertRaises(ValueError):
            self.launch()
        config.write_bytes(config.read_bytes() + CALLBACKS)
        for marker in (b"", CALLBACK_MARKER * 2, CALLBACK_MARKER.replace(b"buses=4/4", b"buses=4/3")):
            image.write_bytes(base + marker)
            with self.assertRaises(ValueError):
                self.launch()
        self.get.assert_not_called()
        image.write_bytes(base + CALLBACK_MARKER)
        self.assertTrue(self.launch()["associated"])
        off = b'{"ok":true,"active":false,"associated":false,"ipv4":false}'
        for op in ("online", "status", "reconnect", "stop"):
            self.endpoint.side_effect = [NOTES, off if op == "stop" else ONLINE]
            self.assertEqual(self.remote(op)["ipv4"], op != "stop")
            self.assertIn("shiba.phosh_callbacks=1", self.endpoint.call_args.args[0][-1])
        for number in (1, 4):
            self.endpoint.side_effect = [NOTES, off, b""]
            self.assertEqual(self.remote("awake-stop", args=SimpleNamespace(round=number)), {"activated": False})
            self.assertIn(f"number={number}\n", self.endpoint.call_args.args[0][-1])

    def test_unplugged_kernel_and_rounds(self):
        self.standby_image()
        config = self.root / "config"
        short = config.read_bytes()
        trial = short + UNPLUGGED
        for cfg, op, number in (
                (short, "phosh-unplugged", None), (short + ENDURANCE, "phosh-unplugged", None),
                (trial + UNPLUGGED, "phosh-unplugged", None),
                (trial + b"CONFIG_SHIBA_PHOSH_WIFI_ENDURANCE_TEST=y\n", "phosh-unplugged", None),
                (trial.replace(UNPLUGGED, UNPLUGGED.replace(b"=y", b"=m")), "phosh-unplugged", None),
                (trial.replace(b"CONFIG_LOG_BUF_SHIFT=22\n", b""), "phosh-unplugged", None),
                (trial.replace(b"CONFIG_LOG_BUF_SHIFT=22", b"CONFIG_LOG_BUF_SHIFT=20"), "awake-start", 1),
                (trial + b"CONFIG_LOG_BUF_SHIFT=22\n", "standby-result", None),
                (trial.replace(b"CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST=y\n", b""), "phosh-unplugged", None),
                (trial.replace(b"CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST=y\n", b""), "awake-start", 1),
                (trial, "phosh-standby", None), (trial, "phosh-power-standby", None),
                (trial, "phosh-endurance", None), (trial, "phosh-cycle", None),
                (trial, "phosh-power-cycle", None), (trial, "freezer-cycle", 1),
                (trial, "phosh-rejoin", 1), (trial, "phosh-power-rejoin", 1),
                (trial, "awake-start", 2), (trial, "awake-start", 4),
                (trial, "awake-stop", 2), (trial, "awake-stop", 3), (trial, "awake-stop", 31)):
            config.write_bytes(cfg)
            with self.subTest(op=op, number=number), self.assertRaises(ValueError):
                self.remote(op, args=SimpleNamespace(round=number))
        self.check.assert_not_called()
        self.endpoint.assert_not_called()
        config.write_bytes(trial)
        self.endpoint.side_effect = [NOTES, b'{"ok":true,"active":false,"associated":false,"ipv4":false}', b""]
        self.assertEqual(self.remote("awake-stop", args=SimpleNamespace(round=4)), {"activated": False})
        command, payload = self.endpoint.call_args.args
        self.assertIn("shiba.phosh_wifi_unplugged=1", command[-1])
        self.assertIn("number=4\n", command[-1])
        self.assertFalse(payload)
        self.get.assert_not_called()

    def test_endurance_kernel_and_rounds(self):
        self.standby_image()
        config = self.root / "config"
        short = config.read_bytes()
        long = short + ENDURANCE
        for cfg, op, number in (
                (short, "phosh-endurance", None), (short, "awake-stop", 31),
                (long + ENDURANCE, "phosh-endurance", None),
                (long.replace(ENDURANCE, ENDURANCE.replace(b"=y", b"=m")), "phosh-endurance", None),
                (long.replace(b"CONFIG_LOG_BUF_SHIFT=22\n", b""), "phosh-endurance", None),
                (long.replace(b"CONFIG_LOG_BUF_SHIFT=22", b"CONFIG_LOG_BUF_SHIFT=20"), "awake-start", 1),
                (long + b"CONFIG_LOG_BUF_SHIFT=22\n", "standby-result", None),
                (long + b"CONFIG_LOG_BUF_SHIFT=20\n", "awake-stop", 31),
                (long.replace(b"CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST=y\n", b""), "phosh-endurance", None),
                (long.replace(b"CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST=y\n", b""), "awake-start", 1),
                (long, "phosh-standby", None), (long, "phosh-power-standby", None),
                (long, "phosh-rejoin", 1), (long, "phosh-power-rejoin", 1),
                (long, "awake-start", 2), (long, "awake-start", 31),
                (long, "awake-stop", 4), (long, "awake-stop", 30), (long, "awake-stop", 32)):
            config.write_bytes(cfg)
            with self.subTest(op=op, number=number), self.assertRaises(ValueError):
                self.remote(op, args=SimpleNamespace(round=number))
        self.check.assert_not_called()
        self.endpoint.assert_not_called()
        config.write_bytes(long)
        self.endpoint.side_effect = [NOTES, b'{"ok":true,"active":false,"associated":false,"ipv4":false}', b""]
        self.assertEqual(self.remote("awake-stop", args=SimpleNamespace(round=31)), {"activated": False})
        command, payload = self.endpoint.call_args.args
        self.assertIn("shiba.phosh_wifi_endurance=1", command[-1])
        self.assertIn("number=31\n", command[-1])
        self.assertFalse(payload)
        self.get.assert_not_called()

    def test_standby_initial_radio(self):
        self.standby_image()
        config = self.root / "config"
        short = config.read_bytes()
        image = self.root / "Image"
        base = image.read_bytes()
        args = SimpleNamespace(round=1, country="US",
                               regdb=Path("/nix/store/" + "a" * 32 + "-wireless-regdb-2026.09.03"))
        self.client = CLIENT
        read = Path.read_bytes
        with (patch.object(Path, "read_bytes", lambda p: b"station" if p == CLIENT else read(p)),
              patch.dict(wifi["awake_radio"].__globals__, activation_frames=lambda _: b"frames")):
            for extra in (ENDURANCE, CALLBACKS, CALLBACKS + UNPLUGGED):
                self.get.reset_mock()
                config.write_bytes(short + extra)
                image.write_bytes(base + (CALLBACK_MARKER if CALLBACKS in extra else b""))
                self.endpoint.side_effect = [NOTES, b'{"ok":true,"active":false,"associated":false,"ipv4":false}',
                                             b"", NOTES, ONLINE]
                self.assertEqual(self.remote("awake-start", args=args), {"activated": True})
                self.get.assert_not_called()
                command, payload = self.endpoint.call_args.args
                self.assertIn("number=1\n", command[-1])
                self.assertEqual(payload, b"frames")
                self.assertTrue(self.remote("online")["ipv4"])
                self.get.assert_called_once_with()
                command, payload = self.endpoint.call_args.args
                self.assertEqual("printk: log buffer data" in command[-1], extra != CALLBACKS)
                self.assertEqual("4194304" in command[-1], extra != CALLBACKS)
                self.assertEqual("shiba.phosh_callbacks=1" in command[-1], CALLBACKS in extra)
                self.assertEqual("shiba.phosh_wifi_unplugged=1" in command[-1], UNPLUGGED in extra)
                self.assertTrue(command[-1].endswith("shiba-station online"))
                self.assertEqual(payload, b"synthetic-profile")

    def test_standby_result(self):
        self.standby_image()
        args = SimpleNamespace(round=None)
        # Observe the feed at verification, at activation, and after activation.
        samples = ((1100, 0, 1100, 60), (1200, 350, 2250, 35), (1300, 0, 37300, 42))
        rows = b"".join(f"{ms} {wait} 700 3000 9800 1500 {feed} {left}\n".encode()
                        for ms, wait, feed, left in samples)
        timings = [dict(verify_ms=ms, reload_ms=wait, guard_ms=700, radio_ms=3000, associate_ms=9800,
                        ipv4_ms=1500, feed_ms=feed, headroom_s=left)
                   for ms, wait, feed, left in samples]
        for mode, power in ((b"power\n", True), (b"timer\n", False)):
            self.endpoint.side_effect = [NOTES, mode + rows + ONLINE]
            self.assertEqual(self.remote("standby-result", args=args),
                             dict(active=True, associated=True, ipv4=True, power=power, cycles=timings))
            self.assertEqual(self.endpoint.call_args.args[1], b"")
        for raw in (rows + ONLINE, b"timer\n" + rows.replace(b"1100", b"01100", 1) + ONLINE,
                    b"power\n" + rows + ONLINE.replace(b'"ipv4":true', b'"ipv4":false')):
            self.endpoint.side_effect = [NOTES, raw]
            with self.assertRaises(ValueError):
                self.remote("standby-result", args=args)
        for old, new in ((b"1100 60\n", b"1099 60\n"), (b"1100 60\n", b"1100 61\n"),
                         (b"2250 35\n", b"2250 34\n"), (b"2250 35\n", b"2251 41\n"),
                         (b"37300 42\n", b"37301 42\n"), (b"37300 42\n", b"37300 41\n"),
                         (b"37300 42\n", b"037300 42\n"), (b"37300 42\n", b"37300 042\n")):
            self.endpoint.side_effect = [NOTES, b"timer\n" + rows.replace(old, new) + ONLINE]
            with self.subTest(replacement=new), self.assertRaises(ValueError):
                self.remote("standby-result", args=args)
        self.get.assert_not_called()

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
