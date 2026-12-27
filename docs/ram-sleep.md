# Shiba suspend-to-idle in RAM

The Pixel 8 completed three timer wakes with the bounded boot feeder
and three with the same watchdog driver as the Wi-Fi kernel. The live
watchdog counted down through each wait. These Linux 7.3-rc7 tests
establish a baseline for the
[Wi-Fi client](wlan-driver.md#cold-start-and-station-pause).
The installed system still runs with suspend disabled.

## What ran

The [first test](https://git.4ray.co/jean/linux-shiba/src/commit/05a52b68d72e1270bf45b4768153b93f11eb02c2/drivers/soc/samsung/shiba-ram-s2idle.c)
uses a running architectural timer and the bounded CL0 watchdog
handoff. The [configuration](../pkgs/kernel-ram-sleep/config)
excludes block devices, PCI, networking, USB, CPUIdle and modules.
The bootloader supplies the stock device tree. Linux ignores external
ramdisks and starts one [static executable](../pkgs/kernel-ram-sleep/init.c).
It mounts sysfs, logs to USB-Cereal via `/dev/kmsg` and requests a
normal reboot on completion or a failed check. There is no SSH or
interactive console in this image.

The init program checks all nine CPUs and disables asynchronous
device suspend for this boot. It writes `freeze` to `/sys/power/state`
at each of six steps. The first three select `freezer`, `devices` and
`platform` in `pm_test`. Each returns after a five-second delay.
The platform control reaches the late and noirq device callbacks
and returns before the idle loop.

With `pm_test` set to `none`, the kernel arms one timer on the first
idle-loop check. It keeps the original deadline across spurious
wakeups. The callback records whether the kernel is in
`S2IDLE_STATE_ENTER` and calls `pm_system_wakeup()`. The end callback
drains the timer. The read-only `/sys/kernel/shiba_ram_wakes` count
advances only for an observed entry with a delay from 1900 ms to
under 2500 ms. The test stops after three attempts. The first profile
requires a confirmed watchdog feed with over 15 seconds left in the
60-second software feeding window.

## Watchdog core

The [second test](https://git.4ray.co/jean/linux-shiba/src/commit/f171a37b11b61773ba8e49e2be1209a95dd3bd23/drivers/watchdog/s3c2410_wdt.c)
uses the Samsung driver to adopt the running CL0 watchdog. With USB
absent the watchdog handoff itself selects the Zuma PMU driver before
platform devices appear. PID 1 mounts devtmpfs, checks the identity,
60-second timeout and nowayout flag, and holds `/dev/watchdog0` open
until restart. It reloads the counter once before each stage and reads
the remaining time on both sides of the state write.

The Zuma callbacks require the synchronous RAM suspend owner, active
hardware and 45 to 60 seconds remaining. They leave control and reset
routing alone. The freezer control skips device callbacks. For the
other five stages, serial must record both callbacks, including a
successful resume sample. The RAM test accepts new entries only in
the first 45 seconds of boot. These limits are specific to short
timer tests. A longer sleep could trigger a watchdog reset.

To exercise the driver paths on the host, run
`python3 -IB tests/watchdog-topology.py "$linux"` and
`python3 -IB tests/watchdog-sleep.py "$linux"` with the second kernel
revision. The tests cover stock and translated PMU nodes, invalid
watchdog states and the counter thresholds on entry and return.

## Reproduce the build

For the core watchdog build, use `linux-shiba` at
`f171a37b11b61773ba8e49e2be1209a95dd3bd23`. To reproduce the first
test, use `05a52b68d72e1270bf45b4768153b93f11eb02c2` and omit
`--core-watchdog`.

The host needs the usual kernel build tools, Python 3, LZ4,
`mkbootimg`, `unpack_bootimg` and an ARM64 compiler with static libc.
The measured cross build used GCC 16.2.0 and binutils 2.46. Use
absolute paths or put the tools on PATH. Omit `CROSS_COMPILE` for a
native ARM64 build and omit `STATIC_LIBDIR` if GCC finds libc.a.
Set `audit` to the [matching factory audit](stock-boot-audit.md#prepare-a-matching-boot-image)
and `linux` to the kernel checkout. Keep build artifacts outside both
repositories.

```sh
export CROSS_COMPILE=aarch64-unknown-linux-gnu-
export STATIC_LIBDIR=/absolute/path/to/arm64-static-libc/lib
work=$(mktemp -d)
bash tools/shiba-ram-sleep-build.sh --core-watchdog "$linux" "$work/build" "$audit" "$work/boot.img"
```

The builder checks the normalized configuration, embedded archive,
watchdog owner, ARM64 init and v4 image round trip. It has no device
access. Two clean core watchdog builds produced the same image.

| Profile | Bytes | Boot image SHA-256 |
| --- | ---: | --- |
| Boot feeder | 2,359,296 | `1a09c3d70c43b4ef638eab893ed4be54315657a50fb6f86dda0a9b8e118bc4cd` |
| Watchdog core | 2,387,968 | `5fed75d01bb4a0049b632be3ad69dccebb80158670d1314fbcc0889d3d970c47` |

## Handset results

Each test used a one-time bootloader transfer on the development Pixel
with [confirmed B](handheld.md#wi-fi-storage-trial) and the matching
2026121601 vendor boot pair. Both slots were successful. No slot
selection or partition flash was involved. The paired
[`shiba-boot` command](wlan-boot.md) remains specific to its own
images and slot A. Keep serial recording throughout a trial. The
temporary kernel can leave the display unchanged. If the timer does
not wake the kernel, recovery can require a watchdog or hardware reset.

For one private UART capture starting before the RAM kernel and
ending after the installed kernel starts, run
`python3 -IB tests/ram-sleep.py "$capture"`. The checker requires
ordered control and wake records, watchdog observations and a normal
restart. For the core profile it also checks the duration between
counter samples against the 24.576 MHz source divided by 176 and
128, allowing three ticks of error. It rejects reloads inside a
stage. The output contains only measurements.

### Boot feeder

| Stage | Timer to wake | Complete state write |
| --- | ---: | ---: |
| Freezer control | — | 5131 ms |
| Device control | — | 5152 ms |
| Platform control | — | 5152 ms |
| Idle 1 | 2024 ms | 2048 ms |
| Idle 2 | 2023 ms | 2052 ms |
| Idle 3 | 2015 ms | 2043 ms |

Serial recorded five watchdog feeds. The normal restart returned to
B with automatic unlock, USB management and Wi-Fi. All 36 boot ranges,
misc and both slot records matched the preflight. On the local peer
the phone sent 389 Mbit/s and received 909 Mbit/s after the return.
The wireless interface reported zero errors and drops.

### Watchdog core

| Stage | Timer to wake | Complete state write | Counter decrease in ticks |
| --- | ---: | ---: | ---: |
| Freezer control | — | 5151 ms | 5634 |
| Device control | — | 5152 ms | 5638 |
| Platform control | — | 5165 ms | 5653 |
| Idle 1 | 2008 ms | 2067 ms | 2272 |
| Idle 2 | 2002 ms | 2061 ms | 2267 |
| Idle 3 | 2002 ms | 2061 ms | 2267 |

The counter samples include serial output around the state write.
All five pairs of driver callbacks ran. The remaining time fell from
59 to 54 seconds on the device and platform controls, and from 59 to
57 seconds on each idle cycle. No reload occurred during any wait.

After the automatic restart, B unlocked and rejoined Wi-Fi. The phone
sent 402 Mbit/s and received 868 Mbit/s on the local peer. DNS, HTTPS
and time synchronization passed. The wireless interface reported
zero errors and drops. All 36 boot ranges, misc and both slot records
matched the preflight.

### Remaining work

The installed kernel still disables suspend. These tests leave CPU
residency, battery draw, physical wake, firmware sleep and Wi-Fi
resume open. Next, isolate the [Zuma pin controllers](pinctrl.md)
in RAM. Keep fixed regulators disabled to protect the UFS supply
and review pin-state restoration before exercising sleep. Before
adding PCI, account for shared clocks with UFS and the Wi-Fi
host's [active-host suspend guard](wlan-host.md#suspend-guard).
