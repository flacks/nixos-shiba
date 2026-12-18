#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the offline checker with synthetic public records only."""

import base64
import hashlib
from pathlib import Path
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
              success=False, private=True):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            for name, data in (("capture", log.replace(b"\n", b"\r\n")),
                               ("installed", HOST + installed + b"\n"),
                               ("early", HOST + candidate + b"\n" if locked else record)):
                (path / name).write_bytes(data)
                (path / name).chmod(0o600 if private else 0o644)
            result = subprocess.run([sys.executable, "-B", TOOL, "capture", "--trial", "handheld-2",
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


if __name__ == "__main__":
    unittest.main()
