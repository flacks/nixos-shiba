# SPDX-License-Identifier: GPL-2.0-only
"""Select the public AArch64 ELF files needed by the RAM station test."""

import os
from pathlib import Path
import re
import stat
import subprocess


STORE = r"/nix/store/[0-9a-z]{32}-"
LIBDIR = STORE + r"[a-z0-9-]+-[0-9][0-9a-z.-]*/lib(?:64)?"
PROGRAMS = {"ip": "iproute2", "iw": "iw", "wpa_supplicant": "wpa_supplicant"}
LOADER = "ld-linux-aarch64.so.1"
# Require a new review if an update changes the dependency set. In particular,
# never include the station script, configuration files or whole store outputs.
LIBRARIES = {
    LOADER, "libc.so.6", "libdl.so.2", "librt.so.1", "libpthread.so.0",
    "libbpf.so.1", "libbz2.so.1", "libcrypto.so.3", "libdbus-1.so.3",
    "libelf.so.1", "liblzma.so.5", "libmnl.so.0", "libnl-3.so.200",
    "libnl-genl-3.so.200", "libnl-route-3.so.200", "libpcsclite.so.1",
    "libssl.so.3", "libsystemd.so.0", "libz.so.1", "libzstd.so.1",
}


def elf(path):
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or not 64 <= info.st_size <= 8 * 1024 * 1024:
        raise ValueError("Invalid station executable size or type")
    data = path.read_bytes()
    # ELF64, little endian, ET_DYN (including PIE), EM_AARCH64.
    if data[:7] != b"\x7fELF\x02\x01\x01" or data[16:20] != b"\x03\x00\xb7\x00":
        raise ValueError("Expected dynamic AArch64 ELF")
    return data


def readelf(path):
    return subprocess.check_output(["readelf", "-Wld", path], text=True,
                                   env={"LC_ALL": "C", "PATH": os.environ["PATH"]})


def interpreters(report):
    return re.findall(r"Requesting program interpreter: ([^\]]+)\]", report)


def dependencies(path, loader, program, allowed=LIBRARIES):
    # Inspect the target without executing it. Preserve the paths used by
    # ld.so even if the store has a symlink for the SONAME or lib64 directory.
    report = readelf(path)
    interp = interpreters(report)
    if interp != ([str(loader)] if program or path.name == "libc.so.6" else []):
        raise ValueError("Unexpected ELF interpreter")

    def entries(tag):
        return re.findall(r"\(" + tag + r"\).*?\[([^\]]*)\]", report)

    if entries("SONAME") != ([] if program else [path.name]):
        raise ValueError("Unexpected station SONAME")
    paths = entries("RUNPATH")
    if len(paths) > 1 or entries("RPATH"):
        raise ValueError("Unexpected station library search path")
    # The glibc objects refer to libc and ld.so from their own directory.
    if not paths and path.parent != loader.parent:
        raise ValueError("Missing station library search path")
    directories = paths[0].split(":") if paths else [str(loader.parent)]
    if any(not re.fullmatch(LIBDIR, directory) for directory in directories):
        raise ValueError("Library directory outside supported store layout")
    for name in entries("NEEDED"):
        if name not in allowed:
            raise ValueError("Unreviewed station library")
        matches = [Path(d) / name for d in directories if (Path(d) / name).is_file()]
        if len(matches) != 1:
            raise ValueError("Missing or ambiguous station library")
        yield matches[0]


def tools(folder: Path) -> dict[str, bytes]:
    """Return the three station programs and their exact library closure."""
    if (not re.fullmatch(STORE + "shiba-station-tools", str(folder)) or
            folder.resolve(strict=True) != folder):
        raise ValueError("Expected the public shiba-station store output")
    files = {}
    pending = []
    for name, package in PROGRAMS.items():
        path = (folder / "bin" / name).resolve(strict=True)
        if not re.fullmatch(STORE + package + r"-[0-9][0-9a-z.-]*/bin/" + name, str(path)):
            raise ValueError("Unexpected station program")
        files["/bin/" + name] = elf(path)
        pending.append(path)

    loaders = interpreters(readelf(pending[0]))
    loader_path = STORE + r"glibc-[0-9.-]+/lib/" + re.escape(LOADER)
    if len(loaders) != 1 or not re.fullmatch(loader_path, loaders[0]):
        raise ValueError("Missing or unsupported station loader")
    loader = Path(loaders[0])
    libraries = {}
    while pending:
        path = pending.pop()
        for source in dependencies(path, loader, path.name in PROGRAMS):
            if source.name in libraries:
                if libraries[source.name] != source:
                    raise ValueError("Conflicting station libraries")
                continue
            if not source.resolve(strict=True).is_relative_to(source.parent.parent):
                raise ValueError("Unexpected library target")
            libraries[source.name] = source
            files[str(source)] = elf(source)
            pending.append(source)
    if libraries.keys() != LIBRARIES or libraries[LOADER] != loader:
        raise ValueError("Station library set changed")
    return dict(sorted(files.items()))
