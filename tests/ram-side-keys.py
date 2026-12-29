#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check the awake-only key profile using pipes and synthetic serial data."""
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCE = ROOT / "pkgs/kernel-ram-sleep"
PACKER = runpy.run_path(str(ROOT / "tools/shiba-ram-sleep.py"))
SERIAL = runpy.run_path(str(HERE / "ram-sleep.py"))
DRIVER = SERIAL["DRIVER"]


def ping(number, active):
    return (DRIVER + f"SHIBA_WDT_PING_WRITE boottime_ns=2999999000 sequence={number} pid=1 "
            f"reload=65455 timeout=60 max_hw_ms=60000 min_hw_ms=0 active={active}")


def sample(ns, ticks):
    return (DRIVER + f"SHIBA_WDT_SAMPLE boottime_ns={ns} pid=1 frequency=24576000 "
            f"control=0001af39 count={ticks} timeleft={ticks * 176 * 128 // 24576000} valid=1")


def rejects(function, *args, **flags):
    try:
        function(*args, **flags)
    except ValueError:
        return
    raise AssertionError("Unexpected acceptance")


def check_trace(elapsed, waits=0):
    drop = round(elapsed * 24576000 / (176 * 128 * 1000))
    lines = ["Linux version 7.3.11-shiba-ram-sleep19 test", "shiba-ram-init: start", ping(1, 0),
             "shiba-ram-init: pins step=0 controllers=13 banks=56", "shiba-ram-init: keys ready"]
    for i in range(waits + 1):
        start = (3 + 15 * i) * 1_000_000_000
        lines += [ping(i + 2, 1), sample(start, 65400)]
    for key in (115, 114, 116):
        for value in (1, 0):
            lines.append(f"shiba-ram-init: key code={key} value={value}")
    lines += [sample(start + elapsed * 1_000_000, 65400 - drop),
              "shiba-ram-init: pins step=1 controllers=13 banks=56",
              f"shiba-ram-init: keys done elapsed_ms={elapsed} wakes=0",
              "shiba-ram-init: result=pass", "reboot: Restarting system",
              "Linux version 7.3.11-shiba-mobile-root1 test"]

    def parse(records):
        return SERIAL["report"]("\n".join(records).encode(), "7.3.11")

    assert parse(lines) == dict(keys=3, elapsed_ms=elapsed, wakes=0, countdown_ticks=drop)
    switch = "WARNING: 'bootconfig' found on the kernel command line but CONFIG_BOOT_CONFIG is not set."
    assert parse(lines[:1] + [switch] + lines[1:]) == parse(lines)
    rejects(parse, lines[:1] + [switch + " extra"] + lines[1:])
    for i, line in enumerate(lines):
        rejects(parse, lines[:i] + lines[i + 1:])
        rejects(parse, lines[:i] + [line] + lines[i:])
    for bad in ("PM: suspend entry (s2idle)", "shiba-ram-sleep: attempt=1",
                "shiba-ram-ufs: read", "BUG: example", "Kernel panic", "WARNING: CPU: 0",
                "gpio-keys gpio_keys: failed to shutdown", "shiba-cl0: suspend left=59"):
        rejects(parse, lines[:9] + [bad] + lines[9:])
    for old, new in (("wakes=0", "wakes=1"), ("value=1", "value=0"), ("code=115", "code=116"),
                     ("active=1", "active=0"), ("sequence=2", "sequence=4"), ("valid=1", "valid=0"),
                     ("banks=56", "banks=55"), ("result=pass", "result=fail"),
                     (f"elapsed_ms={elapsed}", "elapsed_ms=30000"), ("sleep19", "sleep18")):
        rejects(parse, [line.replace(old, new) for line in lines])


def check_packer(work):
    image = work / "arch/arm64/boot/Image"
    image.parent.mkdir(parents=True)
    image.touch()
    config = work / ".config"
    config.write_text("")
    verify = PACKER["verify"]
    rejects(verify, work, work / "init", side_keys=True)
    prefix = ("INHERITED_CLOCKS", "RAM_S2IDLE_TEST", "RAM_S2IDLE_SUPPORTED",
              "WDT_CORE_HANDOFF", "WDT_DIAGNOSTICS", "RAM_SIDE_KEYS")
    settings = "".join(f"CONFIG_SHIBA_{name}=y\n" for name in prefix)
    config.write_text(settings)
    rejects(verify, work, work / "init")
    for flag in ("ufs", "wlan_stop", "device_sleep", "radio", "wlan_attach", "interleave"):
        rejects(verify, work, work / "init", side_keys=True, **{flag: True})
    for bad in ("SHIBA_USB_HANDOFF", "BLOCK", "REGULATOR", "PCI", "NET", "GPIO_CDEV",
                "GPIO_SYSFS", "USB_SUPPORT"):
        config.write_text(settings + f"CONFIG_{bad}=y\n")
        rejects(verify, work, work / "init", side_keys=True)
    base = (True, True, False, False, False, False, False)
    assert PACKER["profile_version"](*base) == 3
    assert PACKER["profile_version"](*base, side_keys=True) == 19
    assert PACKER["profile_version"](*base, power_wake=True) == 20
    storage = (True, True, True, True, True, False, False)
    assert PACKER["profile_version"](*storage, power_wake=True) == 21
    assert PACKER["profile_version"](*storage, power_wake=True, display=True) == 22
    rejects(PACKER["profile_version"], *storage, display=True)
    rejects(PACKER["profile_version"], *base, power_wake=True, display=True)
    rejects(PACKER["profile_version"], *storage, power_wake=True, display=True, radio=True)
    rejects(PACKER["profile_version"], *storage, side_keys=True)
    rejects(PACKER["profile_version"], *storage, power_wake=True, radio=True)
    rejects(PACKER["profile_version"], True, True, True, True, False, False, False,
            power_wake=True)
    rejects(PACKER["profile_version"], *base, side_keys=True, radio=True)
    rejects(PACKER["profile_version"], *base, power_wake=True, radio=True)
    config.write_text(settings)
    rejects(verify, work, work / "init", power_wake=True)
    config.write_text(settings + "CONFIG_SHIBA_RAM_KEY_WAKE=y\n")
    rejects(verify, work, work / "init", side_keys=True)
    rejects(verify, work, work / "init", power_wake=True, device_sleep=True)
    storage_config = config.read_text() + "".join(f"CONFIG_SHIBA_{name}=y\n" for name in (
        "RAM_UFS_TEST", "RAM_UFS_SUPPORTED", "UFS_HANDOFF", "RAM_UFS_HIBERN8",
        "RAM_UFS_DEVICE_SLEEP"))
    for bad in ("PCI", "NET", "USB_SUPPORT", "GPIO_CDEV", "GPIO_SYSFS", "SHIBA_USB_HANDOFF"):
        config.write_text(storage_config + f"CONFIG_{bad}=y\n")
        rejects(verify, work, work / "init", power_wake=True, device_sleep=True)
    config.write_text(storage_config)
    rejects(verify, work, work / "init", power_wake=True)
    rejects(verify, work, work / "init", power_wake=True, device_sleep=True, wlan_stop=True)
    rejects(verify, work, work / "init", power_wake=True, device_sleep=True, display=True)
    panel = storage_config + "".join(f"CONFIG_SHIBA_{key}=y\n" for key in
                                     ("RAM_DISPLAY", "DISPLAY_HANDOFF_PROBE",
                                      "DISPLAY_TRIGGER_UNMASK", "STOCK_SIMPLEFB", "DSIM_BRIGHTNESS"))
    panel += "CONFIG_I2C=y\nCONFIG_I2C_BOARDINFO=y\n"
    config.write_text(panel)
    rejects(verify, work, work / "init", power_wake=True, device_sleep=True)
    for bad in ("FRAMEBUFFER_CONSOLE", "I2C_CHARDEV", "I2C_SHIBA_ACPM", "SPI", "DRM_CLIENT_LOG"):
        config.write_text(panel + f"CONFIG_{bad}=y\n")
        rejects(verify, work, work / "init", power_wake=True, device_sleep=True, display=True)


with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    pins = ROOT / "tools/shiba-ram-pins.py"
    (work / "pin-map.inc").write_bytes(subprocess.check_output([sys.executable, "-IB", pins]))
    flags = ["cc", "-Os", "-Wall", "-Wextra", "-Werror", "-I", SOURCE, "-I", work]
    subprocess.run(flags + ["-fsanitize=undefined", "-fno-sanitize-recover=all",
                            HERE / "ram-side-keys.c", "-o", work / "check"], check=True)
    subprocess.run([work / "check", work / "wakeup"], stdout=subprocess.DEVNULL, check=True, timeout=5)
    subprocess.run(flags + ["-DSHIBA_RAM_KEY_WAKE", "-fsanitize=undefined",
                            "-fno-sanitize-recover=all", HERE / "ram-side-keys.c",
                            "-o", work / "power"], check=True)
    subprocess.run([work / "power"], check=True, timeout=5)
    subprocess.run(flags + ["-fsanitize=undefined", "-fno-sanitize-recover=all",
                            HERE / "ram-display.c", "-o", work / "display"], check=True)
    frames = subprocess.run([work / "display"], check=True, capture_output=True,
                            text=True, timeout=5)
    assert frames.stderr.splitlines() == [
        f"<5>shiba-ram-init: display step={step} dbv=1432 frame={color}"
        for step, color in enumerate(("blue", "blue", "green"))]
    for keys in (True, False):
        profile = ["-DSHIBA_CORE_WATCHDOG", "-DSHIBA_PINCTRL"]
        if keys:
            profile.append("-DSHIBA_RAM_SIDE_KEYS")
        subprocess.run(flags + profile + [SOURCE / "init.c", "-o", work / "init"], check=True)
        data = (work / "init").read_bytes()
        assert (b"shiba-ram-init: keys ready" in data) == keys
        assert (b"/sys/power/state\0" in data) != keys
        assert (b"/sys/power/pm_async\0" in data) != keys
    profile = ["-DSHIBA_CORE_WATCHDOG", "-DSHIBA_PINCTRL", "-DSHIBA_RAM_SIDE_KEYS",
               "-DSHIBA_RAM_KEY_WAKE", "-DSHIBA_UFS", "-DSHIBA_UFS_HIBERN8",
               "-DSHIBA_UFS_DEVICE_SLEEP", "-D_GNU_SOURCE"]
    subprocess.run(flags + profile + [SOURCE / "init.c", "-o", work / "init"], check=True)
    data = (work / "init").read_bytes()
    for text in (b"power ready", b"shiba-ram-init: ufs step=", b"/shiba_h8_cycles",
                 b"/attributes/current_power_mode", b"/sys/power/pm_wakeup_irq"):
        assert text in data, text
    for missing in ("-DSHIBA_RAM_KEY_WAKE", "-DSHIBA_UFS_HIBERN8", "-DSHIBA_UFS_DEVICE_SLEEP"):
        bad = [flag for flag in profile if flag != missing]
        result = subprocess.run(flags + bad + ["-fsyntax-only", SOURCE / "init.c"],
                                capture_output=True)
        assert result.returncode and b"RAM side keys with UFS require" in result.stderr
    check_packer(work)

for duration in (5000, 29999):
    check_trace(duration)
    check_trace(duration, 11)
print("Passed key transitions, wake policy, framebuffer, profile isolation and serial rejection checks.")
