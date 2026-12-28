#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the two-stage Power wake profile using synthetic UART records."""
from pathlib import Path
import runpy


HERE = Path(__file__).resolve().parent
SERIAL = runpy.run_path(str(HERE / "ram-sleep.py"))
DRIVER = SERIAL["DRIVER"]
PROVIDERS = runpy.run_path(str(HERE.parent / "tools/shiba-ram-pins.py"))["providers"]()


def ticks(ms):
    return round(ms * 24576000 / (176 * 128 * 1000))


def trace(wait=32200, power=12345, timer=2000, extra=55, feeds=None, initial=65400,
          suspend_delay=0):
    lines = ["Linux version 7.3.11-shiba-ram-sleep20 test", "shiba-ram-init: start"]
    now, sequence = 3000, 0

    def ping(active):
        nonlocal sequence
        sequence += 1
        lines.append(DRIVER + f"SHIBA_WDT_PING_WRITE boottime_ns={now * 1000000 - 1000} "
                     f"sequence={sequence} pid=1 reload=65455 timeout=60 max_hw_ms=60000 "
                     f"min_hw_ms=0 active={active}")

    def sample(offset):
        count = initial - ticks(offset)
        left = count * 176 * 128 // 24576000
        lines.append(DRIVER + f"SHIBA_WDT_SAMPLE boottime_ns={(now + offset) * 1000000} "
                     f"pid=1 frequency=24576000 control=0001af39 count={count} timeleft={left} valid=1")
        return left

    ping(0)
    lines.append("shiba-ram-init: pins step=0 controllers=13 banks=56")
    for step, wake in enumerate((timer, power), 1):
        lines.append(f"shiba-ram-init: step={step} test=none")
        ping(1)
        before = sample(0)
        if step == 2:
            lines.append("shiba-ram-init: power ready")
        lines.append("PM: suspend entry (s2idle)")
        lines.append(f"shiba-cl0: suspend left={sample(20 + suspend_delay)}")
        for phase in ("suspend", "resume"):
            for device, banks in PROVIDERS.items():
                lines.append(f"samsung-pinctrl {device}: shiba-ram-pins: {phase} "
                             f"banks={len(banks)} pins={sum(banks.values())}")
        lines.append(f"shiba-cl0: resume left={sample(wake + 30 + suspend_delay)}")
        if step == 2:
            lines.append("shiba-ram-sleep: power irq=94 wake_irq=94 idle=1 fallback=0")
        duration = wake + suspend_delay + (extra if step == 2 else 55)
        lines += [f"shiba-ram-sleep: attempt={step} entered=1 elapsed_ms={wake} wakes={step}",
                  "PM: suspend exit", f"shiba-ram-init: step={step} elapsed_ms={duration}"]
        after = sample(duration)
        lines += [f"shiba-ram-init: watchdog step={step} before={before} after={after}",
                  f"shiba-ram-init: pins step={step} controllers=13 banks=56"]
        now += duration
        if step == 1:
            lines.append("shiba-ram-init: start ready")
            count = wait // 15000 if feeds is None else feeds
            for _ in range(count):
                now += 15000
                ping(1)
                sample(0)
            lines.append(f"shiba-ram-init: start released elapsed_ms={wait}")
            now += wait - count * 15000
    return lines + ["shiba-ram-init: power done irq=94 press=1 release=1",
                    "shiba-ram-init: result=pass", "reboot: Restarting system",
                    "Linux version 7.3.11-shiba-mobile-root1 test"]


def parse(lines):
    return SERIAL["report"]("\n".join(lines).encode(), "7.3.11")


def rejects(lines):
    try:
        parse(lines)
    except ValueError:
        return
    raise AssertionError("Accepted an invalid Power wake trace")


lines = trace()
assert parse(lines) == dict(stage_reloads=2, countdown_ticks=[ticks(2055), ticks(12400)],
                            controllers=13, banks=56, callback_pairs=26, timer_ms=[2000],
                            power_ms=12345, power_irq=94, wait_ms=32200, wait_reloads=2,
                            round_trip_ms=[2055, 12400], wakes=2)
assert parse(trace(wait=1, power=1, timer=1900))["wait_reloads"] == 0
assert parse(trace(wait=16999, feeds=0))["wait_reloads"] == 0
assert parse(trace(suspend_delay=4000))["wakes"] == 2  # 55 seconds left at suspend
rejects(trace(suspend_delay=5000))  # 54 seconds left, still above the resume minimum
assert parse(trace(wait=179999, power=21999, timer=2499, extra=3001))["wait_reloads"] == 11
for bad in (trace(wait=0), trace(wait=180000, feeds=11), trace(wait=179999, feeds=12),
            trace(wait=33000, feeds=1), trace(power=0), trace(power=22000), trace(timer=1899),
            trace(timer=2500), trace(power=21999, extra=3002), trace(initial=63000)):
    rejects(bad)
for i, line in enumerate(lines):
    rejects(lines[:i] + lines[i + 1:])
    rejects(lines[:i] + [line] + lines[i:])
for profile in (*range(1, 20), 21):
    version = "7.3.11" if profile >= 15 else "7.3.0-rc7"
    rejects([f"Linux version {version}-shiba-ram-sleep{profile} test"] + lines[1:])
rejects([lines[0].replace("7.3.11", "7.3.0-rc7")] + lines[1:])
for bad in ("shiba-ram-ufs: read", "shiba-ram-wlan: off", "WARNING: CPU: 0", "Kernel panic",
            "PM: suspend debug: Waiting for 5 second(s).", "gpio-keys gpio_keys: failed to wake"):
    rejects(lines[:9] + [bad] + lines[9:])
for old, new in (("test=none", "test=platform"), ("step=2 elapsed_ms=12400", "step=2 elapsed_ms=12800"),
                 ("wakes=2", "wakes=1"), ("entered=1", "entered=0"), ("idle=1", "idle=0"),
                 ("fallback=0", "fallback=1"), ("irq=94", "irq=0"), ("wake_irq=94", "wake_irq=93"),
                 ("power done irq=94", "power done irq=92"), ("press=1", "press=2"),
                 ("release=1", "release=0"), ("active=1", "active=0"), ("sequence=3", "sequence=4"),
                 ("pid=1", "pid=2"), ("valid=1", "valid=0"), ("banks=56", "banks=55"),
                 ("count=65400", "count=65390"), ("result=pass", "result=fail")):
    assert any(old in line for line in lines)
    rejects([line.replace(old, new) for line in lines])
for marker in ("start ready", "power ready", "power irq=", "power done"):
    i = next(i for i, line in enumerate(lines) if marker in line)
    rejects(lines[:i] + [lines[i + 1], lines[i]] + lines[i + 2:])
print("Passed Power wake timing, IRQ identity, watchdog, pinctrl and serial rejection checks.")
