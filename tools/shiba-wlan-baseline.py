#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Measure fixed work on each Shiba CPU cluster without using the radio."""
import json
import os
from pathlib import Path
import time


ORDER = ((0, 4, 8), (4, 8, 0), (8, 0, 4))


def loop():
    total = 0
    for i in range(1_500_000):
        total += i & 255
    return total


def time_loop():
    loop()
    start = time.process_time_ns()
    total = loop()
    elapsed = time.process_time_ns() - start
    if total != 191_242_320:
        raise ValueError
    return elapsed


def time_copy(source, target, count):
    # Fault in the destination before measuring. Equal sizes use an in-place
    # copy and keep the same two buffers throughout the inner loop.
    target[:] = source
    start = time.process_time_ns()
    for _ in range(count):
        target[:] = source
    elapsed = time.process_time_ns() - start
    if target != source:
        raise ValueError
    return elapsed


def measure(name, work):
    samples = {cpu: [] for cpu in ORDER[0]}
    for group in ORDER:
        for cpu in group:
            os.sched_setaffinity(0, {cpu})
            elapsed = work()
            if os.sched_getaffinity(0) != {cpu} or elapsed <= 0:
                raise ValueError
            samples[cpu].append(elapsed)
    return {f"cpu{cpu}_{name}_ns": sorted(times)[1] for cpu, times in samples.items()}


def baseline(available_kib):
    original = os.sched_getaffinity(0)
    if available_kib < 300_000 or not set(ORDER[0]).issubset(original):
        raise ValueError
    try:
        result = measure("loop", time_loop)
        for name, size in (("small", 16 << 10), ("large", 16 << 20)):
            source = bytearray(b"a") * size
            target = bytearray(b"b") * size
            count = (256 << 20) // size
            result.update(measure(name, lambda: time_copy(source, target, count)))
        return result
    finally:
        os.sched_setaffinity(0, original)


if __name__ == "__main__":
    line, = (row for row in Path("/proc/meminfo").read_text().splitlines()
             if row.startswith("MemAvailable:"))
    print(json.dumps(baseline(int(line.split()[1]))))
