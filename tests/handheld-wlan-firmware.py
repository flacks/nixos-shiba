# SPDX-License-Identifier: GPL-2.0-only
"""Host-only tests using synthetic archive, listing and file data."""

import hashlib
import os
from pathlib import Path
import runpy
import stat
import tempfile
import unittest
from unittest.mock import patch


tool = runpy.run_path(str(Path(__file__).resolve().parents[1] / "tools/shiba-wlan-firmware.py"))
prepare = tool["prepare"]
variant = "4398-d0-na"
files = tool["VARIANTS"][variant]


class Preparation(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        # The fixture creates synthetic data, including in Nix test runs.
        self.enterContext(patch.dict(os.environ))
        os.environ.pop("NIX_BUILD_TOP", None)
        self.private = Path(directory.name).resolve()
        self.output = self.private / "new"
        self.factory = self.private / "sample.zip"
        self.factory.write_bytes(b"synthetic factory")
        self.audit = dict(release=tool["RELEASE"], vbmeta=dict(sha256="synthetic"),
                          verified_partitions={"vendor": "verified"},
                          factory_sha256=hashlib.sha256(self.factory.read_bytes()).hexdigest())
        self.listing = [f"/{i}/100644/0/0/{name}/{size}/" for i, (name, size) in
                        enumerate(files.items(), 100)]
        self.data = {name: bytes(size) for name, size in files.items()}
        self.verified = self.audit.copy()
        self.calls = []

        def verify(args, work):
            self.assertEqual(args.factory, self.factory)
            self.assertEqual(args.expected_vbmeta_digest, self.audit["vbmeta"]["sha256"])
            self.assertEqual(work.parent, self.private)
            self.assertEqual(work, Path(os.environ["TMPDIR"]))
            self.calls.append("verify")
            return self.verified

        def debugfs(image, command):
            self.assertEqual(image.name, "vendor.img")
            self.calls.append(command)
            if command == "ls -p /firmware":
                return "\n".join(self.listing).encode()
            return self.data[command.removeprefix("cat /firmware/")]

        self.enterContext(patch.dict(tool["STOCK"], audit=verify))
        self.enterContext(patch.dict(prepare.__globals__, debugfs=debugfs))

    def run_prepare(self):
        prepare(self.factory, self.audit, variant, self.output)

    def reject(self):
        with self.assertRaises((OSError, ValueError)):
            self.run_prepare()
        self.assertFalse(os.path.lexists(self.output))

    def test_selected_files_only(self):
        self.listing.append("/123/100644/0/0/unselected/18/")
        self.run_prepare()
        self.assertEqual(self.calls[:2], ["verify", "ls -p /firmware"])
        self.assertEqual(len(self.calls), 7)
        self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o700)
        self.assertEqual({p.name for p in self.output.iterdir()}, files.keys())
        for path in self.output.iterdir():
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o400)
            self.assertEqual(path.read_bytes(), self.data[path.name])
        with self.assertRaises(ValueError):
            self.run_prepare()
        self.assertEqual(len(self.calls), 7)

    def test_mismatched_archive(self):
        self.factory.write_bytes(b"changed")
        self.reject()
        self.assertFalse(self.calls)

    def test_unreviewed_release_and_variant(self):
        with self.assertRaises(KeyError):
            prepare(self.factory, self.audit, "other", self.output)
        self.audit["release"] = "other"
        self.reject()
        self.assertFalse(self.calls)

    def test_mismatched_fresh_audit(self):
        for key in self.audit:
            with self.subTest(key=key):
                self.verified = {**self.audit, key: "changed"}
                self.reject()
        self.assertEqual(self.calls, ["verify"] * len(self.audit))

    def test_missing_duplicate_link_and_size_change(self):
        original = self.listing.pop()
        self.reject()
        for value in (original.replace("100644", "120777"), original.replace("/2486/", "/1/")):
            self.listing.append(value)
            self.reject()
            self.listing.pop()
        self.listing.extend([original, original])
        self.reject()

    def test_bad_read(self):
        self.data["bcmdhd.cal_NA"] = b""
        self.reject()

    def test_failed_write_cleanup(self):
        with patch.object(os, "fsync", side_effect=[None, OSError("failure")]):
            self.reject()
        self.assertEqual(set(self.private.iterdir()), {self.factory})

    def test_repository_and_store_guards(self):
        for marker in (".git", ".hg", ".svn", ".jj"):
            (self.private / marker).touch()
            self.reject()
            (self.private / marker).unlink()
        with patch.dict(os.environ, NIX_STORE_DIR=str(self.private)):
            self.reject()
        with patch.dict(os.environ, NIX_BUILD_TOP=str(self.private)):
            self.reject()
        (self.private / "objects").mkdir()
        (self.private / "HEAD").touch()
        self.reject()
        self.assertFalse(self.calls)

    def test_unsafe_directories(self):
        self.private.chmod(0o755)
        self.reject()
        self.private.chmod(0o700)
        self.output.symlink_to(self.private / "missing")
        with self.assertRaises(ValueError):
            self.run_prepare()
        self.output.unlink()
        alias = self.private / "link"
        alias.symlink_to(self.private)
        self.output = alias / "new"
        self.reject()
        self.assertFalse(self.calls)


if __name__ == "__main__":
    unittest.main()
