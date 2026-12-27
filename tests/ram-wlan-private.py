#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise private RAM image staging using invented firmware contents."""

import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("Invalid firmware or archive accepted")


tools = Path(__file__).resolve().parents[1] / "tools"
radio = runpy.run_path(str(tools / "shiba_ram_radio.py"))
read_archive = runpy.run_path(str(tools / "shiba_mobile_ramdisk.py"))["read_archive"]
linux, db = map(Path.resolve, map(Path, sys.argv[1:]))
os.umask(0o077)
with tempfile.TemporaryDirectory() as work:
    root = Path(work).resolve()
    src = root / "firmware"
    src.mkdir()
    layout = radio["wifi"]["layout"]()
    for i, (name, size) in enumerate(layout.items(), 1):
        (src / name).write_bytes(bytes([i]) * size)
        (src / name).chmod(0o400)
    sample = src / next(iter(layout))
    sample.chmod(0o600)
    reject(radio["inputs"], src, db)
    sample.chmod(0o400)
    (src / "extra").touch()
    reject(radio["inputs"], src, db)
    (src / "extra").unlink()
    (root / ".git").touch()
    reject(radio["inputs"], src, db)
    reject(radio["check_destination"], root / "out.img")
    (root / ".git").unlink()
    reject(radio["inputs"], src, root)
    expected = radio["inputs"](src, db)
    build = root / "build"
    (build / "out/usr").mkdir(parents=True)
    build.chmod(0o755)
    reject(radio["check_destination"], build / "out.img")
    build.chmod(0o700)
    subprocess.run(["cc", linux / "usr/gen_init_cpio.c", "-o", build / "gen_init_cpio"], check=True)
    (build / "init").write_bytes(b"init")
    here = Path.cwd()
    try:
        os.chdir(build)
        radio["stage"](src, db)
        reject(radio["stage"], src, db)
    finally:
        os.chdir(here)
    archive = build / "out/usr/shiba-sleep.cpio"
    entries, _ = read_archive(archive.read_bytes())
    verify = radio["verify"]
    assert len(verify(entries, expected)) == 9
    for path in ("lib", "lib/firmware", "lib/firmware/" + sample.name):
        record = entries[path]
        for offset in (22, 30):  # newc UID and GID
            encoded = record.encoded[:offset] + b"00000001" + record.encoded[offset + 8:]
            reject(verify, {**entries, path: record._replace(encoded=encoded)}, expected)
    for name, data in expected.items():
        path = "lib/firmware/" + name
        record = entries[path]
        reject(verify, entries, {**expected, name: bytes([data[0] ^ 1]) + data[1:]})
        reject(verify, {**entries, path: record._replace(links=2)}, expected)
        reject(verify, {**entries, path: record._replace(mode=record.mode | 4)}, expected)
        reject(verify, {k: v for k, v in entries.items() if k != path}, expected)
print("RAM radio private inputs and archive checks passed")
