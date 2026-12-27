# SPDX-License-Identifier: GPL-2.0-only
"""Build the private RAM firmware archive outside Nix and source checkouts."""

import argparse
import os
from pathlib import Path
import re
import runpy
import stat
import subprocess
import tempfile


TOOLS = Path(__file__).resolve().parent
wifi = runpy.run_path(str(TOOLS / "shiba-wifi.py"))
check_destination = runpy.run_path(str(TOOLS / "shiba-wlan-firmware.py"))["check_destination"]
DB = ("regulatory.db", "regulatory.db.p7s")


def inputs(firmware, regdb):
    if not re.fullmatch(r"/nix/store/[a-z0-9]{32}-wireless-regdb-[0-9.]+", str(regdb)):
        raise ValueError("Expected the public, uncompressed regulatory database")
    files = wifi["firmware_files"](firmware)
    for name in DB:
        path = regdb / "lib/firmware" / name
        if not path.is_file() or not 0 < path.stat().st_size < 1024 * 1024:
            raise ValueError("Missing regulatory database or signature")
        files[name] = path.read_bytes()
    return files


def verify(entries, expected):
    # Verify all seven inputs against the originals, even when lengths agree.
    if set(expected) != set(wifi["layout"]()) | set(DB):
        raise ValueError("Wrong radio input set")
    for name in ("lib", "lib/firmware"):
        record = entries.get(name)
        if (not record or record.mode != stat.S_IFDIR | 0o700 or record.size or
                int(record.encoded[22:38], 16) != 0):
            raise ValueError("Bad firmware directory")
    for name, data in expected.items():
        record = entries.get("lib/firmware/" + name)
        if (not record or record.mode != stat.S_IFREG | 0o400 or record.links != 1 or
                record.content() != data or int(record.encoded[22:38], 16) != 0):
            raise ValueError("Bad firmware record")
    return {"lib", "lib/firmware"} | {"lib/firmware/" + name for name in expected}


def stage(firmware, regdb):
    root = Path.cwd()
    archive = root / "out/usr/shiba-sleep.cpio"
    check_destination(archive)
    wifi["private"](root, 0o700, True)
    files = inputs(firmware, regdb)
    # Only feed private bytes to gen_init_cpio in the owner-only build tree.
    base = TOOLS.parent / "pkgs/kernel-ram-sleep/files"
    with tempfile.TemporaryDirectory(dir=root) as directory:
        tmp = Path(directory)
        lines = base.read_text().splitlines() + ["dir /lib 0700 0 0", "dir /lib/firmware 0700 0 0"]
        for name, data in files.items():
            (tmp / name).write_bytes(data)
            lines.append(f"file /lib/firmware/{name} {tmp.name}/{name} 0400 0 0")
        spec = tmp / "files"
        spec.write_text("\n".join(lines) + "\n")
        with archive.open("xb") as stream:
            subprocess.run(["./gen_init_cpio", "-t", "0", spec], stdout=stream, check=True)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", type=Path, nargs=2, metavar=("BUILD", "IMAGE"))
    action.add_argument("--stage", type=Path, nargs=2, metavar=("FIRMWARE", "REGDB"))
    args = parser.parse_args()
    if args.check:
        for destination in args.check:
            check_destination(destination)
    else:
        stage(*args.stage)
