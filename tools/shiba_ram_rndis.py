# SPDX-License-Identifier: GPL-2.0-only
"""Create and verify an isolated USB SSH test archive without any private keys."""
import argparse
import os
from pathlib import Path
import re
import runpy
import stat
import subprocess


TOOLS = Path(__file__).resolve().parent
elf = runpy.run_path(str(TOOLS / "shiba_ram_station.py"))
paths = runpy.run_path(str(TOOLS / "shiba-wlan-firmware.py"))
LIBS = {elf["LOADER"], "libcrypt.so.2", "libc.so.6", "libz.so.1"}
ACCOUNT = {"passwd": b"root:x:0:0:RAM echo:/root:/init\n",
           "group": b"root:x:0:\n", "shells": b"/init\n"}
PUBLIC = rb"ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI[A-P][A-Za-z0-9+/]{42}"


def programs(dropbear):
    """Use the actual AArch64 Nix store interpreters and RUNPATHs."""
    if (not re.fullmatch(elf["STORE"] + r"dropbear-[0-9.]+", str(dropbear)) or
            dropbear.resolve(strict=True) != dropbear):
        raise ValueError("Expected the AArch64 Dropbear store output")
    executables = [dropbear / "bin" / name for name in ("dropbear", "dropbearkey")]
    result = {}
    for program in executables:
        if program.resolve(strict=True) != program:
            raise ValueError("Unexpected Dropbear symlink")
        elf["elf"](program)
        result["bin/" + program.name] = program
    names = elf["interpreters"](elf["readelf"](executables[0]))
    if len(names) != 1 or not re.fullmatch(
            elf["STORE"] + r"glibc-[0-9.-]+/lib/" + re.escape(elf["LOADER"]), names[0]):
        raise ValueError("Expected the AArch64 glibc interpreter")
    loader = Path(names[0])
    found = {}
    pending = executables.copy()
    while pending:
        path = pending.pop()
        for lib in elf["dependencies"](path, loader, path in executables, LIBS):
            if lib.name in found:
                if found[lib.name] != lib:
                    raise ValueError("Conflicting SSH dependencies")
                continue
            if not lib.resolve(strict=True).is_relative_to(lib.parent.parent):
                raise ValueError("Unexpected library symlink")
            elf["elf"](lib)
            found[lib.name] = lib
            result[str(lib.relative_to("/"))] = lib
            pending.append(lib)
    if set(found) != LIBS or found[elf["LOADER"]] != loader:
        raise ValueError("Unexpected SSH dependency set")
    return result


def setup(session, dropbear):
    paths["check_destination"](session)
    programs(dropbear)
    session.mkdir(mode=0o700)
    os.umask(0o077)
    (session / "dropbear.path").write_text(str(dropbear))
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-C", "ram", "-N", "",
                    "-f", session / "client"], check=True)
    key = (session / "client.pub").read_bytes().removesuffix(b" ram\n")
    if not re.fullmatch(PUBLIC, key):
        raise ValueError("Unexpected client key")
    (session / "authorized_keys").write_bytes(b"restrict " + key + b"\n")
    for name, value in ACCOUNT.items():
        (session / name).write_bytes(value)


def entries(session):
    paths["check_private_path"](session / "dropbear.path")
    if not re.fullmatch(r"/[A-Za-z0-9./_+-]+", str(session)):
        raise ValueError("Unsupported session path for cpio")

    def checked(name):
        path = session / name
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid()
                or info.st_size > 512 or info.st_mode & 0o077):
            raise ValueError("Unsafe public SSH input")
        return path.read_bytes()

    files = {name: (0o500, path) for name, path in
             programs(Path(checked("dropbear.path").decode("ascii"))).items()}
    if not re.fullmatch(b"restrict " + PUBLIC + b"\n", checked("authorized_keys")):
        raise ValueError("Expected one restricted public test key")
    files["root/.ssh/authorized_keys"] = (0o600, session / "authorized_keys")
    for name, value in ACCOUNT.items():
        if checked(name) != value:
            raise ValueError("Unexpected RAM account")
        files["etc/" + name] = (0o400, session / name)
    directories = {"run", "config"}
    for name in files:
        directories.update(str(p) for p in Path(name).parents if p != Path("."))
    return {d: (0o700, None) for d in sorted(directories)} | files


def verify(files, session):
    expected = entries(session)
    for name, (mode, source) in expected.items():
        item = files.get(name)
        kind = stat.S_IFREG if source else stat.S_IFDIR
        if (not item or item.mode != kind | mode or int(item.encoded[22:38], 16) or
                (not source and item.size) or
                (source and (item.links != 1 or item.content() != source.read_bytes()))):
            raise ValueError("Unexpected SSH test archive entry")
    return set(expected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    init = sub.add_parser("setup")
    init.add_argument("session", type=Path)
    init.add_argument("dropbear", type=Path)
    sub.add_parser("files").add_argument("session", type=Path)
    args = parser.parse_args()
    if args.operation == "setup":
        setup(args.session, args.dropbear)
    else:
        for name, (mode, source) in entries(args.session).items():
            prefix = f"file /{name} {source}" if source else f"dir /{name}"
            print(f"{prefix} {mode:04o} 0 0")
