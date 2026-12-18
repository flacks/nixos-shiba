# SPDX-License-Identifier: GPL-2.0-only
"""Constrain the v4 experiment to the qualified profile plus embedding and display."""
import hashlib
from pathlib import Path
import sys


BASE_CONFIG = "7668b34f605df2bd527f2bdd4152fcb952eaaa9a4af1bc339d38be4ccc426814"


def enabled(raw):
    return dict(line.split("=", 1) for line in raw.decode().splitlines()
                if line.startswith("CONFIG_"))


def verify(base, embedded, *, maintenance=False):
    if hashlib.sha256(base).hexdigest() != BASE_CONFIG:
        raise ValueError("Unexpected handheld base config")
    expected = enabled(base)
    expected.update(
        CONFIG_CMDLINE='"rdinit=/init"',
        CONFIG_CMDLINE_EXTEND="y",
        CONFIG_INITRAMFS_SOURCE='"usr/shiba-handheld.cpio.xz"',
        CONFIG_INITRAMFS_ROOT_UID="0",
        CONFIG_INITRAMFS_ROOT_GID="0",
        CONFIG_INITRAMFS_COMPRESSION_XZ="y",
        CONFIG_INITRAMFS_FORCE="y",
        CONFIG_SHIBA_STOCK_SIMPLEFB="y",
    )
    if maintenance:
        expected["CONFIG_SHIBA_SLOT_CONFIRM"] = "y"
    actual = enabled(embedded)
    if actual != expected:
        raise ValueError("Unexpected v4 settings: " + str(sorted(actual.items() ^ expected.items())))


if __name__ == "__main__":
    if sys.argv[3:] not in ([], ["--maintenance"]):
        raise ValueError("Unexpected profile")
    verify(*(Path(path).read_bytes() for path in sys.argv[1:3]), maintenance=len(sys.argv) == 4)
    print("PASS embedded initramfs and stock-tree display on the handheld profile")
