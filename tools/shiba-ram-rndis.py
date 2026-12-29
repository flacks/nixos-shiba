#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Follow a trusted serial capture and verify one fresh USB SSH echo per stage."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time
import os
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import shiba_ram_rndis as archive


HOST = "172.16.88.1"
PHONE = "172.16.88.2"
ALIAS = "shiba-ram-rndis"
CHECKPOINT = b"shiba-ram-init: udc "
KEY = b"shiba-ram-ssh: host "
REPLUG = b"shiba-ram-init: replug "


def field(directory, name):
    return (directory / name).read_text().strip()


def present(port):
    """Check the USB device itself, independent of its interface and carrier."""
    try:
        (Path("/sys/bus/usb/devices") / port).lstat()
    except FileNotFoundError:
        return False
    return True


def endpoint(port):
    """Wait for the matching driver, carrier and automatic /30 address."""
    device = Path("/sys/bus/usb/devices") / port
    interface = device / (port + ":1.0")
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        time.sleep(0.05)
        try:
            names = list((interface / "net").iterdir())
            if not names:
                continue
            link, = names
            if (field(device, "idVendor") != "1d6b" or field(device, "idProduct") != "0104" or
                    field(device, "product") != "google-shiba" or field(device, "serial") != "shiba-mobile" or
                    field(device, "speed") != "480" or field(device, "bConfigurationValue") != "1" or
                    (interface / "driver").resolve(strict=True).name != "rndis_host" or
                    field(link, "address") != "02:68:00:00:00:01"):
                raise SystemExit("Unexpected USB network device")
            if field(link, "carrier") != "1":
                continue
            iface = link.name
            index = int(field(link, "ifindex"))
            address = int(field(device, "devnum"))
            info = json.loads(subprocess.check_output(
                ["ip", "-j", "-4", "addr", "show", "dev", iface], timeout=1))
            if not info or info[0]["ifindex"] != index or not any(
                    a["local"] == HOST and a["prefixlen"] == 30 for a in info[0]["addr_info"]):
                continue
            route, = json.loads(subprocess.check_output(
                ["ip", "-j", "route", "get", PHONE, "from", HOST], timeout=1))
            if route["dev"] != iface or "gateway" in route:
                raise SystemExit("Unexpected USB network route")
            return address, index
        except FileNotFoundError:
            continue
        except OSError as exc:
            # Reading carrier before the host brings the interface up.
            if exc.errno != 22:
                raise
    raise SystemExit("Timed out waiting for RNDIS, carrier or workstation address")


def echo(session, pin):
    payload = os.urandom(65536)
    command = ["ssh", "-F", "/dev/null", "-T", "-b", HOST, "-p", "2222", "-i", str(session / "client")]
    for option in ("BatchMode=yes", "IdentitiesOnly=yes", "IdentityAgent=none", "ConnectTimeout=3",
                   "ConnectionAttempts=1", "StrictHostKeyChecking=yes", "HostKeyAlgorithms=ssh-ed25519",
                   "GlobalKnownHostsFile=/dev/null", "UpdateHostKeys=no", "HostKeyAlias=" + ALIAS,
                   "UserKnownHostsFile=" + str(pin)):
        command.extend(["-o", option])
    result = subprocess.run([*command, "root@" + PHONE, "shiba-rndis-echo"], input=payload,
                            capture_output=True, timeout=6)
    if result.returncode:
        raise SystemExit(f"USB SSH exited with status {result.returncode}")
    if result.stdout != payload:
        raise SystemExit("USB SSH echo mismatch")


def follow(stream, port, session, pin, *, tcpm=False, replug=False, managed=False, touch_wake=False):
    if sum((tcpm, replug, managed, touch_wake)) > 1:
        raise SystemExit("Conflicting RNDIS profiles")
    if touch_wake:
        profile, steps, replug_step = 42, 3, None
    elif managed:
        profile, steps, replug_step = 41, 8, 2
    elif replug:
        profile, steps, replug_step = 40, 8, 7
    else:
        profile, steps, replug_step = (39 if tcpm else 38), 7, None
    release = f"Linux version 7.3.11-shiba-ram-sleep{profile} ".encode()
    deadline = time.monotonic() + (300 if touch_wake else 240)
    step = 0
    started = pinned = False
    waiting = detached = reattached = False
    absent_since = None
    detached_irq = None
    seen = []
    partial = b""
    while time.monotonic() < deadline:
        # The adapter stops relaying UART while it is out of the handset.
        # Observe removal on the paired USB port before trusting a new link.
        if waiting and not detached:
            now = time.monotonic()
            if present(port):
                if absent_since is not None:
                    raise SystemExit("USB removal lasted less than one second")
            elif absent_since is None:
                absent_since = now
                deadline = now + 35
            elif now - absent_since >= 1:
                detached = True
                print("detached=1", flush=True)
        line = stream.readline()
        if not line:
            time.sleep(0.01)
            continue
        partial += line
        if not partial.endswith(b"\n"):
            continue
        line, partial = partial.rstrip(b"\r\n"), b""
        if line.startswith(b"Linux version "):
            if started or not line.startswith(release):
                raise SystemExit("Unexpected boot during USB test")
            started = True
        if line.startswith(KEY):
            public = line[len(KEY):]
            if not started or pinned or not re.fullmatch(archive.PUBLIC, public):
                raise SystemExit("Unexpected serial host key")
            with pin.open("xb") as f:
                f.write(ALIAS.encode() + b" " + public + b"\n")
            pinned = True
        if line.startswith(b"shiba-ram-init: result="):
            break
        if line.startswith(REPLUG):
            if step != replug_step or reattached:
                raise SystemExit("Unexpected replug checkpoint")
            if not waiting:
                if line != REPLUG + b"wait=180" or not present(port):
                    raise SystemExit("Missing attached USB device or replug cue")
                waiting = True
                deadline = time.monotonic() + 180
            elif detached_irq is None:
                match = re.fullmatch(REPLUG + rb"detached irq=([1-9][0-9]{0,9}) down_ms=([1-9][0-9]{3,4})", line)
                if not detached or not match or int(match[1]) > 2147483647 or int(match[2]) >= 25000:
                    raise SystemExit("Unexpected detach report")
                detached_irq = match[1]
            else:
                if not re.fullmatch(REPLUG + b"managed irq=" + detached_irq + rb" cc=0x(?:13|1c)", line):
                    raise SystemExit("Unexpected managed connection")
                reattached = True
            continue
        if not line.startswith(CHECKPOINT):
            continue
        if (not pinned or (step == replug_step and not reattached) or
                line != CHECKPOINT + f"step={step} devices=1 bound=1 active=1".encode()):
            raise SystemExit("Unexpected RNDIS checkpoint")
        current = endpoint(port)
        # Only the freezer control preserves both identifiers. The touch
        # profile starts with a real timer wake and finishes with Power.
        freezer = step == 1 and not touch_wake
        if any((a == b) != freezer for prior in seen for a, b in zip(prior, current)):
            raise SystemExit("Unexpected RNDIS enumeration sequence")
        echo(session, pin)
        seen.append(current)
        print(f"step={step} bytes=65536", flush=True)
        if managed and step == replug_step:
            # The five device PM cycles start after the authenticated replug.
            deadline = time.monotonic() + 120
        step += 1
        if step == steps:
            return
    raise SystemExit("Missing RNDIS checkpoint")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    profile = parser.add_mutually_exclusive_group()
    profile.add_argument("--tcpm", action="store_true", help="Require the TCPM handoff profile (39)")
    profile.add_argument("--replug", action="store_true", help="Require a physical USB replug after resume (40)")
    profile.add_argument("--managed", action="store_true", help="Require a physical USB replug before device PM (41)")
    profile.add_argument("--touch-wake", action="store_true", help="Check USB after timer and Power wakes (42)")
    parser.add_argument("session", type=Path)
    parser.add_argument("capture", type=Path)
    parser.add_argument("port")
    args = parser.parse_args()
    if not re.fullmatch(r"[1-9][0-9]*-[1-9][0-9]*(?:\.[1-9][0-9]*)*", args.port):
        parser.error("expected an exact USB port such as 2-1.3")
    archive.entries(args.session)
    with tempfile.TemporaryDirectory(dir=args.session) as tmp, args.capture.open("rb") as log:
        log.seek(0, 2)
        follow(log, args.port, args.session, Path(tmp) / "pin",
               tcpm=args.tcpm, replug=args.replug, managed=args.managed, touch_wake=args.touch_wake)
