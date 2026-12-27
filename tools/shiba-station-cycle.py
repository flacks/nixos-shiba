#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise station stop and resume under systemd on an awake, provisioned Pixel."""

import fcntl
import os
from pathlib import Path
import re
import resource
import runpy
import sys
import time


PROC = Path("/proc")


def require(ok):
    if not ok:
        raise ValueError


def invocation(station):
    unit = station["UNIT"]
    pid = station["run"]("systemctl", "show", "-p", "MainPID", "--value", unit).strip()
    require(re.fullmatch(rb"[1-9][0-9]*", pid))
    cmdline = (PROC / pid.decode() / "cmdline").read_bytes().split(b"\0")
    require(cmdline[-3:] == [os.fsencode(station["SELF"]), b"_serve", b""])
    value = station["run"]("systemctl", "show", "-p", "InvocationID", "--value", unit).strip()
    require(re.fullmatch(rb"[0-9a-f]{32}", value) and value != b"0" * 32)
    return value


def offline(station, index):
    net = station["NET"]
    require(not station["active"]() and station["identity"]() == index)
    require(not int((station["SYS"] / "flags").read_text(), 0) & 1)
    require(not any(station[name].exists() for name in ("CONFIG", "INDEX", "ONLINE", "ROUTED")))
    require(not (station["CONTROL"] / net).exists() and not station["OTHER"].exists())
    require(not any(dev == net for dev, _, _ in station["addresses"]()))
    require(not station["defaults"]())
    # stop() removed the lease manager's saved ifindex. Use the index
    # captured before shutdown to identify the resolver link instead.
    dns = station["run"]("resolvectl", "dns", net).decode().strip()
    require(dns == f"Link {index} ({net}):")
    station["guard_ssh"]()


def cycle(boot, station, wifi):
    # Both the deployment lock and the station lock are held throughout.
    # Use the installed helper's API directly to avoid locking recursively.
    boot["check_installed"](wifi)
    notes = boot["NOTES"].read_bytes()
    state = boot["STATE"]
    require(len(notes) == 84 and (state / "kernel").read_bytes() == boot["digest"](notes))
    require(station["active"]() and station["ONLINE"].is_file())
    station["owned"]()
    station["guard_ssh"]()
    require(station["ready"]() and not station["CONFIG"].exists())
    index = station["identity"]()
    original = invocation(station)

    # Fail before disrupting a working connection if the provisioned
    # credential cannot be used. Never send it over the management link.
    profile = boot["crypt"]("decrypt", (state / "station.cred").read_bytes())
    try:
        station["validate"](profile)
        # A DHCP deconfiguration or an external service restart can happen
        # while systemd-creds runs, independently of our two locks.
        station["owned"]()
        require(station["identity"]() == index and station["ONLINE"].is_file())
        require(station["active"]() and station["ready"]() and invocation(station) == original)
        station["stop"]()
        offline(station, index)
        time.sleep(5)
        offline(station, index)
        station["launch"](profile, online=True, boot=True)
    finally:
        del profile

    # A missing AP should fail this test without killing the new
    # supplicant. It can still associate when the AP returns.
    station["wait_for"](station["ready"], 60)
    require(invocation(station) != original and station["identity"]() == index)
    require(station["ONLINE"].is_file() and not station["CONFIG"].exists())
    station["guard_ssh"]()


def main():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    require(len(sys.argv) == 2 and os.environ.get("INVOCATION_ID"))
    base = Path(sys.argv[1])
    require(re.fullmatch(r"/nix/store/[a-z0-9]{32}-shiba-station-tools", str(base)))
    boot = runpy.run_path(str(base / "bin/shiba-wifi-boot"))
    station = runpy.run_path(str(base / "bin/shiba-station"))
    wifi = runpy.run_path(str(base / "libexec/shiba-wifi.py"))
    require(Path("/").stat().st_dev == boot["STATE"].parent.stat().st_dev ==
            Path("/dev/mapper/mobile-root").stat().st_rdev)
    station["runtime"]()
    with (station["RUN"] / "provision.lock").open("a") as provision, \
            (station["RUN"] / "lock").open("a") as operation:
        for lock in (provision, operation):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        cycle(boot, station, wifi)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit(1)
