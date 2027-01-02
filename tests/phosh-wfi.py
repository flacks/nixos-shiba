#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Validate Shiba WFI snapshots and report time inside the instrumented idle path.

Only the wait deltas have a measured wall interval. The live architected
counter has an absolute origin and cannot supply an idle percentage.
"""

import argparse
import json
from pathlib import Path
import re

HZ = 24_576_000
CPUS = 9
WAITS = 3
UINT = rb"(0|[1-9][0-9]{0,19})"
ROW = re.compile(
    rb"(live|wait=[1-3]) cpu=([0-8]) ticks=" + UINT + rb" idle=" + UINT +
    rb" entries=" + UINT + rb" active=([01])(?:,([01]))?"
)


def sample(line, cpu, wait):
    tag = f"wait={wait}" if wait else "live"
    match = ROW.fullmatch(line)
    if (not match or match[1] != tag.encode() or int(match[2]) != cpu or
            bool(match[7]) != bool(wait)):
        raise ValueError(f"Expected a complete {tag} record for CPU {cpu}")
    ticks, idle, entries, start = map(int, match.group(3, 4, 5, 6))
    if not 0 < ticks < 1 << 64 or idle > ticks or entries >= 1 << 64:
        raise ValueError(f"Invalid {tag} counters for CPU {cpu}")
    row = {"cpu": cpu, "ticks": ticks, "idle": idle, "entries": entries, "idle_seconds": idle / HZ}
    if not wait:
        if not entries and (idle or start):
            raise ValueError(f"Live WFI time or active state without an entry on CPU {cpu}")
        return dict(row, active=start)

    end = int(match[7])
    if not 17 * HZ <= ticks <= 21 * HZ:
        raise ValueError(f"{tag} duration outside 17–21 seconds on CPU {cpu}")
    # A WFI already in progress can finish partway through the window.
    # If it stays active with no new entry it must span the entire window.
    if not entries and ((not start and (idle or end)) or (start and end and idle != ticks)):
        raise ValueError(f"Inconsistent {tag} WFI boundaries on CPU {cpu}")
    return dict(row, wait=wait, active=[start, end], wall_seconds=ticks / HZ,
                idle_percent=100 * idle / ticks, outside_idle_seconds=(ticks - idle) / HZ)


def check_totals(live, cycles):
    for current in live:
        cpu = current["cpu"]
        idle = outside = entries = active = 0
        for cycle in cycles:
            row = cycle[cpu]
            start, end = row["active"]
            # A transition from inactive to active between waits also needs an entry.
            entries += row["entries"] + int(start and not active)
            active = end
            idle += row["idle"]
            outside += row["ticks"] - row["idle"]
        entries += int(current["active"] and not active)
        if (entries > current["entries"] or idle > current["idle"] or
                outside > current["ticks"] - current["idle"]):
            raise ValueError(f"Live counters cannot cover the waits on CPU {cpu}")


def report(capture, *, cycles=False):
    lines = capture.split(b"\n")
    count = WAITS if cycles else 0
    if len(lines) != 2 + CPUS * (count + 1) or lines[-1] or lines[0] != b"hz=24576000":
        raise ValueError(f"Expected the 24.576 MHz header, nine live samples and {count} complete waits")
    records = iter(lines[1:-1])
    live = [sample(next(records), cpu, 0) for cpu in range(CPUS)]
    history = []
    for wait in range(1, count + 1):
        rows = [sample(next(records), cpu, wait) for cpu in range(CPUS)]
        spans = [row["ticks"] for row in rows]
        if max(spans) - min(spans) > HZ // 20:
            raise ValueError(f"CPU wall times differ by more than 50 ms in wait {wait}")
        history.append(rows)
    check_totals(live, history)
    return {"hz": HZ, "live": live, "cycles": history}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--awake", action="store_true", help="Require live counters only")
    mode.add_argument("--cycles", action="store_true", help="Require live counters and three waits")
    parser.add_argument("capture", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(report(args.capture.read_bytes(), cycles=args.cycles)))
    except ValueError as exc:
        parser.error(str(exc))
    except OSError:
        parser.error("Cannot read capture")
