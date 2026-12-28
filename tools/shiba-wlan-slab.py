#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check the Pixel USB test kernel's 2 KiB slab around local stream sends."""

import os
from pathlib import Path
import re
import socket
import subprocess
import sys


ROUNDS = 4096
SIZE = 1500
PATTERN = bytes(range(256))
SLAB = Path("/sys/kernel/slab")
CACHE = SLAB / "kmalloc-2k"
DEBUG = b"slab_debug=F,kmalloc-2k"
FAULT = re.compile(rb"\b(?:BUG[ :]|FIX |WARNING: CPU:|Internal error:|Bad page state|SLUB:? kmalloc-2k\b)")


def check_cache(control):
    args = Path("/proc/cmdline").read_bytes().split()
    # Kernel parameter names accept hyphens in place of underscores.
    flags = [arg for arg in args if arg.partition(b"=")[0].strip(b'"').replace(b"-", b"_")
             in (b"slab_debug", b"slub_debug")]
    if flags != ([] if control else [DEBUG]):
        raise ValueError
    if not control and b"--" in args[:args.index(DEBUG)]:
        raise ValueError
    if (CACHE / "object_size").read_bytes() != b"2048\n":
        raise ValueError
    capacity = (CACHE / "sheaf_capacity").read_bytes()
    if control:
        if not re.fullmatch(rb"[1-9][0-9]*\n", capacity):
            raise ValueError
        try:
            (CACHE / "sanity_checks").read_bytes()
        except FileNotFoundError:
            return
        raise ValueError

    if capacity != b"0\n" or (CACHE / "sanity_checks").read_bytes() != b"1\n":
        raise ValueError
    for attr in ("red_zone", "poison", "store_user", "trace"):
        if (CACHE / attr).read_bytes() != b"0\n":
            raise ValueError
    for neighbor in ("kmalloc-1k", "kmalloc-4k"):
        if (SLAB / neighbor / "sanity_checks").read_bytes() != b"0\n":
            raise ValueError


def check_health(expected):
    result = subprocess.run(["dmesg"], stdin=subprocess.DEVNULL, capture_output=True,
                            check=True, timeout=5)
    if result.stderr or not result.stdout.strip() or FAULT.search(result.stdout):
        raise ValueError
    taint = Path("/proc/sys/kernel/tainted").read_bytes()
    if taint not in (b"0\n", b"4\n") or (expected is not None and taint != expected):
        raise ValueError
    return taint


def checkpoint(control, expected=None):
    check_cache(control)
    taint = check_health(expected)
    if not control:
        # validate_store can report a successful write even after logging a fault.
        fd = os.open(CACHE / "validate", os.O_WRONLY | os.O_NOFOLLOW)
        try:
            if os.write(fd, b"1") != 1:
                raise ValueError
        finally:
            os.close(fd)
        check_health(taint)
    return taint


def transfer(sender, receiver, sequence):
    block = sequence.to_bytes(4, "big") + PATTERN
    payload = (block * (SIZE // len(block) + 1))[:SIZE]
    # Keep each sample to one sendmsg so a short send cannot skew the count.
    if sender.sendmsg([payload]) != SIZE:
        raise RuntimeError(f"short send at message {sequence}")
    received = bytearray()
    while len(received) < SIZE:
        chunk = receiver.recv(SIZE - len(received))
        if not chunk:
            raise RuntimeError(f"early EOF at message {sequence}")
        received.extend(chunk)
    if received != payload:
        raise RuntimeError(f"data mismatch at message {sequence}")


def workload():
    left, right = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    with left, right:
        left.settimeout(2)
        right.settimeout(2)
        for i in range(ROUNDS):
            transfer(left, right, 2 * i)
            transfer(right, left, 2 * i + 1)


def main(args):
    if args not in ([], ["--control"]):
        return 1
    control = bool(args)
    try:
        taint = checkpoint(control)
        workload()
        checkpoint(control, taint)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        # Never relay kernel output or details from the running system.
        return 1
    print(f"AF_UNIX rounds={ROUNDS} sendmsg={2 * ROUNDS} bytes={2 * ROUNDS * SIZE}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
