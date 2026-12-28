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


def event_stamps(events, before, cutoff_ns):
    number(cutoff_ns, 1)
    require(isinstance(events, list) and 2 <= len(events) <= 4)
    stamps = []
    for row, kind in zip(events, ("join", "leave", "join", "leave")):
        require(isinstance(row, list) and len(row) == 2 and row[0] == kind)
        stamp = number(row[1], 1)
        require((not stamps or stamps[-1] < stamp) and stamp <= cutoff_ns)
        stamps.append(stamp)
    require(before[-1][2] < stamps[1])
    return stamps


def interval_us(lo, hi):
    # Round outwards to a microsecond. Bounds apply to line arrival,
    # not the earlier radio transmission or hostapd's processing time.
    return lo // 1000, (hi + 999) // 1000


def interval(lo, hi):
    return [us / 1000 for us in interval_us(lo, hi)]


def measure_stop(action, timing, events, before, after, cutoff_ns):
    """Compare a timed service stop with AP events without driver timestamps."""
    window = clock(before, after)
    stamps = event_stamps(events, before, cutoff_ns)
    require(stamps[0] < before[0][0] and stamps[-1] < cutoff_ns)
    counts = {"stop-timed": (2,), "rejoin-stop-associating": (2, 4),
              "rejoin-stop-completed": (4,)}
    require(isinstance(action, str) and action in counts and len(stamps) in counts[action])
    keys = {"stop_us", "stopped_us"}
    if action != "stop-timed":
        keys.update(("polls", "elapsed_ms", "issue_us", "supplicant_us"))
    require(isinstance(timing, dict) and set(timing) == keys)
    start, end = number(timing["stop_us"], 1), number(timing["stopped_us"], 1)
    require(before[-1][1] < start * 1000 < end * 1000 < after[0][1])
    stop, stopped = window(start), window(end)
    if action == "stop-timed":
        require(stamps[1] >= stop[0])
    require(cutoff_ns - stopped[1] >= 10_000_000_000)
    bounds = [stop, stopped]
    gap = None
    if action != "stop-timed":
        require(number(timing["polls"], 1) <= 12_000 and number(timing["issue_us"]) < 1_000_000)
        sample = number(timing["supplicant_us"], 1)
        elapsed = number(timing["elapsed_ms"])
        require(elapsed < 60_000 and elapsed * 1000 < sample)
        require(before[-1][1] < sample * 1000 and timing["issue_us"] <= start - sample < 1_000_000)
        # Both intervals start after the clock exchange and are truncated.
        # Allow for the last fractional microsecond of the stop timestamp.
        measured_us = elapsed * 1000 + timing["issue_us"]
        require(before[-1][1] + measured_us * 1000 < (start + 1) * 1000)
        gap = start - sample
        bounds.append(window(sample))
    require(max(hi - lo for lo, hi in bounds) <= 40_000_000)

    # Two events during reconnect describe only the initial departure.
    # A later authorization may be reported after the stop was requested.
    leave = auth = None
    if action == "stop-timed" or len(stamps) == 4:
        leave = interval_us(stopped[0] - stamps[-1], stopped[1] - stamps[-1])
    if len(stamps) == 4:
        auth = interval(stop[0] - stamps[2], stop[1] - stamps[2])
    result = dict(stop_us=start, duration_us=end - start, sample_to_stop_us=gap,
                  leave_to_stopped_ms=None if leave is None else [us / 1000 for us in leave],
                  auth_to_stop_ms=auth)
    return result, leave


def untraced(action, timing, events, before, after, cutoff_ns):
    return measure_stop(action, timing, events, before, after, cutoff_ns)[0]


def paired(original, queue):
    """Compare two independent clock windows for the same scheduled stop."""
    def check(sample):
        require(isinstance(sample, dict) and set(sample) == {
            "round", "delay_ms", "action", "timing", "events", "before", "after", "cutoff_ns"})
        data = sample.copy()
        key = dict(round=number(data.pop("round"), 1), delay_ms=number(data.pop("delay_ms")),
                   action=data["action"])
        return key, measure_stop(**data)

    key, (client, a) = check(original)
    other, (candidate, b) = check(queue)
    require(key == other)
    # Subtract opposite bounds before converting integer microseconds to ms.
    delta = None
    if a is not None and b is not None:
        delta = [(a[0] - b[1]) / 1000, (a[1] - b[0]) / 1000]
    return dict(**key, original=client, queue=candidate, difference_ms=delta)


def report(stop, events, before, after, cutoff_ns, *, supplicant_us=UNSET):
    """Use the validated driver report and one round of live hostapd events."""
    window = clock(before, after)
    stamps = event_stamps(events, before, cutoff_ns)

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
        readers = {(): report, ("--untraced",): untraced, ("--pair",): paired}
        reader = readers.get(tuple(sys.argv[1:]))
        require(reader is not None)
        print(json.dumps(reader(**json.loads(raw))))
    except (TypeError, ValueError, RecursionError):
        sys.exit("Invalid station stop or AP observation")
