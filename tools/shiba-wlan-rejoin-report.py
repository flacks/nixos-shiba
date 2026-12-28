#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check one Shiba station's append-only reconnect trace."""

import argparse
import json
import re
import sys


CONNECT, JOIN, CALL, RETURN, EVENT, TIMEOUT, DONE = range(1, 8)


def require(ok):
    if not ok:
        raise ValueError("Inconsistent Wi-Fi reconnect trace")


def report(raw, count, online=False):
    """Count completed disconnects. An online snapshot has one more successful join."""
    lines = raw.splitlines(keepends=True)
    require(0 <= count <= 8 and 0 < len(lines) <= 48)
    previous = interface = None
    attempts = []
    times = {}
    for line in lines:
        require(re.fullmatch(rb"[0-9]{1,17}( [0-9]{1,10}){5} 0\n", line))
        stamp, index, step, event, status, reason, _ = map(int, line.split())
        require(0 < stamp <= (2**64 - 1) // 1000 and (previous is None or previous <= stamp))
        require(0 < index < 2**31 and interface in (None, index))
        require(1 <= step <= DONE and step not in times)
        require(max(event, status, reason) < 2**32)
        require(step == EVENT or not (event or status or reason))
        previous, interface = stamp, index
        if step == CONNECT:
            require(not times)
            indication = None
        else:
            require(CONNECT in times)
        if step in (RETURN, EVENT, TIMEOUT, DONE):
            require(CALL in times)
        if step in (TIMEOUT, DONE):
            require(RETURN in times)
        if step == EVENT:
            # Failed SET_SSID or a disconnect indication, as in the RAM recorder.
            require((event == 0 and status != 0) or event in (5, 6, 12, 16))
            indication = [event, status, reason]
        times[step] = stamp
        if step == DONE:
            require(EVENT in times or TIMEOUT in times)
            attempts.append(dict(
                connect_to_call_us=times[CALL] - times[CONNECT],
                join_to_call_us=times[CALL] - times[JOIN] if JOIN in times else None,
                join_before_call=JOIN in times and list(times).index(JOIN) < list(times).index(CALL),
                ioctl_us=times[RETURN] - times[CALL],
                event_us=times[EVENT] - times[CALL] if EVENT in times else None,
                indication=indication, timeout=TIMEOUT in times,
                disconnect_us=stamp - times[CALL]))
            times = {}
    require(len(attempts) == count and list(times) == ([CONNECT, JOIN] if online else []))
    return dict(attempts=attempts, online=online,
                missing_or_late_joins=sum(not a["join_before_call"] for a in attempts),
                timeouts=sum(a["timeout"] for a in attempts),
                failed_joins=sum(a["indication"] is not None and a["indication"][0] == 0
                                 for a in attempts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("count", type=int, help="Expected number of completed disconnects")
    parser.add_argument("--online", action="store_true", help="Require one more active join")
    args = parser.parse_args()
    try:
        print(json.dumps(report(sys.stdin.buffer.read(4097), args.count, args.online)))
    except ValueError as exc:
        sys.exit(str(exc))
