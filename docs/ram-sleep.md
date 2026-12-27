# Shiba suspend-to-idle in RAM

The Pixel 8 completed three timer wakes on Linux 7.3-rc7 with the
standard suspend-to-idle path. This is an isolated baseline for work
on the [Wi-Fi client](wlan-driver.md#cold-start-and-station-pause).
The installed system still runs with suspend disabled.

## What ran

The [kernel test](https://git.4ray.co/jean/linux-shiba/src/commit/05a52b68d72e1270bf45b4768153b93f11eb02c2/drivers/soc/samsung/shiba-ram-s2idle.c)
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
under 2500 ms. The test stops after three attempts. Reads require a
confirmed watchdog feed with over 15 seconds left in the software
feeding window. This window lasts 60 seconds. The hardware watchdog
stays enabled.

## Reproduce the build

Use a clean checkout of `linux-shiba` at
`05a52b68d72e1270bf45b4768153b93f11eb02c2`.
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
bash tools/shiba-ram-sleep-build.sh "$linux" "$work/build" "$audit" "$work/boot.img"
```

The builder checks the normalized configuration, embedded archive,
ARM64 init and v4 image round trip. It has no device access. The
measured image was 2,359,296 bytes with SHA-256
`1a09c3d70c43b4ef638eab893ed4be54315657a50fb6f86dda0a9b8e118bc4cd`.

## Handset result

This was a one-time bootloader transfer on the development Pixel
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
restart. It prints only durations and the feed count.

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

These measurements establish the idle wait and resume sequence.
They leave CPU residency, battery draw, physical wake, deep firmware
sleep and Wi-Fi resume open. The next hardware comparison should
keep the root in RAM and bring back the installed watchdog driver.
Before adding PCI, account for the Wi-Fi host's shared clocks with
UFS and its [active-host suspend guard](wlan-host.md#suspend-guard).
