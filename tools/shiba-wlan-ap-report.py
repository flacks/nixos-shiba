#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compare one station stop with AP line arrival times, without storing identities."""

import json
import sys


UNSET = object()


def require(ok):
    if not ok:
        raise ValueError("Inconsistent AP observation")


def number(n, minimum=0):
    require(type(n) is int and minimum <= n < 2**63)
    return n


def clock(before, after):
    # A USB round trip brackets the phone sample even with asymmetric delays.
    # Require at least one round trip under 20 ms on each side of the stop.
    samples = []
    host = phone = 0
    for batch in (before, after):
        require(isinstance(batch, list) and len(batch) == 12)
        for row in batch:
            require(isinstance(row, list) and len(row) == 3)
            start, stamp, end = (number(n, 1) for n in row)
            require(host <= start < end and phone < stamp)
            samples.append((start - stamp, stamp, end - stamp))
            host, phone = end, stamp
        require(min(b - a for a, _, b in batch) < 20_000_000)

    def project(t):
        # Allow up to 1 ms of relative drift per second in either direction.
        # Intersect all offset bounds without assuming equal one-way delays.
        lo, hi = 0, 2**63 - 1
        for left, stamp, right in samples:
            drift = (abs(t - stamp) + 999) // 1000
            lo = max(lo, t + left - drift)
            hi = min(hi, t + right + drift)
        require(lo <= hi)
        return lo, hi

    for _, stamp, _ in samples:
        project(stamp)

    def window(us):
        # The driver truncates boot times to microseconds.
        return project(us * 1000)[0], project(us * 1000 + 999)[1]

    return window


def report(stop, events, before, after, cutoff_ns, *, supplicant_us=UNSET):
    """Use the validated driver report and one round of live hostapd events."""
    window = clock(before, after)
    number(cutoff_ns, 1)
    require(isinstance(events, list) and 2 <= len(events) <= 4)
    stamps = []
    for row, kind in zip(events, ("join", "leave", "join", "leave")):
        require(isinstance(row, list) and len(row) == 2 and row[0] == kind)
        stamp = number(row[1], 1)
        require((not stamps or stamps[-1] < stamp) and stamp <= cutoff_ns)
        stamps.append(stamp)
    require(before[-1][2] < stamps[1])

    require(isinstance(stop, dict) and stop.get("online") is False)
    attempts = stop.get("attempts")
    require(isinstance(attempts, list) and 2 <= len(attempts) <= 8)
    last, timing = attempts[-1], stop.get("stop")
    require(isinstance(last, dict) and isinstance(timing, dict))
    start = number(stop.get("stop_us"), 1)
    call = start + number(timing.get("stop_to_call_us"))
    done = call + number(last.get("disconnect_us"))
    end = start + number(timing.get("stop_duration_us"), 1)
    connect = call - number(last.get("connect_to_call_us"))
    require(before[-1][1] < connect * 1000 <= start * 1000)
    require(done <= end and end * 1000 < after[0][1])
    require(stamps[0] <= window(connect)[1])
    if len(stamps) >= 3:
        require(stamps[2] >= window(connect)[0])
    offline_ns = cutoff_ns - window(end)[1]
    require(offline_ns >= 10_000_000_000)

    def interval(lo, hi):
        # Round outwards to a microsecond. Bounds apply to line arrival,
        # not the earlier radio transmission or hostapd's processing time.
        return [lo // 1000 / 1000, (hi + 999) // 1000 / 1000]

    def until_leave(bounds):
        lo, hi = bounds
        return interval(stamps[3] - hi, stamps[3] - lo) if len(stamps) == 4 else None

    def since_auth(bounds):
        lo, hi = bounds
        return interval(lo - stamps[2], hi - stamps[2]) if len(stamps) >= 3 else None

    call_bounds, done_bounds = window(call), window(done)
    bounds = [call_bounds, done_bounds]
    extra = {}
    if supplicant_us is not UNSET:
        require(connect <= number(supplicant_us, 1) <= start)
        sample_bounds, stop_bounds = window(supplicant_us), window(start)
        bounds.extend((sample_bounds, stop_bounds))
        require("join_to_stop_us" in timing and "join_to_call_us" in last)
        delay, delay_call = timing["join_to_stop_us"], last["join_to_call_us"]
        join_to_sample = None
        if delay is None:
            require(delay_call is None)
        else:
            require(type(delay) is int and type(delay_call) is int)
            join = start - delay
            require(connect <= join <= done and join == call - delay_call)
            join_to_sample = supplicant_us - join
        extra = dict(auth_to_sample_ms=since_auth(sample_bounds),
                     auth_to_stop_ms=since_auth(stop_bounds), join_to_sample_us=join_to_sample)

    span = max(hi - lo for lo, hi in bounds)
    require(span <= 40_000_000)

    return dict(state={2: "not-authorized", 3: "missing-departure", 4: "departed"}[len(stamps)],
                call_to_leave_ms=until_leave(call_bounds), done_to_leave_ms=until_leave(done_bounds),
                clock_span_ms=(span + 999) // 1000 / 1000, offline_ms=offline_ns // 1000 / 1000, **extra)


if __name__ == "__main__":
    try:
        raw = sys.stdin.buffer.read(32769)
        require(len(raw) <= 32768)
        print(json.dumps(report(**json.loads(raw))))
    except (TypeError, ValueError, RecursionError):
        sys.exit("Invalid station stop or AP observation")
