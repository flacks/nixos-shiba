#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the slot comparison without a device or proprietary images."""

from pathlib import Path
import runpy
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
check = runpy.run_path(str(ROOT / "tools/shiba-slot-check.py"))
proof = runpy.run_path(str(ROOT / "tools/shiba-slot-proof.py"))
layout = runpy.run_path(str(ROOT / "tools/shiba-trusty-layout.py"))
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

    def test_updated_slot_needs_matching_independent_reads(self):
        with tempfile.TemporaryDirectory() as directory:
            first, other = (Path(directory) / name for name in ("first", "other"))
            first.write_bytes(b"capture\n")
            other.write_bytes(first.read_bytes())
            read = check["read_capture"]
            self.assertEqual(read(first, other), ["capture"])
            other.write_bytes(b"capture")
            with self.assertRaises(ValueError):
                read(first, other)
            other.unlink()
            other.hardlink_to(first)
            for alias in (first, other):
                with self.assertRaises(ValueError):
                    read(first, alias)

    def test_updated_slot_never_accepts_a_mixture(self):
        names = set(check["BOOT"]) | check["FIRMWARE"] | {"modem"}
        record = check["record"]
        updated = {f"{name}_{slot}": record(f"{slot}:{name}".encode())
                   for slot in "ab" for name in names}

        def capture(ranges):
            return [idle, *(f"{k} {n} {sha}" for k, (n, sha) in ranges.items()), idle]

        self.assertEqual(len(updated), 36)
        check["compare"](capture(updated), updated)
        for key in updated:
            with self.subTest(key=key), self.assertRaises(ValueError):
                check["compare"](capture(updated | {key: record(b"stale")}), updated)
        with self.assertRaises(ValueError):
            check["factory_records"](None, "a", None, updated=True)

    def test_release_and_recovery_copies_stay_paired(self):
        # Verify the pin selection using two differently sized mock boot images.
        records = check["factory_records"]
        releases = {check["RELEASES"]["b"]: b"previous", check["UPDATE_B"]: b"later"}

        def archive(path, release, digest):
            self.assertEqual(path, "factory")
            return {"boot": check["record"](releases[release, digest])}

        with tempfile.TemporaryDirectory() as directory, patch.dict(
                records.__globals__, archive_records=archive):
            root = Path(directory)
            for pin, image in releases.items():
                (root / "boot_b.img").write_bytes(image)
                updated = pin == check["UPDATE_B"]
                self.assertEqual(records("factory", "b", root, updated=updated),
                                 {"boot_b": check["record"](image)})
                with self.assertRaises(ValueError):
                    records("factory", "b", root, updated=not updated)

    def test_updated_and_diagnostic_modes_are_exclusive(self):
        result = subprocess.run([sys.executable, "-IB", ROOT / "tools/shiba-slot-check.py",
                                 "first", "restore", "a", "b", "--verify-updated-b", "other",
                                 "--diagnose-b-update", "zip"], capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"not allowed", result.stderr)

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

    @staticmethod
    def bundle(tzsw=b"\x09"):
        start = 112 + 17 * 104
        bundle = bytearray(start + 9 + len(tzsw))
        struct.pack_into("<4sIII", bundle, 0, b"FBPK", 2, 112, 104)
        struct.pack_into("<II", bundle, 104, 17, len(bundle))
        for i, name in enumerate(sorted(check["FIRMWARE"])):
            value = tzsw if name == "tzsw" else bytes([i])
            struct.pack_into("<76sQQ", bundle, 116 + 104 * i, name.encode(), start + i, len(value))
            bundle[start + i:start + i + len(value)] = value
        return bundle

    def test_firmware(self):
        bundle = self.bundle()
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


def app(data, other=b""):
    """Synthetic ELF with three load segments and optional labels outside read-only data."""
    start = 64 + 3 * 56
    buf = bytearray(start)
    struct.pack_into("<16sHHIQQQIHHHHHH", buf, 0, b"\x7fELF\2\1\1", 3, 183, 1,
                     0, 64, 0, 0, 64, 56, 3, 0, 0, 0)
    pos = 0
    for i, (flags, size) in enumerate(((4, start + len(data)), (5, 1), (6, len(other)))):
        struct.pack_into("<II6Q", buf, 64 + 56 * i, 1, flags, pos, 0, 0, size, size, 1)
        pos += size
    return bytes(buf) + data + b"\0" + other


class TrustyLayout(unittest.TestCase):
    km = b"keymint/secure_deletion_secret_manager.rs\0keymint/ipc_manager_common.rs\0"
    storage = b"com.android.trusty.storage.proxy\0fs_init_from_super\0init_rpmb_fs\0init_tdp_fs\0"
    tp = b"com.android.trusty.storage.client.tp\0"
    tdp = b"com.android.trusty.storage.client.tdp\0"

    def test_scope(self):
        image = app(self.tdp) + app(self.km + self.tp, self.tdp) + app(self.storage + self.tdp)
        report = layout["inspect_layout"](image)
        self.assertEqual(report["apps"], 3)
        self.assertEqual(report["keymint_port_literals"],
                         dict(tp=1, td=0, tdp=0, tdea=0, nsp=0))
        self.assertEqual(report["storage_init_labels"],
                         dict(rpmb=True, ns=False, tdp=True, nsp=False))
        both = layout["inspect_layout"](app(self.km + self.tp + self.tdp) + app(self.storage))
        self.assertEqual(both["keymint_port_literals"]["tdp"], 1)

    def test_ambiguous_or_incomplete(self):
        km, storage = app(self.km + self.tp), app(self.storage)
        for image in (km, storage, km + km + storage, km + storage * 2,
                      app(self.storage + self.km + self.tp), app(self.km, self.tp) + storage,
                      app(self.km + self.tp[:-1]) + storage, km + storage[:-1],
                      km + storage + layout["ELF"], app(km) + storage):
            with self.assertRaises(ValueError):
                layout["inspect_layout"](image)

    def test_offline_capture(self):
        image = app(self.km + self.tp) + app(self.storage)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.zip"
            capture = Path(tmp) / "slots"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("shiba-install-test/bootloader-test.img", Slots.bundle(image))
            inspect = layout["inspect_archive"]
            with self.assertRaisesRegex(ValueError, "Unrecognized"):
                inspect(path, capture)
            with path.open("rb") as source:
                pin = check["digest"](source)
            length, sha = check["record"](image)
            a, b = [f"tzsw_{suffix} {length} {sha}" for suffix in "ab"]
            pins = layout["slots"]["RELEASES"]
            pins["fixture"] = ("test", pin)
            self.addCleanup(pins.pop, "fixture")
            names = (set(check["BOOT"]) | check["FIRMWARE"] | {"modem"}) - {"tzsw"}
            other = [f"{name}_{side} 1 {sha}" for name in names for side in "ab"]
            for pair in ([a, a], [a, b[:-1]], [a, b]):
                capture.write_text("\n".join([idle, *pair, *other, idle]))
                if pair == [a, b]:
                    self.assertEqual(inspect(path, capture)["factory"], "test")
                else:
                    with self.assertRaisesRegex(ValueError, "tzsw|capture"):
                        inspect(path, capture)


if __name__ == "__main__":
    unittest.main()
