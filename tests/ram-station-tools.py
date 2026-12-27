#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check RAM station dependencies without running the target programs."""

from pathlib import Path
import runpy
import sys
import tempfile
from unittest.mock import patch


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("Invalid station input accepted")


module = Path(__file__).resolve().parents[1] / "tools/shiba_ram_station.py"
station = runpy.run_path(str(module))
tools = station["tools"]
folder = Path(sys.argv[1])
files = tools(folder)
assert list(files) == sorted(files)
assert files == tools(folder)
assert {name for name in files if name.startswith("/bin/")} == {
    "/bin/iw", "/bin/ip", "/bin/wpa_supplicant",
}
libraries = {Path(name).name: Path(name) for name in files if name.startswith("/nix/store/")}
assert libraries.keys() == station["LIBRARIES"] and len(files) == len(libraries) + 3
for name, data in files.items():
    source = folder / name[1:] if name.startswith("/bin/") else Path(name)
    assert source.read_bytes() == data

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    link = root / "shiba-station-tools"
    link.symlink_to(folder)
    reject(tools, link)
    reject(tools, root)
    reject(station["elf"], root)
    sample = root / "file"
    for header in (b"", bytes(64), files["/bin/iw"][:18] + b"\x3e\x00" + bytes(44)):
        sample.write_bytes(header)
        reject(station["elf"], sample)

iw = (folder / "bin/iw").resolve()
loader = libraries[station["LOADER"]]
info = station["readelf"](iw)
for field, replacement in (
        (str(loader), "/lib/ld.so"),
        ("libnl-3.so.200", "../outside"),
        ("(RUNPATH)", "(RPATH)"),
        (str(loader.parent) + "]", "/lib]"),
        (str(loader.parent) + "]", f"{loader.parent}:{loader.parent}]")):
    bad = info.replace(field, replacement)
    assert info != bad
    with patch("subprocess.check_output", return_value=bad):
        reject(list, station["dependencies"](iw, loader, True))

print(f"Verified three station programs, {len(libraries)} ELF libraries and rejected invalid inputs.")
