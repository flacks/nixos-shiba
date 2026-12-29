#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Replay the USB SSH host checks without a serial port, real keys or network."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import runpy
import tempfile
from types import SimpleNamespace
from unittest.mock import patch


tools = Path(__file__).resolve().parents[1] / "tools"
host = runpy.run_path(str(tools / "shiba-ram-rndis.py"))
follow, echo, endpoint = (host[name] for name in ("follow", "echo", "endpoint"))
port = "3-1.2"
boot = b"Linux version 7.3.11-shiba-ram-sleep38 test\r\n"
public = b"ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI" + b"A" * 41 + b"+/"
key = b"shiba-ram-ssh: host " + public + b"\r\n"
pin_line = b"shiba-ram-rndis " + public + b"\n"
checkpoints = [f"shiba-ram-init: udc step={step} devices=1 bound=1 active=1\r\n".encode()
               for step in range(7)]
sequence = [(42, 79), (42, 79), (43, 80), (44, 81), (45, 82), (46, 83), (47, 84)]


class Clock:
    now = 0
    limit = 241

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        assert seconds in (0.01, 0.05)
        self.now += seconds
        assert self.now < self.limit


def expect(error, callback, *args):
    try:
        callback(*args)
    except SystemExit as exc:
        assert str(exc) == error, exc
    else:
        assert error is None, error


def replay(lines, error=None, *, passed=0, pinned=False, links=sequence, tcpm=False,
           replug=False, managed=False, touch_wake=False, absent=(0.25, 1.75), detached=False):
    records = iter(lines)
    output = StringIO()
    lookups = echoes = 0
    clock = Clock()
    replug_step = 2 if managed else 7 if replug else None
    if touch_wake:
        clock.limit = 301
    elif replug_step is not None:
        clock.limit = 576 if managed else 456

    def present(actual_port):
        assert actual_port == port and echoes == replug_step
        return not (absent[0] <= clock.now < absent[1])

    def lookup(actual_port):
        nonlocal lookups
        assert actual_port == port and pin.read_bytes() == pin_line
        if lookups == replug_step:
            assert present(actual_port)
        link = links[lookups]
        lookups += 1
        return link

    def exchange(directory, known_hosts):
        nonlocal echoes
        assert directory == session and known_hosts == pin and pin.read_bytes() == pin_line
        echoes += 1
        assert echoes == lookups

    fake = dict(time=clock, present=present, endpoint=lookup, echo=exchange, subprocess=None)
    with tempfile.TemporaryDirectory() as folder:
        session = Path(folder)
        pin = session / "pin"
        stream = SimpleNamespace(readline=lambda: next(records, b""))
        with patch.dict(follow.__globals__, fake), redirect_stdout(output):
            expect(error, lambda: follow(stream, port, session, pin, tcpm=tcpm, replug=replug,
                                         managed=managed, touch_wake=touch_wake))
        assert pin.exists() == pinned
        if pinned:
            assert pin.read_bytes() == pin_line
    assert echoes == passed
    assert lookups == passed + (error == "Unexpected RNDIS enumeration sequence")
    expected = [f"step={i} bytes=65536\n" for i in range(passed)]
    if detached:
        expected.insert(replug_step, "detached=1\n")
    assert output.getvalue() == "".join(expected)


# Live capture can split any record, even between CR and LF, across empty reads.
replay([b"startup\n", boot[:13], b"", boot[13:], key[:-1], b"", key[-1:],
        checkpoints[0][:30], b"", checkpoints[0][30:], *checkpoints[1:]], passed=7, pinned=True)
replay([key, boot], "Unexpected serial host key")
tcpm_boot = boot.replace(b"38 ", b"39 ")
replay([tcpm_boot, key, *checkpoints], passed=7, pinned=True, tcpm=True)
replay([tcpm_boot, key], "Unexpected boot during USB test")
replay([boot, key], "Unexpected boot during USB test", tcpm=True)
for bad in (public[:-1], public + b"A", public + b" comment", public.replace(b"+", b"!"),
            public.replace(b"AAAAIA", b"AAAAIQ"),
            public.replace(b"ed25519", b"rsa"), public.replace(b"AAAAI", b"AAAAA")):
    replay([boot, key.replace(public, bad)], "Unexpected serial host key")
for duplicate in (key, key.replace(b"+/", b"AA")):
    replay([boot, key, checkpoints[0], duplicate], "Unexpected serial host key", passed=1, pinned=True)
for wrong in (boot.replace(b"38 ", b"37 "), boot.replace(b"38 ", b"380 ")):
    replay([wrong, key], "Unexpected boot during USB test")
replay([boot, key, boot], "Unexpected boot during USB test", pinned=True)
replay([boot, checkpoints[0], key], "Unexpected RNDIS checkpoint")
for wrong in (checkpoints[1], checkpoints[3], checkpoints[2].replace(b"bound=1", b"bound=0"),
              checkpoints[2].replace(b"devices=1", b"devices=2"), checkpoints[2].rstrip() + b"x\n"):
    replay([boot, key, *checkpoints[:2], wrong], "Unexpected RNDIS checkpoint", passed=2, pinned=True)
replay([boot, key.rstrip()], "Missing RNDIS checkpoint")
for last in (checkpoints[6].rstrip(), b"shiba-ram-init: result=fail\n", b"shiba-ram-init: result=pass\n"):
    replay([boot, key, *checkpoints[:6], last], "Missing RNDIS checkpoint", passed=6, pinned=True)

# Both identifiers must survive the freezer, then both must change after device PM.
for step in range(1, 7):
    for components in ((0,), (1,), (0, 1)):
        links = sequence.copy()
        pair = list(links[step])
        for index in components:
            pair[index] = sequence[2 if step == 1 else step - 1][index]
        links[step] = tuple(pair)
        replay([boot, key, *checkpoints], "Unexpected RNDIS enumeration sequence",
               passed=step, pinned=True, links=links)


for stale in (sequence[0], (42, 81), (44, 79)):
    replay([boot, key, *checkpoints], "Unexpected RNDIS enumeration sequence",
           passed=3, pinned=True, links=[*sequence[:3], stale])


# Advance the simulated clock via empty serial reads, as when the adapter
# stays on the workstation and loses contact with the handset's UART.
replug_boot = boot.replace(b"38 ", b"40 ")
wait = b"shiba-ram-init: replug wait=180\r\n"
down = b"shiba-ram-init: replug detached irq=18 down_ms=1500\r\n"
managed = b"shiba-ram-init: replug managed irq=18 cc=0x13\r\n"
final = checkpoints[-1].replace(b"step=6", b"step=7")
before = [replug_boot, key, *checkpoints]
replugged = [*before, wait, *([b""] * 200)]
returned = [*replugged, down]
links = [*sequence, (48, 85)]
seven = dict(passed=7, pinned=True, replug=True)
replay([*returned, managed, final], passed=8, pinned=True, replug=True, detached=True, links=links)
for duration in (b"1000", b"24999"):
    replay([*replugged, down.replace(b"1500", duration), managed, final],
           passed=8, pinned=True, replug=True, detached=True, links=links)
replay([*([b""] * 10000), *before, wait, *([b""] * 20400), down.replace(b"1500", b"24000"),
        managed.replace(b"13", b"1c"), final],
       passed=8, pinned=True, replug=True, detached=True, absent=(279, 303), links=links)
replay([], "Conflicting RNDIS profiles", tcpm=True, replug=True)
replay([tcpm_boot], "Unexpected boot during USB test", replug=True)
replay([replug_boot], "Unexpected boot during USB test", tcpm=True)
replay([replug_boot, key, wait], "Unexpected replug checkpoint", pinned=True, replug=True)
replay([*before, final], "Unexpected RNDIS checkpoint", **seven)
replay([*before, wait], "Missing attached USB device or replug cue", **seven, absent=(0, 2))
for wrong in (managed, wait.replace(b"180", b"181"), wait.rstrip() + b" extra\n"):
    replay([*before, wrong], "Missing attached USB device or replug cue", **seven)
replay([*before, wait], "Missing RNDIS checkpoint", **seven, absent=(181, 185))
replay([*before, wait], "Missing RNDIS checkpoint", **seven, absent=(1, 37), detached=True)
replay([*returned, managed], "USB removal lasted less than one second", **seven, absent=(0.2, 1))
replay([*returned, managed], "Unexpected detach report", **seven, absent=(3, 5))
for wrong in (wait, managed, down.replace(b"18", b"0"), down.replace(b"18", b"2147483648"),
              down.replace(b"18", b"018"), down.replace(b"1500", b"999"), down.replace(b"1500", b"25000"),
              down.replace(b"1500", b"01500"), down.rstrip() + b" extra\n"):
    replay([*replugged, wrong], "Unexpected detach report", **seven, detached=True)
replay([*returned, final], "Unexpected RNDIS checkpoint", **seven, detached=True)
replay([*returned, replug_boot], "Unexpected boot during USB test", **seven, detached=True)
replay([*returned, key], "Unexpected serial host key", **seven, detached=True)
replay([*returned, managed, managed], "Unexpected replug checkpoint", **seven, detached=True)
for wrong in (wait, down, managed.replace(b"13", b"00"), managed.replace(b"18", b"19"),
              managed.replace(b"18", b"2147483648"), managed.replace(b"18", b"018")):
    replay([*returned, wrong], "Unexpected managed connection", **seven, detached=True)
for stale in (sequence[-1], (47, 85), (48, 84), sequence[0]):
    replay([*returned, managed, final], "Unexpected RNDIS enumeration sequence", **seven,
           detached=True, links=[*sequence, stale])


# Profile 41 detaches after the freezer. Allow five more full PM cycles
# beyond the 35 s reconnect window only after a successful step 2 echo.
managed_boot = boot.replace(b"38 ", b"41 ")
frozen = [managed_boot, key, *checkpoints[:2]]
removed = [*frozen, wait, *([b""] * 200)]
handoff = [*removed, down, managed]
after = [*checkpoints[2:], final]
two = dict(passed=2, pinned=True, managed=True)
replay([*handoff, after[0], *([b""] * 4500), *after[1:]],
       passed=8, pinned=True, managed=True, detached=True, links=links)
replay([], "Conflicting RNDIS profiles", managed=True, replug=True)
replay([], "Conflicting RNDIS profiles", managed=True, tcpm=True)
replay([managed_boot], "Unexpected boot during USB test", replug=True)
replay([replug_boot], "Unexpected boot during USB test", managed=True)
replay([*frozen[:-1], wait], "Unexpected replug checkpoint", passed=1, pinned=True, managed=True)
replay([*frozen, after[0]], "Unexpected RNDIS checkpoint", **two)
replay([*removed, managed], "Unexpected detach report", **two, detached=True)
replay([*removed, down, after[0]], "Unexpected RNDIS checkpoint", **two, detached=True)
replay([*handoff, *([b""] * 3500), after[0]], "Missing RNDIS checkpoint", **two, detached=True)
replay([*handoff, after[0], wait], "Unexpected replug checkpoint",
       passed=3, pinned=True, managed=True, detached=True)
replay([*handoff, *after[:-1], key], "Unexpected serial host key",
       passed=7, pinned=True, managed=True, detached=True)
replay([*handoff, *after[:-1]], "Missing RNDIS checkpoint",
       passed=7, pinned=True, managed=True, detached=True)
for step in range(2, 8):
    for stale in ((links[step - 1][0], links[step][1]), (links[step][0], links[step - 1][1])):
        replay([*handoff, *after], "Unexpected RNDIS enumeration sequence",
               passed=step, pinned=True, managed=True, detached=True, links=[*links[:step], stale])


# Profile 42 has no freezer step. Both timer and Power wakes must produce
# fresh USB addresses and interfaces. The user can take 180 s to start.
touch_boot = boot.replace(b"38 ", b"42 ")
touch_links = sequence[1:4]
timer = [touch_boot, key, *checkpoints[:2]]
touch = dict(touch_wake=True, pinned=True, links=touch_links)
replay([*([b""] * 8000), *timer, *([b""] * 18000), checkpoints[2]], passed=3, **touch)
replay([*timer, *([b""] * 30050), checkpoints[2]], "Missing RNDIS checkpoint", passed=2, **touch)
replay([*timer, wait], "Unexpected replug checkpoint", passed=2, **touch)
replay([*timer, key], "Unexpected serial host key", passed=2, **touch)
replay([*timer, checkpoints[3]], "Unexpected RNDIS checkpoint", passed=2, **touch)
for other, other_boot in (("tcpm", tcpm_boot), ("replug", replug_boot), ("managed", managed_boot)):
    replay([], "Conflicting RNDIS profiles", touch_wake=True, **{other: True})
    replay([other_boot], "Unexpected boot during USB test", touch_wake=True)
    replay([touch_boot], "Unexpected boot during USB test", **{other: True})
for step in (1, 2):
    for address, index in touch_links[:step]:
        for stale in ((address, touch_links[step][1]), (touch_links[step][0], index), (address, index)):
            replay([*timer, checkpoints[2]], "Unexpected RNDIS enumeration sequence", passed=step,
                   pinned=True, touch_wake=True, links=[*touch_links[:step], stale])


def exchange(reply, status=0, error=None):
    payload = bytes(range(256)) * 256
    session = Path("/mock/session")
    calls = 0

    def random_bytes(size):
        assert size == 65536
        return payload

    def run(argv, *, input, capture_output, timeout):
        nonlocal calls
        calls += 1
        assert input == payload and capture_output and timeout == 6
        assert argv[:10] == ["ssh", "-F", "/dev/null", "-T", "-b", "172.16.88.1",
                            "-p", "2222", "-i", "/mock/session/client"]
        assert argv[-2:] == ["root@172.16.88.2", "shiba-rndis-echo"]
        options = argv[10:-2]
        expected = {
            "BatchMode=yes", "IdentitiesOnly=yes", "IdentityAgent=none", "ConnectTimeout=3",
            "ConnectionAttempts=1", "StrictHostKeyChecking=yes", "HostKeyAlgorithms=ssh-ed25519",
            "GlobalKnownHostsFile=/dev/null", "UpdateHostKeys=no", "HostKeyAlias=shiba-ram-rndis",
            "UserKnownHostsFile=/mock/session/pin",
        }
        assert options[::2] == ["-o"] * len(expected) and set(options[1::2]) == expected
        return SimpleNamespace(returncode=status, stdout=reply(input))

    fake = dict(os=SimpleNamespace(urandom=random_bytes), subprocess=SimpleNamespace(run=run))
    with patch.dict(echo.__globals__, fake):
        expect(error, echo, session, session / "pin")
    assert calls == 1


exchange(lambda data: data)
for alter in (lambda d: d[:-1], lambda d: d + b"x", lambda d: d[:-1] + b"\0"):
    exchange(alter, error="USB SSH echo mismatch")
exchange(lambda data: data, 255, "USB SSH exited with status 255")


def network(root, fault="", error=None):
    """Feed real endpoint() a private sysfs stand-in and fake ip JSON."""
    device = root / port
    interface = device / (port + ":1.0")
    link = interface / "net/usb0"
    link.mkdir(parents=True)
    driver = root / ("cdc_ether" if fault == "driver" else "rndis_host")
    driver.mkdir()
    (interface / "driver").symlink_to(driver)
    for name, value in dict(idVendor="1d6b", idProduct="0104", product="google-shiba",
                            serial="shiba-mobile", speed="480", bConfigurationValue="1",
                            devnum="42").items():
        (device / name).write_text(("wrong" if name == fault else value) + "\n")
    (link / "ifindex").write_text("79\n")
    (link / "carrier").write_text("0\n" if fault == "carrier" else "1\n")
    (link / "address").write_text("02:68:00:00:00:02\n" if fault == "mac" else "02:68:00:00:00:01\n")
    clock = Clock()

    def sysfs(path):
        assert path == "/sys/bus/usb/devices"
        return root

    def ip(argv, *, timeout):
        assert timeout == 1
        if argv == ["ip", "-j", "-4", "addr", "show", "dev", "usb0"]:
            return json.dumps([dict(ifindex=78 if fault == "index" else 79, addr_info=[
                dict(local="172.16.88.1", prefixlen=24 if fault == "prefix" else 30)])])
        assert argv == ["ip", "-j", "route", "get", "172.16.88.2", "from", "172.16.88.1"]
        route = {"dev": "other" if fault == "route" else "usb0"}
        if fault == "gateway":
            route["gateway"] = "172.16.88.3"
        return json.dumps([route])

    fake = dict(time=clock, Path=sysfs, subprocess=SimpleNamespace(check_output=ip))
    with patch.dict(endpoint.__globals__, fake):
        assert host["present"](port) and not host["present"](port + ".1")
        if error:
            expect(error, endpoint, port)
        else:
            assert endpoint(port) == sequence[0]


with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    network(root / "normal")
    for fault in ("idVendor", "idProduct", "product", "serial", "speed", "bConfigurationValue", "driver", "mac"):
        network(root / fault, fault, "Unexpected USB network device")
    for fault in ("carrier", "index", "prefix"):
        network(root / fault, fault, "Timed out waiting for RNDIS, carrier or workstation address")
    for fault in ("route", "gateway"):
        network(root / fault, fault, "Unexpected USB network route")
print("Passed simulated UART key pinning, RNDIS enumeration, replug, host route and 64 KiB SSH echo checks.")
