#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Challenge the RAM preflight checker with edits to a private serial capture."""

import argparse
from pathlib import Path
import runpy


def check(capture):
    report = runpy.run_path(str(Path(__file__).with_name("ram-sleep.py")))["report"]
    result = report(capture)
    if result.get("wlan_client_releases") != 2 or result.get("wlan_client_attaches") != 2:
        raise ValueError("Expected two verified DHD preflights")
    lines = capture.splitlines(keepends=True)
    # A complete capture also contains normal station activation on B.
    first, last = [i for i, line in enumerate(lines) if line.startswith(b"Linux version ")]
    indices = [i for i in range(first, last) if lines[i].startswith(
        (b"shiba wlan: ", b"shiba-ram-init: attach cycle="))]
    if len(indices) != 14:
        raise ValueError("Expected two sets of seven attachment records")

    def reject(modified):
        try:
            report(b"".join(modified))
        except ValueError:
            return
        raise AssertionError("Accepted an invalid DHD sequence")

    count = 0
    for i in indices:
        line = lines[i]
        changes = [b"", line * 2, line + b"shiba wlan: starting firmware\n",
                   line + b"shiba wlan: activation complete\n",
                   line + b"shiba wlan: preflight IRQ or command readback failed\n"]
        if b"attach cycle=" in line:
            changes += [line.replace(b"released=1", b"released=0"),
                        line.replace(b"master=0", b"master=1"),
                        line.replace(b"cycle=", b"cycle=1")]
        for changed in changes:
            reject(lines[:i] + [changed] + lines[i+1:])
            count += 1
    for i, j in zip(indices, indices[1:]):
        changed = lines.copy()
        changed[i], changed[j] = lines[j], lines[i]
        reject(changed)
        count += 1
    reject(lines[:indices[-1]] + [lines[indices[6]]] + lines[indices[-1]+1:])
    print(f"Rejected {count + 1} damaged DHD captures")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    check(parser.parse_args().capture.read_bytes())
