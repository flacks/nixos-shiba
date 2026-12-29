#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Replay synthetic DWC3 suspend logs for idle, loopback and RNDIS profiles."""
from pathlib import Path
import json
import runpy
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SERIAL = runpy.run_path(str(HERE / "ram-sleep.py"))
PROVIDERS = runpy.run_path(str(HERE.parent / "tools/shiba-ram-pins.py"))["providers"]()
CL0 = SERIAL["DRIVER"]
TOPOLOGY = ("shiba-usb-handoff: topology installed; inherited rails/repeater/HSI0 clocks; "
            "nominal ref=19200000; peripheral high-speed only")
PROBE = ["snps-eusb2-hsphy 11110000.phy: supply vdd not found, using dummy regulator",
         "snps-eusb2-hsphy 11110000.phy: supply vdda12 not found, using dummy regulator"]
READY = "shiba-ram-usb: ready"
LOOP_READY = "shiba-ram-usb: loopback ready"
BIND = "zero gadget.0: Gadget Zero, version: Cinco de Mayo 2008"
BOUND = "zero gadget.0: zero ready"
DEFER = "UDC core: zero: couldn't find an available UDC"
CONFIG = "zero gadget.0: high-speed config #2: loopback"
CMDLINE = "Kernel command line: g_zero.loopdefault=1"
RNDIS = "configfs-gadget.g1 gadget.0 usb0: "
MACS = [RNDIS + "HOST MAC 02:68:00:00:00:01", RNDIS + "MAC 02:68:00:00:00:02"]
# Synthetic format fixture only. No key or captured console data is needed.
HOST = "shiba-ram-ssh: host ssh-ed25519 " + "AAAAC3NzaC1lZDI1NTE5AAAAI" + "A" * 41 + "+/"
CORE = ["usbcore: registered new interface driver usbfs", "usbcore: registered new interface driver hub",
        "usbcore: registered new device driver usb"]
USI11 = "exynos-usi 10cb00c0.usi: adapter-only USI CON=00000000 OPTION=00000001 preserved"
BUS = "exynos5-hsi2c 10cb0000.i2c: "
ADAPTER = ["shiba-hsi2c-adapter: USI11 topology installed; six stock clients disabled; new bus has no clients",
           "shiba-peric1-inherited 26040000.clock-controller: inherited USI11 clocks: "
           "ipclk=399360000 pclk=66624000; lookup/enable passed; no clock writes", USI11]
for reg, value in ((0, 8), (0x20, 0), (0x24, 0), (0x30, 0x01000100), (0x40, 0x980110ff),
                   (0x44, 0), (0x48, 0xff), (0x50, 0), (0x60, 0x01f0ff00), (0x64, 0x030003e0),
                   (0x68, 0x003e0000)):
    ADAPTER.append(BUS + f"adapter-only offset={reg:04x} value={value:08x}")
ADAPTER.append(BUS + "bounded adapter ready; IRQ masked; clients=0; transfers enabled")
CLIENT = "i2c i2c-20: new_device: Instantiated device shiba-tcpm at 0x25"
ALERT_ROUTE = "shiba-ram-irq: GPA8-3 parent installed"
USB_NODE = "/shiba-usb-handoff/usb@11210000"
DEPENDENCIES = [f"{USB_NODE}/connector: Fixed dependency cycle(s) with {USB_NODE}",
                f"{USB_NODE}: Fixed dependency cycle(s) with {USB_NODE}/connector"]
PAUSE = "shiba-ram-tcpm: alert paused"
RESUME = "shiba-ram-tcpm: alert resumed"
MANAGED_PAUSE = "shiba-ram-tcpm: managed alert paused"
MANAGED_RESUME = "shiba-ram-tcpm: managed alert resumed"
WAIT = "shiba-ram-init: replug wait=180"
REGISTERED = "shiba-tcpm 20-0025: fixed-sink TCPM registered after detach alert=0x0001"
DETACHED = "shiba-ram-init: replug detached irq=96 down_ms=8000"
MANAGED = "shiba-ram-init: replug managed irq=96 cc=0x13"
CONNECTED = "shiba-ram-init: udc step=7 devices=1 bound=1 active=1"
ECHO = "shiba-ram-ssh: echo step=7 bytes=65536"


def trace(usb=True, *, loopback=False, rndis=False, tcpm=False, interval=1600, replug=False,
          feeds=0, period=20000, managed_pm=False, rejoin_ms=10000):
    replug = replug or managed_pm
    tcpm = tcpm or replug
    rndis = rndis or tcpm
    profile = 39 if tcpm else 38 if rndis else 37 if loopback else 36
    if replug:
        profile = 41 if managed_pm else 40
    release = f"7.3.11-shiba-ram-sleep{profile}"
    lines = ["Linux version " + (release if usb else "7.3.0-rc7-shiba-ram-sleep6") + " test"]
    prefix = "shiba-ram-usb: " + ("rndis " if rndis else "loopback " if loopback else "")
    if usb:
        if loopback:
            lines.append(CMDLINE)
        if tcpm:
            lines.append("Kernel command line: tcpci_max77759.conf_sbu=1")
        lines.append(TOPOLOGY)
        if tcpm:
            lines.extend([*DEPENDENCIES, ADAPTER[0], ALERT_ROUTE, *CORE, *ADAPTER[1:]])
        lines.extend([*PROBE, prefix + "ready"])
        if loopback:
            lines.extend([BIND, BOUND])
    lines.extend(["shiba-ram-ufs: gph5-1 mux=1->2", "shiba-ram-ufs: gph5-0 mux=1->2",
                  "shiba-ram-ufs: gpp0-1 enable=0->1"])
    for lun, disk in enumerate("abcd"):
        lines.append(f"sd 0:0:0:{lun}: [sd{disk}] Shiba first-probe read-only policy")

    def transfer(index):
        if usb:
            lines.append(f"shiba-ram-init: udc step={index} devices=1 bound={int(loopback or rndis)} active=1")
        if rndis:
            lines.append(f"shiba-ram-ssh: echo step={index} bytes=65536")

    def inventory(step):
        lines.extend([f"shiba-ram-init: pins step={step} controllers=13 banks=56",
                      f"shiba-ram-init: h8 step={step} cycles={max(step - 1, 0)}",
                      f"shiba-ram-init: power step={step} mode=0x11",
                      f"shiba-ram-init: ufs step={step} disks=4 ro=4 read=4096"])
        after_replug = managed_pm and step >= 2
        transfer(step + 1 if after_replug else step)
        if tcpm:
            if step == 0:
                lines.append(CLIENT)
            phase = "managed" if after_replug else "armed"
            lines.append(f"shiba-ram-init: tcpm step={step} {phase}=1 irq=96 cc=0x13")

    sequence = 0

    def feed():
        nonlocal sequence
        sequence += 1
        lines.append(CL0 + f"SHIBA_WDT_PING_WRITE boottime_ns={now * 1000000} sequence={sequence} "
                     f"pid=1 reload=65455 timeout=60 max_hw_ms=60000 min_hw_ms=0 active={int(sequence > 1)}")

    def sample(delay):
        ticks = 65400 - round(delay * 24576000 / (176 * 128 * 1000))
        left = ticks * 176 * 128 // 24576000
        lines.append(CL0 + f"SHIBA_WDT_SAMPLE boottime_ns={(now + delay) * 1000000} pid=1 "
                     f"frequency=24576000 control=0001af39 count={ticks} timeleft={left} valid=1")
        return left

    def pins(phase):
        for device, banks in PROVIDERS.items():
            lines.append(f"samsung-pinctrl {device}: shiba-ram-pins: {phase} "
                         f"banks={len(banks)} pins={sum(banks.values())}")

    now = 2000
    lines.append("shiba-ram-init: start")
    feed()
    if rndis:
        lines.extend([*MACS, HOST])
    inventory(0)
    for step, mode in enumerate(("freezer", "devices", "platform", "none", "none", "none"), 1):
        cycle = step - 1
        duration = 5100 if step <= 3 else 2100
        now += interval if loopback or rndis else 100
        lines.append(f"shiba-ram-init: step={step} test={mode}")
        feed()
        before = sample(0)
        lines.append("PM: suspend entry (s2idle)")
        if cycle:
            lines.append("shiba-ram-ufs: device suspend active and idle")
            if usb:
                lines.append(prefix + f"suspend cycle={cycle}")
            if tcpm:
                lines.extend([MANAGED_PAUSE if managed_pm else PAUSE, f"shiba-ram-hsi2c: suspend cycle={cycle}"])
            lines += [f"shiba-ram-ufs: device sleep cycle={cycle} ssu=0x20",
                      "shiba-ram-ufs: host suspend sleep and idle",
                      f"shiba-ram-h8: enter cycle={cycle} irq=0x40"]
            lines.append(f"shiba-cl0: suspend left={sample(20)}")
        if step >= 3:
            pins("suspend")
        if step <= 3:
            lines.append("PM: suspend debug: Waiting for 5 second(s).")
        if step >= 3:
            if tcpm:
                lines.append(USI11)
            pins("resume")
        if cycle:
            lines.append(f"shiba-cl0: resume left={sample(duration - 20)}")
            lines.append(f"shiba-ram-h8: exit cycle={cycle} irq=0x20")
            if tcpm:
                lines.extend([f"shiba-ram-hsi2c: resume cycle={cycle}", MANAGED_RESUME if managed_pm else RESUME])
            if usb:
                lines.append(prefix + f"resume cycle={cycle}")
            lines += ["shiba-ram-ufs: host resume sleep and idle",
                      f"shiba-ram-ufs: device active cycle={cycle} ssu=0x10",
                      "shiba-ram-ufs: device resume active and idle"]
        if step > 3:
            lines.append(f"shiba-ram-sleep: attempt={step-3} entered=1 elapsed_ms=2000 wakes={step-3}")
        lines += ["PM: suspend exit", f"shiba-ram-init: step={step} elapsed_ms={duration}"]
        after = sample(duration)
        lines.append(f"shiba-ram-init: watchdog step={step} before={before} after={after}")
        inventory(step)
        now += duration
        if replug and step == (1 if managed_pm else 6):
            now += interval
            feed()
            lines.append(WAIT)
            for _ in range(feeds):
                now += period
                feed()
            now += rejoin_ms
            lines.extend([REGISTERED, DETACHED, MANAGED])
            transfer(step + 1)
    return lines + ["shiba-ram-init: result=pass", "reboot: Restarting system",
                    "Linux version 7.3.11-shiba-mobile-root1 test"]


def parse(lines):
    return SERIAL["report"]("\n".join(lines).encode(), "7.3.11")


def rejects(lines):
    try:
        parse(lines)
    except ValueError:
        return
    raise AssertionError("Accepted invalid UDC sleep evidence")


good = trace()
expected = dict(parse(trace(False)), usb_udc_checks=7, usb_pm_cycles=5, usb_gadget_bound=0)
assert parse(good) == expected
assert parse([line for line in good if line not in PROBE]) == expected
assert parse(good[:-1] + ["USB bootloader initialized", good[-1]]) == expected
rejects(good[:2] + [PROBE[0]] + good[2:])
rejects(good[:-2] + [PROBE[-1]] + good[-2:])
for i, line in enumerate(good):
    if line.startswith(("shiba-ram-usb:", "shiba-ram-init: udc ", "shiba-usb-handoff:")):
        rejects(good[:i] + good[i + 1:])
        rejects(good[:i] + [line] + good[i:])
    if line.startswith("shiba-ram-init: udc "):
        rejects(good[:i - 1] + [line, good[i - 1]] + good[i + 1:])
for old, new in (("7.3.11-shiba-ram", "7.3.0-rc7-shiba-ram"), ("sleep36", "sleep6"),
                 ("sleep36", "sleep35"), ("19200000", "26000000"), ("devices=1", "devices=2"),
                 ("udc step=1", "udc step=0"), ("bound=0", "bound=1"), ("active=1", "active=0"),
                 ("suspend cycle=5", "suspend cycle=4"), ("resume cycle=2", "resume cycle=02"),
                 ("irq=0x40", "irq=0x41"), ("ro=4", "ro=3"), ("attempt=3", "attempt=4"),
                 ("sd 0:0:0:3:", "sd 0:0:0:1:"), ("sequence=4", "sequence=5"),
                 ("valid=1", "valid=0"), ("test=devices", "test=none")):
    assert any(old in line for line in good)
    rejects([line.replace(old, new) for line in good])
for fault in ("shiba-usb-handoff: topology refused: -16", "shiba-ram-usb: stale",
              "usbcore: registered new interface driver hub",
              "/shiba-usb-handoff/usb@11210000/connector: Fixed dependency cycle(s) with "
              "/shiba-usb-handoff/usb@11210000",
              "dwc3 11210000.usb: DWC3 controller soft reset failed.",
              "exynos5-usbdrd-phy 11100000.phy: PHY isolation cleanup failed: -5",
              "snps-eusb2-hsphy 11110000.phy: probe timeout", "udc-core: couldn't find an available UDC",
              "gadget: high-speed config #1", "configfs-gadget.g1: bound", "rndis0: registered",
              "shiba-tcpm: armed", "shiba-wlan-pcie: restart", "BUG: stalled work", "WARNING: CPU: 0"):
    rejects(good[:2] + [fault] + good[2:])
    rejects(good[:-2] + [fault] + good[-2:])


def move(line, target, occurrence=0, source=good):
    lines = source.copy()
    lines.remove(line)
    pos = [i for i, event in enumerate(lines) if target in event][occurrence]
    return lines[:pos] + [line] + lines[pos:]


# The USB, UFS and CL0 devices can run in either order within a PM phase.
assert parse(move(READY, "udc step=0")) == expected
assert parse(move("shiba-ram-usb: suspend cycle=1", "PM: suspend debug", 1)) == expected
assert parse(move("shiba-ram-usb: resume cycle=1", "shiba-cl0: resume")) == expected
assert parse(move("shiba-ram-usb: suspend cycle=3", "shiba-ram-pins: suspend", 13)) == expected
assert parse(move("shiba-ram-usb: resume cycle=4", "shiba-ram-h8: exit cycle=4")) == expected
rejects(move(TOPOLOGY, "shiba-ram-init: start"))
rejects(move(READY, "step=1 test=freezer"))
rejects(move("shiba-ram-usb: suspend cycle=1", "PM: suspend debug"))
rejects(move("shiba-ram-usb: resume cycle=1", "PM: suspend debug", 1))
rejects(move("shiba-ram-usb: suspend cycle=2", "shiba-ram-pins: suspend", 1))
rejects(move("shiba-ram-usb: resume cycle=2", "shiba-ram-pins: resume", 12))
rejects(move("shiba-ram-usb: resume cycle=4", "PM: suspend exit", 4))
rejects(move("shiba-ram-usb: resume cycle=5", "shiba-ram-init: result=pass"))

# Gadget Zero may register before the peripheral, or bind after it probes.
# Configuration #2 is logged at debug level only, so it may be absent.
loop = trace(loopback=True)
bound = dict(expected, usb_gadget_bound=1)
assert parse(loop) == bound
assert parse(trace(loopback=True, interval=1500)) == bound
rejects(trace(loopback=True, interval=1499))
assert parse([line for line in loop if line != CMDLINE]) == bound
early = loop.copy()
early.remove(LOOP_READY)
early.insert(early.index(BIND), DEFER)
early.insert(early.index(BOUND) + 1, LOOP_READY)
early.insert(early.index(LOOP_READY) + 1, CONFIG)
assert parse(early) == bound
for marker in (BIND, BOUND, LOOP_READY, CONFIG, DEFER):
    i = early.index(marker)
    if marker not in (CONFIG, DEFER):
        rejects(early[:i] + early[i + 1:])
    if marker != CONFIG:
        rejects(early[:i] + [marker] + early[i:])
    rejects(good[:2] + [marker] + good[2:])
for old, new in (("sleep37", "sleep36"), ("7.3.11-shiba-ram", "7.3.0-rc7-shiba-ram"),
                 ("loopback suspend", "suspend"), ("loopback resume", "resume"),
                 ("bound=1", "bound=0"), ("gadget.0", "gadget.1"),
                 ("loopdefault=1", "loopdefault=0"), ("loopdefault=1", "loopdefault=1 g_zero.loopdefault=1"),
                 ("config #2: loopback", "config #3: source/sink"), ("high-speed config", "full-speed config")):
    assert any(old in line for line in early)
    rejects([line.replace(old, new) for line in early])
for invalid in ("zero gadget.0: Unable to loop back buffer to ep1in: -5",
                "zero gadget.0: ep1out loop complete --> -71, 0/4096",
                "UDC core: zero: driver registration failed: -22", "usbcore: registered new device driver usb"):
    rejects(loop[:-2] + [invalid] + loop[-2:])
rejects(loop[:loop.index(BIND)] + [BOUND, BIND] + loop[loop.index(BOUND) + 1:])
rejects(loop[:loop.index(BIND)] + [CONFIG] + loop[loop.index(BIND):])
rejects(loop[:-2] + [DEFER] + loop[-2:])

# The UART establishes one temporary host identity and the completion of
# each echo. It never contributes identity information to the result.
rndis = trace(rndis=True, interval=100)
opened = rndis.index(HOST)
rejects(rndis[:opened] + ["watchdog: watchdog0: watchdog did not stop!"] + rndis[opened:])
rejects([line.replace("AAAAIA", "AAAAIQ") for line in rndis])
ssh = dict(bound, usb_ssh_host_keys=1, usb_ssh_echoes=7)
assert parse(rndis) == ssh
assert parse([line for line in rndis if line not in MACS]) == ssh
assert parse(trace(rndis=True, interval=8900)) == ssh
for i, line in enumerate(rndis):
    if line.startswith(("shiba-ram-ssh:", "shiba-ram-usb:", "shiba-ram-init: udc ", RNDIS)):
        rejects(rndis[:i] + rndis[i + 1:])
        rejects(rndis[:i] + [line] + rndis[i:])
    if line.startswith("shiba-ram-ssh: echo"):
        rejects(rndis[:i - 1] + [line, rndis[i - 1]] + rndis[i + 1:])
        rejects(rndis[:i] + [rndis[i + 1], line] + rndis[i + 2:])
for old, new in (("sleep38", "sleep37"), ("sleep38", "sleep36"), ("7.3.11-shiba-ram", "7.3.0-rc7-shiba-ram"),
                 ("rndis suspend", "loopback suspend"), ("rndis resume", "resume"), ("bound=1", "bound=0"),
                 ("ssh-ed25519", "ssh-rsa"), ("AAAAC3", "BAAAC3"), ("+/", "+"), ("+/", "++/"),
                 ("+/", "=="), ("+/", "+/ comment"), ("bytes=65536", "bytes=65535"),
                 ("echo step=2", "echo step=1"), ("echo step=2", "echo step=02"),
                 ("usb0:", "usb1:"), ("configfs-gadget.g1", "configfs-gadget.g2"),
                 ("00:01", "00:02"), ("00:02", "00:03")):
    assert any(old in line for line in rndis)
    rejects([line.replace(old, new) for line in rndis])
for invalid in (BIND, CONFIG, "RNDIS command error -5, 1/2", "shiba-ram-ssh: failed", "shiba-tcpm: armed"):
    rejects(rndis[:-2] + [invalid] + rndis[-2:])
for prior in (good, loop):
    rejects(prior[:2] + [HOST] + prior[2:])
bare = [line for line in rndis if line != HOST]
rejects(bare[:1] + [HOST] + bare[1:])
late = next(i for i, line in enumerate(bare) if "echo step=0" in line)
rejects(bare[:late] + [HOST] + bare[late:])

# The client is created only after the initial echo. All seven observations must
# agree about the active CC pin and the dynamically assigned alert IRQ.
tcpm = trace(tcpm=True)
armed = dict(ssh, usb_tcpm_checks=7, usb_tcpm_irq=96, usb_tcpm_cc=0x13, usb_hsi2c_pm_cycles=5)
assert parse(tcpm) == armed
assert parse(tcpm[:1] + tcpm[2:]) == armed
for option in ("tcpci_max77759.conf_sbu=10", "tcpci_max77759.conf_sbu=1 tcpc=1"):
    rejects(tcpm[:1] + ["Kernel command line: " + option] + tcpm[2:])
for irq in (1, 2147483647):
    other = [line.replace("irq=96 cc=0x13", f"irq={irq} cc=0x1c") for line in tcpm]
    assert parse(other) == dict(armed, usb_tcpm_irq=irq, usb_tcpm_cc=0x1c)
for i, line in enumerate(tcpm):
    if (line in [*DEPENDENCIES, *CORE, *ADAPTER, CLIENT, ALERT_ROUTE, PAUSE, RESUME] or
            line.startswith(("shiba-ram-init: tcpm ", "shiba-ram-hsi2c: "))):
        rejects(tcpm[:i] + tcpm[i + 1:])
        rejects(tcpm[:i] + [line] + tcpm[i:])
    if line == PAUSE:
        rejects(tcpm[:i] + [tcpm[i + 1], PAUSE] + tcpm[i + 2:])
    if line == RESUME:
        rejects(tcpm[:i - 1] + [RESUME, tcpm[i - 1]] + tcpm[i + 1:])
    if line.startswith("shiba-ram-init: tcpm "):
        for old, new in (("irq=96", "irq=97"), ("cc=0x13", "cc=0x1c")):
            rejects(tcpm[:i] + [line.replace(old, new)] + tcpm[i + 1:])
        rejects(tcpm[:i] + ["unexpected line"] + tcpm[i:])
        rejects(tcpm[:i - 1] + [line, tcpm[i - 1]] + tcpm[i + 1:])
for old, new in (("sleep39", "sleep38"), ("sleep39", "sleep40"), ("7.3.11-shiba-ram", "7.3.0-rc7-shiba-ram"),
                 ("armed=1", "armed=0"), ("tcpm step=3", "tcpm step=2"), ("cc=0x13", "cc=0x1C"),
                 ("cc=0x13", "cc=0x11"), ("cc=0x13", "cc=0x013"), ("irq=96", "irq=0"),
                 ("irq=96", "irq=096"), ("irq=96", "irq=-1"), ("irq=96", "irq=2147483648"),
                 ("i2c-20:", "i2c-19:"), ("at 0x25", "at 0x26"), ("OPTION=00000001", "OPTION=00000000"),
                 ("offset=0000 value=00000008", "offset=0000 value=00000000"),
                 ("offset=0020 value=0", "offset=0020 value=1"), ("offset=0024 value=0", "offset=0024 value=1"),
                 ("offset=0040 value=9", "offset=0040 value=1"), ("offset=0044 value=0", "offset=0044 value=8"),
                 ("offset=0048 value=0", "offset=0048 value=8"), ("offset=0050 value=0000", "offset=0050 value=0003"),
                 ("offset=0068", "offset=0064"), ("clients=0", "clients=1"), ("transfers enabled", "transfers rejected")):
    assert any(old in line for line in tcpm)
    rejects([line.replace(old, new) for line in tcpm])
for fault in ("shiba-tcpm 20-0025: MAX77759 alert IRQ paused after service error -5",
              REGISTERED,
              "shiba-tcpm 20-0025: error -6: resolving GPA8.3 alert",
              BUS + "error -16: Error applying setting, reverse things back",
              "usbcore: registered new interface driver usbhid", BUS + "probe failed", BUS + "repeater-read",
              "exynos5-hsi2c 10880000.hsi2c: cannot get clock", "i2c i2c-20: unexpected client",
              "shiba-ram-hsi2c: suspend cycle=6"):
    rejects(tcpm[:-2] + [fault] + tcpm[-2:])
rejects(move(ALERT_ROUTE, "echo step=0", source=tcpm))
rejects(move(PAUSE, "PM: suspend entry", 1, tcpm))
rejects(move(RESUME, "PM: suspend exit", 2, tcpm))
assert parse(move(PAUSE, "shiba-ram-usb: rndis suspend cycle=1", source=tcpm)) == armed
assert parse(move(RESUME, "PM: suspend exit", 1, tcpm)) == armed
assert parse(move("shiba-ram-hsi2c: suspend cycle=1", "shiba-cl0: suspend", source=tcpm)) == armed
assert parse(move("shiba-ram-hsi2c: resume cycle=1", "shiba-cl0: resume", source=tcpm)) == armed
rejects(move("shiba-ram-hsi2c: suspend cycle=1", "PM: suspend debug", source=tcpm))
rejects(move("shiba-ram-hsi2c: resume cycle=1", "PM: suspend debug", 1, tcpm))
rejects(move("shiba-ram-hsi2c: suspend cycle=4", "shiba-ram-pins: suspend", 27, tcpm))
rejects(move("shiba-ram-hsi2c: resume cycle=4", "shiba-ram-pins: resume", 38, tcpm))
second = tcpm.index(USI11, tcpm.index(USI11) + 1)
assert tcpm[second - 1] == "PM: suspend debug: Waiting for 5 second(s)."
rejects(tcpm[:second - 1] + [USI11, tcpm[second - 1]] + tcpm[second + 1:])
rejects(move(CORE[2], CORE[1], source=tcpm))
rejects(move(ADAPTER[1], ADAPTER[0], source=tcpm))
rejects(move(ADAPTER[-1], "echo step=0", source=tcpm))
rejects(move(CLIENT, "echo step=0", source=tcpm))

# USB-Cereal can lose the registration line during the detach. Require
# the two reports buffered by PID 1, then one more complete SSH echo.
replug = trace(replug=True)
managed = dict(armed, usb_tcpm_checks=8, usb_udc_checks=8, usb_ssh_echoes=8,
               usb_replug_down_ms=8000, usb_replug_reloads=1)
assert parse(replug) == managed
assert parse([line for line in replug if line != REGISTERED]) == managed
assert parse([line.replace("irq=96", "irq=18").replace("cc=0x13", "cc=0x1c") for line in replug]) == dict(
    managed, usb_tcpm_irq=18, usb_tcpm_cc=0x1c)
for ms in (1000, 24999):
    assert parse([line.replace("down_ms=8000", f"down_ms={ms}") for line in replug]) == dict(
        managed, usb_replug_down_ms=ms)
for feeds in (1, 8):
    assert parse(trace(replug=True, feeds=feeds, period=20050)) == dict(managed, usb_replug_reloads=feeds + 1)
for period in (0, 19000, 21000):
    rejects(trace(replug=True, feeds=2, period=period))
rejects(trace(replug=True, feeds=9))
for line in (WAIT, REGISTERED, DETACHED, MANAGED, CONNECTED, ECHO, replug[replug.index(WAIT) - 1]):
    i = replug.index(line)
    if line != REGISTERED:
        rejects(replug[:i] + replug[i + 1:])
    rejects(replug[:i] + [line] + replug[i:])
    rejects(replug[:i - 1] + [line, replug[i - 1]] + replug[i + 1:])
for old, new in (("sleep40", "sleep39"), ("sleep40", "sleep41"), ("7.3.11-shiba-ram", "7.3.0-rc7-shiba-ram"),
                 ("wait=180", "wait=181"), ("alert=0x0001", "alert=1"), ("down_ms=8000", "down_ms=08000"),
                 ("down_ms=8000", "down_ms=999"), ("down_ms=8000", "down_ms=25000"),
                 ("detached irq=96", "detached irq=95"), ("managed irq=96", "managed irq=95"),
                 ("managed irq=96 cc=0x13", "managed irq=96 cc=0x1c"), ("udc step=7", "udc step=6"),
                 ("echo step=7", "echo step=6"), ("sequence=8 pid=1", "sequence=8 pid=2")):
    assert any(old in line for line in replug)
    rejects([line.replace(old, new) for line in replug])
for fault in (REGISTERED, "shiba-tcpm 20-0025: MAX77759 alert IRQ paused after service error -5",
              "i2c i2c-20: unexpected client", "usbcore: registered new interface driver usbhid"):
    rejects(replug[:-4] + [fault] + replug[-4:])
rejects([line.replace("sleep39", "sleep40") for line in tcpm])

# The early handoff runs between the freezer and the first device suspend.
# Echo 2 proves the replug. Echoes 3–7 follow PM stages 2–6.
early_replug = trace(managed_pm=True)
managed_pm = dict(managed, usb_tcpm_managed_pm_cycles=5)
assert parse(early_replug) == managed_pm
assert parse([line for line in early_replug if line != REGISTERED]) == managed_pm
assert parse(trace(managed_pm=True, feeds=8)) == dict(managed_pm, usb_replug_reloads=9)
cut = early_replug.index("shiba-ram-init: step=2 test=devices") + 1
try:
    parse(early_replug[:cut] + ["shiba-ram-init: read mismatch /sys/kernel/shiba_ram_wakes",
                               "shiba-ram-init: result=fail"] + early_replug[-2:])
except ValueError as error:
    assert "wake counter" in str(error)
else:
    raise AssertionError("Accepted an expired wake counter")
assert parse([line.replace("irq=96", "irq=18").replace("cc=0x13", "cc=0x1c") for line in early_replug]) == dict(
    managed_pm, usb_tcpm_irq=18, usb_tcpm_cc=0x1c)
for gap in (5000, 60000):
    rejects(trace(managed_pm=True, rejoin_ms=gap))
rejects(trace(managed_pm=True, feeds=1, period=19000))
rejects(trace(managed_pm=True, feeds=9))
for i, line in enumerate(early_replug):
    if line in (WAIT, DETACHED, MANAGED, MANAGED_PAUSE, MANAGED_RESUME) or line.startswith(
            ("shiba-ram-init: tcpm ", "shiba-ram-init: udc ", "shiba-ram-ssh: echo ")):
        rejects(early_replug[:i] + early_replug[i + 1:])
        rejects(early_replug[:i] + [line] + early_replug[i:])
    if line.startswith("shiba-ram-init: tcpm "):
        wrong_phase = ("managed=1", "armed=1") if "managed=1" in line else ("armed=1", "managed=1")
        for old, new in (("irq=96", "irq=18"), ("cc=0x13", "cc=0x1c"), wrong_phase):
            rejects(early_replug[:i] + [line.replace(old, new)] + early_replug[i + 1:])
        rejects(early_replug[:i - 1] + [line, early_replug[i - 1]] + early_replug[i + 1:])
    if line in (MANAGED_PAUSE, MANAGED_RESUME):
        rejects(early_replug[:i] + [line.replace("managed ", "")] + early_replug[i + 1:])
for old, new in (("sleep41", "sleep40"), ("sleep41", "sleep42"), ("7.3.11-shiba-ram", "7.3.0-rc7-shiba-ram"),
                 ("tcpm step=2", "tcpm step=3"), ("udc step=3", "udc step=2"), ("echo step=3", "echo step=2"),
                 ("down_ms=8000", "down_ms=999"), ("managed irq=96", "managed irq=97")):
    assert any(old in line for line in early_replug)
    rejects([line.replace(old, new) for line in early_replug])
rejects(move(MANAGED_PAUSE, "PM: suspend entry", 1, early_replug))
rejects(move(MANAGED_RESUME, "PM: suspend exit", 2, early_replug))
rejects(move(WAIT, "echo step=1", source=early_replug))
rejects(move(REGISTERED, "echo step=2", source=early_replug))
rejects([line.replace("tcpm: alert", "tcpm: managed alert") for line in replug])

# Start with the complete timer, Power and Goodix fixture. The buses
# share one PERIC clock provider and resume their own USIs in noirq.
power = runpy.run_path(str(HERE / "ram-power-wake.py"))


def power_trace(delay=1200, wait=32200):
    lines = []
    cycle = 0

    def exchange(step):
        lines.append(f"shiba-ram-init: udc step={step} devices=1 bound=1 active=1")
        lines.append(f"shiba-ram-ssh: echo step={step} bytes=65536")
        if step == 0:
            lines.append(CLIENT)
        lines.append(f"shiba-ram-init: tcpm step={step} armed=1 irq=96 cc=0x13")

    for line in power["input_trace"](wake=dict(post_usb_ms=delay, wait=wait)):
        lines.append(line.replace("sleep35", "sleep42"))
        if line.startswith("Linux version 7.3.11-shiba-ram-"):
            lines.extend(["Kernel command line: tcpci_max77759.conf_sbu=1", TOPOLOGY,
                          *DEPENDENCIES, ADAPTER[0], ALERT_ROUTE, *CORE])
        elif line == ADAPTER[1]:
            lines.extend([*ADAPTER[2:], *PROBE, "shiba-ram-usb: rndis ready"])
        elif line.startswith("shiba-ram-init: ufs step=0 "):
            lines.extend([*MACS, HOST])
            exchange(0)
        elif line == "shiba-ram-spi: host suspended":
            cycle += 1
            lines.extend([PAUSE, f"shiba-ram-hsi2c: suspend cycle={cycle}",
                          f"shiba-ram-usb: rndis suspend cycle={cycle}"])
        elif line == SERIAL["USI"] and cycle:
            lines.append(USI11)
        elif line == "shiba-ram-spi: host resumed":
            lines.extend([f"shiba-ram-usb: rndis resume cycle={cycle}",
                          f"shiba-ram-hsi2c: resume cycle={cycle}", RESUME])
        elif line.startswith("shiba-ram-init: input step=1 "):
            exchange(1)
        elif line.startswith("shiba-ram-init: input tap "):
            exchange(2)
    return lines


power_usb = power_trace()
power_report = dict(parse(power["combined"]), usb_tcpm_checks=3, usb_tcpm_irq=96, usb_tcpm_cc=0x13,
                    usb_hsi2c_pm_cycles=2, usb_udc_checks=3, usb_pm_cycles=2, usb_gadget_bound=1,
                    usb_ssh_host_keys=1, usb_ssh_echoes=3)
assert parse(power_usb) == power_report
divider = next(i for i, line in enumerate(power_usb) if "Shiba SPI20 divider active" in line) + 1
disk_probe = "sd 0:0:0:0: [sda] Preferred minimum I/O size 4096 bytes"
assert parse(power_usb[:divider] + [disk_probe] + power_usb[divider:]) == power_report
rejects(power_usb[:divider] + [disk_probe.replace("4096", "512")] + power_usb[divider:])
rejects(power_usb[:divider] + ["sd 0:0:0:0: [sda] Write cache: enabled"] + power_usb[divider:])
waiting = power_usb.index("shiba-ram-init: start ready") + 1
skipped = "regulator: Not disabling unused regulators"
assert parse(power_usb[:waiting] + [skipped] + power_usb[waiting:]) == power_report
rejects(power_usb[:waiting] + [skipped, skipped] + power_usb[waiting:])
rejects(power_usb[:waiting] + ["regulator: disabling unused regulators"] + power_usb[waiting:])
assert parse(power_trace(delay=8500)) == power_report
assert parse(power_trace(wait=1))["wait_reloads"] == 0
assert parse(power_trace(wait=179999))["wait_reloads"] == 11
assert parse([line.replace("irq=96 cc=0x13", "irq=18 cc=0x1c") for line in power_usb]) == dict(
    power_report, usb_tcpm_irq=18, usb_tcpm_cc=0x1c)
assert parse(move("shiba-ram-usb: rndis suspend cycle=1", PAUSE, source=power_usb)) == power_report
assert parse(move("shiba-ram-usb: rndis resume cycle=2", "display restore", 1, power_usb)) == power_report
usi_resume = power_usb.index(USI11, power_usb.index("PM: suspend entry (s2idle)"))
assert power_usb[usi_resume - 1] == SERIAL["USI"]
other_order = power_usb.copy()
other_order[usi_resume - 1:usi_resume + 1] = [USI11, SERIAL["USI"]]
assert parse(other_order) == power_report
rejects(power_trace(delay=0))
rejects(power_trace(delay=29000))
rejects(move("shiba-ram-usb: rndis resume cycle=2", "power irq=", source=power_usb))
rejects(move("shiba-ram-usb: rndis suspend cycle=1", "display blank", source=power_usb))
rejects(move(PAUSE, "shiba-ram-spi: host resumed", source=power_usb))
rejects(move(RESUME, "shiba-ram-hsi2c: resume cycle=1", source=power_usb))
post_usb = power_usb.index("shiba-ram-init: start ready") - 1
for i, line in enumerate(power_usb):
    if (line in (ADAPTER[1], USI11, SERIAL["USI"], PAUSE, RESUME, CLIENT, ALERT_ROUTE, HOST)
            or line.startswith(("shiba-ram-usb:", "shiba-ram-hsi2c:", "shiba-ram-init: udc ",
                                "shiba-ram-ssh: echo ", "shiba-ram-init: tcpm ")) or i == post_usb):
        rejects(power_usb[:i] + power_usb[i + 1:])
        rejects(power_usb[:i] + [line] + power_usb[i:])
    if line.startswith(("shiba-ram-init: tcpm ", "shiba-ram-init: udc ", "shiba-ram-ssh: echo ")):
        rejects(power_usb[:i - 1] + [line, power_usb[i - 1]] + power_usb[i + 1:])
for old, new in (("sleep42", "sleep35"), ("sleep42", "sleep39"), ("sleep42", "sleep43"),
                 ("armed=1", "managed=1"), ("irq=96", "irq=94"), ("fallback=0", "fallback=1"),
                 ("tcpm step=1", "tcpm step=2"), ("input tap reports=2", "input tap reports=1"),
                 ("test=none", "test=devices"), ("i2c-acpm ", "i2c-acpm-unknown ")):
    assert any(old in line for line in power_usb)
    rejects([line.replace(old, new) for line in power_usb])
for bad in (REGISTERED, MANAGED_RESUME, "shiba-ram-usb: rndis suspend cycle=3", "0x15500000: unexpected write",
            "i2c-acpm acpm_mfd_bus@15500000: unknown", "shiba-ram-init: input tap reports=2 press=1 release=1"):
    rejects(power_usb[:post_usb] + [bad] + power_usb[post_usb:])

# Only a complete, byte-exact host log can turn a UART run into a traffic result.
with tempfile.TemporaryDirectory(prefix="shiba-ram-usb-") as tmp:
    uart, host = Path(tmp) / "uart", Path(tmp) / "host"
    cmd = [sys.executable, "-IB", str(HERE / "ram-sleep.py"), str(uart), "--installed-release", "7.3.11"]
    first = b"".join(f"step={step} bytes=65536\n".encode() for step in range(7))
    host.write_bytes(first)
    for prior in (good, trace(False)):
        uart.write_text("\n".join(prior))
        assert json.loads(subprocess.check_output(cmd)) == parse(prior)
        for flag in ("--loopback", "--rndis"):
            assert subprocess.run([*cmd, flag, str(host)], capture_output=True).returncode
    final = b"step=7 bytes=65536\n"
    complete = first + b"detached=1\n" + final
    early_records = first.replace(b"step=2 ", b"detached=1\nstep=2 ") + final
    paired = first.split(b"step=3")[0]
    for name, lines, report, records in (("loopback", loop, bound, first), ("rndis", rndis, ssh, first),
                                         ("rndis", tcpm, armed, first), ("rndis", replug, managed, complete),
                                         ("rndis", early_replug, managed_pm, early_records),
                                         ("rndis", power_usb, power_report, paired)):
        transfers = report["usb_udc_checks"]
        args = [*cmd, "--" + name, str(host)]
        wrong = ["--rndis" if name == "loopback" else "--loopback", str(host)]
        uart.write_text("\n".join(lines))
        host.write_bytes(records)
        for invalid in (cmd, [*cmd, *wrong], [*args, *wrong]):
            result = subprocess.run(invalid, capture_output=True)
            assert result.returncode and not result.stdout and HOST.encode() not in result.stderr
        assert json.loads(subprocess.check_output(args)) == {
            **report, f"usb_{name}_transfers": transfers, f"usb_{name}_bytes": transfers * 65536,
        }
        wrong_tail = tuple(record for record in (first, complete, early_records, paired) if record != records)
        if lines is replug:
            wrong_tail += (first + final, first + final + b"detached=1\n", first + b"detached=1\n",
                           complete.replace(b"detached=1", b"detached=0"))
        if lines is early_replug:
            wrong_tail += (first + final, early_records.replace(b"detached=1\n", b"detached=1\ndetached=1\n"),
                           early_records.replace(b"detached=1", b"detached=0"))
        for bad in (b"", records[:-1], records.replace(b"\n", b"\r\n"), records + b"\n",
                    records.replace(b"step=2", b"step=1"), records.replace(b"65536", b"65535", 1),
                    records.replace(b"step=0", b"step=00"), records + final, *wrong_tail):
            host.write_bytes(bad)
            result = subprocess.run(args, capture_output=True)
            assert result.returncode and not result.stdout and HOST.encode() not in result.stderr
print("Passed USB sleep, Gadget Zero, RNDIS, TCPM, replug, Power wake, host evidence and profile 6 checks.")
