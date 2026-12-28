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
PATHS = Path("/proc/shiba_skb_path")
COUNT = rb"(0|[1-9][0-9]{0,19})"
COUNTERS = rb"direct=" + COUNT + rb" empty=" + COUNT + rb" fallback=" + COUNT
CLEAN_ROW = COUNTERS + rb" other=0 miss=0 bad=0\n"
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

    try:
        PATHS.lstat()
    except FileNotFoundError:
        pass
    else:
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


def payload(sequence):
    block = sequence.to_bytes(4, "big") + PATTERN
    return (block * (SIZE // len(block) + 1))[:SIZE]


def transfer(sender, receiver, start, depth=1):
    # Queue the entire group before freeing any of its socket buffers.
    for sequence in range(start, start + depth):
        if sender.sendmsg([payload(sequence)]) != SIZE:
            raise RuntimeError(f"short send at message {sequence}")
    for sequence in range(start, start + depth):
        received = bytearray()
        while len(received) < SIZE:
            chunk = receiver.recv(SIZE - len(received))
            if not chunk:
                raise RuntimeError(f"early EOF at message {sequence}")
            received.extend(chunk)
        if received != payload(sequence):
            raise RuntimeError(f"data mismatch at message {sequence}")


def workload(depth=1):
    left, right = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    with left, right:
        # With queued messages the same thread must also drain the socket.
        left.settimeout(2 if depth == 1 else 0)
        right.settimeout(2 if depth == 1 else 0)
        for i in range(0, ROUNDS, depth):
            transfer(left, right, 2 * i, depth)
            transfer(right, left, 2 * i + depth, depth)


def counts(pattern, raw):
    match = re.fullmatch(pattern, raw)
    if not match:
        raise ValueError
    values = tuple(map(int, match.groups()))
    if any(n >= 2**64 for n in values):
        raise ValueError
    return values


def snapshot(fd):
    values = counts(b"all " + CLEAN_ROW + b"task " + CLEAN_ROW, os.read(fd, 512))
    return values[:3], values[3:]


def checked_paths(raw):
    # Both ends require one classified allocation per send. Other tasks can
    # allocate in the same interval, so the global deltas are lower bounded.
    pattern = b"before " + COUNTERS + b"\nall " + COUNTERS + b"\ntask " + COUNTERS + b"\n"
    values = counts(pattern, raw)
    before, after, task = values[:3], values[3:6], values[6:]
    if sum(task) != 2 * ROUNDS or any(b - a < n for a, b, n in zip(before, after, task)):
        raise ValueError
    names = ("direct", "empty", "fallback", "all_direct", "all_empty", "all_fallback")
    return dict(zip(names, task + after))


def measured_workload(burst):
    # The kernel binds the counter to the opening task for this descriptor.
    fd = os.open(PATHS, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        before, initial = snapshot(fd)
        if any(initial):
            raise ValueError
        if burst:
            workload(32)
        else:
            workload()
        if os.lseek(fd, 0, os.SEEK_SET) != 0:
            raise ValueError
        after, task = snapshot(fd)
    finally:
        os.close(fd)
    report = "".join(f"{name} direct={d} empty={e} fallback={f}\n"
                     for name, (d, e, f) in (("before", before), ("all", after), ("task", task)))
    checked_paths(report.encode("ascii"))
    return report


def main(args):
    if args not in ([], ["--control"], ["--control", "--burst"]):
        return 1
    control = bool(args)
    burst = "--burst" in args
    try:
        taint = checkpoint(control)
        if control:
            report = measured_workload(burst)
        else:
            workload()
            report = ""
        checkpoint(control, taint)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        # Never relay kernel output or details from the running system.
        return 1
    prefix = "AF_UNIX depth=32" if burst else "AF_UNIX"
    print(f"{prefix} rounds={ROUNDS} sendmsg={2 * ROUNDS} bytes={2 * ROUNDS * SIZE}\n{report}", end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
