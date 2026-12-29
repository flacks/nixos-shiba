#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Follow a fresh UART log and time one USB echo per configured checkpoint."""
import argparse
import re
import subprocess
import time
from pathlib import Path


def follow(log, command, port):
    path = Path("/sys/bus/usb/devices") / port / (port + ":2.0")
    deadline = time.monotonic() + 240
    step = 0
    address = None
    partial = b""
    while time.monotonic() < deadline:
        line = log.readline()
        if not line:
            time.sleep(0.01)
            continue
        partial += line
        if not partial.endswith(b"\n"):
            continue
        line, partial = partial.rstrip(b"\r\n"), b""
        if line.startswith(b"shiba-ram-init: result="):
            break
        if not line.startswith(b"shiba-ram-init: udc "):
            continue
        if line != f"shiba-ram-init: udc step={step} devices=1 bound=1 active=1".encode():
            raise SystemExit("Unexpected USB checkpoint")
        # Configuration can be visible to the device just before the
        # interface appears in host sysfs. Do not retry a transfer.
        limit = time.monotonic() + 0.45
        while not path.is_dir():
            if time.monotonic() >= limit:
                raise SystemExit("Loopback interface did not appear")
            time.sleep(0.01)
        if time.monotonic() >= limit:
            raise SystemExit("Late loopback interface")
        time.sleep(0.08)
        result = subprocess.run([*command, port], stdout=subprocess.PIPE, check=True, timeout=0.85)
        if not re.fullmatch(rb"[1-9][0-9]{0,2}\n", result.stdout):
            raise SystemExit("Invalid USB device number")
        # The freezer leaves the connection alone. Each real device PM
        # callback should cause a disconnect and a fresh enumeration.
        if step and (result.stdout == address) != (step == 1):
            raise SystemExit("Unexpected USB enumeration sequence")
        address = result.stdout
        print(f"step={step} bytes=65536", flush=True)
        step += 1
        if step == 7:
            return
    raise SystemExit("Missing loopback checkpoint")


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("capture", type=Path)
    args.add_argument("port")
    args.add_argument("helper", type=Path)
    args.add_argument("--sudo", action="store_true", help="run only the compiled helper via sudo -n")
    options = args.parse_args()
    if not re.fullmatch(r"[1-9][0-9]*-[1-9][0-9]*(?:\.[1-9][0-9]*)*", options.port):
        args.error("expected an exact USB port such as 2-1.3")
    cmd = ["sudo", "-n", "--"] if options.sudo else []
    with options.capture.open("rb") as stream:
        stream.seek(0, 2)
        follow(stream, [*cmd, str(options.helper.resolve(strict=True))], options.port)
