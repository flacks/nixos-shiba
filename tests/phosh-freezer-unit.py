#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Replay synthetic handheld captures, including adjacent boots and timeleft polling."""

import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

CLI = Path(__file__).resolve().with_name("phosh-freezer.py")
report = runpy.run_path(str(CLI))["report"]
CL0 = "s3c2410-wdt 10060000.watchdog_cl0: "
HOST = "shiba-wlan-host 13120000.pcie: phosh freezer "
BANNER = "Linux version 7.3.11-shiba-mobile-root1 test"
CMD = "Kernel command line: shiba.phosh_freezer=1 loglevel=8"
PRIVATE = "never-print-this"
NORMAL = [BANNER, "Kernel command line: quiet", "WARNING: CPU: 0", "shiba-ufs: stale"]


def ping(seq, sec):
    return (CL0 + f"SHIBA_WDT_PING_WRITE boottime_ns={sec * 10**9} sequence={seq} pid=1 "
            "reload=65455 timeout=60 max_hw_ms=60000 min_hw_ms=0 active=1")


def countdown(age):
    count = 65455 - round(age * 24576000 / (176 * 128))
    return count, count * 176 * 128 // 24576000


def sample(sec, age):
    count, left = countdown(age)
    return (CL0 + f"SHIBA_WDT_SAMPLE boottime_ns={int(sec * 10**9)} pid=539 frequency=24576000 "
            f"control=0001af39 count={count} timeleft={left} valid=1")


FREEZE = [
    HOST + "begin host idle",
    "Freezing user space processes",
    "Freezing user space processes completed (elapsed 0.123 seconds)",
    "OOM killer disabled.",
    "Freezing remaining freezable tasks",
    "Freezing remaining freezable tasks completed (elapsed 0.008 seconds)",
    "shiba-ufs: retained device_suspend=1 host_suspend=1 host_resume=1 device_resume=1",
    "shiba-ufs: wlun drained=1 quiesced=1 pm_only=1 resumed=1 released=1",
    "shiba-ufs: queues drained=4 quiesced=4 pm_only=4 resumed=4 released=4",
    "shiba-ufs: totals scsi=4097 mgmt=20 tm=0 uic=82",
    "shiba-ufs: frozen scsi=0 mgmt=0 tm=0 uic=0",
    "OOM killer enabled.",
    "Restarting tasks: Starting",
    "Restarting tasks: Done",
    HOST + "thawed host idle",
]
BEFORE = [BANNER, CMD, ping(43, 120), sample(123, 3)]
AFTER = [sample(130, 10), ping(44, 150)]
TEST = BEFORE + FREEZE + AFTER
SCSI_FLAG = "shiba.phosh_scsi=1"
BUS = "shiba-ufs: scsi bus suspended=7 resumed=7 disks=4 unbound=2 host=1"
SCSI = [BANNER, CMD + " " + SCSI_FLAG] + BEFORE[2:] + FREEZE[:6] + [BUS] + FREEZE[6:] + AFTER
PREPARE_FLAG = "shiba.phosh_prepare=1"
DPM = "PM: shiba-dpm: prepared=284 completed=284 prepare_calls=11 complete_calls=9"
PREPARE = [BANNER, SCSI[1] + " " + PREPARE_FLAG] + BEFORE[2:] + FREEZE[:6] + [DPM, BUS] + FREEZE[6:] + AFTER
DEVPM_FLAGS = "shiba.phosh_devpm=1 pm_async=off"
SUSPEND = CL0 + "shiba-cl0: suspend left=56"
RESUME = CL0 + "shiba-cl0: resume left=55"
WALK = "PM: shiba-dpm: suspended=282 resumed=282 suspend_calls=9 resume_calls=8 direct=12 syscore=2"
DEVPM = ([BANNER, PREPARE[1] + " " + DEVPM_FLAGS] + BEFORE[2:] + FREEZE[:6] +
         [sample(124, 4), SUSPEND, sample(125, 5), RESUME, WALK, BUS, DPM] + FREEZE[6:] + AFTER)
LATE_FLAG = "shiba.phosh_late=1"
PINS = "PM: shiba-dpm: late=272 early=272 late_calls=13 early_calls=13 pinctrl=13"
DIRECT = "PM: shiba-dpm: direct_restored=12 sync_preserved=1"
LATE = [BANNER, DEVPM[1] + " " + LATE_FLAG] + DEVPM[2:]
LATE.insert(LATE.index(WALK), DIRECT)
LATE.insert(LATE.index(WALK), PINS)
NOIRQ_FLAG = "shiba.phosh_noirq=1"
DEVICES = "PM: shiba-dpm: noirq=270 restored=270 suspend_noirq=0 resume_noirq=0"
IRQS = "PM: shiba-dpm: irqs=11 masked=11 unmasked=11"
NOIRQ = [BANNER, LATE[1] + " " + NOIRQ_FLAG] + LATE[2:]
NOIRQ.insert(NOIRQ.index(DIRECT), DEVICES)
NOIRQ.insert(NOIRQ.index(DIRECT), IRQS)
TIMER_FLAG = "shiba.phosh_irq_timer=1"
TIMER = "PM: shiba-dpm: timer_ms=200 fired_us=205000 completed_us=205075 still_masked=11"
TIMED = [BANNER, NOIRQ[1] + " " + TIMER_FLAG] + NOIRQ[2:]
TIMED.insert(TIMED.index(DEVICES), TIMER)
IDLE_FLAG = "shiba.phosh_idle_loop=1"
IDLE = "PM: shiba-dpm: idle_ms=200 fired_us=204000 returned_us=204050 entered=1 fallback=0 masked=11"
LOOP = [BANNER, TIMED[1] + " " + IDLE_FLAG] + TIMED[2:]
LOOP.insert(LOOP.index(DEVICES), IDLE)
POWER_FLAG = "shiba.phosh_power_wake=1"


def power_run(fallback, duration, *, delay=8, post=137.75, pre=123, suspend=123.25):
    # Power is armed separately from the 13 suspended IRQs in this profile.
    resume = suspend + delay
    power = (f"PM: shiba-dpm: power_irq=97 entered=1 fallback={int(fallback)} "
             f"returned_us={duration} masked=13")
    records = [
        BANNER, LOOP[1] + " " + POWER_FLAG, ping(43, 120), sample(pre, pre - 120), *FREEZE[:6],
        sample(suspend, suspend - 120), CL0 + f"shiba-cl0: suspend left={countdown(suspend - 120)[1]}",
        sample(resume, resume - 120), CL0 + f"shiba-cl0: resume left={countdown(resume - 120)[1]}",
        TIMER, IDLE, power, *LOOP[LOOP.index(DEVICES):-2], sample(post, post - 120), AFTER[-1],
    ]
    return [line.replace("11", "13") if line in (TIMER, IDLE, IRQS) else line for line in records]


POWER = power_run(False, 3500000, delay=4, post=134.75)
TIMEOUT = power_run(True, 7200000)


def capture(lines):
    return ("\n".join(lines) + "\n").encode()


def reject(lines, **profile):
    try:
        report(capture(lines), **profile)
    except ValueError:
        return
    raise AssertionError("bad synthetic capture accepted")


good = report(capture(TEST))
assert good["watchdog_sample_ms"] == 7000 and good["user_freeze_ms"] == 123
assert good["kernel_freeze_ms"] == 8 and good["ufs_totals"]["scsi"] == 4097
wrapped = [BANNER, "Kernel command line: console=ttySAC0 \\", CMD, PRIVATE,
           CL0 + "ordinary driver noise", ping(42, 90), sample(119, 29)] + TEST[2:]
wrapped.insert(wrapped.index(FREEZE[6]), "unrelated kernel message")
multi = b"\xff\r\n" + capture(NORMAL + ["[  155.000001] " + line for line in wrapped] +
                             NORMAL).replace(b"\n", b"\r\n")
assert report(multi) == good
close = "watchdog: watchdog0: watchdog did not stop!"
feed = [ping(41, 115).replace("pid=1 ", "pid=40 "), close,
        ping(42, 116).replace("pid=1 ", "pid=40 ")]
assert report(capture(TEST[:2] + ["ramoops: using reserved memory"] + feed + TEST[2:])) == good
reject(TEST[:2] + ["Oops: invalid access"] + TEST[2:])
reject(TEST[:2] + [close] + TEST[2:])
reject(TEST[:2] + feed + [close] + TEST[2:])
reject(TEST[:2] + feed[:2] + [ping(42, 116)] + TEST[2:])
reject(TEST[:2] + feed + [ping(43, 117).replace("pid=1 ", "pid=40 ")] + TEST[2:])
reject(TEST + [close])
shutdown = [close, ping(45, 151), "systemd-shutdown[1]: Using hardware watchdog",
            close, ping(46, 152), "reboot: Restarting system"]
assert report(capture(TEST + shutdown)) == good
reject(TEST + shutdown[:-1])
reject(TEST + shutdown[:1] + shutdown[2:])
reject(TEST + shutdown[:2] + shutdown[3:])
reject(TEST + [s.replace("pid=1 ", "pid=3 ") for s in shutdown])
reject(TEST[:-1] + shutdown)
reject(TEST + TEST)
scsi_good = report(capture(SCSI), scsi=True)
assert scsi_good == dict(good, scsi_bus_suspended=7, scsi_bus_resumed=7, scsi_disks=4,
                         scsi_unbound=2, scsi_host=1)
assert report(capture(NORMAL + [BANNER, CMD + " \\", "Kernel command line: " + SCSI_FLAG] +
                      SCSI[2:] + shutdown + NORMAL), scsi=True) == scsi_good
prepare_good = report(capture(PREPARE), prepare=True)
assert prepare_good == dict(scsi_good, dpm_prepared=284, dpm_completed=284,
                            dpm_prepare_calls=11, dpm_complete_calls=9)
assert report(capture(NORMAL + [BANNER, SCSI[1] + " \\", "Kernel command line: " + PREPARE_FLAG] +
                      PREPARE[2:] + shutdown + NORMAL), prepare=True) == prepare_good
devpm_good = report(capture(DEVPM), devpm=True)
assert devpm_good == dict(prepare_good, dpm_suspended=282, dpm_resumed=282,
                          dpm_suspend_calls=9, dpm_resume_calls=8, dpm_direct=12,
                          dpm_syscore=2, cl0_suspend_s=56, cl0_resume_s=55)
assert report(capture(NORMAL + [BANNER, PREPARE[1] + " \\", "Kernel command line: " + DEVPM_FLAGS] +
                      DEVPM[2:] + shutdown + NORMAL), devpm=True) == devpm_good
late_good = report(capture(LATE), late=True)
assert late_good == dict(devpm_good, dpm_late=272, dpm_early=272, dpm_late_calls=13,
                         dpm_early_calls=13, dpm_pinctrl=13,
                         dpm_direct_restored=12, dpm_sync_preserved=1)
noirq_good = report(capture(NOIRQ), noirq=True)
assert noirq_good == dict(late_good, dpm_noirq=270, dpm_restored=270, dpm_suspend_noirq=0,
                          dpm_resume_noirq=0, dpm_irqs=11, dpm_masked=11, dpm_unmasked=11)
timer_good = report(capture(TIMED), irq_timer=True)
assert timer_good == dict(noirq_good, dpm_timer_ms=200, dpm_fired_us=205000, dpm_completed_us=205075,
                          dpm_still_masked=11)
idle_good = report(capture(LOOP), idle_loop=True)
assert idle_good == dict(timer_good, dpm_idle_ms=200, dpm_idle_fired_us=204000, dpm_idle_returned_us=204050,
                         dpm_idle_entered=True, dpm_idle_fallback=False, dpm_idle_masked=11)
power_good = report(capture(POWER), power_wake=True)
assert power_good == dict(idle_good, dpm_power_irq=97, dpm_power_entered=True, dpm_power_fallback=False,
                          dpm_power_returned_us=3500000, dpm_power_masked=13, dpm_still_masked=13,
                          dpm_idle_masked=13, dpm_irqs=13, dpm_masked=13, dpm_unmasked=13,
                          watchdog_sample_ms=11750, watchdog_after_s=45, cl0_resume_s=52)
timeout_good = report(capture(TIMEOUT), power_timeout=True)
assert timeout_good == dict(power_good, dpm_power_fallback=True, dpm_power_returned_us=7200000,
                            watchdog_sample_ms=14750, watchdog_after_s=42, cl0_resume_s=48)
profiles = [({}, TEST), (dict(scsi=True), SCSI), (dict(prepare=True), PREPARE),
            (dict(devpm=True), DEVPM), (dict(late=True), LATE), (dict(noirq=True), NOIRQ),
            (dict(irq_timer=True), TIMED), (dict(idle_loop=True), LOOP),
            (dict(power_wake=True), POWER), (dict(power_timeout=True), TIMEOUT)]
for profile, run in profiles:
    for _, other in profiles:
        if other != run:
            reject(other, **profile)
            if other[:2] != run[:2]:  # Both Power outcomes use the same image.
                reject(other[:2] + run[2:], **profile)
            reject(run[:2] + other[2:], **profile)
    for i in range(len(run)):
        reject(run[:i] + run[i + 1:], **profile)
        reject(run[:i + 1] + run[i:], **profile)
        if i:
            reject(run[:i - 1] + [run[i], run[i - 1]] + run[i + 1:], **profile)
for bad in ("shiba.phosh_scsi=0", SCSI_FLAG + " " + SCSI_FLAG, SCSI_FLAG + "0", "shiba.phosh_scsi"):
    reject([BANNER, CMD + " " + bad] + SCSI[2:], scsi=True)
    reject([BANNER, CMD + " " + bad] + TEST[2:])
reject([BANNER, "Kernel command line: " + SCSI_FLAG] + TEST[:2] + SCSI[2:], scsi=True)
for field in BUS.split()[3:]:
    reject([line.replace(field, field[:-1] + "0") if line == BUS else line for line in SCSI], scsi=True)
at = SCSI.index(BUS) + 1
reject(SCSI[:at] + ["interrupted"] + SCSI[at:], scsi=True)
at = PREPARE.index(BUS) + 1
reject(PREPARE[:at] + ["interrupted"] + PREPARE[at:], prepare=True)
for flag in ("shiba.phosh_freezer", "shiba.phosh_scsi", "shiba.phosh_prepare"):
    for bad in ("", flag, flag + "=0", flag + "=10", flag + "=1 " + flag, (flag + "=1 ") * 2):
        reject([BANNER, PREPARE[1].replace(flag + "=1", bad)] + PREPARE[2:], prepare=True)
for field in DPM.split()[1:]:
    for value in ("", "0", "-1", "+1", "001", "1.0", "285", "65536", "x", PRIVATE):
        bad = DPM.replace(field, field.partition("=")[0] + "=" + value)
        reject([bad if line == DPM else line for line in PREPARE], prepare=True)
for value in (1, 65535, 65536):
    line = f"PM: shiba-dpm: prepared={value} completed={value} prepare_calls={value} complete_calls={value}"
    varied = [line if s == DPM else s for s in PREPARE]
    if value == 65536:
        reject(varied, prepare=True)
    else:
        assert report(capture(varied), prepare=True)["dpm_complete_calls"] == value
reject(PREPARE + [DPM + " extra"], prepare=True)

for extra in ("pm-async", "pm-async=on", "pm-async=off"):
    reject([BANNER, DEVPM[1] + " " + extra] + DEVPM[2:], devpm=True)
    reject([BANNER, PREPARE[1] + " " + extra] + PREPARE[2:], prepare=True)
for flag in ("shiba.phosh_freezer=1", SCSI_FLAG, PREPARE_FLAG, *DEVPM_FLAGS.split()):
    key = flag.partition("=")[0]
    for bad in ("", key, key + "=0", key + "=on", flag + "0", flag + " " + key, (flag + " ") * 2):
        reject([BANNER, DEVPM[1].replace(flag, bad)] + DEVPM[2:], devpm=True)
for old, new in (("suspended=282", "suspended=281"), ("resumed=282", "resumed=283"),
                 ("syscore=2", "syscore=3"), ("direct=12", "direct=274"),
                 ("suspend_calls=9", "suspend_calls=7"), ("resume_calls=8", "resume_calls=7"),
                 ("resume_calls=8", "resume_calls=271"), ("suspend_calls=9", "suspend_calls=271"),
                 ("282", "7"), ("282", "0282"), ("direct=12", "direct=-1"), ("282", PRIVATE),
                 ("PM: shiba-dpm:", "shiba-dpm:"), ("syscore=2", "syscore=2 extra")):
    reject([line.replace(old, new) if line == WALK else line for line in DEVPM], devpm=True)
zero = WALK.replace("282", "284").replace("direct=12 syscore=2", "direct=0 syscore=0")
assert report(capture([zero if s == WALK else s for s in DEVPM]), devpm=True)["dpm_direct"] == 0
for old, new in ((SUSPEND, SUSPEND.replace("56", "61")), (RESUME, RESUME.replace("55", "44")),
                 (RESUME, RESUME.replace("55", "57")), (RESUME, RESUME.replace("55", "54")),
                 (SUSPEND, SUSPEND.replace("watchdog_cl0", "watchdog_cl1")),
                 (SUSPEND, SUSPEND + " extra"), (RESUME, RESUME.replace("55", PRIVATE)),
                 (sample(124, 4), sample(124, 4).replace("valid=1", "valid=0")),
                 (sample(124, 4), sample(124, 4).replace("61091", "61101")),
                 (sample(125, 5), ping(44, 125))):
    reject([new if line == old else line for line in DEVPM], devpm=True)
reject(DEVPM + [SUSPEND], devpm=True)
reject(DEVPM + [RESUME], devpm=True)
reject(POWER, power_wake=True, power_timeout=True)
for timeout, run, profile, low, high in (
        (False, POWER, dict(power_wake=True), 250000, 7000000),
        (True, TIMEOUT, dict(power_timeout=True), 7000000, 7500000)):
    for option in ("", "shiba.phosh_power_wake", "shiba.phosh_power_wake=0", POWER_FLAG + " " + POWER_FLAG):
        reject([BANNER, run[1].replace(POWER_FLAG, option)] + run[2:], **profile)
    for old, new in (("irq=97", "irq=0"), ("irq=97", "irq=097"), ("irq=97", "irq=2147483648"),
                     ("entered=1", "entered=0"), (f"fallback={int(timeout)}", f"fallback={int(not timeout)}"),
                     ("masked=13", "masked=14"), ("masked=13", "masked=13 extra"),
                     ("returned_us=", "returned_us=0"), ("irq=97", PRIVATE)):
        reject([s.replace(old, new) if "power_irq=" in s else s for s in run], **profile)
    reject([s.replace("=13", "=14") if "shiba-dpm:" in s and "mask" in s else s for s in run], **profile)
    for limit in (low, high - 1):
        assert report(capture(power_run(timeout, limit)), **profile)["dpm_power_returned_us"] == limit
    for bad in (low - 1, high):
        reject(power_run(timeout, bad), **profile)
reject(power_run(False, 3500000, delay=4, pre=123.125), power_wake=True)
reject(power_run(False, 3500000, delay=4, suspend=124.25), power_wake=True)
reject(power_run(False, 3500000, delay=3.9), power_wake=True)
reject(power_run(True, 7200000, post=138), power_timeout=True)
reject(power_run(True, 7200000, post=136.74), power_timeout=True)
for option in ("", "shiba.phosh_idle_loop", "shiba.phosh_idle_loop=0", IDLE_FLAG + " " + IDLE_FLAG):
    reject([BANNER, LOOP[1].replace(IDLE_FLAG, option)] + LOOP[2:], idle_loop=True)
for old, new in (("ms=200", "ms=201"), ("204000", "199999"), ("204000", PRIVATE),
                 ("204050", "203999"), ("204050", "420000"), ("204050", "0204050"),
                 ("entered=1", "entered=0"), ("fallback=0", "fallback=1"), ("masked=11", "masked=10")):
    reject([s.replace(old, new) if s == IDLE else s for s in LOOP], idle_loop=True)
for limit in ("200000", "419999"):
    seq = [s.replace("204000", limit).replace("204050", limit) if s == IDLE else s for s in LOOP]
    assert report(capture(seq), idle_loop=True)["dpm_idle_returned_us"] == int(limit)
for option in ("", "shiba.phosh_irq_timer", "shiba.phosh_irq_timer=0", TIMER_FLAG + " " + TIMER_FLAG):
    reject([BANNER, TIMED[1].replace(TIMER_FLAG, option)] + TIMED[2:], irq_timer=True)
for old, new in (("ms=200", "ms=201"), ("205000", "199999"), ("205000", PRIVATE),
                 ("205075", "204999"), ("205075", "500000"), ("205075", "0205075"),
                 ("masked=11", "masked=10"), ("masked=11", "masked=011")):
    reject([s.replace(old, new) if s == TIMER else s for s in TIMED], irq_timer=True)
for limit in ("200000", "499999"):
    seq = [s.replace("205000", limit).replace("205075", limit) if s == TIMER else s for s in TIMED]
    assert report(capture(seq), irq_timer=True)["dpm_completed_us"] == int(limit)
for option in ("", "shiba.phosh_noirq", "shiba.phosh_noirq=0", NOIRQ_FLAG + " " + NOIRQ_FLAG):
    reject([BANNER, NOIRQ[1].replace(NOIRQ_FLAG, option)] + NOIRQ[2:], noirq=True)
for old, new in (("270", "272"), ("270", "0270"), ("270", PRIVATE), ("restored=270", "restored=269"),
                 ("suspend_noirq=0", "suspend_noirq=1"), ("resume_noirq=0", "resume_noirq=1"),
                 ("11", "2"), ("11", "65536"), ("11", "011"), ("irqs=11", "irqs=10"),
                 (" masked=11", " masked=10"), (" unmasked=11", " unmasked=10")):
    reject([s.replace(old, new) if s in (DEVICES, IRQS) else s for s in NOIRQ], noirq=True)
for option in ("", "shiba.phosh_late", "shiba.phosh_late=0", LATE_FLAG + " " + LATE_FLAG):
    reject([BANNER, LATE[1].replace(LATE_FLAG, option)] + LATE[2:], late=True)
for field in PINS.split()[2:]:
    for bad in ("0", "1", "12", "14", "271", "273", "013", "0272", "999999", PRIVATE):
        replacement = PINS.replace(field, field.partition("=")[0] + "=" + bad)
        reject([replacement if s == PINS else s for s in LATE], late=True)
for bad in (PINS.replace("13", "12"), PINS.replace("272", "270"), PINS + " extra"):
    reject([bad if s == PINS else s for s in LATE], late=True)
reject([line.replace("direct=12", "direct=11") for line in LATE], late=True)
for bad in ("direct_restored=11 sync_preserved=1", "direct_restored=12 sync_preserved=01",
            "direct_restored=12 sync_preserved=-1", "direct_restored=12 sync_preserved=65536"):
    reject(["PM: shiba-dpm: " + bad if s == DIRECT else s for s in LATE], late=True)
assert report(capture([s.replace("sync_preserved=1", "sync_preserved=0") for s in LATE]),
              late=True)["dpm_sync_preserved"] == 0

for line in ("WARNING: CPU: 0 PID: 1", "BUG: bad task", "Kernel panic", "I/O error",
             "PM: Freezing failed", "WARNING: storage timeout", "reboot: Restarting system",
             "shiba-ufs: freezer entry not idle or unavailable", "Restarting kernel threads ...",
             "shiba wlan: activation started", "PM: suspend entry (s2idle)", BANNER, ping(44, 124),
             "task freezer cycle=1 thawed host idle", sample(125, 5)):
    reject(BEFORE + FREEZE[:7] + [line] + FREEZE[7:] + AFTER)
for old, new in (("root1", "root12"), ("phosh_freezer=1", "phosh_freezer=10"),
                 ("phosh_freezer=1", "phosh_freezer=0 shiba.phosh_freezer=1"),
                 ("13120000.", "13120001."), ("active=1", "active=0"),
                 ("pid=1 ", "pid=3 "), ("sequence=44", "sequence=45"),
                 ("valid=1", "valid=0"), ("timeout=60", "timeout=59"),
                 ("0001af39", "0001af38"), ("timeleft=57", "timeleft=56"),
                 ("device_resume=1", "device_resume=0"), ("drained=1", "drained=0"),
                 ("pm_only=4", "pm_only=3"), ("4097", "0"), ("4097", str(2**64)),
                 ("0.123", "0.12"), ("0.123", "1.123")):
    changed = [line.replace(old, new) for line in TEST]
    assert changed != TEST
    reject(changed)
for field in ("scsi", "mgmt", "tm", "uic"):
    reject([line.replace(field + "=0", field + "=1") if "frozen " in line else line for line in TEST])
reject(BEFORE[:-1] + [sample(123, 9)] + FREEZE + [sample(130, 16), AFTER[-1]])
for bad in (sample(128, 8), sample(130, 11), sample(130, 31)):
    reject(BEFORE + FREEZE + [bad, AFTER[-1]])

with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / PRIVATE
    for raw, flags, expected in (
            (multi, [], good), (capture([PRIVATE] + TEST[:-1]), [], None),
            (capture([line.replace("valid=1", PRIVATE) for line in TEST]), [], None),
            (capture(SCSI), ["--scsi"], scsi_good), (capture(SCSI), ["--sc"], None),
            (capture(PREPARE), ["--prepare"], prepare_good),
            (capture(DEVPM), ["--devpm"], devpm_good),
            (capture(LATE), ["--late"], late_good),
            (capture(NOIRQ), ["--noirq"], noirq_good),
            (capture(TIMED), ["--irq-timer"], timer_good),
            (capture(LOOP), ["--idle-loop"], idle_good),
            (capture(POWER), ["--power-wake"], power_good),
            (capture(TIMEOUT), ["--power-timeout"], timeout_good),
            (capture(POWER), ["--power-wake", "--power-timeout"], None),
            (capture(POWER), ["--power-w"], None), (capture(POWER), ["--power-timeout"], None),
            (capture(TIMEOUT), ["--power-wake"], None), (capture(POWER), ["--idle-loop"], None),
            (capture([line.replace("irq=97", PRIVATE) for line in POWER]), ["--power-wake"], None),
            (capture(TIMED), ["--idle-loop"], None), (capture(LOOP), ["--irq-timer"], None),
            (capture(LOOP), ["--idle-loop", "--irq-timer"], None), (capture(LOOP), ["--idle"], None),
            (capture(NOIRQ), ["--irq-timer"], None), (capture(TIMED), ["--noirq"], None),
            (capture(TIMED), ["--noirq", "--irq-timer"], None), (capture(TIMED), ["--irq-t"], None),
            (capture(NOIRQ), ["--noirq", "--late"], None),
            (capture(NOIRQ), ["--late"], None), (capture(LATE), ["--noirq"], None),
            (capture(NOIRQ), ["--noi"], None),
            (capture(LATE), ["--late", "--devpm"], None),
            (capture(LATE), ["--devpm"], None), (capture(DEVPM), ["--late"], None),
            (capture(LATE), ["--lat"], None),
            (capture([line.replace("272", PRIVATE) for line in LATE]), ["--late"], None),
            (capture(DEVPM), ["--devpm", "--prepare"], None),
            (capture(DEVPM), ["--prepare"], None), (capture(PREPARE), ["--devpm"], None),
            (capture(DEVPM), ["--dev"], None),
            (capture([line.replace("282", PRIVATE) for line in DEVPM]), ["--devpm"], None),
            (capture(PREPARE), ["--scsi", "--prepare"], None),
            (capture(PREPARE), ["--scsi"], None), (capture(SCSI), ["--prepare"], None),
            (capture(PREPARE), ["--prep"], None),
            (capture([line.replace("284", PRIVATE) for line in PREPARE]), ["--prepare"], None),
            (capture(SCSI), [], None), (capture(TEST), ["--scsi"], None)):
        path.write_bytes(raw)
        proc = subprocess.run([sys.executable, "-IB", CLI, *flags, path], capture_output=True, check=False)
        assert PRIVATE.encode() not in proc.stdout + proc.stderr
        assert proc.returncode == (0 if expected else 2)
        if expected:
            assert json.loads(proc.stdout) == expected
print("Phosh freezer UART replay tests passed")
