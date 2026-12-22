#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the UART checker and interactive unlock helper with synthetic public records."""

import base64
import hashlib
import os
from pathlib import Path
import pty
import subprocess
import sys
import tempfile
import unittest


TOOL = Path(__file__).resolve().parents[1] / "tools/shiba-handheld-uart.py"
HOST = b"172.16.88.2 "


def public(byte):
    blob = b"\0\0\0\x0bssh-ed25519\0\0\0\x20" + bytes([byte]) * 32
    return b"ssh-ed25519 " + base64.b64encode(blob), base64.b64encode(hashlib.sha256(blob).digest())[:-1]


EARLY, DIGEST = public(1)
FINAL, _ = public(2)
OTHER, _ = public(3)
RECORD = b"Public key portion is:\n" + EARLY + b" fixture\nFingerprint: SHA256:" + DIGEST + b"\n"
LOCKED = (b"Linux version test\nKernel command line: shiba_trial=handheld-2\n"
          b"INFO: * Mobile NixOS stage-1 *\n" + RECORD)
BANNER = b"\x1b[1;32m<<< NixOS Stage 2 >>>\x1b[0m\n"
LOG = LOCKED + BANNER + b"SHIBA_STAGE2_SSH_HOST_KEY " + FINAL + b" fixture\n"


class Capture(unittest.TestCase):
    def check(self, log=LOG, *, locked=False, candidate=EARLY, installed=FINAL, record=RECORD,
              success=False, private=True, trial="handheld-2"):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            for name, data in (("capture", log.replace(b"\n", b"\r\n")),
                               ("installed", HOST + installed + b"\n"),
                               ("early", HOST + candidate + b"\n" if locked else record)):
                (path / name).write_bytes(data)
                (path / name).chmod(0o600 if private else 0o644)
            result = subprocess.run([sys.executable, "-B", TOOL, "capture", "--trial", trial,
                                     "--installed-known-hosts", "installed",
                                     "--locked-known-hosts" if locked else "--boot-record", "early"],
                                    capture_output=True, cwd=path, timeout=5)
        output = result.stdout + result.stderr
        for value in (EARLY, FINAL, OTHER, DIGEST, b"fixture", b"Traceback"):
            self.assertNotIn(value, output)
        self.assertEqual(result.returncode, 0 if success else 1, output)

    def test_serial_before_and_after_unlock(self):
        self.check(LOCKED, locked=True, success=True)
        self.check(success=True)

    def test_readiness_marker(self):
        regular = LOCKED.replace(b"handheld-2", b"usb-reconnect-2")
        ready = regular.replace(b"usb-reconnect-2", b"usb-reconnect-2 shiba.ufs_ready=1")
        self.check(ready, locked=True, trial="ufs-ready-1", success=True)
        self.check(regular, locked=True, trial="usb-reconnect-2", success=True)
        self.check(regular, locked=True, trial="ufs-ready-1")
        self.check(ready, locked=True, trial="usb-reconnect-2")
        self.check(ready + b"shiba.ufs_ready=0\n", locked=True, trial="ufs-ready-1")
        self.check(regular + b"shiba.ufs_ready=1\n", locked=True, trial="ufs-ready-1")
        geometry = ready.replace(b"ufs_ready", b"ufs_geometry")
        self.check(geometry, locked=True, trial="ufs-geometry-1", success=True)
        self.check(geometry, locked=True, trial="ufs-ready-1")
        self.check(ready, locked=True, trial="ufs-geometry-1")
        self.check(geometry, locked=True, trial="usb-reconnect-2")
        self.check(geometry + b"shiba.ufs_ready=1\n", locked=True, trial="ufs-geometry-1")
        self.check(regular + b"shiba.ufs_geometry=1\n", locked=True, trial="ufs-geometry-1")

    def test_storage_probe_marker(self):
        regular = LOCKED.replace(b"handheld-2", b"usb-reconnect-2")
        probe = regular.replace(b"usb-reconnect-2",
                                b"usb-reconnect-2 kvm-arm.mode=protected shiba.storage_probe=1")
        self.check(probe, locked=True, trial="storage-probe-1", success=True)
        self.check(probe, locked=True, trial="usb-reconnect-2")
        for bad in (regular, probe.replace(b"protected", b"nvhe"), probe + b"shiba.ufs_geometry=1\n",
                    probe + b"shiba.storage_probe=0\n", regular + b"shiba.storage_probe=1\n"):
            self.check(bad, locked=True, trial="storage-probe-1")

    def test_storage_first_marker(self):
        regular = LOCKED.replace(b"handheld-2", b"usb-reconnect-2")
        first = regular.replace(b"usb-reconnect-2",
                                b"usb-reconnect-2 kvm-arm.mode=protected shiba.storage_first=1")
        self.check(first, locked=True, trial="storage-first-1", success=True)
        self.check(first, locked=True, trial="storage-probe-1")
        self.check(first, locked=True, trial="usb-reconnect-2")
        for bad in (regular, first.replace(b"protected", b"nvhe"), first + b"shiba.storage_probe=1\n",
                    first.replace(b"storage_first", b"storage_probe"), first + b"shiba.storage_first=0\n"):
            self.check(bad, locked=True, trial="storage-first-1")

    def test_storage_counter_marker(self):
        regular = LOCKED.replace(b"handheld-2", b"usb-reconnect-2")
        counter = regular.replace(b"usb-reconnect-2",
                                  b"usb-reconnect-2 kvm-arm.mode=protected shiba.storage_counter=1")
        self.check(counter, locked=True, trial="storage-counter-1", success=True)
        for trial in ("storage-first-1", "storage-probe-1", "usb-reconnect-2"):
            self.check(counter, locked=True, trial=trial)
        for bad in (regular, counter.replace(b"protected", b"nvhe"), counter + b"shiba.storage_first=1\n",
                    counter.replace(b"storage_counter", b"storage_first"), counter + b"shiba.storage_counter=0\n"):
            self.check(bad, locked=True, trial="storage-counter-1")

    def test_storage_third_marker(self):
        regular = LOCKED.replace(b"handheld-2", b"usb-reconnect-2")
        counter = regular.replace(b"usb-reconnect-2",
                                  b"usb-reconnect-2 kvm-arm.mode=protected shiba.storage_third=1")
        self.check(counter, locked=True, trial="storage-third-1", success=True)
        for trial in ("storage-counter-1", "storage-first-1", "storage-probe-1", "usb-reconnect-2"):
            self.check(counter, locked=True, trial=trial)
        for bad in (regular, counter.replace(b"protected", b"nvhe"), counter + b"shiba.storage_first=1\n",
                    counter.replace(b"storage_third", b"storage_first"), counter + b"shiba.storage_third=0\n"):
            self.check(bad, locked=True, trial="storage-third-1")

    def test_storage_last_marker(self):
        regular = LOCKED.replace(b"handheld-2", b"usb-reconnect-2")
        counter = regular.replace(b"usb-reconnect-2",
                                  b"usb-reconnect-2 kvm-arm.mode=protected shiba.storage_last=1")
        self.check(counter, locked=True, trial="storage-last-1", success=True)
        for trial in ("storage-third-1", "storage-counter-1", "storage-first-1", "storage-probe-1", "usb-reconnect-2"):
            self.check(counter, locked=True, trial=trial)
        for bad in (regular, counter.replace(b"protected", b"nvhe"), counter + b"shiba.storage_first=1\n",
                    counter.replace(b"storage_last", b"storage_first"), counter + b"shiba.storage_last=0\n"):
            self.check(bad, locked=True, trial="storage-last-1")

    def test_storage_pair_marker(self):
        regular = LOCKED.replace(b"handheld-2", b"usb-reconnect-2")
        counter = regular.replace(b"usb-reconnect-2",
                                  b"usb-reconnect-2 kvm-arm.mode=protected shiba.storage_pair=1")
        self.check(counter, locked=True, trial="storage-pair-1", success=True)
        for trial in ("storage-last-1", "storage-third-1", "storage-counter-1", "storage-first-1", "storage-probe-1", "usb-reconnect-2"):
            self.check(counter, locked=True, trial=trial)
        for bad in (regular, counter.replace(b"protected", b"nvhe"), counter + b"shiba.storage_first=1\n",
                    counter.replace(b"storage_pair", b"storage_first"), counter + b"shiba.storage_pair=0\n"):
            self.check(bad, locked=True, trial="storage-pair-1")

    def test_storage_walk_marker(self):
        regular = LOCKED.replace(b"handheld-2", b"usb-reconnect-2")
        counter = regular.replace(b"usb-reconnect-2",
                                  b"usb-reconnect-2 kvm-arm.mode=protected shiba.storage_walk=1")
        self.check(counter, locked=True, trial="storage-walk-1", success=True)
        for trial in ("storage-pair-1", "storage-last-1", "storage-third-1", "storage-counter-1", "storage-first-1", "storage-probe-1", "usb-reconnect-2"):
            self.check(counter, locked=True, trial=trial)
        for bad in (regular, counter.replace(b"protected", b"nvhe"), counter + b"shiba.storage_first=1\n",
                    counter.replace(b"storage_walk", b"storage_first"), counter + b"shiba.storage_walk=0\n"):
            self.check(bad, locked=True, trial="storage-walk-1")

    def test_storage_open_marker(self):
        regular = LOCKED.replace(b"handheld-2", b"usb-reconnect-2")
        counter = regular.replace(b"usb-reconnect-2",
                                  b"usb-reconnect-2 kvm-arm.mode=protected shiba.storage_open=1")
        self.check(counter, locked=True, trial="storage-open-1", success=True)
        for trial in ("storage-walk-1", "storage-pair-1", "storage-last-1", "storage-third-1", "storage-counter-1", "storage-first-1", "storage-probe-1", "usb-reconnect-2"):
            self.check(counter, locked=True, trial=trial)
        for bad in (regular, counter.replace(b"protected", b"nvhe"), counter + b"shiba.storage_first=1\n",
                    counter.replace(b"storage_open", b"storage_first"), counter + b"shiba.storage_open=0\n"):
            self.check(bad, locked=True, trial="storage-open-1")

    def test_storage_missing_marker(self):
        regular = LOCKED.replace(b"handheld-2", b"usb-reconnect-2")
        counter = regular.replace(b"usb-reconnect-2",
                                  b"usb-reconnect-2 kvm-arm.mode=protected shiba.storage_missing=1")
        self.check(counter, locked=True, trial="storage-missing-1", success=True)
        for trial in ("storage-open-1", "storage-walk-1", "storage-pair-1", "storage-last-1", "storage-third-1", "storage-counter-1", "storage-first-1", "storage-probe-1", "usb-reconnect-2"):
            self.check(counter, locked=True, trial=trial)
        for bad in (regular, counter.replace(b"protected", b"nvhe"), counter + b"shiba.storage_first=1\n",
                    counter.replace(b"storage_missing", b"storage_first"), counter + b"shiba.storage_missing=0\n"):
            self.check(bad, locked=True, trial="storage-missing-1")

    def test_storage_fallback_marker(self):
        regular = LOCKED.replace(b"handheld-2", b"usb-reconnect-2")
        counter = regular.replace(b"usb-reconnect-2",
                                  b"usb-reconnect-2 kvm-arm.mode=protected shiba.storage_fallback=1")
        self.check(counter, locked=True, trial="storage-fallback-1", success=True)
        for trial in ("storage-missing-1", "storage-open-1", "storage-walk-1", "storage-pair-1", "storage-last-1", "storage-third-1", "storage-counter-1", "storage-first-1", "storage-probe-1", "usb-reconnect-2"):
            self.check(counter, locked=True, trial=trial)
        for bad in (regular, counter.replace(b"protected", b"nvhe"), counter + b"shiba.storage_first=1\n",
                    counter.replace(b"storage_fallback", b"storage_first"), counter + b"shiba.storage_fallback=0\n"):
            self.check(bad, locked=True, trial="storage-fallback-1")

    def test_storage_ready_marker(self):
        regular = LOCKED.replace(b"handheld-2", b"usb-reconnect-2")
        counter = regular.replace(b"usb-reconnect-2",
                                  b"usb-reconnect-2 kvm-arm.mode=protected shiba.storage_ready=1")
        self.check(counter, locked=True, trial="storage-ready-1", success=True)
        for trial in ("storage-fallback-1", "storage-missing-1", "storage-open-1", "storage-walk-1", "storage-pair-1", "storage-last-1", "storage-third-1", "storage-counter-1", "storage-first-1", "storage-probe-1", "usb-reconnect-2"):
            self.check(counter, locked=True, trial=trial)
        for bad in (regular, counter.replace(b"protected", b"nvhe"), counter + b"shiba.storage_first=1\n",
                    counter.replace(b"storage_ready", b"storage_first"), counter + b"shiba.storage_ready=0\n"):
            self.check(bad, locked=True, trial="storage-ready-1")

    def test_storage_generate_marker(self):
        regular = LOCKED.replace(b"handheld-2", b"usb-reconnect-2")
        counter = regular.replace(b"usb-reconnect-2",
                                  b"usb-reconnect-2 kvm-arm.mode=protected shiba.storage_generate=1")
        self.check(counter, locked=True, trial="storage-generate-1", success=True)
        for trial in ("storage-fallback-1", "storage-missing-1", "storage-open-1", "storage-walk-1", "storage-pair-1", "storage-last-1", "storage-third-1", "storage-counter-1", "storage-first-1", "storage-probe-1", "usb-reconnect-2"):
            self.check(counter, locked=True, trial=trial)
        for bad in (regular, counter.replace(b"protected", b"nvhe"), counter + b"shiba.storage_first=1\n",
                    counter.replace(b"storage_generate", b"storage_first"), counter + b"shiba.storage_generate=0\n"):
            self.check(bad, locked=True, trial="storage-generate-1")

    def test_storage_follow_marker(self):
        regular = LOCKED.replace(b"handheld-2", b"usb-reconnect-2")
        counter = regular.replace(b"usb-reconnect-2",
                                  b"usb-reconnect-2 kvm-arm.mode=protected shiba.storage_follow=1")
        self.check(counter, locked=True, trial="storage-follow-1", success=True)
        for trial in ("storage-generate-1", "storage-ready-1", "storage-fallback-1", "storage-missing-1", "storage-open-1", "storage-walk-1", "storage-pair-1", "storage-last-1", "storage-third-1", "storage-counter-1", "storage-first-1", "storage-probe-1", "usb-reconnect-2"):
            self.check(counter, locked=True, trial=trial)
        for bad in (regular, counter.replace(b"protected", b"nvhe"), counter + b"shiba.storage_first=1\n",
                    counter.replace(b"storage_follow", b"storage_first"), counter + b"shiba.storage_follow=0\n"):
            self.check(bad, locked=True, trial="storage-follow-1")

    def test_storage_follow_two_marker(self):
        regular = LOCKED.replace(b"handheld-2", b"usb-reconnect-2")
        counter = regular.replace(b"usb-reconnect-2",
                                  b"usb-reconnect-2 kvm-arm.mode=protected shiba.storage_follow=2")
        self.check(counter, locked=True, trial="storage-follow-2", success=True)
        for trial in ("storage-follow-1", "storage-generate-1", "storage-ready-1", "storage-fallback-1", "storage-missing-1", "storage-open-1", "storage-walk-1", "storage-pair-1", "storage-last-1", "storage-third-1", "storage-counter-1", "storage-first-1", "storage-probe-1", "usb-reconnect-2"):
            self.check(counter, locked=True, trial=trial)
        for bad in (regular, counter.replace(b"protected", b"nvhe"), counter + b"shiba.storage_first=1\n",
                    counter.replace(b"storage_follow", b"storage_first"), counter + b"shiba.storage_follow=0\n"):
            self.check(bad, locked=True, trial="storage-follow-2")

    def test_storage_follow_sequence_marker(self):
        regular = LOCKED.replace(b"handheld-2", b"usb-reconnect-2")
        counter = regular.replace(b"usb-reconnect-2",
                                  b"usb-reconnect-2 kvm-arm.mode=protected shiba.storage_follow=3")
        self.check(counter, locked=True, trial="storage-follow-3", success=True)
        for trial in ("storage-follow-2", "storage-follow-1", "storage-generate-1", "storage-ready-1", "storage-fallback-1", "storage-missing-1", "storage-open-1", "storage-walk-1", "storage-pair-1", "storage-last-1", "storage-third-1", "storage-counter-1", "storage-first-1", "storage-probe-1", "usb-reconnect-2"):
            self.check(counter, locked=True, trial=trial)
        for bad in (regular, counter.replace(b"protected", b"nvhe"), counter + b"shiba.storage_first=1\n",
                    counter.replace(b"storage_follow", b"storage_first"), counter + b"shiba.storage_follow=0\n"):
            self.check(bad, locked=True, trial="storage-follow-3")

    def test_storage_follow_crypt_marker(self):
        regular = LOCKED.replace(b"handheld-2", b"usb-reconnect-2")
        counter = regular.replace(b"usb-reconnect-2",
                                  b"usb-reconnect-2 kvm-arm.mode=protected shiba.storage_follow=4")
        self.check(counter, locked=True, trial="storage-follow-4", success=True)
        for trial in ("storage-follow-3", "storage-follow-2", "storage-follow-1", "storage-generate-1", "storage-ready-1", "storage-fallback-1", "storage-missing-1", "storage-open-1", "storage-walk-1", "storage-pair-1", "storage-last-1", "storage-third-1", "storage-counter-1", "storage-first-1", "storage-probe-1", "usb-reconnect-2"):
            self.check(counter, locked=True, trial=trial)
        for bad in (regular, counter.replace(b"protected", b"nvhe"), counter + b"shiba.storage_first=1\n",
                    counter.replace(b"storage_follow", b"storage_first"), counter + b"shiba.storage_follow=0\n"):
            self.check(bad, locked=True, trial="storage-follow-4")

    def test_storage_follow_luks_marker(self):
        regular = LOCKED.replace(b"handheld-2", b"usb-reconnect-2")
        counter = regular.replace(b"usb-reconnect-2",
                                  b"usb-reconnect-2 kvm-arm.mode=protected shiba.storage_follow=5")
        self.check(counter, locked=True, trial="storage-follow-5", success=True)
        for trial in ("storage-follow-4", "storage-follow-3", "storage-follow-2", "storage-follow-1", "storage-generate-1", "storage-ready-1", "storage-fallback-1", "storage-missing-1", "storage-open-1", "storage-walk-1", "storage-pair-1", "storage-last-1", "storage-third-1", "storage-counter-1", "storage-first-1", "storage-probe-1", "usb-reconnect-2"):
            self.check(counter, locked=True, trial=trial)
        for bad in (regular, counter.replace(b"protected", b"nvhe"), counter + b"shiba.storage_first=1\n",
                    counter.replace(b"storage_follow", b"storage_first"), counter + b"shiba.storage_follow=0\n"):
            self.check(bad, locked=True, trial="storage-follow-5")

    def test_storage_follow_stage_marker(self):
        regular = LOCKED.replace(b"handheld-2", b"usb-reconnect-2")
        counter = regular.replace(b"usb-reconnect-2",
                                  b"usb-reconnect-2 kvm-arm.mode=protected shiba.storage_follow=6")
        self.check(counter, locked=True, trial="storage-follow-6", success=True)
        for trial in ("storage-follow-5", "storage-follow-4", "storage-follow-3", "storage-follow-2", "storage-follow-1", "storage-generate-1", "storage-ready-1", "storage-fallback-1", "storage-missing-1", "storage-open-1", "storage-walk-1", "storage-pair-1", "storage-last-1", "storage-third-1", "storage-counter-1", "storage-first-1", "storage-probe-1", "usb-reconnect-2"):
            self.check(counter, locked=True, trial=trial)
        for bad in (regular, counter.replace(b"protected", b"nvhe"), counter + b"shiba.storage_first=1\n",
                    counter.replace(b"storage_follow", b"storage_first"), counter + b"shiba.storage_follow=0\n"):
            self.check(bad, locked=True, trial="storage-follow-6")

    def test_storage_follow_development_marker(self):
        regular = LOCKED.replace(b"handheld-2", b"usb-reconnect-2")
        counter = regular.replace(b"usb-reconnect-2",
                                  b"usb-reconnect-2 kvm-arm.mode=protected shiba.storage_follow=7")
        self.check(counter, locked=True, trial="storage-follow-7", success=True)
        for trial in ("storage-follow-6", "storage-follow-5", "storage-follow-4", "storage-follow-3", "storage-follow-2", "storage-follow-1", "storage-generate-1", "storage-ready-1", "storage-fallback-1", "storage-missing-1", "storage-open-1", "storage-walk-1", "storage-pair-1", "storage-last-1", "storage-third-1", "storage-counter-1", "storage-first-1", "storage-probe-1", "usb-reconnect-2"):
            self.check(counter, locked=True, trial=trial)
        for bad in (regular, counter.replace(b"protected", b"nvhe"), counter + b"shiba.storage_first=1\n",
                    counter.replace(b"storage_follow", b"storage_first"), counter + b"shiba.storage_follow=0\n"):
            self.check(bad, locked=True, trial="storage-follow-7")

    def test_dropbear_client_authentication_fingerprints_are_not_host_keys(self):
        auth = b"Pubkey auth succeeded for 'root' with ssh-ed25519 key SHA256:" + DIGEST + b" \n"
        self.check(LOCKED + auth, locked=True, success=True)
        self.check(LOG.replace(BANNER, auth * 5 + BANNER), success=True)
        self.check(LOG.replace(BANNER, auth + OTHER + b"\n" + BANNER))

    def test_reject_stale_or_ambiguous_boot(self):
        for log in (LOG + LOG, LOCKED, LOG[:-1], LOG.replace(BANNER, b"") + BANNER,
                    LOG.replace(b"handheld-2", b"handheld-1"), LOG + b"shiba_trial=other\n",
                    LOG + OTHER + b"\n", LOG.replace(DIGEST, DIGEST[::-1])):
            self.check(log)
        self.check(locked=True)
        self.check(private=False)

    def test_reject_mismatched_records_and_reused_identity(self):
        self.check(LOCKED, locked=True, candidate=OTHER)
        self.check(LOCKED, locked=True, installed=EARLY)
        self.check(installed=OTHER)
        self.check(record=RECORD.replace(EARLY, OTHER))
        self.check(record=RECORD + RECORD)
        self.check(installed=FINAL + b"\n" + HOST + OTHER)
        self.check(LOG.replace(FINAL, EARLY), installed=EARLY)
        malformed = b"ssh-ed25519 " + b"A" * 68
        self.check(LOG.replace(FINAL, malformed), installed=malformed)


class Unlock(unittest.TestCase):
    def test_prepare_and_use_pin(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tool = TOOL.with_name("shiba-unlock.py")
            env = dict(os.environ, XDG_RUNTIME_DIR=tmp, SHIBA_KNOWN_HOSTS=str(root / "installed"),
                       PATH=tmp + os.pathsep + os.environ["PATH"])
            for name, data in (("installed", HOST + FINAL + b"\n"), ("log", LOCKED),
                               ("scan", HOST + EARLY + b"\n")):
                (root / name).write_bytes(data)
                (root / name).chmod(0o600)
            for name, script in (("ssh-keyscan", "cat scan"),
                                 ("ssh", "printf '%s\\n' \"$@\" > invoked")):
                path = root / name
                path.write_text("#!/bin/sh\n" + script + "\n")
                path.chmod(0o700)

            def run(*args, tty=False):
                master, slave = pty.openpty()
                try:
                    return subprocess.run([sys.executable, "-B", tool, *args], env=env, cwd=root,
                                          stdin=slave if tty else subprocess.DEVNULL,
                                          stdout=slave if tty else subprocess.PIPE,
                                          stderr=subprocess.PIPE, timeout=5).returncode
                finally:
                    os.close(slave)
                    os.close(master)

            pin = root / "shiba-stage1.known_hosts"
            prepare = ("--prepare", "log", "--trial", "handheld-2")
            self.assertNotEqual(run(tty=True), 0)
            self.assertNotEqual(run("--prepare", "log"), 0)
            self.assertEqual(run(*prepare), 0)
            self.assertEqual(pin.read_bytes(), HOST + EARLY + b"\n")
            self.assertEqual(pin.stat().st_mode & 0o777, 0o600)
            self.assertNotEqual(run(), 0)
            self.assertFalse((root / "invoked").exists())
            self.assertEqual(run(tty=True), 0)
            args = (root / "invoked").read_text().splitlines()
            self.assertIn("-t", args)
            self.assertIn("StrictHostKeyChecking=yes", args)
            self.assertIn(f"UserKnownHostsFile={pin}", args)
            self.assertEqual(args[-3:], ["root@172.16.88.2", "/bin/mobile-luks-unlock", "mobile-root"])
            self.assertNotEqual(run("--enroll-keymint"), 0)
            self.assertEqual(run("--enroll-keymint", tty=True), 0)
            args = (root / "invoked").read_text().splitlines()
            self.assertIn("StrictHostKeyChecking=yes", args)
            self.assertIn(f"UserKnownHostsFile={pin}", args)
            self.assertEqual(args[-4:], ["root@172.16.88.2", "/bin/sh",
                                        "/etc/boot/shiba-keymint-root.sh", "enroll"])
            (root / "scan").write_bytes(HOST + OTHER + b"\n")
            self.assertNotEqual(run(*prepare), 0)
            self.assertFalse(pin.exists())
            (root / "scan").write_bytes(HOST + EARLY + b"\n")
            self.assertEqual(run(*prepare), 0)
            self.assertEqual(run("--forget"), 0)
            self.assertFalse(pin.exists())


if __name__ == "__main__":
    unittest.main()
