#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check one Shiba station's append-only reconnect trace."""

import argparse
import json
import re
import sys


CONNECT, JOIN, CALL, RETURN, EVENT, TIMEOUT, DONE, ASSOC_FAIL = range(1, 9)
HANDLERS = {EVENT: "link-down", ASSOC_FAIL: "association-failure"}
SOURCES = {1: "nl80211", 2: "netdev-down", 3: "owner-work", 4: "other"}
FLAGS = ("dhd_connected", "dhd_connecting", "profile_active", "cfg_connected", "ssid_present")


def require(ok):
    if not ok:
        raise ValueError("Inconsistent Wi-Fi reconnect trace")


def decode_call(source, state, reason):
    # Older observers left the three CALL fields empty. On a tagged
    # build the source is nonzero even if all flags and the reason are zero.
    if not (source or state or reason):
        return None
    require(source in SOURCES and 0 <= state < 1 << len(FLAGS) and 0 <= reason < 1 << 16)
    flags = {key: bool(state & (1 << bit)) for bit, key in enumerate(FLAGS)}
    return dict(source=SOURCES[source], reason=reason, **flags)


def report(raw, count, online=False, *, stop=None):
    """Count completed disconnects. An online snapshot has one more successful join."""
    lines = raw.splitlines(keepends=True)
    require(0 <= count <= 8 and 0 < len(lines) <= 48)
    previous = interface = None
    attempts = []
    extra = {}
    if stop is not None:
        require(count > 0 and not online)
    times = {}
    for line in lines:
        require(re.fullmatch(rb"[0-9]{1,17}( [0-9]{1,10}){5} 0\n", line))
        stamp, index, step, event, status, reason, _ = map(int, line.split())
        require(0 < stamp <= (2**64 - 1) // 1000 and (previous is None or previous <= stamp))
        require(0 < index < 2**31 and interface in (None, index))
        require(CONNECT <= step <= ASSOC_FAIL and step not in times)
        require(max(event, status, reason) < 2**32)
        if step == CALL:
            call = decode_call(event, status, reason)
            require(not attempts or ("call" in attempts[-1]) == (call is not None))
        else:
            require(step in HANDLERS or not (event or status or reason))
        if step == CONNECT:
            require(not times)
            indication = handler = None
        elif step == CALL and not times and attempts:
            error = "Repeated disassociation without an intervening connect request"
            if call is not None:
                # Only emit decoded fields and the elapsed time since DONE.
                error += " " + json.dumps(dict(gap_us=stamp - previous,
                                              first=attempts[-1]["call"], repeat=call))
            raise ValueError(error)
        else:
            require(CONNECT in times)
        previous, interface = stamp, index
        if step in HANDLERS or step in (RETURN, TIMEOUT, DONE):
            require(CALL in times)
        if step in (TIMEOUT, DONE):
            require(RETURN in times)
        if step in HANDLERS:
            require(handler is None)
            # Failed SET_SSID or a disconnect indication, as in the RAM recorder.
            require((event == 0 and status != 0) or event in (5, 6, 12, 16))
            handler = step
            indication = [event, status, reason]
        times[step] = stamp
        if step == DONE:
            require(handler is not None or TIMEOUT in times)
            if stop is not None and len(attempts) + 1 == count:
                start, end = stop
                require(0 < start < end <= (2**64 - 1) // 1000)
                require(times[CONNECT] <= start <= times[CALL] <= stamp <= end)
                extra["stop"] = dict(join_to_stop_us=start - times[JOIN] if JOIN in times else None,
                                     stop_to_call_us=times[CALL] - start, stop_duration_us=end - start)
            attempts.append(dict(
                connect_to_call_us=times[CALL] - times[CONNECT],
                join_to_call_us=times[CALL] - times[JOIN] if JOIN in times else None,
                join_before_call=JOIN in times and list(times).index(JOIN) < list(times).index(CALL),
                ioctl_us=times[RETURN] - times[CALL],
                event_us=times[handler] - times[CALL] if handler is not None else None,
                handler=HANDLERS.get(handler), indication=indication, timeout=TIMEOUT in times,
                disconnect_us=stamp - times[CALL]))
            if call is not None:
                attempts[-1]["call"] = call
            times = {}
    require(len(attempts) == count and list(times) == ([CONNECT, JOIN] if online else []))
    return dict(attempts=attempts, online=online, **extra,
                missing_or_late_joins=sum(not a["join_before_call"] for a in attempts),
                timeouts=sum(a["timeout"] for a in attempts),
                failed_joins=sum(a["handler"] == "association-failure" or
                                 (a["indication"] is not None and a["indication"][0] == 0)
                                 for a in attempts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("count", type=int, help="Expected number of completed disconnects")
    parser.add_argument("--online", action="store_true", help="Require one more active join")
    parser.add_argument("--stop", nargs=2, type=int, metavar=("START_US", "END_US"),
                        help="Check the final disconnect against the worker's stop window")
    args = parser.parse_args()
    try:
        print(json.dumps(report(sys.stdin.buffer.read(4097), args.count, args.online, stop=args.stop)))
    except ValueError as exc:
        sys.exit(str(exc))
