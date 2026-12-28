#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Disconnect once on supplicant completion, then restore the same station."""

import fcntl
import json
import os
from pathlib import Path
import re
import resource
import runpy
import signal
import sys
import time
from types import SimpleNamespace


def require(ok):
    if not ok:
        raise ValueError


def service(s):
    s.owned()
    require(s.active() and s.ONLINE.is_file() and not s.CONFIG.exists())
    unit = s.run("systemctl", "show", "-p", "InvocationID", "--value", s.UNIT).strip()
    require(re.fullmatch(rb"[a-f0-9]{32}", unit) and unit != b"0" * 32)
    s.guard_ssh()
    return unit, s.identity()


def control(s):
    path = s.CONTROL / s.NET
    require(path.is_socket())
    return path.stat().st_ino, (s.SYS / "ifindex").read_bytes()


def joined_after(previous, current, index):
    # A callback from a previous connection on this interface is stale.
    # Require an exact prefix and only CONNECT, then JOIN after our stop.
    require(current.startswith(previous))
    rows = current[len(previous):].splitlines(keepends=True)
    require(len(rows) in (1, 2))
    stamp = int(previous.splitlines()[-1].split()[0])
    for step, line in enumerate(rows, 1):
        match = re.fullmatch(rb"([0-9]+) ([0-9]+) ([12]) 0 0 0 0\n", line)
        require(match and int(match[2]) == index and int(match[3]) == step)
        require(int(match[1]) >= stamp)
        stamp = int(match[1])
    return len(rows) == 2


def cycle(s, trace=None):
    require(any(dev == "usb0" and ip.ip in s.USB for dev, _, ip in s.addresses()))
    original = service(s)
    socket_id = control(s)
    require(s.ready())

    def check():
        require(service(s) == original and control(s) == socket_id)

    def send(command):
        require(control(s) == socket_id)
        require(s.ctl(command).strip() == b"OK")

    def offline():
        lines = s.ctl(b"STATUS").splitlines()
        states = [line for line in lines if line.startswith(b"wpa_state=")]
        return (states in ([b"wpa_state=DISCONNECTED"], [b"wpa_state=INACTIVE"])
                and not any(line.startswith(b"bssid=") for line in lines)
                and not s.mine() and not s.ROUTED.exists())

    def restore():
        check()
        send(b"RECONNECT")
        s.wait_for(s.ready, 60)
        check()

    # Keep the existing unit, supplicant, firewall and driver. In the
    # middle association only, sample STATUS locally before DHCP completes.
    restore_needed = True
    try:
        send(b"DISCONNECT")
        s.wait_for(offline, 15)
        check()
        if trace is not None:
            previous = trace.read_bytes()
            require(previous and re.fullmatch(
                rb"[0-9]+ " + str(original[1]).encode() + rb" 7 0 0 0 0\n",
                previous.splitlines(keepends=True)[-1]))
        send(b"RECONNECT")
        restore_needed = False
        start = time.monotonic_ns()
        polls = 0
        while True:
            require(control(s) == socket_id)
            complete = s.associated()
            seen = time.monotonic_ns()
            polls += 1
            require(polls <= 12_000 and 0 <= seen - start < 60_000_000_000)
            if complete:
                break
            time.sleep(0.005)

        checks = 0
        if trace is not None:
            while True:
                checks += 1
                require(checks <= 200 and time.monotonic_ns() - seen < 1_000_000_000)
                if joined_after(previous, trace.read_bytes(), original[1]):
                    break
                time.sleep(0.005)
        require(control(s) == socket_id)
        issue = time.monotonic_ns()
        require(0 <= issue - seen < 1_000_000_000)
        restore_needed = True
        require(s.ctl(b"DISCONNECT").strip() == b"OK")
        s.wait_for(offline, 15)
    finally:
        # A lost DISCONNECT reply can still leave the supplicant offline.
        # Do not resubmit RECONNECT on an association timeout.
        if restore_needed:
            restore()
    result = dict(ok=True, polls=polls, elapsed_ms=(seen - start) // 1_000_000,
                  issue_us=(issue - seen) // 1_000)
    if trace is not None:
        result["join_checks"] = checks
    return result


def main():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    require(sys.argv[2:] in ([], ["--joined"]) and len(sys.argv) >= 2 and re.fullmatch(
        r"/nix/store/[a-z0-9]{32}-shiba-station-tools/bin/shiba-station", sys.argv[1]))
    require(Path("/").stat().st_dev == Path("/dev/mapper/mobile-root").stat().st_rdev)
    s = SimpleNamespace(**runpy.run_path(sys.argv[1]))
    s.runtime()
    with (s.RUN / "provision.lock").open("a") as provision, (s.RUN / "lock").open("a") as lock:
        for fd in (provision, lock):
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        trace = Path("/sys/kernel/shiba_wifi_rejoin") if sys.argv[2:] else None
        print(json.dumps(cycle(s, trace)))


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt):
        sys.exit(1)
