# Shiba suspend-to-idle in RAM

Thirteen Linux 7.3-rc7 builds each completed three timer wakes on the
Pixel 8. The second build added the installed watchdog driver. The third
added 13 pin controllers and verified all 56 GPIO banks before and
after sleep. The fourth paused and resumed read-only storage with
the UFS link active. The fifth put the link in Hibern8 while the
device remained active. The sixth also requested device sleep, woke
the device and checked its active power mode before each read.
The seventh stopped the Wi-Fi PCIe host before sleep. The eighth
also restarted it on the same boot after three timer wakes and a
successful storage read. The ninth checked host DMA mappings and
a masked interrupt vector on both enumerations. The tenth ran the
[Broadcom client](wlan-driver.md) through attachment, MSI setup and
cleanup both before sleep and after the final storage read. The
eleventh started firmware with the interface down and verified
interrupt delivery and DMA shutdown on both enumerations. The twelfth
associated with an isolated access point on each enumeration, tested
bidirectional traffic, disconnected and shut down the host. The
thirteenth repeated that sequence eight times on a single boot.
The [fourteenth profile](#kernel-comparison) compares task freezes on
7.3-rc7 and 7.3.11. It leaves the devices awake throughout the test.
The [fifteenth profile](#spare-batch-checks) tracks changes to SLUB
spare batches during the same workload on 7.3.11.
The [sixteenth profile](#reconnecting-between-timed-wakes) reconnects
Wi-Fi after each timer wake and shuts it down before the next sleep.
The [seventeenth profile](#measuring-station-departures) records how
the driver completes each disconnect on that same schedule.
The [eighteenth profile](#waiting-for-join-completion) requires a
successful firmware join notification before requesting disconnect.
The [awake side key profile](#awake-side-keys) isolates button input
from storage, Wi-Fi and system suspend.
The [Power wake profile](#power-wake-from-suspend-to-idle) woke on the
physical Power interrupt after a successful timer control.
The [combined test](#power-wake-with-read-only-ufs) adds UFS device
sleep and verifies a direct read after each wake.
The [display test](#display-blanking-and-redraw) also checks the
inherited panel brightness and draws a fresh frame after wake.
The [SPI host test](#spi20-host-suspend) runs two timer wakes with
the touchscreen controller's SPI bus empty.
The [ACPM test](#acpm-communication-across-suspend) checks that the
power management firmware can still read the S2MPG14 after each wake.
The [PMIC driver test](#samsung-pmic-driver) repeats those reads
through the register map used by the Samsung driver.
The [touchscreen supply test](#touchscreen-supply-controls) also
checks the two supply control registers across both timer wakes.
The [regulator test](#touchscreen-regulator-registration) performs
those checks with the Linux regulator driver bound and writes blocked.
The [consumer test](#touchscreen-resource-acquisition) also claims the
reset GPIO and reads both supplies through the regulator consumer API.
The [reset test](#holding-touchscreen-reset-low) holds that line low
as an output while the supplies stay disabled.
The [power test](#cycling-the-touchscreen-supplies) cycles both supplies
with reset asserted and verifies that they are off before each sleep.
The [reset release test](#releasing-reset-while-powered) briefly lets the
touch controller start during each powered interval.
The [identity test](#reading-the-touchscreen-identity) reads the
controller's version record once per interval and compares the replies.
The [tap test](#one-tap-after-the-second-wake) adds the touchscreen's
runtime interrupt and checks a press and release after the second wake.
The [Goodix input test](#goodix-input-across-suspend) checks the same
tap through the Berlin driver and the Linux input subsystem.
The [combined input test](#power-wake-with-the-goodix-driver) uses
Power for the second wake and checks for a fresh tap after resume.
The [idle USB peripheral test](#idle-usb-peripheral) adds the DWC3
controller and both USB PHYs to the UFS device sleep test.
The [USB loopback test](#usb-loopback-across-suspend) then checks a
transfer in each direction before suspend and after each resume.
The [RNDIS test](#usb-networking-across-suspend) checks the same path
with the handheld's USB network configuration and a fresh SSH connection
at each checkpoint.
The [USB-C alert test](#usb-c-alert-across-suspend) adds the installed
handset's fixed-sink driver while the cable stays attached.
The [replug test](#physical-usb-replug-after-resume) checks the first
detach and reconnect after the final wake.
The [managed sink test](#suspend-with-a-managed-usb-c-sink) moves the
same replug ahead of the first device suspend.
The [combined Power wake test](#power-wake-with-touch-and-usb)
keeps the original cable attachment while exercising the display,
Goodix input, keys and storage together with USB networking.
The [7.3.11 repeat test](#linux-7311-suspend-to-idle-results) completed
three timed wakes with the installed root closed, then returned to the
installed 7.3.11 system. The installed system still runs with suspend
disabled.

## What ran

The [first test](https://git.4ray.co/jean/linux-shiba/src/commit/05a52b68d72e1270bf45b4768153b93f11eb02c2/drivers/soc/samsung/shiba-ram-s2idle.c)
uses a running architectural timer and the bounded CL0 watchdog
handoff. The [common configuration](../pkgs/kernel-ram-sleep/config)
excludes CPUIdle and modules. Profiles 1 through 35
[exclude USB](../pkgs/kernel-ram-sleep/no-usb.config). The first nine profiles also
[exclude networking](../pkgs/kernel-ram-sleep/no-net.config).
The first six profiles
[exclude PCI](../pkgs/kernel-ram-sleep/no-pci.config). The first three
profiles also [exclude block devices](../pkgs/kernel-ram-sleep/no-block.config).
Profiles 19 and 20 inherit those three exclusions from profile 3.
Profiles 21 through 42 enable read-only block devices and exclude PCI.
Only profiles 38 through 42 in this group enable networking.
The bootloader supplies the stock device tree. Linux ignores external
ramdisks and starts a [static init program](../pkgs/kernel-ram-sleep/init.c).
It mounts sysfs, logs to USB-Cereal via `/dev/kmsg` and requests a
normal reboot on completion or a failed check. There is no interactive
console. Profiles 38 through 42 accept SSH, limited to a fixed echo command.
Each station profile also mounts
procfs and runs the three station programs from RAM.

The init program checks all nine CPUs and disables asynchronous
device suspend for this boot. Profiles 1–13 write `freeze` to
`/sys/power/state` at each of six steps. The first three select `freezer`, `devices` and
`platform` in `pm_test`. Each returns after a five-second delay.
The platform control reaches the late and noirq device callbacks
and returns before the idle loop.

For the three timed wakes with `pm_test` set to `none`, the kernel
arms one timer on the first idle-loop check. It keeps the original deadline across spurious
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

For the timer tests the Zuma callbacks require the synchronous RAM suspend owner, active
hardware and 45 to 60 seconds remaining. They leave control and reset
routing alone. The freezer control skips device callbacks. For the
other five stages, serial must record both callbacks, including a
successful resume sample. The RAM test accepts new entries in
the first 45 seconds of boot, extended to 70 seconds for profiles 16–18
to fit two additional Wi-Fi sessions. These limits are specific to short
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

## Awake side keys

Profile 19 qualifies GPIO input before testing Power as a wake source.
It uses profile 3's watchdog and pin controllers. Linux rejects suspend
in this profile. It has no block devices, PCI, network, USB gadget or
fixed regulators. The display can keep showing an old image throughout
the test. Use a private serial capture to follow it.

This profile requires Linux 7.3.11 with `SHIBA_RAM_SIDE_KEYS`. The kernel
permits the ALIVE inputs for Volume Up, Volume Down and Power and their
three individual interrupt routes. It preserves the inherited pad bias
and interrupt filters. PID 1 disables the gpio-keys wake attribute when
enabled because the driver's shutdown path also calls its suspend
callback. The regular Zuma IRQ chip has no hardware wake callback.

Run the host controls against the matching source. Prepare the cross
compiler, audit and private working directory as described in
[Reproduce the build](#reproduce-the-build).

```sh
python3 -IB tests/ram-side-key-pins.py "$linux"
python3 -IB tests/ram-side-keys.py
python3 -IB tests/ram-boot-releases.py
bash tools/shiba-ram-sleep-build.sh --side-keys "$linux" "$work/build" "$audit" "$work/boot.img"
```

Use a temporary boot with a verified installed return image. Leave
USB-Cereal attached. Release all buttons before booting. PID 1 expects
gpio-keys to own the only input device, `input0/event0`, and verifies
that all three keys start released. At `shiba-ram-init: keys ready`,
briefly press and release Volume Up, Volume Down and Power in that order.
PID 1 waits up to three minutes for the first event, refreshing the
watchdog every 15 seconds. It then allows 30 seconds to finish the sequence.
Each transition needs a separate input report. Missing, repeated or unexpected keys,
dropped reports and timeouts fail the trial. PID 1 requests a reboot
after either result.

Record through the installed kernel's banner. Check that both pin
inventories passed, all six key events arrived, the watchdog counted
down and no PM entry or wake occurred.

```sh
python3 -IB tests/ram-sleep.py "$capture" --installed-release 7.3.11
```

The first 30-second trial timed out before a press. With the longer
wait, the first press arrived about 37 seconds after startup. Linux
received all six transitions in 4.528 seconds. Both pin inventories
matched and the wake count stayed zero.

## Power wake from suspend-to-idle

Profile 20 adds only `CONFIG_SHIBA_RAM_KEY_WAKE` and a different
release suffix to the profile 19 kernel configuration. The RAM init
keeps one input descriptor open. It checks a two-second timer wake
with button wake disabled, then waits for a Volume Up press and release.
Only Power is armed as a button wake source for the second sleep.
The interrupt controller keeps its inherited ALIVE route. The
experiment leaves the PMU masks alone.

```sh
python3 -IB tests/ram-power-irq.py "$linux"
python3 -IB tests/ram-power-wake.py
bash tools/shiba-ram-sleep-build.sh --power-wake "$linux" "$work/build" "$audit" "$work/boot.img"
```

Boot the temporary image over USB with serial recording. At
`shiba-ram-init: start ready`, press and release Volume Up. Count
five seconds from release, briefly press Power and release it.
Leave the leads connected for the normal reboot. Check the serial
capture with the same command as for the awake test.

The first freeze must start within 12 seconds of boot. PID 1 allows
up to three minutes for Volume Up and refreshes the watchdog every
15 seconds during the wait. The second freeze must start before
200 seconds of uptime. Both require at least 55 seconds on the
watchdog at device suspend. Only the second resume allows as little
as 30 seconds remaining. The wake counter is readable for 230 seconds.

The second attempt has a 22-second fallback. A passing trace needs a
Power edge on the armed `gpa4-0` child while Linux reports
`S2IDLE_STATE_ENTER`, the same positive IRQ from the PM core and
no fallback firing. PID 1 checks the press and release after resume,
including the case where a short press arrives in one input report.
The trial excludes block devices, USB gadget, display and networking.

The first run completed the timer control and timed out waiting for
Volume Up. It never entered the second sleep. The same image passed
both stages on the next boot.

| Wake source | First idle check to wake event | Entire freeze request | Watchdog before and after |
| --- | ---: | ---: | ---: |
| Timer | 2019 ms | 2244 ms | 59 s → 57 s |
| Power | 7494 ms | 7725 ms | 59 s → 52 s |

The Power interrupt and `pm_wakeup_irq` both reported IRQ 19 on this
boot. The fallback timer never fired. The input device delivered one
press and one release. All 13 pin controllers suspended and resumed
in each stage, and all 56 banks passed the inventory checks. The
idle interval includes the wait for the person pressing Power.

The normal restart returned to confirmed B with automatic disk unlock,
Phosh, USB and Wi-Fi. All 36 boot ranges matched. This proves a physical
wake in the isolated kernel. The installed kernel still disables suspend.

## Power wake with read-only UFS

Profile 21 combines the timer and Power sequence from profile 20 with
[UFS device sleep](#ufs-device-sleep). The kernel requires Hibern8 and
device sleep when the RAM side keys have block storage. No disk is
mounted. The encrypted root stays closed until the installed kernel
boots again. Keep USB-Cereal attached for the entire test.

```sh
python3 -IB tests/ram-ufs-pins.py "$linux"
python3 -IB tests/ram-side-key-pins.py "$linux"
python3 -IB tests/ram-hibern8.py "$linux" --device-sleep
python3 -IB tests/ram-ufs.py
python3 -IB tests/ram-side-keys.py
python3 -IB tests/ram-power-wake.py
bash tools/shiba-ram-sleep-build.sh --power-wake-ufs "$linux" "$work/build" "$audit" "$work/boot.img"
```

Use a temporary USB boot. Wait for `shiba-ram-init: start ready` after
the timer control, press and release Volume Up, then wait five seconds
and briefly press and release Power. Record through the next kernel
banner. Check the private capture with
`python3 -IB tests/ram-sleep.py "$capture" --installed-release 7.3.11`.

Both sleeps suspend the storage host. The expected Hibern8 exit counts
are 0, 1 and 2 before the three reads. At each checkpoint PID 1 checks
that all four logical units are read-only and the controller reports
active mode. It reads the same 4096-byte GPT header with direct I/O,
compares it in RAM and checks that the read counters advanced exactly
once. Only the result goes to the console.

On the Pixel, the timer control and Power wake both passed. The
storage device completed both sleep and active commands. The link
entered and exited Hibern8 twice, with the expected interrupt on
each transition. The 4096-byte reads matched before sleep, after
the timer wake and after the Power wake.

| Wake source | First idle check to wake event | Entire freeze request | Hibern8 exits | Watchdog before and after |
| --- | ---: | ---: | ---: | ---: |
| Timer | 2015 ms | 2315 ms | 1 | 59 s → 57 s |
| Power | 5421 ms | 5722 ms | 2 | 59 s → 54 s |

PID 1 refreshed the watchdog eight times while waiting for Volume
Up. The Power child and the PM core both reported IRQ 20 on this
boot. The fallback never fired. The time to the Power event includes
the wait for the press. This test excludes mounted disk filesystems,
display, touch, Wi-Fi and USB data.

The Pixel restarted normally from confirmed B, unlocked the encrypted
root automatically and started Phosh and Wi-Fi. The USB echo, Wi-Fi DNS
and HTTPS checks passed. Both slot records and all 36 boot ranges
matched the checks before the temporary boot.

## Display blanking and redraw

Profile 22 adds the stock framebuffer and Shoreline panel to
[profile 21](#power-wake-with-read-only-ufs). It uses the bootloader's
mode and DSI link. The kernel reserves the inherited scanout before
the linear map is built. It checks both display register samples and
requires a bound framebuffer driver before registering the backlight.
DRM selects the I2C core. The image verifier rejects I2C adapters and
userspace I2C access. There is no touchscreen driver in this test.

Before device suspend, the kernel reads the inherited brightness,
sets it to zero and reads back zero. After device resume it checks
that the panel still reports zero, restores the initial value and
reads it back. A failed blank stops suspend. Even a partially completed
blank triggers a restore attempt. Failed verification prevents the
kernel from counting a successful wake.

PID 1 checks the dimensions and pixel layout of the simpledrm client
before writing. It reads back all 1080 × 2400 pixels, checks the active
connector and reads the brightness from the panel. The framebuffer
check covers the client buffer. A visual check covers the path to
the panel. The test keeps the PHY and clocks in their inherited state
and makes no measurement of power consumption.

```sh
python3 -IB tests/shiba-dsim-brightness.py "$linux"
python3 -IB tests/ram-display-pm.py "$linux"
python3 -IB tests/ram-side-keys.py
python3 -IB tests/ram-power-wake.py
bash tools/shiba-ram-sleep-build.sh --power-wake-display "$linux" "$work/build" "$audit" "$work/boot.img"
```

Start a private serial capture and use a one-time USB boot. Wait for
`shiba-ram-init: start ready` after the two-second timer control.
The screen should be blue. Press and release Volume Up. Wait five
seconds with the screen dark, then press and release Power. Look for
a green screen before the automatic restart. Keep USB-Cereal attached
and check the capture through the installed boot with
`python3 -IB tests/ram-sleep.py "$capture" --installed-release 7.3.11`.

On the first run, the timer woke Linux in 2031 ms. The full suspend
request took 2347 ms. The panel reported 1432 before sleep, zero
after blanking and 1432 after resume. Both blue frame checks and both
read-only UFS reads passed. The three-minute wait expired after 11
watchdog refreshes without a Volume Up release. The checker rejected
the incomplete run. The Pixel restarted into confirmed B and passed
automatic unlock, Phosh, USB echo, Wi-Fi DNS and HTTPS checks. Both
slot records and all 36 boot ranges matched.

The repeat with the identical image passed both wakes. The screen
was blue after the timer control, went dark after Volume Up and
showed green after Power. The Power key and PM core both reported
IRQ 20. PID 1 received one press and one release. The 22-second
fallback did not fire.

| Wake source | First idle check to wake event | Entire freeze request | Panel brightness | Frame after wake |
| --- | ---: | ---: | --- | --- |
| Timer | 2007 ms | 2335 ms | 1432 → 0 → 1432 | Blue |
| Power | 7212 ms | 7544 ms | 1432 → 0 → 1432 | Green |

The Power interval includes the wait for the button press. Both
cycles completed UFS device sleep and Hibern8 entry and exit. All
three 4096-byte direct reads matched. All 13 pin controllers and
56 banks passed the checks on both wakes.

The Pixel returned to confirmed B with automatic disk unlock, Phosh
and the on-screen keyboard running. The 1 MiB USB echo and Wi-Fi DNS
and HTTPS checks passed. Both slot records and all 36 boot ranges
matched again. The installed system still has suspend disabled.

## SPI20 host suspend

Profile 23 adds the USI2_HSI0 parent and its SPI20 controller to the
[display test](#display-blanking-and-redraw). It uses the inherited
clocks. The kernel permits this combination with system sleep only
in the isolated RAM test. It disables the Goodix child and refuses
SPI peripheral setup and message preparation. No touchscreen supply,
reset, interrupt or transfer is requested.

Before the first sleep and after each wake, PID 1 checks that exactly
one SPI controller is registered. It follows the sysfs links from
the SPI class, platform driver and USI parent to the same controller,
without assuming a Linux bus number. The SPI device list must be empty.
Both cycles use a two-second timer. Key wake stays disabled, both freeze
requests must start within 12 seconds of boot and PID 1 restarts the
phone automatically. Keep USB-Cereal attached and leave the buttons alone.

```sh
python3 -IB tests/ram-spi-host.py "$linux"
python3 -IB tests/usi-zuma.py "$linux"
python3 -IB tests/spi20-topology.py "$linux"
python3 -IB tests/spi20-clock-trace.py "$linux"
python3 -IB tests/ram-power-wake.py
bash tools/shiba-ram-sleep-build.sh --spi-host "$linux" "$work/build" "$audit" "$work/boot.img"
```

After the one-time USB boot, check the private serial capture through
the return to the installed kernel with
`python3 -IB tests/ram-sleep.py "$capture" --installed-release 7.3.11`.
The checker requires the host to suspend before the pin controllers,
the USI parent to preserve its OPTION register during the noirq resume
callback and the host to resume after all 13 pin controllers.

The Pixel completed both cycles. All three inventories found one
controller and zero SPI devices. The USI parent read OPTION as
`0x00000001` at probe and after each wake. The display returned to
brightness 1432 twice. Both UFS sleep and Hibern8 cycles completed
and all three direct reads matched.

| Cycle | Timer to wake | Entire freeze request | Watchdog before and after |
| --- | ---: | ---: | ---: |
| 1 | 2028 ms | 2362 ms | 59 s → 57 s |
| 2 | 2020 ms | 2365 ms | 59 s → 57 s |

The automatic restart returned to confirmed B. Disk unlock, Phosh,
the 1 MiB USB echo and Wi-Fi DNS and HTTPS checks passed. Both slot
records and all 36 boot ranges matched their pre-test values.

This covers the controller callbacks with an empty bus. Testing
communication with the touchscreen after resume still requires
the Goodix device, its power supplies, reset and interrupt line.

## ACPM communication across suspend

Profile 24 adds the Zuma ACPM firmware protocol to the SPI20 test.
PID 1 requests the [S2MPG14 chip ID](pmic-id.md) from the main ACPM
bus before the first suspend and after each timer wake. Each request
uses IPC channel 2 and Speedy channel 0 to read register `0x0b` in
the common bank. The firmware must return success and the ID must
equal `0x03`. A failed request ends the test.

The reader accepts one request per step while Linux is awake and
the completed wake count matches the attempt count. The window
closes 30 seconds after boot. The driver submits requests through
shared memory and rings the mailbox directly. It sends no PMIC
writes, leaves the PMIC children unpopulated and never calls the
firmware from a suspend or resume callback.

```sh
python3 -IB tests/ram-acpm-read.py "$linux"
python3 -IB tests/ram-spi-host.py "$linux"
python3 -IB tests/ram-power-wake.py
bash tools/shiba-ram-sleep-build.sh --acpm-read "$linux" "$work/build" "$audit" "$work/boot.img"
```

Keep USB-Cereal attached and leave the buttons alone. After the
automatic restart, run
`python3 -IB tests/ram-sleep.py "$capture" --installed-release 7.3.11`.
The checker requires the firmware's 16 channel descriptors before
PID 1 starts and one matching ID immediately after each SPI inventory.

All three ID checks passed on the Pixel. Each cycle restored the panel
to brightness 1432, resumed the empty SPI bus and completed a direct
read from read-only UFS after device sleep and Hibern8.

| Cycle | Timer to wake | Entire freeze request | Watchdog before and after |
| --- | ---: | ---: | ---: |
| 1 | 2000 ms | 2326 ms | 59 s → 57 s |
| 2 | 2012 ms | 2362 ms | 59 s → 57 s |

Confirmed B unlocked automatically. Phosh, the 1 MiB USB echo and
Wi-Fi DNS and HTTPS checks passed. Both slot records and all 36 boot
ranges matched their pre-test values. The test covers communication
with the PMIC. Touchscreen power sequencing remains untested here.

## Samsung PMIC driver

Profile 25 uses the same timer and ID checks as profile 24. This time
the normal Shiba ACPM bus driver prepares the live device tree and the
Samsung multifunction device (MFD) driver creates the regulator child.
The test driver binds to that child in place of the regulator driver.
It checks the parent is the main S2MPG14 with no IRQ assigned, then
uses the parent's uncached `common` register map. That map allows
reads only from the chip ID register and rejects writes.

PID 1 waits up to one second for the asynchronous probe to expose the
reader before the first request. The serial checker requires both
buses' setup records and a single successful map lookup before the
first ID reply.

The first run returned all three IDs but failed the serial check.
The default PMIC pin state requested the `SMPL_WARN` interrupt mux
on `gpa9-4`. The RAM pin controller rejected it with `-EBUSY`. This
profile has no PMIC interrupt handler. Its bus driver now checks that
the only state is the expected default for that one pin, then removes
the two pinctrl properties from the live PMIC node before probe. It
preserves the inherited mux. The installed kernel and device tree on
storage are unchanged. The checker rejects a repeat of the conflict.

```sh
python3 -IB tests/ram-acpm-read.py "$linux"
python3 -IB tests/s2mpg14-access.py "$linux"
python3 -IB tests/s2mpg14-mfd.py "$linux"
python3 -IB tests/ram-spi-host.py "$linux"
python3 -IB tests/ram-power-wake.py
bash tools/shiba-ram-sleep-build.sh --acpm-mfd "$linux" "$work/build" "$audit" "$work/boot.img"
```

Keep USB-Cereal attached through the automatic restart and check the
capture with `python3 -IB tests/ram-sleep.py "$capture" --installed-release 7.3.11`.

The Pixel returned the expected ID on all three reads through the
Samsung driver. Neither test enables the touchscreen supplies.

| Cycle | Timer to wake | Entire freeze request | Watchdog before and after |
| --- | ---: | ---: | ---: |
| 1 | 2008 ms | 2342 ms | 59 s → 57 s |
| 2 | 2020 ms | 2354 ms | 59 s → 57 s |

Both cycles restored the panel and SPI host. All three direct UFS
reads matched. Confirmed B unlocked automatically, Phosh started
and the 1 MiB USB echo and Wi-Fi DNS and HTTPS checks passed.
Both slot records and all 36 boot ranges were unchanged.

## Touchscreen supply controls

Profile 26 reads two additional S2MPG14 registers after each
successful chip ID check. LDO4M supplies Goodix AVDD and LDO25M
supplies VDD. The uncached PMIC register map reads each control byte
separately. Bits 7–6 encode the mode and bits 5–0 select the voltage.
The initial pair is the baseline. An error or a change after either
wake ends the test. The regulator driver stays disabled and the SPI
host has no attached devices.

```sh
python3 -IB tests/ram-acpm-read.py "$linux"
python3 -IB tests/ram-spi-host.py "$linux"
python3 -IB tests/ram-power-wake.py
bash tools/shiba-ram-sleep-build.sh --touch-rails "$linux" "$work/build" "$audit" "$work/boot.img"
```

Keep USB-Cereal attached for the automatic return to the installed
kernel. Run `python3 -IB tests/ram-sleep.py "$capture" --installed-release 7.3.11`
on the private serial log. The checker requires three identical pairs,
each between its SPI inventory and the corresponding successful reply.

On the Pixel both enable fields stayed clear. Both voltage selectors
matched the fixed values in the device tree, 3.3 V for AVDD and
1.8 V for VDD. These are programmed settings. The test cannot
measure the physical outputs or detect a change between samples.

| Cycle | Timer to wake | Entire freeze request | Watchdog before and after |
| --- | ---: | ---: | ---: |
| 1 | 2008 ms | 2345 ms | 59 s → 57 s |
| 2 | 2012 ms | 2349 ms | 59 s → 57 s |

All nine firmware reads passed. Both cycles restored the display
and SPI host and all three direct UFS reads matched. Confirmed B
unlocked automatically. Phosh, the 1 MiB USB echo, Wi-Fi DNS and
HTTPS passed. The slot records and all 36 boot ranges were unchanged.

## Touchscreen regulator registration

Profile 27 binds the normal S2MPG14 regulator driver to the Samsung
MFD child. Only the two touchscreen supplies remain available in the
live regulator tree. The driver verifies both fixed voltage limits
and rejects boot-on or always-on requests before registering either
supply. This profile blocks PMIC writes at the ACPM bus, including
masked register updates. A blocked operation fails the serial check.

After both registrations succeed the driver exposes the same
readback used in profile 26. The inherited selectors must match
the fixed 3.3 V and 1.8 V constraints and both mode fields must stay
zero. Goodix is still excluded. This test covers registration and
suspend-to-idle with no consumer requesting power.

```sh
python3 -IB tests/s2mpg14-regulator.py "$linux"
python3 -IB tests/s2mpg14-access.py "$linux"
python3 -IB tests/ram-acpm-read.py "$linux"
python3 -IB tests/ram-spi-host.py "$linux"
python3 -IB tests/ram-power-wake.py
bash tools/shiba-ram-sleep-build.sh --touch-provider "$linux" "$work/build" "$audit" "$work/boot.img"
```

Keep USB-Cereal attached for the automatic restart. Check the
capture with `python3 -IB tests/ram-sleep.py "$capture" --installed-release 7.3.11`.

The Pixel registered LDO4M and LDO25M. The stock device tree sets
`regulator-initial-mode` to 3 for each. The driver has no mode mapping,
so the regulator core warned once for each supply and skipped that
property. The checker requires those two warnings. The selector and
mode checks use the actual control bytes. Both matched profile 26
before sleep and after both wakes. No blocked write was logged.

| Cycle | Timer to wake | Entire freeze request | Watchdog before and after |
| --- | ---: | ---: | ---: |
| 1 | 2028 ms | 2372 ms | 59 s → 57 s |
| 2 | 2012 ms | 2356 ms | 59 s → 57 s |

The display and SPI host resumed twice. All three direct UFS reads
matched. Confirmed B unlocked automatically, Phosh and its keyboard
started, and the 1 MiB USB echo and Wi-Fi DNS and HTTPS checks passed.
Both slot records and all 36 boot ranges matched the baseline.

## Touchscreen resource acquisition

Profile 28 creates a separate platform device with the three resources
used by Goodix. The adapter checks the stock wiring before it publishes
the device. The vendor `vdd-supply` becomes VDDIO (LDO25M), AVDD uses
LDO4M and reset uses active-low GPP21-2. The SPI bus stays empty.

Both regulator handles must resolve to real providers. The driver uses
`devm_regulator_get_optional()` to exclude dummy regulators and fails
the probe if either lookup fails. It requests reset with `GPIOD_ASIS`
and leaves the direction and drive level alone. Only PID 1 can sample
the GPIO and regulator state before sleep and after each timer wake.
The first read sets the reference level. A change or a failed read
stops the test. The PMIC write block from profile 27 remains in effect.

```sh
python3 -IB tests/ram-touch-consumer.py "$linux"
python3 -IB tests/ram-ufs-pins.py "$linux" --require-consumer
python3 -IB tests/spi20-topology.py "$linux" --require-consumer
python3 -IB tests/ram-spi-host.py "$linux"
python3 -IB tests/ram-power-wake.py
bash tools/shiba-ram-sleep-build.sh --touch-consumer "$linux" "$work/build" "$audit" "$work/boot.img"
```

Keep USB-Cereal connected through the automatic restart. Check the
capture with `python3 -IB tests/ram-sleep.py "$capture" --installed-release 7.3.11`.

The reset pin read low at all three checkpoints. This establishes
the sampled level only. It leaves open whether the bootloader
configured the pin as an output. The regulator API reported both
supplies disabled with 3.3 V and 1.8 V selected, matching the PMIC
control registers. These are configured voltages. The test neither
measures rail voltage nor powers up the touchscreen.

| Cycle | Timer to wake | Entire freeze request | Watchdog before and after |
| --- | ---: | ---: | ---: |
| 1 | 2016 ms | 2353 ms | 59 s → 57 s |
| 2 | 2008 ms | 2337 ms | 59 s → 57 s |

The SPI host and display resumed twice. The three direct UFS reads
matched. Slot B unlocked automatically and started Phosh, wvkbd and
Wi-Fi. The 1 MiB USB echo, Wi-Fi DNS and HTTPS checks passed. Both
slot records and all 36 boot ranges matched the pre-boot readings.

## Holding touchscreen reset low

Profile 29 adds one output request to the resource test. Before
the first sleep, PID 1 must see a low reset sample, the two expected
voltage settings and both supplies disabled. The Samsung driver accepts
only GPIO input or output mode. It checks the mode and low level
again before setting the direction. A logical assertion of active-low
reset drives GPP21-2 low. The GPIO policy denies a second output
request and leaves the separate value setter blocked for that line.

The driver reads back the direction and level immediately. Both must
still match after each wake, without another output request. The
report uses 0 for output and 1 for input. A different pin function
fails the test. PMIC writes remain blocked, the SPI bus stays empty
and reset release remains outside this profile.

```sh
python3 -IB tests/ram-touch-consumer.py "$linux" --require-reset
python3 -IB tests/ram-ufs-pins.py "$linux" --require-reset
python3 -IB tests/spi20-topology.py "$linux" --require-consumer
python3 -IB tests/ram-spi-host.py "$linux"
python3 -IB tests/ram-power-wake.py
bash tools/shiba-ram-sleep-build.sh --touch-reset "$linux" "$work/build" "$audit" "$work/boot.img"
```

Keep USB-Cereal connected for both timer wakes and the automatic
restart. Check `python3 -IB tests/ram-sleep.py "$capture" --installed-release 7.3.11`.

On the Pixel the inherited pin was an **input** that read low.
The single assertion made it a low output. GPP21-2 was already
a low output at both resume checkpoints. Both supplies stayed
disabled with the same settings. No blocked PMIC write was logged.

| Cycle | Timer to wake | Entire freeze request | Watchdog before and after |
| --- | ---: | ---: | ---: |
| 1 | 2020 ms | 2372 ms | 59 s → 57 s |
| 2 | 2028 ms | 2372 ms | 59 s → 57 s |

All three UFS reads matched. The display and SPI host resumed
twice. The normal boot of B unlocked automatically, started Phosh
and wvkbd and restored the installed Goodix input device. The 1 MiB
USB echo and Wi-Fi DNS and HTTPS checks passed. Both slot records
and all 36 boot ranges matched the baseline.

## Cycling the touchscreen supplies

Profile 30 runs the Goodix supply sequence before the first sleep and
after each of the two timer wakes. It keeps GPP21-2 low and leaves
the SPI bus empty. Both supplies must start disabled, with the original
selector values. The consumer enables VDDIO, waits 3 ms, enables AVDD
and waits 15 ms. It disables them in reverse order. Both supplies are
off during suspend.

The RAM driver allows a single matching ACPM update for each regulator
request from PID 1. The bus independently checks the S2MPG14 PMIC bank,
IPC channel 2, Speedy channel 0, the two control addresses and the
mode mask `0xc0`. It rejects full writes, voltage changes and updates
to any other rail. The consumer checks both control bytes and the
reset direction and level after each transition.

An error stops further cycles. The consumer releases its regulator
references in reverse order even if the test window expires. If an
enable reaches firmware but the regulator core reports failure, the
consumer checks for that rail's exact on-state before attempting a
masked clear. A failed read or unresponsive controller can prevent
confirmation of cleanup. Preserve the serial trace on failure.

```sh
python3 -IB tests/s2mpg14-access.py "$linux" --require-power
python3 -IB tests/ram-touch-consumer.py "$linux" --require-power
python3 -IB tests/ram-ufs-pins.py "$linux" --require-reset
python3 -IB tests/ram-spi-host.py "$linux"
python3 -IB tests/ram-power-wake.py
bash tools/shiba-ram-sleep-build.sh --touch-power "$linux" "$work/build" "$audit" "$work/boot.img"
```

Keep USB-Cereal connected through the return to the installed system.
Check the capture with `python3 -IB tests/ram-sleep.py "$capture" --installed-release 7.3.11`.

The Pixel returned the following control bytes in all three cycles.
The mode bits changed as requested and both voltage selectors stayed
fixed. Reset read low as an output at all 12 checkpoints. These are
PMIC register readings. Physical voltage and touch response remain
untested by this profile.

| Transition | L4CTRL (AVDD) | L25CTRL (VDDIO) |
| --- | ---: | ---: |
| Enable VDDIO | `0x3c` | `0xec` |
| Enable AVDD | `0xfc` | `0xec` |
| Disable AVDD | `0x3c` | `0xec` |
| Disable VDDIO | `0x3c` | `0x2c` |

| Cycle | Timer to wake | Entire freeze request | Watchdog before and after |
| --- | ---: | ---: | ---: |
| 1 | 2024 ms | 2351 ms | 59 s → 57 s |
| 2 | 2004 ms | 2351 ms | 59 s → 57 s |

The display and SPI host resumed twice. All three UFS reads matched.
Confirmed B unlocked automatically and restored Phosh, wvkbd and
the installed Goodix device. The 1 MiB USB echo, Wi-Fi DNS and HTTPS
checks passed. Slot records and all 36 boot ranges were unchanged.

## Releasing reset while powered

Profile 31 releases and reasserts reset in each of the three supply cycles.
Once AVDD has settled for 15 ms, both control bytes must show the
expected on-state and GPP21-2 must be a low output. The consumer
releases active-low reset, waits 4 ms and checks for a high output.
It then reasserts reset, records the immediate level and waits
2 ms using the reset interval from the Berlin driver. The pin must
read low as an output before the normal shutdown sequence. The pin
driver accepts only the requested level on GPP21-2 and consumes each
request once.

A failed release still triggers a reset assertion and supply cleanup.
An expired test window prevents a new release but allows cleanup.
This profile leaves the SPI bus empty and the touch interrupt unused.
The first run stopped after the initial high reading. That build
combined the low write, direction and immediate read checks into one
result. It did not identify which failed and never reached suspend.

```sh
python3 -IB tests/ram-touch-consumer.py "$linux" --require-release
python3 -IB tests/ram-ufs-pins.py "$linux" --require-release
python3 -IB tests/s2mpg14-access.py "$linux" --require-power
python3 -IB tests/ram-spi-host.py "$linux"
python3 -IB tests/ram-power-wake.py
bash tools/shiba-ram-sleep-build.sh --touch-release "$linux" "$work/build" "$audit" "$work/boot.img"
```

Keep USB-Cereal connected through the automatic restart. Check the
capture with `python3 -IB tests/ram-sleep.py "$capture" --installed-release 7.3.11`.

In the revised build reset read high after release on all three
cycles. The write to reassert reset succeeded each time. The first
read still returned high on all three cycles and the second returned
low after the 2 ms wait. The immediate sample alone is insufficient
to check assertion. This test does not measure the edge timing or
establish the minimum delay. Both supplies returned to their original
disabled settings each time.

| Cycle | Timer to wake | Entire freeze request | Watchdog before and after |
| --- | ---: | ---: | ---: |
| 1 | 2016 ms | 2340 ms | 59 s → 57 s |
| 2 | 2004 ms | 2344 ms | 59 s → 57 s |

All three UFS reads matched. The display and SPI host resumed twice.
Both the initial and revised images returned to confirmed B with
automatic unlock. The Phosh, USB echo, Wi-Fi DNS and HTTPS checks
passed on return. Slot records and all 36 boot ranges matched the
baseline. The installed kernel registered Goodix again.

## Reading the touchscreen identity

Profile 32 puts the test consumer on chip select 0 of SPI20. It keeps
the same regulator and reset checks as profile 31. PID 1 requires a
single SPI device, verifies its parent and driver links, then requests
one check before sleep and one after each of two timer wakes.

After reset reads high, the consumer waits another 100 ms. It submits
one mode 0 transfer of 36 bytes with manual chip select. The command
reads the 28-byte Berlin-D version record at `0x10014` with three dummy
bytes after the address. The controller accepts only that pending
message once, verifies the command and checks the requested rate.
There is no confirmation write, touch IRQ or input device.

The driver checks the little-endian byte sum and compares the full
record against the first sample. Only the result goes to serial.
The normal cleanup path reasserts reset and turns off AVDD followed
by VDDIO even if the transfer or comparison fails. The touch controller
is off during suspend.

The first image stopped before transferring any bytes. SPI setup
uses `spi_busclk0` to round the requested rate. The existing mapping
supplied the 66.624 MHz bus clock. Running the driver's setup code
on the host showed that this changes 6.24 MHz to 5.552 MHz, which
fails the exact rate check. Profile 32 assigns the inherited 399.36 MHz
IPCLK to `spi_busclk0` and the bus clock to `spi`. This preserves the
request. The installed driver's clock mapping is unchanged.

```sh
python3 -IB tests/spi20-topology.py "$linux" --require-identity
python3 -IB tests/spi-zuma-clock.py "$linux/drivers/spi/spi-s3c64xx.c"
python3 -IB tests/ram-touch-consumer.py "$linux" --require-identity
python3 -IB tests/ram-spi-host.py "$linux"
python3 -IB tests/ram-power-wake.py
bash tools/shiba-ram-sleep-build.sh --touch-identity "$linux" "$work/build" "$audit" "$work/boot.img"
```

Leave both USB-Cereal leads connected through the automatic restart.
Check the capture with
`python3 -IB tests/ram-sleep.py "$capture" --installed-release 7.3.11`.

The revised image read three identical records with valid checksums.
The first SPI transaction reported divider values `0x0f` during the
read and `0x00` after restoration. Reset settled low and both controls
returned to their original disabled settings in all three cycles.

| Attempt | Timer wake | Full request | Watchdog before and after |
| --- | ---: | ---: | ---: |
| 1 | 2012 ms | 2354 ms | 59 s → 57 s |
| 2 | 2008 ms | 2353 ms | 59 s → 57 s |

All three direct storage reads matched. Both images returned to
confirmed B with automatic unlock. Phosh, USB and Wi-Fi worked on
return. Both slot records and all 36 boot ranges matched the baseline.

These checks establish SPI communication after a fresh controller
start on each wake. They leave touch event delivery and the normal
Goodix driver's suspend and resume callbacks untested.

## One tap after the second wake

**The Pixel passed with one physical tap.** Both suspend-to-idle
cycles used timer wakes. The touchscreen was off during each sleep.
The RAM consumer powered it up again and verified its identity before
listening for a tap on the green screen.

| Attempt | Timer wake | Full request | Watchdog before and after |
| --- | ---: | ---: | ---: |
| 1 | 2004 ms | 2346 ms | 59 s → 57 s |
| 2 | 2028 ms | 2390 ms | 59 s → 57 s |

The successful run cleared one initial zero-contact report. The
first contact had type 2. The driver checked 40 frames, recorded one
press and one release, and skipped three interrupts with empty status.
It verified reset low and both supplies off before the normal restart.
All three read-only UFS checks passed. After each of five temporary
boots, automatic unlock, Phosh, USB and Wi-Fi worked on confirmed B.
Both slot records and all 36 boot ranges matched the baseline. The
installed Goodix driver's suspend and resume callbacks and wake by
touch remain untested here.

Profile 33 adds the dedicated falling-edge route for GPN0-0 on the
CUSTOM_ALIVE controller. Direct GPIO requests on this pin remain
blocked. The driver installs the parent route during boot and requests
the child interrupt only after the second timer wake and the third
matching identity check. Both sleeps still use the timer.

The SPI consumer reads the 199-byte Berlin-D IC information in four
transfers and checks its checksum, variable-length fields and event
layout. The accepted layout matches the installed Goodix driver on
the test handset. The event register is `0x10308`, with an 8-byte
header and 14 bytes per contact. The only write command clears that
register's status byte after validating a frame.

The first run stopped immediately on an interrupt at startup. On a
second run PID 1 read status `0x82`. A third run confirmed the header
checksum and zero contacts. The consumer now allows one early edge.
It leaves a zero status alone and clears a valid `0x82` report only
when the contact count is zero. Either case requires another 100 ms
of quiet. Neither contributes a press or release to the test.

After that quiet period, each edge signals a completion. PID 1 checks
the header and single contact, tracks the finger ID until release
and acknowledges accepted frames. As in `goodix_berlin_report_state()`,
the low nibble of a contact distinguishes stylus hover (1) and pen
(3) from finger input. The test rejects both stylus types.

One run accepted three contact frames and then read status zero.
The installed driver ignores such interrupts. The test now counts
them separately and leaves the status register alone. An empty
interrupt cannot signal release, reset the 35-second deadline or
extend the limit of 256 interrupts. Only a valid zero-contact frame
after a press can finish the tap. The test reports the first contact
type and frame count without logging coordinates. It frees the
interrupt before asserting reset and turning off the supplies,
including on errors.

The host ran 186 IRQ and cleanup cases with simulated interrupts and
SPI replies. The fixture uses the Goodix driver's packed IC information
structures to generate replies independently of the RAM parser.

```sh
python3 -IB tests/ram-side-key-pins.py "$linux" --require-touch-irq
python3 -IB tests/spi20-topology.py "$linux" --require-irq
python3 -IB tests/ram-touch-consumer.py "$linux" --require-irq
python3 -IB tests/ram-spi-host.py "$linux"
python3 -IB tests/ram-power-wake.py
bash tools/shiba-ram-sleep-build.sh --touch-irq "$linux" "$work/build" "$audit" "$work/boot.img"
```

Keep both USB-Cereal leads connected. Wait until the display has
been green for one second, then briefly tap the center with one finger
and lift it. The RAM image restarts automatically. Check the capture
with `python3 -IB tests/ram-sleep.py "$capture" --installed-release 7.3.11`.

## Goodix input across suspend

Profile 34 binds the Goodix Berlin SPI driver used on the installed
system. This RAM kernel adds checks around its power callbacks and
limits the SPI target and messages. It keeps the two timer wakes,
read-only UFS and display checks from profile 33. Wi-Fi and USB data
stay disabled in RAM.

On the Pixel the touchscreen registered first and the side keys
second. The same open input devices survived both timer wakes.
One physical tap after the second wake produced six evdev reports
including a press and release. All three 4 KiB storage reads matched.

| Wake | Timer interval | Suspend round trip | Brightness | Redraw |
| --- | ---: | ---: | --- | --- |
| 1 | 2027 ms | 2506 ms | 1432 → 0 → 1432 | Blue |
| 2 | 2003 ms | 2478 ms | 1432 → 0 → 1432 | Green |

The input driver controls both supplies and the active-low reset GPIO.
The test checks the powered state after probe and both resumes. It
requires reset low and both supplies disabled before the SPI host
suspends. During shutdown the analog supply must read disabled before
VDDIO can be turned off. On unbind, PID 1 requires the driver links to
disappear and requests one last read of both control registers.
On each transition the powered registers read `0xfc` and `0xec`.
They returned to `0x3c` and `0x2c` on both suspends and final unbind.

PID 1 identifies the GPIO keys and touchscreen by their device parents.
It holds the same two evdev files across both sleeps, checks that every
touch slot is idle and rejects pending input. After the second wake,
the green screen is the cue for one finger press and release within
35 seconds. The test checks tracking ID and `BTN_TOUCH` transitions
at report boundaries. It records a report count without coordinates.
The timer wakes the phone. This test does not establish wake by touch.

The final watchdog sample had 57 seconds left before the tap
window opened. The serial checker verifies that the counter kept
running between resume and this sample. Removing or duplicating each
of 25 input, SPI and watchdog records failed validation in all 50 cases.
The phone then booted confirmed B and unlocked automatically. Phosh,
wvkbd, USB echo and Wi-Fi DNS and HTTPS passed the return checks.
Slot flags and all 36 boot ranges matched the preflight readings.

```sh
python3 -IB tests/spi20-topology.py "$linux" --require-input
python3 -IB tests/goodix-berlin-contacts.py "$linux"
python3 -IB tests/ram-acpm-read.py "$linux"
python3 -IB tests/ram-input-policy.py "$linux"
python3 -IB tests/ram-touch-input.py
python3 -IB tests/ram-power-wake.py
bash tools/shiba-ram-sleep-build.sh --touch-input "$linux" "$work/build" "$audit" "$work/boot.img"
```

## Power wake with the Goodix driver

On the Pixel, Power woke Linux before the fallback. The key driver
and PM core both reported IRQ 23. The user saw the screen go dark
and return green. The same evdev file delivered five touch reports
with one press and one release. All three direct UFS reads matched.

| Wake | Idle time | Suspend round trip | Brightness | Redraw |
| --- | ---: | ---: | --- | --- |
| Timer | 2019 ms | 2514 ms | 1432 → 0 → 1432 | Blue |
| Power | 5351 ms | 5843 ms | 1432 → 0 → 1432 | Green |

Profile 35 combines the [Power wake test](#power-wake-from-suspend-to-idle)
with the [Berlin input test](#goodix-input-across-suspend). The first
suspend uses the two-second timer as a control. PID 1 then waits for
Volume Up with the touchscreen and key devices open. Both must be
idle before the second suspend. Only Power can wake this attempt
successfully. The 22-second fallback lets the test restart if the
press is missed.

After resume, the interrupt recorded by the key driver must match the
PM core's wake IRQ. PID 1 disables key wake, checks the Power press
and release, then verifies the touchscreen and its supplies. A fresh
tap must arrive after the quiet interval and finish within 15 seconds.
The tap window requires at least 30 seconds on the watchdog. The test
unbinds the touchscreen before restarting.

The watchdog had 53 seconds left before the physical tap. The
serial checker accepted an interleaved SCSI cache status message
during the SPI probe and verified the original divider value on
restore. It rejected all 64 missing or duplicated records tested
against the capture and four changes to IRQ, fallback and clock data.

The subsequent storage boot unlocked automatically. Phosh, wvkbd,
USB echo, Wi-Fi DNS and HTTPS worked. Both slot records and all 36
boot ranges were unchanged. This test kept the installed root closed,
with USB data and Wi-Fi excluded during both sleeps.

To reproduce with both USB-Cereal leads connected, wait for the blue
screen to return after the first blank. Briefly press and release
Volume Up within three minutes. Wait five seconds with the screen
dark, then press Power for half a second and release. When the screen
has been green for one second, tap near the center once and lift.

```sh
python3 -IB tests/ram-power-irq.py "$linux"
python3 -IB tests/ram-acpm-read.py "$linux"
python3 -IB tests/ram-input-policy.py "$linux"
python3 -IB tests/ram-touch-input.py
python3 -IB tests/ram-power-wake.py
bash tools/shiba-ram-sleep-build.sh --touch-power-wake "$linux" "$work/build" "$audit" "$work/boot.img"
```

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

Run `python3 -IB tests/ram-hibern8.py "$linux" --hibern8` for the
host model with the fifth kernel.
It compiles the driver callbacks and interrupt accounting against a
simulated controller and injects bad interrupts, timeouts, reset and
rollback failures. The direct-read model checks that an unexpected
cycle count stops PID 1 before another read.

## UFS device sleep

The [sixth kernel](https://git.4ray.co/jean/linux-shiba/src/commit/8474ae9aec6c85f05d4d9089750f61e4219e408f/drivers/ufs/core/ufshcd.c)
adds `CONFIG_SHIBA_RAM_UFS_DEVICE_SLEEP`. Before Hibern8 entry, the
driver sends a data-less START STOP UNIT request for sleep to the UFS
device well-known logical unit (WLUN). The host must leave Hibern8
before the driver requests active mode. The existing command filter
permits both power requests. VCC stays on.

The WLUN holds the host semaphore over the transition. The driver
sets `pm_op_in_progress` for the synchronous SCSI command so a timeout
can recover without waiting for that semaphore. A timeout invalidates
the test even if a retry succeeds. Automatic background work or a
pending runtime flush prevents the sleep request.

The completion handler checks the device WLUN, task tag, response type,
controller and SCSI status. It records the power byte of a successful
request, `0x20` for sleep or `0x10` for active. If the driver reports
sleep without that evidence, host suspend must abort. The WLUN still
gets a resume callback to restore active mode on a usable link.

The successful wake count must agree with the Hibern8 exit count.
Before each direct read, PID 1 also reads `attributes/current_power_mode`
through the kernel's UFS query interface. It requires `0x00000011`,
the active baseline on this handset. PID 1 makes no query during sleep.
The trace confirms command completion and recovery. Determining the
power drawn in sleep requires a separate measurement.

With the sixth kernel, `python3 -IB tests/ram-hibern8.py "$linux"`
exercises the link-only and device sleep paths. The model also tests
bad command replies, timeouts and the cleanup of a failed host suspend.
Run `python3 -IB tests/ram-ufs.py` for the corresponding PID 1 checks.

## Idle USB peripheral

Profile 36 uses the six stages from [UFS device sleep](#ufs-device-sleep)
on 7.3.11. The [USB handoff](../pkgs/kernel-ram-sleep/usb-udc.config)
runs before the watchdog and UFS. It selects the secure Zuma PMU
access method once and registers DWC3 as a high-speed peripheral.
The eUSB2 PHY uses dummy regulators for the inherited supplies.
The USB host stack, gadget functions, Type-C manager, PCI, networking,
display and touchscreen are absent. Leave both USB-Cereal leads connected.
The test runs without buttons and restarts automatically.

The [DWC3 checks](https://git.4ray.co/jean/linux-shiba/src/commit/9f67c61a652a7258d9623b2f6030ed50cffe9af0/drivers/usb/dwc3/shiba-ram.h)
require an active peripheral with no function driver, connection or
pull-up. Linux calls the regular DWC3 system suspend and resume paths.
The freezer control skips these callbacks. The devices and platform
controls each run them once, as does each of three timed sleeps.
After each read, [PID 1](../pkgs/kernel-ram-sleep/usb-udc.h) checks the
same controller, gadget and PHY devices, their driver links and the
controller's runtime state. Serial replay checks callback order within
each stage and rejects a missing or extra pair.

On the Pixel, all five callback pairs completed, including five UFS
device sleep and Hibern8 cycles. All four disks stayed read-only and
all seven reads and controller checks passed. The three timers woke
Linux after 2000, 2028 and 2028 ms. The full state writes took 2334,
2360 and 2360 ms. The installed kernel returned on confirmed slot B,
unlocked automatically and started Phosh and wvkbd. A 1 MiB USB echo,
Wi-Fi DNS lookup and HTTPS request passed after that restart. Both slot
records and all 36 boot ranges matched.

```sh
python3 -IB tests/usb-handoff.py "$linux"
python3 -IB tests/watchdog-topology.py "$linux"
python3 -IB tests/ram-usb-policy.py "$linux"
python3 -IB tests/ram-usb-udc.py
python3 -IB tests/ram-usb-sleep.py
bash tools/shiba-ram-sleep-build.sh --usb-udc "$linux" "$work/build" "$audit" "$work/boot.img"
```

## USB loopback across suspend

Profile 37 binds Linux [Gadget Zero](https://git.4ray.co/jean/linux-shiba/src/commit/a79023c218d157541048d03d96590224d1cf8b8b/drivers/usb/gadget/legacy/zero.c)
to the same high-speed controller. The kernel command line puts
configuration 2 (loopback) first. The USB host stack on the phone,
configfs gadget creation, networking, Type-C policy and remote wake
are disabled. The test keeps the cable plugged in. The link drops and
enumerates again as the normal DWC3 device PM callbacks run.

The kernel checks for a configured connection before each suspend.
On resume the pull-up must be enabled, but the host may still be
enumerating. PID 1 allows five seconds for that to finish. It checks
the original gadget, driver and PHY bindings and holds the configured
link open for 1.5 seconds at each of seven checkpoints.

The [host monitor](../tools/shiba-ram-loopback.py) follows a fresh
private serial capture. Each checkpoint triggers the
[USB helper](../tools/shiba-ram-loopback.c) on the selected physical
port. The helper checks Gadget Zero's identity, configuration, speed
and two bulk endpoints. It claims only an unbound interface or one
owned by the host's `usbtest` driver. It sends 16 fresh 4096-byte
buffers and compares each reply byte for byte. There is no transfer
retry. The host must keep the original device number across the
freezer control and see a changed number after each device PM cycle.

Use the exact workstation USB port from the connected Pixel's sysfs
path for `$port`. Keep both USB-Cereal leads connected. Start serial
recording and the monitor before requesting the temporary boot.
The monitor runs for up to four minutes. Use `--sudo` only if the
compiled helper needs elevated USB access and `sudo -n` is available.
Keep the executable and records in a private working directory.

```sh
python3 -IB tests/ram-usb-policy.py "$linux"
python3 -IB tests/ram-usb-udc.py
python3 -IB tests/ram-usb-sleep.py
python3 -IB tests/ram-loopback-host.py
bash tools/shiba-ram-sleep-build.sh --usb-loopback "$linux" "$work/build" "$audit" "$work/boot.img"
cc -O2 -Wall -Wextra -Werror tools/shiba-ram-loopback.c -o "$work/echo"
python3 -IB tools/shiba-ram-loopback.py --sudo "$capture" "$port" "$work/echo" >"$work/transfers"
```

After the installed kernel returns, check both records together.

```sh
python3 -IB tests/ram-sleep.py "$capture" --installed-release 7.3.11 --loopback "$work/transfers"
```

Two boots of the same image passed. Each transferred 448 KiB in each
direction, including one 64 KiB echo after each of five fresh USB
enumerations. The two PM controls account for two of those enumerations.
The remaining three followed timer wakes. All seven UFS reads also
passed on each boot.

| Run | Timer wakes (ms) | Full state writes (ms) | Echoes |
| --- | --- | --- | ---: |
| First | 2028, 2011, 2012 | 2382, 2374, 2374 | 7/7 |
| Repeat | 2019, 2011, 2011 | 2382, 2374, 2374 | 7/7 |

These transfers ran between sleeps. No bulk transfer was in flight at
entry.

## USB networking across suspend

Profile 38 replaces Gadget Zero with one RNDIS function in the
[configfs gadget](../pkgs/kernel-ram-sleep/usb-rndis.h). The Pixel uses
the handheld's fixed USB addresses. The workstation needs a matching
[networkd rule](../tools/30-shiba-handheld.network) on a dedicated test
port. Limit the rule to that port with `Path=` under `[Match]` if other
handsets are connected. The host monitor never assigns an address.
Both MAC attributes are checked as text. The
[address formatter](https://git.4ray.co/jean/linux-shiba/commit/1caaf469ba0f856f7fbe04101079f9b8d5b78db1)
now returns the newline immediately after the address. The original
kernel included an extra NUL before that newline.

The Pixel generates a new SSH host key in RAM. The
[monitor](../tools/shiba-ram-rndis.py) pins the public key from the
trusted serial capture. It checks the physical USB port, gadget identity,
driver, carrier, address and direct route before sending 64 KiB of random
bytes from the workstation. It verifies the reply byte for byte. The
[listener](../pkgs/kernel-ram-sleep/usb-ssh.h) accepts one connection
on `usb0` at each checkpoint. It requires a disposable client key and
runs only the fixed echo command. Each connection ends before suspend.
The freezer control must keep the same USB address and interface index.
The other five cycles each require a fresh pair.

Use an empty private workspace outside the repositories. Set
`arm64Dropbear` to the AArch64 Dropbear Nix store output (tested with
2026.94). Keep the session directory, build products and capture private.
Only the client public key enters the image. Start the monitor on the
live USB-Cereal log before requesting the temporary USB boot. Use the
physical port name from sysfs, for example `2-1.3`.

```sh
umask 077
session="$work/session"
python3 -IB tools/shiba_ram_rndis.py setup "$session" "$arm64Dropbear"
python3 -IB tests/ram-usb-policy.py "$linux" --require-rndis
python3 -IB tests/ram-rndis-tools.py "$linux" "$arm64Dropbear"
for check in ram-rndis-host ram-rndis-command ram-rndis-stdio ram-usb-rndis ram-usb-sleep
do
    python3 -IB "tests/$check.py"
done
bash tools/shiba-ram-sleep-build.sh --usb-rndis "$session" "$linux" "$work/build" "$audit" "$work/boot.img"
python3 -IB tools/shiba-ram-rndis.py "$session" "$capture" "$port" >"$work/transfers"
```

After the installed system returns, verify both records together. Each
boot needs a fresh capture and transfer record. Remove the disposable
client key and any temporary workstation rule when testing ends.

```sh
python3 -IB tests/ram-sleep.py "$capture" --installed-release 7.3.11 --rndis "$work/transfers"
```

The first run stopped after the freezer control. With no console,
opening the watchdog allocated a standard descriptor. Redirecting it to
`/dev/null` during SSH setup closed the watchdog. The remaining time
fell to 53 seconds, below the 58-second entry guard. PID 1 now reserves
standard descriptors before opening the watchdog.

Two boots of the corrected image passed with different SSH host keys.
Each boot verified seven 64 KiB echoes, seven read-only UFS reads and
five complete USB suspend and resume cycles. The workstation brought
the link back automatically after every new enumeration.

| Run | Timer wakes (ms) | Full state writes (ms) | SSH echoes |
| --- | --- | --- | ---: |
| First | 2016, 2024, 2020 | 2374, 2382, 2382 | 7/7 |
| Repeat | 2012, 2024, 2012 | 2370, 2378, 2374 | 7/7 |

The cable stayed attached. The Type-C port manager was disabled.
These runs checked new SSH connections after resume. Whether an
existing connection survives sleep remains untested.

## USB-C alert across suspend

Profile 39 repeats the RNDIS test with the
[handheld USB-C handoff](handheld.md#usb-reconnect) armed. The MAX77759
driver inherits a live sink connection. A physical detach would cause
it to register the port with TCPM and invalidate this test. Leave both
USB-Cereal leads connected throughout.

The [init program](../pkgs/kernel-ram-sleep/usb-tcpm.h) first checks a
successful USB transfer. It then instantiates the port controller on
HSI2C11, verifies the interrupt route and data switch, and arms the
GPA8-3 alert. At each checkpoint it requires the same pin, IRQ, cable
orientation, power status and data path with zero alerts or errors.
The USB core is required by TCPM. The image has no host controller
driver and DWC3 stays in peripheral mode.

The client masks and drains the alert IRQ before the I²C adapter
blocks new transfers. The adapter keeps the inherited clocks enabled
and checks for an idle controller before suspend and on resume. It
reopens the bus before the client restores the IRQ. The serial checker
requires this order in both device PM controls and all three timer
wakes. The alert is not a wake source.

Use the [RNDIS preparation](#usb-networking-across-suspend) with a
new workspace and session. Substitute these build and monitor commands
and keep the same `--rndis` argument for the final serial check.

```sh
python3 -IB tests/ram-side-key-pins.py "$linux" --require-touch-irq --require-tcpm-irq
python3 -IB tests/ram-tcpm-pm.py "$linux"
python3 -IB tests/ram-usb-tcpm.py
bash tools/shiba-ram-sleep-build.sh --usb-tcpm "$session" "$linux" "$work/build" "$audit" "$work/boot.img"
python3 -IB tools/shiba-ram-rndis.py --tcpm "$session" "$capture" "$port" >"$work/transfers"
```

The first boot stopped before suspend. The RAM pin controller had
no interrupt route for GPA8-3. The corrected kernel registers only
that alert in the bank, matches the dedicated Zuma I²C controller
and leaves the inherited USI11 pin settings in place.

Two boots of the corrected image passed. Each recorded seven
unchanged attachment checks, seven successful read-only UFS checks
and five matching suspend and resume pairs for the alert, I²C bus
and USB controller. Each SSH echo carried 64 KiB each way.

| Run | Timer wakes (ms) | Full state writes (ms) | SSH echoes |
| --- | --- | --- | ---: |
| First | 2029, 2013, 2017 | 2401, 2381, 2397 | 7/7 |
| Repeat | 2025, 2001, 2013 | 2413, 2373, 2381 | 7/7 |

This test covers only the inherited connection.

## Physical USB replug after resume

Profile 40 adds a [cable check](../pkgs/kernel-ram-sleep/usb-replug.h)
after profile 39's last transfer. Use the same dedicated USB port,
[RNDIS preparation](#usb-networking-across-suspend) and fresh session.
Start the monitor before booting the image.

```sh
python3 -IB tests/ram-usb-replug.py
python3 -IB tests/ram-rndis-host.py
python3 -IB tests/ram-usb-sleep.py
bash tools/shiba-ram-sleep-build.sh --usb-replug "$session" "$linux" "$work/build" "$audit" "$work/boot.img"
python3 -IB tools/shiba-ram-rndis.py --replug "$session" "$capture" "$port" >"$work/transfers"
```

Wait for `shiba-ram-init: replug wait=180` on serial. Within three
minutes, remove USB-Cereal from the **handset** for about eight
seconds. Keep both host leads connected. Reinsert the adapter in
the same orientation. Leave it attached for the automatic reboot.

The workstation watches the selected port independently while the
serial link is down. It requires at least one second of absence, a
new USB device number and a new network interface index. The Pixel
requires TCPM to take over on the original IRQ, carrier to drop for
at least one second and return within 25 seconds, and the CC and
power event counters to advance. It checks the device and sink
roles before and after the eighth SSH echo. The monitor uses the
original SSH host key for all eight connections.

Verify the complete capture after the installed system returns.

```sh
python3 -IB tests/ram-sleep.py "$capture" --installed-release 7.3.11 --rndis "$work/transfers"
```

The Pixel woke on three timers after 2009, 2001 and 2013 ms. With
USB-Cereal removed, the handset measured 10,712 ms of carrier loss.
The original interrupt handled the transition to TCPM. The host saw
the device disappear and a new interface appear on the same port.
All eight transfers passed, totaling 512 KiB in each direction.
This run ended before suspending the managed port.

## Suspend with a managed USB-C sink

Profile 41 moves the replug to the end of the task freezer control.
The port must switch to TCPM before the device and platform controls
and all three timer wakes. At each suspend, the MAX77759 driver
disables the alert IRQ and waits for its thread to finish. The
kernel drains the TCPM worker while the bus is available, then
checks for a connected, idle sink in `SNK_READY`. A pending event,
role change, queued message or active policy timer blocks entry.
The profile requires USB Power Delivery to be disabled.

Use the same [dedicated RNDIS host](#usb-networking-across-suspend)
and a fresh session. Start the monitor before the USB boot.

```sh
python3 -IB tests/ram-usb-managed.py "$linux"
python3 -IB tests/ram-usb-replug.py
python3 -IB tests/ram-rndis-host.py
python3 -IB tests/ram-usb-sleep.py
bash tools/shiba-ram-sleep-build.sh --usb-managed "$session" "$linux" "$work/build" "$audit" "$work/boot.img"
python3 -IB tools/shiba-ram-rndis.py --managed "$session" "$capture" "$port" >"$work/transfers"
```

When serial prints `shiba-ram-init: replug wait=180`, remove USB-Cereal
from the handset for about eight seconds, then reconnect in the same
orientation. Keep both host leads connected. Leave the adapter in
place during all five PM cycles. The monitor expects the physical
replug at echo 2 and fresh USB interfaces for echoes 3 through 7.
The Pixel checks that the IRQ, CC pin, interrupt and event counts
remain unchanged from the managed connection. Check both records
after the automatic reboot.

```sh
python3 -IB tests/ram-sleep.py "$capture" --installed-release 7.3.11 --rndis "$work/transfers"
```

The first run transferred control to TCPM
and passed the replug echo. The 45-second RAM test window had already
closed when PID 1 checked the wake counter before the devices stage.
This profile now allows 300 seconds of uptime for the operator wait,
replug and PM tests. The 60-second watchdog and two-second wake timer
are unchanged. A corrected boot with the cable left attached reached
all nine watchdog reloads during the wait, then restarted normally at
the 180-second timeout. Neither run reached managed device suspend.

The next boot of the same corrected image passed. The phone recorded
10,632 ms of carrier loss, registered a partner on the original CC pin
and returned as a USB device and power sink. All five device PM cycles
drained the TCPM worker and masked the alert before the I²C bus paused.
The alert resumed after the bus was available. The last two timer
attempts began after the previous 45-second cutoff.

| Stage | Timer wake (ms) | Full state write (ms) | USB echo |
| --- | ---: | ---: | ---: |
| Device control | — | 5328 | 3 |
| Platform control | — | 5491 | 4 |
| Idle 1 | 2013 | 2386 | 5 |
| Idle 2 | 2025 | 2398 | 6 |
| Idle 3 | 2005 | 2374 | 7 |

All eight fresh SSH connections used the same pinned host key and
transferred 64 KiB in each direction. The seven read-only UFS checks
passed. The cable stayed seated during sleep. This test does not
exercise cable events during sleep or use the USB-C alert for wake.

## Power wake with touch and USB

Profile 42 combines [Power wake with the Goodix driver](#power-wake-with-the-goodix-driver)
and the [inherited USB-C connection](#usb-c-alert-across-suspend).
The three side keys and the MAX77759 alert share the ALIVE controller.
Linux validates four distinct interrupt parents before installing any
of their handlers. Only the Power key can wake the phone. The touch
interrupt uses a separate controller.

Use a fresh [RNDIS session](#usb-networking-across-suspend) and start
the host monitor before booting the RAM image. Keep both leads connected.

```sh
python3 -IB tests/ram-side-key-pins.py "$linux" --require-combined-irq
python3 -IB tests/ram-power-irq.py "$linux"
python3 -IB tests/ram-power-wake.py
python3 -IB tests/ram-usb-sleep.py
python3 -IB tests/ram-rndis-host.py
bash tools/shiba-ram-sleep-build.sh --usb-touch-wake "$session" "$linux" "$work/build" "$audit" "$work/boot.img"
python3 -IB tools/shiba-ram-rndis.py --touch-wake "$session" "$capture" "$port" >"$work/transfers"
```

Wait for the two-second timer wake and `shiba-ram-init: start ready`
on serial. Within three minutes, press and release Volume Up. Wait five
seconds in the dark, then press Power for half a second and release it.
After one second of green, tap once near the center and lift within the
15-second input window. Let the phone restart. Check both records together.

```sh
python3 -IB tests/ram-sleep.py "$capture" --installed-release 7.3.11 --rndis "$work/transfers"
```

The Pixel passed both cycles on one USB boot. The screen went from
blue to dark to green during the Power test. Goodix delivered five
reports for one press and release. The UFS link entered and exited
Hibern8 twice, and the four disks remained read-only. The display
returned to its original brightness after each wake.

| Checkpoint | Time in idle (ms) | Full state write (ms) | USB echo |
| --- | ---: | ---: | ---: |
| Initial | — | — | 0 |
| Timer | 2029 | 2581 | 1 |
| Power | 5928 | 6489 | 2 |

Each echo carried 64 KiB in each direction with the same pinned SSH
host key. The device number and interface index changed after each
wake. The USB-C alert stayed armed between cycles and recorded no
cable changes. The test left Wi-Fi and the installed root offline.
After the automatic restart, B unlocked and returned to Phosh with
USB and Wi-Fi working. All 36 boot ranges matched the preflight reads.

The [installed Phosh test](phosh.md#freezing-the-installed-phosh-session)
checks the task freezer with a writable encrypted root and the UFS
link active. It uses a separate USB kernel with system sleep disabled.

## Wi-Fi PCIe host

The [PCI profile](../pkgs/kernel-ram-sleep/wlan.config) adds the channel 1
host with a masked MSI receiver. It uses the same storage and watchdog
checks as the sixth build. The RAM pin policy now also permits GPH3-0
(PERST), GPH3-1 (CLKREQ) and GPH3-4 (WL_REG_ON) on the HSI2 controller.
It checks the bank, pin count, pin functions and allowed levels.
PCIe ASPM stays off and shared clocks remain available. Profiles
7 through 10 leave endpoint bus mastering disabled. Profiles 10
through 18 enable the wireless stack. Profiles 11 through 18 load
Wi-Fi firmware and let the endpoint use DMA.

With `--wlan-stop`, [PID 1](../pkgs/kernel-ram-sleep/wlan.h) reads storage
before binding only `13120000.pcie`. It verifies the BCM4398 chip ID and
both PCI functions, checks that neither has a driver and requires both
command registers to have memory decoding alone enabled. It then stops
the host and checks that the bus and MSI domain are gone. The PMU must
read `0x4c0`, with bit 10 retained and isolation restored.

The host's `.prepare` callback checks the bus, interrupt resources,
configuration state, memory window and UFS reference before storage can
sleep. It rejects live resources, incomplete teardown and a different
suspend owner. The freezer control skips device callbacks. The remaining
five stages each require one successful preparation.

With `--wlan-restart`, PID 1 waits until the seventh storage read succeeds
before requesting one restart. The driver also checks for three timer
wakes, five preparations and a single clean stop. It discards the old PCI
scan state, takes a new active reference to UFS and preserves bit 10.
The ordinary start request remains single-use.

The first restart attempt stopped at `0x4c1` after removing isolation.
A second, clock-only attempt saw the same value even after the external
PLL locked. Both attempts returned to B without PCIe controller reads
during the failed calibration. The [stock trace](wlan-pcie.md#stock-pmu-results)
and the [Zuma channel 1 power-up code](https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-zuma-rc-cal.c#162)
place a separate power-up step between PLL startup and the PHY input
write.

With PERST held low, the clock source still on TCXO and two matching
checks of the locked PLL and PMU, the host can reverse the nine PHY
power-down writes. PHY reads and controller configuration require two
`0x401` samples. The PLL request and level clock have a separate rollback
path that needs no PHY reads. A dropped clock cleanup write still fails
the trial if a retry recovers the original state.

The first successful power-up stopped before controller reset because
the internal PLL status at PHY `0x0a80` was already `3`. The retained
path now requires exactly `3` before and after reset. It also checks for
the previous calibration value of `3` at `0x0204`. The cold start still
requires zero at both locations before calibration.

For a retained restart in the RAM kernel, the driver reads back the
PLL source selection at SOC `0x4004` and requires `0x33`. It waits
10 µs before the first of two samples. Both still require the same
external lock, level, source and control, matching internal PLL
status and an open input. A failed selection stops the attempt.
The [host model](../tests/ram-wlan-restart.py) exercises the actual
selection and sampling functions on cold and retained paths.

### DMA and masked MSI

The [resource profile](../pkgs/kernel-ram-sleep/wlan-resources.config)
extends the restart test. With `--wlan-resources`, PID 1 uses
`driver_override` to bind only the BCM4398 endpoint to `shiba-wlan-dma`.
The driver tests a coherent allocation and streaming mappings in both
directions with 36-bit DMA masks. It releases the buffers and restores
both masks to 32 bits. No device receives a buffer address. The driver
also maps and frees one masked MSI vector without installing a handler.

PID 1 checks the binding and PCI command registers, unbinds the driver,
clears the override and reads the chip ID again. The host requires a
fresh successful check on each enumeration and allows just one attempt
per enumeration. A failed check still permits hardware cleanup. Both
PCI functions must have bus mastering disabled before teardown.

### DHD attachment

With [`--wlan-attach`](../pkgs/kernel-ram-sleep/wlan-attach.config),
PID 1 writes `preflight` to `/sys/kernel/shiba_wifi_activate` after
each chip ID check. The driver attaches the bus, requests a single
MSI and checks the live interrupt state. It then takes the probe
failure path to release the handler, vector and PCI resources.
The upstream bridge may temporarily enable bus mastering. The
endpoint cannot. Both command words must return to `0x0002`.

The [RAM-only patch](../pkgs/bcm4398/shiba-ram-attach.patch) clears
the driver's global instance pointer and count on release. It checks
for a remaining PM notifier, cfg80211 instance, PCI driver data or
device enable reference before accepting the cleanup. PID 1 requires
a successful write, detached PCI functions, no remaining `pcieh`
driver, MSI vector or wireless PHY, and only loopback in the
network class. It still requests a host stop after a failed check.

The host permits one attempt per enumeration. Only a verified stop,
three timer wakes and a successful storage read allow a restart.
The restart clears the release record so a failed second probe cannot
reuse the first result. The standalone handheld preflight remains
single-use.

### Radio firmware

Use [`--wlan-radio-us`](../pkgs/kernel-ram-sleep/wlan-radio.config) only
with the verified North American hardware and firmware in the US. The
[radio patch](../pkgs/bcm4398/shiba-ram-radio.patch) is shared by the three
RAM firmware profiles. After each enumeration, PID 1 requests `US` through the
same activation attribute as the installed station. DHD loads the
firmware and checks the country reply. PID 1 verifies the endpoint
driver, wireless PHY and a clear `IFF_UP` on `wlan0`. Profile 11 has
no credentials, supplicant, packet sockets or IP stack.

PID 1 requests a synchronous `stop` even if a live check fails.
The client must release its notifier, PCI driver and network devices.
The host requires an interrupt handled by DHD, a successful endpoint
DMA drain, bus mastering off on both functions and no MSI resources
left behind. Automatic unbind during host removal cannot count as
a successful stop. A failed drain retains the DMA buffers until
restart and prevents sleep. The next enumeration must independently
pass the same checks after the last storage read.

### Isolated station

The [station profile](../pkgs/kernel-ram-sleep/wlan-station.config)
adds IPv4, packet sockets and Unix sockets only for a temporary
2.4 GHz WPA2 test in the US. Its [PID 1 helper](../pkgs/kernel-ram-sleep/station.h)
brings up `wlan0`, verifies the self-managed US domain on the current
PHY and requires carrier to be down. It then starts the supplicant
on channel 6 and checks for completed association, 2437 MHz and
carrier. Only then does it assign
`192.0.2.2/30`. There is no DHCP, DNS, default route or IPv6.

Each association must return eight fresh 1,024-byte UDP messages
unchanged from `192.0.2.1:45454` over `wlan0`. Each message gets at
most three attempts. PID 1 requests a disconnect, checks the
supplicant state and carrier independently, removes the address,
reaps the supplicant and lowers the interface. The radio then follows
the same shutdown path as profile 11. A failed check stops the test.
The station driver has a [separate carrier patch](../pkgs/bcm4398/shiba-ram-carrier.patch).
The original driver left carrier high after disassociation on the
test network. The patch starts with carrier down, raises it on
successful station connection and clears it on disconnect and stop.
The installed driver retains its existing behaviour.

### Repeated station shutdown

[`--wlan-repeat-us`](../pkgs/kernel-ram-sleep/wlan-repeat.config)
keeps the same station test and adds six more complete restarts on
the same boot. Cycle 1 precedes the suspend controls. Cycles 2–8
follow the third timer wake and final storage read. Each includes
fresh link training, driver attachment, firmware startup, association,
eight UDP exchanges, disconnect and a full stop. No additional
suspend attempts occur between these last seven cycles.

Profile 13 allows seven post-wake restart attempts. Each one
requires all five host preparations, all three timer wakes and the
matching number of clean stops. The driver consumes each attempt
before training and clears the prior client release and interrupt
evidence. A failed train or stop ends the test even if a later
cleanup succeeds. PID 1 checks the exact idle count after each stop
and reloads the 60-second watchdog once before each restart. A hung
restart cannot keep feeding the watchdog.

The wake counter in sysfs is available only in the first 45 seconds
of this profile. PID 1 checks it at the end of the last suspend stage.
Each restart uses the host driver's in-kernel count of completed
wakes, which remains valid after the sysfs window closes. The kernel
still refuses a fourth timer attempt.

#### Pending endpoint events

The BCM4398 can report a pending PCIe power management event (PME)
even with PME signalling disabled. The repeat profile checks for
this after disconnect, once both bus masters are off, DMA has drained
and the interrupt resources have been released. The driver still owns
the endpoint at this point.

The [release check](https://git.4ray.co/jean/linux-shiba/src/commit/6f91c6b5712a58e5387eba8f58f66d69919aefb7/drivers/soc/samsung/shiba-wlan-host.h)
requires the saved power management word with PME disabled. Only the
pending bit may differ. A quiet endpoint needs no write. If the bit
is set, the driver acknowledges it with a 16-bit write at offset
`0x4c` and checks all 32 bits again. A failed read, a different value
or a new event on readback stops the test. PCI rollback still rejects
a pending event on either the root port or the endpoint.

The serial report counts acknowledgments in `wlan_pme_acks` when
present. It accepts at most one per cycle between disconnect and
driver release. The [client test](../tests/wlan-client.py) checks
quiet and pending endpoints, a dropped write, invalid register
values, read failures and a second event before the final readback.

### Reconnecting between timed wakes

[`--wlan-interleave-us`](../pkgs/kernel-ram-sleep/wlan-interleave.config)
uses the same isolated WPA2 network and eight Wi-Fi sessions as
profile 13. Linux commit `4414b736dc7c` adds the RAM-only restart
checks. The installed kernel does not use this option.

| Completed step | Wi-Fi sessions before proceeding |
| --- | --- |
| Initial read of the four read-only disks | 1 |
| Freezer, device and platform controls | None |
| First timer wake and storage check | 2 |
| Second timer wake and storage check | 3 |
| Third timer wake and storage check | 4 through 8 |

PID 1 refreshes the watchdog and checks for at least 58 seconds
remaining before every session and suspend stage. Each session must
exchange eight UDP messages and finish disconnecting, draining DMA and
removing the host. The next suspend requires a fresh stop. The driver
checks the timer attempt and wake counts, rejects an armed timer and
permits restart only after the suspend owner has released control.
The third wake still exhausts the timer budget.

### Measuring station departures

`--wlan-depart-us` uses the same PID 1 and kernel configuration as
profile 16. Only the disposable build copy of the BCM4398 driver gets
the [departure recorder](../pkgs/bcm4398/shiba-ram-depart.patch).
It records the successful join callback, the call to `WLC_DISASSOC`,
its return, the firmware event handler, the driver's timeout fallback
and completion of the disconnect callback. It saves the original ioctl
result before further cleanup can change it. Event processing can race
the ioctl return or timeout.

The driver timestamps observations under a spinlock using the phone's
boot clock. It emits one numeric record after each teardown. No
addresses, credentials or frames appear in this record. A firmware
link-down event says how the local link ended. It gives no confirmation
of receipt by the AP.

### Waiting for join completion

`--wlan-joined-us` adds a [read-only join check](../pkgs/bcm4398/shiba-ram-joined.patch)
to the profile 17 driver. After all eight echoes, PID 1 checks
`/sys/kernel/shiba_wifi_joined` before issuing `DISCONNECT`. A successful
`WLC_E_SET_SSID` for this station allows immediate progress. If pending,
PID 1 polls every 10 ms for up to one second, within the existing
station deadline. Missing attributes, invalid state or expiry fail the
test and enter cleanup. The watchdog gets no extra reloads.

The attribute requires the live radio, the current network device and
an unambiguous record. It closes when disconnect starts. Teardown clears
the record before the next enumeration. The serial checker requires
a successful join at or before each disconnect, without timeouts or
failed `SET_SSID` events. Neither patch is in the installed kernel.

### Kernel comparison

Profile 14 tests the failure window from the
[ordinary allocator run](wlan-driver.md#ordinary-allocator-results)
without mounting the installed root. Use the same disposable session,
driver, firmware, AP and RAM filesystem for both kernels. Compare
the generated seeds, `init` and `out/usr/shiba-sleep.cpio` with `cmp`
before boot. The packer checks each kernel release and requires the
allocation observer with SLUB debugging disabled.

PID 1 runs eight independent station lifetimes. On every join it
checks eight UDP echoes and two TCP streams of numbered 32 KiB
blocks. Each sender runs for four seconds. Both peers check the
data and agree on the block count within six seconds per direction.
The AP now requests a 128 KiB TCP send buffer on each accepted
connection to limit the backlog if the radio slows down.
After disconnect and link shutdown,
the host driver permits one six-second freeze of userspace and
freezable kernel threads. The next link start requires a successful
thaw. The eighth shutdown ends the test.

At each join, before the first start and after the last stop, PID 1
sends 8,192 local socket messages at each queue depth, 1 and 32.
It checks the received data and the task's counters for 2 KiB socket
heads. The system-wide counters also include unrelated allocations.
The observer cannot identify which code changed a freed object.

The driver refuses device suspend in this profile. PID 1 verifies
zero wakes and Hibern8 cycles, active UFS power mode, four read-only
disks and the same direct 4 KiB read at startup and after each thaw.
It never issues the mounted-root UFS quiesce or resume commands.
The watchdog covers each freeze and the following join.

### Spare batch checks

Profile 15 adds a check at the boundary implicated in the
[transmit completion panic](wlan-driver.md#ordinary-allocator-results).
SLUB keeps a main and a spare batch of free objects on each CPU.
When both are full and the shared pool refuses another full batch,
SLUB can detach the spare and free its objects in bulk.

The 7.3.11 diagnostic records the spare pointer, count and ordered
entries when the CPU acquires a spare. It checks the cache, bounds,
alignment and linear mapping at acquisition. It compares the same
live entries before the batch can leave the CPU, under the local
lock or during offline CPU teardown. It handles partial batches and
rejects capacities above 60. It never reads object contents.

PID 1 samples the root-only `/proc/shiba_spare` after each pair of
local socket workloads. The serial checker requires ten ordered
samples, zero errors and an increase in the number of full spares
selected for bulk free and the number of pointers in those spares.
The counters cover all caches using sheaves. They cannot attribute
an event to a particular packet. The last check precedes detachment,
unlock and the bulk-free scan. A change after that check can escape
detection. The diagnostic also changes memory layout and timing.

### Host checks

Run the host models with the matching kernel source.

```sh
python3 -IB tests/ram-wlan-pins.py "$linux"
python3 -IB tests/ram-wlan.py
python3 -IB tests/wlan-transport.py "$linux"
python3 -IB tests/wlan-client.py "$linux"
python3 -IB tests/ram-wlan-restart.py "$linux"
python3 -IB tests/ram-wlan-repeat.py
```

For the two departure profiles, run both driver tests against the
unmodified RAM station derivation. Each test applies the relevant
patches in a fresh temporary directory.

```sh
driver=$(nix build --no-link --print-out-paths .#bcm4398-ram-station)
python3 -IB tests/ram-station-depart.py "$driver"
python3 -IB tests/ram-station-joined.py "$driver"
python3 -IB tests/ram-depart.py
python3 -IB tests/ram-boot-releases.py
```

To check how the parser handles incomplete or inconsistent events, run
`python3 -IB tests/ram-wlan-resources.py "$capture"` on a private serial
capture from a successful resource test. For the DHD profiles
use `python3 -IB tests/ram-wlan-attach.py "$capture"` instead.

## Reproduce the build

Use the kernel revision and builder option for the desired test.

| Profile | linux-shiba commit | Option |
| --- | --- | --- |
| Boot feeder | `05a52b68d72e1270bf45b4768153b93f11eb02c2` | Omit |
| Watchdog core | `f171a37b11b61773ba8e49e2be1209a95dd3bd23` | `--core-watchdog` |
| Pin controllers | `00e4841747e528243c23d842986e7c356e850930` | `--pinctrl` |
| Read-only UFS | `b6309b8e66a6b2d41c52a6bae335a520fa155972` | `--ufs` |
| Manual UFS Hibern8 | `9cd415ad275f3c77d0ebf1a339f259defebf5e1e` | `--hibern8` |
| UFS device sleep | `8474ae9aec6c85f05d4d9089750f61e4219e408f` | `--device-sleep` |
| PCIe stop | `a686f2ec9400f171599d935bed7c9a39de27378b` | `--wlan-stop` |
| PCIe restart | `a686f2ec9400f171599d935bed7c9a39de27378b` | `--wlan-restart` |
| PCIe resources | `4af71137801082b430025b6973b7707a26fae8c5` | `--wlan-resources` |
| DHD attachment | `0b32662834eefbc8f62c7f4cab7e5fa6ff2803f1` | `--wlan-attach` |
| Radio firmware | `ae52e3e82aaffb9ca406b7b821510397bd082c85` | `--wlan-radio-us "$private/firmware"` |
| Isolated station | `ef254b88a7ee882f5bab20f9c7914d2f1bc78b9c` | `--wlan-station-us "$private/firmware" "$work/session"` |
| Repeated station shutdown | `6f91c6b5712a58e5387eba8f58f66d69919aefb7` | `--wlan-repeat-us "$private/firmware" "$work/session"` |
| Repeated station shutdown, 7.3.11 | `5490a12460faa427fb20f8640ef6d7c9b79ad9f9` | `--wlan-repeat-us "$private/firmware" "$work/session"` |
| Task freezer, 7.3-rc7 | `d7d527742983abb7421903f7fd25f22414ed0613` | `--wlan-compare-us "$private/firmware" "$work/session"` |
| Task freezer, 7.3.11 | `214e06db8a915f92a5d8f1c93883da6dc1ea724a` | `--wlan-compare-us "$private/firmware" "$work/session"` |
| Spare batch checks, 7.3.11 | `5490a12460faa427fb20f8640ef6d7c9b79ad9f9` | `--wlan-spare-us "$private/firmware" "$work/session"` |
| Wi-Fi between timed wakes, 7.3.11 | `4414b736dc7cb6574cfeeb6e39b5fae7b9bd4f1f` | `--wlan-interleave-us "$private/firmware" "$work/session"` |
| Station departures, 7.3.11 | `4414b736dc7cb6574cfeeb6e39b5fae7b9bd4f1f` | `--wlan-depart-us "$private/firmware" "$work/session"` |
| Join completion, 7.3.11 | `4414b736dc7cb6574cfeeb6e39b5fae7b9bd4f1f` | `--wlan-joined-us "$private/firmware" "$work/session"` |
| Awake side keys, 7.3.11 | `990a79534e3104940b8c3abb8d06402037cf3c61` | `--side-keys` |
| Power wake, 7.3.11 | `990a79534e3104940b8c3abb8d06402037cf3c61` | `--power-wake` |
| Power wake with read-only UFS, 7.3.11 | `b3ade498974c7879cda0f74484e1c04e09fcab61` | `--power-wake-ufs` |
| Display blanking and redraw, 7.3.11 | `f44d286a7e859ecd80b51d165ea7de35990f0899` | `--power-wake-display` |
| SPI20 host suspend, 7.3.11 | `9af10117b198d0c26d27084b9552406a8a26f40a` | `--spi-host` |
| ACPM chip ID, 7.3.11 | `6f9acddbf65aa86aa38b5f370aadcc2ce862d7e2` | `--acpm-read` |
| Samsung PMIC driver, 7.3.11 | `24d8d76f7c893bd9570660f1db19782e3c63c6f2` | `--acpm-mfd` |
| Touchscreen supply controls, 7.3.11 | `a9b5ee2c3fed1548cbcae115bcce987f4fb43410` | `--touch-rails` |
| Touchscreen regulator registration, 7.3.11 | `35787827912ba9b6d0e68638a66ed22902ec1880` | `--touch-provider` |
| Touchscreen resource acquisition, 7.3.11 | `4ef4d62e9e2827a6613cba36164eb17dc46451d6` | `--touch-consumer` |
| Touchscreen reset held low, 7.3.11 | `db25018fdb003ae5f3ae27cccb0195372d5a2d4e` | `--touch-reset` |
| Touchscreen supply cycles, 7.3.11 | `f53a20a050e06ad3e3e00fe118dc2ef42be46ef1` | `--touch-power` |
| Touchscreen reset release, 7.3.11 | `afc8187069dcb64cf494ea3c76044c56795f2f0b` | `--touch-release` |
| Touchscreen identity, 7.3.11 | `372b26ab74e32a984269a3551335a488e01c454f` | `--touch-identity` |
| Post-resume tap, 7.3.11 | `8cc52541f3a185169f2b8a8b47dc21dc1d661a30` | `--touch-irq` |
| Goodix input across suspend, 7.3.11 | `a3e53fd8138f5bab4cfd64c8763e5dc1ee4834b1` | `--touch-input` |
| Power wake with Goodix input, 7.3.11 | `d28e80d9542c74298e03c9f13f09360c99c09c1a` | `--touch-power-wake` |
| Idle USB peripheral, 7.3.11 | `9f67c61a652a7258d9623b2f6030ed50cffe9af0` | `--usb-udc` |
| USB loopback, 7.3.11 | `a79023c218d157541048d03d96590224d1cf8b8b` | `--usb-loopback` |
| USB RNDIS, 7.3.11 | `44cbed1fa4e70f4fce795cd1c29cd55b6a67dc33` | `--usb-rndis SESSION` |
| USB-C alert, 7.3.11 | `1b305168b812ac82d0b2adb5aaeab9f13bc2461c` | `--usb-tcpm SESSION` |
| USB replug, 7.3.11 | `1b305168b812ac82d0b2adb5aaeab9f13bc2461c` | `--usb-replug SESSION` |
| Managed USB-C sink, 7.3.11 | `5ca3a1732fb1712b14d845f79fd0dc4f414b193b` | `--usb-managed SESSION` |
| Power wake with touch and USB, 7.3.11 | `67638440b2a5f38963809e366235c4885ac81c8a` | `--usb-touch-wake SESSION` |

The host needs the usual kernel build tools, Python 3, LZ4,
`mkbootimg`, `unpack_bootimg` and an ARM64 compiler with static libc.
The earlier cross builds used GCC 16.2.0 and binutils 2.46. The side
button builds used Clang and LLD 21.1.8 with `LLVM=1` for the kernel.
For the static init, a local cross compiler wrapper used the same
Clang and LLD with ARM64 glibc 2.44 and GCC 16.2.0 runtime objects. Use
absolute paths or put the tools on PATH. Omit `CROSS_COMPILE` for a
native ARM64 build and omit `STATIC_LIBDIR` if GCC finds libc.a.
Set `audit` to the [matching factory audit](stock-boot-audit.md#prepare-a-matching-boot-image)
and `linux` to the kernel checkout. Keep build artifacts outside both
repositories.

The attachment build also needs Git, tar, patch, pkg-config, host
OpenSSL headers and Nix with flakes. Use a clean Linux checkout at
the listed commit. The builder extracts that commit into the build
directory and runs `nix build --no-link .#bcm4398-ram-source` against
this flake. The derivation uses the [same pinned public source and
patches](../pkgs/bcm4398/source.nix) as the station build, plus the
RAM-only patch. It disables ARP offload because this profile has no
IP stack. The firmware loader has no embedded files. The driver
rejects firmware access in preflight mode.

```sh
export CROSS_COMPILE=aarch64-unknown-linux-gnu-
export STATIC_LIBDIR=/absolute/path/to/arm64-static-libc/lib
work=$(mktemp -d)
bash tools/shiba-ram-sleep-build.sh --wlan-attach "$linux" "$work/build" "$audit" "$work/boot.img"
python3 -IB tests/ram-wlan-dhd.py "$work/build/linux/drivers/net/wireless/broadcom/bcm4398"
```

The radio test needs the same tools. Nix prepares the public
`bcm4398-ram-radio` driver and signed regulatory database. Use a
[private firmware directory](wlan-firmware.md) outside Nix and all
repositories. The build directory and output must be new absolute
paths under an owner-only directory. Keep **the entire build tree,
image and pack report private**. The firmware is in the initramfs
inside the kernel. The packer verifies all seven files against
the inputs, including their permissions and contents.

```sh
work=$(mktemp -d)
regdb=$(nix build --no-link --print-out-paths .#packages.aarch64-linux.shiba-wireless-regdb)
python3 -IB tests/ram-wlan-private.py "$linux" "$regdb"
bash tools/shiba-ram-sleep-build.sh --wlan-radio-us "$private/firmware" "$linux" "$work/build" "$audit" "$work/boot.img"
python3 -IB tests/ram-wlan-radio-dhd.py "$work/build/linux/drivers/net/wireless/broadcom/bcm4398"
```

For the station test, also provide GNU `readelf`. The
[session generator](../tools/shiba_ram_lab.py) creates a fresh random
test network name and WPA2 key. **Never use an existing network
credential.** Keep the session, hostapd file, build directories
and images together under a private temporary directory outside
Git and the Nix store. Delete them when the test ends. No station
credential or private radio file goes through a Nix derivation.

```sh
work=$(mktemp -d)
python3 -IB tools/shiba_ram_lab.py "$work/session"
python3 -IB tools/shiba_ram_lab.py "$work/session" --ap-config "$work/ap.conf"
tools=$(nix build --no-link --print-out-paths .#packages.aarch64-linux.shiba-station)
python3 -IB tests/ram-station-tools.py "$tools"
python3 -IB tests/ram-station-lab.py "$tools"
python3 -IB tests/ram-station.py
bash tools/shiba-ram-sleep-build.sh --wlan-station-us "$private/firmware" "$work/session" \
    "$linux" "$work/build" "$audit" "$work/boot.img"
python3 -IB tests/ram-station-carrier.py "$work/build/linux/drivers/net/wireless/broadcom/bcm4398"
```

Use a spare AP-capable radio where 2437 MHz permits initiating
transmission. Run the following inside a dedicated network namespace
containing only loopback and that radio. Leave forwarding and IPv6
disabled, with no uplink or bridge. Set `ap` to the interface name.
Keep hostapd logs private. Start the echo service shortly before the
USB boot and leave the AP running until both disconnects. Stop the AP
and restore the interface when done.

```sh
umask 077
stdbuf -oL -eL hostapd -i "$ap" "$work/ap.conf" >"$work/ap.log" 2>&1 &
ap_pid=$!
```

Wait for `AP-ENABLED` in `ap.log` and verify the isolated interface.
Then start the echo service. Keep the same shell open to stop hostapd
with `kill -TERM "$ap_pid"` after collecting the live log.

```sh
ip address add 192.0.2.1/30 dev "$ap"
python3 -IB tools/shiba-ram-echo.py "$ap"
```

The [echo service](../tools/shiba-ram-echo.py) needs permission to
check the initial network namespace and bind to the AP interface.
It accepts only the test address and message size. It has a 165-second
limit. Confirm 16 distinct requests and two joins and disconnects on
the AP, then verify the serial capture independently.

For profile 13 substitute `--wlan-repeat-us` in the build command.
For profile 16 use `--wlan-interleave-us`. In both cases add
`--repeat` to the echo command. Leave the AP running until
the eighth disconnect. Require 64 distinct requests and eight
complete pairs of AP connect and disconnect events. Retransmissions
do not count as new messages. Use a fresh session and private build
directory for each series.

The RAM and installed kernel releases are checked independently.
Profiles 13 and 14 accept either 7.3-rc7 or 7.3.11 for the RAM
kernel. Profiles 1–12 require rc7 and profiles 15–37 require 7.3.11.
For profile 13 or 16 returning to the [7.3.11 installation](handheld.md#updating-the-installed-wi-fi-kernel-to-7311),
save the echo service's standard output to `peer.log`. After the eighth
disconnect, copy `ap.log` to `ap-live.log` **before stopping the AP**.
Use the plain, untimestamped hostapd format above. Check that the AP
has no authorized station left. Keep all three logs private.

```sh
python3 -IB tests/ram-sleep.py "$capture" --installed-release 7.3.11 \
    --peer "$work/peer.log" --ap-log "$work/ap-live.log"
python3 -IB tests/ram-wlan-attach.py "$capture" --installed-release 7.3.11
```

The peer must report exactly 64 distinct requests. The AP check requires
eight ordered pairs on one interface and matches the station within
each pair. It rejects logs containing AP shutdown. When hostapd exits
it can record a disconnect for a station that still appears authorized.
For earlier captures without a live snapshot, omit `--ap-log` and
report the scope of the available evidence.

For profiles 17 and 18 start the observer on fresh, private, append-only
hostapd and UART logs on the same workstation as the echo service.
Use the commands below in separate terminals. Run the echo service
in the isolated AP namespace in place of the previous echo command.

```sh
python3 -IB tools/shiba-ram-depart.py --watch "$work/ap.log" "$capture" >"$work/events"
python3 -IB tools/shiba-ram-echo.py "$ap" --repeat --time-replies \
    >"$work/peer.log" 2>"$work/replies"
```

Keep the AP up through the observer's ten-second window after the
eighth driver report. Save the live AP snapshot before stopping it.
Check the peer and serial records separately from the AP departure
count so an incomplete AP log can still be investigated.

```sh
python3 -IB tests/ram-sleep.py "$capture" --installed-release 7.3.11 \
    --peer "$work/peer.log" >"$work/report"
python3 -IB tools/shiba-ram-depart.py --compare "$work/events" "$work/replies" "$work/report"
python3 -IB tests/ram-sleep.py "$capture" --installed-release 7.3.11 \
    --peer "$work/peer.log" --ap-log "$work/ap-live.log"
```

Each cycle's reference time is just before sending its eighth distinct
echo reply. Retransmissions do not move it. The observer records when
hostapd and UART lines become visible on the host. Subtracting the
elapsed time between a driver event and its print from UART receipt
gives an upper estimate for the event time (`*_by_ms`). The interval
`join_to_call_ms` uses only the phone clock. A negative value means
the join callback came after disconnect started. A null value means
the success handler did not run during that session. Serial and log
buffering can widen this bound. Never subtract absolute readings from
the two machines. A missing last departure is reported as `null`.
The independent AP check still fails in that case. Run
`python3 -IB tests/ram-depart.py` to check the correlation logic.

Omit `--installed-release` for historical captures returning to rc7. The default
still rejects a 7.3.11 return. An unexpected third kernel fails either
check. The second banner only establishes the return kernel release.
Check the installed kernel notes, root, station and slot flags separately.
Run `python3 -IB tests/ram-boot-releases.py` to exercise the release
combinations using synthetic banners.

For profile 14 run `python3 -IB tests/ram-compare.py` on the host.
Build both listed commits in separate directories with
`--wlan-compare-us`. Start a fresh instance of the following service
in the isolated namespace for each boot. It accepts only the test
station and stops after eight pairs of transfers or a 450-second
deadline. Leave hostapd running until the eighth disconnect.

```sh
python3 -IB tools/shiba-ram-echo.py "$ap" --compare >"$work/peer.log"
```

Capture serial through the return to the installed system. Check that
the AP logged eight connections and eight disconnects. Compare the
transfer counts and test the serial verifier against damaged records.

```sh
python3 -IB tests/ram-sleep.py "$capture" --peer "$work/peer.log"
python3 -IB tests/ram-wlan-attach.py "$capture"
```

For profile 15 run `python3 -IB tests/wlan-spare.py "$linux"` and
`python3 -IB tests/ram-compare.py`. Use `--wlan-spare-us` for the
image and the same `--compare` echo service and capture checks.
To increase traffic on the same 2437 MHz channel, generate the AP
configuration with `--ht20` alongside `--ap-config`. This enables
WMM, 802.11n and optional 802.11ax with 20 MHz channel width.
Use `--ht20 --no-he` if the AP cannot advertise 802.11ax. Verify
the negotiated rates on the AP. Keep the station identity private.

Discard private build trees, images, AP configuration and session
after the comparison. Keep serial and AP logs out of source control.

The builder checks the normalized configuration, embedded archive,
watchdog owner, ARM64 init and v4 image round trip. It has no device
access. Two clean builds matched for each profile from 2 through 13.
Clean rebuilds of profiles 19 through 37 from the listed Linux revisions
also matched the images used on the Pixel byte for byte.
For each of profiles 38 through 42, two clean builds with the same disposable
client key matched byte for byte. The firmware and RNDIS profiles omit digests
because their inputs include private or session-specific files.

| Profile | Bytes | Boot image SHA-256 |
| --- | ---: | --- |
| Boot feeder | 2,359,296 | `1a09c3d70c43b4ef638eab893ed4be54315657a50fb6f86dda0a9b8e118bc4cd` |
| Watchdog core | 2,387,968 | `5fed75d01bb4a0049b632be3ad69dccebb80158670d1314fbcc0889d3d970c47` |
| Pin controllers | 2,387,968 | `5a01ca740f076e24a76e0da6149787d6658fcb7aa12ece14ff2059444a88cc06` |
| Read-only UFS | 2,805,760 | `647bd5fbc535179d78600c5b3e5048cbf56adbb1e72efe2dec629cf0d630bcd7` |
| Manual UFS Hibern8 | 2,805,760 | `20e55648483dbcce8a8ae841845d9ca340bb108c5f4b70922bd674a2be69c7c1` |
| UFS device sleep | 2,805,760 | `4ca15301120dd95579cbeea6c13fb06b2d96c82159276fcdcf0a8ab0a4c29134` |
| PCIe stop | 3,018,752 | `08cd59795d3a51124409014870b00a27d648ff33a90e16de4c0bc2f3f452f18e` |
| PCIe restart | 3,018,752 | `8e5c82a7700fc2ea75414e7c6e1ac7e9b103d6951d0e76ebe95d29c820606953` |
| PCIe resources | 3,022,848 | `bc19bd78338ab70bb247949d2f2e3aae7ddd9209067c1ec497fc0d8225678edd` |
| DHD attachment | 4,415,488 | `a619792df2dd30f208439f983c900432fcac19de43d65df8fd1ac13dde343055` |
| Awake side keys | 2,433,024 | `3408ba373f6ec4de1a8577f8b8218bdcd1518f252ca831970e86c3a49629bec9` |
| Power wake | 2,433,024 | `a33eee8235818bc47d09d9f90716c47f189912e9f48a962ce4a2a2419c6574f2` |
| Power wake with read-only UFS | 2,850,816 | `82f2d3f0b2e70de36b91c00519cfc3c17c896e73bc1bc560c1c9c082b8ad534b` |
| Display blanking and redraw | 3,244,032 | `2e168ac130178f2fff9b500adff08205e431a655faeccb5c24b13a8c5867f5cd` |
| SPI20 host suspend | 3,280,896 | `79c0339a2d006fa8bd43fd3c83a66c4e09ed0b3f5cdec0275c80c844f32eecaf` |
| ACPM chip ID | 3,293,184 | `48b0f41d494cb6bfcabd2f83f714757537b4eac84458950dd8db55b01a0533fa` |
| Samsung PMIC driver | 3,305,472 | `bb888ff8bf7f56218f63e209bbeadaf40256347a0195e2613e0b18ce922ce131` |
| Touchscreen supply controls | 3,305,472 | `f669a46579c3983d3a34533f711085c8f03430610d88145f089194ac1cc5b02b` |
| Touchscreen regulator registration | 3,305,472 | `db55c57054bf3bb20b1c621551162e5739c762042d4b463c6150c8f60ebc9381` |
| Touchscreen resource acquisition | 3,309,568 | `8d7ed7101ff7f22a2ee28d0002a7825466c657b4915f681516edcd096f54b991` |
| Touchscreen reset held low | 3,309,568 | `01f41f2c85d4f5c94bf94535449a94b7495933b45411d6892145d2fbfe28d74b` |
| Touchscreen supply cycles | 3,309,568 | `a11dfa1c4a26bd897448b433b5cc9f31d0687ee7d0d1c003ae4ccbcf8f65c95e` |
| Touchscreen reset release | 3,309,568 | `57d3a65c3650186b6107c3102c54a026cfd9264192452ff5c4c72105c00d366c` |
| Touchscreen identity | 3,313,664 | `9bfe1e29b65fd1f0eba2bd27baef092c12c9495840438db49839b6db129fab26` |
| Post-resume tap | 3,317,760 | `061af807fa8ee0fa4a5362991f1180ff70ddb84ac0ee3dd467ff37c98375995e` |
| Goodix input across suspend | 3,321,856 | `7b3374eee1abe7ccdab786ceea5d8bd27b36707c6e9b5410bec80ff087ce04e7` |
| Power wake with Goodix input | 3,321,856 | `f88d0eba72684e173a7ab9722ed0f5608f50a350d479c8a94c486fd919b0d6b0` |
| Idle USB peripheral | 2,875,392 | `350c4d54ee4081ac600a7ad76aaa5a35922970fa742511c18c8295a380204d95` |
| USB loopback | 2,916,352 | `da030831c15a387a247be14b0cf2966d6b5d2f42324e2ad9969d90fc18f1dea4` |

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
`python3 -IB tests/ram-sleep.py "$capture"` for a return to rc7.
Add `--installed-release 7.3.11` for the current installation.
Profile 37 also requires the [loopback transfer log](#usb-loopback-across-suspend).
The checker requires
ordered events for the selected profile, watchdog observations and a normal
restart. For profiles 2–13 and 16–37 it also checks the duration
between counter samples against the 24.576 MHz source divided by 176 and
128, allowing three ticks of error. It rejects reloads inside a
stage. Profiles 16–18 also require eight distinct watchdog refreshes
before the eight Wi-Fi sessions. For profiles 14 and 15 it checks
one fresh watchdog sample before each
task freeze and rejects any device suspend. The output contains only
measurements.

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

### Device sleep results

On two boots of the same image the device acknowledged sleep before
each Hibern8 entry and active mode after each exit. Each boot had
five complete pairs, two in PM controls and three in timer tests.
The freezer control left the counts at zero.

| Stage | Timer to wake, run 1 / 2 | Complete state write, run 1 / 2 | Counter decrease, run 1 / 2 |
| --- | ---: | ---: | ---: |
| Freezer control | — | 5149 / 5149 ms | 5632 / 5632 |
| Device control | — | 5247 / 5247 ms | 5743 / 5742 |
| Platform control | — | 5424 / 5424 ms | 5935 / 5936 |
| Idle 1 | 2027 / 2027 ms | 2339 / 2339 ms | 2569 / 2570 |
| Idle 2 | 2023 / 2031 ms | 2334 / 2334 ms | 2563 / 2564 |
| Idle 3 | 2019 / 2003 ms | 2334 / 2302 ms | 2563 / 2529 |

All 14 power-mode queries returned the active baseline and all
seven direct reads per boot matched. All four LUNs remained read-only.
The counters recorded no writes, discards or flushes. The serial
checker rejected 62 modified traces per boot, including an incorrect
power byte, missing wake, stale count and wrong active mode.

Both restarts returned to confirmed B with automatic unlock and
Wi-Fi association. The Pixel sent 771 and 758 Mbit/s and received
860 and 893 Mbit/s on the local peer. DNS, HTTPS and time sync
passed with zero wireless interface errors or drops. All 36 boot
ranges, misc and both slot records matched after each restart.

### PCIe results

Each run completed five storage sleep cycles, five host preparation
checks and seven matching direct reads. The restart image identified
the BCM4398 twice on each boot. The second enumeration followed the
last storage read. Both times the PMU read `0x4c1` before the wake
sequence and `0x401` afterward. The internal PLL status stayed at `3`
through input opening, source selection and controller reset.
Every stop removed both PCI functions and restored the masked MSI
receiver. No endpoint vectors were mapped.

The first two timing columns describe the RAM tests. The last two
columns show traffic on the installed Wi-Fi system after the reboot
into B. They measure local network throughput after recovery.

| Run | Timer wake (ms) | Complete state write (ms) | Sent (Mbit/s) | Received (Mbit/s) |
| --- | --- | --- | ---: | ---: |
| Stop | 2031, 2027, 2027 | 2339, 2334, 2334 | 735 | 920 |
| Restart 1 | 2019, 2003, 2015 | 2339, 2334, 2334 | 631 | 914 |
| Restart 2 | 2023, 2003, 2015 | 2339, 2302, 2334 | 738 | 907 |

All three returns used automatic disk unlock and rejoined Wi-Fi. Both
slot records, misc and all 36 boot ranges matched before and after.
The serial checker rejected 73 modified traces for the stop control
and 82 for each restart. The reset model tested 512 combinations of
cold and retained PLL states. The packer accepted all eight profiles
and rejected 112 incorrect kernel, init or profile combinations.

### PCIe resource results

Two boots of the ninth image each completed both resource checks,
three timer wakes, five storage sleep cycles and seven matching reads.
The second driver bind on each boot followed the last read. Both
unbinds left the endpoint detached and bus mastering disabled.
These checks cover the host mappings and vector lifetime. They do
not exercise device DMA or interrupt delivery.

| Run | Timer wake (ms) | Complete state write (ms) | Sent on B (Mbit/s) | Received on B (Mbit/s) |
| --- | --- | --- | ---: | ---: |
| Resources 1 | 2023, 2015, 2015 | 2339, 2334, 2334 | 715 | 879 |
| Resources 2 | 2023, 2023, 2027 | 2339, 2334, 2334 | 683 | 918 |

After each test the installed system on B unlocked automatically and
rejoined Wi-Fi. Both slot records, misc and all 36 boot ranges matched
the pre-test checks. The serial checker rejected 69 modified traces
per capture. The image checker accepted all nine profiles and rejected
144 incorrect combinations of kernel, init and profile.

### DHD attachment results

On each of two boots the Pixel reached all six DHD stages in order,
first after the initial storage read and again after the seventh read.
Each probe armed MSI with endpoint bus mastering disabled and released
the driver before PCIe shutdown. The serial trace recorded three timer
wakes and five UFS sleep cycles on each boot.

| Run | Timer wake (ms) | Complete state write (ms) | Sent on B (Mbit/s) | Received on B (Mbit/s) |
| --- | --- | --- | ---: | ---: |
| Attachment 1 | 2023, 2023, 2031 | 2339, 2334, 2334 | 716 | 879 |
| Attachment 2 | 2027, 2015, 2015 | 2339, 2334, 2334 | 587 | 925 |

Both returns to B unlocked the disk and joined Wi-Fi automatically.
Traffic was measured on the installed system after reboot. Both slot
records, misc and all 36 boot ranges stayed unchanged. The parser
rejected 90 damaged traces per run. The image checker accepted all ten
profiles and rejected 180 incorrect kernel, init or profile combinations.

### Radio firmware results

Two independent builds matched. On each of two temporary boots the
Pixel started firmware twice, verified the US country reply twice and
kept the station down. All four starts delivered an interrupt to DHD.
All four stops drained DMA and released the PCI, MSI and network
resources. Each boot completed five UFS sleep cycles, seven matching
reads and three timed wakes. The checker rejected 142 altered traces
per boot.

| Run | Timer wake (ms) | Complete state write (ms) | Sent (Mbit/s) | Received (Mbit/s) |
| --- | --- | --- | ---: | ---: |
| 1 | 2007, 2027, 2031 | 2307, 2334, 2334 | 787 | 918 |
| 2 | 2007, 2019, 2015 | 2307, 2334, 2334 | 761 | 914 |

The traffic measurements above are from the installed system **after
reboot**. Both returns unlocked automatically and rejoined Wi-Fi.
Both slot records, misc and all 36 boot ranges stayed unchanged.

### Isolated station results

Three consecutive USB boots of the same image each completed two
WPA2 associations on channel 6. The Pixel exchanged eight distinct
1,024-byte UDP messages with the isolated AP per association and
verified every echoed byte. The AP independently recorded 48 distinct
requests and six pairs of connect and disconnect events across the
three boots. The Pixel had to start with carrier down each time.

All six stops released DHD, drained DMA and restored the MSI receiver
and host. Each boot completed three timed wakes, five UFS device sleep
cycles and seven matching storage reads. The serial checker rejected
178 altered traces per boot.

| Run | Timer wake (ms) | Complete state write (ms) | Sent on B (Mbit/s) | Received on B (Mbit/s) |
| --- | --- | --- | ---: | ---: |
| 1 | 2023, 2027, 2031 | 2339, 2334, 2334 | 523 | 929 |
| 2 | 2011, 2019, 2015 | 2339, 2334, 2334 | 750 | 918 |
| 3 | 2003, 2023, 2019 | 2307, 2334, 2334 | 774 | 925 |

The rates are separate LAN checks after each automatic reboot into
the installed system. Both slot records, misc and all 36
checked boot ranges stayed unchanged.

Earlier controls caught three failures. With no AP the association
timed out and PID 1 stopped the radio without entering suspend.
With the AP and the original carrier handling, the first disconnect
failed the carrier check. An early image with carrier tracking then
passed both exchanges but reported `-EIO` on the final PCIe stop
after MSI release. That run failed. The kernel now reports the stop
stage on error. All teardown checks remain in force. The error did
not recur in these three runs and its cause is still unknown.

### Repeated station shutdown results

Three runs of the [first diagnostic build](https://git.4ray.co/jean/linux-shiba/commit/27736397bc672435660c5c616491ef187099c8ce)
completed eight station cycles each.
Each run had three timer wakes, seven post-wake PCIe restarts and
eight verified DMA drains and interrupt releases. The isolated AP
recorded eight connections, eight disconnects and 64 distinct UDP
requests in each run. The checker rejected 770 damaged traces per run.

| Run | Timer wake (ms) | Cycle 8 start (s since boot) | Sent on B (Mbit/s) | Received on B (Mbit/s) |
| --- | --- | ---: | ---: | ---: |
| 1 | 2031, 2003, 2015 | 50.74 | 796 | 901 |
| 2 | 2023, 2019, 2023 | 50.77 | 687 | 851 |
| 3 | 2007, 2031, 2007 | 56.33 | 692 | 909 |

Cycle start times come from the PID 1 watchdog reload. Rates were
measured separately on the normal LAN after rebooting into B. All three
returns unlocked automatically. Both slot records, misc and all
36 checked boot ranges matched.

Two development runs failed. The first completed six cycles before
PID 1 reread the wake counter after its 45-second deadline. The
second ran all eight exchanges but the last stop failed at
`config-restore`. The radio had disconnected and the driver had
released the client. The host still failed the run.

The diagnostic build reports which bus had a pending event or which
restore step first needed a retry. A retry still fails the run even
if the second attempt restores the register.

### Endpoint PME results

A further control boot failed on its first stop, before suspend.
The station had exchanged eight messages and disconnected. The
driver reported `stage=pme bus=1` at rollback with no restore retry.
This identifies a pending event on the BCM4398. The earlier failures
had less detailed logs, so their exact cause remains unknown.

Three consecutive boots with the [release check](#pending-endpoint-events)
used the same kernel configuration, initramfs and isolated access point
as the failing control. The table lists the cycles that required an
acknowledgment. Each boot completed eight associations, 64 distinct
UDP exchanges and eight full stops. The AP confirmed the connections,
messages and disconnects. The checker rejected 834 damaged traces per boot.

| Run | PME cycles | Timer wakes (ms) | Sent on B (Mbit/s) | Received on B (Mbit/s) |
| --- | --- | --- | ---: | ---: |
| 1 | 2 | 2027, 2027, 2019 | 283 | 918 |
| 2 | 8 | 2011, 2015, 2015 | 387 | 847 |
| 3 | 5 | 2011, 2019, 2019 | 707 | 930 |

All three boots returned automatically to the installed system on B.
The rates above measure the normal LAN after reboot. Both slot
records, misc and all 36 checked boot ranges matched. With B’s kernel
configuration the PCIe driver object was byte-identical before and
after the change.

### Linux 7.3.11 suspend-to-idle results

One RAM boot of profile 13 ran on the same Linux revision as the
[confirmed 7.3.11 client](handheld.md#updating-the-installed-wi-fi-kernel-to-7311).
The first Wi-Fi session finished before suspend. The other seven
sessions ran after the third wake. Wi-Fi was off during sleep.

| Measurement | Results in order (ms) |
| --- | --- |
| Freezer, device and platform controls | 5154, 5247, 5424 |
| Timer to wake | 2019, 2019, 2015 |
| Complete state write | 2339, 2334, 2334 |

The four UFS disks remained read-only. Five device sleep and Hibern8
cycles completed, and seven reads passed with the device back in active
mode. The driver drained DMA and released interrupts on all eight Wi-Fi
stops. One stop acknowledged a pending endpoint power event.

The isolated AP recorded eight ordered join and disconnect pairs
and 64 distinct UDP requests. The serial checker rejected 834 damaged
captures. It rejected the real capture when configured to expect an
rc7 return. The installed 7.3.11 boot restored automatic unlock and
Wi-Fi. Both slot records, the update state and all 36 measured ranges
matched. A separate transfer on the normal LAN reached 616 Mbit/s
sent and 921 Mbit/s received.

### Wi-Fi between wakes on Linux 7.3.11

Three USB boots of the same [profile 16](#reconnecting-between-timed-wakes)
image each completed three timed wakes. Wi-Fi rejoined after every
wake. The Pixel confirmed 64 UDP round trips and eight local shutdowns
per boot. Each shutdown released the client, interrupts and DMA. The
four disks stayed read-only through five device sleep and Hibern8
cycles and seven reads per boot. The encrypted root stayed closed.

| Boot | Timer to wake (ms) | Complete state write (ms) | AP joins / departures before shutdown |
| --- | --- | --- | --- |
| 1 | 2027, 2027, 2015 | 2339, 2358, 2346 | 8 / 8 |
| 2 | 2003, 2031, 2003 | 2339, 2358, 2325 | 8 / 7 |
| 3 | 2031, 2015, 2003 | 2339, 2338, 2329 | 8 / 8 |

**Boot 2 failed the AP departure check.** The AP still showed the
last station as authorized after 88 seconds. Stopping hostapd generated
the eighth departure. Counting the final log alone would have missed
the failure. The first run already required eight departures before
the supervisor could mark the test complete.

On boot 3 the host sampled the AP station table 606 times at intervals
up to 119 ms. The third authorization lasted about 6 seconds and
cleared one sample before the fourth. The other seven lasted about
0.11–0.22 seconds. The final station table was empty. These are
sampled authorization intervals, including traffic. An ordered pair
of events alone cannot establish prompt removal. Local carrier loss
and driver teardown do not establish that the AP received a departure
frame. Neither observation identifies where the delay arose.

The isolated peer counted 64 different requests on each boot. The
serial checker rejected 845 damaged traces per run, including moving
the Wi-Fi sessions past the next sleep. No panic or warning appeared.
Each normal return to confirmed B restored automatic KeyMint unlock,
Wi-Fi, DNS and HTTPS. The 36 measured boot ranges and slot records
matched on every return. On the normal LAN the Pixel sent at 654,
587 and 674 Mbit/s and received at 920, 930 and 911 Mbit/s in order.

### Station departure results

The first recorder flagged an unexpected event in session 7. The AP
recorded its departure 3.58 seconds after the last reply. That build
lacked the event status and failed validation. Profile 17 records the
status and distinguishes a failed `WLC_E_SET_SSID` from a link-down
event and a driver timeout. The first capture still fails validation.

On the next boot all eight sessions passed association, traffic and
local cleanup. In session 2 the success handler never ran. The driver
handled `WLC_E_SET_SSID` status 4 (`WLC_E_STATUS_ABORT`) 6.5 ms after
requesting disconnect. It returned from the disconnect callback within
88 ms of the last echo reply. The AP reported the departure 6.05 seconds
after that reply, just 61 ms before the next join. In the seven other
sessions the driver had already seen join success. All seven received
`WLC_E_LINK` with reason 2 and the AP recorded their departures within
40 ms of the last reply. No driver timeout fired.

Two boots of the same [profile 18](#waiting-for-join-completion) image
each completed three timer wakes, eight associations and 64 UDP round
trips. All 16 disconnects followed a successful join callback. Every
one produced `WLC_E_LINK` with status 0 and reason 2. There were no
driver timeouts. The AP recorded all departures while it was still
running, and its station table was empty after each run.

| RAM boot | Timer to wake (ms) | Join check duration by session (ms) | AP departure after last reply (ms) |
| --- | --- | --- | --- |
| 1 | 2007, 2019, 2023 | 0, 0, 0, 0, 37, 0, 0, 0 | 13.9–46.9 |
| 2 | 2027, 2011, 2011 | 0, 0, 37, 0, 23, 0, 47, 1 | 6.0–53.3 |

The driver can pass traffic before it handles the successful join
notification. Waiting for that notification avoided the abort in
these runs. The AP times measure when the observer saw the log line.
Its longest polling gap was 7.8 ms rounded up. The earlier 88-second
case had no firmware trace, so its cause remains open.

The serial checker rejected 1,094 damaged traces per boot. Both runs
returned to confirmed B with automatic unlock and Wi-Fi. Slot records
and all 36 boot ranges matched. On the normal LAN the Pixel sent at
615 and 600 Mbit/s and received at 881 and 914 Mbit/s respectively.
The installed kernel still disables suspend.

### Task freezer comparison results

Both kernels passed [profile 14](#kernel-comparison) on the same
Pixel 8. The two builds had byte-identical configuration seeds,
ARM64 init programs and embedded RAM filesystems. The generated
configurations differed in release labels, the new
`CONFIG_HAVE_EXIT_THREAD` capability on stable and the removal of an
unused, disabled Intel driver option. Each boot image repacked
identically. The installed kernel stayed on 7.3-rc7.

| Measurement per RAM boot | 7.3-rc7 | 7.3.11 |
| --- | ---: | ---: |
| Successful joins and disconnects | 8 | 8 |
| Verified UDP echoes | 64 | 64 |
| TCP bytes sent by Pixel | 56,393,728 | 57,835,520 |
| TCP bytes received by Pixel | 20,250,624 | 20,545,536 |
| Freeze and thaw time over seven holds, ms | 6,028–6,236 | 6,032–6,256 |
| Immediate sends with a nonempty / empty main batch | 81,920 / 0 | 81,919 / 1 |
| Queued sends with a nonempty / empty main batch | 75,610 / 6,310 | 75,520 / 6,400 |
| Allocation fallbacks during local socket sends | 0 | 0 |
| Endpoint PME acknowledgements during shutdown | 0 | 1 |

The AP confirmed all 16 TCP byte counts on each boot. Both kernels
verified 163,840 local messages, eight clean DMA shutdowns and eight
direct UFS reads. The serial checker rejected 942 damaged versions
of each capture. Neither kernel panicked.

Both automatic reboots returned to the installed B image. The slot
flags, misc and all 36 checked boot ranges matched. Automatic unlock
and Wi-Fi startup worked. On the usual LAN after the control, B sent
at 567 Mbit/s and received at 871 Mbit/s. After the stable trial it
sent at 679 Mbit/s and received at 912 Mbit/s. Neither return showed
interface errors or drops. These rates describe the installed kernel.

This comparison cannot show that 7.3.11 fixed the earlier crashes.
The control also passed. The isolated 2.4 GHz network carried about
12–14 Mbit/s from the phone and 4–5 Mbit/s towards it, far below
the traffic in the [mounted-root trial](wlan-driver.md#ordinary-allocator-results).
The RAM root also omits the normal userspace workload, USB networking
and UFS management callbacks. These results apply to the comparison
profile only.

### Spare batch results

We ran [profile 15](#spare-batch-checks) on 7.3.11 with WMM, HT
and HE enabled on the same 20 MHz channel. The first two attempts
used `e57a406aab8053b8f843f22056934c7bf0480fab`. Both failed and
returned to B without a panic.

1. The Pixel sent at 92.6 Mbit/s in the first cycle. On the second
   download the AP timed out waiting for the final block count.
   We bounded the AP send buffer and kept the deadlines unchanged.
2. With the same Pixel image, five TCP pairs completed. After the
   fifth thaw, the sixth link start failed with `-EAGAIN` during
   calibration. The PMU twice read `0x401`. The PHY reported `3`
   before and after opening the input. The driver only assigns
   `selected` once two samples agree, so the logged zero cannot
   identify the failed register. No controller reset was confirmed.

We added a selector readback, a 10 µs delay on the retained RAM path
and failure reports for the two clock samples and cleanup. Two boots
of the same revised image completed all eight associations and
disconnects, seven freezes, eight direct storage reads, 64 UDP echoes
and 163,840 verified local messages each. The task freezes left
devices powered. The AP recorded a single client on each boot.

| Measurement | First revised boot | Repeat |
| --- | ---: | ---: |
| TCP bytes sent by Pixel | 342,196,224 | 330,989,568 |
| TCP bytes received by Pixel | 20,611,072 | 27,492,352 |
| Pixel transmit rate, Mbit/s | 34.5–135.7 | 23.4–129.9 |
| Pixel receive rate, Mbit/s | 3.1–7.5 | 3.1–12.6 |
| Freeze and thaw time, ms | 6,028–6,228 | 6,036–6,212 |
| Spare removals checked | 60,079 | 59,404 |
| Full batches selected for bulk free | 20,053 | 20,166 |
| Pointers in those batches | 178,532 | 180,240 |
| Reported mismatches | 0 | 0 |

The AP and Pixel agreed on all 32 TCP byte counts. The serial
checker rejected 991 damaged versions of each capture.
The allocator counts are differences between the first and last
of ten samples on each boot. They include unrelated allocations.
Neither run reproduced the selection failure or either panic.
The readback and delay remain experimental. The earlier trace cannot
establish a timing fault. The changed radio rates also prevent
attributing the TCP timeout to the host send buffer alone.

### Remaining work

Keep the [active-host suspend guard](wlan-host.md#suspend-guard) in
place. The station test shuts Wi-Fi down before suspend and reconnects
from scratch after wake. A connection cannot survive sleep in this test.

The [live reconnect test](wlan-driver.md#live-reconnect-results)
reproduced a firmware join abort by disconnecting immediately after the
supplicant reported completion. Ordinary reconnects finished cleanly.
The [station shutdown tests](wlan-driver.md#shutdown-timing-on-7311)
also saw two aborts when the normal service stopped during a pending
join. Both recovered locally. In the [isolated AP comparison](wlan-driver.md#ap-departure-results),
the only abort occurred on a reconnect with no observed AP authorization.
All five authorized reconnects left promptly. The
[supplicant completion tests](wlan-driver.md#stops-at-supplicant-completion)
then caught six pending joins. All six finished before the service
reached the driver. Keep the ordinary stop path unchanged.

One separate final stop showed a second disassociation request 36 µs
after the first completed. The second request timed out waiting for
a firmware event. The [caller trace](wlan-driver.md#disconnect-caller-results)
reproduced that sequence during interface shutdown after connection
owner cleanup. The [queued local disconnect test](wlan-driver.md#queued-local-disconnect-test)
checks whether cfg80211 can finish the first notification before
requesting another disconnect.

The [queue drain](wlan-driver.md#queue-drain-results),
[SCSI quiesce](wlan-driver.md#scsi-quiesce-results) and
[powered UFS callbacks](wlan-driver.md#powered-ufs-callback-results)
ran on the mounted encrypted root. These temporary kernels keep the
link and device active with system sleep disabled. The [read-only RAM
test](#read-only-ufs-setup) covers SCSI quiesce and resume during
actual suspend without a mounted root.

The [device WLUN test](wlan-driver.md#device-wlun-results) added SCSI
quiesce and resume around the management device callbacks. It also
takes `outstanding_lock` under the host lock in the callbacks and
checks ordinary and PM request admission. The host model covers failed
transitions. The handset exercised successful callbacks only.

The first rc7 WLUN boot faulted while allocating
a packet buffer for a local socket send. The previous kernel passed a
control cycle. A second boot of the same WLUN image passed the checks
with Wi-Fi held off after thaw and again after reassociation. The next
[comparison of awake and task-freezer restarts](wlan-driver.md#packet-drain-comparison)
found empty receive queues and balanced streaming DMA totals on all
16 radio shutdowns. [Individual packet ID checks](wlan-driver.md#packet-id-results)
then found no ownership errors on 19 more shutdowns. The seven freezes
in that series kept UFS powered and produced no new UFS commands during
the holds. The ID checks end when the driver returns or reclaims a
buffer. Two [local socket tests](wlan-driver.md#local-socket-results)
then verified 163,840 sends across 14 more freezes with UFS powered.

The [ordinary allocator test](wlan-driver.md#ordinary-allocator-results)
hit a second panic during transmit completion after the first thaw.
The allocator read an invalid pointer from a spare batch while making
room for another object. The stack does not identify the writer. Both
failures occurred after reassociation with UFS still powered.

Continue suspend testing on 7.3.11 with the installed root closed.
If an allocator failure recurs there, track the detached batch from
the last locked comparison to the start of the bulk-free scan. End
that comparison before the allocator starts reordering entries.
Keep addresses out of the report.

The test phone's system target is UFS level 5, device power-down and
link off. Changing the target to level zero would still reach the
Exynos suspend callback, which writes zero to `HCI_GPIO_OUT` on this
variant. The RAM test skips that path and checks that the powered
controller stayed idle instead.

The installed kernel still disables suspend. The RAM tests kept shared
HSI2 clocks available. Recovery of a mounted writable root across device
sleep, USB and Wi-Fi resume on that system, physical wake, CPU residency,
battery draw and firmware sleep remain open.
