#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the persistent WLAN deployment with synthetic files and no services."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import os
from pathlib import Path
import runpy
import stat
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "pkgs/shiba-station"
NOTES = b"N" * 84
STORE = "/nix/store/" + "a" * 32
SEALED = b"mock-sealed-record"
MARKER = b"synthetic-profile-only"
BLOB = b"synthetic-frame-only"


def digest(data):
    return hashlib.sha256(data).hexdigest().encode()


class Service(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.state = self.root / "state"
        self.units = self.root / "units"
        self.base = self.root / "tools"
        self.notes = self.root / "notes"
        self.notes.write_bytes(NOTES)
        self.device = self.root.stat().st_dev
        self.db = self.root / "regdb/lib/firmware"
        self.db.mkdir(parents=True)
        self.regdb = Mock(spec=Path)
        self.regdb.__str__ = Mock(return_value=STORE + "-wireless-regdb-2026.01.01")
        self.regdb.__truediv__ = Mock(side_effect=lambda *args: self.root / "regdb" / args[-1])
        self.wifi = runpy.run_path(str(ROOT / "tools/shiba-wifi.py"))["remote_action"].__globals__
        self.station = runpy.run_path(str(PACKAGE / "station.py"))
        self.boot = runpy.run_path(str(PACKAGE / "boot.py"))["operate"].__globals__
        self.client = self.base / "bin/shiba-station"
        self.calls = []
        self.fault = None
        self.active = b"inactive"
        self.unit = self.boot["UNIT"]
        unit = self.base / "lib/systemd/system" / self.unit
        unit.parent.mkdir(parents=True)
        unit.write_bytes((PACKAGE / self.unit).read_bytes())
        # Bind all absolute paths, command execution and process-wide settings
        # in this runpy namespace only. Never start a service or access a key.
        self.boot.update(
            BASE=self.base, CLIENT=self.client, REGDB=self.regdb, STATE=self.state,
            GC=self.root / "gc", UNITS=self.units, NOTES=self.notes, Path=self.path,
            os=Mock(wraps=os, environ={"INVOCATION_ID": "test"}, umask=Mock(return_value=0o077)),
            subprocess=SimpleNamespace(run=self.command, PIPE=subprocess.PIPE, DEVNULL=subprocess.DEVNULL))
        self.links = self.boot["links"]()
        self.profile = self.wifi["station"]("test-only", MARKER.decode(), True)
        blobs = {name: BLOB + bytes(i + 1) for i, name in enumerate(self.wifi["layout"]())}
        self.wifi["layout"] = lambda: {name: len(data) for name, data in blobs.items()}
        self.wifi["firmware_files"] = lambda _: blobs
        self.frames = b"".join(digest(data) + data for data in blobs.values())
        for name in ("regulatory.db", "regulatory.db.p7s"):
            (self.db / name).write_bytes(name.encode())
            self.frames += digest(name.encode())
        self.payload = self.frames + self.profile

    def path(self, name):
        if name == "/":
            return self.root
        if name == "/dev/mapper/mobile-root":
            return SimpleNamespace(stat=lambda: SimpleNamespace(st_rdev=self.device))
        self.assertTrue(Path(name).is_relative_to(self.root))
        return Path(name)

    def no_payload(self, value):
        self.assertNotIn(MARKER.decode(), str(value))
        self.assertNotIn(BLOB.decode(), str(value))
        self.assertNotIn(SEALED.decode(), str(value))

    def command(self, argv, *, input, stdout, stderr, env, check, timeout):
        self.no_payload((argv, env))
        self.assertEqual((stdout, stderr, check), (subprocess.PIPE, subprocess.DEVNULL, True))
        self.calls.append(argv[0])
        if self.fault in argv:
            raise subprocess.CalledProcessError(1, argv)
        result = b""
        if argv[0] == "systemd-creds":
            self.assertIn("--name=shiba-wifi-station", argv)
            self.assertEqual(argv[-2:], ("-", "-"))
            if argv[1] == "encrypt":
                self.assertIn("--with-key=host", argv)
                self.assertEqual(input, self.profile)
                result = input if self.fault == "plaintext" else SEALED
            else:
                self.assertEqual(argv[1], "decrypt")
                self.assertIn("--refuse-null", argv)
                self.assertEqual(input, SEALED)
                result = b"invalid" if self.fault == "mismatch" else self.profile
        elif argv[0] == "systemctl":
            self.assertFalse(input)
            if "UnitPath" in argv:
                result = str(self.units).encode()
            elif "LoadState" in argv:
                result = b"masked" if self.fault == "masked" else b"loaded"
            elif "ActiveState" in argv:
                self.assertEqual(argv[-1], "shiba-station.service")
                result = self.active
            else:
                self.assertEqual(argv[1:], ("daemon-reload",))
        elif argv[0] == "bash":
            self.assertEqual(argv[1], "-c")
            self.assertIn(self.wifi["RADIO_GUARD"], argv[2])
            self.assertIn("pcie_aspm=off", argv[2])
            self.assertNotIn("@STAGE@", argv[2])
            self.assertEqual(input, self.frames)
        else:
            self.assertEqual(argv, (self.client, "_boot"))
            self.assertEqual(input, self.profile)
        return SimpleNamespace(stdout=result)

    def operate(self, action, payload=b"", tty=False):
        self.boot["sys"] = SimpleNamespace(
            stdin=SimpleNamespace(isatty=lambda: tty, buffer=io.BytesIO(payload)))
        log = io.StringIO()
        try:
            with redirect_stdout(log), redirect_stderr(log):
                self.boot["operate"](action, self.wifi, self.station)
        finally:
            self.assertEqual(log.getvalue(), "")

    def empty(self):
        self.assertFalse(os.path.lexists(self.state))
        self.assertFalse(any(os.path.lexists(p) for p in self.links))
        self.assertFalse(list(self.root.glob(".shiba-wifi-*")))

    def install(self):
        self.operate("provision", self.payload)
        self.assertEqual(stat.S_IMODE(self.state.stat().st_mode), 0o700)
        self.assertEqual({p.name for p in self.state.iterdir()}, set(self.boot["FILES"]))
        for path in self.state.iterdir():
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o400)
            self.assertNotIn(MARKER, path.read_bytes())
        self.assertEqual((self.state / "kernel").read_bytes(), digest(NOTES))
        self.assertEqual((self.state / "station.cred").read_bytes(), SEALED)
        self.assertEqual((self.state / "firmware").read_bytes(), self.frames)
        for path, target in self.links.items():
            self.assertEqual(path.readlink(), target)
        self.calls.clear()

    def test_cycle(self):
        self.operate("check")
        self.empty()
        self.install()
        with self.assertRaises(ValueError):
            self.operate("provision", self.payload)
        self.operate("start")
        self.assertEqual(self.calls, ["systemd-creds", "bash", self.client])
        self.active = b"active"
        with self.assertRaises(ValueError):
            self.operate("unprovision")
        self.active = b"inactive"
        self.operate("unprovision")
        self.empty()

    def test_foreign_install(self):
        alias = self.units / self.unit
        alias.parent.mkdir()
        alias.symlink_to(self.root / "missing")
        with self.assertRaises(ValueError):
            self.operate("provision", self.payload)
        self.assertEqual(alias.readlink(), self.root / "missing")
        self.assertFalse(self.state.exists())

    def test_failed_publish_preserves_competing_state(self):
        other = self.state / "firmware"

        def race(src, dest):
            dest.mkdir()
            other.write_bytes(b"other owner")
            os.rename(src, dest)

        self.boot["os"].rename.side_effect = race
        with self.assertRaises(OSError):
            self.operate("provision", self.payload)
        self.assertEqual(other.read_bytes(), b"other owner")
        self.assertFalse(list(self.root.glob(".shiba-wifi-*")))

    def test_late_link_collision_preserves_foreign_owner(self):
        # Occupy the last link after check_empty, when the other links
        # are about to be installed. Only our earlier links may be removed.
        alias = self.units / "multi-user.target.wants" / self.unit

        def race(src, dest):
            os.rename(src, dest)
            alias.parent.mkdir(parents=True)
            alias.symlink_to(self.root / "foreign")

        self.boot["os"].rename.side_effect = race
        with self.assertRaises(FileExistsError):
            self.operate("provision", self.payload)
        self.assertEqual(alias.readlink(), self.root / "foreign")
        alias.unlink()
        self.empty()

    def test_rollback(self):
        for fault in ("encrypt", "decrypt", "plaintext", "mismatch", "daemon-reload", "LoadState", "masked"):
            self.fault = fault
            with self.subTest(fault=fault), self.assertRaises((ValueError, subprocess.CalledProcessError)):
                self.operate("provision", self.payload)
            self.empty()

    def test_bad_input_never_published(self):
        for data in (b"", self.frames, self.payload[1:], b"!" + self.payload[1:],
                     self.frames + b"invalid", self.frames + b"x" * 512):
            with self.assertRaises((ValueError, self.station["Refused"])):
                self.operate("provision", data)
            self.empty()
        with self.assertRaises(ValueError):
            self.operate("provision", self.payload, tty=True)
        self.assertFalse(self.calls)

    def test_foreign_link_and_state_refused(self):
        self.install()
        for path, target in self.links.items():
            path.unlink()
            path.symlink_to(self.root / "foreign")
            for action in ("start", "unprovision"):
                with self.assertRaises(ValueError):
                    self.operate(action)
            self.assertEqual(path.readlink(), self.root / "foreign")
            path.unlink()
            path.symlink_to(target)
        extra = self.state / "unowned"
        extra.touch()
        with self.assertRaises(ValueError):
            self.operate("unprovision")
        extra.unlink()
        (self.state / "firmware").chmod(0o644)
        with self.assertRaises(ValueError):
            self.operate("unprovision")
        self.assertFalse(self.calls)

    def test_owner_and_link_count(self):
        self.install()
        alias = self.root / "alias"
        alias.hardlink_to(self.state / "station.cred")
        with self.assertRaises(ValueError):
            self.operate("unprovision")
        alias.unlink()
        self.wifi["os"] = Mock(wraps=os)
        self.wifi["os"].geteuid.return_value = os.geteuid() + 1
        for action in ("start", "unprovision"):
            with self.assertRaises(ValueError):
                self.operate(action)
        self.assertFalse(self.calls)

    def test_start_guards(self):
        self.install()
        self.device += 1
        with self.assertRaises(ValueError):
            self.operate("start")
        self.device -= 1
        invocation = self.boot["os"].environ.pop("INVOCATION_ID")
        with self.assertRaises(ValueError):
            self.operate("start")
        self.boot["os"].environ["INVOCATION_ID"] = invocation
        self.notes.write_bytes(b"K" * 84)
        with self.assertRaises(ValueError):
            self.operate("start")
        self.notes.write_bytes(NOTES)
        firmware = self.state / "firmware"
        for data in (self.frames[:-1], self.frames + b"x", b"!" + self.frames[1:],
                     self.frames[:64] + b"!" + self.frames[65:]):
            firmware.unlink()
            firmware.write_bytes(data)
            firmware.chmod(0o400)
            with self.assertRaises(ValueError):
                self.operate("start")
        firmware.unlink()
        with self.assertRaises(ValueError):
            self.operate("start")
        self.assertFalse(self.calls)

    def test_wrong_regulatory_file(self):
        self.install()
        (self.db / "regulatory.db.p7s").write_bytes(b"wrong database")
        with self.assertRaises(ValueError):
            self.operate("start")
        self.assertFalse(self.calls)

    def test_failed_activation_stops_before_station(self):
        self.install()
        for fault in ("decrypt", "mismatch", "bash"):
            self.fault = fault
            with self.assertRaises((self.station["Refused"], subprocess.CalledProcessError)):
                self.operate("start")
            self.assertNotIn(self.client, self.calls)


    def test_relay(self):
        # Feed the workstation stream directly into the device helper.
        # A refused check must precede even requesting profile bytes.
        (self.root / "Image").write_bytes(b"ARM" + NOTES)
        (self.root / "config").write_bytes(
            b"CONFIG_PACKET=y\nCONFIG_SHIBA_BCM4398=y\nCONFIG_SHIBA_WLAN_CLIENT=y\n"
            b"CONFIG_CFG80211_REQUIRE_SIGNED_REGDB=y\nCONFIG_CFG80211_USE_KERNEL_REGDB_KEYS=y\n")
        client = Mock(spec=Path)
        client.__str__ = Mock(return_value=STORE + "-shiba-station-tools/bin/shiba-station")
        client.read_bytes.return_value = b"client"
        helper = client.with_name("shiba-wifi-boot")
        helper.__str__ = Mock(return_value=STORE + "-shiba-station-tools/bin/shiba-wifi-boot")
        helper.read_bytes.return_value = b"helper"
        profile = Mock(return_value=self.profile)
        history = []

        def invoke(argv, data):
            self.no_payload(argv)
            self.assertEqual(argv[0], "mock-ssh")
            self.assertIn("5" * 36, argv[-1])
            self.assertIn(digest(b"client").decode(), argv[-1])
            if argv[-1].endswith("/sys/kernel/notes"):
                self.assertFalse(data)
                return NOTES
            self.assertIn(digest(b"helper").decode(), argv[-1])
            command, action = argv[-1].rsplit(" ", 1)
            self.assertTrue(command.endswith(f"exec {helper}"))
            history.append(action)
            self.assertEqual(data, self.payload if action == "provision" else b"")
            if action == "check":
                profile.assert_not_called()
            self.operate(action, data)
            return b""

        def relay(action):
            args = SimpleNamespace(country="US", firmware=self.root, regdb=self.regdb)
            peer = {"installed": Mock(return_value="5" * 36), "run": None,
                    "installed_ssh": lambda _: ["mock-ssh"]}
            return self.wifi["remote_action"](peer, self.root, {"usb_port": "1-2"},
                                              self.root, client, action, profile, invoke, args=args)

        self.assertEqual(relay("provision"), {"provisioned": True})
        profile.assert_called_once_with()
        profile.reset_mock()
        with self.assertRaises(ValueError):
            relay("provision")
        self.assertEqual(relay("unprovision"), {"provisioned": False})
        profile.assert_not_called()
        self.assertEqual(history, ["check", "provision", "check", "unprovision"])
        self.empty()


if __name__ == "__main__":
    unittest.main()
