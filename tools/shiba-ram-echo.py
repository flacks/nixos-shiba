#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Serve one bounded RAM station test inside the AP network namespace."""

import argparse
import os
from pathlib import Path
import select
import socket
import sys
import time


def check_ap(dev):
    try:
        initial = os.stat("/proc/1/ns/net").st_ino
    except PermissionError as exc:
        raise ValueError("Cannot verify the AP namespace") from exc
    if (os.stat("/proc/self/ns/net").st_ino == initial or
            {d for _, d in socket.if_nameindex()} != {"lo", dev} or
            Path("/proc/sys/net/ipv4/ip_forward").read_text().strip() != "0"):
        raise ValueError("Use a dedicated AP namespace without forwarding")


def echo(sock, seen, expected, on_batch=None):
    try:
        msg, peer = sock.recvfrom(1025)
    except socket.timeout:
        return
    if peer[0] != "192.0.2.2" or len(msg) != 1024:
        return
    if msg not in seen and len(seen) >= expected:
        raise ValueError("Unexpected extra station message")
    mark = on_batch and msg not in seen and (len(seen) + 1) % 8 == 0
    if mark:
        sent = time.monotonic_ns()
    sock.sendto(msg, peer)
    seen.add(msg)
    if mark:
        on_batch(len(seen) // 8, sent)


# Keep in sync with pkgs/kernel-ram-sleep/compare.h. Only send test patterns
# on an accepted connection from the single station in the isolated lab.
BLOCK = 32768
MAX_BLOCKS = 32768


def deadline(conn, end):
    left = end - time.monotonic()
    if left <= 0:
        raise TimeoutError("Station deadline reached")
    conn.settimeout(left)


def receive(conn, size, end):
    data = bytearray()
    while len(data) < size:
        deadline(conn, end)
        part = conn.recv(size - len(data))
        if not part:
            raise ValueError("Incomplete station stream")
        data.extend(part)
    return data


def transmit(conn, data, end):
    deadline(conn, end)
    conn.sendall(data)


def stream(conn, tx, limit):
    start = time.monotonic()
    end = min(limit, start + 6)
    count = 0
    while True:
        if tx:
            number = count + 1 if time.monotonic() < start + 4 else 0
            transmit(conn, number.to_bytes(4, "big") * (BLOCK // 4), end)
        else:
            data = receive(conn, BLOCK, end)
            number = int.from_bytes(data[:4], "big")
            if number not in (0, count + 1) or data != data[:4] * (BLOCK // 4):
                raise ValueError("Station data mismatch")
        if not number:
            break
        count += 1
        if count > MAX_BLOCKS:
            raise ValueError("Unexpected stream length")
    if not count:
        raise ValueError("Empty station stream")
    ack = count.to_bytes(4, "big")
    if tx:
        if receive(conn, 4, end) != ack:
            raise ValueError("Station count mismatch")
    else:
        transmit(conn, ack, end)
    return count * BLOCK


def comparison(udp, dev, ready, stop, seen):
    limit = time.monotonic() + 450
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, dev.encode() + b"\0")
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("192.0.2.1", 45455))
        listener.listen(1)
        listener.settimeout(0.3)
        ready()
        for cycle in range(1, 9):
            while True:
                if stop() or time.monotonic() >= limit:
                    raise TimeoutError("Incomplete RAM comparison")
                pending = select.select([udp, listener], [], [], 0.3)[0]
                if udp in pending:
                    echo(udp, seen, cycle * 8)
                if listener in pending:
                    break
            conn, peer = listener.accept()
            with conn:
                if peer[0] != "192.0.2.2" or len(seen) != cycle * 8:
                    raise ValueError("Unexpected station connection")
                # Limit queued data when the radio rate falls late in a run.
                # The terminator and acknowledgement share the six-second deadline.
                conn.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4 * BLOCK)
                hello = cycle.to_bytes(4, "big")
                end = min(limit, time.monotonic() + 1.5)
                if receive(conn, 4, end) != hello:
                    raise ValueError("Station cycle mismatch")
                transmit(conn, hello, end)
                outgoing = stream(conn, False, limit)
                incoming = stream(conn, True, limit)
                transmit(conn, hello, min(limit, time.monotonic() + 1))
            print(f"TCP cycle={cycle} out_bytes={outgoing} in_bytes={incoming}", flush=True)


def serve(dev, ready, stop, *, repeat=False, compare=False, on_batch=None):
    if on_batch and (not repeat or compare):
        raise ValueError("Reply timing requires the repeated UDP test")
    expected = 64 if repeat or compare else 16
    check_ap(dev)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, dev.encode() + b"\0")
        sock.bind(("192.0.2.1", 45454))
        sock.settimeout(0.3)
        seen = set()
        if compare:
            comparison(sock, dev, ready, stop, seen)
        else:
            limit = time.monotonic() + 165
            ready()
            for _ in range(512):
                if stop() or time.monotonic() >= limit:
                    break
                echo(sock, seen, expected, on_batch)
        return len(seen)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("interface")
    mode = args.add_mutually_exclusive_group()
    mode.add_argument("--repeat", action="store_true", help="Require eight station cycles")
    mode.add_argument("--compare", action="store_true", help="Require eight UDP and TCP cycles")
    args.add_argument("--time-replies", action="store_true",
                      help="Record the eighth unique reply of each cycle on stderr")
    options = args.parse_args()
    if options.time_replies and not options.repeat:
        args.error("--time-replies requires --repeat")

    def record(cycle, timestamp):
        print(cycle, timestamp, file=sys.stderr, flush=True)

    count = serve(options.interface, lambda: print("Ready", flush=True), lambda: False,
                  repeat=options.repeat, compare=options.compare,
                  on_batch=record if options.time_replies else None)
    print("Unique UDP requests", count)
    raise SystemExit(count != (64 if options.repeat or options.compare else 16))
