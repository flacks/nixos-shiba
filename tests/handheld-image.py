#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the v2 packer with real inputs, without attaching a phone."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

if len(sys.argv) != 6:
    sys.exit(f"usage: {sys.argv[0]} KERNEL INITRD DTB REVIEWED_LAYOUT PUBLIC_KEY")

kernel, ramdisk, dtb, layout, key = map(Path, sys.argv[1:])
packer = Path(__file__).resolve().parents[1] / "tools/shiba-handheld.py"


def pack(dest, expected=None, **inputs):
    parts = dict(kernel=kernel, ramdisk=ramdisk, dtb=dtb, layout=layout, public_key=key,
                 output=dest)
    parts.update(inputs)
    cmd = [sys.executable, "-B", str(packer)]
    for name, path in parts.items():
        cmd.extend(["--" + name.replace("_", "-"), str(path)])
    result = subprocess.run(cmd, text=True, capture_output=True)
    if expected is None:
        if result.returncode:
            sys.exit(result.stderr)
    elif not result.returncode or expected not in result.stderr:
        sys.exit(f"Expected rejection for {expected!r}, got {result.stderr}")
    elif expected != "FileExistsError" and dest.exists():
        sys.exit("Rejected input produced an image")


with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    bad = work / "invalid"
    dest = work / "boot.img"
    bad.write_text("0" * 64 + "\n")
    pack(dest, "Physical-root policy mismatch", layout=bad)
    pack(dest, "SSH public key mismatch", public_key=bad)
    pack(dest, "merged Shiba DTB", dtb=bad)
    altered = work / "kernel"
    altered.mkdir()
    shutil.copyfile(kernel / "kernelrelease", altered / "kernelrelease")
    shutil.copyfile(bad, altered / "config")
    pack(dest, "Unexpected kernel profile", kernel=altered)
    shutil.copyfile(kernel / "config", altered / "config")
    shutil.copyfile(kernel / "Image", altered / "Image")
    with (altered / "Image").open("ab") as f:
        f.write(b"x")
    pack(dest, "kernel image", kernel=altered)
    pack(dest)
    if (dest.stat().st_mode & 0o777) != 0o600:
        sys.exit("Wrong output mode")
    dest.write_bytes(b"preserve")
    pack(dest, "FileExistsError")
    if dest.read_bytes() != b"preserve":
        sys.exit("Existing output was replaced")
print("Verified handheld image, five input mismatches and no-clobber output")
