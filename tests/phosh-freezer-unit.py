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


def sample(sec, age):
    count = 65455 - round(age * 24576000 / (176 * 128))
    return (CL0 + f"SHIBA_WDT_SAMPLE boottime_ns={sec * 10**9} pid=539 frequency=24576000 "
            f"control=0001af39 count={count} timeleft={count * 176 * 128 // 24576000} valid=1")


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


def capture(lines):
    return ("\n".join(lines) + "\n").encode()


def reject(lines, *, scsi=False):
    try:
        report(capture(lines), scsi=scsi)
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
reject(SCSI)
reject(TEST, scsi=True)
for scsi, run in ((False, TEST), (True, SCSI)):
    reject(SCSI[:2] + TEST[2:], scsi=scsi)
    reject(TEST[:2] + SCSI[2:], scsi=scsi)
    for i in range(len(run)):
        reject(run[:i] + run[i + 1:], scsi=scsi)
        reject(run[:i + 1] + run[i:], scsi=scsi)
        if i:
            reject(run[:i - 1] + [run[i], run[i - 1]] + run[i + 1:], scsi=scsi)
for bad in ("shiba.phosh_scsi=0", SCSI_FLAG + " " + SCSI_FLAG, SCSI_FLAG + "0", "shiba.phosh_scsi"):
    reject([BANNER, CMD + " " + bad] + SCSI[2:], scsi=True)
    reject([BANNER, CMD + " " + bad] + TEST[2:])
reject([BANNER, "Kernel command line: " + SCSI_FLAG] + TEST[:2] + SCSI[2:], scsi=True)
for field in BUS.split()[3:]:
    reject([line.replace(field, field[:-1] + "0") if line == BUS else line for line in SCSI], scsi=True)
at = SCSI.index(BUS) + 1
reject(SCSI[:at] + ["interrupted"] + SCSI[at:], scsi=True)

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
            (capture(SCSI), [], None), (capture(TEST), ["--scsi"], None)):
        path.write_bytes(raw)
        proc = subprocess.run([sys.executable, "-IB", CLI, *flags, path], capture_output=True, check=False)
        assert PRIVATE.encode() not in proc.stdout + proc.stderr
        assert proc.returncode == (0 if expected else 2)
        if expected:
            assert json.loads(proc.stdout) == expected
print("Phosh freezer UART replay tests passed")
