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
CALLBACKS_FLAG = "shiba.phosh_callbacks=1"
CALLBACKS_REPORT = "PM: shiba-callbacks: pmu=1/1 i2c=1/1 usi=2 buses=4/4"
CALLBACKS_DEVICES = "PM: shiba-dpm: noirq=270 restored=270 suspend_noirq=6 resume_noirq=8"
USI20 = "exynos-usi 111d00c0.usi: adapter-only USI CON=00000000 OPTION=00000001 preserved"
USI11 = "exynos-usi 10cb00c0.usi: adapter-only USI CON=00000000 OPTION=00000001 preserved"


def with_callbacks(run, *, after=CL0 + "shiba-cl0: suspend "):
    lines = [BANNER, run[1] + " " + CALLBACKS_FLAG, USI20, USI11]
    for line in run[2:]:
        if line == DEVICES:
            lines.extend([CALLBACKS_REPORT, CALLBACKS_DEVICES])
        else:
            lines.append(line)
        if line.startswith(after):
            lines.extend([USI11, USI20])
    return lines


CALLBACKS = with_callbacks(NOIRQ)
TIMER_FLAG = "shiba.phosh_irq_timer=1"
TIMER = "PM: shiba-dpm: timer_ms=200 fired_us=205000 completed_us=205075 still_masked=11"
TIMED = [BANNER, NOIRQ[1] + " " + TIMER_FLAG] + NOIRQ[2:]
TIMED.insert(TIMED.index(DEVICES), TIMER)
IDLE_FLAG = "shiba.phosh_idle_loop=1"
IDLE = "PM: shiba-dpm: idle_ms=200 fired_us=204000 returned_us=204050 entered=1 fallback=0 masked=11"
LOOP = [BANNER, TIMED[1] + " " + IDLE_FLAG] + TIMED[2:]
LOOP.insert(LOOP.index(DEVICES), IDLE)
CALLBACKS_IDLE = [BANNER, f"{CALLBACKS[1]} {TIMER_FLAG} {IDLE_FLAG}"] + CALLBACKS[2:]
at = CALLBACKS_IDLE.index(CALLBACKS_REPORT)
CALLBACKS_IDLE[at:at] = [TIMER, IDLE]
POWER_FLAG = "shiba.phosh_power_wake=1"
CYCLES_FLAG = "shiba.phosh_idle_cycles=1"
THAW_FLAG = "shiba.phosh_thaw_pcie=1"
WIFI_FLAG = "shiba.phosh_thaw_wifi=1"
RESUME_FLAG = "shiba.phosh_wifi_resume=1"
WIFI_CYCLES_FLAG = "shiba.phosh_wifi_cycles=1"
CYCLE = "shiba-wlan-host 13120000.pcie: phosh idle cycle="


def power_run(fallback, duration, *, delay=8, post=137.75, pre=123, suspend=123.25, index=0):
    # Power is armed separately from the 13 suspended IRQs in this profile.
    resume = suspend + delay
    offset = index * 30
    power = (f"PM: shiba-dpm: power_irq=97 entered=1 fallback={int(fallback)} "
             f"returned_us={duration} masked=13")
    records = [
        BANNER, LOOP[1] + " " + POWER_FLAG, ping(43 + index, 120 + offset), sample(pre + offset, pre - 120),
        *FREEZE[:6],
        sample(suspend + offset, suspend - 120), CL0 + f"shiba-cl0: suspend left={countdown(suspend - 120)[1]}",
        sample(resume + offset, resume - 120), CL0 + f"shiba-cl0: resume left={countdown(resume - 120)[1]}",
        TIMER, IDLE, power, *LOOP[LOOP.index(DEVICES):-2], sample(post + offset, post - 120),
        ping(44 + index, 150 + offset),
    ]
    return [line.replace("11", "13") if line in (TIMER, IDLE, IRQS) else line for line in records]


POWER = power_run(False, 3500000, delay=4, post=134.75)
TIMEOUT = power_run(True, 7200000)


def idle_runs(*power_cycles, rounds=3, meter=False):
    cycles = [BANNER, TIMEOUT[1] + " " + CYCLES_FLAG, TIMEOUT[2]]
    for index in range(rounds):
        if index + 1 in power_cycles:
            run = power_run(False, 3500000, delay=4, post=134.75, index=index)
        elif meter:
            run = power_run(True, 10200000 + index, delay=11, index=index)
        else:
            run = power_run(True, 7200000 + index, index=index)
        cycles.extend([run[3], f"{CYCLE}{index + 1} begin"])
        cycles.extend(line.replace("scsi=4097", f"scsi={4097 + index}") for line in run[4:])
    return cycles


CYCLES = idle_runs()
PCIE = ["shiba-wlan-host 13120000.pcie: " + event for event in (
    "phosh PCIe start after thaw",
    "MSI receiver ready hwirq=471 target=60ffe000 domains=4 masked=1 mapped=0",
    "BCM4398 online, PCI memory enabled, bus mastering disabled",
    "MSI receiver stopped hwirq=471 mapped=0 restored=1",
    "phosh PCIe stopped after thaw",
)]
THAW = [BANNER, CYCLES[1] + " " + THAW_FLAG] + CYCLES[2:] + PCIE
ACTIVATION = [
    "shiba wlan: activation started",
    "shiba-wlan-host 13120000.pcie: phosh Wi-Fi client accepted after thaw",
    "shiba wlan: starting firmware",
    "shiba wlan: firmware country verified",
    "shiba wlan: activation complete",
]
WIFI = [BANNER, THAW[1] + " " + WIFI_FLAG] + THAW[2:-2] + ACTIVATION + THAW[-2:]
RESTART = ["shiba-wlan-host 13120000.pcie: " + event for event in (
    "phosh Wi-Fi restart after thaw",
    "restart isolated bypass=4c1",
    "restart level pmu=4c1",
    "restart PMA wake requested",
    "restart PMU sample=0 value=401",
    "restart PMU sample=1 value=401",
    "restart PLL before=3 open=3 selected=3 reset=3 calibrated=1",
)]
START = PCIE[1:3] + ACTIVATION[:1] + ACTIVATION[2:]
PACKETS = [
    "shiba wlan: pktid map=ctrl posted=79 returned=52 reclaimed=27 errors=0",
    "shiba wlan: rx batch mapped=2050 empty=1 tail=2",
    "shiba wlan: pktid map=rx posted=2048 returned=1 reclaimed=2047 errors=0",
    "shiba wlan: pktid map=tx posted=0 returned=0 reclaimed=0 errors=0",
    "shiba wlan: packet drain refs=1 packets=-5 pool=1024 pending=0 maps=3456 unmaps=3456 "
    "tx_bytes=0 bidir_bytes=0 errors=0",
]
PME = "shiba-wlan-pcie: station endpoint PME acknowledged cycle="


def radio(n):
    maps = (3456, 8192, 11111, 12000)[n - 1] if n <= 4 else 12000 + n
    packets = [line.replace("3456", str(maps)) for line in PACKETS]
    return START + packets + [
        "shiba wlan: radio released", PCIE[-2],
        f"shiba-wlan-host 13120000.pcie: radio cycle={n} irq=1 drained=1 restored=1",
    ]


def resume_run(*power_cycles, each=False, meter=False):
    cycles = idle_runs(*power_cycles, meter=meter)
    command = cycles[1] + " " + RESUME_FLAG
    if each:
        command += " " + WIFI_CYCLES_FLAG
        for number in (2, 3):
            # After the fresh PID 1 feed and before the next timeleft sample.
            at = cycles.index(f"{CYCLE}{number} begin") - 1
            cycles[at:at] = RESTART + radio(number)
    return [BANNER, command, cycles[2]] + radio(1) + cycles[3:] + RESTART + radio(4 if each else 2)


WIFI_RESUME = resume_run()
WIFI_RESUME_POWER = resume_run(1)
WIFI_CYCLES = resume_run(each=True)
WIFI_CYCLES_POWER = resume_run(1, each=True)
WIFI_CALLBACKS = with_callbacks(WIFI_CYCLES)
WIFI_CALLBACKS_POWER = with_callbacks(WIFI_CYCLES_POWER)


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
callbacks_good = dict(noirq_good, dpm_suspend_noirq=6, dpm_resume_noirq=8)
assert report(capture(CALLBACKS), callbacks=True) == callbacks_good
assert report(capture(NORMAL + ["[  135.000001] " + s for s in CALLBACKS] + NORMAL),
              callbacks=True) == callbacks_good
assert report(capture(NOIRQ[:2] + [USI20, USI11] + NOIRQ[2:]), noirq=True) == noirq_good
timer_good = report(capture(TIMED), irq_timer=True)
assert timer_good == dict(noirq_good, dpm_timer_ms=200, dpm_fired_us=205000, dpm_completed_us=205075,
                          dpm_still_masked=11)
idle_good = report(capture(LOOP), idle_loop=True)
assert idle_good == dict(timer_good, dpm_idle_ms=200, dpm_idle_fired_us=204000, dpm_idle_returned_us=204050,
                         dpm_idle_entered=True, dpm_idle_fallback=False, dpm_idle_masked=11)
callbacks_idle_good = dict(idle_good, dpm_suspend_noirq=6, dpm_resume_noirq=8)
assert report(capture(CALLBACKS_IDLE), callbacks_idle=True) == callbacks_idle_good
power_good = report(capture(POWER), power_wake=True)
assert power_good == dict(idle_good, dpm_power_irq=97, dpm_power_entered=True, dpm_power_fallback=False,
                          dpm_power_returned_us=3500000, dpm_power_masked=13, dpm_still_masked=13,
                          dpm_idle_masked=13, dpm_irqs=13, dpm_masked=13, dpm_unmasked=13,
                          watchdog_sample_ms=11750, watchdog_after_s=45, cl0_resume_s=52)
timeout_good = report(capture(TIMEOUT), power_timeout=True)
assert timeout_good == dict(power_good, dpm_power_fallback=True, dpm_power_returned_us=7200000,
                            watchdog_sample_ms=14750, watchdog_after_s=42, cl0_resume_s=48)
cycles_good = dict(cycles=[
    dict(timeout_good, cycle=index + 1, dpm_power_returned_us=7200000 + index,
         ufs_totals=dict(timeout_good["ufs_totals"], scsi=4097 + index))
    for index in range(3)])
assert report(capture(CYCLES), idle_cycles=True) == cycles_good
thaw_good = dict(cycles_good, thaw_pcie=dict(cold_starts=1, stops=1, msi_hwirq=471,
                                            msi_restored=True, bus_master=False))
assert report(capture(THAW), thaw_pcie=True) == thaw_good
wifi_good = dict(cycles_good, thaw_pcie=dict(thaw_good["thaw_pcie"], bus_master=True),
                 thaw_wifi=dict(activations=1, client_accepted=True, firmware_started=True,
                                country_verified=True))
assert report(capture(WIFI), thaw_wifi=True) == wifi_good
resume_good = dict(cycles_good, wifi_resume=dict(cold_starts=1, restarts=1, activations=2,
                                                country_checks=2, radio_releases=2, msi_restores=2,
                                                dma_maps=[3456, 8192], pme_acks=0))
assert report(capture(WIFI_RESUME), wifi_resume=True) == resume_good
resume_power_good = dict(resume_good, cycles=[dict(power_good, cycle=1), *cycles_good["cycles"][1:]])
assert report(capture(WIFI_RESUME_POWER), wifi_resume_power=True) == resume_power_good
four_radios = dict(cold_starts=1, restarts=3, activations=4, country_checks=4, radio_releases=4,
                   msi_restores=4, dma_maps=[3456, 8192, 11111, 12000], pme_acks=0)
wifi_cycles_good = dict(cycles_good, wifi_resume=four_radios)
wifi_cycles_power_good = dict(resume_power_good, wifi_resume=four_radios)
assert report(capture(WIFI_CYCLES), wifi_cycles=True) == wifi_cycles_good
assert report(capture(WIFI_CYCLES_POWER), wifi_cycles_power=True) == wifi_cycles_power_good
wifi_callbacks_good = dict(wifi_cycles_good, cycles=[
    dict(row, dpm_suspend_noirq=6, dpm_resume_noirq=8) for row in cycles_good["cycles"]])
assert report(capture(WIFI_CALLBACKS), wifi_callbacks=True) == wifi_callbacks_good
wifi_callbacks_power_good = dict(wifi_cycles_power_good, cycles=[
    dict(row, dpm_suspend_noirq=6, dpm_resume_noirq=8) for row in resume_power_good["cycles"]])
assert WIFI_CALLBACKS_POWER[1] == WIFI_CALLBACKS[1]
assert report(capture(WIFI_CALLBACKS_POWER), wifi_callbacks_power=True) == wifi_callbacks_power_good


def standby_run(*keys, meter=False):
    # An early Power wake can restart Wi-Fi before the next PID 1 feed.
    run = resume_run(*keys, each=True, meter=meter)
    for n in range(3):
        offset = n * 30
        at = run.index(ping(44 + n, 150 + offset))
        if n + 1 in keys:
            run[at:at + 2] = [sample(136.5 + offset, 16.5), RESTART[0], run[at], sample(150.25 + offset, 0.25)]
        else:
            run[at + 1:at + 1] = [sample(150.25 + offset, 0.25), sample(150.5 + offset, 0.5)]
    return run


overlap = standby_run(1)
early = dict(verify_ms=1500, reload_ms=0, guard_ms=250, radio_ms=3000, associate_ms=6200,
             ipv4_ms=5250, feed_ms=15500, headroom_s=43)
waited = dict(early, reload_ms=11000, feed_ms=12500, headroom_s=59, radio_ms=600,
              associate_ms=900, ipv4_ms=500)
standby = dict(active=True, associated=True, ipv4=True, power=True, cycles=[early, waited, waited])
observed_callbacks_power = with_callbacks(overlap)
assert report(capture(observed_callbacks_power), wifi_callbacks_power=True, standby=standby) == wifi_callbacks_power_good
reject(WIFI_CALLBACKS_POWER, wifi_callbacks_power=True, standby=standby)
reject(observed_callbacks_power, wifi_callbacks_power=True)
for bad in (dict(power=False), dict(unplugged=True), dict(cycles=[early]), dict(active=False)):
    reject(observed_callbacks_power, wifi_callbacks_power=True, standby=dict(standby, **bad))
callback_standby = dict(standby, power=False, cycles=[waited] * 3)
observed_callbacks = with_callbacks(standby_run())
assert report(capture(observed_callbacks), wifi_callbacks=True, standby=callback_standby) == wifi_callbacks_good
reject(WIFI_CALLBACKS, wifi_callbacks=True, standby=callback_standby)
reject(observed_callbacks, wifi_callbacks=True, standby=standby)
reject(observed_callbacks, wifi_callbacks=True, standby=dict(callback_standby, unplugged=True))
for n in range(3):
    rows = [waited] * 3
    rows[n] = dict(waited, headroom_s=40)
    reject(observed_callbacks, wifi_callbacks=True, standby=dict(callback_standby, cycles=rows))
    rows = standby["cycles"].copy()
    rows[n] = dict(rows[n], headroom_s=40)
    reject(observed_callbacks_power, wifi_callbacks_power=True, standby=dict(standby, cycles=rows))
assert report(capture(overlap), wifi_cycles_power=True, standby=standby) == wifi_cycles_power_good
reject(overlap, wifi_cycles_power=True)
reject(WIFI_RESUME_POWER, wifi_resume_power=True, standby=standby)
for bad in (dict(power=False), dict(active=False), dict(cycles=[early]), dict(cycles=[None] * 3)):
    reject(overlap, wifi_cycles_power=True, standby=dict(standby, **bad))
for bad in (dict(feed_ms=True), dict(extra=0), dict(headroom_s=42), dict(guard_ms=400),
            dict(feed_ms=15400), dict(feed_ms=37501), dict(feed_ms=100)):
    reject(overlap, wifi_cycles_power=True,
           standby=dict(standby, cycles=[dict(early, **bad), waited, waited]))
for missing in (sample(136.5, 16.5), sample(150.25, 0.25), ping(44, 150)):
    reject([s for s in overlap if s != missing], wifi_cycles_power=True, standby=standby)
reject([sample(136.5, 18.5) if s == sample(136.5, 16.5) else s for s in overlap],
       wifi_cycles_power=True, standby=dict(standby, cycles=[dict(early, headroom_s=41), waited, waited]))

# Every wake must have its own post-thaw samples, radio lifetime and
# matching timing row, including the transition to double-digit numbers.
endurance = idle_runs(rounds=30)
endurance[1] += " " + RESUME_FLAG + " " + WIFI_CYCLES_FLAG + " shiba.phosh_wifi_endurance=1 log_buf_len=1024K"
endurance[3:3] = radio(1)
allocation = "printk: log buffer data + meta data: 4194304 + 14680064 = 18874368 bytes"
detach = "shiba-tcpm 20-0025: fixed-sink TCPM registered after detach alert=0x0001"
usb = ["shiba-unplugged: " + event for event in (
    "dwc3 retained resume=0", "tcpm idle hold=1", "tcpm idle hold=0", "dwc3 retained resume=1")]


def unplugged_run(*keys, meter=False):
    run = standby_run(*keys, meter=meter)
    run[1] += " shiba.phosh_wifi_unplugged=1 log_buf_len=1024K"
    run.insert(2, allocation)
    run.insert(run.index("shiba wlan: activation complete") + 1, detach)
    for n in (1, 2, 3):
        start = run.index(f"{CYCLE}{n} begin")
        at = next(i for i in range(start, len(run)) if run[i].startswith(CL0 + "shiba-cl0: suspend ")) + 1
        run[at:at] = usb
    return run


unplugged = unplugged_run()
usb_report = dict(standby, power=False, unplugged=True, cycles=[waited] * 3)
usb_good = dict(wifi_cycles_good, unplugged=True)
assert report(capture(unplugged), wifi_unplugged=True, standby=usb_report) == usb_good
reject(unplugged, wifi_cycles=True, standby=usb_report)
reject(unplugged, wifi_unplugged=True)
reject(unplugged, wifi_unplugged=True, standby=dict(usb_report, unplugged=False))
reject(unplugged, wifi_unplugged=True, standby=dict(usb_report, power=True))
for event in [*usb, detach, allocation]:
    wrong = unplugged.copy()
    wrong.remove(event)
    reject(wrong, wifi_unplugged=True, standby=usb_report)
    reject(unplugged + [event], wifi_unplugged=True, standby=usb_report)
for event in (usb[1], detach):
    wrong = unplugged.copy()
    wrong.remove(event)
    wrong.append(event)
    reject(wrong, wifi_unplugged=True, standby=usb_report)
wrong = unplugged.copy()
at = wrong.index(usb[1])
wrong[at:at+2] = usb[2:0:-1]
reject(wrong, wifi_unplugged=True, standby=usb_report)

usb_callbacks = with_callbacks(unplugged, after=usb[1])
usb_callbacks_good = dict(wifi_callbacks_good, unplugged=True)
usb_profile = dict(wifi_callbacks_unplugged=True, standby=usb_report)
assert report(capture(usb_callbacks), **usb_profile) == usb_callbacks_good
usb_callbacks_power = with_callbacks(unplugged_run(1), after=usb[1])
usb_power_good = dict(wifi_callbacks_power_good, unplugged=True)
usb_power_report = dict(standby, unplugged=True)
usb_power_profile = dict(wifi_callbacks_unplugged_power=True, standby=usb_power_report)
assert usb_callbacks_power[1] == usb_callbacks[1]
assert report(capture(usb_callbacks_power), **usb_power_profile) == usb_power_good

# The longer wait borrows three seconds from the observation after device resume.
# The radio and watchdog timing outside each freeze stays the same.
meter_run = with_callbacks(unplugged_run(meter=True), after=usb[1])
meter_profile = dict(wifi_meter=True, standby=usb_report)
meter_good = dict(usb_callbacks_good, cycles=[])
for i, cycle in enumerate(usb_callbacks_good["cycles"]):
    start = meter_run.index(f"{CYCLE}{i + 1} begin")
    readings = {}
    for phase, event, ua in (("before", FREEZE[5], -123456), ("resume", DPM, 0), ("tail", FREEZE[8], 112233)):
        readings[phase] = dict(current_ua=ua, avg_ua=-100000, voltage_uv=4012000, elapsed_us=1234 + i)
        at = meter_run.index(event, start) + 1
        meter_run.insert(at, f"shiba-meter: phase={phase} current_ua={ua} avg_ua=-100000 "
                             f"voltage_uv=4012000 elapsed_us={1234 + i}")
    meter_good["cycles"].append(dict(cycle, dpm_power_returned_us=10200000 + i, cl0_resume_s=45,
                                     meter=readings))
assert report(capture(meter_run), **meter_profile) == meter_good
reject(meter_run, wifi_meter=True)
reject(meter_run, wifi_meter=True, **usb_profile)
reject(meter_run, **usb_profile)
reject(usb_callbacks, **meter_profile)
reject(usb_callbacks_power, **meter_profile)
reject(meter_run, wifi_meter=True, standby=usb_power_report)
reject(usb_callbacks + ["shiba-meter: failed"], **usb_profile)
# Keep the timer durations and watchdog readings internally consistent,
# but move CL0 resume too close to the first post-thaw sample.
wrong = meter_run.copy()
wrong[wrong.index(sample(134.25, 14.25))] = sample(134.875, 14.875)
reject(wrong, **meter_profile)
for event, boundary in ((usb[:2], FREEZE[5]), (usb[2:], FREEZE[6])):
    wrong = meter_run.copy()
    at = wrong.index(event[0])
    del wrong[at:at + 2]
    at = wrong.index(boundary)
    wrong[at:at] = event
    reject(wrong, **meter_profile)
for i, line in enumerate(meter_run):
    if line.startswith("shiba-meter:"):
        reject(meter_run[:i] + meter_run[i + 1:], **meter_profile)
        reject(meter_run[:i + 1] + meter_run[i:], **meter_profile)
        reject(meter_run[:i - 1] + [line, meter_run[i - 1]] + meter_run[i + 1:], **meter_profile)
for old, new in (("current_ua=-123456", "current_ua=-10000001"), ("current_ua=0", "current_ua=00"),
                 ("avg_ua=-100000", "avg_ua=10000001"), ("avg_ua=-100000", "avg_ua=-0"),
                 ("4012000", "2999999"), ("4012000", "4600001"), ("elapsed_us=1235", "elapsed_us=0"),
                 ("elapsed_us=1235", "elapsed_us=100001"), ("elapsed_us=1235", "elapsed_us=1235 extra"),
                 ("phase=resume", "phase=before"), ("phase=tail", "phase=resume"),
                 ("returned_us=10200001", "returned_us=9999999"), ("returned_us=10200001", "returned_us=10500000"),
                 ("fallback=1", "fallback=0")):
    altered = [line.replace(old, new) for line in meter_run]
    assert altered != meter_run
    reject(altered, **meter_profile)
for ua, uv, us, timer in ((-10000000, 3000000, 1, 10000000), (10000000, 4600000, 100000, 10499999)):
    valid = [line.replace("-123456", str(ua)).replace("4012000", str(uv))
             .replace("elapsed_us=1235", f"elapsed_us={us}").replace("returned_us=10200001", f"returned_us={timer}")
             for line in meter_run]
    cycle = report(capture(valid), **meter_profile)["cycles"][1]
    assert cycle["dpm_power_returned_us"] == timer
    assert cycle["meter"]["before"] == dict(current_ua=ua, avg_ua=-100000, voltage_uv=uv, elapsed_us=us)


def long_meter_run():
    # Keep the shorter meter test's radio lifetimes and readings. PID 1
    # reloads during task restart, before the first userspace read, then
    # after that read in consecutive rounds.
    run = meter_run[:meter_run.index(sample(123, 3))]
    for i in range(3):
        base = 120 + 50 * i
        start = meter_run.index(f"{CYCLE}{i + 1} begin")
        stop = meter_run.index(FREEZE[-1], start)
        if i:
            run.append(ping(43 + 2 * i, base))
        run.append(sample(base + 3, 3))
        reload = ping(44 + 2 * i, base + (28 if i < 2 else 29))
        for line in meter_run[start:stop + 1]:
            if "SHIBA_WDT_SAMPLE" in line:
                age = 3.25 if line == sample(123.25 + i * 30, 3.25) else 24.25
                line = sample(base + age, age)
            if "shiba-cl0: resume" in line:
                line = CL0 + "shiba-cl0: resume left=35"
            run.append(line.replace(f"returned_us={10200000 + i}", f"returned_us={19200000 + i}"))
            if line == FREEZE[10]:
                run.extend([sample(base + 27.5, 27.5), CL0 + "shiba-cl0: pre-thaw left=32"])
            if i == 0 and line == FREEZE[-3]:
                run.append(reload)
        if i == 1:
            run.append(reload)
        run.append(sample(base + 28.25, 0.25 if i < 2 else 28.25))
        if i == 2:
            run.append(reload)
        run.extend([sample(base + 29.75, 1.75 if i < 2 else 0.75), sample(base + 30, 2 if i < 2 else 1)])
        run.extend(RESTART + radio(i + 2))
    return run


meter_long = long_meter_run()
long_rows = [dict(early, feed_ms=1500, headroom_s=58 if i < 2 else 59) for i in range(3)]
meter_long_report = dict(usb_report, cycles=long_rows)
meter_long_profile = dict(wifi_meter_long=True, standby=meter_long_report)
meter_long_good = dict(meter_good, cycles=[
    dict(cycle, dpm_power_returned_us=19200000 + i, cl0_resume_s=35, cl0_pre_thaw_s=32, watchdog_sample_ms=24500,
         watchdog_after_s=59 if i < 2 else 31, pid1_reload_before_post=i < 2)
    for i, cycle in enumerate(meter_good["cycles"])])
assert report(capture(meter_long), **meter_long_profile) == meter_long_good
reject(meter_long, wifi_meter_long=True)
reject(meter_long, wifi_meter=True, **meter_long_profile)
reject(meter_long, **meter_profile)
reject(meter_run, **meter_long_profile)
reject(meter_long, wifi_meter_long=True, standby=dict(meter_long_report, power=True))
for timer in (18000000, 20499999):
    valid = [line.replace("returned_us=19200000", f"returned_us={timer}") for line in meter_long]
    assert report(capture(valid), **meter_long_profile)["cycles"][0]["dpm_power_returned_us"] == timer
valid = [sample(121.625, 1.625) if line == sample(123, 3) else line for line in meter_long]
assert report(capture(valid), **meter_long_profile)["cycles"][0]["watchdog_sample_ms"] == 25875
reject([sample(121.5, 1.5) if line == sample(123, 3) else line for line in meter_long], **meter_long_profile)
for original, bad in (("returned_us=19200000", "returned_us=17999999"),
                      ("returned_us=19200001", "returned_us=20500000"),
                      ("fallback=1 returned_us=19200002", "fallback=0 returned_us=19200002"),
                      ("pre-thaw left=32", "pre-thaw left=33"), ("pre-thaw left=32", "pre-thaw left=032"),
                      (sample(147.5, 27.5), sample(147.5, 27.5).replace("pid=539", "pid=540")),
                      (sample(144.25, 24.25), sample(144.25, 24.25).replace("pid=539", "pid=541")),
                      (ping(44, 148), ping(44, 148).replace("pid=1", "pid=2")),
                      (ping(46, 198), ping(47, 198)), (sample(148.25, 0.25), sample(148.25, 28.25)),
                      (sample(149.75, 1.75), sample(149.75, 26.25)),
                      (sample(248.25, 28.25), sample(248.25, 0.25))):
    altered = [line.replace(original, bad) for line in meter_long]
    assert altered != meter_long
    reject(altered, **meter_long_profile)
for i, line in enumerate(meter_long):
    if "shiba-cl0: pre-thaw " in line:
        reject(meter_long[:i] + meter_long[i + 1:], **meter_long_profile)
        reject(meter_long[:i + 1] + meter_long[i:], **meter_long_profile)
        reject(meter_long[:i] + ["intervening record"] + meter_long[i:], **meter_long_profile)
        reject(meter_long[:i - 1] + meter_long[i:], **meter_long_profile)
for event in (ping(44, 148), ping(46, 198), ping(48, 249),
              sample(148.25, 0.25), sample(198.25, 0.25), sample(248.25, 28.25)):
    reject([s for s in meter_long if s != event], **meter_long_profile)
wrong = meter_long.copy()
wrong.insert(wrong.index(sample(147.5, 27.5)), ping(44, 147))
reject(wrong, **meter_long_profile)
for before in ("OOM killer enabled.", "Restarting tasks: Starting"):
    wrong = meter_long.copy()
    wrong.remove(ping(44, 148))
    wrong.insert(wrong.index(before), ping(44, 148))
    reject(wrong, **meter_long_profile)
wrong = meter_long.copy()
wrong[wrong.index(sample(147.5, 27.5))] = sample(147.125, 27.125)
reject(wrong, **meter_long_profile)  # The three-second tail must finish before the checkpoint.
wrong = meter_long.copy()
at = wrong.index(sample(147.5, 27.5))
checkpoint = wrong[at:at + 2]
del wrong[at:at + 2]
wrong[at + 1:at + 1] = checkpoint
reject(wrong, **meter_long_profile)
for key, value in (("headroom_s", 57), ("feed_ms", 1501), ("reload_ms", 1), ("feed_ms", 2000)):
    rows = [dict(long_rows[0], **{key: value}), *long_rows[1:]]
    reject(meter_long, wifi_meter_long=True, standby=dict(meter_long_report, cycles=rows))


def tick_line(tickless, counts):
    return f"PM: shiba-dpm: tickless={int(tickless)} arch_timer_irqs=" + ",".join(map(str, counts))


def tick_run(tickless, rows):
    run = meter_long.copy()
    run[1] += " nohz=on" if tickless else " nohz=off"
    cycles = []
    for cycle, counts in zip(meter_long_good["cycles"], rows, strict=True):
        start = run.index(f"{CYCLE}{cycle['cycle']} begin")
        run.insert(run.index(CALLBACKS_REPORT, start), tick_line(tickless, counts))
        cycles.append(dict(cycle, dpm_tickless=tickless, dpm_arch_timer_irqs=counts))
    return run, dict(meter_long_good, cycles=cycles)


tickless_run, tickless_good = tick_run(True, [list(range(1, 10)), [0] * 8 + [1], [4800] * 9])
periodic_run, periodic_good = tick_run(False, [list(range(4795, 4804)), [4805] * 9, [4796] * 9])
tickless_profile = dict(wifi_tickless=True, standby=meter_long_report)
periodic_profile = dict(wifi_periodic=True, standby=meter_long_report)
domains_profile = dict(wifi_domains=True, standby=meter_long_report)
domains_run = tickless_run.copy()
domains_good = dict(tickless_good, cycles=[])
for cycle, masks in zip(tickless_good["cycles"], ([0, 1, 15, 128, 255], [255] * 5, [0] * 5), strict=True):
    start = domains_run.index(f"{CYCLE}{cycle['cycle']} begin")
    line = "PM: shiba-dpm: domains=" + ",".join(f"{mask:02x}" for mask in masks)
    domains_run.insert(domains_run.index(CALLBACKS_REPORT, start), line)
    domains_good["cycles"].append(dict(cycle, dpm_domains=masks))


def rail_run(source, rows, scales):
    run = domains_run.copy()
    expected = dict(domains_good, cycles=[])
    for cycle, sums in zip(domains_good["cycles"], rows, strict=True):
        start = run.index(f"{CYCLE}{cycle['cycle']} begin")
        line = f"PM: shiba-dpm: {source}_meter=20000000,2500," + ",".join(map(str, sums))
        run.insert(run.index(DPM, start), line)
        stats = dict(elapsed_us=20000000, count=2500)
        for total, (name, scale) in zip(sums, scales.items(), strict=True):
            stats[name] = dict(sum=total, average_mw=total * scale / (2500 << 30))
        expected["cycles"].append({**cycle, f"dpm_{source}_meter": stats})
    return run, expected


gpu_profile = dict(wifi_gpu_meter=True, standby=meter_long_report)
gpu_run, gpu_good = rail_run("gpu", ((0, 0, 1), (2500, 5000, 7500), (2**41 - 1, 1, 260)),
                             dict(g3d=14749200, g3d_l2=7374600, aoc=7374600))
main_profile = dict(wifi_main_meter=True, standby=meter_long_report)
main_run, main_good = rail_run("main", ((1, 0, 2, 0), (2500, 5000, 7500, 10000), (1, 2, 3, 2**41 - 1)),
                               dict(mif=7374600, cpucl0=14749200, vdd_int=22123801, cpucl0_m=7374600))
for run, profile, expected, option, opposite in (
        (tickless_run, tickless_profile, tickless_good, "nohz=on", "nohz=off"),
        (domains_run, domains_profile, domains_good, "nohz=on", "nohz=off"),
        (gpu_run, gpu_profile, gpu_good, "nohz=on", "nohz=off"),
        (main_run, main_profile, main_good, "nohz=on", "nohz=off"),
        (periodic_run, periodic_profile, periodic_good, "nohz=off", "nohz=on")):
    assert report(capture(run), **profile) == expected
    wrapped = [BANNER, meter_long[1] + " \\", "Kernel command line: " + option, *run[2:]]
    assert report(capture(wrapped), **profile) == expected
    reject(meter_long, **profile)
    reject(run, **meter_long_profile)
    reject([BANNER, meter_long[1], *run[2:]], **meter_long_profile)
    reject(run, wifi_meter_long=True, **profile)
    reject(run, **dict(profile, standby=None))
    reject(run, **dict(profile, standby=usb_power_report))
    for bad in ("", "nohz", opposite, option + " " + option, opposite + " " + option,
                option + " nohz=auto", "-- " + option):
        reject([BANNER, meter_long[1] + " " + bad, *run[2:]], **profile)
    for i, line in enumerate(run):
        if "arch_timer_irqs=" not in line:
            continue
        reject(run[:i] + run[i + 1:], **profile)
        reject(run[:i + 1] + run[i:], **profile)
        reject(run[:i] + [PRIVATE] + run[i:], **profile)
        reject(run[:i + 1] + [PRIVATE] + run[i + 1:], **profile)
        reject(run[:i] + [run[i + 1], line] + run[i + 2:], **profile)
        inverse = tick_line(option == "nohz=off", line.split("arch_timer_irqs=")[1].split(","))
        for bad in (line + " extra", line + ",0", line.rsplit(",", 1)[0],
                    line.replace("arch_timer_irqs=", "arch_timer_irqs=0"), inverse):
            reject(run[:i] + [bad] + run[i + 1:], **profile)
reject(tickless_run, **periodic_profile)
reject(periodic_run, **tickless_profile)
reject(tickless_run, wifi_periodic=True, **tickless_profile)
for run, profile in ((tickless_run, tickless_profile), (periodic_run, periodic_profile)):
    reject(run, **domains_profile)
    reject(domains_run, **profile)
    reject(domains_run, wifi_domains=True, **profile)
for i, line in enumerate(domains_run):
    if "shiba-dpm: domains=" not in line:
        continue
    prefix, suffix = domains_run[:i], domains_run[i + 1:]
    reject(prefix + suffix, **domains_profile)
    reject(prefix + [line, line] + suffix, **domains_profile)
    reject(prefix + [line, PRIVATE] + suffix, **domains_profile)
    reject(prefix + [suffix[0], line] + suffix[1:], **domains_profile)
    for bad in ("00,01,0f,80", "00,01,0f,80,ff,00", "0,01,0f,80,ff", "00,01,0F,80,ff",
                "00,01,0f,80,100", "00,01,gg,80,ff", "00,01,0f,80,ff ", "00,01,0f, 80,ff"):
        reject(prefix + ["PM: shiba-dpm: domains=" + bad] + suffix, **domains_profile)
reject(gpu_run, wifi_main_meter=True, **gpu_profile)
reject(main_run, wifi_gpu_meter=True, **main_profile)
for run, profile, marker, other, values, invalid in (
        (gpu_run, gpu_profile, "gpu_meter", main_run, "0,0,1", ("1,1,0", "0,1", "0,0,1,2", "00,0,1", "0,-1,1")),
        (main_run, main_profile, "main_meter", gpu_run, "1,0,2,0",
         ("0,1,1,1", "1,1,0,1", "1,0,2", "1,0,2,0,1", "1,00,2,0", "1,0,2,-1"))):
    reject(domains_run, **profile)
    reject(run, **domains_profile)
    reject(run, wifi_domains=True, **profile)
    reject(other, **profile)
    key = f"PM: shiba-dpm: {marker}="
    rows = [(i, line) for i, line in enumerate(run) if line.startswith(key)]
    for n, (i, line) in enumerate(rows):
        prefix, suffix = run[:i], run[i + 1:]
        for wrong in ([], [line, line], [line, PRIVATE], [other[i]], [line, other[i]]):
            reject(prefix + wrong + suffix, **profile)
        reject(prefix[:-1] + [line, prefix[-1]] + suffix, **profile)
        # A plausible 125 Hz count cannot rescue a window shorter than the three waits.
        waits_us = 205075 + 204050 + 19200000 + n
        for bad in (f"{waits_us - 1},2451", "16999999,2125", "23000001,2875", "20000001,2375",
                    "19999999,2625", "20000000,0", "20000000,02500"):
            reject(prefix + [key + bad + "," + values] + suffix, **profile)
        for bad in (*invalid, values + " "):
            reject(prefix + [key + "20000000,2500," + bad] + suffix, **profile)
        parts = values.split(",")
        for j in range(len(parts)):
            overflow = ",".join(parts[:j] + [str(2**41)] + parts[j + 1:])
            reject(prefix + [key + "20000000,2500," + overflow] + suffix, **profile)
        for us, count in ((waits_us, 2451), (23000000, 2875), (20000000, 2375), (20000000, 2625)):
            valid = prefix + [key + f"{us},{count},{values}"] + suffix
            assert report(capture(valid), **profile)
# Cycle 1 lasts exactly 19.2 s. Cycle 2 is one microsecond longer.
# Check both sides of the limits without rounding away that difference.
for counts in ([0] * 9, [4993] + [0] * 8, [4800] * 9, [4800] * 8 + [4801]):
    reject(tick_run(True, [counts, [1] * 9, [1] * 9])[0], **tickless_profile)
for counts in ([4992] + [0] * 8, [4800] * 8 + [4799]):
    valid, expected = tick_run(True, [counts, [4800] * 9, [1] * 9])
    assert report(capture(valid), **tickless_profile) == expected
for counts in ([4794] + [4800] * 8, [4800] * 8 + [4806]):
    reject(tick_run(False, [counts, [4800] * 9, [4800] * 9])[0], **periodic_profile)
reject(tick_run(False, [[4795] * 9] * 3)[0], **periodic_profile)

reject(usb_callbacks_power, wifi_callbacks_unplugged_power=True)
reject(usb_callbacks_power, wifi_callbacks_unplugged_power=True, wifi_callbacks_unplugged=True,
       standby=usb_power_report)
reject(usb_callbacks, wifi_callbacks_unplugged_power=True, standby=dict(usb_report, power=True))
reject(usb_callbacks_power, wifi_callbacks_unplugged=True, standby=dict(usb_power_report, power=False))
reject(unplugged_run(1), **usb_power_profile)
reject(observed_callbacks_power, **usb_power_profile)
for bad in (dict(unplugged=False), dict(power=False), dict(cycles=[early] * 2)):
    reject(usb_callbacks_power, wifi_callbacks_unplugged_power=True, standby=dict(usb_power_report, **bad))
split_command = [BANNER, unplugged[1] + " \\", "Kernel command line: " + CALLBACKS_FLAG]
assert report(capture(split_command + usb_callbacks[2:]), **usb_profile) == usb_callbacks_good
reject(usb_callbacks, wifi_callbacks_unplugged=True)
reject(usb_callbacks, wifi_unplugged=True, standby=usb_report)
reject(usb_callbacks, wifi_callbacks=True, standby=callback_standby)
reject(unplugged, **usb_profile)
reject(observed_callbacks, **usb_profile)
reject(with_callbacks(unplugged), **usb_profile)  # USI outside the TCPM hold
for bad in (dict(unplugged=False), dict(power=True), dict(cycles=[waited] * 2)):
    reject(usb_callbacks, wifi_callbacks_unplugged=True, standby=dict(usb_report, **bad))
for mode in ("wifi_callbacks", "wifi_callbacks_power", "wifi_unplugged", "wifi_endurance",
             "wifi_cycles", "wifi_cycles_power", "power_wake"):
    reject(usb_callbacks, **usb_profile, **{mode: True})
    reject(usb_callbacks_power, **usb_power_profile, **{mode: True})
for flag in (CALLBACKS_FLAG, "shiba.phosh_wifi_unplugged=1", WIFI_CYCLES_FLAG):
    for bad in ("", flag[:-1] + "0", flag + " " + flag):
        reject([BANNER, usb_callbacks[1].replace(flag, bad)] + usb_callbacks[2:], **usb_profile)
        reject([BANNER, usb_callbacks_power[1].replace(flag, bad)] + usb_callbacks_power[2:], **usb_power_profile)
for run, profile in ((usb_callbacks, usb_profile), (usb_callbacks_power, usb_power_profile)):
    for event in (allocation, detach, USI11, USI20):
        wrong = run.copy()
        wrong.remove(event)
        reject(wrong, **profile)
        reject(run + [event], **profile)
    for n in range(1, 4):
        start = run.index(f"{CYCLE}{n} begin")
        for event in usb:
            at = run.index(event, start)
            reject(run[:at] + run[at + 1:], **profile)
        wrong = run.copy()
        at = wrong.index(usb[1], start)
        wrong[at], wrong[at + 1] = wrong[at + 1], wrong[at]
        reject(wrong, **profile)

endurance.insert(2, allocation)
for n in range(30):
    at = endurance.index(ping(44 + n, 150 + n * 30)) + 1
    endurance[at:at] = [sample(150.25 + n * 30, 0.25), sample(150.5 + n * 30, 0.5)] + RESTART + radio(n + 2)
long_report = dict(standby, power=False, cycles=[waited] * 30)
long_good = report(capture(endurance), wifi_endurance=True, standby=long_report)
assert [c["cycle"] for c in long_good["cycles"]] == list(range(1, 31))
assert all(c["dpm_power_fallback"] for c in long_good["cycles"])
assert long_good["wifi_resume"] == dict(cold_starts=1, restarts=30, activations=31, country_checks=31,
                                        radio_releases=31, msi_restores=31, pme_acks=0,
                                        dma_maps=four_radios["dma_maps"] + list(range(12005, 12032)))
reject(endurance, wifi_cycles=True, standby=long_report)
reject(endurance, wifi_endurance=True)
for bad in (dict(power=True), dict(cycles=[waited] * 29), dict(cycles=[waited] * 31),
            dict(cycles=[waited] * 29 + [early])):
    reject(endurance, wifi_endurance=True, standby=dict(long_report, **bad))
# The next freeze begins 15.25 seconds after the post-thaw sample.
# Even a valid start and feed cannot put the rejoin past that boundary.
for phase in ("radio_ms", "associate_ms", "ipv4_ms"):
    late = dict(waited, **{phase: waited[phase] + 1000})
    reject(endurance, wifi_endurance=True,
           standby=dict(long_report, cycles=[waited] * 28 + [late, waited]))
for old, new in ((allocation, ""), ("4194304", "1048576"), (allocation, allocation + "\n" + allocation),
                 ("shiba.phosh_wifi_endurance=1", ""), ("idle cycle=10 ", "idle cycle=9 "),
                 ("radio cycle=31 ", "radio cycle=30 "), ("idle cycle=30 ", "idle cycle=030 ")):
    altered = [line.replace(old, new) for line in endurance]
    assert altered != endurance
    reject(altered, wifi_endurance=True, standby=long_report)
reject(endurance[:-1], wifi_endurance=True, standby=long_report)
reject(endurance + RESTART + radio(32), wifi_endurance=True, standby=long_report)
reject(WIFI_RESUME_POWER, wifi_resume_power=True, wifi_resume=True)
reject(WIFI_RESUME_POWER, wifi_resume_power=True, power_wake=True)
reject(WIFI_CYCLES, wifi_cycles=True, wifi_resume=True)
reject(WIFI_CYCLES_POWER, wifi_cycles_power=True, wifi_cycles=True)
reject(WIFI_CYCLES_POWER, wifi_cycles_power=True, power_wake=True)
for profile in ("callbacks", "callbacks_idle", "power_wake", "power_timeout", "idle_cycles", "wifi_resume",
                "wifi_resume_power", "wifi_cycles", "wifi_cycles_power", "wifi_endurance", "wifi_unplugged"):
    reject(WIFI_CALLBACKS, wifi_callbacks=True, **{profile: True})
    reject(WIFI_CALLBACKS_POWER, wifi_callbacks_power=True, **{profile: True})
reject(WIFI_CALLBACKS_POWER, wifi_callbacks=True, wifi_callbacks_power=True)
reject(WIFI_CALLBACKS_POWER, wifi_callbacks=True)
reject(WIFI_CALLBACKS, wifi_callbacks_power=True)
reject(WIFI_CALLBACKS, callbacks=True, wifi_cycles=True)
reject(WIFI_CALLBACKS_POWER, callbacks_idle=True, wifi_cycles_power=True)
reject(with_callbacks(WIFI_RESUME), callbacks=True, wifi_resume=True)
for flag in (CALLBACKS_FLAG, WIFI_CYCLES_FLAG, RESUME_FLAG, POWER_FLAG):
    for bad in ("", flag[:-1] + "0", flag + " " + flag):
        reject([BANNER, WIFI_CALLBACKS[1].replace(flag, bad)] + WIFI_CALLBACKS[2:], wifi_callbacks=True)
        reject([BANNER, WIFI_CALLBACKS_POWER[1].replace(flag, bad)] + WIFI_CALLBACKS_POWER[2:],
               wifi_callbacks_power=True)
for n in range(1, 4):
    reject(with_callbacks(resume_run(n, each=True)), wifi_callbacks=True)
    for run, profile in ((WIFI_CALLBACKS, dict(wifi_callbacks=True)), (meter_run, meter_profile),
                         (WIFI_CALLBACKS_POWER, dict(wifi_callbacks_power=True)),
                         (usb_callbacks, usb_profile), (usb_callbacks_power, usb_power_profile)):
        start = run.index(f"{CYCLE}{n} begin")
        end = run.index(FREEZE[-1], start)
        for event in (USI11, USI20, CALLBACKS_REPORT, CALLBACKS_DEVICES):
            at = run.index(event, start, end)
            reject(run[:at] + run[at + 1:], **profile)
            reject(run[:at + 1] + run[at:], **profile)
            moved = run.copy()
            moved.insert(end, moved.pop(at))
            reject(moved, **profile)
        at = run.index(CALLBACKS_DEVICES, start, end)
        reject(run[:at] + ["interrupted"] + run[at:], **profile)
        fallback = 0 if n == 1 and run in (WIFI_CALLBACKS_POWER, usb_callbacks_power) else 1
        for old, new in ((USI11, USI20), ("OPTION=00000001", "OPTION=00000002"), ("buses=4/4", "buses=4/3"),
                         ("suspend_noirq=6", "suspend_noirq=0"), ("resume_noirq=8", "resume_noirq=7"),
                         ("masked=13", "masked=14"),
                         (f"fallback={fallback} returned_us=", f"fallback={1 - fallback} returned_us=")):
            changed = run.copy()
            changed[start:end] = [s.replace(old, new) for s in changed[start:end]]
            assert changed != run
            reject(changed, **profile)
for keys in ((2,), (3,), (1, 2), (1, 3), (2, 3), (1, 2, 3)):
    reject(resume_run(*keys), wifi_resume_power=True)
    reject(resume_run(*keys), wifi_resume=True)
    reject(resume_run(*keys, each=True), wifi_cycles_power=True)
    reject(resume_run(*keys, each=True), wifi_cycles=True)
    reject(with_callbacks(resume_run(*keys, each=True)), wifi_callbacks_power=True)
    rows = [early if n in keys else waited for n in (1, 2, 3)]
    reject(with_callbacks(unplugged_run(*keys), after=usb[1]), wifi_callbacks_unplugged_power=True,
           standby=dict(usb_power_report, cycles=rows))
profiles = [({}, TEST), (dict(scsi=True), SCSI), (dict(prepare=True), PREPARE),
            (dict(devpm=True), DEVPM), (dict(late=True), LATE), (dict(noirq=True), NOIRQ),
            (dict(irq_timer=True), TIMED), (dict(idle_loop=True), LOOP),
            (dict(power_wake=True), POWER), (dict(power_timeout=True), TIMEOUT),
            (dict(idle_cycles=True), CYCLES), (dict(thaw_pcie=True), THAW), (dict(thaw_wifi=True), WIFI),
            (dict(wifi_resume=True), WIFI_RESUME), (dict(wifi_resume_power=True), WIFI_RESUME_POWER),
            (dict(wifi_cycles=True), WIFI_CYCLES), (dict(wifi_cycles_power=True), WIFI_CYCLES_POWER)]
for profile, run in profiles:
    reject([BANNER, run[1] + " " + CALLBACKS_FLAG] + run[2:], **profile)
    reject(run + [CALLBACKS_REPORT], **profile)
    reject(run + [USI11], **profile)
    reject(CALLBACKS, **profile)
    reject(run, callbacks=True)
    reject(CALLBACKS_IDLE, **profile)
    reject(run, callbacks_idle=True)
    reject(WIFI_CALLBACKS, **profile)
    reject(run, wifi_callbacks=True)
    reject(WIFI_CALLBACKS_POWER, **profile)
    reject(run, wifi_callbacks_power=True)
    for event in (*ACTIVATION, "DHD: starting firmware",
                  "shiba-wlan-host 13120000.pcie: radio cycle=1 irq=1 drained=1 restored=1"):
        reject(run + [event], **profile)
    for marker in PCIE + RESTART + [PME + "1"]:
        reject(run + [marker], **profile)
    for _, other in profiles:
        if other != run:
            reject(other, **profile)
            if other[:2] != run[:2]:  # Power and timer outcomes can share an image.
                reject(other[:2] + run[2:], **profile)
            reject(run[:2] + other[2:], **profile)
    for i in range(len(run)):
        reject(run[:i] + run[i + 1:], **profile)
        reject(run[:i + 1] + run[i:], **profile)
        # The first PID 1 reload can interleave with radio setup.
        if i and not (i == 3 and RESUME_FLAG in run[1].split()):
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
reject(CYCLES, idle_cycles=True, power_wake=True)
reject(CYCLES, idle_cycles=True, power_timeout=True)
for option in ("", "shiba.phosh_idle_cycles", "shiba.phosh_idle_cycles=0", CYCLES_FLAG + " " + CYCLES_FLAG):
    reject([BANNER, CYCLES[1].replace(CYCLES_FLAG, option)] + CYCLES[2:], idle_cycles=True)
reject(TIMEOUT[:2] + [CYCLE + "1 begin"] + TIMEOUT[2:], power_timeout=True)
starts = [CYCLES.index(f"{CYCLE}{i} begin") for i in range(1, 4)]
reject(CYCLES[:starts[2]], idle_cycles=True)
reject(CYCLES + CYCLES[starts[2]:], idle_cycles=True)
for start in starts:
    for value in ("0", "01", "4", "1 end", PRIVATE):
        reject(CYCLES[:start] + [CYCLE + value + " begin"] + CYCLES[start + 1:], idle_cycles=True)
    reject(CYCLES[:start + 1] + ["interrupt"] + CYCLES[start + 1:], idle_cycles=True)
for old, new in (("cycle=2", "cycle=1"), ("cycle=2", "cycle=3"),
                 ("7200001", "6999999"), ("irq=97", "irq=98"), ("fallback=1", "fallback=0"),
                 ("scsi=4098", "scsi=4097"), ("scsi=4098", "scsi=4096"), ("mgmt=20", "mgmt=19"),
                 ("uic=82", "uic=81"), ("tm=0", "tm=1"), ("frozen scsi=0", "frozen scsi=1")):
    changed = CYCLES.copy()
    middle = slice(starts[1], starts[2])
    changed[middle] = [line.replace(old, new) for line in changed[middle]]
    assert changed != CYCLES
    reject(changed, idle_cycles=True)
gap = CYCLES.index(ping(44, 150))
for fault in ("PM: error", "USB timeout", "reboot: Restarting system", "WARNING: CPU: 0",
              "watchdog stopped", BANNER, close, sample(149, 29).replace("valid=1", "valid=0")):
    reject(CYCLES[:gap] + [fault] + CYCLES[gap:], idle_cycles=True)
for bad in (ping(45, 150), ping(44, 120), ping(44, 150).replace("pid=1 ", "pid=2 ")):
    reject(CYCLES[:gap] + [bad] + CYCLES[gap + 1:], idle_cycles=True)
# A reused feed could otherwise appear to bracket both waits with consecutive sequences.
stale = [line.replace("sequence=45", "sequence=44").replace("sequence=46", "sequence=45")
         for line in CYCLES if line != ping(44, 150)]
reject(stale, idle_cycles=True)


# A later reload is also fine if the trace accounts for every intermediate feed.
def extra_reload(seq):
    tail = [line.replace("sequence=46", f"sequence={seq + 2}").replace("sequence=45", f"sequence={seq + 1}")
            for line in CYCLES[gap + 1:]]
    return CYCLES[:gap] + [ping(44, 145), ping(seq, 150)] + tail


assert report(capture(extra_reload(45)), idle_cycles=True) == cycles_good
reject(extra_reload(46), idle_cycles=True)
polled = CYCLES[:gap] + [sample(148, 28), ping(44, 150), sample(151, 1)] + CYCLES[gap + 1:]
exitrd = [close, ping(47, 211), "systemd-shutdown[1]: Using hardware watchdog",
          close, ping(48, 212), "reboot: Restarting system"]
assert report(capture(NORMAL + polled[:2] + feed + polled[2:] + exitrd + NORMAL),
              idle_cycles=True) == cycles_good
enumeration = ["pci_bus 0000:00: root bus resource [bus 00-01]", "pci 0000:01:00.0: enabling device"]
assert report(capture(NORMAL + THAW[:-4] + enumeration + THAW[-4:] + exitrd + NORMAL),
              thaw_pcie=True) == thaw_good
reject(THAW, thaw_pcie=True, idle_cycles=True)
for option in ("", "shiba.phosh_thaw_pcie", "shiba.phosh_thaw_pcie=0", THAW_FLAG + " " + THAW_FLAG):
    reject([BANNER, THAW[1].replace(THAW_FLAG, option)] + THAW[2:], thaw_pcie=True)
for old, new in (("471", "470"), ("60ffe000", PRIVATE), ("mapped=0", "mapped=1"),
                 ("restored=1", "restored=0"), ("domains=4", "domains=3"), ("masked=1", "masked=0"),
                 ("disabled", "enabled"), ("13120000.", "13120001.")):
    reject(THAW[:-5] + [line.replace(old, new) for line in PCIE], thaw_pcie=True)
for early in (starts[0], starts[2], len(CYCLES) - 1):
    reject(THAW[:early] + PCIE + THAW[early:-5], thaw_pcie=True)
for failure in ("PCI cleanup failed", "link cleanup failed", "link transition failed",
                "link training timeout", "shiba wlan: activation started", "USB error",
                "reboot: Restarting system", "WARNING: CPU: 0", ping(48, 211)):
    reject(THAW[:-3] + [failure] + THAW[-3:], thaw_pcie=True)
for failure in ("PCI cleanup failed", "link cleanup failed", "link transition failed",
                "PCI host cleanup failed before reboot", "channel 1 shutdown failed"):
    reject(THAW + [failure], thaw_pcie=True)
reject(THAW + PCIE, thaw_pcie=True)
reject(WIFI, thaw_wifi=True, thaw_pcie=True)
for option in ("", "shiba.phosh_thaw_wifi", "shiba.phosh_thaw_wifi=0", WIFI_FLAG + " " + WIFI_FLAG):
    reject([BANNER, WIFI[1].replace(WIFI_FLAG, option)] + WIFI[2:], thaw_wifi=True)
reject([BANNER, WIFI[1].replace(THAW_FLAG, "")] + WIFI[2:], thaw_wifi=True)
activate = WIFI.index(ACTIVATION[0])
reject(WIFI[:activate] + ACTIVATION + WIFI[activate:], thaw_wifi=True)
for failure in ("shiba wlan: country verification failed", "shiba wlan: activation failed",
                "pci 0000:01:00.0: Resources present before probing",
                "shiba wlan: radio released", "shiba wlan: preflight entering PCI setup",
                "shiba wlan: " + PRIVATE, "WLAN pinned until reboot: idle=0 drained=0 reset=0",
                "WLAN quarantined", "DMA mask restore failed", "station runtime restore failed",
                "link cleanup failed", "PCI host cleanup failed before reboot", "WLAN warning",
                "warning: Wi-Fi shutdown", "PCIe rollback failed"):
    reject(WIFI[:activate + 1] + [failure] + WIFI[activate + 1:], thaw_wifi=True)
    reject(WIFI + [failure], thaw_wifi=True)
for old, new in (("13120000", "13120001"), ("client accepted", "client rejected"),
                 ("shiba wlan:", "wlan:"), ("country verified", PRIVATE)):
    reject(WIFI[:activate] + [s.replace(old, new) for s in ACTIVATION] + WIFI[-2:], thaw_wifi=True)
normal_wifi = NORMAL[:2] + PCIE[1:3] + ACTIVATION[:1] + ACTIVATION[2:] + PCIE[-2:-1]
assert report(capture(normal_wifi + WIFI[:activate] + enumeration + WIFI[activate:] + exitrd + normal_wifi),
              thaw_wifi=True) == wifi_good
reject(WIFI_RESUME, wifi_resume=True, idle_cycles=True)
for flag in ("", "shiba.phosh_wifi_resume", "shiba.phosh_wifi_resume=0",
             RESUME_FLAG + " " + RESUME_FLAG, RESUME_FLAG + " " + THAW_FLAG, RESUME_FLAG + " " + WIFI_FLAG):
    reject([BANNER, CYCLES[1] + " " + flag] + WIFI_RESUME[2:], wifi_resume=True)
for old, new in (("irq=1", "irq=0"), ("drained=1", "drained=0"), ("restored=1", "restored=0"),
                 ("posted=79", "posted=80"), ("returned=52", "returned=052"), ("errors=0", "errors=1"),
                 ("mapped=2050", "mapped=2049"), ("mapped=2050", "mapped=2052"),
                 ("empty=1", "empty=4294967296"), ("tail=2", "tail=2049"),
                 ("posted=0", "posted=00"), ("reclaimed=0", "reclaimed=1"),
                 ("packets=-5", "packets=-0"), ("pool=1024", "pool=-1"), ("pending=0", "pending=1"),
                 ("refs=1", "refs=2"), ("tx_bytes=0", "tx_bytes=1"), ("bidir_bytes=0", "bidir_bytes=1"),
                 ("3456", "0"), ("unmaps=3456", "unmaps=3455"), ("8192", str(1 << 63)),
                 ("unmaps=8192", "unmaps=" + PRIVATE), ("sample=1", "sample=2"), ("4c1", "401"),
                 ("calibrated=1", "calibrated=0"), ("radio cycle=2", "radio cycle=1")):
    changed = [s.replace(old, new) for s in WIFI_RESUME]
    assert changed != WIFI_RESUME
    reject(changed, wifi_resume=True)
for n in (1, 2):
    release = WIFI_RESUME.index(radio(n)[-1]) - 2
    for extra in (PME + str(3 - n), PME + str(n) + " extra", "shiba wlan: radio release failed",
                  "station endpoint PME check failed", "USB timeout", "WLAN pinned until reboot"):
        reject(WIFI_RESUME[:release] + [extra] + WIFI_RESUME[release:], wifi_resume=True)
    ack = PME + str(n)
    reject(WIFI_RESUME[:release] + [ack, ack] + WIFI_RESUME[release:], wifi_resume=True)
    reject(WIFI_RESUME[:release + 1] + [ack] + WIFI_RESUME[release + 1:], wifi_resume=True)
with_pme = WIFI_RESUME.copy()
for n in (2, 1):
    with_pme.insert(with_pme.index(radio(n)[-1]) - 2, PME + str(n))
assert report(capture(normal_wifi + with_pme + exitrd + normal_wifi), wifi_resume=True) == dict(
    cycles_good, wifi_resume=dict(resume_good["wifi_resume"], pme_acks=2))
for old, new in (("posted=0 returned=0", "posted=123 returned=123"),
                 ("packets=-5 pool=1024", "packets=0 pool=0")):
    assert report(capture([s.replace(old, new) for s in WIFI_RESUME]), wifi_resume=True) == resume_good
first = WIFI_RESUME[:3]
second = RESTART + radio(2)
reject(first + CYCLES[3:starts[1]] + radio(1) + CYCLES[starts[1]:] + second, wifi_resume=True)
reject(first + radio(1) + CYCLES[3:-1] + second + CYCLES[-1:], wifi_resume=True)
for flag in ("", "shiba.phosh_wifi_cycles", "shiba.phosh_wifi_cycles=0", WIFI_CYCLES_FLAG + " " + WIFI_CYCLES_FLAG):
    reject([BANNER, WIFI_CYCLES[1].replace(WIFI_CYCLES_FLAG, flag)] + WIFI_CYCLES[2:], wifi_cycles=True)
reject([BANNER, WIFI_CYCLES[1].replace(RESUME_FLAG, "")] + WIFI_CYCLES[2:], wifi_cycles=True)
with_pme = WIFI_CYCLES.copy()
for number in (1, 2, 3, 4):
    stop = WIFI_CYCLES.index(radio(number)[-1])
    for old, new in (("drained=1", "drained=0"), (f"cycle={number}", f"cycle={number + 1}"),
                     ("unmaps=", "unmaps=0"), ("posted=79", "posted=78"), ("restored=1", "restored=0")):
        changed = WIFI_CYCLES.copy()
        block = slice(stop - len(radio(number)) + 1, stop + 1)
        changed[block] = [s.replace(old, new) for s in changed[block]]
        assert changed != WIFI_CYCLES
        reject(changed, wifi_cycles=True)
    with_pme.insert(with_pme.index(radio(number)[-1]) - 2, PME + str(number))
    reject(WIFI_CYCLES[:stop - 2] + [PME + str(number + 1)] + WIFI_CYCLES[stop - 2:], wifi_cycles=True)
    if number > 1:
        start = stop - len(radio(number)) - len(RESTART) + 1
        assert WIFI_CYCLES[start] == RESTART[0]
        # An intact restart cannot come before the PID 1 feed or inside a freeze.
        for early in (start - 1, start - 4):
            reject(WIFI_CYCLES[:early] + WIFI_CYCLES[start:stop + 1] + WIFI_CYCLES[early:start] +
                   WIFI_CYCLES[stop + 1:], wifi_cycles=True)
        reject(WIFI_CYCLES[:start] + ["USB timeout"] + WIFI_CYCLES[start:], wifi_cycles=True)
assert report(capture(normal_wifi + with_pme + exitrd + normal_wifi), wifi_cycles=True) == dict(
    cycles_good, wifi_resume=dict(four_radios, pme_acks=4))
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
for option in ("", "shiba.phosh_callbacks", "shiba.phosh_callbacks=0", CALLBACKS_FLAG + " " + CALLBACKS_FLAG):
    reject([BANNER, CALLBACKS[1].replace(CALLBACKS_FLAG, option)] + CALLBACKS[2:], callbacks=True)
for i, line in enumerate(CALLBACKS):
    reject(CALLBACKS[:i] + CALLBACKS[i + 1:], callbacks=True)
    reject(CALLBACKS[:i + 1] + CALLBACKS[i:], callbacks=True)
    if line in (USI11, USI20):
        for bad in (USI20 if line == USI11 else USI11, line.replace("CON=0", "CON=1"),
                    line.replace("00000001", "00000002"), line + " extra"):
            reject(CALLBACKS[:i] + [bad] + CALLBACKS[i + 1:], callbacks=True)
for old, new in (("pmu=1/1", "pmu=0/1"), ("i2c=1/1", "i2c=1/0"), ("usi=2", "usi=1"),
                 ("PM: shiba-callbacks:", "shiba-callbacks:"), ("usi=2", "usi=2 extra"),
                 (" buses=4/4", ""), ("buses=4/4", "buses=3/4"), ("buses=4/4", "buses=4/3"),
                 ("suspend_noirq=6", "suspend_noirq=0"), ("resume_noirq=8", "resume_noirq=7"),
                 ("suspend_noirq=6 resume_noirq=8", "suspend_noirq=2 resume_noirq=4"),
                 ("resume_noirq=8", "resume_noirq=08"), (CALLBACKS_DEVICES, DEVICES)):
    reject([s.replace(old, new) for s in CALLBACKS], callbacks=True)
at = CALLBACKS.index(CALLBACKS_DEVICES)
reject(CALLBACKS[:at] + ["interrupted"] + CALLBACKS[at:], callbacks=True)
for boundary in (SUSPEND, CALLBACKS_REPORT, FREEZE[-1]):
    moved = CALLBACKS.copy()
    moved.pop(moved.index(SUSPEND) + 1)
    moved.insert(moved.index(boundary), USI11)
    reject(moved, callbacks=True)
reject(CALLBACKS + [FREEZE[0]], callbacks=True)
reject(CALLBACKS + ["shiba-callbacks: rejected"], callbacks=True)
reject(CALLBACKS, callbacks=True, irq_timer=True)
reject(CALLBACKS, callbacks_idle=True)
reject(CALLBACKS_IDLE, callbacks=True)
for flag in (NOIRQ_FLAG, CALLBACKS_FLAG, TIMER_FLAG, IDLE_FLAG):
    for bad in ("", flag[:-1] + "0", flag + " " + flag):
        reject([BANNER, CALLBACKS_IDLE[1].replace(flag, bad)] + CALLBACKS_IDLE[2:], callbacks_idle=True)
for flag in (POWER_FLAG, CYCLES_FLAG, THAW_FLAG, WIFI_FLAG, RESUME_FLAG, WIFI_CYCLES_FLAG):
    reject([BANNER, CALLBACKS_IDLE[1] + " " + flag] + CALLBACKS_IDLE[2:], callbacks_idle=True)
for i, line in enumerate(CALLBACKS_IDLE):
    if line in (TIMER, IDLE, USI11, USI20, CALLBACKS_REPORT, CALLBACKS_DEVICES):
        reject(CALLBACKS_IDLE[:i] + CALLBACKS_IDLE[i + 1:], callbacks_idle=True)
        reject(CALLBACKS_IDLE[:i + 1] + CALLBACKS_IDLE[i:], callbacks_idle=True)
    if line in (IDLE, CALLBACKS_REPORT, CALLBACKS_DEVICES):
        reject(CALLBACKS_IDLE[:i - 1] + [line, CALLBACKS_IDLE[i - 1]] + CALLBACKS_IDLE[i + 1:],
               callbacks_idle=True)
at = CALLBACKS_IDLE.index(CALLBACKS_DEVICES)
reject(CALLBACKS_IDLE[:at] + ["interrupted"] + CALLBACKS_IDLE[at:], callbacks_idle=True)
for old, new in (("205000", "199999"), ("204050", "420000"), ("fallback=0", "fallback=1"),
                 ("still_masked=11", "still_masked=10"), ("buses=4/4", "buses=3/4"),
                 ("suspend_noirq=6", "suspend_noirq=0"), ("OPTION=00000001", "OPTION=00000002")):
    reject([s.replace(old, new) for s in CALLBACKS_IDLE], callbacks_idle=True)
# A callback trial with only the IRQ timer can be internally consistent but is not an allowed profile.
timer_only = [s.replace(IDLE_FLAG, "") for s in CALLBACKS_IDLE if s != IDLE]
reject(timer_only, callbacks=True, irq_timer=True)
reject(timer_only, callbacks_idle=True)
callbacks_power = with_callbacks(POWER)
reject(callbacks_power, callbacks_idle=True, power_wake=True)
reject(callbacks_power, callbacks_idle=True)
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
    result_path = Path(tmp) / "standby.json"
    result_path.write_text(json.dumps(standby))
    observe = ["--wifi-cycles-power", "--standby-report", str(result_path)]
    long_path = Path(tmp) / "long.json"
    long_path.write_text(json.dumps(long_report))
    unplugged_path = Path(tmp) / "unplugged.json"
    unplugged_path.write_text(json.dumps(usb_report))
    usb_args = ["--wifi-callbacks-unplugged", "--standby-report", str(unplugged_path)]
    meter_args = ["--wifi-meter", *usb_args[1:]]
    meter_long_path = Path(tmp) / "meter-long.json"
    meter_long_path.write_text(json.dumps(meter_long_report))
    meter_long_args = ["--wifi-meter-long", "--standby-report", str(meter_long_path)]
    tickless_args = ["--wifi-tickless", *meter_long_args[1:]]
    domains_args = ["--wifi-domains", *meter_long_args[1:]]
    gpu_args = ["--wifi-gpu-meter", *meter_long_args[1:]]
    main_args = ["--wifi-main-meter", *meter_long_args[1:]]
    periodic_args = ["--wifi-periodic", *meter_long_args[1:]]
    usb_power_path = Path(tmp) / "unplugged-power.json"
    usb_power_path.write_text(json.dumps(usb_power_report))
    usb_power_args = ["--wifi-callbacks-unplugged-power", "--standby-report", str(usb_power_path)]
    callback_path = Path(tmp) / "callbacks.json"
    callback_path.write_text(json.dumps(callback_standby))
    for raw, flags, expected in (
            (capture(WIFI_CALLBACKS), ["--wifi-callbacks"], wifi_callbacks_good),
            (capture(WIFI_CALLBACKS_POWER), ["--wifi-callbacks-power"], wifi_callbacks_power_good),
            (capture(observed_callbacks_power), ["--wifi-callbacks-power", "--standby-report", str(result_path)],
             wifi_callbacks_power_good),
            (capture(observed_callbacks_power), ["--wifi-callbacks-power", "--standby-report", str(callback_path)],
             None),
            (capture(WIFI_CALLBACKS_POWER), ["--wifi-callbacks", "--wifi-callbacks-power"], None),
            (capture(WIFI_CALLBACKS_POWER), ["--wifi-callbacks-p"], None),
            (capture(WIFI_CALLBACKS_POWER), ["--wifi-callbacks"], None),
            (capture(WIFI_CALLBACKS), ["--wifi-callbacks-power"], None),
            (capture(observed_callbacks), ["--wifi-callbacks", "--standby-report", str(callback_path)],
             wifi_callbacks_good),
            (capture(WIFI_CALLBACKS), ["--wifi-callbacks", "--wifi-cycles"], None),
            (capture(WIFI_CALLBACKS), ["--wifi-callbacks", "--callbacks"], None),
            (capture(WIFI_CALLBACKS), ["--wifi-callbacks", "--wifi-cycles-power"], None),
            (capture(WIFI_CALLBACKS), ["--wifi-call"], None),
            (capture(WIFI_CYCLES), ["--wifi-callbacks"], None),
            (capture(WIFI_CALLBACKS), ["--wifi-cycles"], None),
            (capture(unplugged), ["--wifi-unplugged", "--standby-report", str(unplugged_path)], usb_good),
            (capture(unplugged), ["--wifi-unplugged"], None),
            (capture(usb_callbacks), usb_args, usb_callbacks_good),
            (capture(meter_run), meter_args, meter_good),
            (capture(meter_long), meter_long_args, meter_long_good),
            (capture(tickless_run), tickless_args, tickless_good),
            (capture(domains_run), domains_args, domains_good),
            (capture(domains_run), ["--wifi-domains"], None),
            (capture(domains_run), [*domains_args, "--wifi-tickless"], None),
            (capture(domains_run), tickless_args, None),
            (capture(tickless_run), domains_args, None),
            (capture([s.replace("domains=", "domains=" + PRIVATE) for s in domains_run]), domains_args, None),
            (capture(gpu_run), gpu_args, gpu_good),
            (capture(gpu_run), ["--wifi-gpu-meter"], None),
            (capture(gpu_run), [*gpu_args, "--wifi-domains"], None),
            (capture(gpu_run), domains_args, None),
            (capture(domains_run), gpu_args, None),
            (capture([s.replace("gpu_meter=", "gpu_meter=" + PRIVATE) for s in gpu_run]), gpu_args, None),
            (capture(main_run), main_args, main_good),
            (capture(main_run), ["--wifi-main-meter"], None),
            (capture(main_run), [*main_args, "--wifi-domains"], None),
            (capture(main_run), [*main_args, "--wifi-gpu-meter"], None),
            (capture(main_run), gpu_args, None),
            (capture(gpu_run), main_args, None),
            (capture(main_run), domains_args, None),
            (capture(domains_run), main_args, None),
            (capture([s.replace("main_meter=", "main_meter=" + PRIVATE) for s in main_run]), main_args, None),
            (capture(periodic_run), periodic_args, periodic_good),
            (capture(tickless_run), periodic_args, None),
            (capture(periodic_run), tickless_args, None),
            (capture(periodic_run), [*periodic_args, "--wifi-tickless"], None),
            (capture(tickless_run), [*tickless_args, "--wifi-meter-long"], None),
            (capture(tickless_run), ["--wifi-tickless"], None),
            (capture(periodic_run), ["--wifi-periodic"], None),
            (capture([s.replace("arch_timer_irqs=", PRIVATE) for s in tickless_run]), tickless_args, None),
            (capture(meter_long), ["--wifi-meter-long"], None),
            (capture(meter_long), [*meter_long_args, "--wifi-meter"], None),
            (capture(meter_long), ["--wifi-meter-l", *meter_long_args[1:]], None),
            (capture(meter_long), meter_args, None),
            (capture(meter_run), meter_long_args, None),
            (capture([s.replace("pre-thaw left=32", PRIVATE) for s in meter_long]), meter_long_args, None),
            (capture(meter_run), ["--wifi-meter"], None),
            (capture(meter_run), ["--wifi-met", *usb_args[1:]], None),
            (capture(meter_run), [*meter_args, usb_args[0]], None),
            (capture(meter_run), usb_args, None),
            (capture(usb_callbacks), meter_args, None),
            (capture([s.replace("4012000", PRIVATE) for s in meter_run]), meter_args, None),
            (capture(usb_callbacks_power), usb_power_args, usb_power_good),
            (capture(usb_callbacks_power), usb_power_args[:1], None),
            (capture(usb_callbacks_power), [usb_power_args[0], *usb_args[1:]], None),
            (capture(usb_callbacks_power), [*usb_power_args, usb_args[0]], None),
            (capture(usb_callbacks_power), ["--wifi-callbacks-unplugged-p", *usb_power_args[1:]], None),
            (capture(usb_callbacks), ["--wifi-callbacks-unplugged"], None),
            (capture(usb_callbacks), usb_args + ["--wifi-callbacks-power"], None),
            (capture(usb_callbacks), usb_args + ["--wifi-unplugged"], None),
            (capture(usb_callbacks), ["--wifi-callbacks-u", *usb_args[1:]], None),
            (capture(unplugged), usb_args, None),
            (capture(endurance), ["--wifi-endurance", "--standby-report", str(long_path)], long_good),
            (capture(endurance), ["--wifi-endurance"], None),
            (capture(overlap), observe, wifi_cycles_power_good),
            (capture(WIFI_CYCLES_POWER), observe, None),
            (multi, [], good), (capture([PRIVATE] + TEST[:-1]), [], None),
            (capture([line.replace("valid=1", PRIVATE) for line in TEST]), [], None),
            (capture(SCSI), ["--scsi"], scsi_good), (capture(SCSI), ["--sc"], None),
            (capture(PREPARE), ["--prepare"], prepare_good),
            (capture(DEVPM), ["--devpm"], devpm_good),
            (capture(LATE), ["--late"], late_good),
            (capture(NOIRQ), ["--noirq"], noirq_good),
            (capture(CALLBACKS), ["--callbacks"], callbacks_good),
            (capture(CALLBACKS), ["--callbacks", "--noirq"], None),
            (capture(CALLBACKS), ["--call"], None),
            (capture(CALLBACKS), ["--noirq"], None),
            (capture(NOIRQ), ["--callbacks"], None),
            (capture([s.replace("usi=2", PRIVATE) for s in CALLBACKS]), ["--callbacks"], None),
            (capture(CALLBACKS_IDLE), ["--callbacks-idle"], callbacks_idle_good),
            (capture(CALLBACKS_IDLE), ["--callbacks-i"], None),
            (capture(CALLBACKS_IDLE), ["--callbacks", "--idle-loop"], None),
            (capture(CALLBACKS_IDLE), ["--callbacks-idle", "--power-wake"], None),
            (capture(CALLBACKS_IDLE), ["--callbacks"], None),
            (capture(CALLBACKS_IDLE), ["--idle-loop"], None),
            (capture(timer_only), ["--callbacks-idle"], None),
            (capture(TIMED), ["--irq-timer"], timer_good),
            (capture(LOOP), ["--idle-loop"], idle_good),
            (capture(POWER), ["--power-wake"], power_good),
            (capture(TIMEOUT), ["--power-timeout"], timeout_good),
            (capture(CYCLES), ["--idle-cycles"], cycles_good),
            (capture(THAW), ["--thaw-pcie"], thaw_good),
            (capture(WIFI), ["--thaw-wifi"], wifi_good),
            (capture(WIFI_RESUME), ["--wifi-resume"], resume_good),
            (capture(WIFI_CYCLES), ["--wifi-cycles"], wifi_cycles_good),
            (capture(WIFI_CYCLES_POWER), ["--wifi-cycles-power"], wifi_cycles_power_good),
            (capture(WIFI_CYCLES), ["--wifi-cycles-power"], None),
            (capture(WIFI_CYCLES_POWER), ["--wifi-cycles"], None),
            (capture(WIFI_CYCLES), ["--wifi-resume"], None),
            (capture(WIFI_CYCLES), ["--wifi-cyc"], None),
            (capture(WIFI_CYCLES_POWER), ["--wifi-cycles-p"], None),
            (capture(WIFI_CYCLES), ["--wifi-cycles", "--wifi-resume"], None),
            (capture(WIFI_CYCLES_POWER), ["--wifi-cycles", "--wifi-cycles-power"], None),
            (capture([s.replace("12000", PRIVATE) for s in WIFI_CYCLES]), ["--wifi-cycles"], None),
            (capture(WIFI_RESUME_POWER), ["--wifi-resume-power"], resume_power_good),
            (capture(WIFI_RESUME_POWER), ["--wifi-resume"], None),
            (capture(WIFI_RESUME), ["--wifi-resume-power"], None),
            (capture(WIFI_RESUME_POWER), ["--wifi-resume-p"], None),
            (capture(WIFI_RESUME_POWER), ["--wifi-resume", "--wifi-resume-power"], None),
            (capture([s.replace("3500000", PRIVATE) for s in WIFI_RESUME_POWER]), ["--wifi-resume-power"], None),
            (capture(WIFI_RESUME), ["--wifi-r"], None),
            (capture(WIFI_RESUME), ["--thaw-wifi", "--wifi-resume"], None),
            (capture([s.replace("3456", PRIVATE) for s in WIFI_RESUME]), ["--wifi-resume"], None),
            (capture(WIFI), ["--thaw-w"], None),
            (capture(WIFI), ["--thaw-wifi", "--thaw-pcie"], None),
            (capture([s.replace("country verified", PRIVATE) for s in WIFI]), ["--thaw-wifi"], None),
            (capture(THAW), ["--thaw-p"], None),
            (capture(THAW), ["--thaw-pcie", "--idle-cycles"], None),
            (capture([s.replace("60ffe000", PRIVATE) for s in THAW]), ["--thaw-pcie"], None),
            (capture(TIMEOUT), ["--idle-cycles"], None), (capture(CYCLES), ["--power-timeout"], None),
            (capture(CYCLES), ["--idle-cycles", "--power-timeout"], None),
            (capture(CYCLES), ["--idle-c"], None),
            (capture([s.replace("cycle=2", PRIVATE) for s in CYCLES]), ["--idle-cycles"], None),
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
