#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Time observed AP and serial events on the echo host without saving identities."""

import argparse
import json
from pathlib import Path
import re
import time


def require(condition, message):
    if not condition:
        raise ValueError(message)


def events(stream, serial):
    while True:
        pos = stream.tell()
        line = stream.readline(8192)
        require(len(line) < 8192, "Unexpectedly long record")
        if not line.endswith(b"\n"):
            stream.seek(pos)
            return
        if serial:
            match = re.match(rb"shiba wlan: depart cycle=([1-8]) ", line)
            if match:
                yield "driver", int(match[1])
        else:
            fields = line.split()
            if len(fields) < 2:
                continue
            event = fields[1]
            require(event not in (b"AP-DISABLED", b"CTRL-EVENT-TERMINATING"),
                    "AP stopped during observation")
            if event in (b"AP-STA-CONNECTED", b"AP-STA-DISCONNECTED"):
                yield ("join" if event == b"AP-STA-CONNECTED" else "leave"), None


def watch(ap, uart):
    # Start before reboot, on fresh logs. Observe through ten seconds after
    # the final teardown even when the last departure never arrives.
    counts = dict(join=0, leave=0, driver=0)
    previous = time.monotonic_ns()
    deadline = previous + 300_000_000_000
    finish = None
    gap = 0
    while True:
        now = time.monotonic_ns()
        require(now < deadline, "Incomplete departure observation")
        gap = max(gap, now - previous)
        previous = now
        for stream, serial in ((ap, False), (uart, True)):
            for kind, cycle in events(stream, serial):
                counts[kind] += 1
                index = counts[kind]
                require(index <= 8 and cycle in (None, index), "Unexpected event count")
                print(kind, index, time.monotonic_ns(), flush=True)
                if kind == "driver" and index == 8:
                    finish = now + 10_000_000_000
        if finish and now >= finish:
            print("end", gap, now)
            return
        time.sleep(0.005)


def correlate(observations, replies, report):
    rows = report["departures"]
    require(len(rows) == 8 and report["wlan_udp_echoes"] == 64, "Incomplete serial report")
    data = {key: [] for key in ("join", "leave", "driver", "echo")}
    records = observations.splitlines()
    require(records, "Empty departure observation")
    kind, gap, end = records.pop().split()
    require(kind == "end" and 0 < int(gap) <= 100_000_000, "Incomplete or stalled observer")
    last = 0
    for line in records + ["echo " + row for row in replies.splitlines()]:
        kind, number, stamp = line.split()
        stamp = int(stamp)
        require(kind in data and len(data[kind]) + 1 == int(number) <= 8, "Invalid cycle")
        if kind != "echo":
            require(last <= stamp <= int(end), "Event clock discontinuity")
            last = stamp
        data[kind].append(stamp)
    require([len(data[k]) for k in ("join", "driver", "echo")] == [8] * 3 and
            len(data["leave"]) in (7, 8), "Incomplete station history")
    require(int(end) - data["driver"][-1] >= 9_900_000_000,
            "Short observation window")
    samples = []
    for i, row in enumerate(rows):
        join, echo, driver = (data[k][i] for k in ("join", "echo", "driver"))
        leave = data["leave"][i] if i < len(data["leave"]) else None
        limit = data["join"][i+1] if i < 7 else int(end)
        require(row["cycle"] == i + 1 and 0 < join < echo < driver < limit and
                (leave is None or echo <= leave <= limit), "Mismatched AP, reply and driver cycles")
        # UART reception trails the printk. Subtract only elapsed phone
        # time, never the absolute value of a clock on the other machine.
        def by(key):
            if not row[key]:
                return None
            duration = row["print_us"] - row[key]
            require(0 <= duration <= (driver - echo) // 1000, "Inconsistent phone clock")
            return round(((driver - echo) / 1000 - duration) / 1000, 3)

        joined = row["joined_us"]
        samples.append(dict(cycle=i + 1, event=row["event"], status=row["status"],
                            join_to_call_ms=(row["call_us"] - joined) / 1000 if joined else None,
                            call_by_ms=by("call_us"), firmware_by_ms=by("fw_us"),
                            timeout_by_ms=by("timeout_us"), done_by_ms=by("done_us"),
                            driver_seen_ms=round((driver - echo) / 1e6, 3),
                            ap_left_ms=round((leave - echo) / 1e6, 3) if leave else None,
                            observed_ms=round((limit - echo) / 1e6, 3)))
    return {"max_poll_gap_ms": round(int(gap) / 1e6, 3), "cycles": samples}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--watch", type=Path, nargs=2, metavar=("AP", "UART"))
    action.add_argument("--compare", type=Path, nargs=3, metavar=("OBSERVED", "REPLIES", "REPORT"))
    args = parser.parse_args()
    if args.watch:
        with args.watch[0].open("rb") as ap, args.watch[1].open("rb") as uart:
            watch(ap, uart)
    else:
        observed, replies, report = args.compare
        print(json.dumps(correlate(observed.read_text(), replies.read_text(),
                                   json.loads(report.read_text()))))
