#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise station stop and restart on the installed root, optionally freezing tasks."""

import contextlib
from concurrent.futures import ThreadPoolExecutor
import fcntl
import json
import os
from pathlib import Path
import re
import resource
import runpy
import select
import signal
import stat
import subprocess
import sys
import time


PROC = Path("/proc")
SYS = Path("/sys")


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
ENDURANCE = "phosh-endurance"
UNPLUGGED = "phosh-unplugged"
CALLBACKS = "phosh-wifi-callbacks"
CALLBACKS_POWER = "phosh-wifi-callbacks-power"
CALLBACKS_UNPLUGGED = "phosh-wifi-callbacks-unplugged"
UNPLUGGED_POWER = "phosh-wifi-callbacks-unplugged-power"
METER = "phosh-wifi-meter"
METER_LONG = "phosh-wifi-meter-long"
TICKS = "phosh-wifi-ticks"
DOMAINS = "phosh-wifi-domains"
GPU_METER = "phosh-wifi-gpu-meter"
MAIN_METER = "phosh-wifi-main-meter"
LONG_METERS = (METER_LONG, TICKS, DOMAINS, GPU_METER, MAIN_METER)
METERS = (METER, *LONG_METERS)
UNPLUGGED_MODES = (UNPLUGGED, CALLBACKS_UNPLUGGED, UNPLUGGED_POWER, *METERS)
FIRST_KEY = ("phosh-power-rejoin", CALLBACKS_POWER, UNPLUGGED_POWER)
ENDURANCE_ROUNDS = 30
NUMBERED = {**REJOIN, ENDURANCE: "--wifi-endurance", UNPLUGGED: "--wifi-unplugged",
            CALLBACKS: "--wifi-callbacks", CALLBACKS_POWER: "--wifi-callbacks-power",
            CALLBACKS_UNPLUGGED: "--wifi-callbacks-unplugged",
            UNPLUGGED_POWER: "--wifi-callbacks-unplugged-power", METER: "--wifi-meter",
            METER_LONG: "--wifi-meter-long", TICKS: "--wifi-ticks", DOMAINS: "--wifi-domains",
            GPU_METER: "--wifi-gpu-meter", MAIN_METER: "--wifi-main-meter"}
STANDBY = ("phosh-standby", "phosh-power-standby", ENDURANCE, *UNPLUGGED_MODES, CALLBACKS, CALLBACKS_POWER)
FEED_WINDOW_MS = 36000
EARLY_START_SECONDS = 42


def timeleft():
    require((WATCHDOG / "state").read_text().strip() == "active")
    raw = (WATCHDOG / "timeleft").read_text().strip()
    require(re.fullmatch(r"[1-9]|[1-5][0-9]|60", raw))
    return int(raw)


def watchdog():
    require(timeleft() >= 35)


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


def thaw_timestamp(report, label=b"Thaw"):
    marker = label + b" uptime"
    line, = (line for line in report.split(b"\n") if marker in line)
    require(line.startswith(marker + b"="))
    return milliseconds(line.removeprefix(marker + b"="))


def handoff(report, *, pre_thaw=False):
    line, = (line for line in report.split(b"\n") if b"Watchdog seconds" in line)
    match = re.fullmatch(rb"Watchdog seconds before=([0-9]{2}) after=([0-9]{2}) handoff=([0-9]{2})", line)
    require(match)
    before, after, left = map(int, match.groups())
    require(57 <= before <= 60 and 30 < after < before)
    if pre_thaw:
        # This sample was taken before PID 1 could reload the watchdog.
        # Wait for that reload before starting the radio.
        require(after <= 41 and left > after and left >= 35)
    require(left <= 60 and (left > after or left >= EARLY_START_SECONDS))
    # The after sample stays the reference across the handoff. A tick up
    # relative to a later, lower sample would be a weaker test.
    return after if left <= after else None


def observe_reload(after, verified):
    # PID 1 remains the sole feeder. Bound the entire observation from
    # verification, including time already spent in the shell.
    while True:
        left = timeleft()
        now = uptime()
        require(verified <= now <= verified + FEED_WINDOW_MS)
        if left > after:
            require(left >= 35)
            return now
        time.sleep(0.25)


@contextlib.contextmanager
def join_deadline(pending, verified):
    # Station launch and association have their own longer timeouts.
    # They must not hide a missed feed. The worker runs on the main
    # thread and has already disarmed its input timeout.
    def expired(*_):
        # An OSError would be swallowed by the station's association poll.
        require(pending.done() and not pending.cancelled() and pending.exception() is None)

    remaining = (verified + FEED_WINDOW_MS - uptime()) // 1000
    require(remaining > 0)
    previous = signal.signal(signal.SIGALRM, expired)
    try:
        signal.alarm(remaining)
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def phosh_freeze(station, script, mode, number, detached):
    # The detached worker can keep watching for the reload after thaw.
    # Pass neither the private input nor the station locks to its shell.
    idle(station, number)
    timed = mode in NUMBERED
    options = [NUMBERED[mode], str(number)] if timed else [PHOSH[mode]]
    if detached:
        require(timed)
        options.append("--observe-reload")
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
        labels = (b"Thaw", b"Verified", b"Handoff") if detached else (b"Thaw",)
        stamps = [thaw_timestamp(result.stdout, label) for label in labels]
        require(stamps == sorted(stamps))
        return stamps, handoff(result.stdout, pre_thaw=mode in LONG_METERS) if detached else None
    return [], None


def preflight(station, number, phosh, *, detached=False):
    require(1 <= number <= (ENDURANCE_ROUNDS if phosh == ENDURANCE else 7))
    require((PORT / "freezer_test").is_file())
    require(not (POWER / "state").read_text().strip())
    attempt = station["RUN"] / "awake-attempt"
    require(not attempt.exists() and not attempt.is_symlink())
    if phosh is not None:
        if phosh == ENDURANCE:
            require(detached)
        elif phosh == CALLBACKS_POWER:
            require(detached and number == 1)
        elif phosh in (*UNPLUGGED_MODES, CALLBACKS):
            require(detached and number <= 3)
        elif phosh in REJOIN:
            require(number <= 3 and (number == 1 or phosh == "phosh-rejoin"))
        else:
            require(phosh in PHOSH and number == 1)
        require(not THAWED.exists() and not THAWED.is_symlink())
    require((POWER / "pm_freeze_timeout").read_text().strip() == "20000")
    watchdog()


def inputs(boot, station, wifi, stream):
    # The trial must consume the complete request before interrupting the
    # connection. It cannot use B's provisioned station credential.
    layout = wifi["layout"]()
    size = sum(layout.values()) + 64 * (len(layout) + 2)
    frames = stream.read(size)
    boot["validate_frames"](frames, layout)
    profile = stream.read(512)
    require(0 < len(profile) < 512)
    station["validate"](profile)
    return frames, profile


def station_state(station, number, phosh):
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
    if phosh in NUMBERED:
        rejoin_history(log, number)
    elif phosh is not None:
        require(not any(marker in log for marker in (
            b"phosh idle cycle=", b"phosh freezer ", b"phosh Wi-Fi restart", b"radio cycle=")))
    return index, original


def radio(locks, script, data, *, pending=False):
    # Reuse the worker's open file descriptions. The scripts verify
    # both descriptors and reassert the two locks before touching PCI.
    # Send TERM to the process group first so the driver's shell can
    # restore the firmware path and clear its private staging files.
    # While the feed is pending leave margin for cleanup even if the
    # activation command times out. Keep the normal timeout after proof.
    limit = 12 if pending else 55
    subprocess.run(["timeout", "--kill-after=8s", f"{limit}s", "bash", "-c",
                    script, "shiba-freezer", *map(str, locks)],
                   input=data, pass_fds=locks, check=True, timeout=limit + 10,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run_round(station, locks, number, phosh, scripts, data, *, expected=None, stage=None):
    index, original = station_state(station, number, phosh)
    detached = expected is not None
    if detached:
        require((index, original) == expected)
    power = detached and number == 1 and phosh in FIRST_KEY
    reader = side_key(scripts["keys"], power=True) if power else contextlib.nullcontext()
    with reader:
        station["stop"]()
        offline(station, index)
        radio(locks, scripts["stop"], b"")
        if phosh is None:
            freeze(station, number)
            stamps, after = [], None
        else:
            if stage:
                stage("freeze", number)
            stamps, after = phosh_freeze(station, scripts["freezer"], phosh, number, detached)

    with contextlib.ExitStack() as scope:
        if stage:
            stage("radio-start", number)
        pending = None
        if detached:
            verified, observed = stamps[1:]
            require(observed <= verified + FEED_WINDOW_MS)
            left = timeleft()
            if after is not None:
                if left < EARLY_START_SECONDS or left > after:
                    # The margin changed while the shell was exiting.
                    observed = observe_reload(after, verified)
                    left = timeleft()
                else:
                    executor = scope.enter_context(ThreadPoolExecutor(max_workers=1))
                    pending = executor.submit(observe_reload, after, verified)
            require(left >= 35)
        if stamps:
            stamps.append(uptime())
            require(stamps[-1] >= stamps[-2])
        if pending is not None:
            # Leave the full 22 s activation timeout inside the feed window.
            require(stamps[-1] - verified < FEED_WINDOW_MS - 22000)
        radio(locks, scripts["start"], data[0], pending=pending is not None)
        if stamps:
            stamps.append(uptime())
            require(stamps[-1] >= stamps[-2])
        if phosh is not None:
            require(not THAWED.exists() and not THAWED.is_symlink())
        if stage:
            stage("rejoin", number)
        if pending is not None:
            if pending.done() or timeleft() < 35:
                observed = pending.result()
            else:
                scope.enter_context(join_deadline(pending, verified))
        if detached:
            watchdog()
        join_station(station, data[1], index, original, stamps, detached)
        if pending is not None:
            observed = pending.result()
    if stamps:
        require(stamps == sorted(stamps))
        intervals = [b - a for a, b in zip(stamps, stamps[1:])]
        if detached:
            intervals.extend([observed - stamps[0], left])
        return b" ".join(str(value).encode() for value in intervals) + b"\n"


def join_station(station, profile, index, original, stamps, detached):
    require(station["identity"]() != index)
    station["launch"](profile, online=True, boot=True)
    if detached:
        station["wait_for"](station["associated"], 60)
        stamps.append(uptime())
    station["wait_for"](station["ready"], 60)
    if stamps:
        stamps.append(uptime())
    require(station["identity"]() != index and invocation(station) != original)
    require(station["ONLINE"].is_file() and not station["CONFIG"].exists())
    station["guard_ssh"]()


def public_script(path):
    require(path.is_file() and not path.is_symlink())
    data = path.read_bytes()
    require(data and b"\0" not in data)
    return data


def publish(path, data):
    with path.open("xb") as out:
        os.fchmod(out.fileno(), 0o600)
        out.write(data)


def freezer_cycle(boot, station, wifi, number, locks, stream, folder, *, phosh=None):
    preflight(station, number, phosh)
    # The SSH relay removes its temporary directory on disconnect.
    # Acquire all scripts before taking the station offline.
    scripts = {name: public_script(folder / name).decode() for name in ("stop", "start")}
    if phosh:
        scripts["freezer"] = public_script(folder / "freezer")
    if phosh in REJOIN:
        timing = folder / "timing"
        require(not timing.exists() and not timing.is_symlink())
    result = run_round(station, locks, number, phosh, scripts, inputs(boot, station, wifi, stream))
    if phosh in REJOIN:
        publish(timing, result)


@contextlib.contextmanager
def side_key(script, *, power):
    label, limit, option = ((b"Power", 120, "--power-only") if power else
                            (b"Volume Up", 600, "--volume-up-only"))
    # Keep timeout, Perl and the inhibitor in a single group so an early
    # failure cannot leave the power key captured for the rest of the test.
    command = ["systemd-inhibit", "--what=handle-power-key", "--mode=block", "--who=shiba-keys",
               "--why=WiFi-resume", "timeout", "--foreground", str(limit), "perl", "-", option]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, start_new_session=True) as child:
        try:
            child.stdin.write(script)
            child.stdin.close()
            require(select.select([child.stdout], [], [], 10)[0])
            require(child.stdout.readline() == label + b" capture ready\n")
            yield
            require(child.wait(timeout=limit + 5) == 0)
            require(child.stdout.read() == b"".join(label + suffix + b"\n" for suffix in
                    (b" pressed", b" released", b" pressed and released")))
        finally:
            if child.poll() is None:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGKILL)


def detached_inputs(boot, station, wifi, fifo):
    info = fifo.lstat()
    require(stat.S_ISFIFO(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o600)
    require(info.st_uid == os.geteuid() and info.st_nlink == 1)

    def expired(*_):
        raise TimeoutError

    # Bound both the blocking FIFO open and payload read if the SSH relay
    # disappears. Close the input before advertising readiness.
    previous = signal.signal(signal.SIGALRM, expired)
    signal.alarm(60)
    try:
        with fifo.open("rb") as stream:
            return inputs(boot, station, wifi, stream)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def check_network(station, number, phosh):
    def counters():
        stats = station["SYS"] / "statistics"
        return tuple(int((stats / field).read_text()) for field in
                     ("rx_errors", "tx_errors", "rx_dropped", "tx_dropped"))

    current = station_state(station, number, phosh)
    before = counters()
    station["run"]("resolvectl", "query", "--interface=wlan0", "github.com", timeout=15)
    station["run"]("curl", "--interface", "wlan0", "--connect-timeout", "8", "--max-time", "15",
                   "-fsSI", "https://github.com", timeout=18)
    require(before == counters())
    require(current == station_state(station, number, phosh))
    return current


def record(path, values):
    # Keep the last complete observation even if the service is killed.
    temp = path.with_suffix(".tmp")
    publish(temp, (json.dumps(values, sort_keys=True) + "\n").encode())
    temp.replace(path)


def usb_field(path, pattern):
    # Never copy unrecognized device strings or arbitrary exceptions into
    # the diagnostic files. Each permitted field is a single bounded line.
    value = path.read_bytes().decode("ascii")
    require(re.fullmatch(pattern + r"\n", value))
    return value[:-1]


def usb_link():
    return usb_field(SYS / "bus/i2c/devices/20-0025/link",
                     r"(?:armed|managing) irq=[1-9][0-9]{0,9} enabled=1 threads=[0-9]{1,10} "
                     r"cc=[0-9]{1,10} power=[0-9]{1,10} errors=0 faulted=0")


def network_sample():
    # Keep awake readings separate from the three frozen measurements.
    base = SYS / "class/power_supply/shiba-battery"
    def read(name, low, high):
        value = int(usb_field(base / name, r"-?(?:0|[1-9][0-9]{0,7})"))
        require(low <= value <= high)
        return value
    return dict(current_ua=read("current_now", -10000000, 10000000),
                avg_ua=read("current_avg", -10000000, 10000000),
                voltage_uv=read("voltage_now", 3000000, 4600000))


def usb_snapshot():
    tcpm = SYS / "bus/i2c/devices/20-0025"
    udc = SYS / "class/udc/11210000.usb"
    require(list(udc.parent.iterdir()) == [udc])
    return dict(
        link=usb_link(),
        status=usb_field(tcpm / "status", r"cc=0x[0-9a-f]{2} power=0x[0-9a-f]{2} detect=[01] present=[01]"),
        data_path=usb_field(tcpm / "data_path",
                            r"switch=0x[0-9a-f]{2} role=0x[0-9a-f]{2} bc_ctrl=0x[0-9a-f]{2} bc_status=0x[0-9a-f]{2}"),
        udc_state=usb_field(udc / "state", r"(?:not attached|attached|powered|default|addressed|configured|suspended)"),
        udc_speed=usb_field(udc / "current_speed", r"(?:UNKNOWN|high-speed|full-speed|low-speed)"),
        carrier=int(usb_field(SYS / "class/net/usb0/carrier", "[01]")),
        partner=os.path.lexists(SYS / "class/typec/port0-partner"))


def check_unplugged(snapshot, irq, baseline):
    link = snapshot["link"]
    match = re.fullmatch(rf"managing irq={irq} enabled=1 threads=([1-9][0-9]*) cc=([1-9][0-9]*) "
                         r"power=([1-9][0-9]*) errors=0 faulted=0", link)
    require(match and (baseline is None or link == baseline))
    threads, cc, power = map(int, match.groups())
    require(max(cc, power) <= threads < 2**32)
    # Once TCPM owns the sink, both CC pins can read open with or without
    # the controller's toggling bit. Keep the VBUS check exact in both cases.
    require(snapshot["status"] in ("cc=0x10 power=0x08 detect=1 present=0",
                                   "cc=0x30 power=0x08 detect=1 present=0"))
    path = snapshot["data_path"]
    require(path.startswith("switch=0x00 role=0x0a bc_ctrl=0x81 bc_status=") and (int(path[-2:], 16) & 0x43) == 0)
    require(snapshot["udc_state"] == "not attached" and snapshot["udc_speed"] in ("UNKNOWN", "high-speed"))
    require(snapshot["carrier"] == 0 and not snapshot["partner"] and (SYS / "class/typec/port0").is_dir())
    require(usb_link() == link)
    return link


def unplug(ready, stage, *, power):
    attached = usb_snapshot()
    match = re.fullmatch(r"armed irq=([1-9][0-9]*) enabled=1 threads=0 cc=0 power=0 errors=0 faulted=0",
                         attached["link"])
    require(match and int(match[1]) < 2**31 and attached["udc_state"] == "configured" and
            attached["udc_speed"] == "high-speed")
    require(attached["carrier"] == 1 and not attached["partner"] and
            attached["status"].endswith(" detect=1 present=1") and attached["data_path"].startswith("switch=0x09 "))
    irq = match[1]
    stage("wait-unplug")
    deadline = time.monotonic() + 600
    require(usb_link() == attached["link"])
    publish(ready, b"unplugged-power\n" if power else b"unplugged\n")
    # Read only the cached IRQ counters until TCPM takes ownership. CC and
    # VBUS can fall separately. Give the new port time to register.
    while True:
        require(time.monotonic() < deadline)
        link = usb_link()
        if link.startswith(f"managing irq={irq} "):
            break
        require(link.startswith(f"armed irq={irq} "))
        time.sleep(0.25)
    stage("settle")
    time.sleep(1)
    start = time.monotonic()
    baseline = None
    while True:
        snapshot = usb_snapshot()
        elapsed = int((time.monotonic() - start) * 1000)
        record(ready.parent / "unplugged.json", dict(snapshot, settle_ms=elapsed))
        baseline = check_unplugged(snapshot, irq, baseline)
        if elapsed >= 8000:
            return irq, baseline
        time.sleep(1)


def standby(boot, station, wifi, mode, locks, folder):
    require(mode in STANDBY)
    # station.runtime() has already checked root ownership and /run tmpfs.
    info = folder.lstat()
    require(stat.S_ISDIR(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o700)
    require(info.st_uid == os.geteuid() and info.st_dev == station["RUN"].stat().st_dev)
    names = ["ready", "result"]
    unplugged = mode in UNPLUGGED_MODES
    if unplugged:
        names.extend(["progress.json", "unplugged.json"])
    for name in names:
        path = folder / name
        require(not path.exists() and not path.is_symlink())
    progress = folder / "progress.json"
    state = dict(stage="preflight", round=0, completed=0, failed=False)

    def stage(name, number=0):
        if unplugged:
            state.update(stage=name, round=number, completed=max(0, number - 1))
            if name in ("publish", "complete"):
                state["completed"] = number
            record(progress, state)

    try:
        stage("preflight")
        standby_rounds(boot, station, wifi, mode, locks, folder, stage)
    except Exception:
        if unplugged:
            record(progress, dict(state, failed=True))
        raise


def standby_rounds(boot, station, wifi, mode, locks, folder, stage):
    ready, result = folder / "ready", folder / "result"
    count = ENDURANCE_ROUNDS if mode == ENDURANCE else 3
    unplugged = mode in UNPLUGGED_MODES
    timer = mode if mode in NUMBERED else "phosh-rejoin"
    if mode == CALLBACKS_POWER:
        timer = CALLBACKS
    freezer, keys = public_script(folder / "freezer"), public_script(folder / "keys")
    rounds = [dict(freezer=freezer, keys=keys,
                   stop=public_script(folder / f"stop{i}").decode(),
                   start=public_script(folder / f"start{i+1}").decode()) for i in range(1, count + 1)]
    data = detached_inputs(boot, station, wifi, folder / "input")
    first = {"phosh-power-standby": "phosh-power-rejoin", CALLBACKS_POWER: CALLBACKS_POWER}.get(mode, timer)
    preflight(station, 1, first, detached=True)
    current = station_state(station, 1, first)
    if unplugged:
        irq, baseline = unplug(ready, stage, power=first == UNPLUGGED_POWER)
        if first == UNPLUGGED_POWER:
            # Do not count a press while the cable is still coming out.
            # Recheck the original port counters before stopping Wi-Fi.
            with side_key(keys, power=False):
                stage("wait-volume")
            check_unplugged(usb_snapshot(), irq, baseline)
    elif first in FIRST_KEY:
        with side_key(keys, power=False):
            publish(ready, b"power\n")
    else:
        publish(ready, b"timer\n")
        time.sleep(8)

    indices, services = {current[0]}, {current[1]}
    reports = []
    network = []
    for number, scripts in enumerate(rounds, 1):
        stage("before-round", number)
        # The start cue may land just before PID 1 refreshes the watchdog.
        for _ in range(8):
            remaining = timeleft()
            if remaining >= 35:
                break
            require(remaining >= 30)
            time.sleep(1)
        phosh = first if number == 1 else timer
        preflight(station, number, phosh, detached=True)
        if unplugged:
            check_unplugged(usb_snapshot(), irq, baseline)
        stage("radio-stop", number)
        reports.append(run_round(station, locks, number, phosh, scripts, data, expected=current,
                                 stage=stage if unplugged else None))
        stage("network", number)
        current = check_network(station, number + 1, phosh)
        if mode in METERS:
            network.append(network_sample())
        require(current[0] not in indices and current[1] not in services)
        indices.add(current[0])
        services.add(current[1])
        if unplugged:
            stage("after-round", number)
            check_unplugged(usb_snapshot(), irq, baseline)
    stage("publish", count)
    if mode in METERS:
        record(folder / "network.json", network)
    publish(result, b"".join(reports))
    stage("complete", count)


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
        elif len(sys.argv) == 3 and sys.argv[2] in STANDBY:
            standby(boot, station, wifi, sys.argv[2], (provision.fileno(), operation.fileno()),
                    Path(__file__).parent)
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
