#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Report Shiba's enrollment blockers for one completed USB provider boot.

Return 3 for a measured but unqualified development boot, 1 for incomplete
evidence. No input authorizes enrollment or changes the device.
"""
import argparse
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys

tools = Path(__file__).resolve().parent
uart = runpy.run_path(str(tools / "shiba-handheld-uart.py"))
require = uart["require"]
FB = re.compile(rb"\[ *[0-9]+\.[0-9]+\] \[I\] \[FB\] (.+)")
FIELDS = (b"product", b"is-userspace", b"unlocked", b"current-slot")


def boot_status(log):
    """Require two adjacent rounds of matched queries before one USB boot."""
    prefix, linux, rest = log.partition(b"Linux version ")
    require(linux and b"[FB] Accept cmd:" not in rest, "ambiguous USB boot")
    events = []
    lines = prefix.split(b"\n")
    for i, line in enumerate(lines):
        if b"[FB] Accept cmd:" not in line:
            continue
        match = FB.fullmatch(line)
        require(match is not None, "malformed fastboot request")
        command = match[1].removeprefix(b"Accept cmd:")
        if command.startswith(b"getvar:"):
            name = command[7:]
            if name not in FIELDS:
                continue
            answer = FB.fullmatch(lines[i + 1]) if i + 1 < len(lines) else None
            require(answer and answer[1].startswith(b"OKAY"), "missing fastboot response")
            events.append((name, answer[1][4:]))
        elif re.fullmatch(rb"download:[0-9a-fA-F]{8}", command):
            events.append((b"download", b""))
        else:
            require(command == b"boot", "unexpected fastboot action")
            answer = FB.fullmatch(lines[i + 1]) if i + 1 < len(lines) else None
            require(answer and answer[1] == b"OKAY", "USB boot not accepted")
            events.append((b"boot", b""))
    require(tuple(k for k, _ in events) == FIELDS * 2 + (b"download", b"boot"),
            "expected two preflights and one USB boot")
    require(events[:4] == events[4:8], "inconsistent fastboot reads")
    info = dict(events[:4])
    require(info[b"product"] == b"shiba" and info[b"is-userspace"] == b"no",
            "wrong product or fastboot mode")
    require(info[b"unlocked"] in (b"yes", b"no") and info[b"current-slot"] in (b"a", b"b"),
            "unknown lock or slot state")
    return info[b"unlocked"] == b"yes", info[b"current-slot"].decode("ascii")


def collect(pin):
    # Pin the installed system. The per-boot Dropbear record links this
    # installed session to the particular private serial capture.
    command = ["ssh", "-F", "/dev/null", "-T", "-e", "none", "-b", "172.16.88.1",
               "-i", str(Path.home() / ".ssh/id_ed25519"), "-o", "IdentitiesOnly=yes",
               "-o", "PreferredAuthentications=publickey", "-o", "BatchMode=yes",
               "-o", "ConnectTimeout=5", "-o", "StrictHostKeyChecking=yes",
               "-o", "HostKeyAlgorithms=ssh-ed25519", "-o", "GlobalKnownHostsFile=/dev/null",
               "-o", f"UserKnownHostsFile={pin}", "root@172.16.88.2", "bash -s"]
    script = (tools / "shiba-keymint-inventory.sh").read_bytes()
    response = subprocess.run(command, input=script + b"\ncat /run/boot/ssh-host-key\n",
                              timeout=35, capture_output=True)
    require(response.returncode == 0 and len(response.stdout) <= 4096,
            "pinned SSH or installed root check failed")
    return response.stdout


def report(log, installed, response):
    unlocked, slot = boot_status(log)
    layout, state, record = response.split(b"\n", 2)
    require(layout in (b"layout=single-bound-argon2id", b"layout=review-required")
            and state in (b"verifiedbootstate=absent", b"verifiedbootstate=present"),
            "unexpected inventory")
    uart["check_capture"](log, installed, "storage-follow-6", boot_record=record)
    ready = b"Shiba KeyMint RAM volume ready"
    removed = b"Shiba KeyMint RAM volume removed"
    require(log.count(ready) == log.count(removed) == 1 and
            log.index(b"* Mobile NixOS stage-1 *") < log.index(ready) <
            log.index(removed) < log.index(uart["BANNER"]), "incomplete test cleanup")
    # These are observations, never verified claims about an authorized OS.
    return [
        "Shiba USB provider boot matched both SSH identities",
        "Bootloader " + ("unlocked" if unlocked else "reports locked") + f", slot {slot.upper()}",
        "Linux androidboot.verifiedbootstate " + ("absent" if state.endswith(b"absent") else "present"),
        ("LUKS2 slot 0 bound, Argon2id, no tokens" if layout.endswith(b"single-bound-argon2id")
         else "LUKS2 layout requires review"),
        "Enrollment blocked. This USB diagnostic has no approved boot identity or rollback policy.",
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="private UART log of this single USB boot")
    parser.add_argument("--installed-known-hosts", type=Path, required=True)
    args = parser.parse_args()
    try:
        pin = args.installed_known_hosts.absolute()
        require(re.fullmatch(r"/[a-zA-Z0-9_./-]+", str(pin)), "unsupported pin path")
        installed = uart["known"](pin)
        log = uart["private_file"](args.capture, 16 * 1024 * 1024)
        boot_status(log)
        result = report(log, installed, collect(pin))
    except (ValueError, OSError, subprocess.SubprocessError):
        print("Enrollment blocked. Check the single-boot capture, installed SSH pin and root layout.",
              file=sys.stderr)
        return 1
    print(*result, sep="\n")
    return 3


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
