# SPDX-License-Identifier: GPL-2.0-only
"""Check a private channel 1 power trace. Never print unrelated serial data."""
from typing import NamedTuple
import re
import sys


class Event(NamedTuple):
    ns: int
    op: str
    value: int


def read_events(lines):
    events = []
    mappings = set()
    armed = stopped = False
    for line in lines:
        if b"shiba-power " not in line:
            continue
        row = line.partition(b"shiba-power ")[2].rstrip(b"\r\n")
        if stopped:
            raise ValueError("Record after stop")
        if row == b"armed" and not armed:
            armed = True
            continue
        if match := re.fullmatch(rb"mapped ([GSPE])", row):
            win = match[1].decode()
            if win in mappings:
                raise ValueError("Repeated mapping")
            mappings.add(win)
            continue
        if not armed:
            raise ValueError("Missing arm marker")
        if match := re.fullmatch(rb"stopped sent=(\d+) count=(\d+)", row):
            if int(match[1]) != len(events) or int(match[2]) != len(events):
                raise ValueError("Incomplete buffer")
            stopped = True
            continue
        match = re.fullmatch(rb"(\d{3}) (\d+) ([GSPE][RW]) ([a-f0-9]{4}) ([a-f0-9]{8})", row)
        if not match or len(events) >= 384 or int(match[1]) != len(events):
            raise ValueError(f"Missing or malformed event {len(events)}")
        ns, op, value = int(match[2]), (match[3] + match[4]).decode(), int(match[5], 16)
        if op[0] not in mappings or not ns or (events and ns < events[-1].ns):
            raise ValueError(f"Invalid mapping or time at event {len(events)}")
        if op in ("GR0004", "GW0004"):
            valid = not value & ~0x33
        elif op in ("GR0000", "GW0000", "GW0008", "GW000c"):
            valid = not value & ~0xff00ff
        else:
            valid = value in {
                "SW4000": (0x14, 0x15), "PW032c": (0, 3), "PW000c": (10,),
                "EW0054": (0, 1), "EW03a4": (13, 15), "EW1078": (1,),
            }.get(op, ())
        if not valid:
            raise ValueError(f"Unexpected register or value at event {len(events)}")
        events.append(Event(ns, op, value))
    if not stopped or mappings != set("GSPE") or not events:
        raise ValueError("Incomplete capture")
    return events


def timeline(events):
    """Keep controller writes and changes to the selected outputs and mux."""
    mux = pins = 0
    for index, event in enumerate(events):
        ns, op, value = event
        if op in ("GR0000", "GW0000"):
            if op[1] == "R" and value != mux:
                raise ValueError(f"Unexplained mux change at event {index}")
            if value != mux:
                yield f"mux={value:x}", index, ns
                mux = value
        elif op in ("GR0004", "GW0004"):
            # CLKREQ is an input or muxed to PCIe. A DAT write does not drive it.
            outputs = value & 0x11
            if outputs != pins:
                if op[1] != "W" or (mux & 0xf000f) != 0x10001:
                    raise ValueError(f"Unexplained output change at event {index}")
                yield f"pins={outputs:x}", index, ns
                pins = outputs
        elif not op.startswith("G"):
            yield f"{op}={value:x}", index, ns


START = ("SW4000=15 PW032c=3 EW03a4=f EW03a4=d EW03a4=f PW032c=0 "
         "EW1078=1 PW032c=0 pins=11 EW1078=1 EW0054=1").split()
DOWN = "pins=10 SW4000=14 EW0054=0 EW03a4=d EW03a4=f PW000c=a".split()


def analyze(events):
    changes = list(timeline(events))
    cursor = 0
    restored = []

    def expect(words):
        nonlocal cursor
        start = cursor
        for word in words:
            if cursor == len(changes) or changes[cursor][0] != word:
                raise ValueError(f"Expected {word} at transition {cursor}")
            cursor += 1
        return [t for _, _, t in changes[start:cursor]]

    wl_low, reset_low, _, enable, mux = expect(
        ["mux=10000", "mux=10001", "PW000c=a", "pins=10", "mux=10021"])
    starts, stops = [], []
    first = expect(START)
    starts.append(first)
    down = expect(DOWN)
    stops.append(down)
    off, restart = expect(["pins=0", "pins=10"])
    starts.append(expect(START))
    while cursor < len(changes):
        phase = DOWN if len(starts) > len(stops) else START
        # Pin state reapplication can precede another PHY power-down.
        # Require the six stock bank accesses, with both output levels held.
        if phase is START and changes[cursor][0] == "PW000c=a":
            index = changes[cursor][1]
            block = [(e.op, e.value) for e in events[index - 6:index]]
            if block != [("GR0000", 0x10021), ("GR0004", 0x10), ("GW0000", 0x10021),
                         ("GW0004", 0x10), ("GW0008", 0x100031), ("GW000c", 0x33)]:
                raise ValueError("Unexpected extra shutdown")
            restored.append(index)
            cursor += 1
        if len(changes) - cursor < len(phase):
            raise ValueError("Partial cycle")
        (starts if phase is START else stops).append(expect(phase))
    releases = [index for token, index, _ in changes if token == "pins=11"]
    for index in releases:
        if events[index - 1][1:] != ("GR0004", 0x10):
            raise ValueError("Expected CLKREQ bit clear and PERST low before release")
    return wl_low, reset_low, enable, mux, off, restart, starts, stops, restored


def report(events):
    wl_low, reset_low, enable, mux, off, restart, starts, stops, restored = analyze(events)
    print(f"{len(events)} records, {len(starts)} starts, {len(stops)} shutdowns")
    if len(events) == 384:
        print("Buffer full. Results cover only the captured prefix.")
    print(f"WL_REG_ON output-low to PERST output-low {(reset_low - wl_low) / 1e3:.3f} us")
    print(f"First enable to CLKREQ mux {(mux - enable) / 1e6:.3f} ms")
    for n, start in enumerate((enable, restart)):
        print(f"Enable {n + 1} to clock request {(starts[n][0] - start) / 1e6:.3f} ms,"
              f" to PERST high {(starts[n][8] - start) / 1e6:.3f} ms")
    print(f"First PERST low to disable {(off - stops[0][0]) / 1e6:.3f} ms,"
          f" disable to next enable {(restart - off) / 1e6:.3f} ms")
    for name, values in (
        ("Clock request to PERST high", [s[8] - s[0] for s in starts]),
        ("PERST high to LTSSM enable", [s[-1] - s[8] for s in starts]),
        ("PERST low to PHY power-down", [s[-1] - s[0] for s in stops]),
    ):
        print(f"{name} {min(values) / 1e6:.3f}–{max(values) / 1e6:.3f} ms")
    print("Power-down after pin restoration at indices", restored)


if __name__ == "__main__":
    report(read_events(sys.stdin.buffer))
