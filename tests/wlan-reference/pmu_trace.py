# SPDX-License-Identifier: GPL-2.0-only
"""Validate a private Shiba channel 1 PMU capture without printing other serial data."""
import re
import sys

PROBE = "R0204=0 W000c=0 Rc700=10140 Wc700=10140"
START = """
W4000=15 Rc700=10140 Wc700=10141 W000c=0 W032c=3
Rc700=10141 Wc700=10141 Rc700=10141 Wc700=10141 Rc734=0? Rc734=4
"""
LOCK = """
R0a80=0? R0a80=1 R15c0=0? R15c0=10 R140c=0? R140c=80
W032c=0 Wc800=421 W032c=0
"""
DOWN = "R4000=15 W4000=14 R0204=0 W000c=0 Rc700=10141 Wc700=10140"


def read_events(lines):
    rows = [line.partition(b"shiba-clk ")[2].rstrip(b"\r\n")
            for line in lines if b"shiba-clk " in line]
    if (len(rows) != 134 or rows[:2] != [b"armed", b"pmu 3ec8"]
            or sorted(rows[2:5]) != [b"mapped 0", b"mapped 1", b"mapped 2"]
            or rows[-1] != b"stopped count=128"):
        raise ValueError("Expected the PMU profile, three mappings and a complete capture")
    events = []
    for i, row in enumerate(rows[5:-1]):
        if not re.fullmatch(rb"\d{3} [RW] [0-9a-f]{4} [0-9a-f]{8} [0-9a-f]{8} 00000000", row):
            raise ValueError(f"Unexpected fields at event {i}")
        index, op, off, value, pmu, _ = row.split()
        if int(index) != i:
            raise ValueError(f"Missing or out-of-order event {i}")
        if int(pmu, 16) == 0xffffffff:
            raise ValueError(f"Invalid PMU word at event {i}")
        events.append(((op + off).decode(), int(value, 16), int(pmu, 16)))
    return events


def compare(events):
    """Check the stock operations independently of the measured PMU words."""
    words = [f"{op}={value:x}" for op, value, _ in events]
    if words[:4] != PROBE.split():
        raise ValueError("Unexpected initial shutdown")
    cursor = 4
    cycles = []
    while cursor < len(events):
        start = cursor
        select = ("R4004=33 W4004=33 R4004=33 W4004=33" if cycles else
                  "R4004=7 W4004=3 R4004=3 W4004=33")
        for phase in (START, select, LOCK, DOWN):
            for word in phase.split():
                if cursor == len(events):
                    return cycles, start
                if word.endswith("?") and words[cursor] != word[:-1]:
                    continue
                if words[cursor] != word.rstrip("?"):
                    raise ValueError(f"Unexpected operation at event {cursor}, expected {word}")
                cursor += 1
        cycles.append((start, cursor))
    return cycles, cursor


def status_changes(events):
    """Include the first sample and each observed change, even in a partial cycle."""
    previous = None
    for index, (op, _, status) in enumerate(events):
        if status != previous:
            yield index, op, status
            previous = status


def report(events):
    cycles, end = compare(events)
    if len(cycles) < 3:
        raise ValueError("Expected at least three complete shutdowns")

    def pmu(group):
        return " ".join(f"{op}:{status:08x}" for op, _, status in group)

    print("Initial shutdown", pmu(events[:4]))
    for start, stop in cycles:
        print(f"Events {start}–{stop - 1} startup", pmu(events[start:start + 4]))
        print("Shutdown", pmu(events[stop - 6:stop]))
    print(f"Checked {len(events) - end} trailing events")
    print("First sample and changes in the recorded PMU word")
    for index, op, status in status_changes(events):
        print(f"{index:03d} {op} {status:08x}")


if __name__ == "__main__":
    try:
        report(read_events(sys.stdin.buffer))
    except ValueError as error:
        raise SystemExit(str(error)) from None
