#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compare a private Shiba readback to two previously verified factory ZIPs."""

import argparse
import hashlib
import json
from pathlib import Path
import struct
import zipfile

# Whole ZIP hashes from the signed factory audits. Requalify after any OTA.
RELEASES = {
    "a": ("2026121001", "6ee3096eb3413cd70201a10306997cfd613b4d3b37c713ef5039974384187c6c"),
    "b": ("2026120601", "f5e91d80000a0c8f1ad4ad68a4bade502655b2586c9958d5198da6d6358bfe2a"),
}
# The newer pin is opt-in. A mixed set must fail under either baseline.
UPDATE_B = ("2026121601", "f0e1b1266b424d9ef816842a46bcd9718a47089c584a362ce98a17da6596a0b7")
BOOT = ("boot", "init_boot", "vendor_boot", "vendor_kernel_boot", "dtbo", "vbmeta", "pvmfw")
FIRMWARE = {"abl", "bl1", "bl2", "bl31", "gcf", "gsa", "gsa_bl1", "ldfw", "pbl", "tzsw"}
IDLE = "misc command-empty merge-none"


def digest(file):
    return hashlib.file_digest(file, "sha256").hexdigest()


def record(data):
    return len(data), hashlib.sha256(data).hexdigest()


def bootloader_ranges(bundle):
    if (bundle[:4] != b"FBPK" or struct.unpack_from("<III", bundle, 4) != (2, 112, 104)
            or struct.unpack_from("<II", bundle, 104) != (17, len(bundle))):
        raise ValueError("Unexpected bootloader FBPK layout")
    out = {}
    for pos in range(112, 112 + 17 * 104, 104):
        name = bundle[pos + 4:pos + 80].split(b"\0", 1)[0].decode("ascii")
        if name in FIRMWARE:
            start, length = struct.unpack_from("<QQ", bundle, pos + 80)
            if (name in out or start < 112 + 17 * 104 or not length
                    or start + length > len(bundle)):
                raise ValueError("Invalid firmware extent")
            out[name] = slice(start, start + length)
    if set(out) != FIRMWARE:
        raise ValueError("Incomplete bootloader bundle")
    return out


def firmware(bundle, radio):
    out = {name: record(bundle[span]) for name, span in bootloader_ranges(bundle).items()}
    if (radio[:8] != b"FBPK\x01\x00\x00\x00" or struct.unpack_from("<II", radio, 76) != (1, len(radio))
            or radio[88:124].rstrip(b"\0") != b"modem"
            or struct.unpack_from("<I", radio, 124)[0] != len(radio) - 140):
        raise ValueError("Unexpected radio FBPK layout")
    out["modem"] = record(memoryview(radio)[140:])
    return out


def installed_boot(original, image, tested_sha256):
    # This bootloader replaced exactly the page-aligned payload and left
    # the rest of boot_b untouched. Compare the full partition either way.
    if (len(original) != 64 * 1024**2 or not 4096 < len(image) <= len(original)
            or len(image) % 4096 or image[:8] != b"ANDROID!"
            or struct.unpack_from("<I", image, 40)[0] != 4
            or struct.unpack_from("<I", image, 12)[0] != 0
            or record(image)[1] != tested_sha256):
        raise ValueError("Expected the tested page-aligned v4 image without a ramdisk")
    return record(image + original[len(image):])


def recovery_copy(path, expected):
    if path.stat().st_size != expected[0]:
        raise ValueError("Unexpected recovery image size")
    original = path.read_bytes()
    if record(original) != expected:
        raise ValueError("Wrong recovery image digest")
    return original


def archive_records(path, release, expected):
    prefix = f"shiba-install-{release}/"
    with path.open("rb") as source:
        if digest(source) != expected:
            raise ValueError(f"Expected the verified factory ZIP for {release}")
        source.seek(0)
        with zipfile.ZipFile(source) as archive:
            loader, = [n for n in archive.namelist() if n.startswith(prefix + "bootloader-")]
            radio, = [n for n in archive.namelist() if n.startswith(prefix + "radio-")]
            result = firmware(archive.read(loader), archive.read(radio))
            for name in BOOT:
                member = archive.getinfo(prefix + name + ".img")
                with archive.open(member) as image:
                    result[name] = member.file_size, digest(image)
    return result


def factory_records(path, slot, restore, installed=None, tested_sha256=None, *, updated=False):
    if updated and slot != "b":
        raise ValueError("Only B has an alternate release")
    result = archive_records(path, *(UPDATE_B if updated else RELEASES[slot]))
    recovery = restore / f"boot_{slot}.img"
    original = recovery_copy(recovery, result["boot"])
    if installed is not None:
        if slot != "b":
            raise ValueError("Only the B trial is supported")
        result["boot"] = installed_boot(original, installed.read_bytes(), tested_sha256)
    return {f"{name}_{slot}": value for name, value in result.items()}


def compare(lines, expected, update_b=None):
    if len(lines) != len(expected) + 2 or lines[0] != IDLE or lines[-1] != IDLE:
        raise ValueError("Incomplete capture or unexpected update state")
    remaining = dict(expected)
    changed, staged, original = [], [], []
    for line in lines[1:-1]:
        label, size, sha = line.split()
        if label not in remaining:
            raise ValueError("Unknown or duplicate partition")
        actual = int(size), sha
        baseline = remaining.pop(label)
        candidate = update_b.get(label) if update_b else None
        if actual != baseline:
            if not update_b:
                raise ValueError(f"Unexpected bytes in {label}")
            if actual == candidate:
                staged.append(label)
            else:
                changed.append(label)
        elif candidate is not None and candidate != baseline:
            original.append(label)
    if remaining:
        raise ValueError("Missing partitions")
    if staged or changed:
        groups = (("matches update", staged), ("still baseline", original),
                  ("unexpected", changed))
        detail = " | ".join(f"{key}={','.join(sorted(names))}" for key, names in groups if names)
        raise ValueError(f"Slot verification failed | {detail}")


def read_capture(path, repeat=None):
    data = path.read_bytes()
    if repeat is not None:
        if path.samefile(repeat) or data != repeat.read_bytes():
            raise ValueError("Expected two separate, identical slot captures")
    return data.decode("ascii").splitlines()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("restore", type=Path)
    parser.add_argument("factory_a", type=Path)
    parser.add_argument("factory_b", type=Path)
    parser.add_argument("--installed-b", type=Path, help="Compare B to the qualified v4 trial")
    parser.add_argument("--tested-sha256", help="Digest from the independent USB boot test")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--diagnose-b-update", type=Path, metavar="ZIP",
                      help=f"Explain mismatches using the signed {UPDATE_B[0]} ZIP. "
                           "Keep the original pass criteria.")
    mode.add_argument("--verify-updated-b", type=Path, metavar="SECOND_CAPTURE",
                      help=f"Require two identical captures against B factory {UPDATE_B[0]} "
                           "and its matching boot recovery copy.")
    args = parser.parse_args()
    if (args.installed_b is None) != (args.tested_sha256 is None):
        parser.error("--installed-b and --tested-sha256 must be supplied together")
    updated = args.verify_updated_b is not None
    try:
        lines = read_capture(args.capture, args.verify_updated_b)
        expected = factory_records(args.factory_a, "a", args.restore)
        expected.update(factory_records(args.factory_b, "b", args.restore,
                                        args.installed_b, args.tested_sha256, updated=updated))
        update_b = None
        if args.diagnose_b_update:
            records = archive_records(args.diagnose_b_update, *UPDATE_B)
            update_b = {f"{name}_b": value for name, value in records.items()}
        compare(lines, expected, update_b)
        common = sorted(FIRMWARE | {"modem"})
        if any(expected[name + "_a"] != expected[name + "_b"] for name in common):
            raise ValueError("The slots have different firmware payloads")
    except (ValueError, OSError, KeyError, zipfile.BadZipFile) as error:
        parser.error(str(error))
    release_b = UPDATE_B if updated else RELEASES["b"]
    print(json.dumps({"matched_ranges": len(expected), "common_firmware": common,
                      "boot_b": "tested v4 with stock suffix" if args.installed_b else "stock",
                      "matching_boot_backups": [RELEASES["a"][0], release_b[0]],
                      "misc": "empty command, no merge at both samples"}, indent=2))


if __name__ == "__main__":
    main()
