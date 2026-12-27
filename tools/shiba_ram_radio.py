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
firmware_paths = runpy.run_path(str(TOOLS / "shiba-wlan-firmware.py"))
check_destination = firmware_paths["check_destination"]
check_private_path = firmware_paths["check_private_path"]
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


def station_files(folder, session):
    programs = runpy.run_path(str(TOOLS / "shiba_ram_station.py"))["tools"](folder)
    config = runpy.run_path(str(TOOLS / "shiba_ram_lab.py"))["client"](session)
    entries = {"/run": (0o700, None), "/proc": (0o700, None), "/tmp": (0o700, None)}
    for name, data in programs.items():
        for parent in Path(name).parents:
            if parent != Path("/"):
                entries[str(parent)] = (0o700, None)
        entries[name] = (0o500, data)
    entries["/station.conf"] = (0o400, config)
    return entries


def verify_station(entries, expected):
    allowed = set()
    for name, (mode, data) in expected.items():
        path = name.removeprefix("/")
        record = entries.get(path)
        kind = stat.S_IFDIR if data is None else stat.S_IFREG
        if (not record or record.mode != kind | mode or record.content() != (data or b"") or
                (data is not None and record.links != 1) or int(record.encoded[22:38], 16)):
            raise ValueError("Unexpected station archive record")
        allowed.add(path)
    return allowed


def stage(firmware, regdb, station=None):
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
        if station:
            for index, (path, (mode, data)) in enumerate(sorted(station_files(*station).items())):
                if data is None:
                    lines.append(f"dir {path} {mode:04o} 0 0")
                else:
                    (tmp / str(index)).write_bytes(data)
                    lines.append(f"file {path} {tmp.name}/{index} {mode:04o} 0 0")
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
    parser.add_argument("--station", type=Path, nargs=2, metavar=("TOOLS", "SESSION"))
    args = parser.parse_args()
    if args.check:
        for destination in args.check:
            check_destination(destination)
    else:
        stage(*args.stage, args.station)
