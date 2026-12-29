#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check a RAM USB archive using a synthetic public key and real ARM64 ELF files."""

import os
from pathlib import Path
import runpy
import stat
import subprocess
import sys
import tempfile


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("Invalid USB SSH input or archive accepted")


root = Path(__file__).resolve().parents[1]
module = root / "tools/shiba_ram_rndis.py"
rndis = runpy.run_path(str(module))
read_archive = runpy.run_path(str(root / "tools/shiba_mobile_ramdisk.py"))["read_archive"]
linux, dropbear = map(Path, sys.argv[1:])
os.umask(0o077)
with tempfile.TemporaryDirectory() as work:
    build = Path(work).resolve()
    session = build / "session"
    session.mkdir()
    auth = session / "authorized_keys"
    public = b"restrict ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI" + b"A" * 43 + b"\n"
    auth.write_bytes(public)
    (session / "dropbear.path").write_text(str(dropbear))
    account = {"passwd": b"root:x:0:0:RAM echo:/root:/init\n", "group": b"root:x:0:\n", "shells": b"/init\n"}
    for name, body in account.items():
        (session / name).write_bytes(body)
    # Bystanders in the session directory must never be picked up by globbing.
    (session / "client").write_bytes(b"omitted")
    (session / "client.pub").write_bytes(b"omitted")
    (build / "init").write_bytes(b"fixture")
    gen = build / "gen_init_cpio"
    subprocess.run(["cc", linux / "usr/gen_init_cpio.c", "-o", gen], check=True)
    spec = (root / "pkgs/kernel-ram-sleep/files").read_bytes()
    spec += subprocess.check_output([sys.executable, "-IB", module, "files", session])
    archive = subprocess.check_output([gen, "-t", "0", "-"], cwd=build, input=spec)
    files, _ = read_archive(archive)
    verify = rndis["verify"]
    allowed = verify(files, session)
    assert set(files) == {"dev", "dev/console", "dev/kmsg", "sys", "init"} | allowed
    libs = {name for name in allowed if name.startswith("nix/store/") and stat.S_ISREG(files[name].mode)}
    assert len(libs) == 4
    assert {Path(name).name for name in libs} == {"ld-linux-aarch64.so.1", "libc.so.6", "libcrypt.so.2", "libz.so.1"}
    bodies = {name: (0o500, Path("/", name).read_bytes()) for name in libs}
    for name in ("bin/dropbear", "bin/dropbearkey"):
        bodies[name] = (0o500, (dropbear / name).read_bytes())
    for name, body in account.items():
        bodies["etc/" + name] = (0o400, body)
    bodies["root/.ssh/authorized_keys"] = (0o600, public)
    directories = {"config", "run"} | {str(p) for name in bodies for p in Path(name).parents if p != Path(".")}
    assert allowed == set(bodies) | directories
    for name in directories:
        assert files[name].mode == stat.S_IFDIR | 0o700 and not files[name].size
    for name, (mode, body) in bodies.items():
        item = files[name]
        assert item.mode == stat.S_IFREG | mode and item.content() == body
        at = item.data_at
        changed = item.encoded[:at] + bytes([body[0] ^ 1]) + item.encoded[at + 1:]
        reject(verify, files | {name: item._replace(encoded=changed)}, session)
    for name in ("etc", "root/.ssh/authorized_keys", "bin/dropbear"):
        item = files[name]
        reject(verify, {k: v for k, v in files.items() if k != name}, session)
        reject(verify, files | {name: item._replace(mode=item.mode | 4)}, session)
        for offset in (22, 30):
            changed = item.encoded[:offset] + b"00000001" + item.encoded[offset + 8:]
            reject(verify, files | {name: item._replace(encoded=changed)}, session)
        if name in bodies:
            reject(verify, files | {name: item._replace(links=2)}, session)

    entries = rndis["entries"]
    for body in (b"", public * 2, public.removeprefix(b"restrict "), public.rstrip(), b"x" * 513):
        auth.write_bytes(body)
        reject(entries, session)
    auth.write_bytes(public)
    auth.chmod(0o644)
    reject(entries, session)
    auth.chmod(0o600)
    link = session / "link"
    link.hardlink_to(auth)
    reject(entries, session)
    auth.unlink()
    auth.symlink_to(link)
    reject(entries, session)
    auth.unlink()
    link.rename(auth)
    (session / "shells").write_bytes(b"/bin/sh\n")
    reject(entries, session)
    (session / "shells").write_bytes(account["shells"])
    session.chmod(0o755)
    reject(entries, session)
    session.chmod(0o700)
    (build / ".git").touch()
    reject(entries, session)
    reject(rndis["programs"], build)

print("Verified the RNDIS archive, Dropbear and four ARM64 libraries using a synthetic public key.")
