# SPDX-License-Identifier: GPL-2.0-only
"""Summarize only the bounded channel 1 records from a private UART log."""
import re
import sys

WORD = rb"([0-9a-f]{8})"
PAIR = WORD + b" " + WORD + rb" (-?[0-9]+)"
ROW = re.compile(rb"([0-9]{2}) " + WORD + b" S " + PAIR + b" gap " + WORD + b" " +
                 WORD + b" R " + PAIR + b" " + WORD + rb" mem ([0-9]+) ([0-9]+)")
MISSING = 0xffffffff


def read_events(lines):
    records = [line.partition(b"shiba-iso ")[2].rstrip(b"\r\n")
               for line in lines if b"shiba-iso " in line]
    if not 2 <= len(records) <= 33 or records[0] != b"armed 3ec8":
        raise ValueError("Expected one armed observer and 1–32 complete records")
    events = []
    for i, record in enumerate(records[1:], 1):
        match = ROW.fullmatch(record)
        if not match or int(match[1]) != i:
            raise ValueError(f"Invalid or missing channel 1 record {i}")
        words = tuple(int(match[n], 16) for n in (2, 3, 4, 6, 7, 8, 9, 11))
        errors = int(match[5]), int(match[10])
        calls = int(match[12]), int(match[13])
        if calls[1] > calls[0]:
            raise ValueError(f"Unpaired machine return in record {i}")
        events.append((words, errors, calls))
    return events


def classify(words, errors, calls):
    _, before, after, down, up, resume, restored, _ = words
    if any(err == -61 and a == b == MISSING for err, a, b in
           ((errors[0], before, after), (errors[1], resume, restored))):
        return "missing noirq callback"
    if any(errors):
        return "callback error"
    if MISSING in words:
        return "invalid PMU word"
    if not calls[0] or calls[0] != calls[1]:
        return "no complete machine call"
    if not before & 0x400:
        return "bit 10 already clear"
    if not before & 1 or after & 1:
        return "no isolation transition in suspend callback"
    if not restored & 1 or (down | up | resume) & 1:
        return "isolation interval incomplete"
    for i, (a, b) in enumerate(zip(words[1:], words[2:]), 2):
        if a & 0x400 and not b & 0x400:
            return f"bit 10 first observed clear at sample {i + 1}"
    return "bit 10 set through isolation and return"


def report(events):
    for i, (words, errors, calls) in enumerate(events, 1):
        readings = " ".join(f"{v:08x}" for v in words)
        print(f"{i:02d} {readings} errors={errors[0]}/{errors[1]} "
              f"mem={calls[0]}/{calls[1]} {classify(words, errors, calls)}")


if __name__ == "__main__":
    try:
        report(read_events(sys.stdin.buffer))
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
