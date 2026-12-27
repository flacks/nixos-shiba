#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Challenge the RAM DHD checker with edits to a private serial capture."""

import argparse
from pathlib import Path
import runpy


def check(capture):
    report = runpy.run_path(str(Path(__file__).with_name("ram-sleep.py")))["report"]
    result = report(capture)
    if result.get("wlan_client_releases") != 2 or result.get("wlan_client_attaches") != 2:
        raise ValueError("Expected two verified DHD attachments and releases")
    lines = capture.splitlines(keepends=True)
    # A complete capture also contains normal station activation on B.
    first, last = [i for i, line in enumerate(lines) if line.startswith(b"Linux version ")]
    station = b"-shiba-ram-sleep12 " in lines[first]
    radio = b"-shiba-ram-sleep11 " in lines[first] or station
    for key, count in (("wlan_associations", 2), ("wlan_disconnects", 2), ("wlan_udp_echoes", 16)):
        if result.get(key) != (count if station else None):
            raise ValueError(f"Unexpected {key} count")
    for key in ("wlan_firmware_cycles", "wlan_irq_cycles", "wlan_dma_drains"):
        if result.get(key) != (2 if radio else None):
            raise ValueError(f"Unexpected {key} count")
    indices = [i for i in range(first, last) if lines[i].startswith(
        (b"shiba wlan: ", b"shiba-ram-init: attach cycle=", b"shiba-ram-init: radio cycle=",
         b"shiba-ram-init: station cycle="))
        or b"13120000.pcie: radio cycle=" in lines[i]]
    width = 8 if station else 7
    if len(indices) != 2 * width:
        raise ValueError("Expected two sets of DHD events")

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
        if b"cycle=" in line:
            changes.append(line.replace(b"cycle=", b"cycle=1"))
            for name in (b"released", b"master", b"down", b"irq", b"drained", b"restored",
                         b"associated", b"disconnected"):
                if name + b"=" in line:
                    before, after = (b"0", b"1") if name == b"master" else (b"1", b"0")
                    changes.append(line.replace(name + b"=" + before, name + b"=" + after))
        if b"echoes=" in line:
            changes.append(line.replace(b"echoes=8", b"echoes=7"))
        if radio:
            changes += [line + b"shiba wlan: preflight bus attached\n",
                        line + b"WLAN pinned until reboot: idle=1 drained=0 reset=0\n",
                        line + b"DMA: fault\n"]
        if station and b"echoes=" in line:
            changes += [line + b"station stop failed stage=bridge-close error=-5\n",
                        line + b"shiba-wlan-pcie: station link stop failed stage=eq error=-5\n",
                        line + b"shiba-wlan-pcie: station runtime restore failed offset=4 changed=1\n",
                        line + b"shiba-wlan-pcie: station config verification failed bus=1 offset=4\n"]
        for changed in changes:
            reject(lines[:i] + [changed] + lines[i+1:])
            count += 1
    for i, j in zip(indices, indices[1:]):
        changed = lines.copy()
        changed[i], changed[j] = lines[j], lines[i]
        reject(changed)
        count += 1
    if radio:
        for i in (indices[width - 1], indices[-1]):
            stopped = next(j for j in range(i - 1, first, -1) if b"MSI receiver stopped" in lines[j])
            # The host can report a clean drain only after receiver teardown.
            changed = lines.copy()
            changed[stopped], changed[i] = lines[i], lines[stopped]
            reject(changed)
            count += 1
    reject(lines[:indices[-1]] + [lines[indices[width - 1]]] + lines[indices[-1]+1:])
    print(f"Rejected {count + 1} damaged DHD captures")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    check(parser.parse_args().capture.read_bytes())
