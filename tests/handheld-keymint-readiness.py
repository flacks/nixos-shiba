#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise boot evidence and LUKS summary logic with synthetic inputs only."""
from pathlib import Path
import copy
import json
import runpy
import subprocess
import unittest

repo = Path(__file__).resolve().parents[1]
check = runpy.run_path(str(repo / "tools/shiba-keymint-readiness.py"))
fixture = runpy.run_path(str(repo / "tests/handheld-uart.py"))
installed = check["uart"]["public"](fixture["FINAL"])
frame = b"[  12.100001] [I] [FB] "


def query(name, value):
    return frame + b"Accept cmd:getvar:" + name + b"\n" + frame + b"OKAY" + value + b"\n"


preflight = (query(b"product", b"shiba") + query(b"is-userspace", b"no") +
             query(b"unlocked", b"yes") + query(b"current-slot", b"a"))
boot = (frame + b"Accept cmd:download:01000000\n" + frame + b"Accept cmd:boot\n" +
        frame + b"OKAY\n")
done = b"Shiba KeyMint RAM volume ready\nShiba KeyMint RAM volume removed\n"
linux = fixture["LOG"].replace(
    b"handheld-2", b"usb-reconnect-2 kvm-arm.mode=protected shiba.storage_follow=6"
).replace(fixture["BANNER"], done + fixture["BANNER"])
capture = preflight * 2 + boot + linux
reply = b"layout=single-bound-argon2id\nverifiedbootstate=absent\n" + fixture["RECORD"]


class Readiness(unittest.TestCase):
    def test_observations_never_authorize(self):
        for lock in (b"yes", b"no"):
            log = capture.replace(b"OKAYyes", b"OKAY" + lock)
            for field in (b"absent", b"present"):
                lines = check["report"](log, installed, reply.replace(b"absent", field))
                self.assertIn("Enrollment blocked", lines[-1])
                self.assertIn("unlocked" if lock == b"yes" else "reports locked", lines[1])
                self.assertNotIn("fixture", "\n".join(lines))
        lines = check["report"](capture, installed, reply.replace(b"single-bound-argon2id", b"review-required"))
        self.assertIn("requires review", lines[3])

    def test_bad_log(self):
        for bad in (
            preflight + boot + linux, preflight + capture, capture + boot,
            capture.replace(b"OKAYyes", b"OKAYno", 1),
            capture.replace(b"OKAYyes", b"OKAYunknown"),
            capture.replace(b"OKAYshiba", b"OKAYother"),
            capture.replace(b"OKAYno", b"OKAYyes"),
            capture.replace(b"OKAYa\n", b"OKAYb\n", 1),
            capture.replace(b"OKAYa\n", b"OKAYc\n"),
            capture.replace(b"OKAYyes", b"INFOwait\n" + frame + b"OKAYyes"),
            capture.replace(b"cmd:boot", b"cmd:other"),
            capture.replace(boot, boot.replace(b"OKAY", b"FAIL")),
            capture.replace(done, b""), capture.replace(done, done * 2),
            capture.replace(b"storage_follow=6", b"storage_follow=5"),
        ):
            with self.assertRaises(ValueError):
                check["report"](bad, installed, reply)

    def test_stale_or_unexpected_response(self):
        for bad in (reply + b"extra", reply.replace(fixture["EARLY"], fixture["OTHER"]),
                    reply.replace(b"absent", b"unknown"), reply.replace(b"layout=", b"extra=")):
            with self.assertRaises(ValueError):
                check["report"](capture, installed, bad)
        with self.assertRaises(ValueError):
            check["report"](capture, check["uart"]["public"](fixture["OTHER"]), reply)


script = (repo / "tools/shiba-keymint-inventory.sh").read_text()
summary = script[:script.index("\ncheck_root()")] + "\nsummarize_luks jq\n"
layout = {
    "keyslots": {"0": {"type": "luks2", "kdf": {"type": "argon2id", "salt": "private fixture"}}},
    "tokens": {}, "segments": {"0": {"type": "crypt"}},
    "digests": {"0": {"keyslots": ["0"], "segments": ["0"], "digest": "private fixture"}},
    "config": {},
}


class Inventory(unittest.TestCase):
    def summarize(self, data, expected):
        result = subprocess.run(["bash", "-c", summary], input=data, capture_output=True,
                                timeout=5, text=True)
        if expected:
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout, expected + "\n")
        else:
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(result.stdout)
        self.assertFalse(result.stderr)

    def test_summary(self):
        self.summarize(json.dumps(layout), "single-bound-argon2id")
        for path, value in (
            (("tokens", "1"), {"type": "private fixture"}),
            (("keyslots", "1"), {}), (("keyslots", "0", "priority"), 0),
            (("keyslots", "0", "kdf", "type"), "pbkdf2"),
            (("digests", "0", "keyslots"), []), (("digests", "0", "segments"), []),
            (("segments", "0", "flags"), ["in-reencryption"]),
            (("segments", "1"), {}), (("config", "flags"), ["allow-discards"]),
            (("config", "requirements"), {"mandatory": ["online-reencrypt-v2"]}),
        ):
            altered = copy.deepcopy(layout)
            obj = altered
            for name in path[:-1]:
                obj = obj[name]
            obj[path[-1]] = value
            self.summarize(json.dumps(altered), "review-required")

    def test_no_partial_answers(self):
        for bad in ("", "{private fixture", json.dumps(layout) * 2):
            self.summarize(bad, None)


if __name__ == "__main__":
    unittest.main()
