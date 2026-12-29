#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise Power wake, UFS, display, SPI and ACPM checks with synthetic UART records."""
from pathlib import Path
import runpy


HERE = Path(__file__).resolve().parent
SERIAL = runpy.run_path(str(HERE / "ram-sleep.py"))
DRIVER = SERIAL["DRIVER"]
PROVIDERS = runpy.run_path(str(HERE.parent / "tools/shiba-ram-pins.py"))["providers"]()


def ticks(ms):
    return round(ms * 24576000 / (176 * 128 * 1000))


def trace(wait=32200, power=12345, timer=2000, extra=55, feeds=None, initial=65400,
          suspend_delay=0, ufs=False, dbv=None, second_timer=None, acpm_read=False,
          input_power=False, start_ms=3000, post_usb_ms=None):
    spi_host = second_timer is not None or input_power
    power_wake = second_timer is None
    profile = 24 if acpm_read else 23 if spi_host else 22 if dbv is not None else 21 if ufs else 20
    ufs = profile >= 21
    lines = [f"Linux version 7.3.11-shiba-ram-sleep{profile} test"]
    if dbv is not None:
        lines.append("shiba-stock-simplefb: excluded 10371072 bytes at 0xfac00000 from the linear map")
    if spi_host:
        usi = "exynos-usi 111d00c0.usi: adapter-only USI CON=00000000 OPTION=00000001 preserved"
        lines += ["shiba-spi-adapter: USI2_HSI0 topology installed with inherited SPI20 pad mux",
                  "shiba-peric1-inherited 26040000.clock-controller: inherited USI11 clocks: "
                  "ipclk=399360000 pclk=66624000; lookup/enable passed; no clock writes", usi]
    if ufs:
        lines += ["shiba-ram-ufs: gph5-1 mux=1->2", "shiba-ram-ufs: gph5-0 mux=1->2",
                  "shiba-ram-ufs: gpp0-1 enable=0->1"]
        lines += [f"sd 0:0:0:{lun}: [sd{letter}] Shiba first-probe read-only policy"
                  for letter, lun in zip("abcd", (3, 0, 2, 1))]
    if dbv is not None:
        lines += ["shiba-display-probe: trigger unmasked: 00003070 -> 00003061",
                  "simple-framebuffer simple-framebuffer: [drm] fb0: simpledrmdrmfb frame buffer device",
                  f"shiba-dsim-brightness: shoreline backlight inherited DBV {dbv}"]
    if acpm_read:
        prefix = "exynos-acpm-protocol 15110000.acpm_ipc: "
        lines.append(prefix + "shmem: num_chans=16 chans_off=0x9224 sram=360448 headroom=2")
        for i in range(16):
            descriptor = ("res=00000004 00000008 00000001 rx=246504/246508/246512 "
                          "tx=246408/246412/246416 qlen=5 mlen=16 res2=00000002 a5100000 poll=1"
                          if i == 2 else
                          "res=00000000 00000000 00000000 rx=0/0/0 tx=0/0/0 "
                          "qlen=0 mlen=0 res2=00000000 00000000 poll=0")
            lines.append(prefix + f"chan{i}: id={i} " + descriptor)
    lines.append("shiba-ram-init: start")
    now, sequence = start_ms, 0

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

    def inventory(step):
        lines.append(f"shiba-ram-init: pins step={step} controllers=13 banks=56")
        if ufs:
            lines.extend([f"shiba-ram-init: h8 step={step} cycles={step}",
                          f"shiba-ram-init: power step={step} mode=0x11",
                          f"shiba-ram-init: ufs step={step} disks=4 ro=4 read=4096"])
        if dbv is not None:
            frame = "green" if step == 2 else "blue"
            lines.append(f"shiba-ram-init: display step={step} dbv={dbv} frame={frame}")
        if power_wake and step == 2:
            lines.append("shiba-ram-init: power done irq=94 press=1 release=1")
        if spi_host:
            lines.append(f"shiba-ram-init: spi step={step} hosts=1 devices=0")
        if input_power:
            lines.append(f"shiba-ram-acpm: touch step={step} ldo4=0xfc ldo25=0xec")
            lines.append(f"shiba-ram-init: acpm step={step} id=match rails=match provider=2")
        elif acpm_read:
            lines.append(f"shiba-ram-init: acpm step={step} id=match")

    ping(0)
    inventory(0)
    for step, wake in enumerate((timer, power if power_wake else second_timer), 1):
        lines.append(f"shiba-ram-init: step={step} test=none")
        ping(1)
        before = sample(0)
        if step == 2 and power_wake:
            lines.append("shiba-ram-init: power ready")
        lines.append("PM: suspend entry (s2idle)")
        if dbv is not None:
            lines.append("shiba-ram-sleep: display blank dbv=0")
        if spi_host:
            lines.append("shiba-ram-spi: host suspended")
        if ufs:
            lines += ["shiba-ram-ufs: device suspend active and idle",
                      f"shiba-ram-ufs: device sleep cycle={step} ssu=0x20",
                      "shiba-ram-ufs: host suspend sleep and idle",
                      f"shiba-ram-h8: enter cycle={step} irq=0x40"]
        lines.append(f"shiba-cl0: suspend left={sample(20 + suspend_delay)}")
        for phase in ("suspend", "resume"):
            if spi_host and phase == "resume":
                lines.append(usi)
            for device, banks in PROVIDERS.items():
                lines.append(f"samsung-pinctrl {device}: shiba-ram-pins: {phase} "
                             f"banks={len(banks)} pins={sum(banks.values())}")
        lines.append(f"shiba-cl0: resume left={sample(wake + 30 + suspend_delay)}")
        if ufs:
            lines += [f"shiba-ram-h8: exit cycle={step} irq=0x20",
                      "shiba-ram-ufs: host resume sleep and idle",
                      f"shiba-ram-ufs: device active cycle={step} ssu=0x10",
                      "shiba-ram-ufs: device resume active and idle"]
        if spi_host:
            lines.append("shiba-ram-spi: host resumed")
        if dbv is not None:
            lines.append(f"shiba-ram-sleep: display restore dbv={dbv}")
        if step == 2 and power_wake:
            lines.append("shiba-ram-sleep: power irq=94 wake_irq=94 idle=1 fallback=0")
        duration = wake + suspend_delay + (extra if step == 2 else 55)
        lines += [f"shiba-ram-sleep: attempt={step} entered=1 elapsed_ms={wake} wakes={step}",
                  "PM: suspend exit", f"shiba-ram-init: step={step} elapsed_ms={duration}"]
        after = sample(duration)
        lines.append(f"shiba-ram-init: watchdog step={step} before={before} after={after}")
        inventory(step)
        if step == 1 and post_usb_ms is not None:
            # Profile 42 takes another sample after the USB link returns.
            sample(duration + post_usb_ms)
            now += post_usb_ms
        now += duration
        if step == 1 and power_wake:
            lines.append("shiba-ram-init: start ready")
            count = wait // 15000 if feeds is None else feeds
            for _ in range(count):
                now += 15000
                ping(1)
                sample(0)
            lines.append(f"shiba-ram-init: start released elapsed_ms={wait}")
            now += wait - count * 15000
    return lines + ["shiba-ram-init: result=pass", "reboot: Restarting system",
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
for profile in (*range(1, 20), *range(21, 36)):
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
storage = trace(ufs=True)
assert parse(storage) == dict(parse(lines), ufs_disks_ro=4, ufs_reads=3, ufs_pm_cycles=2,
                              hibern8_cycles=2, device_sleep_cycles=2, active_mode_reads=3)
for i, line in enumerate(storage):
    rejects(storage[:i] + storage[i + 1:])
    if "gpp0-1" not in line:  # An already high VCC can be enabled again.
        rejects(storage[:i] + [line] + storage[i:])
for old, new in (("sleep21", "sleep20"), ("7.3.11-shiba-ram", "7.3.0-rc7-shiba-ram"),
                 ("sd 0:0:0:0:", "sd 0:0:0:3:"), ("gph5-0 mux=1->2", "gph5-0 mux=1->1"),
                 ("enable=0->1", "enable=0->0"), ("ssu=0x20", "ssu=0x10"),
                 ("exit cycle=2 irq=0x20", "exit cycle=2 irq=0x40"),
                 ("step=1 cycles=1", "step=1 cycles=0"), ("step=2 cycles=2", "step=2 cycles=1"),
                 ("step=2 mode=0x11", "step=2 mode=0x22"), ("ro=4", "ro=3"),
                 ("read=4096", "read=512"), ("wake_irq=94", "wake_irq=95"),
                 ("fallback=0", "fallback=1")):
    assert any(old in line for line in storage)
    rejects([line.replace(old, new) for line in storage])
for bad in ("I/O error", "sd 0:0:0:1: timed out", "No active UIC command", "host reset",
            "shiba-ram-ufs: unverified device transition", "shiba wlan: activation started",
            "shiba-wlan-pcie: station endpoint PME acknowledged cycle=1",
            "shiba-wlan-host 13120000.pcie: restart isolated bypass=4c1"):
    rejects(storage[:10] + [bad] + storage[10:])
for marker in ("pins step=0", "h8 step=1", "power step=2", "device sleep cycle=1",
               "exit cycle=2", "device active cycle=2"):
    i = next(i for i, line in enumerate(storage) if marker in line)
    rejects(storage[:i] + [storage[i + 1], storage[i]] + storage[i + 2:])
panel = trace(dbv=1432)
assert parse(panel) == dict(parse(storage), display_dbv=1432, display_blanks=2,
                            display_restores=2, display_frames=["blue", "blue", "green"])
expired = trace(dbv=1432, wait=179999)
stop = next(i for i, line in enumerate(expired) if "start released" in line)
try:
    parse(expired[:stop] + ["shiba-ram-init: result=fail"] + expired[-2:])
except ValueError as error:
    assert "Volume Up" in str(error) and "11 reloads" in str(error)
else:
    raise AssertionError("Accepted a timer-only run with no Volume Up release")
for value in (209, 3514):
    assert parse(trace(dbv=value))["display_dbv"] == value
for value in (0, 208, 3515, "01432"):
    rejects(trace(dbv=value))
for i, line in enumerate(panel):
    rejects(panel[:i] + panel[i + 1:])
    if "gpp0-1" not in line:
        rejects(panel[:i] + [line] + panel[i:])
for old, new in (("sleep22", "sleep21"), ("10371072", "4096"), ("0xfac00000", "0xfac01000"),
                 ("00003061", "00003070"), ("fb0:", "fb1:"), ("simpledrmdrmfb", "unknownfb"),
                 ("inherited DBV 1432", "inherited DBV 1431"), ("blank dbv=0", "blank dbv=1"),
                 ("restore dbv=1432", "restore dbv=1431"), ("frame=blue", "frame=green"),
                 ("frame=green", "frame=blue"), ("step=2 dbv=1432", "step=2 dbv=1431")):
    assert any(old in line for line in panel)
    rejects([line.replace(old, new) for line in panel])
for bad in ("shiba-stock-simplefb: cannot reserve the inherited scanout",
            "shiba-display-probe: probe failed: -5; snapshot incomplete",
            "shiba-dsim-brightness: DCS read 0x52 failed: -5",
            "shiba-dsim-brightness: unexpected RX header: 00000000",
            "shiba-dsim-brightness: D-PHY PLL lock absent: 00000000",
            "simple-framebuffer simple-framebuffer: [drm] *ERROR* Cannot register framebuffer"):
    rejects(panel[:10] + [bad] + panel[10:])
for marker in ("trigger unmasked:", "display blank", "display restore", "display step=1",
               "display step=2"):
    i = next(i for i, line in enumerate(panel) if marker in line)
    rejects(panel[:i] + [panel[i + 1], panel[i]] + panel[i + 2:])

host = trace(dbv=1432, second_timer=2011)
expected = parse(panel)
for field in ("power_ms", "power_irq", "wait_ms", "wait_reloads"):
    del expected[field]
assert parse(host) == dict(expected, timer_ms=[2000, 2011], round_trip_ms=[2055, 2066],
                           countdown_ticks=[ticks(2055), ticks(2066)], spi_hosts=1,
                           spi_devices=0, spi_pm_cycles=2, usi_option_checks=3)
assert parse(trace(dbv=1432, second_timer=1900))["timer_ms"] == [2000, 1900]
for bad in (1899, 2500, 7212):
    rejects(trace(dbv=1432, second_timer=bad))
rejects(trace(dbv=1432, second_timer=2000, extra=6501))
for i, line in enumerate(host):
    rejects(host[:i] + host[i + 1:])
    if "gpp0-1" not in line:
        rejects(host[:i] + [line] + host[i:])
for old, new in (("sleep23", "sleep22"), ("OPTION=00000001", "OPTION=00000000"),
                 ("CON=00000000", "CON=00000001"), ("111d00c0.usi", "10cb00c0.usi"),
                 ("399360000", "24960000"), ("hosts=1", "hosts=2"), ("devices=0", "devices=1"),
                 ("spi step=2", "spi step=1"), ("host resumed", "host suspended")):
    assert any(old in line for line in host)
    rejects([line.replace(old, new) for line in host])
for bad in ("shiba-ram-init: start ready", "shiba-ram-init: power ready",
            "shiba-ram-sleep: power irq=20 wake_irq=20 idle=1 fallback=0",
            "shiba-ram-init: power done irq=20 press=1 release=1",
            "s3c64xx-spi 111d0000.spi: Shiba SPI20 clock trace unavailable: -22",
            "s3c64xx-spi 111d0000.spi: Timed out flushing TX FIFO",
            "exynos-usi 111d00c0.usi: error -5",
            "spi23.0: Shiba SPI20 divider active reg=0000000f ipclk=24960000 sck=6240000",
            "input: Goodix Berlin Capacitive TouchScreen", "shiba-touch-probe: reset"):
    rejects(host[:10] + [bad] + host[10:])


def move_before(marker, target, occurrence=0):
    lines = host.copy()
    moved = lines.pop([i for i, line in enumerate(lines) if marker in line][occurrence])
    position = next(i for i, line in enumerate(lines) if target in line)
    return lines[:position] + [moved] + lines[position:]


# UFS and SPI are siblings. Only their order relative to the PM phases matters.
assert parse(move_before("host suspended", "shiba-cl0: suspend")) == parse(host)
assert parse(move_before("host resumed", "shiba-ram-h8: exit")) == parse(host)
rejects(move_before("OPTION=", "shiba-ram-pins: suspend", occurrence=1))
rejects(move_before("OPTION=", "shiba-cl0: resume", occurrence=1))
for marker, target in (("spi step=1", "display step=1"), ("host suspended", "display blank"),
                       ("host suspended", "shiba-ram-pins: resume"),
                       ("host resumed", "shiba-ram-pins: resume"),
                       ("shiba-ram-pins: resume", "shiba-ram-pins: suspend")):
    rejects(move_before(marker, target))

acpm = trace(dbv=1432, second_timer=2011, acpm_read=True)
assert parse(acpm) == dict(parse(host), acpm_id_reads=3)
rejects([line.replace("sleep23", "sleep24") for line in host])
for i, line in enumerate(acpm):
    if "acpm" in line:
        rejects(acpm[:i] + acpm[i + 1:])
        rejects(acpm[:i] + [line] + acpm[i:])
        if "acpm step=" in line:
            rejects(acpm[:i - 1] + [line, acpm[i - 1]] + acpm[i + 1:])
            rejects(acpm[:i] + ["unrelated event"] + acpm[i:])
for old, new in (("sleep24", "sleep23"), ("15110000.acpm_ipc", "15120000.acpm_ipc"),
                 ("headroom=2", "headroom=0"), ("chan3: id=3", "chan3: id=4"),
                 ("chan4: id=4", "chan3: id=3"), ("qlen=5", "qlen=4"), ("poll=1", "poll=0"),
                 ("rx=0/0/0", "rx=?"), ("acpm step=2", "acpm step=1"), ("id=match", "id=error"),
                 ("devices=0", "devices=1"), ("disks=4 ro=4", "disks=4 ro=3")):
    assert any(old in line for line in acpm)
    rejects([line.replace(old, new) for line in acpm])
start = acpm.index("shiba-ram-init: start")
rejects(acpm[:start - 1] + [acpm[start], acpm[start - 1]] + acpm[start + 1:])
for bad in ("exynos-acpm-protocol 15110000.acpm_ipc: response timeout",
            "shiba-ram-acpm 15500000.acpm_mfd_bus: ACPM unavailable", "shiba-pmic-id: read",
            "s2mpg14: PMIC probed", "shiba-rails: enabled", "i2c-acpm: adapter registered",
            "exynos-mailbox: channel timeout", "shiba-hsi2c: probe", "i2c-exynos5: probe"):
    rejects(acpm[:start] + [bad] + acpm[start:])
    rejects(acpm[:-2] + [bad] + acpm[-2:])
assert parse(acpm[:-1] + ["bootloader: PMIC initialized", acpm[-1]]) == parse(acpm)

# Same three IDs through the MFD child's common map, without a regulator driver.
base = [line.replace("sleep24", "sleep25") for line in acpm]
rejects(base)
sub = ["i2c-acpm acpm_mfd_bus@15510000: removing unowned " + prop +
       " from /acpm_mfd_bus@15510000/s2mpg15mfd@0" for prop in ("interrupts", "interrupt-parent")]
main = [line.replace("15510000", "15500000").replace("s2mpg15", "s2mpg14") for line in sub]
filtered = [f"BUCK{i}M" for i in range(1, 10)]
filtered += [f"LDO{i}M" for i in (1, 2, 3, 5, 6, 7, *range(10, 19), *range(20, 25))]
main += ["i2c-acpm acpm_mfd_bus@15500000: disabling unsupported regulator "
         "/acpm_mfd_bus@15500000/s2mpg14mfd@0/regulators/" + rail for rail in filtered]
ready = "shiba-ram-acpm: S2MPG14 common map ready"
rejects(base[:start] + sub + main + [ready] + base[start:])
main.append("i2c-acpm acpm_mfd_bus@15500000: preserving gpa9-4 SMPL_WARN pin")
conflict = ("sec-pmic-acpm acpm_mfd_bus@15500000:s2mpg14mfd@0: "
            "error -16: Error applying setting, reverse things back")
rejects(base[:start] + sub + main + [conflict, ready] + base[start:])
mfd = base[:start] + sub + main + [ready] + base[start:]
assert parse(mfd) == dict(parse(acpm), acpm_mfd_maps=1)
# Independent buses may probe in either order. The asynchronous MFD probe must
# finish after its bus filters, before the first ID read.
assert parse(base[:start] + main + sub + [base[start], ready] + base[start + 1:]) == parse(mfd)
rejects(base[:start] + sub + [ready] + main + base[start:])
initial = base.index("shiba-ram-init: acpm step=0 id=match") + 1
rejects(base[:start] + sub + main + base[start:initial] + [ready] + base[initial:])
rejects(base[:1] + sub + base[1:start] + main + [ready] + base[start:])
for i, line in enumerate(mfd):
    if line.startswith(("i2c-acpm ", "shiba-ram-acpm:", "shiba-ram-init: acpm ")):
        rejects(mfd[:i] + mfd[i + 1:])
        rejects(mfd[:i] + [line] + mfd[i:])
for old, new in (("sleep25", "sleep24"), ("interrupt-parent", "wakeup-source"),
                 ("BUCK9M", "BUCK10M"), ("LDO10M", "LDO9M"), ("common map", "pmic map"),
                 ("id=match", "id=error"), ("acpm step=1", "acpm step=2")):
    assert any(old in line for line in mfd)
    rejects([line.replace(old, new) for line in mfd])
for bad in ("s2mpg14-regulator: probe", "LDO9M: enabled", "sec-pmic-acpm: regmap init failed",
            "i2c-acpm acpm_mfd_bus@15500000: failed to prepare PMIC device tree",
            "exynos-acpm-protocol 15110000.acpm_ipc: Timeout!"):
    rejects(mfd[:-3] + [bad] + mfd[-3:])

def rail_trace(ldo4, ldo25):
    lines = []
    step = 0
    for line in mfd:
        if line.startswith("shiba-ram-init: acpm "):
            lines.append(f"shiba-ram-acpm: touch step={step} ldo4=0x{ldo4} ldo25=0x{ldo25}")
            line += " rails=match"
            step += 1
        lines.append(line.replace("sleep25", "sleep26"))
    return lines


for ldo4, ldo25, mode4, sel4, mode25, sel25 in (("00", "ff", 0, 0, 3, 63),
                                                ("7f", "80", 1, 63, 2, 0),
                                                ("aa", "5b", 2, 42, 1, 27)):
    rails = rail_trace(ldo4, ldo25)
    assert parse(rails) == dict(parse(mfd), touch_rail_checks=3, ldo4_mode=mode4,
                                ldo4_selector=sel4, ldo25_mode=mode25, ldo25_selector=sel25)
rejects([line.replace("sleep25", "sleep26") for line in mfd])
for value in ("0", "000", "0A", "3g", "-1", "00 "):
    rejects(rail_trace(value, "01"))
    rejects(rail_trace("02", value))
for i, line in enumerate(rails):
    if line.startswith(("shiba-ram-acpm: touch ", "shiba-ram-init: acpm ")):
        rejects(rails[:i] + rails[i + 1:])
        rejects(rails[:i] + [line] + rails[i:])
        rejects(rails[:i] + ["unrelated event"] + rails[i:])
        rejects(rails[:i - 1] + [line, rails[i - 1]] + rails[i + 1:])
    if line.startswith("shiba-ram-acpm: touch "):
        for old, new in (("0xaa", "0xab"), ("0xaa", "0xea"), ("0x5b", "0x5a"), ("0x5b", "0x1b")):
            rejects(rails[:i] + [line.replace(old, new)] + rails[i + 1:])
for old, new in (("sleep26", "sleep25"), ("touch step=1", "touch step=0"),
                 ("acpm step=2", "acpm step=1"), ("ldo25=", "ldo24="),
                 ("id=match", "id=error"), (" rails=match", ""), ("rails=match", "rails=error"),
                 ("SMPL_WARN", "bad"), ("devices=0", "devices=1")):
    assert any(old in line for line in rails)
    rejects([line.replace(old, new) for line in rails])
for bad in ("input: Goodix Berlin Capacitive TouchScreen", "shiba-ram-acpm: touch read failed",
            "LDO4M: enabled", "s2mpg14-regulator: registered", "shiba-ram-acpm: write"):
    rejects(rails[:-3] + [bad] + rails[-3:])

# The touch-only provider leaves the USB LDOs out of the live regulator tree.
touch = rail_trace("3c", "2c")
probe = ["LDO4M: mapping for mode 3 not defined", "LDO25M: mapping for mode 3 not defined",
         "shiba-ram-acpm: registered LDO4M", "shiba-ram-acpm: registered LDO25M"]
provider = []
for line in touch:
    if line.endswith("/LDO10M"):
        provider.extend(line.replace("10M", name) for name in ("8M", "9M"))
    if line.endswith("/LDO20M"):
        provider.append(line.replace("20M", "19M"))
    if line == ready:
        provider.extend(probe)
    if line.startswith("shiba-ram-init: acpm "):
        line += " provider=2"
    provider.append(line.replace("sleep26", "sleep27"))
assert parse(provider) == dict(parse(touch), touch_regulators=2)
at = provider.index(probe[1])
other = ["exynos-ufshc 13200000.ufs: ufshcd_populate_vreg: Unable to find "
         f"{name}-supply regulator, assuming enabled" for name in ("vdd-hba", "vccq", "vccq2")]
assert parse(provider[:at] + other + provider[at:]) == parse(provider)
rejects([line.replace("sleep26", "sleep27") for line in touch])
for i, line in enumerate(provider):
    if line in probe or line.endswith(("/LDO8M", "/LDO9M", "/LDO19M", " provider=2")):
        rejects(provider[:i] + provider[i + 1:])
        rejects(provider[:i] + [line] + provider[i:])
        rejects(provider[:i - 1] + [line, provider[i - 1]] + provider[i + 1:])
    if line.endswith(" provider=2"):
        rejects(provider[:i] + [line.removesuffix(" provider=2")] + provider[i + 1:])
for old, new in (("sleep27", "sleep26"), ("provider=2", "provider=3"), ("mode 3", "mode 2"),
                 ("0x3c", "0x7c"), ("0x2c", "0x6c"), ("0x3c", "0x3b"), ("0x2c", "0x2b"),
                 ("/LDO19M", "/LDO25M"), ("registered LDO4M", "registered LDO9M")):
    assert any(old in line for line in provider)
    rejects([line.replace(old, new) for line in provider])
for bad in ("shiba-ram-acpm: blocked PMIC write", "shiba-ram-acpm: blocked PMIC update",
            "shiba-ram-acpm: registered LDO8M", "S2MPG14_LDO4M: voltage constrained",
            "LDO9M: mapping for mode 3 not defined", "regulator: unsupported voltage",
            "unexpected regulator registered", "regmap: update_bits", "blocked write",
            "i2c-acpm: enabling regulator", "input: Goodix Berlin Capacitive TouchScreen"):
    rejects(provider[:at] + [bad] + provider[at:])
    rejects(provider[:-2] + [bad] + provider[-2:])


def consumer_trace(raw, position, reset_before=None):
    lines = []
    step = 0
    for i, line in enumerate(provider):
        if i == position:
            lines.append("shiba-ram-consumer: acquired GPP21-2 active-low AVDD VDDIO")
        lines.append(line.replace("sleep27", "sleep28" if reset_before is None else "sleep29"))
        if line.startswith("shiba-ram-init: acpm "):
            if reset_before is not None:
                before = reset_before if step == 0 else 0
                lines.append(f"shiba-ram-consumer: reset step={step} before={before} after=0 raw=0")
            lines += [f"shiba-ram-consumer: step={step} reset_raw={raw} "
                      "avdd_uv=3300000 vddio_uv=1800000 enabled=0",
                      f"shiba-ram-init: consumer step={step} match" if reset_before is None else
                      f"shiba-ram-init: reset step={step} output-low"]
            step += 1
    return lines


started = provider.index("shiba-ram-init: start")
for raw in (0, 1):
    for position in (provider.index(ready), started, started + 1):
        consumer = consumer_trace(raw, position)
        assert parse(consumer) == dict(parse(provider), touch_consumer_checks=3,
                                       touch_reset_raw=raw, touch_avdd_uv=3300000,
                                       touch_vddio_uv=1800000, touch_enabled=0)
rejects([line.replace("sleep27", "sleep28") for line in provider])
first = next(i for i, line in enumerate(provider) if line.startswith("shiba-ram-init: acpm "))
rejects(consumer_trace(0, first + 1))
rejects(consumer_trace(0, first + 2))
for i, line in enumerate(consumer):
    if "consumer" in line:
        rejects(consumer[:i] + consumer[i + 1:])
        rejects(consumer[:i] + [line] + consumer[i:])
        if "step=" in line:
            rejects(consumer[:i - 1] + [line, consumer[i - 1]] + consumer[i + 1:])
            rejects(consumer[:i] + ["unrelated event"] + consumer[i:])
    if "reset_raw=" in line:
        rejects(consumer[:i] + [line.replace("reset_raw=1", "reset_raw=0")] + consumer[i + 1:])
for old, new in (("sleep28", "sleep27"), ("GPP21-2", "GPP21-1"), ("active-low", "active-high"),
                 ("reset_raw=1", "reset_raw=2"), ("reset_raw=1", "reset_raw=01"),
                 ("avdd_uv=3300000", "avdd_uv=3299999"), ("vddio_uv=1800000", "vddio_uv=1800001"),
                 ("enabled=0", "enabled=1"), ("consumer: step=2", "consumer: step=0"),
                 ("consumer step=1 match", "consumer step=1 error"), ("provider=2", "provider=1"),
                 ("0x3c", "0x7c"), ("SMPL_WARN", "bad")):
    assert any(old in line for line in consumer)
    rejects([line.replace(old, new) for line in consumer])
for bad in ("GPP21-2: output low", "GPIO reset asserted", "gpiod_set_value: 1",
            "AVDD: enabled", "VDDIO: disabled", "shiba-ram-consumer: reset edited",
            "shiba-ram-acpm: blocked PMIC write", "input: Goodix Berlin Capacitive TouchScreen"):
    rejects(consumer[:started] + [bad] + consumer[started:])
    rejects(consumer[:-2] + [bad] + consumer[-2:])

for before in (0, 1):
    reset = consumer_trace(0, started, before)
    assert parse(reset) == dict(parse(consumer_trace(0, started)), touch_reset_output_checks=3,
                                touch_reset_before=[before, 0, 0])
    rejects(consumer_trace(1, started, before))
rejects([line.replace("sleep28", "sleep29") for line in consumer_trace(0, started)])
rejects(consumer_trace(0, first + 1, 0))
for i, line in enumerate(reset):
    if "reset step=" in line or "reset_raw=" in line:
        rejects(reset[:i] + reset[i + 1:])
        rejects(reset[:i] + [line] + reset[i:])
        rejects(reset[:i - 1] + [line, reset[i - 1]] + reset[i + 1:])
        rejects(reset[:i] + ["unrelated event"] + reset[i:])
    if "before=0 after=0 raw=0" in line:
        rejects(reset[:i] + [line.replace("before=0", "before=1")] + reset[i + 1:])
for old, new in (("sleep29", "sleep28"), ("before=1 after=0", "before=2 after=0"),
                 ("before=1 after=0", "before=01 after=0"), ("after=0 raw=0", "after=1 raw=0"),
                 ("after=0 raw=0", "after=0 raw=1"), ("after=0 raw=0", "after=0 raw=00"),
                 ("consumer: reset step=2", "consumer: reset step=1"),
                 ("init: reset step=1 output-low", "init: consumer step=1 match"),
                 ("output-low", "output-high"), ("enabled=0", "enabled=1"), ("0x2c", "0x6c")):
    assert any(old in line for line in reset)
    rejects([line.replace(old, new) for line in reset])
for bad in ("GPP21-2: deassert", "gpiod_set_value: 1", "shiba-ram-consumer: reset edited",
            "shiba-ram-acpm: blocked PMIC write", "input: Goodix Berlin Capacitive TouchScreen"):
    rejects(reset[:-2] + [bad] + reset[-2:])

def power_trace(before, immediate=None):
    lines = []
    step = 0
    release = immediate is not None
    result = "release" if release else "power"
    for line in consumer_trace(0, started, before):
        if line.startswith("shiba-ram-init: reset "):
            lines.append(f"shiba-ram-init: {result} step={step} off")
            step += 1
            continue
        lines.append(line.replace("sleep29", "sleep31" if release else "sleep30"))
        if line.startswith("shiba-ram-consumer: reset "):
            for ldo4, ldo25 in (("3c", "ec"), ("fc", "ec"), ("3c", "ec"), ("3c", "2c")):
                lines.append(f"shiba-ram-consumer: power step={step} ldo4=0x{ldo4} "
                             f"ldo25=0x{ldo25} reset=0")
                if release and ldo4 == "fc":
                    lines += [f"shiba-ram-consumer: release step={step} raw=1",
                              f"shiba-ram-consumer: reassert step={step} immediate={immediate[step]} raw=0"]
    return lines


for before in (0, 1):
    powered = power_trace(before)
    assert parse(powered) == dict(parse(consumer_trace(0, started, before)),
                                  touch_power_cycles=3, touch_power_checks=12)
rejects([line.replace("sleep29", "sleep30") for line in reset])
for i, line in enumerate(powered):
    if line.startswith("shiba-ram-consumer: power ") or line.endswith(" off") or "reset_raw=" in line:
        rejects(powered[:i] + powered[i + 1:])
        rejects(powered[:i] + [line] + powered[i:])
        rejects(powered[:i - 1] + [line, powered[i - 1]] + powered[i + 1:])
        rejects(powered[:i] + ["unrelated event"] + powered[i:])
    if line.startswith("shiba-ram-consumer: power "):
        rejects(powered[:i] + [line.replace("reset=0", "reset=1")] + powered[i + 1:])
for old, new in (("sleep30", "sleep29"), ("0xfc", "0xFc"), ("0xec", "0x2c"), ("0xfc", "0x3c"),
                 ("ldo4=0x3c ldo25=0xec", "ldo4=0xfc ldo25=0x2c"),
                 ("ldo25=0x2c reset=0", "ldo25=0x2d reset=0"),
                 ("consumer: power step=1", "consumer: power step=0"),
                 ("init: power step=1 off", "init: reset step=1 output-low"),
                 ("init: power step=2 off", "init: power step=2 mode=0x11"),
                 ("power step=1 mode=0x11", "power step=1 off"),
                 ("touch step=0 ldo4=0x3c", "touch step=0 ldo4=0xfc"),
                 ("reset_raw=0", "reset_raw=1"), ("enabled=0", "enabled=1")):
    assert any(old in line for line in powered)
    rejects([line.replace(old, new) for line in powered])
for bad in ("shiba-ram-acpm: blocked PMIC write", "shiba-ram-consumer: power failed",
            "sec-pmic-acpm: update failed", "LDO25M: enabled", "regmap: update_bits",
            "GPP21-2: deassert", "input: Goodix Berlin Capacitive TouchScreen"):
    rejects(powered[:-2] + [bad] + powered[-2:])

for before, immediate in ((0, [0, 0, 0]), (1, [1, 1, 1]), (1, [1, 0, 1])):
    released = power_trace(before, immediate)
    assert parse(released) == dict(parse(power_trace(before)), touch_reset_releases=3,
                                   touch_reset_reassertions=3, touch_reset_immediate=immediate)
rejects([line.replace("sleep30", "sleep31") for line in powered])
for i, line in enumerate(released):
    if "release step=" in line or "reassert step=" in line:
        rejects(released[:i] + released[i + 1:])
        rejects(released[:i] + [line] + released[i:])
        rejects(released[:i - 1] + [line, released[i - 1]] + released[i + 1:])
        rejects(released[:i] + ["unrelated event"] + released[i:])
    if "reassert step=" in line:
        rejects(released[:i + 1] + ["unrelated event"] + released[i + 1:])
        rejects(released[:i] + [released[i + 1], line] + released[i + 2:])
        rejects(released[:i] + [line.replace("raw=0", "raw=1")] + released[i + 1:])
for old, new in (("sleep31", "sleep30"), ("release step=0 raw=1", "release step=0 raw=0"),
                 (" immediate=0", ""), ("immediate=1", "immediate=2"),
                 ("immediate=1", "immediate=01"), ("immediate=0", "immediate=-1"),
                 ("immediate=0 raw=0", "immediate=0 raw=00"),
                 ("release step=2 raw=1", "release step=2 raw=01"),
                 ("consumer: release step=1", "consumer: release step=0"),
                 ("consumer: reassert step=2", "consumer: reassert step=1"),
                 ("init: release step=2 off", "init: power step=2 off"),
                 ("0xfc", "0x3c"), ("reset_raw=0", "reset_raw=1"), ("enabled=0", "enabled=1")):
    assert any(old in line for line in released)
    rejects([line.replace(old, new) for line in released])
for bad in ("GPP21-2: reset toggled", "shiba-ram-consumer: release step=2 raw=1",
            "shiba-ram-acpm: blocked PMIC update", "input: Goodix Berlin Capacitive TouchScreen"):
    rejects(released[:-2] + [bad] + released[-2:])


divider = "shiba-ram-consumer spi23.0: Shiba SPI20 divider "
active = divider + "active reg=1234567f ipclk=24960000 sck=6240000"
restored = divider + "restored reg=12345670"


def identity_trace(before, immediate):
    lines = []
    step = 0
    for line in power_trace(before, immediate):
        if line.startswith("shiba-ram-init: release "):
            line = f"shiba-ram-init: identity step={step} match off"
            step += 1
        lines.append(line.replace("sleep31", "sleep32").replace("devices=0", "devices=1"))
        if line.startswith("shiba-ram-consumer: release "):
            if step == 0:
                lines.extend((active, restored))
            lines.append(f"shiba-ram-consumer: identity step={step} bytes=28 checksum=ok match=1")
    return lines


for before, immediate in ((0, [0, 0, 0]), (1, [1, 0, 1])):
    identity = identity_trace(before, immediate)
    assert parse(identity) == dict(parse(power_trace(before, immediate)), spi_devices=1,
                                   touch_identity_checks=3, touch_identity_bytes=28, spi_divider_pairs=1)
assert parse([line.replace("1234567", "0000000") for line in identity]) == parse(identity)
at = identity.index(active)
missing = identity[:at] + identity[at + 2:]
rejects(missing)
for step in (1, 2):
    for lines in (missing, identity):
        pos = lines.index(f"shiba-ram-consumer: release step={step} raw=1") + 1
        rejects(lines[:pos] + [active, restored] + lines[pos:])
for old, new in (("shiba-ram-consumer spi", "goodix-berlin-spi spi"), ("spi23.0", "spi23.1"),
                 ("spi23.0", "spi24.0"), ("1234567f", "1234567e"), ("12345670", "12345671"),
                 ("12345670", "22345670"), ("1234567", "1235567"), ("1234567f", "1234567F"),
                 ("1234567f", "234567f"), ("24960000", "24960001"), ("6240000", "6240001")):
    assert old in active or old in restored
    rejects(identity[:at] + [line.replace(old, new) for line in (active, restored)] + identity[at + 2:])
rejects([line.replace("sleep31", "sleep32") for line in released])
for i, line in enumerate(identity):
    if "identity step=" in line or line in (active, restored):
        rejects(identity[:i] + identity[i + 1:])
        rejects(identity[:i] + [line] + identity[i:])
        rejects(identity[:i - 1] + [line, identity[i - 1]] + identity[i + 1:])
        rejects(identity[:i] + ["unrelated event"] + identity[i:])
    if "consumer: identity" in line:
        rejects(identity[:i + 1] + ["unrelated event"] + identity[i + 1:])
        rejects(identity[:i] + [identity[i + 1], line] + identity[i + 2:])
    if "devices=1" in line:
        rejects(identity[:i] + [line.replace("devices=1", "devices=0")] + identity[i + 1:])
for old, new in (("sleep32", "sleep31"), ("devices=1", "devices=2"), ("bytes=28", "bytes=27"),
                 ("bytes=28", "bytes=028"), ("checksum=ok", "checksum=bad"), ("match=1", "match=0"),
                 ("consumer: identity step=1", "consumer: identity step=2"),
                 ("init: identity step=2 match off", "init: release step=2 off"),
                 ("match off", "match on"), ("immediate=0 raw=0", "immediate=0 raw=1"),
                 ("0xfc", "0x3c"), ("enabled=0", "enabled=1")):
    assert any(old in line for line in identity)
    rejects([line.replace(old, new) for line in identity])
for bad in ("WARNING: CPU: 0", "Warning: short read", "shiba-ram-consumer: identity failed",
            "spi23.0: Shiba SPI20 divider active", "spi_sync: unexpected transfer",
            "shiba-ram-spi: transfer", "input: Goodix Berlin Capacitive TouchScreen",
            "shiba-ram-acpm: blocked PMIC update", "GPP21-2: reset toggled"):
    rejects(identity[:started] + [bad] + identity[started:])
    rejects(identity[:-2] + [bad] + identity[-2:])


def tap_trace(frames, probe_at, empty=0, idle=0, point_type=0, skipped=0):
    lines = []
    for i, line in enumerate(identity):
        if i == probe_at:
            lines.append("shiba-ram-irq: GPN0-0 parent installed")
        lines.append(line.replace("sleep32", "sleep33"))
        if line == "shiba-ram-consumer: identity step=2 bytes=28 checksum=ok match=1":
            lines += [f"shiba-ram-consumer: tap ready step=2 empty={empty} idle={idle}",
                      f"shiba-ram-consumer: tap step=2 frames={frames} skipped={skipped} "
                      f"type={point_type} press=1 release=1"]
        if line == "shiba-ram-init: identity step=2 match off":
            lines.append("shiba-ram-init: tap verified off")
    return lines


start = identity.index("shiba-ram-init: start")
for empty, idle in ((0, 0), (1, 0), (0, 1)):
    for frames, skipped, position, point_type in ((2, 0, 1, 0), (2, 254, start, 2), (40, 3, 1, 2),
                                                 (256, 0, start, 2), (19, 1, start - 1, 15)):
        tap = tap_trace(frames, position, empty, idle, point_type, skipped)
        assert parse(tap) == dict(parse(identity), touch_irq_parents=1, touch_empty_irqs=empty,
                                  touch_idle_reports=idle, touch_tap_frames=frames,
                                  touch_skipped_irqs=skipped, touch_point_type=point_type,
                                  touch_tap_presses=1, touch_tap_releases=1)
    rejects(tap_trace(1, 1, empty, idle))
    rejects(tap_trace(1, 1, empty, idle, skipped=1))
rejects(tap_trace(2, start + 1))
rejects([line.replace("sleep32", "sleep33") for line in identity])
rejects(tap_trace(2, 1, empty=1, idle=1))
for invalid in (2, -1, "01", "0.0", "1 ", "", "1 empty=0", "1 idle=0"):
    rejects(tap_trace(2, 1, empty=invalid))
    rejects(tap_trace(2, 1, idle=invalid))
for frames in (0, 257, -1, "02", "2.0", "2 ", "18446744073709551616"):
    rejects(tap_trace(frames, 1))
rejects(tap_trace(256, 1, skipped=1))
for invalid in (255, -1, "01", "1.0", "1 ", "", "1 skipped=0"):
    rejects(tap_trace(2, 1, skipped=invalid))
for invalid in (1, 3, 16, -1, "02", "2.0", "2 ", "", "2 type=0"):
    rejects(tap_trace(2, 1, point_type=invalid))
for i, line in enumerate(tap):
    if " tap " in line or "GPN0" in line:
        rejects(tap[:i] + tap[i + 1:])
        rejects(tap[:i] + [line] + tap[i:])
    if " tap " in line:
        rejects(tap[:i] + ["unrelated event"] + tap[i:])
        rejects(tap[:i - 1] + [line, tap[i - 1]] + tap[i + 1:])
    if "tap step=2 frames=" in line:
        rejects(tap[:i + 1] + ["unrelated event"] + tap[i + 1:])
        rejects(tap[:i] + [tap[i + 1], line] + tap[i + 2:])
for old, new in (("sleep33", "sleep32"), ("GPN0-0", "GPN0-1"), ("tap ready step=2", "tap ready step=1"),
                 (" empty=0", ""), (" idle=1", ""), ("empty=0 idle=1", "idle=1 empty=0"),
                 (" skipped=1", ""), ("frames=19 skipped=1", "skipped=1 frames=19"),
                 (" type=15", ""), ("skipped=1 type=15", "type=15 skipped=1"),
                 ("tap step=2", "tap step=1"), ("press=1", "press=0"), ("release=1", "release=2"),
                 ("tap verified off", "tap verified on"), ("checksum=ok", "checksum=bad"),
                 ("immediate=0 raw=0", "immediate=0 raw=1"), ("devices=1", "devices=2")):
    assert any(old in line for line in tap)
    rejects([line.replace(old, new) for line in tap])
for bad in ("Warning: unexpected interrupt", "GPN0-0: probe failed", "irq 42: nobody cared",
            "Disabling IRQ #42", "shiba-ram-consumer: tap failed", "spi23.0: extra transfer",
            "input: Goodix Berlin Capacitive TouchScreen", "shiba-ram-acpm: blocked PMIC update"):
    rejects(tap[:1] + [bad] + tap[1:])
    rejects(tap[:-2] + [bad] + tap[-2:])


def input_trace(reports=2, touch=1, deferred=False, *, wake=None, budget_delay=100):
    """The SPI driver stays bound over both sleeps. Only the final unbind tears it down."""
    lines = []
    step = 0
    screen = ("input: Goodix Berlin Capacitive TouchScreen as /devices/platform/111d00c0.usi/"
              f"111d0000.spi/spi_master/spi23/spi23.0/input/input{touch}")
    keys = f"input: gpio_keys as /devices/platform/gpio_keys/input/input{1 - touch}"
    goodix = "goodix-berlin-spi spi23.0: "

    def on():
        return f"shiba-ram-input: on step={step} reset=1 ldo4=0xfc ldo25=0xec"

    def off():
        return f"shiba-ram-input: off step={step} reset=0 ldo4=0x3c ldo25=0x2c"

    source = provider
    profile = 34
    if wake is not None:
        # Same driver probes, then one timer followed by a real side-key wake.
        profile = 35
        paired = trace(dbv=1432, input_power=True, **wake)
        start = "shiba-ram-init: start"
        source = provider[:provider.index(start)] + paired[paired.index(start):]
    for line in source:
        if line == "shiba-ram-init: start":
            lines.append("shiba-ram-irq: GPN0-0 parent installed")
            if touch:
                lines.append(keys)
            if deferred:
                lines.append(line)
            lines += [goodix + "Shiba SPI20 divider active reg=1234567f ipclk=24960000 sck=6240000",
                      goodix + "Shiba SPI20 divider restored reg=12345670", on(),
                      goodix + "IC info 199 bytes, touch data at 0x10308, 14 bytes per contact", screen]
            if not touch:
                lines.append(keys)
            if deferred:
                continue
        if line == "shiba-ram-spi: host suspended":
            lines.append(off())
        lines.append(line.replace("sleep27", f"sleep{profile}").replace("devices=0", "devices=1")
                     .replace("0x3c", "0xfc").replace("0x2c", "0xec"))
        if line == "shiba-ram-spi: host resumed":
            step += 1
            lines.append(on())
        if line.startswith("shiba-ram-init: acpm "):
            lines.append(f"shiba-ram-init: input step={step} goodix=1 keys=1")
            if step == 2:
                previous = next(x for x in reversed(lines) if x.startswith(DRIVER + "SHIBA_WDT_SAMPLE "))
                ns, count, _ = SERIAL["core_sample"](iter([previous.removeprefix(DRIVER)]), minimum=30)
                count -= ticks(budget_delay)
                left = count * 176 * 128 // 24576000
                lines.append(DRIVER + f"SHIBA_WDT_SAMPLE boottime_ns={ns + budget_delay * 1_000_000} "
                             f"pid=1 frequency=24576000 control=0001af39 count={count} timeleft={left} valid=1")
                lines += ["shiba-ram-init: input ready step=2",
                          f"shiba-ram-init: input tap reports={reports} press=1 release=1",
                          off(), "shiba-ram-init: input unbound"]
    return lines


for count, touch, deferred in ((2, 0, False), (256, 1, False), (38, 1, True)):
    goodix = input_trace(count, touch, deferred)
    assert parse(goodix) == dict(parse(provider), spi_devices=1, ldo4_mode=3, ldo25_mode=3,
                                 spi_divider_pairs=1, touch_irq_parents=1, goodix_pm_cycles=2,
                                 touch_input_checks=3, touch_tap_reports=count,
                                 touch_tap_presses=1, touch_tap_releases=1, touch_unbinds=1)
for count in (0, 1, 257, -1, "02", "2 ", "18446744073709551616"):
    rejects(input_trace(count))
budget = goodix.index("shiba-ram-init: input ready step=2") - 1
rejects(goodix[:budget] + goodix[budget + 1:])
rejects(goodix[:budget + 1] + goodix[budget:])
for bad in (goodix[budget].replace("valid=1", "valid=0"),
            goodix[budget].split("count=")[0] + "count=65440 timeleft=59 valid=1"):
    rejects(goodix[:budget] + [bad] + goodix[budget + 1:])
for i, line in enumerate(goodix):
    if line.startswith(("shiba-ram-input:", "shiba-ram-init: input ", "input: ",
                        "shiba-ram-irq:", "goodix-berlin-spi ")):
        rejects(goodix[:i] + goodix[i + 1:])
        rejects(goodix[:i] + [line] + goodix[i:])
        if line.startswith(("shiba-ram-input:", "shiba-ram-init: input ", "goodix-berlin-spi ")):
            rejects(goodix[:i - 1] + [line, goodix[i - 1]] + goodix[i + 1:])
for old, new in (("sleep34", "sleep33"), ("input/input1", "input/input0"),
                 ("input/input1", "input/input2"), ("spi_master/spi23", "spi_master/spi24"),
                 ("goodix-berlin-spi", "shiba-ram-consumer"), ("0x10308", "0x10318"),
                 ("14 bytes", "8 bytes"), ("199 bytes", "192 bytes"), ("GPN0-0", "GPN0-1"),
                 ("0xfc", "0x3c"), ("0xec", "0x2c"), ("0x2c", "0xec"), ("0x3c", "0xfc"),
                 ("reset=0", "reset=1"), ("on step=2", "on step=1"), ("off step=1", "off step=0"),
                 ("goodix=1", "goodix=0"), ("keys=1", "keys=2"), ("12345670", "12345671"),
                 ("6240000", "6240001"), ("input ready step=2", "input ready step=1"),
                 ("press=1", "press=0"), ("release=1", "release=2"), ("devices=1", "devices=0")):
    assert any(old in line for line in goodix)
    rejects([line.replace(old, new) for line in goodix])
for bad in ("input: unexpected", "shiba-ram-consumer: step=0", "WARNING: CPU: 0",
            "goodix-berlin-spi spi23.0: touch head checksum error",
            "GPP21-2: reset toggled", "irq 42: nobody cared", "gpio-keys gpio_keys: failed",
            "GPN0-0: probe failed", "shiba-ram-acpm: blocked PMIC update"):
    rejects(goodix[:1] + [bad] + goodix[1:])
    rejects(goodix[:-2] + [bad] + goodix[-2:])

# Power must be the second wake source, with the key released before the
# final inventory. The budget check measures the same uninterrupted CL0 run.
combined = input_trace(wake={})
assert parse(combined) == {**parse(input_trace()), **parse(panel)}
divider = next(i for i, line in enumerate(combined) if "divider restored" in line)
cache = "sd 0:0:0:0: [sda] Write cache: disabled, read cache: enabled, supports DPO and FUA"
assert parse(combined[:divider] + [cache] + combined[divider:]) == parse(combined)
for other in (cache.replace("disabled", "enabled"), "WARNING: CPU: 0", "unexpected transfer"):
    rejects(combined[:divider] + [other] + combined[divider:])
rejects(combined[:divider] + [cache] + combined[divider + 1:])
rejects(combined[:divider] + [cache, combined[divider].replace("12345670", "12345671")]
        + combined[divider + 1:])
assert parse(input_trace(wake=dict(wait=1, power=1)))["wait_reloads"] == 0
assert parse(input_trace(wake=dict(wait=179999, power=21999, extra=3001)))["wait_reloads"] == 11
assert parse(input_trace(wake={}, budget_delay=17000)) == parse(combined)  # 30 s left
rejects(input_trace(wake={}, budget_delay=17600))  # 29 s left
# Move all samples and pings together to preserve relative timing while
# violating the absolute deadline for opening the tap window.
rejects(input_trace(wake=dict(start_ms=200000)))
for settings in (dict(wait=0), dict(wait=180000, feeds=11), dict(wait=33000, feeds=1),
                 dict(power=22000), dict(power=0), dict(power=21999, extra=3002)):
    rejects(input_trace(wake=settings))
rejects([line.replace("sleep34", "sleep35") for line in goodix])
for old, new in (("sleep35", "sleep34"), ("sleep35", "sleep22"), ("wake_irq=94", "wake_irq=95"),
                 ("fallback=0", "fallback=1"), ("power done irq=94", "power done irq=95"),
                 ("power done irq=94 press=1 release=1", "power done irq=94 press=1 release=0"),
                 ("input tap reports=2", "input tap reports=1"), ("input unbound", "input bound")):
    assert any(old in line for line in combined)
    rejects([line.replace(old, new) for line in combined])
for marker in ("start ready", "start released", "power ready", "power irq=", "power done",
               "spi step=2", "input step=2", "input ready", "input tap", "input unbound"):
    i = next(i for i, line in enumerate(combined) if marker in line)
    rejects(combined[:i] + combined[i + 1:])
    rejects(combined[:i] + [combined[i]] + combined[i:])
    rejects(combined[:i] + [combined[i + 1], combined[i]] + combined[i + 2:])
budget = combined.index("shiba-ram-init: input ready step=2") - 1
extra_feed = next(line for line in combined if "SHIBA_WDT_PING_WRITE" in line and "sequence=5 " in line)
rejects(combined[:budget] + [extra_feed.replace("sequence=5", "sequence=6")] + combined[budget:])
rejects(combined[:budget] + combined[budget + 1:])
rejects(combined[:budget] + [combined[budget].split("count=")[0] +
                             "count=65440 timeleft=59 valid=1"] + combined[budget + 1:])
print("Passed Power wake timing, IRQ identity, watchdog, pinctrl, UFS, display, SPI, ACPM and input checks.")
