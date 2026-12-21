#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check private Pixel DevInfo reads offline. Never emit or write a replacement."""

import argparse
import hashlib
from pathlib import Path
import stat


def read_snapshot(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_size != 8192:
        raise ValueError("Expected a private, regular 8192-byte snapshot")
    raw = path.read_bytes()
    if len(raw) != 8192:
        raise ValueError("Short or oversized read")
    return raw


def verify(before, again, after=None):
    if len(before) != 8192 or before != again:
        raise ValueError("Need two matching complete reads")
    if before[:8] != b"DEVI\x03\x00\x13\x00":
        raise ValueError("Expected Pixel DevInfo v3.19")
    if (before[48] not in (2, 3) or before[49] != 10
            or before[52] not in (1, 2, 3) or before[53] != 12):
        raise ValueError("Unexpected slot flags or retry counts")
    if after is not None and after != before[:53] + b"\x0e" + before[54:]:
        raise ValueError("Expected only the B success bit to change")
    return hashlib.sha256(before).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("again", type=Path)
    parser.add_argument("--after", type=Path, help="Immediate readback on the same boot")
    args = parser.parse_args()
    if args.before.samefile(args.again):
        parser.error("Use separate captures")
    print(verify(read_snapshot(args.before), read_snapshot(args.again),
                 read_snapshot(args.after) if args.after else None))
