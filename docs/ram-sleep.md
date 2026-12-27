# Shiba suspend-to-idle in RAM

Five Linux 7.3-rc7 builds each completed three timer wakes on the
Pixel 8. The second build added the installed watchdog driver. The third
added 13 pin controllers and verified all 56 GPIO banks before and
after sleep. The fourth paused and resumed read-only storage with
the UFS link active. The fifth put the link in Hibern8 while the
storage device stayed powered. These tests establish a baseline for the
[Wi-Fi client](wlan-driver.md#cold-start-and-station-pause).
The installed system still runs with suspend disabled.

## What ran

The [first test](https://git.4ray.co/jean/linux-shiba/src/commit/05a52b68d72e1270bf45b4768153b93f11eb02c2/drivers/soc/samsung/shiba-ram-s2idle.c)
uses a running architectural timer and the bounded CL0 watchdog
handoff. The [common configuration](../pkgs/kernel-ram-sleep/config)
excludes PCI, networking, USB, CPUIdle and modules. The first three
profiles also [exclude block devices](../pkgs/kernel-ram-sleep/no-block.config).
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

## Pin controller setup

The [third kernel](https://git.4ray.co/jean/linux-shiba/src/commit/00e4841747e528243c23d842986e7c356e850930/drivers/pinctrl/samsung/pinctrl-samsung.c)
registers the [Zuma pin controllers](pinctrl.md) using the stock
device tree. It leaves external IRQ handlers unregistered and rejects
GPIO requests, pin mux changes and pin configuration access. Both
late suspend and early resume require the synchronous RAM test owner.
There is no pad power transition in this experiment. The callbacks
skip the generic clock and pin register accesses and log the bank
and pin counts. Fixed regulators stay disabled to protect the
`ufs-vcc` supply.

PID 1 checks the bound platform devices before the freezer control and
after each of the six stages. For every controller it compares each
GPIO chip's `of_node` with an expected child of that controller by
filesystem device and inode. The [bank map](../tests/fixtures/zuma-pinctrl.json)
comes from the existing pinctrl audit. GPIO chip numbering and probe
order can vary. The serial checker also requires an entry and return
record for every controller on the platform control and each idle
cycle. The freezer and device controls end before late suspend.

Run `python3 -IB tests/ram-pinctrl.py` to exercise the init check on a
temporary model. Run `python3 -IB tests/pinctrl-ranges.py "$linux"`
to test failed-probe cleanup in the Samsung driver. A partial probe
can leave banks without ranges. The driver now removes only the
ranges it added.

## Read-only UFS setup

The [fourth kernel](https://git.4ray.co/jean/linux-shiba/src/commit/b6309b8e66a6b2d41c52a6bae335a520fa155972/drivers/ufs/core/ufshcd.c)
brings up the [UFS host](ufs-read-only-stage71.md) without USB. The
watchdog adapts the PMU node before UFS checks the stock topology.
The [storage configuration](../pkgs/kernel-ram-sleep/ufs.config) selects
the shared disk read-only policy and SCSI filter before DMA. All write
exceptions, SG, BSG, RPMB and inline encryption stay disabled. UFS
initialization and normal shutdown still change device and link state.

The first attempt left both the pins and VCC alone. UFS failed link
startup. Applying the two stock HSI2 pin groups alone also failed.
Both attempts stopped before any test read or suspend. On the second
attempt, reference clock GPH5-0 went from function 1 to 2 and reset
GPH5-1 was already at function 2.

The working image also enables the stock fixed regulator. Its RAM
device tree adds `regulator-boot-on` to avoid an initial low request
and `regulator-always-on` to keep the supply enabled. The GPIO
driver permits only GPP0-1 on the verified controller to be driven
high. It checks the function and data registers after setup. Pin
configuration is limited to the nine stock fields on GPH5-0 and GPH5-1.
These checks concern digital controls. They do not measure rail voltage.

The UFS device and host callbacks require the synchronous RAM test
owner, an operational host, an active device and link, and no
outstanding requests. The SCSI layer quiesces and resumes I/O. The
test keeps the link active because even UFS power level zero reaches
the vendor reset hook. It leaves the clocks and PHY running, prevents
runtime suspend and skips the periodic UFS RTC update.

[PID 1](../pkgs/kernel-ram-sleep/ufs.h) verifies all four LUNs by
controller, SCSI address, size, logical sector size and read-only state.
It checks the device number of the opened block node. Each sample uses
one 4096-byte `O_DIRECT` read at LBA 1 on LUN 0. The GPT signature
must match and all bytes must equal the first sample held in RAM.
The block counters must advance by one read and eight 512-byte sectors.
Any writes, discards, flushes or outstanding I/O fail the check.
No partitions are mounted and no header contents are logged.

Run `python3 -IB tests/ram-ufs.py` for the direct-read model and
`python3 -IB tests/ram-ufs-pins.py "$linux"` for the compiled pin and GPIO
policies. The host tests use synthetic disk metadata and a scratch file.

## Manual UFS Hibern8

The [fifth kernel](https://git.4ray.co/jean/linux-shiba/src/commit/9cd415ad275f3c77d0ebf1a339f259defebf5e1e/drivers/ufs/core/ufshcd.c)
uses the same read-only storage configuration with one additional
option, `CONFIG_SHIBA_RAM_UFS_HIBERN8`. It keeps VCC on and the
device in active power mode. The host requests Hibern8 on the link
after SCSI quiesces. The normal Exynos callbacks stop local link
clocks after entry and restore them before exit. Automatic Hibern8
remains disabled by the Zuma quirk.

All UIC power indications share a completion. The test also checks
which interrupt arrived, requiring `0x40` on entry and `0x20` on exit.
If the command succeeds but the entry interrupt fails validation, the
host tries to exit immediately because a failed suspend callback gets
no matching resume. A timeout invalidates the run even if the normal
driver accepts a late completion.

A resume error can leave a successful write to `/sys/power/state`.
Before each direct read PID 1 therefore checks the host's read-only
`shiba_h8_cycles` attribute. It must report zero at startup and after
the freezer control, then one through five after the remaining stages.
The attribute requires an active link, no host reset and an exact
match with the driver's Hibern8 exit count. The UART checker also
verifies the position of each interrupt record within its PM cycle.

Run `python3 -IB tests/ram-hibern8.py "$linux"` for the host model.
It compiles the driver callbacks and interrupt accounting against a
simulated controller and injects bad interrupts, timeouts, reset and
rollback failures. The direct-read model checks that an unexpected
cycle count stops PID 1 before another read.

## Reproduce the build

Use the kernel revision and builder option for the desired test.

| Profile | linux-shiba commit | Option |
| --- | --- | --- |
| Boot feeder | `05a52b68d72e1270bf45b4768153b93f11eb02c2` | Omit |
| Watchdog core | `f171a37b11b61773ba8e49e2be1209a95dd3bd23` | `--core-watchdog` |
| Pin controllers | `00e4841747e528243c23d842986e7c356e850930` | `--pinctrl` |
| Read-only UFS | `b6309b8e66a6b2d41c52a6bae335a520fa155972` | `--ufs` |
| Manual UFS Hibern8 | `9cd415ad275f3c77d0ebf1a339f259defebf5e1e` | `--hibern8` |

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
bash tools/shiba-ram-sleep-build.sh --hibern8 "$linux" "$work/build" "$audit" "$work/boot.img"
```

The builder checks the normalized configuration, embedded archive,
watchdog owner, ARM64 init and v4 image round trip. It has no device
access. Two clean builds matched for each of the last four profiles.

| Profile | Bytes | Boot image SHA-256 |
| --- | ---: | --- |
| Boot feeder | 2,359,296 | `1a09c3d70c43b4ef638eab893ed4be54315657a50fb6f86dda0a9b8e118bc4cd` |
| Watchdog core | 2,387,968 | `5fed75d01bb4a0049b632be3ad69dccebb80158670d1314fbcc0889d3d970c47` |
| Pin controllers | 2,387,968 | `5a01ca740f076e24a76e0da6149787d6658fcb7aa12ece14ff2059444a88cc06` |
| Read-only UFS | 2,805,760 | `647bd5fbc535179d78600c5b3e5048cbf56adbb1e72efe2dec629cf0d630bcd7` |
| Manual UFS Hibern8 | 2,805,760 | `20e55648483dbcce8a8ae841845d9ca340bb108c5f4b70922bd674a2be69c7c1` |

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
restart. When the watchdog core is enabled it also checks the duration
between counter samples against the 24.576 MHz source divided by 176 and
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

### Pin controllers

| Stage | Timer to wake | Complete state write | Counter decrease in ticks |
| --- | ---: | ---: | ---: |
| Freezer control | — | 5142 ms | 5624 |
| Device control | — | 5179 ms | 5668 |
| Platform control | — | 5339 ms | 5843 |
| Idle 1 | 2028 ms | 2254 ms | 2476 |
| Idle 2 | 2023 ms | 2248 ms | 2471 |
| Idle 3 | 2023 ms | 2249 ms | 2471 |

All seven inventory checks matched. Serial recorded 52 suspend and
52 resume callbacks with the expected distribution of 203 pins across
56 banks. The complete times include 26 controller messages per
late suspend and early resume pair. They do not measure wake latency
in a production kernel.

B unlocked and joined Wi-Fi automatically after the restart. The phone
sent 679 Mbit/s and received 874 Mbit/s on the local peer. The wireless
interface reported zero errors and drops. DNS, HTTPS, time synchronization
and the USB management route passed. All 36 boot ranges, misc and both
slot records matched the preflight.

### Read-only UFS

Two separate RAM boots used the same image. On each boot GPP0-1
read low, then high after the driver selected output high. A second
enable request read high before and after. GPH5-0 switched from 1 to
2 and GPH5-1 stayed at 2. Both links reached HS-G4 on two lanes.

| Stage | Timer to wake, run 1 / 2 | Complete state write, run 1 / 2 | Counter decrease, run 1 / 2 |
| --- | ---: | ---: | ---: |
| Freezer control | — | 5155 / 5155 ms | 5639 / 5639 |
| Device control | — | 5247 / 5247 ms | 5741 / 5741 |
| Platform control | — | 5399 / 5399 ms | 5908 / 5908 |
| Idle 1 | 2010 / 2010 ms | 2313 / 2313 ms | 2542 / 2542 |
| Idle 2 | 2010 / 2014 ms | 2308 / 2308 ms | 2536 / 2536 |
| Idle 3 | 2014 / 2026 ms | 2308 / 2308 ms | 2535 / 2536 |

On each boot the host and device completed five suspend/resume
pairs. All four LUNs were read-only at every check. The seven reads
per boot matched within that boot. Counters showed zero writes,
discards and flushes. The serial checker rejected both failed
startup attempts and 41 altered versions of each successful capture.

After both restarts, B unlocked automatically and Wi-Fi reconnected.
The phone sent 729 and 325 Mbit/s and received 911 and 881 Mbit/s
on the local peer, respectively. Both checks passed DNS and HTTPS,
with zero wireless interface errors or drops. Time synchronized,
USB management worked and all 36 boot ranges, misc and both slot
records matched the preflight on each return.

### Manual Hibern8 results

Both one-time boots used the same image. The device and platform
controls and all three timer wakes produced the expected interrupt
pair. The freezer control left the exit counter at zero.

| Stage | Timer to wake, run 1 / 2 | Complete state write, run 1 / 2 | Counter decrease, run 1 / 2 |
| --- | ---: | ---: | ---: |
| Freezer control | — | 5153 / 5153 ms | 5636 / 5636 |
| Device control | — | 5247 / 5247 ms | 5742 / 5742 |
| Platform control | — | 5396 / 5428 ms | 5904 / 5939 |
| Idle 1 | 2003 / 2007 ms | 2311 / 2311 ms | 2539 / 2538 |
| Idle 2 | 2011 / 2011 ms | 2305 / 2305 ms | 2533 / 2533 |
| Idle 3 | 2015 / 2015 ms | 2305 / 2305 ms | 2532 / 2533 |

All four LUNs stayed read-only. Each boot completed seven matching
direct reads with zero writes, discards or flushes in the counters.
The serial checker rejected 51 altered copies of each trace. These
included missing or incorrect interrupt records, a stale exit count,
a power command timeout and a host reset.

Both restarts returned to confirmed B with automatic unlock and
Wi-Fi association. The phone sent 638 and 793 Mbit/s and received
928 and 872 Mbit/s on the local peer. DNS and HTTPS passed with zero
wireless interface errors or drops. All 36 boot ranges, misc and
both slot records matched on each return.

### Remaining work

The installed kernel still disables suspend. The next storage test
can pair device sleep with explicit Hibern8 while keeping VCC on.
The read-only SCSI filter already permits the data-less active and
sleep commands. Keep the RAM root and verify the device returns to
active mode before each read. These tests leave recovery of a mounted
writable root and any battery savings unverified.

Before adding PCI, account for shared clocks with UFS and the Wi-Fi
host's [active-host suspend guard](wlan-host.md#suspend-guard).
Pad retention, external interrupt delivery, physical wake, CPU
residency, battery draw, firmware sleep and Wi-Fi resume remain open.
