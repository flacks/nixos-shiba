#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the v2 or embedded v4 packer without attaching a phone."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

maintenance = sys.argv[1:2] == ["--maintenance"]
v4 = maintenance or sys.argv[1:2] == ["--v4"]
if len(sys.argv) != (7 if v4 else 6):
    sys.exit(f"usage: {sys.argv[0]} [--v4|--maintenance] KERNEL INITRD DTB_OR_AUDIT REVIEWED_LAYOUT PUBLIC_KEY")

kernel, ramdisk, board, layout, key = map(Path, sys.argv[-5:])
packer = Path(__file__).resolve().parents[1] / "tools/shiba-handheld.py"


def pack(dest, expected=None, *, use_maintenance=maintenance, **inputs):
    parts = dict(kernel=kernel, ramdisk=ramdisk, layout=layout, public_key=key,
                 output=dest)
    parts["v4_audit" if v4 else "dtb"] = board
    parts.update(inputs)
    cmd = [sys.executable, "-B", str(packer)]
    if use_maintenance:
        cmd.append("--maintenance")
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
    if v4:
        pack(dest, "Unexpected v4 settings", use_maintenance=not maintenance)
        altered_audit = json.loads(board.read_bytes())
        altered_audit["device_tree"]["overlay_index"] = 0
        bad.write_text(json.dumps(altered_audit))
        pack(dest, "Unexpected v4 factory", v4_audit=bad)
    else:
        pack(dest, "merged Shiba DTB", dtb=bad)
    altered = work / "kernel"
    altered.mkdir()
    shutil.copyfile(kernel / "kernelrelease", altered / "kernelrelease")
    if v4:
        for name in ["base.config", "Image.sha256", "System.map"]:
            shutil.copyfile(kernel / name, altered / name)
        config = (kernel / "config").read_text()
        (altered / "config").write_text(config.replace("CONFIG_INITRAMFS_FORCE=y", ""))
        pack(dest, "Unexpected v4 settings", kernel=altered)
    else:
        shutil.copyfile(bad, altered / "config")
        pack(dest, "Unexpected kernel profile", kernel=altered)
    shutil.copyfile(kernel / "config", altered / "config")
    shutil.copyfile(kernel / "Image", altered / "Image")
    with (altered / "Image").open("ab") as f:
        f.write(b"x")
    pack(dest, "kernel image", kernel=altered)
    if v4:
        shutil.copyfile(kernel / "Image", altered / "Image")
        symbols = (kernel / "System.map").read_text().splitlines()
        base = next(s.split()[0] for s in symbols if s.endswith(" _text"))
        symbols.append(f"{base} D __initramfs_start")
        (altered / "System.map").write_text("\n".join(symbols) + "\n")
        pack(dest, "Embedded initrd mismatch", kernel=altered)
    pack(dest)
    if (dest.stat().st_mode & 0o777) != 0o600:
        sys.exit("Wrong output mode")
    dest.write_bytes(b"preserve")
    pack(dest, "FileExistsError")
    if dest.read_bytes() != b"preserve":
        sys.exit("Existing output was replaced")
print("Verified handheld image, rejected mismatched inputs and preserved existing output")
