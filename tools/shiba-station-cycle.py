#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise station stop and restart on the installed root, optionally freezing tasks."""

import fcntl
import os
from pathlib import Path
import re
import resource
import runpy
import subprocess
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


PORT = Path("/sys/bus/platform/devices/13120000.pcie")
PCI = Path("/sys/bus/pci/devices")
POWER = Path("/sys/power")
WATCHDOG = Path("/sys/class/watchdog/watchdog0")
THAWED = Path("/run/shiba-phosh-thawed")
PHOSH = {"phosh-cycle": "--wifi-resume", "phosh-power-cycle": "--wifi-resume-power"}
REJOIN = {"phosh-rejoin": "--wifi-cycles", "phosh-power-rejoin": "--wifi-cycles-power"}


def watchdog():
    require((WATCHDOG / "state").read_text().strip() == "active")
    require(int((WATCHDOG / "timeleft").read_text()) >= 35)


def idle(station, number):
    require(not station["active"]() and not station["SYS"].exists())
    require(not any(PCI.iterdir()))
    require(not (station["RUN"] / "awake-attempt").exists())
    require(int((PORT / "ram_idle").read_text()) == number)


def freeze(station, number):
    idle(station, number)
    os.sync()
    watchdog()
    # freeze_timeout_msecs applies to each wait separately. Keep the
    # default outside this one write, even if a task refuses to stop.
    timeout = POWER / "pm_freeze_timeout"
    original = timeout.read_text()
    require(original.strip() == "20000")
    try:
        timeout.write_text("2000\n")
        require(timeout.read_text().strip() == "2000")
        start = time.monotonic()
        require((PORT / "freezer_test").write_text("freeze\n") == 7)
        elapsed = time.monotonic() - start
    finally:
        timeout.write_text(original)
        require(timeout.read_text() == original)
    require(1 <= elapsed < 12)
    watchdog()
    idle(station, number)


def rejoin_history(log, number):
    # Reject a replay even when the total number of stations looks right.
    active = b"shiba wlan: activation complete"
    expected = [active]
    for i in range(1, number):
        expected.extend([b"radio cycle=%d irq=1 drained=1 restored=1" % i,
                         b"phosh idle cycle=%d begin" % i,
                         b"phosh freezer thawed host idle",
                         b"phosh Wi-Fi restart after thaw", active])
    events = re.findall(rb"(?:shiba wlan: activation complete|radio cycle=|phosh idle cycle=|"
                        rb"phosh freezer thawed|phosh Wi-Fi restart).*", log)
    require(events == expected)


def milliseconds(value):
    # /proc/uptime is in centiseconds. Avoid floating point rounding.
    require(re.fullmatch(rb"[0-9]+\.[0-9]{2}", value))
    return int(value.replace(b".", b"")) * 10


def uptime():
    raw = (PROC / "uptime").read_bytes()
    match = re.fullmatch(rb"(\S+) [0-9]+\.[0-9]{2}\n", raw)
    require(match)
    return milliseconds(match[1])


def thaw_timestamp(report):
    line, = (line for line in report.split(b"\n") if b"Thaw uptime" in line)
    require(line.startswith(b"Thaw uptime="))
    return milliseconds(line.removeprefix(b"Thaw uptime="))


def phosh_freeze(station, script, mode, number):
    # The runner handles the display, storage checks and watchdog reload.
    # Pass neither the private input nor the station locks to its shell.
    idle(station, number)
    timed = mode in REJOIN
    options = [REJOIN[mode], str(number)] if timed else [PHOSH[mode]]
    result = subprocess.run(
        ["systemd-inhibit", "--what=handle-power-key", "--mode=block",
         "--who=shiba-keys", "--why=WiFi-resume", "bash", "-s", "--", *options],
        check=True, timeout=255, input=script, stderr=subprocess.DEVNULL,
        stdout=subprocess.PIPE if timed else subprocess.DEVNULL)
    idle(station, number)
    watchdog()
    require((POWER / "pm_freeze_timeout").read_text().strip() == "20000")
    require(THAWED.is_dir() and not THAWED.is_symlink())
    if timed:
        return thaw_timestamp(result.stdout)


def freezer_cycle(boot, station, wifi, number, locks, stream, folder, *, phosh=None):
    # This temporary kernel cannot use B's provisioned station credential.
    # Consume the whole USB request before interrupting the connection.
    require(1 <= number <= 7 and (PORT / "freezer_test").is_file())
    require(not (POWER / "state").read_text().strip())
    attempt = station["RUN"] / "awake-attempt"
    require(not attempt.exists() and not attempt.is_symlink())
    timed = phosh in REJOIN
    if phosh is not None:
        if timed:
            require(number <= 3 and (number == 1 or phosh == "phosh-rejoin"))
            timing = folder / "timing"
            require(not timing.exists() and not timing.is_symlink())
        else:
            require(phosh in PHOSH and number == 1)
        runner = folder / "freezer"
        require(runner.is_file() and not runner.is_symlink())
        # The SSH relay removes its temporary directory on disconnect.
        # Acquire the whole runner before we take the station offline.
        script = runner.read_bytes()
        require(script)
        require(not THAWED.exists() and not THAWED.is_symlink())
    require((POWER / "pm_freeze_timeout").read_text().strip() == "20000")
    watchdog()
    stop = (folder / "stop").read_text()
    start = (folder / "start").read_text()
    layout = wifi["layout"]()
    size = sum(layout.values()) + 64 * (len(layout) + 2)
    frames = stream.read(size)
    boot["validate_frames"](frames, layout)
    profile = stream.read(512)
    require(0 < len(profile) < 512)
    station["validate"](profile)

    def radio(script, data):
        # Reuse the worker's open file descriptions. The scripts verify
        # both descriptors and reassert the two locks before touching PCI.
        # Send TERM to the process group first so the driver's shell can
        # restore the firmware path and clear its private staging files.
        subprocess.run(["timeout", "--kill-after=8s", "55s", "bash", "-c",
                        script, "shiba-freezer", *map(str, locks)],
                       input=data, pass_fds=locks, check=True, timeout=65,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    require(station["active"]() and station["ONLINE"].is_file())
    station["owned"]()
    station["guard_ssh"]()
    require(station["ready"]() and not station["CONFIG"].exists())
    index = station["identity"]()
    original = invocation(station)
    # A duplicate request may have passed the USB guard before another
    # worker completed. Check again under both locks before stopping Wi-Fi.
    log = station["run"]("dmesg")
    require(log.count(b"shiba wlan: activation complete") == number)
    require(log.count(b"task freezer cycle=") == (0 if phosh else number - 1))
    if timed:
        rejoin_history(log, number)
    elif phosh is not None:
        require(not any(marker in log for marker in (
            b"phosh idle cycle=", b"phosh freezer ", b"phosh Wi-Fi restart", b"radio cycle=")))
    station["stop"]()
    offline(station, index)
    radio(stop, b"")
    if phosh is None:
        freeze(station, number)
    else:
        thaw = phosh_freeze(station, script, phosh, number)
    if timed:
        restart = uptime()
        require(restart >= thaw)
    radio(start, frames)
    if timed:
        activated = uptime()
        require(activated >= restart)
    if phosh is not None:
        require(not THAWED.exists() and not THAWED.is_symlink())
    require(station["identity"]() != index)
    station["launch"](profile, online=True, boot=True)
    del profile
    station["wait_for"](station["ready"], 60)
    if timed:
        ready = uptime()
        require(ready >= activated)
    require(station["identity"]() != index and invocation(station) != original)
    require(station["ONLINE"].is_file() and not station["CONFIG"].exists())
    station["guard_ssh"]()
    if timed:
        with timing.open("xb") as out:
            os.fchmod(out.fileno(), 0o600)
            out.write(b"%d %d %d\n" % (restart - thaw, activated - restart, ready - activated))


def cycle_arguments(args):
    if len(args) == 2:
        require(args[0] in REJOIN and args[1] in ("1", "2", "3"))
        require(args[0] != "phosh-power-rejoin" or args[1] == "1")
        return args[0], int(args[1])
    require(len(args) == 1)
    if args[0] in PHOSH:
        return args[0], 1
    return None, int(args[0])


def main():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    require(len(sys.argv) in (2, 3, 4) and os.environ.get("INVOCATION_ID"))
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
        if len(sys.argv) == 2:
            cycle(boot, station, wifi)
        else:
            phosh, number = cycle_arguments(sys.argv[2:])
            freezer_cycle(boot, station, wifi, number,
                          (provision.fileno(), operation.fileno()),
                          sys.stdin.buffer, Path(__file__).parent, phosh=phosh)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit(1)
