# SPDX-License-Identifier: GPL-2.0-only
"""Compare a private serial capture with Shiba's one-lane Broadcom reset sequence."""
import re
import sys

# Zuma channel 1, no customized de-emphasis. P and C carry offsets only.
# Keep the order in pcie-exynos-zuma-rc-cal.c, including repeated writes.
POWER_DOWN = """
P0204 P1044 P1048 P104c P1050 P185c P0208 P0580 P0928 P000c Wc700=10140
"""
START = """
W4000=15 Wc700=10141 P000c P0928 P0580 P0208 P1044 P1048 P104c P1050 P185c
W032c=3 Wc700=10141 Wc700=10141 Rc734=0? Rc734=4
"""
RESET = """
W0080=4 W03a4=f W03a4=d W03a4=f
W1404=1 W1408=1 W1400=1 W1404=0 W1408=0 W1400=0 W03d8=1
"""
PROGRAM = """
P0000 P001c P01f4 P0514 P051c P062c P0644 P0688 P06d4 P0788
P078c P0790 P0794 P0944 P0948 P094c P0950 P0590 P07f8 P0730
P0344 P0040 P0204 P02d4 P0358 P0018 P0514 P0608 P060c P0610
P0614 P0618 P0510 P0688 P0644 P0624 P0630 P06d0 P1140 P1144
P1148 P114c P1150 P1154 P1158 P115c P12cc P12dc P130c P13b4
P1a64 P1a68 P1a84 P1a88 P1a98 P1a9c P1aa8 P1ab8 P1abc P1af8
P1b34 P1bb0 P1bb4 P1bc0 P1bc4 P1be8 P1bf8 P1c98 P1ca4
P1b20 P1340 P002c P1350
C0190 C0154 C0100 C0104 C0114 C0124 C0174 C0178 C017c C0110
"""
RELEASE = """
W1404=1 W1408=1 W1400=1
R0a80=0? R0a80=1 R15c0=0? R15c0=10 R140c=0? R140c=80
W032c=0 W1078=1 Wc800=421 W032c=0 W03a0=2 W1078=1 W0054=1
"""
SHUTDOWN = """
W4000=14 W0054=0 R03a4=f W03a4=d W03a4=f
""" + POWER_DOWN


def read_events(lines):
    """Parse only observer records and never echo arbitrary serial data."""
    rows = [line.partition(b"shiba-clk ")[2].rstrip(b"\r\n")
            for line in lines if b"shiba-clk " in line]
    mappings = [b"mapped %d" % n for n in range(5)]
    if (len(rows) != 520 or rows[:2] != [b"armed", b"passive ELBI"]
            or sorted(rows[2:7]) != mappings or rows[-1] != b"stopped count=512"):
        raise ValueError("Expected a full passive capture and all five register windows")
    events = []
    for i, row in enumerate(rows[7:-1]):
        if not row.startswith(b"%03d " % i):
            raise ValueError(f"Missing or out-of-order event {i}")
        if re.fullmatch(rb"[PC] [0-9a-f]{4}", row[4:]):
            events.append((row[4:5] + row[6:]).decode())
        elif re.fullmatch(rb"[RW] [0-9a-f]{4} [0-9a-f]{8} 00000000 00000000", row[4:]):
            _, op, off, value, _, _ = row.split()
            events.append(f"{(op + off).decode()}={int(value, 16):x}")
        else:
            raise ValueError(f"Unexpected fields at event {i}")
    return events


def compare(events):
    """Require the complete probe, whole cycles and an exact final prefix."""
    if events[:len(POWER_DOWN.split())] != POWER_DOWN.split():
        raise ValueError("Unexpected initial PHY power-down sequence")
    cursor = len(POWER_DOWN.split())
    cycles = []
    while cursor < len(events):
        start = cursor
        source = "W4004=33 W4004=33" if cycles else "W4004=3 W4004=33"
        for phase in (START, source, RESET, PROGRAM, RELEASE, SHUTDOWN):
            for word in phase.split():
                if cursor == len(events):
                    return cycles, start
                # The first poll can already see the asserted bit.
                if word.endswith("?") and events[cursor] != word[:-1]:
                    continue
                if events[cursor] != word.rstrip("?"):
                    raise ValueError(f"Unexpected operation at event {cursor}, expected {word}")
                cursor += 1
        cycles.append((start, cursor - 1))
    return cycles, cursor


if __name__ == "__main__":
    try:
        sequence = read_events(sys.stdin.buffer)
        complete, tail = compare(sequence)
    except ValueError as error:
        raise SystemExit(str(error))
    if len(complete) < 3:
        raise SystemExit("Fewer than three complete cycles")
    for first, last in complete:
        print(f"Events {first}–{last} matched reset, 83 calibration offsets, lock and shutdown")
    print(f"{len(sequence) - tail} trailing events matched a partial cycle")
