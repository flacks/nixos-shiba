#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Verify a handheld UFS freezer trial. Never print private UART lines."""

import argparse
import json
from pathlib import Path
import re
import runpy

HERE = Path(__file__).resolve().parent
WDT = runpy.run_path(str(HERE.parent / "tools/shiba_watchdog_trace.py"))
PREFIX = re.compile("^" + WDT["PRINTK_PREFIX"])
CMD = "Kernel command line: "
FLAG = "shiba.phosh_freezer=1"
SCSI_FLAG = "shiba.phosh_scsi=1"
PREPARE_FLAG = "shiba.phosh_prepare=1"
DEVPM_FLAG = "shiba.phosh_devpm=1"
LATE_FLAG = "shiba.phosh_late=1"
NOIRQ_FLAG = "shiba.phosh_noirq=1"
CALLBACKS_FLAG = "shiba.phosh_callbacks=1"
TIMER_FLAG = "shiba.phosh_irq_timer=1"
IDLE_FLAG = "shiba.phosh_idle_loop=1"
POWER_FLAG = "shiba.phosh_power_wake=1"
CYCLES_FLAG = "shiba.phosh_idle_cycles=1"
THAW_FLAG = "shiba.phosh_thaw_pcie=1"
WIFI_FLAG = "shiba.phosh_thaw_wifi=1"
RESUME_FLAG = "shiba.phosh_wifi_resume=1"
WIFI_CYCLES_FLAG = "shiba.phosh_wifi_cycles=1"
ENDURANCE_FLAG = "shiba.phosh_wifi_endurance=1"
UNPLUGGED_FLAG = "shiba.phosh_wifi_unplugged=1"
POWER_RECORD = re.compile(r"PM: shiba-dpm: power_irq=([1-9][0-9]{0,9}) entered=1 fallback=([01]) "
                          r"returned_us=([1-9][0-9]{5,7}) masked=([1-9][0-9]{0,4})")
METER_RECORD = re.compile(r"shiba-meter: phase=(before|resume|tail) "
                          r"current_ua=(?P<current_ua>0|-?[1-9][0-9]{0,7}) "
                          r"avg_ua=(?P<avg_ua>0|-?[1-9][0-9]{0,7}) "
                          r"voltage_uv=(?P<voltage_uv>[1-9][0-9]{6}) "
                          r"elapsed_us=(?P<elapsed_us>[1-9][0-9]{0,5})")
IDLE_RECORD = re.compile(r"PM: shiba-dpm: idle_ms=200 fired_us=([1-9][0-9]{5}) "
                         r"returned_us=([1-9][0-9]{5}) entered=1 fallback=0 masked=([1-9][0-9]{0,4})")
TIMER_RECORD = re.compile(r"PM: shiba-dpm: timer_ms=200 fired_us=([1-9][0-9]{5}) "
                          r"completed_us=([1-9][0-9]{5}) still_masked=([1-9][0-9]{0,4})")
NOIRQ_RECORD = re.compile(r"PM: shiba-dpm: noirq=([1-9][0-9]{0,4}) restored=([1-9][0-9]{0,4}) "
                          r"suspend_noirq=([0-9]) resume_noirq=([0-9])")
CALLBACKS_RECORD = "PM: shiba-callbacks: pmu=1/1 i2c=1/1 usi=2 buses=4/4"
USI_RECORDS = [f"exynos-usi {addr}.usi: adapter-only USI CON=00000000 OPTION=00000001 preserved"
               for addr in ("10cb00c0", "111d00c0")]
IRQ_RECORD = re.compile(r"PM: shiba-dpm: irqs=([1-9][0-9]{0,4}) masked=([1-9][0-9]{0,4}) "
                        r"unmasked=([1-9][0-9]{0,4})")
DIRECT_RECORD = re.compile(r"PM: shiba-dpm: direct_restored=(0|[1-9][0-9]{0,4}) sync_preserved=(0|[1-9][0-9]{0,4})")
LATE_FIELDS = ("late", "early", "late_calls", "early_calls", "pinctrl")
LATE_RECORD = re.compile("PM: shiba-dpm:" + "".join(f" {name}=([1-9][0-9]{{0,4}})" for name in LATE_FIELDS))
DPM_FIELDS = ("prepared", "completed", "prepare_calls", "complete_calls")
DPM_RECORD = re.compile("PM: shiba-dpm:" + "".join(f" {name}=([1-9][0-9]{{0,4}})" for name in DPM_FIELDS))
DEVPM_FIELDS = ("suspended", "resumed", "suspend_calls", "resume_calls", "direct", "syscore")
DEVPM_RECORD = re.compile("PM: shiba-dpm:" + "".join(
    f" {name}=(0|[1-9][0-9]{{0,4}})" for name in DEVPM_FIELDS))
SCSI_RECORD = "shiba-ufs: scsi bus suspended=7 resumed=7 disks=4 unbound=2 host=1"
KERNEL = "Linux version 7.3.11-shiba-mobile-root1"
DRIVER = "shiba-wlan-host 13120000.pcie: "
HOST = DRIVER + "phosh freezer "
CYCLE = DRIVER + "phosh idle cycle="
PCIE = re.compile(r"phosh PCIe|MSI receiver|BCM4398 online|phosh Wi-Fi|shiba wlan:|"
                  r"\.pcie: (?:radio |restart )|station endpoint PME", re.I)
PCIE_SEQUENCE = [DRIVER + event for event in (
    "phosh PCIe start after thaw",
    "MSI receiver ready hwirq=471 target=60ffe000 domains=4 masked=1 mapped=0",
    "BCM4398 online, PCI memory enabled, bus mastering disabled",
    "MSI receiver stopped hwirq=471 mapped=0 restored=1",
    "phosh PCIe stopped after thaw",
)]
# Normal DHD probes synchronously inside activation. PCI removal drains
# the client during stop, without the RAM-only "radio released" message.
ACTIVATION = [
    "shiba wlan: activation started",
    "shiba wlan: starting firmware",
    "shiba wlan: firmware country verified",
    "shiba wlan: activation complete",
]
WIFI_SEQUENCE = (PCIE_SEQUENCE[:3] + ACTIVATION[:1] + [DRIVER + "phosh Wi-Fi client accepted after thaw"]
                 + ACTIVATION[1:] + PCIE_SEQUENCE[3:])
RESTART = [DRIVER + event for event in (
    "phosh Wi-Fi restart after thaw",
    "restart isolated bypass=4c1",
    "restart level pmu=4c1",
    "restart PMA wake requested",
    "restart PMU sample=0 value=401",
    "restart PMU sample=1 value=401",
    "restart PLL before=3 open=3 selected=3 reset=3 calibrated=1",
)]
U32 = r"(0|[1-9][0-9]{0,9})"
TICK_RECORD = re.compile(r"PM: shiba-dpm: tickless=([01]) arch_timer_irqs=" + ",".join([U32] * 9))
DOMAIN_RECORD = re.compile(r"PM: shiba-dpm: domains=" + ",".join([r"([0-9a-f]{2})"] * 5))
# IQ30 milliwatts per count in the kernel record order, one meter per boot.
RAIL_SCALES = {
    "gpu": dict(g3d=14749200, g3d_l2=7374600, aoc=7374600),  # S2MPG15 BUCK2S, 8S, 9S
    "main": dict(mif=7374600, cpucl0=14749200, vdd_int=22123801, cpucl0_m=7374600),  # S2MPG14 BUCK1M, 4M, 5M, 9M
}
RAIL_RECORDS = {
    source: re.compile(f"PM: shiba-dpm: {source}_meter=" + r"([1-9][0-9]{7}),([1-9][0-9]{3})," +
                       ",".join([r"(0|[1-9][0-9]{0,12})"] * len(scales)))
    for source, scales in RAIL_SCALES.items()
}
PKTID = re.compile(rf"shiba wlan: pktid map=(ctrl|rx|tx) posted={U32} returned={U32} reclaimed={U32} errors=0")
BATCH = re.compile(rf"shiba wlan: rx batch mapped={U32} empty={U32} tail={U32}")
DRAIN = re.compile(rf"shiba wlan: packet drain refs=1 packets=(0|-?[1-9][0-9]{{0,9}}) pool={U32} pending=0 "
                   r"maps=([1-9][0-9]{0,18}) unmaps=([1-9][0-9]{0,18}) tx_bytes=0 bidir_bytes=0 errors=0")
PING = "SHIBA_WDT_PING_WRITE"
SAMPLE = "SHIBA_WDT_SAMPLE"
HANDOFF = "watchdog: watchdog0: watchdog did not stop!"
FAILURE = re.compile(
    r"Kernel panic|Internal error:|WARNING: CPU:|\bOops:|\bBUG[ :]|Call trace:|"
    r"I/O error|EXT4-fs (?:error|warning)|(?:ufs|scsi).*(?:timed out|failed|error:)|"
    r"watchdog.*(?:expired|did not stop)|PM: suspend (?:entry|exit)|"
    r"task freezer cycle=|"
    r"Resources present before probing|"
    r"\bdhd(?:\b|_).*(?:activation|firmware|radio)|"
    r"\b(?:pinned|quarantine(?:d)?)\b|"
    r"\b(?:dhd|wlan|wi-?fi|pcie?|station|DMA|MSI)\b.*\b(?:warn(?:ing)?|timeout|error|failed|failure)\b|"
    r"\bwarn(?:ing)?\b.*\b(?:dhd|wlan|wi-?fi|pcie?|station|DMA|MSI)\b|"
    r"(?:link transition|link cleanup|PCI (?:host )?cleanup|channel 1 shutdown) failed", re.I)
FREEZER = re.compile(r"phosh freezer |phosh idle cycle|shiba-ufs: |shiba-dpm:|shiba-cl0:|shiba-callbacks:|shiba-meter:|"
                     r"Freezing (?:user space|remaining freezable)|"
                     r"OOM killer (?:disabled|enabled)|Restarting (?:tasks:|kernel threads)")
FAULT = re.compile(r"\b(?:warn(?:ing)?|error|failed|failure|timeout|timed out|aborted)\b|"
                   r"reboot:|watchdog.*(?:stop|expire)", re.I)


class Rejected(ValueError):
    """Only fixed diagnostics are safe to display."""


def require(condition, reason):
    if not condition:
        raise Rejected(reason)


def boot(raw, *, scsi=False, prepare=False, devpm=False, late=False, noirq=False, callbacks=False, irq_timer=False,
         idle_loop=False, power_wake=False, power_timeout=False, idle_cycles=False, thaw_pcie=False,
         thaw_wifi=False, wifi_resume=False, wifi_cycles=False, wifi_callbacks=False,
         wifi_endurance=False, wifi_unplugged=False, tickless=None):
    # Adjacent installed boots can have the exact same uname. The kernel may
    # wrap its command line over multiple printk records, each with CMD.
    lines = [PREFIX.sub("", line.removesuffix("\r")) for line in
             raw.decode(errors="replace").split("\n")[:-1]]
    flags = [(i, word) for i, line in enumerate(lines) if line.startswith(CMD)
             for word in line[len(CMD):].split() if word.partition("=")[0] == "shiba.phosh_freezer"]
    require(len(flags) == 1 and flags[0][1] == FLAG, "Missing or ambiguous freezer boot option")
    index = flags[0][0]
    banners = [i for i, line in enumerate(lines) if line.startswith("Linux version ")]
    start = max((i for i in banners if i < index), default=-1)
    end = next((i for i in banners if i > index), len(lines))
    require(start >= 0 and (lines[start] + " ").startswith(KERNEL + " "), "Wrong kernel release")
    require(not start or lines[start - 1] != lines[start], "Duplicate kernel banner")
    commands = [line for line in lines[start:end] if line.startswith(CMD)]
    require(all(line.endswith(" \\") for line in commands[:-1]) and not commands[-1].endswith(" \\"),
            "Incomplete or repeated kernel command line")
    require(sum((power_wake, power_timeout, idle_cycles, thaw_pcie, thaw_wifi,
                 wifi_resume, wifi_cycles, wifi_callbacks)) <= 1, "Ambiguous Power outcome")
    wifi_cycles = wifi_cycles or wifi_callbacks
    wifi_resume = wifi_resume or wifi_cycles
    thaw_pcie = thaw_pcie or thaw_wifi
    idle_cycles = idle_cycles or thaw_pcie or wifi_resume
    power = power_wake or power_timeout or idle_cycles
    idle_loop = idle_loop or power
    irq_timer = irq_timer or idle_loop
    require(not callbacks or (not power and irq_timer == idle_loop),
            "Expected immediate resume or both timer controls with noirq callbacks")
    noirq = noirq or callbacks or irq_timer
    late = late or noirq
    devpm = devpm or late
    words = [word for line in commands for word in line[len(CMD):].split()]
    for flag, required in ((SCSI_FLAG, scsi or prepare or devpm), (PREPARE_FLAG, prepare or devpm),
                           (DEVPM_FLAG, devpm), ("pm_async=off", devpm), (LATE_FLAG, late),
                           (NOIRQ_FLAG, noirq), (CALLBACKS_FLAG, callbacks or wifi_callbacks),
                           (TIMER_FLAG, irq_timer), (IDLE_FLAG, idle_loop),
                           (POWER_FLAG, power), (CYCLES_FLAG, idle_cycles), (THAW_FLAG, thaw_pcie),
                           (WIFI_FLAG, thaw_wifi), (RESUME_FLAG, wifi_resume), (WIFI_CYCLES_FLAG, wifi_cycles),
                           (ENDURANCE_FLAG, wifi_endurance), (UNPLUGGED_FLAG, wifi_unplugged)):
        # Reject mixed spellings just as the live runner does for pm_async.
        key = flag.partition("=")[0]
        names = (key, "pm-async") if key == "pm_async" else (key,)
        options = [word for word in words if word.partition("=")[0] in names]
        require(options == ([flag] if required else []), "Wrong or ambiguous trial boot option")
    if tickless is not None:
        end_args = words.index("--") if "--" in words else len(words)
        nohz = [(i, word) for i, word in enumerate(words) if word.lstrip('"').partition("=")[0] == "nohz"]
        require(len(nohz) == 1 and nohz[0][0] < end_args and
                nohz[0][1] == ("nohz=on" if tickless else "nohz=off"), "Missing or ambiguous nohz mode")
    if wifi_endurance or wifi_unplugged:
        # The bootloader can append a smaller request. Inspect the
        # allocation for this boot, independently of command line order.
        buffers = [line for line in lines[start:end] if "printk: log buffer data + meta data:" in line]
        require(len(buffers) == 1 and re.fullmatch(
            r"printk: log buffer data \+ meta data: 4194304 \+ [0-9]+ = [0-9]+ bytes", buffers[0]),
            "Expected extended kernel log buffer")
    require(not any("SHIBA_WDT_" in line for line in lines[start:index]),
            "Watchdog event before kernel command line")
    return lines[start:end], index - start


def watchdog_records(lines):
    events = [(i, *WDT["record"](line)) for i, line in enumerate(lines) if "SHIBA_WDT_" in line]
    require(all(tag in (PING, SAMPLE) for _, tag, _ in events), "Watchdog clock unavailable")
    require(all(a[2]["boottime_ns"] < b[2]["boottime_ns"] for a, b in zip(events, events[1:])),
            "Repeated or out-of-order watchdog records")
    return events


def check_reload(ping):
    require(ping and ping["pid"] == ping["active"] == 1 and ping["reload"] == 65455 and
            ping["timeout"] == 60 and ping["max_hw_ms"] == 60000 and ping["min_hw_ms"] == 0,
            "Missing active 60-second PID 1 reload")


def check_sample(sample, minimum):
    require(sample["pid"] and sample["valid"] and sample["frequency"] == 24576000 and
            sample["control"] == 0x0001af39 and 0 < sample["count"] <= 65455 and
            minimum <= sample["timeleft"] == sample["count"] * 176 * 128 // 24576000,
            "Watchdog sample invalid or too low")


def watchdog(lines, events, begin, thaw, cl0, *, power_waits_us=0, freezer_ms=0, meter=None, pre_thaw=None):
    before = [e for e in events if e[0] < begin]
    # PID 1 may already have reloaded by the time the runner takes its
    # first sample. Only the long trial has an independent frozen endpoint.
    boundary = pre_thaw[0] if pre_thaw else thaw
    after = [e for e in events if e[0] > boundary]
    # The stage 1 feeder closes a nowayout watchdog. Require a matching
    # active reload at close and the subsequent PID 1 takeover before testing.
    handoff = [i for i, line in enumerate(lines[:begin]) if line == HANDOFF]
    if handoff:
        require(len(handoff) == 1, "Unexpected watchdog close")
        pings = [(i, p) for i, tag, p in before if tag == PING]
        prior = [p for i, p in pings if i < handoff[0]]
        following = [p for i, p in pings if i > handoff[0]]
        require(prior and len(following) >= 2, "Incomplete watchdog handoff")
        a, b, c = prior[-1], following[0], following[1]
        require(a["pid"] == b["pid"] > 1 and c["pid"] == 1 and
                a["sequence"] + 2 == b["sequence"] + 1 == c["sequence"] and
                all(p["active"] == 1 and p["timeout"] == 60 and p["reload"] == 65455
                    for p in (a, b, c)) and c["boottime_ns"] - a["boottime_ns"] < 60_000_000_000,
                "Unverified watchdog handoff")
    during = [e for e in events if begin < e[0] < boundary]
    early = bool(pre_thaw and after and after[0][1] == PING)
    if early:
        require("Restarting tasks: Starting" in lines[boundary + 1:after[0][0]],
                "PID 1 reloaded before task restart")
    post_index = int(early)
    require(len(during) == len(cl0) and before and len(after) > post_index and
            before[-1][1] == after[post_index][1] == SAMPLE and after[post_index][0] > thaw,
            "Missing or interrupted watchdog measurements")
    # systemd pings independently. Accept earlier timeleft polling and later
    # observations, but only use the closest samples bracketing the freezer.
    first = next((p for _, tag, p in reversed(before) if tag == PING), None)
    last = next((p for _, tag, p in after if tag == PING), None)
    check_reload(first)
    check_reload(last)
    require(0 < first["sequence"] == last["sequence"] - 1, "Nonconsecutive watchdog reloads")
    # A complete recording may also include PID 1 moving to the exitrd
    # and rebooting. Each such close must immediately feed the watchdog.
    for i in range(begin, len(lines)):
        if lines[i] != HANDOFF:
            continue
        following = next((p for j, tag, p in after if j == i + 1 and tag == PING), None)
        require(following and following["pid"] == following["active"] == 1 and
                following["boottime_ns"] > last["boottime_ns"] and
                following["timeout"] == 60 and following["reload"] == 65455 and
                any(s.startswith("systemd-shutdown[1]: ") for s in lines[thaw:i+3]) and
                "reboot: Restarting system" in lines[i + 2:], "Unexpected watchdog close")
    pre, post = before[-1][2], after[post_index][2]
    # Each CL0 callback logs its hardware snapshot before reporting seconds.
    # No other reads or reloads may appear while tasks are frozen.
    for (i, tag, sample), (mark, seconds) in zip(during, cl0):
        require(tag == SAMPLE and i + 1 == mark and sample["timeleft"] == seconds,
                "Mismatched CL0 callback and watchdog sample")
    check_sample(pre, 52)
    check_sample(post, 31)
    if pre_thaw:
        require(len({p["pid"] for _, _, p in during}) == 1, "CL0 owner changed while frozen")
        for (_, _, sample), minimum in zip(during, (56, 34, 31), strict=True):
            check_sample(sample, minimum)
        endpoint = during[-1][2]
        low, high = 21, 26
    else:
        for _, _, sample in during:
            check_sample(sample, 45)
        endpoint = post
        low, high = 6, 15
    delta = endpoint["boottime_ns"] - pre["boottime_ns"]
    require(low * 10**9 <= delta < high * 10**9 and
            last["boottime_ns"] - first["boottime_ns"] < 60_000_000_000,
            "Invalid watchdog interval")
    if power_waits_us:
        suspend, resume = (sample for _, _, sample in during[:2])
        require(pre["timeleft"] >= 57 and suspend["timeleft"] >= 56,
                "Insufficient watchdog time before the Power wait")
        if meter:
            # The gauge shares the Type-C bus. All three reads happen
            # outside CL0 suspend, with a shorter UFS check after resume.
            tail_us = 3000000 + meter["resume"]["elapsed_us"] + meter["tail"]["elapsed_us"]
            require(endpoint["boottime_ns"] - resume["boottime_ns"] >= tail_us * 1000,
                    "Missing post-resume observation interval")
            observation_us = tail_us + meter["before"]["elapsed_us"]
        else:
            observation_us = 6000000
        require(resume["boottime_ns"] - suspend["boottime_ns"] >= power_waits_us * 1000 and
                delta >= freezer_ms * 1_000_000 + (observation_us + power_waits_us) * 1000,
                "Watchdog interval shorter than the Power test")
    for reading in [p for _, _, p in during] + [post]:
        # Preserve the continuous countdown up to the last frozen read.
        # If a ping won the thaw race, check the next sample against it.
        reset = early and reading is post
        elapsed = reading["boottime_ns"] - (last if reset else pre)["boottime_ns"]
        base = last["reload"] if reset else pre["count"]
        expected = elapsed * 24576000 / (176 * 128 * 1_000_000_000)
        require(abs(base - reading["count"] - expected) <= 3,
                "Watchdog did not count down continuously")
    result = dict(watchdog_before_s=pre["timeleft"], watchdog_after_s=post["timeleft"],
                  watchdog_sample_ms=delta // 1_000_000, pid1_reload_after_thaw=True)
    if pre_thaw:
        result.update(cl0_pre_thaw_s=endpoint["timeleft"], pid1_reload_before_post=early)
    return result


def report(raw, *, scsi=False, prepare=False, devpm=False, late=False, noirq=False, callbacks=False,
           callbacks_idle=False, irq_timer=False, idle_loop=False, power_wake=False, power_timeout=False,
           idle_cycles=False, thaw_pcie=False,
           thaw_wifi=False, wifi_resume=False, wifi_resume_power=False, wifi_cycles=False, wifi_cycles_power=False,
           wifi_callbacks=False, wifi_callbacks_power=False, wifi_callbacks_unplugged=False,
           wifi_callbacks_unplugged_power=False, wifi_meter=False, wifi_meter_long=False,
           wifi_tickless=False, wifi_periodic=False, wifi_domains=False, wifi_gpu_meter=False,
           wifi_main_meter=False, wifi_endurance=False, wifi_unplugged=False, standby=None):
    # Each Power-first trial uses the same boot flags as its timer-only
    # counterpart. Select the expected wakes independently of the capture.
    require(sum((wifi_resume, wifi_resume_power, wifi_cycles, wifi_cycles_power,
                 wifi_callbacks, wifi_callbacks_power, wifi_callbacks_unplugged, wifi_callbacks_unplugged_power,
                 wifi_meter, wifi_meter_long, wifi_tickless, wifi_periodic, wifi_domains, wifi_gpu_meter,
                 wifi_main_meter, wifi_endurance, wifi_unplugged)) <= 1,
            "Ambiguous Wi-Fi resume outcome")
    first_power = wifi_resume_power or wifi_cycles_power or wifi_callbacks_power or wifi_callbacks_unplugged_power
    rail_meter = "gpu" if wifi_gpu_meter else "main" if wifi_main_meter else None
    wifi_domains = wifi_domains or rail_meter is not None
    wifi_tickless = wifi_tickless or wifi_domains
    tickless = wifi_tickless if wifi_tickless or wifi_periodic else None
    wifi_meter_long = wifi_meter_long or tickless is not None
    wifi_meter = wifi_meter or wifi_meter_long
    wifi_callbacks_unplugged = wifi_callbacks_unplugged or wifi_callbacks_unplugged_power or wifi_meter
    wifi_callbacks = wifi_callbacks or wifi_callbacks_power or wifi_callbacks_unplugged
    wifi_resume = wifi_resume or wifi_resume_power
    wifi_cycles = wifi_cycles or wifi_cycles_power or wifi_endurance or wifi_unplugged
    wifi_unplugged = wifi_unplugged or wifi_callbacks_unplugged
    wakes = 30 if wifi_endurance else 3
    require(not (wifi_endurance or wifi_unplugged) or standby is not None, "Missing standby report")
    if standby is not None:
        require((wifi_cycles or wifi_callbacks) and isinstance(standby, dict) and standby.get("power") is first_power and
                standby.get("unplugged", False) is wifi_unplugged and
                all(standby.get(key) is True for key in ("active", "associated", "ipv4")) and
                isinstance(standby.get("cycles"), list) and len(standby["cycles"]) == wakes,
                "Expected matching standby report")
    # The wired idle trial combines two existing boot options.
    callbacks = callbacks or callbacks_idle
    idle_loop = idle_loop or callbacks_idle
    lines, cmd = boot(raw, scsi=scsi, prepare=prepare, devpm=devpm, late=late,
                      noirq=noirq, callbacks=callbacks, irq_timer=irq_timer, idle_loop=idle_loop,
                      power_wake=power_wake, power_timeout=power_timeout,
                      idle_cycles=idle_cycles, thaw_pcie=thaw_pcie, thaw_wifi=thaw_wifi,
                      wifi_resume=wifi_resume, wifi_cycles=wifi_cycles, wifi_callbacks=wifi_callbacks,
                      wifi_endurance=wifi_endurance, wifi_unplugged=wifi_unplugged, tickless=tickless)
    callbacks = callbacks or wifi_callbacks
    wifi_cycles = wifi_cycles or wifi_callbacks
    wifi_resume = wifi_resume or wifi_cycles
    thaw_pcie = thaw_pcie or thaw_wifi
    idle_cycles = idle_cycles or thaw_pcie or wifi_resume
    power = power_wake or power_timeout or idle_cycles
    idle_loop = idle_loop or power
    irq_timer = irq_timer or idle_loop
    noirq = noirq or callbacks or irq_timer
    late = late or noirq
    devpm = devpm or late
    prepare = prepare or devpm
    scsi = scsi or prepare
    require(not any(FAILURE.search(line) for line in lines if line != HANDOFF),
            "Unexpected kernel or radio event")
    pcie = [(i, line) for i, line in enumerate(lines) if PCIE.search(line)]
    if not wifi_resume:
        sequence = WIFI_SEQUENCE if thaw_wifi else PCIE_SEQUENCE
        require([line for _, line in pcie] == (sequence if thaw_pcie else []),
                "Unexpected PCIe or Wi-Fi event or incomplete cold start and stop")
    records = [(i, line) for i, line in enumerate(lines) if FREEZER.search(line)]
    expected = 15 + scsi + prepare + 3 * devpm + 2 * late + 2 * noirq + callbacks + irq_timer + idle_loop + power
    count = wakes if idle_cycles else 1
    width = (expected + idle_cycles + 3 * wifi_meter + wifi_meter_long + (tickless is not None) +
             wifi_domains + (rail_meter is not None))
    require(len(records) == count * width and records[0][0] > cmd, "Missing or repeated freezer records")
    # Each USI parent reports the same registers at probe and resume_noirq.
    # Probe order can vary. Only the callback profiles can repeat those reports.
    usi = [(i, line) for i, line in enumerate(lines) if "adapter-only USI" in line]
    if callbacks:
        require(len(usi) == (count + 1) * len(USI_RECORDS) and
                sorted(line for i, line in usi if cmd < i < records[0][0]) == USI_RECORDS,
                "Missing or unexpected USI probe or resume report")
    else:
        require(all(i < records[0][0] for i, _ in usi), "Unexpected USI resume")
    watchdogs = watchdog_records(lines)
    cycles = []
    pre_thaws = []
    for index in range(count):
        start = index * width
        group = records[start:start + width]
        if idle_cycles:
            pos, marker = group.pop(0)
            require(marker == f"{CYCLE}{index + 1} begin" and pos + 1 == group[0][0],
                    "Missing, out-of-order or detached idle cycle marker")
            # With a restart per wake, check_wifi_resume verifies the
            # fresh reload and its ordering for each radio lifetime.
            if index and not wifi_cycles:
                check_thaw(lines, watchdogs, records[start - 1][0], pos)
        timer_cycle = idle_cycles and (index > 0 or not first_power)
        result, pre_thaw = cycle_report(lines, group, watchdogs, scsi=scsi, prepare=prepare, devpm=devpm,
                                       late=late, noirq=noirq, callbacks=callbacks, irq_timer=irq_timer,
                                       idle_loop=idle_loop, power=power, power_timeout=power_timeout or timer_cycle,
                                       meter=wifi_meter, meter_long=wifi_meter_long, tickless=tickless,
                                       domains=wifi_domains, rail_meter=rail_meter)
        if pre_thaw:
            pre_thaws.append(pre_thaw)
        if not idle_cycles:
            return result
        if cycles:
            previous = cycles[-1]
            require(previous["dpm_power_irq"] == result["dpm_power_irq"], "Power IRQ changed between cycles")
            # The runner performs direct reads and a durable write between
            # freezes. All four counters are cumulative for this UFS host.
            old, new = previous["ufs_totals"], result["ufs_totals"]
            require(new["scsi"] > old["scsi"] and all(new[k] >= old[k] for k in old),
                    "Missing storage activity or regressing UFS totals between cycles")
        cycles.append(dict(cycle=index + 1, **result))
    result = dict(cycles=cycles)
    unplugged = [(i, line) for i, line in enumerate(lines) if "shiba-unplugged:" in line]
    if wifi_unplugged:
        # UART leaves with the adapter. Match the entire kernel ring to
        # the initial radio lifetime and each individual freeze window.
        attached = lines.index(ACTIVATION[-1]) if ACTIVATION[-1] in lines else -1
        detach = [i for i, line in enumerate(lines) if "fixed-sink TCPM registered after detach" in line]
        require(len(detach) == 1 and cmd < attached < detach[0] < records[0][0] and
                not any(line == "shiba wlan: radio released" for line in lines[:detach[0]]),
                "Missing initial connected radio or unexpected USB handoff")
        expected = ["shiba-unplugged: " + event for event in (
            "dwc3 retained resume=0", "tcpm idle hold=1", "tcpm idle hold=0", "dwc3 retained resume=1")]
        require(len(unplugged) == count * len(expected), "Missing or extra USB retention event")
        for i in range(0, len(records), width):
            begin, end = records[i][0], records[i + width - 1][0]
            events = [(j, s) for j, s in unplugged if begin < j < end]
            require([s for _, s in events] == expected,
                    "USB or TCPM did not remain idle across the freeze")
            if wifi_callbacks:
                # The noirq resume runs while the TCPM alert IRQ is held.
                hold, release = events[1][0], events[2][0]
                require(all(line in lines[hold + 1:release] for line in USI_RECORDS),
                        "USI resume outside the TCPM hold")
                if wifi_meter:
                    before, resume, _ = [j for j, s in records[i:i + width] if s.startswith("shiba-meter:")]
                    require(before < hold and release < resume, "Meter access inside the TCPM hold")
        result["unplugged"] = True
    else:
        require(not unplugged, "Unexpected detached USB controller test")
    if thaw_pcie:
        # Cover the entire PCIe operation, but require PID 1 to have
        # already fed the watchdog after cycle three before training.
        check_thaw(lines, watchdogs, records[-1][0], pcie[0][0], end=pcie[-1][0])
        result["thaw_pcie"] = dict(cold_starts=1, stops=1, msi_hwirq=471,
                                   msi_restored=True, bus_master=thaw_wifi)
    if thaw_wifi:
        result["thaw_wifi"] = dict(activations=1, client_accepted=True, firmware_started=True,
                                   country_verified=True)
    if wifi_resume:
        # The original trial keeps the radio off across all three wakes.
        span = width if wifi_cycles else len(records)
        freezes = [(records[i][0], records[i + span - 1][0]) for i in range(0, len(records), span)]
        result["wifi_resume"] = check_wifi_resume(lines, pcie, watchdogs, cmd, freezes, standby, pre_thaws)
    return result


def check_packet_drain(events):
    # Match the awake runner's accounting rules without fixing traffic volumes.
    def pktid(index, name):
        match = PKTID.fullmatch(events[index])
        require(match and match[1] == name, "Missing or out-of-order packet ID report")
        posted, returned, reclaimed = map(int, match.groups()[1:])
        require(posted == returned + reclaimed < 2**32 and (posted or name == "tx"),
                "Unbalanced packet IDs")
        return posted, returned

    pktid(0, "ctrl")
    posted, returned = pktid(2, "rx")
    pktid(3, "tx")
    batch = BATCH.fullmatch(events[1])
    require(batch, "Missing RX batch cleanup")
    mapped, empty, tail = map(int, batch.groups())
    used = mapped - empty - tail
    # A failed two-buffer aggregate may return one RX ID during rollback.
    rollback = posted - used
    require(0 < mapped < 2**32 and used >= 0 and (not tail or used) and
            0 <= rollback <= min(returned, empty // 2 + tail // 2), "Invalid RX batch rollback")
    drain = DRAIN.fullmatch(events[4])
    require(drain, "Missing or incomplete packet drain")
    packets, pool, maps, unmaps = map(int, drain.groups())
    require(-2**31 <= packets < 2**31 and pool < 2**32 and maps == unmaps < 2**63,
            "Invalid packet accounting or unbalanced DMA mappings")
    return maps


def radio_lifetime(events, number):
    start = PCIE_SEQUENCE[1:3] + ACTIVATION
    stop = ["shiba wlan: radio released", PCIE_SEQUENCE[3],
            DRIVER + f"radio cycle={number} irq=1 drained=1 restored=1"]
    require(events[:len(start)] == start and events[-len(stop):] == stop, "Incomplete radio lifetime")
    reports = events[len(start):-len(stop)]
    ack = f"shiba-wlan-pcie: station endpoint PME acknowledged cycle={number}"
    acknowledged = reports[-1:] == [ack]
    require(len(reports) == 5 + acknowledged, "Unexpected packet drain or PME reports")
    return check_packet_drain(reports[:5]), acknowledged


def check_wifi_resume(lines, pcie, watchdogs, cmd, freezes, standby, pre_thaws):
    # Require exactly one complete radio lifetime in each gap. Count
    # every PCIe record so events inside a freeze cannot be ignored.
    starts = [cmd] + [thaw for _, thaw in freezes]
    ends = [begin for begin, _ in freezes] + [len(lines)]
    seen = acks = 0
    maps = []
    for number, (left, right) in enumerate(zip(starts, ends), 1):
        group = [(i, line) for i, line in pcie if left < i < right]
        require(group, "Missing Wi-Fi operation between freezer boundaries")
        seen += len(group)
        first, last = group[0][0], group[-1][0]
        events = [line for _, line in group]
        if right < len(lines):
            require(any(last < i < right and tag == SAMPLE for i, tag, _ in watchdogs),
                    "Radio stop must precede the freezer watchdog sample")
        if number == 1:
            require(not any(FAULT.search(line) for line in lines[first:right] if "SHIBA_WDT_" not in line),
                    "Error before the freezer")
        else:
            # Cover the full interval until the next freeze. On the final
            # stop, exclude the subsequent normal system shutdown.
            row = standby["cycles"][number - 2] if standby is not None else None
            require(standby is None or isinstance(row, dict), "Missing standby timing row")
            another = right < len(lines)
            check_thaw(lines, watchdogs, left, first, end=right if another else last,
                       row=row, next_freeze=another, pre_thaw=pre_thaws[number - 2] if pre_thaws else None)
            require(events[:len(RESTART)] == RESTART, "Missing or invalid PCIe restart after thaw")
            events = events[len(RESTART):]
        mapped, acknowledged = radio_lifetime(events, number)
        maps.append(mapped)
        acks += acknowledged
    require(seen == len(pcie), "Unexpected radio operation before boot or during the freezer")
    count = len(maps)
    return dict(cold_starts=1, restarts=count - 1, activations=count, country_checks=count,
                radio_releases=count, msi_restores=count, dma_maps=maps, pme_acks=acks)


def check_overlap(events, marker, row, *, next_freeze, pre_thaw):
    fields = {"verify_ms", "reload_ms", "guard_ms", "radio_ms", "associate_ms", "ipv4_ms",
              "feed_ms", "headroom_s"}
    require(set(row) == fields and all(type(v) is int and 0 <= v <= 999999 for v in row.values()),
            "Invalid standby timing fields")
    verify, feed, left = row["verify_ms"], row["feed_ms"], row["headroom_s"]
    start = verify + row["reload_ms"] + row["guard_ms"]
    require(verify <= feed <= verify + 36000 and 35 <= left <= 60, "Invalid standby reload window")
    # The runner samples timeleft immediately after taking the thaw
    # timestamp. Match /proc/uptime (10 ms ticks) to the kernel's
    # boottime clock, allowing 50 ms for quantization and scheduling.
    post_index = int(events[0][1] == PING)
    require(len(events) > post_index and events[post_index][1] == SAMPLE, "Missing post-thaw watchdog sample")
    post = events[post_index][2]
    ping = next(i for i, tag, _ in events if tag == PING)
    if next_freeze:
        # The next pre-freeze sample follows IPv4, network checks and
        # radio shutdown. The concurrent PID 1 feed adds no phase time.
        _, tag, pre = events[-1]
        elapsed = start + row["radio_ms"] + row["associate_ms"] + row["ipv4_ms"]
        require(tag == SAMPLE and elapsed * 1_000_000 <= pre["boottime_ns"] - post["boottime_ns"] + 50_000_000,
                "Wi-Fi recovery overlaps the next freeze")

    def near(sample, ms):
        return abs(sample["boottime_ns"] - post["boottime_ns"] - ms * 1_000_000) <= 50_000_000

    observations = events[post_index + 1:]
    require(any(i < marker and tag == SAMPLE and s["timeleft"] == left and near(s, start)
                for i, tag, s in observations), "Missing pre-start watchdog margin")
    if pre_thaw:
        require(ping < marker and feed == verify + row["reload_ms"],
                "Long trial needs a verified reload at handoff before radio restart")
    if ping > marker or feed > start:
        require(left >= 42, "Insufficient watchdog time for early restart")
    reference = pre_thaw[1] if pre_thaw else post["timeleft"]
    require(any(i > ping and tag == SAMPLE and s["timeleft"] > reference and near(s, feed) and
                (not pre_thaw or (i < marker and s["timeleft"] >= 35)) for i, tag, s in observations),
            "Unconfirmed standby watchdog observation")


def check_thaw(lines, watchdogs, thaw, marker, *, end=None, row=None, next_freeze=False, pre_thaw=None):
    if end is None:
        end = marker
    # Valid ping records contain "timeout=60". Check them separately.
    require(not any(FAULT.search(line) for line in lines[thaw + 1:end] if "SHIBA_WDT_" not in line),
            "Error after idle cycle")
    reloads = []
    start = pre_thaw[0] if pre_thaw else thaw
    events = [e for e in watchdogs if start < e[0] < end]
    for i, tag, sample in events:
        if tag == PING:
            require(row is not None or reloads or i < marker, "Late PID 1 reload after thaw")
            check_reload(sample)
            reloads.append(sample)
        else:
            check_sample(sample, 1)
    require(reloads, "Missing fresh PID 1 reload after thaw")
    require(all(a["sequence"] + 1 == b["sequence"] and b["boottime_ns"] - a["boottime_ns"] < 60_000_000_000
                for a, b in zip(reloads, reloads[1:])), "Watchdog reload gap after thaw")
    if row is not None:
        check_overlap(events, marker, row, next_freeze=next_freeze, pre_thaw=pre_thaw)


def meter_sample(line, phase):
    match = METER_RECORD.fullmatch(line)
    require(match and match[1] == phase, "Missing or out-of-order meter sample")
    values = {key: int(value) for key, value in match.groupdict().items()}
    require(abs(values["current_ua"]) <= 10000000 and abs(values["avg_ua"]) <= 10000000 and
            3000000 <= values["voltage_uv"] <= 4600000 and values["elapsed_us"] <= 100000,
            "Invalid meter value or read duration")
    return values


def timer_irqs(line, tickless, elapsed_us):
    match = TICK_RECORD.fullmatch(line)
    require(match and int(match[1]) == tickless, "Missing or invalid timer IRQ mode or counters")
    counts = list(map(int, match.groups()[1:]))
    # Scale the nine counters against the measured wait without rounding
    # the duration or assuming a particular tickless reduction.
    if tickless:
        require(0 < sum(counts) * 1_000_000 < 2250 * elapsed_us and
                max(counts) * 1_000_000 <= 260 * elapsed_us, "Unexpected tickless timer IRQ rate")
    else:
        require(all(abs(n * 1_000_000 - 250 * elapsed_us) <= 5_000_000 for n in counts),
                "Periodic timer IRQ count outside 250 Hz tolerance")
    return counts


def rail_meter_sample(source, line, waits_us):
    match = RAIL_RECORDS[source].fullmatch(line)
    require(match, "Missing or malformed rail meter record")
    elapsed_us, count, *sums = map(int, match.groups())
    # At 125 Hz each sample spans 8000 us. Test the 5% bounds without rounding.
    require(17_000_000 <= elapsed_us <= 23_000_000 and elapsed_us >= waits_us and
            abs(count * 8000 - elapsed_us) * 20 <= elapsed_us,
            "Unexpected rail meter interval or sample rate")
    require(max(sums) < 2**41, "Invalid rail sum")
    sample = dict(elapsed_us=elapsed_us, count=count)
    for total, (name, iq30) in zip(sums, RAIL_SCALES[source].items(), strict=True):
        sample[name] = dict(sum=total, average_mw=total * iq30 / (count << 30))
    references = ("aoc",) if source == "gpu" else ("mif", "vdd_int")
    require(all(sample[name]["sum"] for name in references), "Missing reference rail measurement")
    return sample


def cycle_report(lines, records, watchdogs, *, scsi, prepare, devpm, late, noirq, callbacks, irq_timer, idle_loop,
                 power, power_timeout, meter, meter_long, tickless, domains, rail_meter):
    begin, thaw = records[0][0], records[-1][0]
    require(not any(FAULT.search(line) for line in lines[begin:thaw] if not (meter_long and PING in line)),
            "Error during storage or task freeze")
    events = iter(records)

    def take():
        return next(events)[1]

    def expect(text):
        require(take() == text, "Unexpected freezer record or order")

    def stage(name):
        expect("Freezing " + name)
        match = re.fullmatch(r"Freezing " + name + r" completed \(elapsed ([0-2])\.([0-9]{3}) seconds\)",
                             take())
        require(match, "Missing task freeze completion")
        return int(match[1]) * 1000 + int(match[2])

    expect(HOST + "begin host idle")
    user_ms = stage("user space processes")
    expect("OOM killer disabled.")
    kernel_ms = stage("remaining freezable tasks")
    dpm = {}
    if meter:
        dpm["meter"] = {"before": meter_sample(take(), "before")}
    cl0 = []
    power_waits_us = 0
    if devpm:
        for phase in ("suspend", "resume"):
            index, line = next(events)
            prefix = WDT["DEVICE"] + f"shiba-cl0: {phase} left="
            match = re.fullmatch(re.escape(prefix) + r"([0-9]{2})", line)
            require(match, "Missing or malformed CL0 callback")
            seconds = int(match[1])
            cl0.append((index, seconds))
            dpm[f"cl0_{phase}_s"] = seconds
        require((34 if meter_long else 45) <= dpm["cl0_resume_s"] <= dpm["cl0_suspend_s"] <= 60,
                "Invalid CL0 callback countdown")
        if irq_timer:
            match = TIMER_RECORD.fullmatch(take())
            require(match, "Missing or malformed IRQ timer report")
            fired, completed, still_masked = map(int, match.groups())
            require(200000 <= fired <= completed < 500000, "Invalid timer callback or completion time")
            dpm.update(dpm_timer_ms=200, dpm_fired_us=fired, dpm_completed_us=completed,
                       dpm_still_masked=still_masked)
        if idle_loop:
            match = IDLE_RECORD.fullmatch(take())
            require(match, "Expected primary wake from the entered idle state")
            idle_fired, returned, idle_masked = map(int, match.groups())
            require(200000 <= idle_fired <= returned < 420000, "Invalid idle callback or return time")
            require(idle_masked == still_masked, "IRQ count changed during the idle loop")
            dpm.update(dpm_idle_ms=200, dpm_idle_fired_us=idle_fired, dpm_idle_returned_us=returned,
                       dpm_idle_entered=True, dpm_idle_fallback=False, dpm_idle_masked=idle_masked)
        if power:
            power_pos, line = next(events)
            match = POWER_RECORD.fullmatch(line)
            require(match, "Missing or malformed Power wake report")
            irq, fallback, power_us, power_masked = map(int, match.groups())
            require(irq <= 0x7fffffff and power_masked == idle_masked == 13,
                    "Unexpected Power IRQ or masked count")
            fallback_us = 10000000 if meter else 7000000
            minimum, limit = (fallback_us, fallback_us + 500000) if power_timeout else (250000, fallback_us)
            if meter_long:
                minimum, limit = 18000000, 20500000
            require(bool(fallback) == power_timeout and minimum <= power_us < limit,
                    "Unexpected Power wake source or duration")
            power_waits_us = completed + returned + power_us
            dpm.update(dpm_power_irq=irq, dpm_power_entered=True, dpm_power_fallback=bool(fallback),
                       dpm_power_returned_us=power_us, dpm_power_masked=power_masked)
            if tickless is not None:
                pos, line = next(events)
                require(pos == power_pos + 1, "Detached timer IRQ counts")
                dpm.update(dpm_tickless=tickless, dpm_arch_timer_irqs=timer_irqs(line, tickless, power_us))
                if domains:
                    pos, line = next(events)
                    match = DOMAIN_RECORD.fullmatch(line)
                    require(pos == power_pos + 2 and match, "Missing or malformed domain masks")
                    # Before suspend, before wait, in the wake timer, after wait, after resume.
                    # Bits 0–7 are G3D, embedded G3D, DPUB, DPUF0, DPUF1, AoC, HSI0 and HSI1.
                    dpm["dpm_domains"] = [int(mask, 16) for mask in match.groups()]
                require(lines[pos + 1] == CALLBACKS_RECORD, "Detached callback report")
        if noirq:
            if callbacks:
                window = lines[cl0[0][0] + 1:cl0[1][0]]
                require(all(line in window for line in USI_RECORDS), "Missing USI resume during device freeze")
                pos, line = next(events)
                require(line == CALLBACKS_RECORD and lines[pos + 1].startswith("PM: shiba-dpm: noirq="),
                        "Missing or detached noirq callback report")
            match = NOIRQ_RECORD.fullmatch(take())
            require(match, "Missing or malformed noirq device report")
            entered, returned, down, up = map(int, match.groups())
            require((down, up) == ((6, 8) if callbacks else (0, 0)), "Unexpected noirq callback count")
            require(entered == returned, "Incomplete noirq resume")
            match = IRQ_RECORD.fullmatch(take())
            require(match, "Missing IRQ suspension report")
            irqs, masked, unmasked = map(int, match.groups())
            require(3 <= irqs == masked == unmasked <= 65535, "Incomplete IRQ restoration")
            require(not irq_timer or still_masked == masked, "IRQ count changed during timer wait")
            dpm.update(dpm_noirq=entered, dpm_restored=returned, dpm_suspend_noirq=down,
                       dpm_resume_noirq=up, dpm_irqs=irqs, dpm_masked=masked, dpm_unmasked=unmasked)
        if late:
            match = DIRECT_RECORD.fullmatch(take())
            require(match, "Missing direct completion report")
            restored_direct, preserved = map(int, match.groups())
            require(preserved <= 65535 and (restored_direct or not preserved),
                    "Invalid retained supplier count")
            dpm.update(dpm_direct_restored=restored_direct, dpm_sync_preserved=preserved)
            match = LATE_RECORD.fullmatch(take())
            require(match, "Missing or malformed late suspend record")
            disabled, restored, down, up, pins = counts = tuple(map(int, match.groups()))
            require(disabled == restored and disabled >= pins and down == up == pins == 13,
                    "Incomplete pinctrl or runtime PM recovery")
            dpm.update(("dpm_" + key, count) for key, count in zip(LATE_FIELDS, counts))
        match = DEVPM_RECORD.fullmatch(take())
        require(match, "Missing or malformed device suspend record")
        suspended, resumed, down, up, direct, syscore = counts = tuple(map(int, match.groups()))
        require(8 <= suspended == resumed and
                8 <= min(down, up) <= max(down, up) <= suspended - direct,
                "Invalid device suspend counts")
        dpm.update(("dpm_" + key, count) for key, count in zip(DEVPM_FIELDS, counts))
        expect(SCSI_RECORD)
    if prepare:
        if rail_meter:
            rail_pos, line = next(events)
            dpm[f"dpm_{rail_meter}_meter"] = rail_meter_sample(rail_meter, line, power_waits_us)
        pos, line = next(events)
        require(not rail_meter or pos == rail_pos + 1, "Detached rail meter record")
        match = DPM_RECORD.fullmatch(line)
        require(match, "Missing or malformed device preparation record")
        prepared, completed, prepare_calls, complete_calls = counts = tuple(map(int, match.groups()))
        require(prepared == completed <= 65535 and max(prepare_calls, complete_calls) <= prepared,
                "Invalid device preparation counts")
        require(not devpm or suspended + syscore == prepared, "Incomplete device suspend walk")
        require(not late or (restored_direct == direct and disabled + direct == prepared),
                "Incomplete late suspend walk")
        require(not noirq or entered + syscore == disabled, "Incomplete noirq device walk")
        dpm.update(("dpm_" + key, count) for key, count in zip(DPM_FIELDS, counts))
    if scsi and not devpm:
        expect(SCSI_RECORD)
        bus = 7 if prepare else 6
        require(records[bus + 1][0] == records[bus][0] + 1, "Nonadjacent SCSI and retained reports")
    if meter:
        dpm["meter"]["resume"] = meter_sample(take(), "resume")
    expect("shiba-ufs: retained device_suspend=1 host_suspend=1 host_resume=1 device_resume=1")
    expect("shiba-ufs: wlun drained=1 quiesced=1 pm_only=1 resumed=1 released=1")
    expect("shiba-ufs: queues drained=4 quiesced=4 pm_only=4 resumed=4 released=4")
    if meter:
        dpm["meter"]["tail"] = meter_sample(take(), "tail")
    totals = re.fullmatch("shiba-ufs: totals" + "".join(
        f" {name}=(?P<{name}>0|[1-9][0-9]{{0,19}})" for name in ("scsi", "mgmt", "tm", "uic")),
        take())
    require(totals and int(totals["scsi"]) and all(int(x) < 2**64 for x in totals.groups()),
            "Invalid UFS totals")
    expect("shiba-ufs: frozen scsi=0 mgmt=0 tm=0 uic=0")
    pre_thaw = None
    if meter_long:
        index, line = next(events)
        prefix = WDT["DEVICE"] + "shiba-cl0: pre-thaw left="
        match = re.fullmatch(re.escape(prefix) + r"([0-9]{2})", line)
        require(match and 31 <= int(match[1]) <= 41, "Missing or invalid CL0 pre-thaw checkpoint")
        pre_thaw = (index, int(match[1]))
        cl0.append(pre_thaw)
    expect("OOM killer enabled.")
    expect("Restarting tasks: Starting")
    expect("Restarting tasks: Done")
    expect(HOST + "thawed host idle")
    samples = watchdog(lines, watchdogs, begin, thaw, cl0, power_waits_us=power_waits_us,
                       freezer_ms=user_ms + kernel_ms, meter=dpm.get("meter"), pre_thaw=pre_thaw)
    require(samples["watchdog_sample_ms"] >= (3000 if meter else 6000) + user_ms + kernel_ms,
            "Watchdog interval shorter than freezer stages")
    if scsi:
        samples.update(scsi_bus_suspended=7, scsi_bus_resumed=7, scsi_disks=4, scsi_unbound=2,
                       scsi_host=1)
    return dict(user_freeze_ms=user_ms, kernel_freeze_ms=kernel_ms,
                ufs_retained_cycles=1, ufs_queues=4, ufs_wlun=1, ufs_frozen_commands=0,
                ufs_totals={name: int(value) for name, value in totals.groupdict().items()},
                **samples, **dpm), pre_thaw


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    profile = parser.add_mutually_exclusive_group()
    profile.add_argument("--scsi", action="store_true", help="Require the seven-device SCSI bus test")
    profile.add_argument("--prepare", action="store_true", help="Require device preparation and SCSI tests")
    profile.add_argument("--devpm", action="store_true", help="Require synchronous device suspend and resume")
    profile.add_argument("--late", action="store_true", help="Require late suspend and early resume")
    profile.add_argument("--noirq", action="store_true", help="Require the IRQ-only noirq walk")
    profile.add_argument("--callbacks", action="store_true", help="Require PMU, HSI2C, USI and bus noirq callbacks")
    profile.add_argument("--callbacks-idle", action="store_true",
                         help="Require noirq callbacks across the IRQ timer and s2idle timer wake")
    profile.add_argument("--irq-timer", action="store_true", help="Require timer delivery with device IRQs suspended")
    profile.add_argument("--idle-loop", action="store_true", help="Require a timer wake from the s2idle loop")
    profile.add_argument("--power-wake", action="store_true", help="Require a Power wake before the fallback")
    profile.add_argument("--power-timeout", action="store_true", help="Require the Power trial's timer fallback")
    profile.add_argument("--idle-cycles", action="store_true", help="Require three consecutive timer fallbacks")
    profile.add_argument("--thaw-pcie", action="store_true", help="Require PCIe start and stop after three fallbacks")
    profile.add_argument("--thaw-wifi", action="store_true", help="Require Wi-Fi activation after three fallbacks")
    profile.add_argument("--wifi-resume", action="store_true", help="Require Wi-Fi restart after three timer wakes")
    profile.add_argument("--wifi-resume-power", action="store_true",
                         help="Require Wi-Fi restart after one Power wake followed by two timer wakes")
    profile.add_argument("--wifi-cycles", action="store_true", help="Require Wi-Fi restart after each timer wake")
    profile.add_argument("--wifi-callbacks", action="store_true",
                         help="Require noirq callbacks and Wi-Fi restart on all three timer wakes")
    profile.add_argument("--wifi-callbacks-power", action="store_true",
                         help="Require noirq callbacks and Wi-Fi restart on a Power wake then two timer wakes")
    profile.add_argument("--wifi-cycles-power", action="store_true",
                         help="Require Wi-Fi restart after each wake, Power first then two timers")
    profile.add_argument("--wifi-unplugged", action="store_true",
                         help="Require USB detach and three timer wakes from the on-device kernel log")
    profile.add_argument("--wifi-callbacks-unplugged", action="store_true",
                         help="Require noirq callbacks during all three timer wakes after USB detach")
    profile.add_argument("--wifi-callbacks-unplugged-power", action="store_true",
                         help="Require noirq callbacks on a Power wake then two timer wakes after USB detach")
    profile.add_argument("--wifi-meter", action="store_true",
                         help="Require battery readings around each of three ten-second timer wakes after USB detach")
    profile.add_argument("--wifi-meter-long", action="store_true",
                         help="Require three longer timer wakes and a CL0 reading before every thaw")
    profile.add_argument("--wifi-tickless", action="store_true",
                         help="Check per-CPU timer IRQ counts during three long tickless meter trials")
    profile.add_argument("--wifi-domains", action="store_true",
                         help="Require five power domain masks during each long tickless meter trial")
    profile.add_argument("--wifi-gpu-meter", action="store_true",
                         help="Check GPU and AoC rail measurements alongside the power domain masks")
    profile.add_argument("--wifi-main-meter", action="store_true",
                         help="Check MIF, CPUCL0, VDD_INT and CPUCL0_M alongside the power domain masks")
    profile.add_argument("--wifi-periodic", action="store_true",
                         help="Check per-CPU timer IRQ counts during three long periodic meter trials")
    profile.add_argument("--wifi-endurance", action="store_true",
                         help="Require thirty timer wakes with a radio restart and standby timings for each")
    parser.add_argument("--standby-report", type=Path,
                        help="Match detached standby-result JSON to the watchdog trace for each Wi-Fi cycle")
    parser.add_argument("capture", type=Path)
    args = parser.parse_args()
    try:
        standby = None
        if args.standby_report:
            standby = json.loads(args.standby_report.read_bytes())
            require(isinstance(standby, dict), "Invalid standby report")
        print(json.dumps(report(args.capture.read_bytes(), scsi=args.scsi, prepare=args.prepare,
                                devpm=args.devpm, late=args.late, noirq=args.noirq, callbacks=args.callbacks,
                                callbacks_idle=args.callbacks_idle, irq_timer=args.irq_timer,
                                idle_loop=args.idle_loop, power_wake=args.power_wake,
                                power_timeout=args.power_timeout, idle_cycles=args.idle_cycles,
                                thaw_pcie=args.thaw_pcie, thaw_wifi=args.thaw_wifi,
                                wifi_resume=args.wifi_resume, wifi_resume_power=args.wifi_resume_power,
                                wifi_cycles=args.wifi_cycles, wifi_cycles_power=args.wifi_cycles_power,
                                wifi_callbacks=args.wifi_callbacks, wifi_callbacks_power=args.wifi_callbacks_power,
                                wifi_callbacks_unplugged=args.wifi_callbacks_unplugged,
                                wifi_callbacks_unplugged_power=args.wifi_callbacks_unplugged_power,
                                wifi_meter=args.wifi_meter,
                                wifi_meter_long=args.wifi_meter_long,
                                wifi_tickless=args.wifi_tickless, wifi_periodic=args.wifi_periodic,
                                wifi_domains=args.wifi_domains, wifi_gpu_meter=args.wifi_gpu_meter,
                                wifi_main_meter=args.wifi_main_meter,
                                wifi_endurance=args.wifi_endurance, wifi_unplugged=args.wifi_unplugged,
                                standby=standby),
                         sort_keys=True))
    except Rejected as exc:
        parser.error(str(exc))
    except (ValueError, OSError):
        parser.error("Cannot read capture or malformed watchdog record")
