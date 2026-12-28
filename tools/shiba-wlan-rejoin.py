#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise a disconnect or normal station shutdown immediately after reconnect."""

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


def shutdown(s, index):
    # The driver timestamps disassociation with ktime_get_boottime_ns().
    # Bracket the real service stop, including its wait for the supplicant.
    start = time.clock_gettime_ns(time.CLOCK_BOOTTIME) // 1000
    s.stop()
    end = time.clock_gettime_ns(time.CLOCK_BOOTTIME) // 1000
    require(s.run("systemctl", "show", "--value", "-p", "ActiveState", s.UNIT).strip()
            == b"inactive")
    require(s.identity() == index and not int((s.SYS / "flags").read_text(), 0) & 1)
    require(not any(p.exists() for p in (s.CONFIG, s.INDEX, s.ONLINE, s.ROUTED,
                                         s.CONTROL / s.NET, s.OTHER)))
    addresses = s.addresses()
    require(any(dev == "usb0" and ip.ip in s.USB for dev, _, ip in addresses))
    require(not any(dev == s.NET for dev, _, _ in addresses) and not s.defaults())
    require(s.run("resolvectl", "dns", s.NET).decode().strip() == f"Link {index} ({s.NET}):")
    s.guard_ssh()
    return dict(ok=True, stop_us=start, stopped_us=end)


PENDING = ("--stop-pending", "--stop-wait")
SAMPLE = ("--stop-sample", "--stop-sample-wait")
TRACED = ("--joined", *PENDING, *SAMPLE)
UNTRACED = ("--stop-associating", "--stop-completed")


def sample_state(s, mode):
    # Keep private STATUS fields on the phone. A missed association
    # window must not turn into a stop at completion or on a later retry.
    states = [line for line in s.ctl(b"STATUS").splitlines() if line.startswith(b"wpa_state=")]
    require(len(states) == 1)
    state = states[0].removeprefix(b"wpa_state=")
    if state in (b"DISCONNECTED", b"INACTIVE", b"SCANNING", b"AUTHENTICATING"):
        return False
    if mode == "--stop-associating":
        require(state == b"ASSOCIATING")
        return True
    require(state in (b"ASSOCIATING", b"ASSOCIATED", b"4WAY_HANDSHAKE",
                      b"GROUP_HANDSHAKE", b"COMPLETED"))
    return state == b"COMPLETED"


def cycle(s, trace=None, *, mode=None):
    require(mode in (None, "--stop", "--stop-ready", "--stop-timed", *TRACED, *UNTRACED))
    require((trace is not None) == (mode in TRACED))
    stop = mode not in (None, "--joined")
    wait_stop = mode in ("--stop-wait", "--stop-sample-wait")
    require(any(dev == "usb0" and ip.ip in s.USB for dev, _, ip in s.addresses()))
    original = service(s)
    socket_id = control(s)
    require(s.ready())

    def check():
        require(service(s) == original and control(s) == socket_id)

    if mode in ("--stop-ready", "--stop-timed"):
        if mode == "--stop-ready":
            s.reconnect()
        require(control(s) == socket_id)
        return shutdown(s, original[1])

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

    # Watch the new association locally. In the pending-join control
    # the trigger is the driver's connect request, before supplicant completion.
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
            if mode in PENDING:
                current = trace.read_bytes()
                triggered = current != previous
                if triggered:
                    # Refuse a missed window instead of recording a late stop.
                    require(not joined_after(previous, current, original[1]))
            elif mode in UNTRACED:
                triggered = sample_state(s, mode)
            else:
                triggered = s.associated()
            if triggered and mode in SAMPLE + UNTRACED:
                # Timestamp the first matching reply before any trace read.
                # Firmware completion can race the supplicant observation.
                sample = time.clock_gettime_ns(time.CLOCK_BOOTTIME) // 1000
            seen = time.monotonic_ns()
            polls += 1
            require(polls <= 12_000 and 0 <= seen - start < 60_000_000_000)
            if triggered:
                break
            time.sleep(0.005)

        checks = 0
        if wait_stop:
            # Compare the same pending join with a bounded wait. Only a
            # valid, still-pending request can fall back to normal stop.
            while True:
                checks += 1
                require(checks <= 200)
                joined = joined_after(previous, trace.read_bytes(), original[1])
                elapsed = time.monotonic_ns() - seen
                if joined or elapsed >= 750_000_000:
                    break
                time.sleep(0.005)
        elif mode in SAMPLE:
            # Require a new CONNECT. A JOIN may already be on the trace.
            joined_after(previous, trace.read_bytes(), original[1])
        elif mode == "--joined":
            while True:
                checks += 1
                require(checks <= 200 and time.monotonic_ns() - seen < 1_000_000_000)
                if joined_after(previous, trace.read_bytes(), original[1]):
                    break
                time.sleep(0.005)
        require(control(s) == socket_id)
        issue = time.monotonic_ns()
        require(0 <= issue - seen < 1_000_000_000)
        if stop:
            # Never send a second DISCONNECT or restart a stopped service.
            result = shutdown(s, original[1])
        else:
            restore_needed = True
            require(s.ctl(b"DISCONNECT").strip() == b"OK")
            s.wait_for(offline, 15)
            result = dict(ok=True)
    finally:
        # A lost DISCONNECT reply can still leave the supplicant offline.
        # Do not resubmit RECONNECT on an association timeout.
        if restore_needed:
            restore()
    result.update(polls=polls, elapsed_ms=(seen - start) // 1_000_000,
                  issue_us=(issue - seen) // 1_000)
    if mode in SAMPLE + UNTRACED:
        require(0 < sample <= result["stop_us"])
        result["supplicant_us"] = sample
    if wait_stop:
        result.update(join_checks=checks, join_seen=int(joined))
    elif mode == "--joined":
        result["join_checks"] = checks
    return result


def main():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    require(len(sys.argv) in (2, 3) and re.fullmatch(
        r"/nix/store/[a-z0-9]{32}-shiba-station-tools/bin/shiba-station", sys.argv[1]))
    mode = sys.argv[2] if len(sys.argv) == 3 else None
    require(Path("/").stat().st_dev == Path("/dev/mapper/mobile-root").stat().st_rdev)
    s = SimpleNamespace(**runpy.run_path(sys.argv[1]))
    s.runtime()
    with (s.RUN / "provision.lock").open("a") as provision, (s.RUN / "lock").open("a") as lock:
        for fd in (provision, lock):
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        trace = Path("/sys/kernel/shiba_wifi_rejoin") if mode in TRACED else None
        print(json.dumps(cycle(s, trace, mode=mode)))


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt):
        sys.exit(1)
