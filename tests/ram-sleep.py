#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check one private RAM sleep capture. Only emit measurements, never UART lines."""

import argparse
import json
from pathlib import Path
import re


def require(ok, message):
    if not ok:
        raise ValueError(message)


def report(capture):
    lines = capture.decode(errors="replace").splitlines()
    boots = [i for i, line in enumerate(lines) if line.startswith("Linux version ")]
    require(len(boots) == 2 and lines[boots[0]].startswith("Linux version 7.3.0-rc7-shiba-ram-sleep1 ")
            and lines[boots[1]].startswith("Linux version 7.3.0-rc7-shiba-mobile-root1 "),
            "Expected one RAM kernel followed by the installed kernel")
    window = lines[boots[0]:boots[1]]
    require(not any(re.search(r"Kernel panic|Internal error:|WARNING: CPU:|Oops:|"
                              r"shiba-wdt-handoff: (?:expired|stopped|refused)", line)
                    for line in window), "Unexpected kernel or watchdog event")
    feeds = [line for line in window if line.startswith("shiba-wdt-handoff: feed=")]
    require(len(feeds) >= 4, "Missing watchdog observations")
    for n, line in enumerate(feeds, 1):
        require(line.startswith(f"shiba-wdt-handoff: feed={n} "), "Watchdog sequence changed")
    events = iter(line for line in window if line.startswith(
        ("shiba-ram-", "PM: suspend entry", "PM: suspend debug:", "PM: suspend exit", "reboot:")))

    def expect(line):
        require(next(events, None) == line, "Missing or out-of-order suspend event")

    expect("shiba-ram-init: start")
    elapsed, timers = [], []
    for step, mode in enumerate(("freezer", "devices", "platform", "none", "none", "none"), 1):
        expect(f"shiba-ram-init: step={step} test={mode}")
        expect("PM: suspend entry (s2idle)")
        if step <= 3:
            expect("PM: suspend debug: Waiting for 5 second(s).")
        else:
            wake = re.fullmatch(rf"shiba-ram-sleep: attempt={step-3} entered=1 "
                                rf"elapsed_ms=(\d+) wakes={step-3}", next(events, ""))
            require(wake and 1900 <= int(wake[1]) < 2500, "Missing or invalid idle wake")
            timers.append(int(wake[1]))
        expect("PM: suspend exit")
        duration = re.fullmatch(rf"shiba-ram-init: step={step} elapsed_ms=(\d+)", next(events, ""))
        require(duration and (4500 if step <= 3 else timers[-1]) <= int(duration[1]) <= 8500,
                "Invalid suspend round trip")
        elapsed.append(int(duration[1]))
    expect("shiba-ram-init: result=pass")
    expect("reboot: Restarting system")
    require(next(events, None) is None, "Unexpected trailing event")
    return {"watchdog_feeds": len(feeds), "controls_ms": elapsed[:3],
            "timer_ms": timers, "round_trip_ms": elapsed[3:]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    args = parser.parse_args()
    print(json.dumps(report(args.capture.read_bytes())))
