# SPDX-License-Identifier: GPL-2.0-only
"""Prepare private Shiba Wi-Fi inputs on the host from an audited factory release."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import stat
import subprocess
import tempfile
from types import SimpleNamespace
import zipfile


STOCK = runpy.run_path(str(Path(__file__).with_name("shiba-stock-boot-audit.py")))
RELEASE = "2026121001"
# This selection is specific to a tested SKU. The chip-level CLM presence
# check precedes the separate download of the regional CLM file.
VARIANTS = {
    "4398-d0-na": {
        "fw_bcmdhd.bin_4398_d0": 2118954,
        "bcmdhd.cal_NA": 22539,
        "bcmdhd_clm.blob_4398_d0": 22984,
        "bcmdhd_clm.blob_NA": 22936,
        "bcmdhd_txcap.blob_4398_d0": 2486,
    },
}


def check_destination(output):
    parent = output.parent
    if (not output.is_absolute() or output.name in ("", ".", "..") or
            parent.resolve(strict=True) != parent or os.path.lexists(output)):
        raise ValueError("Use a new absolute directory without symlinks")
    info = parent.stat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or
            stat.S_IMODE(info.st_mode) != 0o700):
        raise ValueError("Output parent must be owned by you with mode 0700")
    if ("NIX_BUILD_TOP" in os.environ or output.is_relative_to("/nix") or
            output.is_relative_to(os.environ.get("NIX_STORE_DIR", "/nix/store"))):
        raise ValueError("Keep firmware outside Nix builds and the store")
    for folder in (parent, *parent.parents):
        if (any(os.path.lexists(folder / name) for name in (".git", ".hg", ".svn", ".jj")) or
                ((folder / "HEAD").exists() and (folder / "objects").is_dir())):
            raise ValueError("Keep firmware outside repositories")


def debugfs(image, command):
    return subprocess.run(["debugfs", "-R", command, image], check=True,
                          capture_output=True).stdout


def read_files(image, files):
    # debugfs may exit successfully even when a file does not exist.
    listing = debugfs(image, "ls -p /firmware").decode("ascii").splitlines()
    result = {}
    for name, size in files.items():
        entries = [line for line in listing if f"/{name}/" in line]
        if len(entries) != 1 or not re.fullmatch(
                rf"/[1-9][0-9]*/100644/0/0/{re.escape(name)}/{size}/", entries[0]):
            raise ValueError("Missing, ambiguous or unexpected firmware entry")
        data = debugfs(image, "cat /firmware/" + name)
        if len(data) != size:
            raise ValueError("Unexpected firmware read size")
        result[name] = data
    return result


def prepare(factory, audit, variant, output):
    check_destination(output)
    files = VARIANTS[variant]
    if audit["release"] != RELEASE:
        raise ValueError("Unsupported factory release")
    with factory.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != audit["factory_sha256"]:
            raise ValueError("Factory archive differs from the trusted audit")
    options = SimpleNamespace(factory=factory, signature=None, candidate_dir=None,
                              device_tree=None, expected_vbmeta_digest=audit["vbmeta"]["sha256"])
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        work = Path(scratch)
        # Keep subprocess scratch files private too.
        previous = os.environ.get("TMPDIR")
        os.environ["TMPDIR"] = scratch
        try:
            verified = STOCK["audit"](options, work)
        finally:
            if previous is None:
                del os.environ["TMPDIR"]
            else:
                os.environ["TMPDIR"] = previous
        for key in ("release", "factory_sha256", "vbmeta", "verified_partitions"):
            if verified[key] != audit[key]:
                raise ValueError("Factory verification differs from the trusted audit")
        payload = read_files(work / "vendor.img", files)

    check_destination(output)
    output.mkdir(mode=0o700)
    created = []
    try:
        for name, data in payload.items():
            path = output / name
            with path.open("xb") as stream:
                created.append(path)
                os.fchmod(stream.fileno(), 0o400)
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            if path.read_bytes() != data:
                raise ValueError("Firmware readback failed")
    except BaseException:
        for path in created:
            path.unlink()
        output.rmdir()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--factory", type=Path, required=True, help="signed ZIP with adjacent .sig")
    parser.add_argument("--audit", type=Path, required=True, help="trusted stock boot audit JSON")
    parser.add_argument("--variant", choices=VARIANTS, required=True)
    parser.add_argument("--output", type=Path, required=True, help="new private directory")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        prepare(args.factory, json.loads(args.audit.read_text()), args.variant, args.output)
    except (OSError, ValueError, TypeError, KeyError, subprocess.CalledProcessError,
            zipfile.BadZipFile) as exc:
        # Neither archive contents nor diagnostics from child tools belong on stdout.
        parser.exit(1, f"Private Wi-Fi preparation failed ({type(exc).__name__})\n")
    print("Verified factory release and five private Wi-Fi files.")


if __name__ == "__main__":
    main()
