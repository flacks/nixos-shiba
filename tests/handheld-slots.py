#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the slot comparison without a device or proprietary images."""

from pathlib import Path
import runpy
import struct
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
check = runpy.run_path(str(ROOT / "tools/shiba-slot-check.py"))
proof = runpy.run_path(str(ROOT / "tools/shiba-slot-proof.py"))
idle = check["IDLE"]


class Slots(unittest.TestCase):
    def test_devinfo_proof(self):
        raw = bytearray(8192)
        struct.pack_into("<IHH", raw, 0, 0x49564544, 3, 19)
        raw[48:56] = bytes([2, 10, 0, 0, 1, 12, 0, 0])
        marked = raw.copy()
        marked[53] = 14
        normal = raw.copy()
        normal[53] = 4
        with self.assertRaises(ValueError):
            proof["verify"](normal, normal)
        self.assertEqual(proof["verify"](raw, raw, marked), check["record"](raw)[1])
        for pos in (0, 48, 49, 52, 53, 54, 4095, 4096, 8191):
            damaged = marked.copy()
            damaged[pos] ^= 1
            with self.assertRaises(ValueError):
                proof["verify"](raw, raw, damaged)
        for before, again in ((raw, marked), (raw[:-1], raw[:-1]), (marked, marked)):
            with self.assertRaises(ValueError):
                proof["verify"](before, again)

    def test_return_from_android(self):
        raw = bytearray(8192)
        struct.pack_into("<IHH", raw, 0, 0x49564544, 3, 19)
        raw[48:56] = bytes([3, 10, 0, 0, 3, 12, 0, 0])
        after = raw.copy()
        after[53] = 14
        self.assertEqual(proof["verify"](raw, raw, after), check["record"](raw)[1])
        after[48] = 2
        with self.assertRaises(ValueError):
            proof["verify"](raw, raw, after)
        for index, valid in ((48, {2, 3}), (49, {10}), (52, {1, 2, 3}), (53, {12})):
            for value in range(256):
                if value in valid:
                    continue
                changed = raw.copy()
                changed[index] = value
                with self.assertRaises(ValueError):
                    proof["verify"](changed, changed)

    def test_devinfo(self):
        def decode(raw):
            return subprocess.run(["bash", ROOT / "tools/shiba-slot-status.sh", "--decode"],
                                  input=raw, capture_output=True, timeout=5)

        raw = bytearray(128)
        struct.pack_into("<IHH", raw, 0, 0x49564544, 3, 19)
        raw[48:56] = bytes([2, 10, 0, 0, 2, 4, 0, 0])
        result = decode(raw)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.decode().splitlines(), [
            "devinfo=3.19",
            "slot=a active=0 successful=1 unbootable=0 retries=2 fastboot_ok=1",
            "slot=b active=1 successful=0 unbootable=0 retries=2 fastboot_ok=0",
        ])
        raw[53] = 3
        self.assertIn(b"slot=b active=0 successful=1 unbootable=1", decode(raw).stdout)
        for offset, value in ((0, 0), (4, 4), (6, 2), (48, 4), (53, 16)):
            bad = raw.copy()
            bad[offset] = value
            self.assertNotEqual(decode(bad).returncode, 0)
        self.assertNotEqual(decode(raw[:-1]).returncode, 0)

    def test_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            backup = Path(tmp) / "boot_b.img"
            backup.write_bytes(b"test")
            expected = check["record"](b"test")
            self.assertEqual(check["recovery_copy"](backup, expected), b"test")
            for stale in (b"tent", b"tes"):
                backup.write_bytes(stale)
                with self.assertRaises(ValueError):
                    check["recovery_copy"](backup, expected)

    def test_written_extent(self):
        stock = bytes(64 * 1024**2 - 1) + b"\x01"
        trial = bytearray(8192)
        struct.pack_into("<8sII", trial, 0, b"ANDROID!", 4096, 0)
        struct.pack_into("<I", trial, 40, 4)
        digest = check["record"](trial)[1]
        written = check["installed_boot"](stock, bytes(trial), digest)
        self.assertEqual(written, check["record"](bytes(trial) + stock[len(trial):]))
        self.assertNotEqual(written, check["record"](bytes(trial).ljust(len(stock), b"\0")))
        with self.assertRaises(ValueError):
            check["installed_boot"](stock, bytes(trial), "0" * 64)
        trial[12] = 1
        with self.assertRaises(ValueError):
            check["installed_boot"](stock, bytes(trial), check["record"](trial)[1])

    def test_capture(self):
        expected = {"boot_a": check["record"](b"A"), "boot_b": check["record"](b"B")}
        a, b = [f"{name} {size} {sha}" for name, (size, sha) in expected.items()]
        check["compare"]([idle, a, b, idle], expected)
        for capture in ([idle, a, b], [idle, a, a, idle], [idle, a, b, "merging"],
                        ["pending", a, b, idle], [idle, a, b.replace(" 1 ", " 2 "), idle],
                        [idle, b.replace("boot_b", "boot_a"), b, idle]):
            with self.assertRaises(ValueError):
                check["compare"](capture, expected)

    def test_ranges(self):
        # The reader uses 512-byte sectors for capacity and 4096-byte reads.
        rows = (ROOT / "tools/shiba-slot-read.sh").read_text().split("<<'END'\n")[1:]
        names = set()
        for block in rows:
            for line in block.split("\nEND")[0].splitlines():
                name, _, sectors, pages = line.split()
                self.assertNotIn(name, names)
                self.assertTrue(0 < int(pages) * 8 <= int(sectors))
                names.add(name)
        self.assertEqual(names, set(check["BOOT"]) | check["FIRMWARE"] | {"modem"})

    def test_interrupted_update_still_rejected(self):
        record = check["record"]
        baseline = {"boot_a": record(b"A"), "boot_b": record(b"NixOS"),
                    "vendor_boot_b": record(b"vendor"), "modem_b": record(b"shared")}
        update = {"boot_b": record(b"Android"), "vendor_boot_b": record(b"new vendor"),
                  "modem_b": record(b"shared")}

        def capture(values):
            return [idle, *(f"{k} {n} {digest}" for k, (n, digest) in values.items()), idle]

        check["compare"](capture(baseline), baseline, update)
        mixed = baseline | {"boot_b": update["boot_b"]}
        with self.assertRaises(ValueError) as raised:
            check["compare"](capture(mixed), baseline, update)
        self.assertIn("matches update=boot_b", str(raised.exception))
        self.assertIn("still baseline=vendor_boot_b", str(raised.exception))
        self.assertNotIn("modem_b", str(raised.exception))
        for other in (baseline | update, mixed | {"boot_a": record(b"unexpected")},
                      mixed | {"vendor_boot_b": record(b"unknown")}):
            with self.assertRaises(ValueError):
                check["compare"](capture(other), baseline, update)
        for lines in (capture(mixed)[:-1], ["pending", *capture(mixed)[1:]]):
            with self.assertRaises(ValueError):
                check["compare"](lines, baseline, update)

    def test_firmware(self):
        start = 112 + 17 * 104
        bundle = bytearray(start + 10)
        struct.pack_into("<4sIII", bundle, 0, b"FBPK", 2, 112, 104)
        struct.pack_into("<II", bundle, 104, 17, len(bundle))
        for i, name in enumerate(sorted(check["FIRMWARE"])):
            struct.pack_into("<76sQQ", bundle, 116 + 104 * i, name.encode(), start + i, 1)
            bundle[start + i] = i
        radio = bytearray(141)
        struct.pack_into("<4sI", radio, 0, b"FBPK", 1)
        struct.pack_into("<II4x36sI", radio, 76, 1, len(radio), b"modem", 1)
        result = check["firmware"](bundle, radio)
        self.assertEqual(result["modem"], check["record"](b"\0"))
        self.assertEqual(result["tzsw"], check["record"](b"\x09"))
        with self.assertRaises(ValueError):
            check["firmware"](bundle, radio[:-1])
        struct.pack_into("<Q", bundle, 112 + 80, len(bundle))
        with self.assertRaises(ValueError):
            check["firmware"](bundle, radio)


if __name__ == "__main__":
    unittest.main()
