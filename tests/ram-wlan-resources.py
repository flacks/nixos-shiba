#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check the resource sequence in a private profile 9 trace, entirely in memory."""

from functools import partial
from pathlib import Path
import re
import runpy


def variants(line):
    yield b""
    yield line * 2
    yield line + b"shiba-wlan-dma 0000:01:00.0: masked vector preflight failed (-5)\n"
    yield line.replace(b"master=0", b"master=1")
    if b"preflight mask=" in line:
        for field in (b"mask", b"ram", b"coherent", b"tx", b"rx", b"sync", b"restored"):
            yield re.sub(field + rb"=\d+", field + b"=0", line)
        for field in (b"ram", b"coherent", b"tx", b"rx"):
            yield re.sub(field + rb"=\d+", field + b"=37", line)
    elif b"MSI preflight " in line:
        for field in (b"virq", b"vectors", b"masked", b"freed", b"restored"):
            yield re.sub(field + rb"=\d+", field + b"=0", line)
        yield re.sub(rb"virq=\d+", b"virq=2147483648", line)
        yield line.replace(b"hwirq=0", b"hwirq=1")
    else:
        yield line.replace(b"unbound=1", b"unbound=0")
        yield re.sub(rb"cycle=\d+", b"cycle=3", line)


checker = runpy.run_path(str(Path(__file__).with_name("ram-sleep.py")))


def check(capture, installed_release=checker["INSTALLED_RELEASES"][0]):
    report = partial(checker["report"], installed_release=installed_release)
    if report(capture).get("wlan_resource_unbinds") != 2:
        raise ValueError("Expected a successful profile 9 capture")
    lines = capture.splitlines(keepends=True)
    indices = [i for i, line in enumerate(lines) if line.startswith(
        (b"shiba-wlan-dma ", b"shiba-ram-init: resources cycle="))]
    if len(indices) != 6:
        raise ValueError("Expected two sets of three resource records")

    def reject(modified):
        try:
            report(b"".join(modified))
        except ValueError:
            return
        raise AssertionError("Accepted a corrupt resource sequence")

    count = 0
    for i in indices:
        for changed in variants(lines[i]):
            reject(lines[:i] + [changed] + lines[i + 1:])
            count += 1
    for i, j in zip(indices, indices[1:]):
        changed = lines.copy()
        changed[i], changed[j] = lines[j], lines[i]
        reject(changed)
        count += 1
    print(f"Rejected {count} damaged resource traces")


if __name__ == "__main__":
    args = checker["capture_parser"](__doc__).parse_args()
    check(args.capture.read_bytes(), args.installed_release)
