#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check one private RAM sleep capture. Only emit measurements, never UART lines."""

import argparse
import json
from pathlib import Path
import re
import runpy


def require(ok, message):
    if not ok:
        raise ValueError(message)


DRIVER = "s3c2410-wdt 10060000.watchdog_cl0: "
PING = re.compile(r"SHIBA_WDT_PING_WRITE boottime_ns=(\d+) sequence=(\d+) pid=(\d+) "
                  r"reload=65455 timeout=60 max_hw_ms=60000 min_hw_ms=0 active=([01])")


def core_sample(events):
    match = re.fullmatch(r"SHIBA_WDT_SAMPLE boottime_ns=(\d+) pid=1 frequency=24576000 "
                         r"control=0001af39 count=(\d+) timeleft=(\d+) valid=1",
                         next(events, ""))
    require(match, "Missing valid watchdog sample")
    ns, ticks, left = map(int, match.groups())
    require(0 < ticks <= 65455 and 45 <= left <= 60 and
            ticks * 176 * 128 // 24576000 == left, "Invalid watchdog count")
    return ns, ticks, left


def countdown(samples):
    for first, last in zip(samples, samples[1:]):
        elapsed = last[0] - first[0]
        drop = first[1] - last[1]
        # Same 24.576 MHz source, prescaler 176 and divider 128 throughout.
        expected = elapsed * 24576000 / (176 * 128 * 1_000_000_000)
        require(elapsed > 0 and drop > 0 and abs(drop - expected) <= 3,
                "Watchdog did not count down continuously")
    return samples[0][1] - samples[-1][1]


def check_controllers(events, providers, phase):
    expected = {f"samsung-pinctrl {device}: shiba-ram-pins: {phase} "
                f"banks={len(banks)} pins={sum(banks.values())}"
                for device, banks in providers.items()}
    while expected:
        line = next(events, None)
        require(line in expected, f"Missing, duplicate or invalid pinctrl {phase} callback")
        expected.remove(line)


def report(capture):
    lines = capture.decode(errors="replace").splitlines()
    boots = [i for i, line in enumerate(lines) if line.startswith("Linux version ")]
    require(len(boots) == 2 and
            lines[boots[1]].startswith("Linux version 7.3.0-rc7-shiba-mobile-root1 "),
            "Expected one RAM kernel followed by the installed kernel")
    version = re.match(r"Linux version 7\.3\.0-rc7-shiba-ram-sleep([1-9]|1[0-3]) ", lines[boots[0]])
    require(version, "Missing RAM kernel")
    core = int(version[1]) >= 2
    pins = int(version[1]) >= 3
    ufs = int(version[1]) >= 4
    hibern8 = int(version[1]) >= 5
    device_sleep = int(version[1]) >= 6
    wlan = int(version[1]) >= 7
    restart = int(version[1]) >= 8
    resources = version[1] == "9"
    attach = version[1] == "10"
    repeat = version[1] == "13"
    station = version[1] == "12" or repeat
    cycles = 8 if repeat else 2 if restart else 1
    radio = version[1] == "11" or station
    host_mode = "sleep" if device_sleep else "active"
    if pins:
        helper = Path(__file__).resolve().parents[1] / "tools/shiba-ram-pins.py"
        providers = runpy.run_path(str(helper))["providers"]()
    window = lines[boots[0]:boots[1]]
    require(not any(re.search(r"Kernel panic|Internal error:|WARNING: CPU:|Oops:|"
                              r"shiba-wdt-handoff: (?:expired|stopped|refused)", line)
                    for line in window), "Unexpected kernel or watchdog event")
    if ufs:
        require(sum("Shiba first-probe read-only policy" in line for line in window) == 4,
                "Missing per-disk read-only policy")
        failure = re.compile(r"(?i)(?:ufs|scsi|sd \d+:|I/O error).*(?:failed|error|timed out|"
                             r"timeout|recovery|aborting|reset and restore|rejecting I/O)|"
                             r"No active UIC command|pwr ctrl cmd|host reset|START_STOP failed")
        require(not any(failure.search(line) or "I/O error" in line for line in window),
                "Unexpected storage event")
    feeds = [line for line in window if line.startswith("shiba-wdt-handoff: feed=")]
    pings = [line.removeprefix(DRIVER) for line in window if "SHIBA_WDT_PING_WRITE" in line]
    if core:
        require(not feeds and len(pings) >= 7, "Wrong watchdog owner")
        for index, line in enumerate(pings, 1):
            ping = PING.fullmatch(line)
            require(ping and int(ping[2]) == index, "Missing or invalid reload")
    else:
        require(not pings and len(feeds) >= 4, "Missing watchdog observations")
        for n, line in enumerate(feeds, 1):
            require(line.startswith(f"shiba-wdt-handoff: feed={n} "), "Watchdog sequence changed")

    if wlan:
        fault = re.compile(r"(?i)(?:13120000\.pcie|PCI|MSI|BCM4398|WLAN|station (?:link )?stop).*"
                           r"(?:failed|timeout|timed out|error|refused|pinned until reboot)")
        require(not any(fault.search(line) for line in window), "Unexpected PCIe event")
        if resources or attach or radio:
            dma_fault = re.compile(r"(?i)(?:DMA|MSI).*"
                                   r"(?:failed|timeout|timed out|error|refused|\bfault\b)")
            require(not any(dma_fault.search(line) for line in window), "Unexpected DMA or MSI event")
        window = [line.removeprefix("shiba-wlan-pcie: ")
                  if line.startswith("shiba-wlan-pcie: shiba-ram-wlan: ") else line for line in window]
    records = [line.removeprefix(DRIVER) for line in window if line.startswith(
        ("shiba-ram-", "PM: suspend entry", "PM: suspend debug:", "PM: suspend exit", "reboot:",
         "shiba-wlan-pcie: station "))
        or "station endpoint" in line or "PME acknowledged" in line
        or (wlan and ("MSI receiver " in line or "BCM4398 online" in line
                      or "13120000.pcie: restart " in line or "13120000.pcie: radio " in line
                      or "shiba-wlan-dma " in line
                      or "shiba wlan: " in line or "preflight mask=" in line or "MSI preflight " in line))
        or "SHIBA_WDT_" in line or "shiba-cl0:" in line or "shiba-ram-pins:" in line]
    if ufs:
        first_read = records.index("shiba-ram-init: ufs step=0 disks=4 ro=4 read=4096")
        setup = records[:first_read]
        mux = [line for line in setup if line.startswith("shiba-ram-ufs: gph5-")]
        vcc = [line for line in setup if line.startswith("shiba-ram-ufs: gpp0-1 ")]
        require(len(mux) == 2 and vcc, "Missing UFS pin or VCC setup")
        for line, pin in zip(mux, (1, 0)):
            require(re.fullmatch(rf"shiba-ram-ufs: gph5-{pin} mux=(?:[0-9]|1[0-5])->2", line),
                    "Invalid UFS pin setup")
            records.remove(line)
        for index, line in enumerate(vcc):
            require(re.fullmatch(r"shiba-ram-ufs: gpp0-1 enable=[01]->1", line) and
                    (not index or line.endswith("1->1")), "Invalid VCC enable")
            records.remove(line)
    if core:
        # Any watchdog-core startup reloads precede the handoff to PID 1.
        while records and records[0].startswith("SHIBA_WDT_PING_WRITE "):
            require(PING.fullmatch(records.pop(0))[4] == "0", "Watchdog already owned")
    events = iter(records)

    def reload(active):
        ping = PING.fullmatch(next(events, ""))
        require(ping and ping[3] == "1" and int(ping[4]) == active, "Missing PID 1 reload")

    def expect(line):
        require(next(events, None) == line, "Missing or out-of-order suspend event")

    host = "shiba-wlan-host 13120000.pcie: "
    endpoint = r"shiba-wlan-dma 0000:01:00\.0: "
    pme_acks = 0

    def host_cycle(n):
        nonlocal pme_acks
        expect(host + "MSI receiver ready hwirq=471 target=60ffe000 domains=4 masked=1 mapped=0")
        expect(host + "BCM4398 online, PCI memory enabled, bus mastering disabled")
        if radio:
            for event in ("activation started", "starting firmware", "firmware country verified",
                          "activation complete"):
                expect("shiba wlan: " + event)
            if station:
                expect(f"shiba-ram-init: station cycle={n} associated=1 echoes=8 disconnected=1 down=1")
            # Only the repeat driver can acknowledge a pending endpoint
            # wake after disconnect while the radio client still owns it.
            release = next(events, None)
            if repeat and release == f"shiba-wlan-pcie: station endpoint PME acknowledged cycle={n}":
                pme_acks += 1
                release = next(events, None)
            require(release == "shiba wlan: radio released", "Missing radio release")
            expect(f"shiba-ram-init: radio cycle={n} down=1 released=1")
        if attach:
            for event in ("activation started", "preflight entering PCI setup",
                          "preflight entering bus attach", "preflight bus attached",
                          "preflight MSI armed, endpoint master disabled",
                          "preflight released: no endpoint DMA, MSI off, no firmware"):
                expect("shiba wlan: " + event)
            expect(f"shiba-ram-init: attach cycle={n} released=1 master=0")
        if resources:
            dma = re.fullmatch(endpoint + r"preflight mask=36 ram=([1-9][0-9]?) "
                               r"coherent=([1-9][0-9]) tx=([1-9][0-9]) rx=([1-9][0-9]) "
                               r"sync=2 restored=32 master=0", next(events, ""))
            # A nonzero page-aligned DMA address spans at least 13 bits.
            require(dma and int(dma[1]) <= 36 and
                    all(13 <= int(bits) <= 36 for bits in dma.groups()[1:]),
                    "Missing or invalid WLAN DMA preflight")
            msi = re.fullmatch(endpoint + r"MSI preflight virq=([1-9][0-9]{0,9}) vectors=1 "
                               r"hwirq=0 masked=1 master=0 freed=1 restored=1", next(events, ""))
            require(msi and int(msi[1]) <= 0x7fffffff, "Missing or invalid WLAN MSI preflight")
            expect(f"shiba-ram-init: resources cycle={n} unbound=1 master=0")
        expect(host + "MSI receiver stopped hwirq=471 mapped=0 restored=1")
        if radio:
            expect(host + f"radio cycle={n} irq=1 drained=1 restored=1")
        expect(f"shiba-ram-init: wlan cycle={n} chip=60034398 idle=1")

    expect("shiba-ram-init: start")
    if core:
        reload(False)
    if pins:
        expect("shiba-ram-init: pins step=0 controllers=13 banks=56")
    if hibern8:
        expect("shiba-ram-init: h8 step=0 cycles=0")
    if device_sleep:
        expect("shiba-ram-init: power step=0 mode=0x11")
    if ufs:
        expect("shiba-ram-init: ufs step=0 disks=4 ro=4 read=4096")
    if wlan:
        host_cycle(1)
    elapsed, timers, drops = [], [], []
    for step, mode in enumerate(("freezer", "devices", "platform", "none", "none", "none"), 1):
        expect(f"shiba-ram-init: step={step} test={mode}")
        if core:
            reload(True)
            samples = [core_sample(events)]
            require(samples[0][2] >= 58, "Watchdog was not refreshed")
        expect("PM: suspend entry (s2idle)")
        if ufs and step > 1:
            if wlan:
                expect(f"shiba-ram-wlan: prepare={step-1} off")
            expect("shiba-ram-ufs: device suspend active and idle")
            if device_sleep:
                expect(f"shiba-ram-ufs: device sleep cycle={step-1} ssu=0x20")
            expect(f"shiba-ram-ufs: host suspend {host_mode} and idle")
            if hibern8:
                expect(f"shiba-ram-h8: enter cycle={step-1} irq=0x40")
        if core and step > 1:
            samples.append(core_sample(events))
            expect(f"shiba-cl0: suspend left={samples[-1][2]}")
        if pins and step >= 3:
            check_controllers(events, providers, "suspend")
        if step <= 3:
            expect("PM: suspend debug: Waiting for 5 second(s).")
        if pins and step >= 3:
            check_controllers(events, providers, "resume")
        if core and step > 1:
            samples.append(core_sample(events))
            expect(f"shiba-cl0: resume left={samples[-1][2]}")
        if ufs and step > 1:
            if hibern8:
                expect(f"shiba-ram-h8: exit cycle={step-1} irq=0x20")
            expect(f"shiba-ram-ufs: host resume {host_mode} and idle")
            if device_sleep:
                expect(f"shiba-ram-ufs: device active cycle={step-1} ssu=0x10")
            expect("shiba-ram-ufs: device resume active and idle")
        if step > 3:
            wake = re.fullmatch(rf"shiba-ram-sleep: attempt={step-3} entered=1 "
                                rf"elapsed_ms=(\d+) wakes={step-3}", next(events, ""))
            require(wake and 1900 <= int(wake[1]) < 2500, "Missing or invalid idle wake")
            timers.append(int(wake[1]))
        expect("PM: suspend exit")
        duration = re.fullmatch(rf"shiba-ram-init: step={step} elapsed_ms=(\d+)", next(events, ""))
        require(duration and (4500 if step <= 3 else timers[-1]) <= int(duration[1]) <= 8500,
                "Invalid suspend round trip")
        elapsed.append(int(duration[1]))
        if core:
            samples.append(core_sample(events))
            expect(f"shiba-ram-init: watchdog step={step} before={samples[0][2]} "
                   f"after={samples[-1][2]}")
            interval = (samples[-1][0] - samples[0][0]) / 1_000_000
            require(abs(interval - elapsed[-1]) < 100, "Samples do not bracket suspend")
            drops.append(countdown(samples))
        if pins:
            expect(f"shiba-ram-init: pins step={step} controllers=13 banks=56")
        if hibern8:
            expect(f"shiba-ram-init: h8 step={step} cycles={step-1}")
        if device_sleep:
            expect(f"shiba-ram-init: power step={step} mode=0x11")
        if ufs:
            expect(f"shiba-ram-init: ufs step={step} disks=4 ro=4 read=4096")
    for cycle in range(2, cycles + 1):
        if repeat:
            reload(True)
            require(core_sample(events)[2] >= 58, "Missing fresh watchdog before restart")
            expect(f"shiba-ram-init: repeat cycle={cycle}")
        expect(host + "restart isolated bypass=4c1")
        expect(host + "restart level pmu=4c1")
        expect(host + "restart PMA wake requested")
        for index in (0, 1):
            expect(host + f"restart PMU sample={index} value=401")
        expect(host + "restart PLL before=3 open=3 selected=3 reset=3 calibrated=1")
        host_cycle(cycle)
    expect("shiba-ram-init: result=pass")
    expect("reboot: Restarting system")
    require(next(events, None) is None, "Unexpected trailing event")
    watchdog = ({"stage_reloads": len(drops), "countdown_ticks": drops} if core else
                {"watchdog_feeds": len(feeds)})
    if pins:
        watchdog.update(controllers=len(providers), banks=sum(map(len, providers.values())),
                        callback_pairs=4 * len(providers))
    if ufs:
        watchdog.update(ufs_disks_ro=4, ufs_reads=7, ufs_pm_cycles=5)
    if hibern8:
        watchdog.update(hibern8_cycles=5)
    if device_sleep:
        watchdog.update(device_sleep_cycles=5, active_mode_reads=7)
    if wlan:
        watchdog.update(wlan_host_cycles=cycles, wlan_pm_checks=5)
    if attach or radio:
        watchdog.update(wlan_client_attaches=cycles, wlan_client_releases=cycles)
    if radio:
        watchdog.update(wlan_firmware_cycles=cycles, wlan_irq_cycles=cycles, wlan_dma_drains=cycles)
    if station:
        watchdog.update(wlan_associations=cycles, wlan_disconnects=cycles, wlan_udp_echoes=8 * cycles)
    if repeat:
        watchdog.update(wlan_reloads=cycles - 1)
        if pme_acks:
            watchdog.update(wlan_pme_acks=pme_acks)
    if resources:
        watchdog.update(wlan_dma_preflights=2, wlan_msi_preflights=2, wlan_resource_unbinds=2)
    return {**watchdog, "controls_ms": elapsed[:3],
            "timer_ms": timers, "round_trip_ms": elapsed[3:]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    args = parser.parse_args()
    print(json.dumps(report(args.capture.read_bytes())))
