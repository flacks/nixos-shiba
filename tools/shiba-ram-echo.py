#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Serve one bounded RAM station test inside the AP network namespace."""

import argparse
import os
from pathlib import Path
import socket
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


def serve(dev, ready, stop, *, repeat=False):
    expected = 64 if repeat else 16
    check_ap(dev)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, dev.encode() + b"\0")
        sock.bind(("192.0.2.1", 45454))
        sock.settimeout(0.3)
        limit = time.monotonic() + 165
        seen = set()
        ready()
        for _ in range(512):
            if stop() or time.monotonic() >= limit:
                break
            try:
                msg, peer = sock.recvfrom(1025)
            except socket.timeout:
                continue
            if peer[0] != "192.0.2.2" or len(msg) != 1024:
                continue
            if msg not in seen and len(seen) >= expected:
                raise ValueError("Unexpected extra station message")
            sock.sendto(msg, peer)
            seen.add(msg)
        return len(seen)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("interface")
    args.add_argument("--repeat", action="store_true", help="Require eight station cycles")
    options = args.parse_args()
    count = serve(options.interface, lambda: print("Ready", flush=True), lambda: False,
                  repeat=options.repeat)
    print("Unique UDP requests", count)
    raise SystemExit(count != (64 if options.repeat else 16))
