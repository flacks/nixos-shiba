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


def core_sample(events, minimum=45):
    match = re.fullmatch(r"SHIBA_WDT_SAMPLE boottime_ns=(\d+) pid=1 frequency=24576000 "
                         r"control=0001af39 count=(\d+) timeleft=(\d+) valid=1",
                         next(events, ""))
    require(match, "Missing valid watchdog sample")
    ns, ticks, left = map(int, match.groups())
    require(0 < ticks <= 65455 and minimum <= left <= 60 and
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


def counters(line, prefix, fields, suffix=""):
    pattern = prefix + "".join(rf" {field}=(0|[1-9][0-9]{{0,19}})" for field in fields) + suffix
    match = re.fullmatch(pattern, line)
    require(match, "Missing or invalid numeric record")
    sample = dict(zip(fields, map(int, match.groups())))
    require(max(sample.values()) < 2**64, "Numeric record overflow")
    return sample


def compare_unix(events, cycle, samples):
    fields = ("direct", "empty", "fallback", "all_direct", "all_empty", "all_fallback")
    for depth in (1, 32):
        prefix = f"shiba-ram-init: unix cycle={cycle} depth={depth} sendmsg=8192"
        sample = counters(next(events, ""), prefix, fields)
        # All task sends must be classified. Background traffic can only
        # increase each cumulative counter since the previous snapshot.
        previous = samples[-1] if samples else {}
        require(sum(sample[key] for key in fields[:3]) == 8192 and
                all(previous.get("all_" + key, 0) + sample[key] <= sample["all_" + key]
                    for key in fields[:3]), "Invalid allocation path counts")
        samples.append(dict(cycle=cycle, depth=depth, **sample))


def compare_spare(events, cycle, samples):
    fields = ("saved", "checked", "flush", "objects")
    sample = counters(next(events, ""), f"shiba-ram-init: spare cycle={cycle}", fields, " bad=0")
    require(sample["saved"] >= sample["checked"] >= sample["flush"] and
            sample["objects"] >= sample["flush"], "Inconsistent spare counters")
    if samples:
        require(all(sample[key] >= samples[-1][key] for key in fields), "Spare counter decreased")
    samples.append(dict(cycle=cycle, **sample))


def compare_tcp(events, cycle):
    match = re.fullmatch(rf"shiba-ram-init: tcp cycle={cycle} out_bytes=([1-9][0-9]{{0,9}}) "
                         r"out_kbps=([1-9][0-9]{0,9}) in_bytes=([1-9][0-9]{0,9}) "
                         r"in_kbps=([1-9][0-9]{0,9})", next(events, ""))
    require(match, "Missing or invalid TCP sample")
    out_bytes, out_kbps, in_bytes, in_kbps = map(int, match.groups())
    for size, rate, minimum_ms in ((out_bytes, out_kbps, 4000), (in_bytes, in_kbps, 3900)):
        require(size % 32768 == 0 and size <= 32768**2 and rate <= 8 * size // minimum_ms,
                "Invalid TCP block count or rate")
    return dict(cycle=cycle, out_bytes=out_bytes, out_kbps=out_kbps, in_bytes=in_bytes, in_kbps=in_kbps)


DEPART = "shiba wlan: depart cycle="


def join_wait(line, cycle):
    wait = counters(line, f"shiba-ram-init: joined cycle={cycle}", ("wait_ms",))["wait_ms"]
    require(wait <= 1000, "Join wait exceeded one second")
    return wait


def departure(line, cycle, previous_print, *, require_joined=False):
    fields = ("joined_us", "call_us", "ret_us", "fw_us", "timeout_us", "done_us", "print_us",
              "event", "status", "reason", "rc", "bad")
    row = counters(line, f"{DEPART}{cycle}", fields)
    joined, call, ret, fw, timeout, done, printed = (row[key] for key in fields[:7])
    require(row["rc"] == row["bad"] == 0 and previous_print < call <= ret <= done <= printed,
            "Invalid disassociation request or timing")
    # A successful SET_SSID notification can arrive late or be absent.
    # The station's association and echo checks are independent of it.
    require(not joined or previous_print < joined <= printed, "Invalid successful join timing")
    # An asynchronous link-down can precede the ioctl return or race the
    # timeout. Keep both observations distinct from the AP's own records.
    require(fw or timeout, "Missing disconnect event and timeout")
    if fw:
        failed_set_ssid = row["event"] == 0 and row["status"] != 0
        require(call <= fw <= done and (row["event"] in (5, 6, 12, 16) or failed_set_ssid)
                and max(row["status"], row["reason"]) < 2**32,
                "Invalid firmware disconnect event")
    else:
        require(row["event"] == row["status"] == row["reason"] == 0,
                "Unexpected firmware event without a timestamp")
    require(not timeout or ret <= timeout <= done, "Invalid disconnect timeout")
    if require_joined:
        require(previous_print < joined <= call, "Missing successful join before disassociation")
        require(not timeout and row["event"] != 0, "Timed out or failed SET_SSID on disconnect")
    return dict(cycle=cycle, **row)


INSTALLED_RELEASES = ("7.3.0-rc7", "7.3.11")


def capture_parser(description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--installed-release", choices=INSTALLED_RELEASES,
                        default=INSTALLED_RELEASES[0], help="Expected release after the RAM test")
    return parser


def boot_window(lines, installed_release):
    require(installed_release in INSTALLED_RELEASES, "Unknown installed kernel release")
    boots = [i for i, line in enumerate(lines) if line.startswith("Linux version ")]
    require(len(boots) == 2 and
            lines[boots[1]].startswith(f"Linux version {installed_release}-shiba-mobile-root1 "),
            "Expected one RAM kernel followed by the installed kernel")
    version = re.match(r"Linux version (7\.3\.0-rc7|7\.3\.11)-shiba-ram-sleep([1-9]|[123][0-9]|4[0-2]) ",
                       lines[boots[0]])
    require(version, "Missing RAM kernel")
    profile = int(version[2])
    require(profile in (13, 14) or version[1] == ("7.3.11" if profile >= 15 else "7.3.0-rc7"),
            "Unexpected RAM kernel release")
    return lines[boots[0]:boots[1]], version[1], profile


def check_ufs_setup(window, records):
    require(sum("Shiba first-probe read-only policy" in line for line in window) == 4,
            "Missing per-disk read-only policy")
    failure = re.compile(r"(?i)(?:ufs|scsi|sd \d+:|I/O error).*(?:failed|error|timed out|"
                         r"timeout|recovery|aborting|reset and restore|rejecting I/O)|"
                         r"No active UIC command|pwr ctrl cmd|host reset|START_STOP failed")
    require(not any(failure.search(line) or "I/O error" in line for line in window),
            "Unexpected storage event")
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


def check_ufs_luns(window):
    # Look for all four LUNs before the first read regardless of disk probe order.
    policy = re.compile(r"sd 0:0:0:([0-3]): \[sd[a-d]\] Shiba first-probe read-only policy")
    initial = window.index("shiba-ram-init: h8 step=0 cycles=0")
    require({m[1] for line in window[:initial] if (m := policy.fullmatch(line))} == set("0123"),
            "Missing read-only policy before first UFS read")


def check_ufs_read(expect, step, cycle, *, hibern8, device_sleep):
    if hibern8:
        expect(f"shiba-ram-init: h8 step={step} cycles={cycle}")
    if device_sleep:
        expect(f"shiba-ram-init: power step={step} mode=0x11")
    expect(f"shiba-ram-init: ufs step={step} disks=4 ro=4 read=4096")


def check_ufs_suspend(expect, cycle, *, hibern8, device_sleep):
    mode = "sleep" if device_sleep else "active"
    expect("shiba-ram-ufs: device suspend active and idle")
    if device_sleep:
        expect(f"shiba-ram-ufs: device sleep cycle={cycle} ssu=0x20")
    expect(f"shiba-ram-ufs: host suspend {mode} and idle")
    if hibern8:
        expect(f"shiba-ram-h8: enter cycle={cycle} irq=0x40")


def check_ufs_resume(expect, cycle, *, hibern8, device_sleep):
    mode = "sleep" if device_sleep else "active"
    if hibern8:
        expect(f"shiba-ram-h8: exit cycle={cycle} irq=0x20")
    expect(f"shiba-ram-ufs: host resume {mode} and idle")
    if device_sleep:
        expect(f"shiba-ram-ufs: device active cycle={cycle} ssu=0x10")
    expect("shiba-ram-ufs: device resume active and idle")


def rndis_setup(window, start, inventory):
    """Validate the temporary identity without exposing it in output or errors."""
    require("watchdog: watchdog0: watchdog did not stop!" not in window[start:],
            "RAM init relinquished the live watchdog")
    host = re.compile(r"shiba-ram-ssh: host ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI[A-P][A-Za-z0-9+/]{42}")
    keys = [i for i, line in enumerate(window) if host.fullmatch(line)]
    require(len(keys) == 1 and start < keys[0] < inventory, "Missing, repeated or mistimed SSH host key")
    # gether_register_netdev() logs the public profile's fixed address
    # pair in host/device order if informational messages are visible.
    prefix = "configfs-gadget.g1 gadget.0 usb0: "
    addresses = [i for i in range(start + 1, inventory) if window[i].startswith(prefix)]
    require(not addresses or [window[i] for i in addresses] ==
            [prefix + "HOST MAC 02:68:00:00:00:01", prefix + "MAC 02:68:00:00:00:02"],
            "Unexpected RNDIS interface setup")
    return {*keys, *addresses}


USI11 = "exynos-usi 10cb00c0.usi: adapter-only USI CON=00000000 OPTION=00000001 preserved"
PERIC_CLOCKS = ("shiba-peric1-inherited 26040000.clock-controller: inherited USI11 clocks: "
                "ipclk=399360000 pclk=66624000; lookup/enable passed; no clock writes")


def usb_step(stage, replug_step):
    """A replug consumes its own USB echo without advancing the PM stage."""
    return stage + int(replug_step is not None and stage >= replug_step)


def tcpm_setup(window, start, replug_step, power_wake):
    """Check the fixed HSI2C11 path and the attachment after each PM stage."""
    # TYPEC_TCPM brings in usbcore, but no host controller or other drivers.
    core = [window.index("usbcore: registered new " + driver, 0, start) for driver in
            ("interface driver usbfs", "interface driver hub", "device driver usb")]
    bus = "exynos5-hsi2c 10cb0000.i2c: "
    topology = window.index("shiba-hsi2c-adapter: USI11 topology installed; six stock clients disabled; "
                            "new bus has no clients")
    clocks = window.index(PERIC_CLOCKS)
    parent = window.index(USI11)
    route = window.index("shiba-ram-irq: GPA8-3 parent installed", 0, start)
    ready = window.index(bus + "bounded adapter ready; IRQ masked; clients=0; transfers enabled")
    require(topology < core[0] < core[1] < core[2] < parent, "Unexpected USB core setup")
    require(topology < clocks < parent < ready < start, "Unexpected HSI2C11 probe order")
    offsets = (0x00, 0x20, 0x24, 0x30, 0x40, 0x44, 0x48, 0x50, 0x60, 0x64, 0x68)
    registers = [i for i in range(parent + 1, ready) if window[i].startswith(bus)]
    require(len(registers) == len(offsets), "Incomplete HSI2C11 probe")
    values = {}
    for offset, index in zip(offsets, registers):
        match = re.fullmatch(re.escape(bus) + rf"adapter-only offset={offset:04x} value=([0-9a-f]{{8}})",
                             window[index])
        require(match, "Unexpected HSI2C11 register")
        values[offset] = int(match[1], 16)
    # Probe must leave an idle master in auto mode, with no pending or enabled IRQ.
    require(values[0] == 8 and values[0x20] == values[0x24] == 0 and values[0x40] & (1 << 31) and
            (values[0x44] | values[0x48]) & (1 << 31) == 0 and values[0x50] & (3 << 16) == 0,
            "HSI2C11 not idle at probe")
    consumed = {*core, topology, clocks, parent, route, *registers, ready}
    if power_wake:
        # The SPI host must check the same clock provider and its own USI.
        consumed.remove(clocks)
    checks = 3 if power_wake else 7
    state = None
    for step in range(checks):
        echo = usb_step(step, replug_step)
        index = window.index(f"shiba-ram-ssh: echo step={echo} bytes=65536") + 1
        if step == 0:
            require(window[index:index + 1] == ["i2c i2c-20: new_device: Instantiated device shiba-tcpm at 0x25"],
                    "Missing TCPM client after initial echo")
            consumed.add(index)
            index += 1
        phase = "managed" if echo != step else "armed"
        match = re.fullmatch(rf"shiba-ram-init: tcpm step={step} {phase}=1 irq=([1-9][0-9]{{0,9}}) cc=0x(13|1c)",
                             window[index] if index < len(window) else "")
        require(match and int(match[1]) < 2**31, "Missing or invalid TCPM check")
        require(state is None or state == match.groups(), "TCPM IRQ or CC changed")
        state = match.groups()
        consumed.add(index)
    return consumed, dict(usb_tcpm_checks=checks, usb_tcpm_irq=int(state[0]), usb_tcpm_cc=int(state[1], 16),
                          usb_hsi2c_pm_cycles=2 if power_wake else 5)


def consume_usb_udc(window, *, mode, tcpm=False, replug_step=None, power_wake=False):
    """Check DWC3 callbacks independently of the UFS/CL0 probe order."""
    prefix = "shiba-ram-usb: " + (mode + " " if mode else "")
    topology = window.index("shiba-usb-handoff: topology installed; inherited rails/repeater/HSI0 clocks; "
                            "nominal ref=19200000; peripheral high-speed only")
    ready = window.index(prefix + "ready")
    start = window.index("shiba-ram-init: start")
    inventory = window.index(f"shiba-ram-init: udc step=0 devices=1 bound={int(bool(mode))} active=1")
    require(topology < start and topology < ready < inventory,
            "USB topology or peripheral not ready before first check")
    consumed = {topology, ready}
    extra = {}
    callbacks = [prefix]
    if tcpm:
        setup, extra = tcpm_setup(window, start, replug_step, power_wake)
        consumed.update(setup)
        callbacks.append("shiba-ram-hsi2c: ")
        controller = "/shiba-usb-handoff/usb@11210000"
        connector = controller + "/connector"
        dependency = window.index(f"{connector}: Fixed dependency cycle(s) with {controller}",
                                  topology + 1, ready)
        require(dependency + 1 < ready and window[dependency + 1] ==
                f"{controller}: Fixed dependency cycle(s) with {connector}",
                "Unexpected USB connector dependency order")
        consumed.update((dependency, dependency + 1))
    if replug_step is not None:
        # Removing USB-Cereal can interrupt the serial link. Only this
        # registration message may disappear during the physical detach.
        wait = window.index("shiba-ram-init: replug wait=180")
        for i in range(wait + 1, len(window)):
            if window[i].startswith("shiba-ram-init: replug detached "):
                break
            if re.fullmatch(r"shiba-tcpm 20-0025: fixed-sink TCPM registered after detach alert=0x[0-9a-f]{4}",
                            window[i]):
                consumed.add(i)
                break
    if mode == "rndis":
        consumed.update(rndis_setup(window, start, inventory))
    elif mode == "loopback":
        # Gadget Zero can register before or after DWC3. A pending driver
        # is harmless only if it subsequently binds before the first check.
        bind = window.index("zero gadget.0: Gadget Zero, version: Cinco de Mayo 2008")
        bound = window.index("zero gadget.0: zero ready")
        require(topology < bind < bound < inventory, "Missing or mistimed Gadget Zero binding")
        consumed.update((bind, bound))
        pending = "UDC core: zero: couldn't find an available UDC"
        if pending in window:
            index = window.index(pending)
            require(topology < index < bind, "Gadget Zero still waiting after binding")
            consumed.add(index)
        # composite.c's set_config() reports this only at debug level.
        final = window.index("shiba-ram-init: udc step=6 devices=1 bound=1 active=1")
        for i in range(bound + 1, final):
            if window[i] == "zero gadget.0: high-speed config #2: loopback":
                consumed.add(i)
    # The freezer does not call drivers. The Power test skips all three
    # controls, so its first device callbacks belong to the timer wake.
    phases = ("none", "none") if power_wake else ("devices", "platform", "none", "none", "none")
    for cycle, phase in enumerate(phases, 1):
        step = cycle if power_wake else cycle + 1
        stage = window.index(f"shiba-ram-init: step={step} test={phase}")
        enter = window.index("PM: suspend entry (s2idle)", stage)
        exit_pm = window.index("PM: suspend exit", enter)
        if phase == "devices":
            first = last = window.index("PM: suspend debug: Waiting for 5 second(s).", enter, exit_pm)
        else:
            pins = [i for i in range(enter, exit_pm) if "shiba-ram-pins: " in window[i]]
            require(pins, "Missing pinctrl callbacks surrounding USB sleep")
            first, last = pins[0], pins[-1]
            if tcpm:
                # USI reconfigures in resume_noirq, before pinctrl resume_early.
                suspended = max(i for i in pins if "shiba-ram-pins: suspend " in window[i])
                resumed = min(i for i in pins if "shiba-ram-pins: resume " in window[i])
                if phase == "platform":
                    suspended = window.index("PM: suspend debug: Waiting for 5 second(s).", suspended, resumed)
                consumed.add(window.index(USI11, suspended + 1, resumed))
        # ram_end records each wake after returning from device resume.
        end = next((i for i in range(enter, exit_pm)
                    if window[i].startswith("shiba-ram-sleep: attempt=")), exit_pm)
        if power_wake:
            enter = window.index("shiba-ram-sleep: display blank dbv=0", enter, first)
            end = next((i for i in range(last, end)
                        if window[i].startswith("shiba-ram-sleep: display restore ")), -1)
        for controller in callbacks:
            suspend = window.index(controller + f"suspend cycle={cycle}")
            resume = window.index(controller + f"resume cycle={cycle}")
            require(enter < suspend < first and last < resume < end,
                    "Unexpected USB suspend or resume phase")
            if controller == "shiba-ram-hsi2c: ":
                # The child must quiesce its alert before the adapter sleeps,
                # and may re-enable it only once the adapter has resumed.
                alert = "managed alert" if replug_step == 2 else "alert"
                consumed.add(window.index(f"shiba-ram-tcpm: {alert} paused", enter + 1, suspend))
                consumed.add(window.index(f"shiba-ram-tcpm: {alert} resumed", resume + 1, end))
            consumed.update((suspend, resume))

    # The PHY inherits its rails at probe. No host controller is expected.
    probe = {"snps-eusb2-hsphy 11110000.phy: supply vdd not found, using dummy regulator",
             "snps-eusb2-hsphy 11110000.phy: supply vdda12 not found, using dummy regulator"}
    related = re.compile(r"(?i)usb|dwc3|udc|gadget|rndis|tcpm|g_zero|\b(?:111[01]0000|11210000)\b|"
                         r"shiba[- ]wlan|13120000\.pcie|BCM4398|\bBUG[ :]")
    port = re.compile(r"(?i)hsi2c(?!@)|\bi2c[- :]|10cb00(?:00|c0)\.|exynos-usi|usi11|tcpc|typec|"
                      r"MAX77759|20-0025|GPA8[.-]3|shiba-peric1-inherited.*(?:error|failed|unavailable)")
    options = []
    for i, line in enumerate(window[:window.index("reboot: Restarting system")]):
        if i in consumed or line.startswith("shiba-ram-init: udc "):
            continue  # Check the inventory and echo together in the ordered event stream.
        if power_wake and (line in (PERIC_CLOCKS, USI) or line.startswith("i2c-acpm acpm_mfd_bus@")):
            continue  # check_spi_host and check_acpm_setup require these exact records.
        if topology < i < ready and line in probe:
            probe.remove(line)
            consumed.add(i)
            continue
        if mode == "loopback" and line.startswith("Kernel command line: "):
            options.extend(arg for arg in line.split() if arg.startswith("g_zero."))
            continue
        if tcpm and i < topology and line.startswith("Kernel command line: "):
            # Firmware supplies this option for the stock driver.
            line = re.sub(r"(?<!\S)tcpci_max77759\.conf_sbu=1(?=\s|$)", "", line, count=1)
        require(not related.search(line), "Unexpected USB, PHY, gadget or radio event")
        require(not tcpm or not port.search(line), "Unexpected HSI2C11 or port event")
    require(not options or options == ["g_zero.loopdefault=1"], "Unexpected Gadget Zero options")
    return [line for i, line in enumerate(window) if i not in consumed], extra


def consume_power_usb(window):
    """Check the three USB exchanges at their precise positions in the input test."""
    window, usb = consume_usb_udc(window, mode="rndis", tcpm=True, power_wake=True)
    consumed = set()
    for step in range(3):
        udc = window.index(f"shiba-ram-init: udc step={step} devices=1 bound=1 active=1")
        echo = window.index(f"shiba-ram-ssh: echo step={step} bytes=65536")
        require(0 < udc and echo == udc + 1 and echo + 1 < len(window),
                "Missing or out-of-order Power test SSH echo")
        if step == 0:
            first = window.index("shiba-ram-init: ufs step=0 disks=4 ro=4 read=4096")
            require(first < udc and window[echo + 1].startswith("shiba-ram-init: display step=0 "),
                    "Missing initial USB check before display")
        elif step == 1:
            require(window[udc - 1] == "shiba-ram-init: input step=1 goodix=1 keys=1" and
                    window[echo + 1].startswith(DRIVER + "SHIBA_WDT_SAMPLE "),
                    "Missing USB check between timer wake and Volume Up wait")
        else:
            require(window[udc - 1].startswith("shiba-ram-init: input tap ") and
                    window[echo + 1].startswith("shiba-ram-input: off step=2 "),
                    "Missing USB check between tap and Goodix unbind")
        consumed.update((udc, echo))
    usb.update(usb_udc_checks=3, usb_pm_cycles=2, usb_gadget_bound=1, usb_ssh_host_keys=1, usb_ssh_echoes=3)
    return [line for i, line in enumerate(window) if i not in consumed], usb


def check_display_setup(window):
    """Require the stock scanout, simpledrm and the inherited Shoreline brightness."""
    failure = re.compile(r"(?i)(?:shiba-(?:stock-simplefb|display-probe|dsim-brightness):|"
                         r"simple-framebuffer |\[drm\]).*(?:failed|error|cannot|timed out|"
                         r"unexpected RX|discarded RX|PLL lock absent)")
    require(not any(failure.search(line) for line in window), "Unexpected display error")
    setup = [line for line in window if line.startswith((
        "shiba-stock-simplefb: excluded ", "shiba-display-probe: trigger unmasked:",
        "shiba-dsim-brightness: shoreline backlight inherited DBV "
    )) or "frame buffer device" in line or line == "shiba-ram-init: start"]
    require(len(setup) == 5 and setup[:3] == [
        "shiba-stock-simplefb: excluded 10371072 bytes at 0xfac00000 from the linear map",
        "shiba-display-probe: trigger unmasked: 00003070 -> 00003061",
        "simple-framebuffer simple-framebuffer: [drm] fb0: simpledrmdrmfb frame buffer device"
    ] and setup[-1] == "shiba-ram-init: start", "Missing or out-of-order display setup")
    match = re.fullmatch(r"shiba-dsim-brightness: shoreline backlight inherited DBV ([1-9][0-9]{2,3})",
                         setup[3])
    require(match and 209 <= int(match[1]) <= 3514, "Invalid inherited brightness")
    return int(match[1])


TOUCH_RAILS = re.compile(r"shiba-ram-acpm: touch step=([012]) "
                         r"ldo4=0x([0-9a-f]{2}) ldo25=0x([0-9a-f]{2})")


def check_spi_divider(window, first, driver):
    """The SPI driver reports its first prepare/restore pair only."""
    prefix = driver + " spi23.0: Shiba SPI20 divider "
    require(first + 2 < len(window), "Incomplete SPI divider trace")
    active = re.fullmatch(re.escape(prefix) + r"active reg=([0-9a-f]{7}f) ipclk=24960000 sck=6240000",
                          window[first])
    require(active and not (int(active[1], 16) & (1 << 16)), "Invalid or busy SPI divider")
    restored = first + 1
    if driver == "goodix-berlin-spi":
        # The input driver probes concurrently with the read-only disks.
        # Leave the SCSI probe messages in the stream for the UFS checks.
        probe = re.compile(r"sd 0:0:0:[0-3]: \[sd[a-d]\] (?:Write cache: disabled, "
                           r"read cache: enabled, supports DPO and FUA|Preferred minimum I/O size 4096 bytes)")
        while restored < len(window) and probe.fullmatch(window[restored]):
            restored += 1
    require(restored < len(window) and
            window[restored] == prefix + "restored reg=" + active[1][:-1] + "0",
            "SPI divider did not return to baseline")
    return restored


def consume_spi_divider(window):
    first = window.index("shiba-ram-consumer: release step=0 raw=1") + 1
    check_spi_divider(window, first, "shiba-ram-consumer")
    # The identity record must immediately follow. Leave all other SPI logs
    # intact so the normal host and consumer checks reject extra transfers.
    return window[:first] + window[first + 2:]


def check_irq_noise(window):
    unexpected = re.compile(r"(?i)gpn0|\btap\b|(?:disabling|unhandled|bad) irq|"
                            r"\birq\b.*(?:nobody cared|failed|error|unhandled)")
    require(not any(unexpected.search(line) for line in window),
            "Unexpected touch IRQ or tap activity")


def consume_touch_irq(window):
    """Validate the single tap after the second wake, then check the full identity trace."""
    parent = window.index("shiba-ram-irq: GPN0-0 parent installed")
    start = window.index("shiba-ram-init: start")
    ready = window.index("shiba-ram-consumer: identity step=2 bytes=28 checksum=ok match=1") + 1
    done = window.index("shiba-ram-init: identity step=2 match off") + 1
    require(parent < start < ready and ready + 2 < done < len(window),
            "Unexpected touch IRQ or tap order")
    early = counters(window[ready], "shiba-ram-consumer: tap ready step=2", ("empty", "idle"))
    require(early["empty"] + early["idle"] <= 1, "Multiple touch IRQs before the tap window")
    require(window[ready + 2].startswith("shiba-ram-consumer: reassert step=2 ") and
            window[done] == "shiba-ram-init: tap verified off", "Unexpected touch tap sequence")
    tap = counters(window[ready + 1], "shiba-ram-consumer: tap step=2",
                   ("frames", "skipped", "type"), " press=1 release=1")
    require(tap["frames"] >= 2 and tap["frames"] + tap["skipped"] <= 256,
            "Invalid touch tap frame or skipped IRQ count")
    # goodix_berlin_report_state() excludes stylus hover and stylus contacts.
    require(tap["type"] <= 15 and tap["type"] not in (1, 3), "Invalid touch point type")
    consumed = {parent, ready, ready + 1, done}
    remaining = [line for i, line in enumerate(window) if i not in consumed]
    check_irq_noise(remaining)
    return remaining, tap, early


USI = "exynos-usi 111d00c0.usi: adapter-only USI CON=00000000 OPTION=00000001 preserved"


def check_spi_host(window, dbv, *, touch_rails):
    """Check the SPI host independently of UFS and watchdog probe order."""
    setup = ["shiba-spi-adapter: USI2_HSI0 topology installed with inherited SPI20 pad mux",
             PERIC_CLOCKS, USI, "shiba-ram-init: start"]
    # Pinctrl uses suspend_late and resume_early. The USI parent must reconfigure
    # at resume_noirq before the host can resume. check_controllers verifies
    # all 13 individual controllers in the main sequence.
    cycle = (["shiba-ram-sleep: display blank dbv=0", "shiba-ram-spi: host suspended"]
             + ["suspend"] * 13 + [USI] + ["resume"] * 13
             + ["shiba-ram-spi: host resumed", f"shiba-ram-sleep: display restore dbv={dbv}"])
    # Also catch errors, transfer traces and any touch driver activity.
    related = re.compile(r"(?i)(?:\b|_)spi\d*(?:\b|_)|111d0000|exynos-usi|USI11 clocks|goodix|gt9916|touch|"
                         r"shiba-peric1-inherited.*(?:error|failed|unavailable)")
    timeline = []
    for line in window:
        if line.startswith("shiba-ram-init: spi ") or (touch_rails and TOUCH_RAILS.fullmatch(line)):
            continue  # PID 1 checks are paired with the display records below.
        if "shiba-ram-pins: suspend " in line:
            timeline.append("suspend")
        elif "shiba-ram-pins: resume " in line:
            timeline.append("resume")
        elif (line == "shiba-ram-init: start" or line.startswith("shiba-ram-sleep: display ")
              or related.search(line)):
            timeline.append(line)
    require(timeline == setup + cycle * 2, "Unexpected SPI host, USI or touch event")


ACPM_MFD_READY = "shiba-ram-acpm: S2MPG14 common map ready"
TOUCH_MODE_WARNINGS = ("LDO4M: mapping for mode 3 not defined", "LDO25M: mapping for mode 3 not defined")
TOUCH_REGISTRATIONS = ("shiba-ram-acpm: registered LDO4M", "shiba-ram-acpm: registered LDO25M")


def acpm_mfd_setup(*, touch_provider):
    """Expected DT edits per bus. Only the main PMIC has a matching MFD driver."""
    buses = []
    for addr, chip in (("15500000", 14), ("15510000", 15)):
        prefix = f"i2c-acpm acpm_mfd_bus@{addr}: "
        path = f"/acpm_mfd_bus@{addr}/s2mpg{chip}mfd@0"
        events = [prefix + f"removing unowned {prop} from {path}"
                  for prop in ("interrupts", "interrupt-parent")]
        if chip == 14:
            # With the provider active, exclude even the three supported USB LDOs.
            retained = (4, 25) if touch_provider else (4, 8, 9, 19, 25)
            filtered = [f"BUCK{i}M" for i in range(1, 10)]
            filtered += [f"LDO{i}M" for i in range(1, 26) if i not in retained]
            events += [prefix + f"disabling unsupported regulator {path}/regulators/{rail}"
                       for rail in filtered]
            events.append(prefix + "preserving gpa9-4 SMPL_WARN pin")
            if touch_provider:
                events.extend(TOUCH_MODE_WARNINGS)
                events.extend(TOUCH_REGISTRATIONS)
            events.append(ACPM_MFD_READY)
        buses.append(events)
    return buses


TOUCH_POWER_PREFIX = "shiba-ram-consumer: power step="
# Bring up VDDIO before AVDD and turn them off in reverse order with reset low.
TOUCH_POWER_SEQUENCE = ((0x3c, 0xec), (0xfc, 0xec), (0x3c, 0xec), (0x3c, 0x2c))


def check_acpm_setup(window, *, acpm_mfd, touch_rails, touch_provider, touch_power):
    prefix = "exynos-acpm-protocol 15110000.acpm_ipc: "
    # Bare /hsi2c@... paths occur in ordinary DT dependency-cycle notices.
    # The MMIO address can also occur inside a decimal watchdog timestamp.
    related = re.compile(r"(?i)acpm|pmic|s2mpg|mbox|mailbox|(?:ldo|buck)[0-9]|rail|"
                         r"(?<!\d)15500000(?!\d)|hsi2c(?!@)|i2c-exynos|exynos.*i2c|samsung.*i2c")
    provider = re.compile(r"(?i)regulator|regmap|mapping for mode|\b(?:write|update)(?:_[a-z]+)*\b")
    # Unrelated RAM boot records that also mention regulators or writes.
    unrelated = re.compile(r"exynos-ufshc 13200000\.ufs: ufshcd_populate_vreg: Unable to find "
                           r"(?:vdd-hba|vccq2?)-supply regulator, assuming enabled|"
                           r"CPU features: detected: Stage-2 Force Write-Back|"
                           r"sd 0:0:0:[0-3]: \[sd[a-d]\] Write cache: disabled, read cache: enabled, "
                           r"supports DPO and FUA")
    setup = []
    pending = acpm_mfd_setup(touch_provider=touch_provider) if acpm_mfd else []
    cleanup_skipped = False
    for i, line in enumerate(window):
        if line == "reboot: Restarting system":
            break  # The returning bootloader also logs PMIC and ACPM activity.
        if line == "shiba-ram-init: start":
            require(len(setup) == 17, "Missing ACPM setup before PID 1")
        elif line.startswith(prefix):
            setup.append(line.removeprefix(prefix))
        elif acpm_mfd and (line.startswith("i2c-acpm ") or line == ACPM_MFD_READY or
                           line in TOUCH_MODE_WARNINGS or line in TOUCH_REGISTRATIONS):
            # Probes can interleave, but each bus must follow its own sequence.
            bus = next((queue for queue in pending if queue and queue[0] == line), None)
            require(len(setup) == 17 and bus, "Unexpected ACPM MFD setup")
            bus.pop(0)
        elif touch_rails and TOUCH_RAILS.fullmatch(line):
            require(i and window[i - 1].startswith("shiba-ram-init: spi "),
                    "Unexpected touch rail read position")
        elif line.startswith("shiba-ram-init: acpm "):
            # The event parser also checks the step number, exact result and count.
            require(not any(pending), "Incomplete ACPM MFD setup before ID read")
            previous = "shiba-ram-acpm: touch " if touch_rails else "shiba-ram-init: spi "
            require(i and window[i - 1].startswith(previous), "Unexpected ACPM read position")
        elif touch_power and line.startswith(TOUCH_POWER_PREFIX):
            continue  # Exact LDO values and order checked in spi_inventory.
        elif touch_provider and line == "regulator: Not disabling unused regulators":
            # The regulator core's delayed cleanup returns before touching
            # any supplies when regulator_ignore_unused is active.
            require(not cleanup_skipped, "Repeated regulator cleanup")
            cleanup_skipped = True
        else:
            require(not related.search(line), "Unexpected ACPM, PMIC or transport event")
            if touch_provider and not line.startswith("Kernel command line: "):
                require(not provider.search(line) or unrelated.fullmatch(line),
                        "Unexpected regulator or write event")
    require(len(setup) == 17 and
            setup[0] == "shmem: num_chans=16 chans_off=0x9224 sram=360448 headroom=2",
            "Unexpected ACPM setup")
    channel = re.compile(r"chan([0-9]+): id=\1 res=(?:[0-9a-f]{8} ){3}"
                         r"rx=[0-9]+/[0-9]+/[0-9]+ tx=[0-9]+/[0-9]+/[0-9]+ "
                         r"qlen=[0-9]+ mlen=[0-9]+ res2=[0-9a-f]{8} [0-9a-f]{8} poll=[0-9]+")
    for i, line in enumerate(setup[1:]):
        match = channel.fullmatch(line)
        require(match and match[1] == str(i), "Unexpected ACPM channel descriptor")
    # Only channel 2 is used. Match the PMIC queue layout in shiba-pmic-id.c.
    require(setup[3] == "chan2: id=2 res=00000004 00000008 00000001 rx=246504/246508/246512 "
            "tx=246408/246412/246416 qlen=5 mlen=16 res2=00000002 a5100000 poll=1",
            "Unexpected ACPM PMIC queue")


TOUCH_ACQUIRED = "shiba-ram-consumer: acquired GPP21-2 active-low AVDD VDDIO"
# The reserved log_array_reset and reset-only watchdog messages are unrelated.
TOUCH_RELATED = re.compile(r"(?i)gpp21|(?<!log_array_)reset(?!-only, no FIQ/)|"
                           r"avdd|vddio|consumer|identity|gpiod?[_-](?:dir|set)")


def check_touch_consumer(window, *, touch_reset, touch_power, touch_release, touch_identity):
    """Allow asynchronous acquisition, then require contiguous records after ACPM."""
    acquired = False
    read_after = "shiba-ram-consumer: reset step=" if touch_reset else "shiba-ram-init: acpm "
    result = "shiba-ram-init: reset " if touch_reset else "shiba-ram-init: consumer "
    power_after = ("shiba-ram-consumer: reset step=", TOUCH_POWER_PREFIX)
    if touch_power:
        read_after = TOUCH_POWER_PREFIX
        result = "shiba-ram-init: release " if touch_release else "shiba-ram-init: power "
    if touch_release:
        power_after += ("shiba-ram-consumer: reassert step=",)
    reassert_after = "shiba-ram-consumer: release step="
    if touch_identity:
        result = "shiba-ram-init: identity "
        reassert_after = "shiba-ram-consumer: identity step="
    for i, line in enumerate(window):
        if line == "reboot: Restarting system":
            break
        if line == TOUCH_ACQUIRED:
            require(not acquired, "Duplicate touch consumer probe")
            acquired = True
        elif touch_reset and line.startswith("shiba-ram-consumer: reset step="):
            require(acquired and i and window[i - 1].startswith("shiba-ram-init: acpm "),
                    "Unexpected touch reset position")
        elif touch_power and line.startswith(TOUCH_POWER_PREFIX):
            require(i and window[i - 1].startswith(power_after),
                    "Unexpected touch power transition position")
        elif touch_release and line.startswith("shiba-ram-consumer: release step="):
            require(i and window[i - 1].startswith(TOUCH_POWER_PREFIX),
                    "Unexpected touch reset release position")
        elif touch_identity and line.startswith("shiba-ram-consumer: identity step="):
            require(i and window[i - 1].startswith("shiba-ram-consumer: release step="),
                    "Unexpected touch identity position")
        elif touch_release and line.startswith("shiba-ram-consumer: reassert step="):
            require(i and window[i - 1].startswith(reassert_after),
                    "Unexpected touch reset reassertion position")
        elif line.startswith("shiba-ram-consumer: step="):
            require(acquired and i and window[i - 1].startswith(read_after),
                    "Unexpected touch consumer read position")
        elif line.startswith(result) and (not touch_power or line.endswith(" off")):
            require(i and window[i - 1].startswith("shiba-ram-consumer: step="),
                    "Unexpected touch consumer result position")
        else:
            require(not TOUCH_RELATED.search(line), "Unexpected touch consumer or reset activity")
    require(acquired, "Missing touch consumer probe")


def consume_touch_input(window):
    """Check the bound Berlin SPI driver separately from the profile 33 raw tap."""
    parent = window.index("shiba-ram-irq: GPN0-0 parent installed")
    first = next((i for i, line in enumerate(window) if "Shiba SPI20 divider active" in line), -1)
    require(parent < window.index("shiba-ram-init: start") and
            max(parent, window.index(USI), window.index(ACPM_MFD_READY)) < first,
            "Missing or out-of-order Goodix IRQ, supplies or clock")
    restored = check_spi_divider(window, first, "goodix-berlin-spi")
    info = window.index("goodix-berlin-spi spi23.0: IC info 199 bytes, touch data at 0x10308, "
                        "14 bytes per contact")
    on = [window.index(f"shiba-ram-input: on step={step} reset=1 ldo4=0xfc ldo25=0xec")
          for step in range(3)]
    off = [window.index(f"shiba-ram-input: off step={step} reset=0 ldo4=0x3c ldo25=0x2c")
           for step in range(3)]

    # Registration can interleave with other probes. Require two distinct devices
    # on the correct buses, allowing either one to claim input0.
    keys = "input: gpio_keys as /devices/platform/gpio_keys/input/input"
    panel = ("input: Goodix Berlin Capacitive TouchScreen as /devices/platform/111d00c0.usi/"
             "111d0000.spi/spi_master/spi23/spi23.0/input/input")
    number = int(keys + "1" in window)
    key_probe = window.index(keys + str(number))
    touch_probe = window.index(panel + str(1 - number))
    inventory = window.index("shiba-ram-init: spi step=0 hosts=1 devices=1")
    require(restored < on[0] < info < touch_probe < inventory and key_probe < inventory,
            "Missing or mistimed input driver binding")
    consumed = {parent, first, restored, info, key_probe, touch_probe, *on, *off}
    for step in range(3):
        check = window.index(f"shiba-ram-init: acpm step={step} id=match rails=match provider=2") + 1
        require(check < len(window) and window[check] == f"shiba-ram-init: input step={step} goodix=1 keys=1",
                "Missing or mistimed evdev inventory")
        consumed.add(check)
        if step < 2:
            # The SPI child suspends first and resumes last. UFS may run
            # independently within these phases.
            blank = window.index("shiba-ram-sleep: display blank dbv=0", check)
            suspend = window.index("shiba-ram-spi: host suspended", check)
            resume = window.index("shiba-ram-spi: host resumed", check)
            restore = next((i for i in range(check, len(window))
                            if window[i].startswith("shiba-ram-sleep: display restore ")), -1)
            require(blank < off[step] < suspend < resume < on[step + 1] < restore,
                    "Goodix power changes outside SPI callback order")

    # PID 1 checks the remaining watchdog budget before polling evdev.
    # Keep this sample in the stream for paired_report to check its ticks.
    require(check + 1 < len(window) and window[check + 1].startswith(DRIVER + "SHIBA_WDT_SAMPLE "),
            "Missing watchdog check before evdev tap")
    ready = check + 2
    require(window[ready:ready + 1] == ["shiba-ram-init: input ready step=2"] and
            off[2] == ready + 2 and window[ready + 3:ready + 5] ==
            ["shiba-ram-init: input unbound", "shiba-ram-init: result=pass"],
            "Missing or out-of-order tap window or Goodix unbind")
    count = counters(window[ready + 1], "shiba-ram-init: input tap", ("reports",),
                     " press=1 release=1")["reports"]
    require(2 <= count <= 256, "Invalid evdev report count")
    consumed.update((ready, ready + 1, ready + 3))
    remaining = [line for i, line in enumerate(window) if i not in consumed]
    check_irq_noise(remaining)
    require(not any(line.startswith("input:") or TOUCH_RELATED.search(line)
                    for line in remaining[:remaining.index("reboot: Restarting system")]),
            "Unexpected input or reset activity")
    return remaining, count


def keys_report(window, *, power=False, ufs=False, display=False, spi_host=False, acpm_read=False,
                acpm_mfd=False, touch_rails=False, touch_provider=False, touch_consumer=False,
                touch_reset=False, touch_power=False, touch_release=False, touch_identity=False,
                touch_input=False, usb_power=False):
    """All key profiles exclude PCIe and radio activity."""
    # Stock v4 supplies this switch. These small images ignore external boot configuration.
    bootconfig = "WARNING: 'bootconfig' found on the kernel command line but CONFIG_BOOT_CONFIG is not set."
    if touch_identity or touch_input:
        known = (bootconfig, "Warning: unable to open an initial console.")
        require(not any(re.search(r"(?i)\bwarn(?:ing)?\b", line) for line in window if line not in known),
                "Unexpected warning during touch test")
    if touch_identity:
        window = consume_spi_divider(window)
    require(not any(re.search(r"Kernel panic|Internal error:|WARNING:|Oops:|\bBUG[ :]|"
                              r"SHIBA_WDT_(?!PING_WRITE|SAMPLE)|shiba-wdt-handoff:|"
                              r"shiba-wlan-|shiba wlan:|13120000\.pcie|BCM4398|"
                              r"gpio-keys .*failed|failed to configure IRQ", line)
                    for line in window if line != bootconfig), "Unexpected device or power-management event")
    records = [line.removeprefix(DRIVER) for line in window
               if line.startswith(("shiba-ram-", "reboot:")) or
               any(tag in line for tag in ("SHIBA_WDT_", "PM: suspend", "shiba-cl0:",
                                           "shiba-ram-pins:", "shiba-ram-ufs:", "shiba-ram-h8:"))]
    if ufs:
        check_ufs_setup(window, records)
        check_ufs_luns(window)
    else:
        require(not any("Shiba first-probe read-only policy" in line for line in window),
                "Unexpected storage probe")
    dbv = check_display_setup(window) if display else None
    spi_devices = 1 if touch_identity or touch_input else 0
    if spi_host:
        check_spi_host(window, dbv, touch_rails=touch_rails)
        records = [line for line in records if not line.startswith("shiba-ram-spi:")]
    if acpm_read:
        check_acpm_setup(window, acpm_mfd=acpm_mfd, touch_rails=touch_rails,
                         touch_provider=touch_provider, touch_power=touch_power)
        if acpm_mfd:
            records.remove(ACPM_MFD_READY)
        if touch_provider:
            for registration in TOUCH_REGISTRATIONS:
                records.remove(registration)
    if touch_consumer:
        check_touch_consumer(window, touch_reset=touch_reset, touch_power=touch_power,
                             touch_release=touch_release, touch_identity=touch_identity)
        records.remove(TOUCH_ACQUIRED)
    events = iter(records)
    rail_samples = []
    consumer_samples = []
    reset_before = []
    reset_immediate = []
    pings = 0

    def expect(text):
        require(next(events, None) == text, "Missing or out-of-order key event")

    def spi_inventory(step):
        expect(f"shiba-ram-init: spi step={step} hosts=1 devices={spi_devices}")
        if touch_rails:
            sample = TOUCH_RAILS.fullmatch(next(events, ""))
            require(sample and sample[1] == str(step), "Missing or out-of-order touch rail read")
            rail_samples.append((int(sample[2], 16), int(sample[3], 16)))
            require(rail_samples[-1] == rail_samples[0], "Touch rail settings changed")
        if acpm_read:
            suffix = " rails=match" if touch_rails else ""
            if touch_provider:
                suffix += " provider=2"
            expect(f"shiba-ram-init: acpm step={step} id=match{suffix}")
        if touch_reset:
            reset = counters(next(events, ""), f"shiba-ram-consumer: reset step={step}",
                             ("before",), " after=0 raw=0")
            # GPIO direction 1 (input) is allowed only before the initial assertion.
            require(reset["before"] == 0 or (step == 0 and reset["before"] == 1),
                    "Unexpected touch reset direction")
            reset_before.append(reset["before"])
        if touch_power:
            for ldo4, ldo25 in TOUCH_POWER_SEQUENCE:
                expect(f"{TOUCH_POWER_PREFIX}{step} ldo4=0x{ldo4:02x} ldo25=0x{ldo25:02x} reset=0")
                if touch_release and (ldo4, ldo25) == (0xfc, 0xec):
                    expect(f"shiba-ram-consumer: release step={step} raw=1")
                    if touch_identity:
                        expect(f"shiba-ram-consumer: identity step={step} bytes=28 checksum=ok match=1")
                    sample = counters(next(events, ""), f"shiba-ram-consumer: reassert step={step}",
                                      ("immediate",), " raw=0")
                    require(sample["immediate"] in (0, 1), "Invalid immediate touch reset level")
                    reset_immediate.append(sample["immediate"])
        if touch_consumer:
            sample = counters(next(events, ""), f"shiba-ram-consumer: step={step}",
                              ("reset_raw", "avdd_uv", "vddio_uv", "enabled"))
            require(sample["reset_raw"] in (0, 1) and sample["avdd_uv"] == 3300000 and
                    sample["vddio_uv"] == 1800000 and not sample["enabled"],
                    "Invalid touch consumer state")
            consumer_samples.append(sample)
            require(sample == consumer_samples[0], "Touch consumer state changed")
            if touch_reset:
                require(sample["reset_raw"] == 0, "Touch reset is not low")
                if touch_identity:
                    expect(f"shiba-ram-init: identity step={step} match off")
                elif touch_power:
                    action = "release" if touch_release else "power"
                    expect(f"shiba-ram-init: {action} step={step} off")
                else:
                    expect(f"shiba-ram-init: reset step={step} output-low")
            else:
                expect(f"shiba-ram-init: consumer step={step} match")

    def reload(line, active, owner=True):
        nonlocal pings
        pings += 1
        ping = PING.fullmatch(line)
        require(ping and int(ping[2]) == pings and (not owner or ping[3] == "1")
                and int(ping[4]) == active, "Invalid key test watchdog reload")

    for event in events:
        if event == "shiba-ram-init: start":
            break
        reload(event, 0, owner=False)
    else:
        raise ValueError("Missing key test start")
    reload(next(events, ""), 0)
    expect("shiba-ram-init: pins step=0 controllers=13 banks=56")
    if ufs:
        check_ufs_read(expect, 0, 0, hibern8=True, device_sleep=True)
    if display:
        expect(f"shiba-ram-init: display step=0 dbv={dbv} frame=blue")
    if spi_host:
        spi_inventory(0)
    if power or spi_host:
        result = paired_report(events, expect, reload, ufs=ufs, dbv=dbv, spi_host=spi_host,
                               spi_inventory=spi_inventory, touch_input=touch_input, power_wake=power,
                               usb_power=usb_power)
        if spi_host:
            result.update(spi_devices=spi_devices)
        if acpm_read:
            result.update(acpm_id_reads=3)
        if acpm_mfd:
            result.update(acpm_mfd_maps=1)
        if touch_rails:
            require(len(rail_samples) == 3, "Missing touch rail checks")
            ldo4, ldo25 = rail_samples[0]
            result.update(touch_rail_checks=len(rail_samples), ldo4_mode=ldo4 >> 6,
                          ldo4_selector=ldo4 & 0x3f, ldo25_mode=ldo25 >> 6, ldo25_selector=ldo25 & 0x3f)
            if touch_provider:
                # Only the bound input driver keeps both supplies on between sleeps.
                expected = (0xfc, 0xec) if touch_input else (0x3c, 0x2c)
                require((ldo4, ldo25) == expected, "Unexpected touch provider settings")
                result.update(touch_regulators=len(TOUCH_REGISTRATIONS))
        if touch_consumer:
            require(len(consumer_samples) == 3, "Missing touch consumer checks")
            result.update(touch_consumer_checks=len(consumer_samples))
            result.update({f"touch_{key}": value for key, value in consumer_samples[0].items()})
        if touch_reset:
            result.update(touch_reset_output_checks=len(reset_before), touch_reset_before=reset_before)
        if touch_power:
            result.update(touch_power_cycles=len(consumer_samples),
                          touch_power_checks=len(consumer_samples) * len(TOUCH_POWER_SEQUENCE))
        if touch_release:
            result.update(touch_reset_releases=len(consumer_samples),
                          touch_reset_reassertions=len(reset_immediate),
                          touch_reset_immediate=reset_immediate)
        if touch_identity:
            result.update(touch_identity_checks=len(reset_immediate), touch_identity_bytes=28,
                          spi_divider_pairs=1)
        return result
    expect("shiba-ram-init: keys ready")
    samples = []
    event = next(events, "")
    while PING.fullmatch(event):
        reload(event, 1)
        samples.append(core_sample(events, minimum=58))
        event = next(events, "")
    require(1 <= len(samples) <= 12, "Invalid key wait reload count")
    for index, sample in enumerate(samples):
        require(15 * index <= sample[0] / 1e9 < 15 * (index + 1) + 13,
                "Missing or late wait reload")
    before = samples[-1]
    require(event == "shiba-ram-init: key code=115 value=1", "Expected Volume Up")
    expect("shiba-ram-init: key code=115 value=0")
    for code in (114, 116):
        for value in (1, 0):
            expect(f"shiba-ram-init: key code={code} value={value}")
    after = core_sample(events, minimum=26)
    drop = countdown([before, after])
    expect("shiba-ram-init: pins step=1 controllers=13 banks=56")
    done = re.fullmatch(r"shiba-ram-init: keys done elapsed_ms=([0-9]{1,5}) wakes=0",
                        next(events, ""))
    require(done and 0 < int(done[1]) < 30000 and
            abs((after[0] - before[0]) / 1_000_000 - int(done[1])) < 100,
            "Invalid key test duration")
    expect("shiba-ram-init: result=pass")
    expect("reboot: Restarting system")
    require(next(events, None) is None, "Unexpected trailing event")
    return {"keys": 3, "elapsed_ms": int(done[1]), "wakes": 0, "countdown_ticks": drop}


def wait_for_start(events, expect, reload, previous_ns):
    expect("shiba-ram-init: start ready")
    for feeds in range(12):
        line = next(events, "")
        require(line != "shiba-ram-init: result=fail",
                f"No valid Volume Up release after {feeds} reloads, Power wake not attempted")
        if not PING.fullmatch(line):
            elapsed = counters(line, "shiba-ram-init: start released", ("elapsed_ms",))["elapsed_ms"]
            # A press just before the next feed can take two seconds to release.
            require(0 < elapsed < 180000 and
                    feeds * 15000 <= elapsed <= (feeds + 1) * 15000 + 2500,
                    "Invalid Volume Up wait")
            return elapsed, feeds
        reload(line, 1)
        current_ns = core_sample(events, minimum=58)[0]
        require(abs((current_ns - previous_ns) / 1_000_000 - 15000) < 500,
                "Mistimed Volume Up wait reload")
        previous_ns = current_ns
    raise ValueError("Too many Volume Up wait reloads")


def paired_report(events, expect, reload, *, ufs, dbv, spi_host, spi_inventory, touch_input, power_wake,
                  usb_power):
    """Require a timer control, then a Power IRQ or another timer."""
    helper = Path(__file__).resolve().parents[1] / "tools/shiba-ram-pins.py"
    providers = runpy.run_path(str(helper))["providers"]()
    elapsed, wakes, drops = [], [], []
    for step in (1, 2):
        power = step == 2 and power_wake
        minimum = 30 if power else 45
        expect(f"shiba-ram-init: step={step} test=none")
        reload(next(events, ""), 1)
        samples = [core_sample(events, minimum=58)]
        if power:
            expect("shiba-ram-init: power ready")
        expect("PM: suspend entry (s2idle)")
        if dbv is not None:
            expect("shiba-ram-sleep: display blank dbv=0")
        if ufs:
            check_ufs_suspend(expect, step, hibern8=True, device_sleep=True)
        samples.append(core_sample(events, minimum=55))
        expect(f"shiba-cl0: suspend left={samples[-1][2]}")
        check_controllers(events, providers, "suspend")
        check_controllers(events, providers, "resume")
        samples.append(core_sample(events, minimum=minimum))
        expect(f"shiba-cl0: resume left={samples[-1][2]}")
        if ufs:
            check_ufs_resume(expect, step, hibern8=True, device_sleep=True)
        if dbv is not None:
            expect(f"shiba-ram-sleep: display restore dbv={dbv}")
        if power:
            irq = counters(next(events, ""), "shiba-ram-sleep: power", ("irq", "wake_irq"),
                           " idle=1 fallback=0")
            require(0 < irq["irq"] == irq["wake_irq"] <= 0x7fffffff, "Invalid Power wake IRQ")
        wake = counters(next(events, ""), f"shiba-ram-sleep: attempt={step} entered=1",
                        ("elapsed_ms",), f" wakes={step}")["elapsed_ms"]
        require(0 < wake < 22000 if power else 1900 <= wake < 2500, "Invalid idle duration")
        wakes.append(wake)
        expect("PM: suspend exit")
        duration = counters(next(events, ""), f"shiba-ram-init: step={step}",
                            ("elapsed_ms",))["elapsed_ms"]
        require(wake <= duration <= (25000 if power else 8500), "Invalid suspend round trip")
        elapsed.append(duration)
        samples.append(core_sample(events, minimum=minimum))
        expect(f"shiba-ram-init: watchdog step={step} before={samples[0][2]} "
               f"after={samples[-1][2]}")
        interval = (samples[-1][0] - samples[0][0]) / 1_000_000
        require(abs(interval - duration) < 100, "Samples do not bracket suspend")
        drops.append(countdown(samples))
        expect(f"shiba-ram-init: pins step={step} controllers=13 banks=56")
        if ufs:
            check_ufs_read(expect, step, step, hibern8=True, device_sleep=True)
        if dbv is not None:
            frame = "green" if step == 2 else "blue"
            expect(f"shiba-ram-init: display step={step} dbv={dbv} frame={frame}")
        if power:
            expect(f"shiba-ram-init: power done irq={irq['irq']} press=1 release=1")
        if spi_host:
            spi_inventory(step)
            if touch_input and step == 2:
                budget = core_sample(events, minimum=minimum)
                countdown([samples[-1], budget])
                # The time-left ioctl follows the userspace deadline check.
                # Allow the same 100 ms sample skew as the suspend check.
                deadline = 230 if power else 16
                require(budget[0] < deadline * 1_000_000_000 + 100_000_000, "Late tap window")
        if power_wake and step == 1:
            if usb_power:
                # The host can take seconds to enumerate and finish SSH.
                # Time the Volume Up wait from the check after that exchange.
                budget = core_sample(events, minimum=30)
                countdown([samples[-1], budget])
                samples.append(budget)
            wait_ms, feeds = wait_for_start(events, expect, reload, samples[-1][0])
    expect("shiba-ram-init: result=pass")
    expect("reboot: Restarting system")
    require(next(events, None) is None, "Unexpected trailing event")
    result = {"stage_reloads": len(drops), "countdown_ticks": drops, "controllers": len(providers),
              "banks": sum(map(len, providers.values())), "callback_pairs": 2 * len(providers)}
    if power_wake:
        result.update(timer_ms=wakes[:1], power_ms=wakes[1], power_irq=irq["irq"],
                      wait_ms=wait_ms, wait_reloads=feeds)
    else:
        result.update(timer_ms=wakes)
    if spi_host:
        result.update(spi_hosts=1, spi_pm_cycles=2, usi_option_checks=3)
    result.update(round_trip_ms=elapsed, wakes=2)
    if ufs:
        result.update(ufs_disks_ro=4, ufs_reads=3, ufs_pm_cycles=2, hibern8_cycles=2,
                      device_sleep_cycles=2, active_mode_reads=3)
    if dbv is not None:
        result.update(display_dbv=dbv, display_blanks=2, display_restores=2,
                      display_frames=["blue", "blue", "green"])
    return result


def check_replug(events, expect, reload, last_check_ns, usb):
    """Check the wait after the selected PM stage, then require the same port."""
    previous = reload(True)
    require(previous > last_check_ns, "Replug wait started before the preceding PM stage completed")
    expect("shiba-ram-init: replug wait=180")
    feeds = 1
    line = next(events, "")
    while line.startswith("SHIBA_WDT_PING_WRITE "):
        current = reload(True, line)
        require(feeds < 9 and abs(current - previous - 20_000_000_000) < 500_000_000,
                "Unexpected replug wait reload")
        previous = current
        feeds += 1
        line = next(events, "")
    down = counters(line, "shiba-ram-init: replug detached", ("irq", "down_ms"))
    require(down["irq"] == usb["usb_tcpm_irq"] and 1000 <= down["down_ms"] < 25000,
            "Invalid USB detach evidence")
    expect(f"shiba-ram-init: replug managed irq={usb['usb_tcpm_irq']} cc=0x{usb['usb_tcpm_cc']:02x}")
    usb.update(usb_tcpm_checks=8, usb_replug_down_ms=down["down_ms"], usb_replug_reloads=feeds)
    return previous


def report(capture, installed_release=INSTALLED_RELEASES[0]):
    lines = capture.decode(errors="replace").splitlines()
    window, ram_release, profile = boot_window(lines, installed_release)
    if profile == 41:
        require("shiba-ram-init: read mismatch /sys/kernel/shiba_ram_wakes" not in window,
                "Managed USB wake counter unavailable or unexpected")
        require("shiba-ram-init: result=fail" not in window, "Managed USB init failed")
    usb_power = profile == 42
    if usb_power:
        window, usb_extra = consume_power_usb(window)
        profile = 35  # One timer wake, one Power wake and a Goodix tap.
    if 19 <= profile <= 35:
        if profile == 33:
            window, tap, early = consume_touch_irq(window)
        if profile >= 34:
            window, reports = consume_touch_input(window)
        result = keys_report(window, power=20 <= profile <= 22 or profile == 35, ufs=profile >= 21,
                             display=profile >= 22, spi_host=profile >= 23, acpm_read=profile >= 24,
                             acpm_mfd=profile >= 25, touch_rails=profile >= 26,
                             touch_provider=profile >= 27, touch_consumer=28 <= profile <= 33,
                             touch_reset=29 <= profile <= 33, touch_power=30 <= profile <= 33,
                             touch_release=31 <= profile <= 33, touch_identity=32 <= profile <= 33,
                             touch_input=profile >= 34, usb_power=usb_power)
        if profile == 33:
            result.update(touch_irq_parents=1, touch_empty_irqs=early["empty"],
                          touch_idle_reports=early["idle"], touch_tap_frames=tap["frames"],
                          touch_skipped_irqs=tap["skipped"], touch_point_type=tap["type"],
                          touch_tap_presses=1, touch_tap_releases=1)
        if profile >= 34:
            result.update(spi_divider_pairs=1, touch_irq_parents=1, goodix_pm_cycles=2,
                          touch_input_checks=3, touch_tap_reports=reports,
                          touch_tap_presses=1, touch_tap_releases=1, touch_unbinds=1)
        if usb_power:
            require(result["power_irq"] != usb_extra["usb_tcpm_irq"], "Power and USB alert share an IRQ")
            result.update(usb_extra)
        return result
    replug_step = {40: 7, 41: 2}.get(profile)
    usb_mode = "rndis" if 38 <= profile <= 41 else {36: "", 37: "loopback"}.get(profile)
    if usb_mode is not None:
        check_ufs_luns(window)
        window, usb_extra = consume_usb_udc(window, mode=usb_mode, tcpm=profile >= 39, replug_step=replug_step)
        profile = 6  # Same six UFS device-sleep stages, without any WLAN driver.
    spare = profile == 15
    compare = profile in (14, 15)
    joined = profile == 18
    depart = profile == 17 or joined
    interleave = profile == 16 or depart
    core = profile >= 2
    pins = profile >= 3
    ufs = profile >= 4
    hibern8 = profile >= 5
    device_sleep = profile >= 6
    wlan = profile >= 7
    restart = profile >= 8
    resources = profile == 9
    attach = profile == 10
    repeat = profile >= 13
    station = profile >= 12
    cycles = 8 if repeat else 2 if restart else 1
    radio = profile >= 11
    if pins:
        helper = Path(__file__).resolve().parents[1] / "tools/shiba-ram-pins.py"
        providers = runpy.run_path(str(helper))["providers"]()
    if restart:
        require(not any(re.search(r"PLL sample=|PHY PLL split|PHY input split|restart PLL selector "
                                  r"readback=|PLL source selection failed|PHY gate restore retry",
                                  line) for line in window), "Unexpected PHY clock event")
    if compare:
        require(not any(re.search(r"\bBUG[ :]|Bad page state|shiba skb:|shiba spare:|SLUB:? kmalloc-2k\b",
                                  line) for line in window), "Unexpected allocator event")
    require(not any(re.search(r"Kernel panic|Internal error:|WARNING: CPU:|Oops:|"
                              r"shiba-wdt-handoff: (?:expired|stopped|refused)", line)
                    for line in window), "Unexpected kernel or watchdog event")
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
        # The departure record has a mandatory numeric timeout_us field.
        # Validate the entire record at its exact position below.
        require(not any(fault.search(line) for line in window
                        if not (depart and line.startswith(DEPART))), "Unexpected PCIe event")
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
                      or "13120000.pcie: task freezer " in line
                      or "shiba-wlan-dma " in line
                      or "shiba wlan: " in line or "preflight mask=" in line or "MSI preflight " in line))
        or "SHIBA_WDT_" in line or "shiba-cl0:" in line or "shiba-ram-pins:" in line]
    if ufs:
        check_ufs_setup(window, records)
    if core:
        # Any watchdog-core startup reloads precede the handoff to PID 1.
        while records and records[0].startswith("SHIBA_WDT_PING_WRITE "):
            require(PING.fullmatch(records.pop(0))[4] == "0", "Watchdog already owned")
    events = iter(records)

    def reload(active, line=None):
        ping = PING.fullmatch(next(events, "") if line is None else line)
        require(ping and ping[3] == "1" and int(ping[4]) == active, "Missing PID 1 reload")
        return int(ping[1])

    def expect(line):
        require(next(events, None) == line, "Missing or out-of-order suspend event")

    host = "shiba-wlan-host 13120000.pcie: "
    endpoint = r"shiba-wlan-dma 0000:01:00\.0: "
    pme_acks = 0
    departures, join_waits = [], []
    unix, tcp, thaws, spare_samples = [], [], [], []

    def local_workload(n):
        compare_unix(events, n, unix)
        if spare:
            compare_spare(events, n, spare_samples)

    def host_cycle(n):
        nonlocal pme_acks
        expect(host + "MSI receiver ready hwirq=471 target=60ffe000 domains=4 masked=1 mapped=0")
        expect(host + "BCM4398 online, PCI memory enabled, bus mastering disabled")
        if radio:
            for event in ("activation started", "starting firmware", "firmware country verified",
                          "activation complete"):
                expect("shiba wlan: " + event)
            if compare:
                local_workload(n)
                tcp.append(compare_tcp(events, n))
            if joined:
                join_waits.append(join_wait(next(events, ""), n))
            if station:
                expect(f"shiba-ram-init: station cycle={n} associated=1 echoes=8 disconnected=1 down=1")
            # Only the repeat driver can acknowledge a pending endpoint
            # wake after disconnect while the radio client still owns it.
            release = next(events, None)
            if repeat and release == f"shiba-wlan-pcie: station endpoint PME acknowledged cycle={n}":
                pme_acks += 1
                release = next(events, None)
            if depart:
                previous = departures[-1]["print_us"] if departures else 0
                departures.append(departure(release or "", n, previous, require_joined=joined))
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

    def check_usb(step):
        expect(f"shiba-ram-init: udc step={step} devices=1 bound={int(bool(usb_mode))} active=1")
        if usb_mode == "rndis":
            expect(f"shiba-ram-ssh: echo step={step} bytes=65536")

    def check_devices(step, h8):
        if pins:
            expect(f"shiba-ram-init: pins step={step} controllers=13 banks=56")
        if ufs:
            check_ufs_read(expect, step, h8, hibern8=hibern8, device_sleep=device_sleep)
        if usb_mode is not None:
            check_usb(usb_step(step, replug_step))

    def restart_cycle(cycle):
        if repeat:
            reload(True)
            require(core_sample(events)[2] >= 58, "Missing fresh watchdog before restart")
            if compare:
                expect(host + f"task freezer cycle={cycle-1} thawed host idle")
                thaw = re.fullmatch(rf"shiba-ram-init: compare thaw={cycle-1} elapsed_ms=([0-9]{{4}})",
                                    next(events, ""))
                require(thaw and 5700 <= int(thaw[1]) <= 8500, "Invalid task freezer duration")
                thaws.append(int(thaw[1]))
                check_devices(cycle - 1, 0)
            expect(f"shiba-ram-init: repeat cycle={cycle}")
        expect(host + "restart isolated bypass=4c1")
        expect(host + "restart level pmu=4c1")
        expect(host + "restart PMA wake requested")
        for index in (0, 1):
            expect(host + f"restart PMU sample={index} value=401")
        expect(host + "restart PLL before=3 open=3 selected=3 reset=3 calibrated=1")
        host_cycle(cycle)

    expect("shiba-ram-init: start")
    if core:
        last_check_ns = reload(False)
    check_devices(0, 0)
    if interleave:
        expect("shiba-ram-init: interleave")
        reload(True)
        require(core_sample(events)[2] >= 58, "Missing fresh watchdog before first station")
    if compare:
        local_workload(0)
    if wlan:
        host_cycle(1)
    elapsed, timers, drops = [], [], []
    stages = () if compare else ("freezer", "devices", "platform", "none", "none", "none")
    for step, mode in enumerate(stages, 1):
        expect(f"shiba-ram-init: step={step} test={mode}")
        if core:
            reload_ns = reload(True)
            if step == replug_step:
                # The interval before the first managed device suspend must
                # include the observed unplug and fit in one watchdog period.
                require(usb_extra["usb_replug_down_ms"] * 1_000_000 <= reload_ns - wait_ns < 60_000_000_000,
                        "Replug duration disagrees with watchdog timing")
            if usb_mode == "loopback":
                # PID 1 leaves 1.5 seconds for the host after each UDC
                # marker. Only the final transfer has no later CL0 timestamp.
                require(reload_ns - last_check_ns >= 1_500_000_000, "Short USB loopback window")
            samples = [core_sample(events)]
            require(samples[0][2] >= 58, "Watchdog was not refreshed")
        expect("PM: suspend entry (s2idle)")
        if ufs and step > 1:
            if wlan:
                expect(f"shiba-ram-wlan: prepare={step-1} off")
            check_ufs_suspend(expect, step - 1, hibern8=hibern8, device_sleep=device_sleep)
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
            check_ufs_resume(expect, step - 1, hibern8=hibern8, device_sleep=device_sleep)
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
            last_check_ns = samples[-1][0]
        check_devices(step, step - 1)
        if step + 1 == replug_step:
            wait_ns = check_replug(events, expect, reload, last_check_ns, usb_extra)
            check_usb(replug_step)
        # Interleaved profiles require a complete radio restart between timer wakes.
        if interleave and step in (4, 5):
            restart_cycle(step - 2)
    for cycle in range(4 if interleave else 2, cycles + 1):
        restart_cycle(cycle)
    if compare:
        local_workload(cycles + 1)
    if spare:
        require(all(spare_samples[-1][key] > spare_samples[0][key] for key in ("flush", "objects")),
                "No spare flush progress")
    expect("shiba-ram-init: result=pass")
    expect("reboot: Restarting system")
    require(next(events, None) is None, "Unexpected trailing event")
    watchdog = ({"stage_reloads": len(drops), "countdown_ticks": drops} if core else
                {"watchdog_feeds": len(feeds)})
    pm_cycles = 0 if compare else 5
    reads = 1 + len(stages) + len(thaws)
    if pins:
        watchdog.update(controllers=len(providers), banks=sum(map(len, providers.values())),
                        callback_pairs=0 if compare else 4 * len(providers))
    if ufs:
        watchdog.update(ufs_disks_ro=4, ufs_reads=reads, ufs_pm_cycles=pm_cycles)
    if hibern8:
        watchdog.update(hibern8_cycles=pm_cycles)
    if device_sleep:
        watchdog.update(device_sleep_cycles=pm_cycles, active_mode_reads=reads)
    if usb_mode is not None:
        transfers = reads + int(replug_step is not None)
        watchdog.update(usb_udc_checks=transfers, usb_pm_cycles=pm_cycles, usb_gadget_bound=int(bool(usb_mode)))
        watchdog.update(usb_extra)
        if replug_step == 2:
            watchdog.update(usb_tcpm_managed_pm_cycles=pm_cycles)
        if usb_mode == "rndis":
            watchdog.update(usb_ssh_host_keys=1, usb_ssh_echoes=transfers)
    if wlan:
        watchdog.update(wlan_host_cycles=cycles, wlan_pm_checks=pm_cycles)
    if attach or radio:
        watchdog.update(wlan_client_attaches=cycles, wlan_client_releases=cycles)
    if radio:
        watchdog.update(wlan_firmware_cycles=cycles, wlan_irq_cycles=cycles, wlan_dma_drains=cycles)
    if station:
        watchdog.update(wlan_associations=cycles, wlan_disconnects=cycles, wlan_udp_echoes=8 * cycles)
    if joined:
        watchdog.update(wlan_join_wait_ms=join_waits)
    if depart:
        watchdog.update(departures=departures,
                        departure_timeouts=sum(row["timeout_us"] > 0 for row in departures),
                        departure_firmware_events=sum(row["fw_us"] > 0 for row in departures),
                        departure_set_ssid_failures=sum(row["fw_us"] > 0 and row["event"] == 0
                                                        for row in departures))
    if repeat:
        watchdog.update(wlan_reloads=cycles if interleave else cycles - 1)
        if pme_acks:
            watchdog.update(wlan_pme_acks=pme_acks)
    if compare:
        watchdog.update(kernel_release=ram_release, task_freezer_ms=thaws,
                        unix_samples=unix, tcp_samples=tcp)
    if spare:
        watchdog.update(spare_samples=spare_samples)
    if resources:
        watchdog.update(wlan_dma_preflights=2, wlan_msi_preflights=2, wlan_resource_unbinds=2)
    return {**watchdog, "controls_ms": elapsed[:3],
            "timer_ms": timers, "round_trip_ms": elapsed[3:]}


def check_peer(result, peer):
    if "tcp_samples" in result:
        samples = result["tcp_samples"]
        require(len(samples) == 8, "Expected a RAM comparison capture")
    else:
        require(result.get("wlan_udp_echoes") == 64 and result.get("wlan_associations") == 8
                and result.get("wlan_disconnects") == 8, "Expected a repeated station capture")
        samples = []
    expected = ["Ready"]
    for row in samples:
        expected.append("TCP cycle={cycle} out_bytes={out_bytes} in_bytes={in_bytes}".format(**row))
    expected.append("Unique UDP requests 64")
    require(peer.splitlines() == expected, "AP and Pixel traffic records differ")


def check_ap(log):
    """Check a snapshot of the isolated hostapd log taken before AP teardown."""
    interface = station = None
    pairs = 0
    for line in log.splitlines():
        if not any(tag in line for tag in ("AP-STA-CONNECTED", "AP-STA-DISCONNECTED",
                                           "AP-ENABLED", "AP-DISABLED", "CTRL-EVENT-TERMINATING")):
            continue
        fields = line.split()
        require(len(fields) >= 2 and fields[0].endswith(":"), "Malformed AP event")
        dev, event = fields[:2]
        if event == "AP-ENABLED":
            require(interface is None and len(fields) == 2, "Unexpected AP restart")
            interface = dev
            continue
        # Stopping hostapd can report a departure for a still-authorized station.
        require(event in ("AP-STA-CONNECTED", "AP-STA-DISCONNECTED"),
                "Expected a snapshot before access point shutdown")
        require(dev == interface and len(fields) == 3 and
                re.fullmatch(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", fields[2]),
                "Unexpected station event")
        if event == "AP-STA-CONNECTED":
            require(station is None, "Overlapping AP associations")
            station = fields[2]
        else:
            require(station == fields[2], "Unmatched AP departure")
            station = None
            pairs += 1
    require(pairs == 8 and station is None, "Expected eight complete AP associations")


if __name__ == "__main__":
    parser = capture_parser(__doc__)
    parser.add_argument("--peer", type=Path, help="Check the echo service output for profiles 13–18")
    parser.add_argument("--ap-log", type=Path, help="Check eight joins and departures before AP shutdown")
    usb = parser.add_mutually_exclusive_group()
    usb.add_argument("--loopback", type=Path, help="Required host loopback record for profile 37 only")
    usb.add_argument("--rndis", type=Path, help="Required host SSH echo record for profiles 38–42")
    args = parser.parse_args()
    if args.ap_log and not args.peer:
        parser.error("--ap-log requires --peer")
    result = report(args.capture.read_bytes(), args.installed_release)
    if result.get("usb_gadget_bound"):
        mode = "rndis" if "usb_ssh_echoes" in result else "loopback"
        host = args.rndis if mode == "rndis" else args.loopback
        if not host:
            parser.error(f"this USB profile requires --{mode}")
        transfers = result["usb_udc_checks"]
        expected = [f"step={step} bytes=65536\n".encode() for step in range(transfers)]
        if "usb_replug_down_ms" in result:
            expected.insert(2 if "usb_tcpm_managed_pm_cycles" in result else 7, b"detached=1\n")
        if host.read_bytes() != b"".join(expected):
            parser.error(f"missing or out-of-order USB {mode} host evidence")
        result.update({f"usb_{mode}_transfers": transfers, f"usb_{mode}_bytes": transfers * 65536})
    elif args.loopback or args.rndis:
        parser.error("host USB records require profiles 37–42")
    if args.peer:
        check_peer(result, args.peer.read_text())
    if args.ap_log:
        check_ap(args.ap_log.read_text(errors="replace"))
    print(json.dumps(result))
