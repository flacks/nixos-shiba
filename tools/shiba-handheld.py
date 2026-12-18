#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Build the temporary Shiba v2 image. No device access or partition writes."""
import argparse
import hashlib
import json
import lzma
import os
from pathlib import Path
import stat
import subprocess
import tempfile

from shiba_mobile_ramdisk import read_archive


# The v2 fastboot handoff uses the same header metadata as the last successful
# installed-root trial. This is separate from the Android v4 slot images.
HEADER = {
    "--header_version": "2", "--os_version": "17.0.0", "--os_patch_level": "2026-10",
    "--pagesize": "0x00001000", "--base": "0x00000000", "--kernel_offset": "0x10008000",
    "--ramdisk_offset": "0x11000000", "--second_offset": "0x00000000",
    "--tags_offset": "0x10000100", "--dtb_offset": "0x0000000011f00000", "--board": "",
    "--cmdline": (
        "console=ttySAC0,115200n8 console=tty0 console=tty1 fbcon=font:VGA8x16 "
        "printk.devkmsg=on bootloader.pixel.MTE_FORCE_ON earlycon=exynos4210,mmio32,0x10870000 "
        "keep_bootcon clk_ignore_unused pd_ignore_unused regulator_ignore_unused rdinit=/init "
        "panic=0 loglevel=4 lsm=landlock,yama,bpf ignore_loglevel loglevel=8 log_buf_len=1M "
        "shiba_trial=handheld-1"
    ),
}
DTB_SHA256 = "9901f5647597a86db5ef37b0f02763afb94e8b55a3b5dc39ec28670ec6a89389"
CONFIG_SHA256 = "7668b34f605df2bd527f2bdd4152fcb952eaaa9a4af1bc339d38be4ccc426814"
IMAGE_SHA256 = "0389888d6a2d17406d0c9a68ec786eedbc3fcf5244e7f194c6f154395e36fb88"
RELEASE = "7.3.0-rc7-shiba-mobile-root1"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_initrd(ramdisk, layout, key):
    files, _ = read_archive(lzma.decompress(ramdisk.read_bytes(), format=lzma.FORMAT_XZ))

    def target(name):
        link = files[name]
        path = link.content().decode()
        if not stat.S_ISLNK(link.mode) or not path.startswith("/nix/store/") or path[1:] not in files:
            raise ValueError(f"Missing store target for {name}")
        return path[1:]

    for name in ("init", "bin/mobile-luks-open-locked", "bin/mobile-luks-unlock"):
        entry = files[target(name)]
        if not stat.S_ISREG(entry.mode) or not entry.mode & 0o111:
            raise ValueError(f"{name} is not executable")
    quirks = target("etc/libinput/quirks") + "/"
    if not any(name.startswith(quirks) and name.endswith(".quirks") for name in files):
        raise ValueError("Missing libinput quirks")
    actual = files[target("etc/boot/ssh_authorized_keys")].content().strip()
    if not key.startswith(b"ssh-ed25519 ") or b"\n" in key or key != actual:
        raise ValueError("SSH public key mismatch")
    cfg = json.loads(files[target("etc/boot/config")].content())
    if (cfg["stage"] != 1 or cfg["device"]["name"] != "google-shiba"
            or cfg.get("ramRoot", {}).get("enabled") or cfg["luksPasswordInput"] != "gui-or-ssh"
            or cfg["luksUnlockProviders"] or not cfg["ssh"]["enabled"]
            or not cfg["ssh"]["retireWithCgroup"] or not cfg["shibaWatchdog"]["enabled"]):
        raise ValueError("Unexpected unlock, SSH or watchdog configuration")
    policy = cfg["shibaPhysicalRoot"]
    if (not policy["enabled"] or policy["kernelRelease"] != RELEASE
            or len(layout) != 64 or policy["layoutDigest"] != layout):
        raise ValueError("Physical-root policy mismatch")
    root = cfg["luksDevices"]["mobile-root"]
    if (set(cfg["luksDevices"]) != {"mobile-root"} or root["allowDiscards"]
            or root["device"] != "/dev/disk/by-partlabel/nixos-root"):
        raise ValueError("Wrong encrypted root")
    return cfg


def build(kernel, ramdisk, dtb, layout, key, output):
    if digest(dtb) != DTB_SHA256:
        raise ValueError("Expected the qualified merged Shiba DTB")
    if (digest(kernel / "config") != CONFIG_SHA256
            or (kernel / "kernelrelease").read_text().strip() != RELEASE):
        raise ValueError("Unexpected kernel profile")
    check_initrd(ramdisk, layout, key)
    parts = {"--kernel": kernel / "Image", "--ramdisk": ramdisk, "--dtb": dtb}
    if digest(parts["--kernel"]) != IMAGE_SHA256:
        raise ValueError("Unexpected Shiba kernel image")
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        image = Path(directory) / "boot.img"
        args = [arg for pair in (HEADER | parts).items() for arg in pair]
        subprocess.run(["mkbootimg", *args, "--output", image], check=True)
        if image.stat().st_size >= 32 * 1024 * 1024:
            raise ValueError("Image exceeds the temporary boot profile")
        raw = subprocess.check_output(["unpack_bootimg", "--boot_img", image, "--out",
                                       directory, "--format=mkbootimg", "-0"])
        if not raw.endswith(b"\0"):
            raise ValueError("Truncated boot metadata")
        fields = raw[:-1].decode().split("\0")
        if len(fields) != 2 * (len(HEADER) + len(parts)):
            raise ValueError("Unexpected header fields")
        recovered = dict(zip(fields[::2], fields[1::2], strict=True))
        for label, part in parts.items():
            if Path(recovered.pop(label)).read_bytes() != part.read_bytes():
                raise ValueError(f"Changed component {label}")
        if recovered != HEADER:
            raise ValueError("Header round trip failed")
        # Publish only a verified image and never replace an existing output.
        os.chmod(image, 0o600)
        os.link(image, output)
    return {"image": digest(output), "bytes": output.stat().st_size,
            **{name[2:]: digest(path) for name, path in parts.items()}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("kernel", "ramdisk", "dtb", "layout", "public-key", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.kernel, args.ramdisk, args.dtb, args.layout.read_text().strip(),
                           args.public_key.read_bytes().strip(), args.output), indent=2))
