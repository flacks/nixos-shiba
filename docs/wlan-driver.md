# The BCM4398 driver on Shiba

The Pixel 8 exposes PCI device `14e4:4444`. The [BAR0 identity
read](wlan-pcie.md#pixel-8-chipcommon-result-under-linux-resource-ownership)
confirmed BCM4398 revision 3. The handheld kernel's `brcmfmac` driver
has no entry for this device. Its PCIe transport accepts shared
interface versions 5 through 7. Broadcom's DHD driver for this board
also supports version 9 and the NCI interconnect used by this chip.

## Reproduce the link check

From the root of this repository, with an AArch64 Linux builder, run

```sh
out=$(nix build --no-link --print-out-paths .#packages.aarch64-linux.bcm4398-link-check)
cat "$out/linked"
```

The [package](../pkgs/bcm4398/default.nix) pins the public
[GrapheneOS BCM4398 source](https://gitlab.com/GrapheneOS/kernel_pixel_6.1/-/tree/0f4cb276261d7a272c2e96b5c3b2cd98241ea76d/private/google-modules/wlan/bcm4398)
by revision and content hash. The upstream directory name starts
with `private/`. The build fetches only the published driver subtree.
It uses DHD 103.101.26.48 and the handheld Linux 7.3-rc7 source.
The wrapper verifies the base configuration before enabling PCI,
MSI, cfg80211 and the built-in driver. Signed regulatory database
checks stay enabled. No firmware, calibration or handset input is
required.

The [integration patch](../pkgs/bcm4398/integration.patch) adds a
dedicated Kconfig switch and build target. The [compatibility
patch](../pkgs/bcm4398/compat.patch) selects one PCIe radio and adapts
the cfg80211 callbacks, timer setup, IRQ accounting and string copies.
The build omits the Android platform hooks for reserved memory and
board control. The two missing declaration warning exemptions are
local to the vendor driver.

The check links `vmlinux` and looks up driver initialization, PCI
probe, cfg80211 operations and NCI discovery in `System.map`. The
output contains only `config` and `linked`. The link check does
not activate a radio. The two opt-in USB profiles below build additional board integration on the same source.
The ordinary boot and the earlier PCI tests keep their existing driver
selection.

## Handset requirements

A runtime build needs a persistent channel 1 PCI host, working MSI
delivery and a verified DMA path. Keep the host powered through
driver shutdown. Start the driver only after the encrypted root,
the [five private firmware files](wlan-firmware.md) and a signed
regulatory database are available. Check the regional CLM and TXCAP
downloads before attempting association. Keep early boot and USB
recovery independent of the radio.

Test station association, traffic in both directions routed through
the Wi-Fi interface, reconnects and repeated boots. Keep network
credentials, device identifiers and raw logs outside the repository.

## Attaching without starting the radio

`wlanAttachKernel` and `--wlan-attach` enable a single diagnostic
probe. This build rejects endpoint bus mastering, refuses all DHD
firmware reads and stops after requesting MSI. The upstream PCI
bridge can enable bus mastering during PCI device enablement.

Start the [PCI host](wlan-host.md) on a fresh USB boot. Check that
both PCI command words are 0x0002, the chip ID reads 0x60034398
and the endpoint has no driver or vectors. With the host running,
issue the probe once as root.

```sh
printf 'preflight\n' > /sys/kernel/shiba_wifi_activate
dmesg | grep 'shiba wlan: '
```

A successful probe reaches `preflight MSI armed` and reports
`preflight released`. The driver returns from probe without binding
so the same cleanup path runs as on initialization failure. Check
that both command words returned to 0x0002 and there is no remaining
PCI driver, vector, wireless PHY or station interface. Stop the host
as described in the host guide. A second probe on this handheld
profile requires a new boot. A separate [RAM attachment
test](ram-sleep.md#dhd-attachment) permits a fresh probe after
a verified teardown and a new enumeration.

On the Pixel 8, all six stage messages arrived in order. Both PCI
command words returned to 0x0002, with no residual vector, driver,
PHY or interface. Host stop removed both buses and released IRQ 471.
The 16 MiB storage digest stayed unchanged and a 1 MiB USB transfer
matched. This test exercises IRQ setup and release. It does not
demonstrate interrupt delivery or data transfer from the endpoint.

Run `python3 -IB tests/wlan-client.py /path/to/linux-shiba` for both
client configurations. The test exercises the driver helpers with
simulated PCI and DMA operations, including dropped writes, outstanding
transactions, failed drains and all 65,536 endpoint command words.

## Starting a station

Use the [development root inputs](handheld.md#development-root-unlock)
and the same private layout, workstation public key and factory audit.
Build the client kernel and pack a new USB image in the private directory.

```sh
umask 077
rd=$(nix build --no-link --print-out-paths --impure --expr "$profile.developmentRootRamdisk")
kernel=$(nix build --no-link --print-out-paths --impure --expr "$profile.wlanClientKernel")
python3 -B tests/handheld-image.py --wlan-client "$kernel" "$rd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --wlan-client --kernel "$kernel" --ramdisk "$rd/initrd" \
  --v4-audit "$audit" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/wlan-client.img"
```

Follow the [USB boot guide](wlan-boot.md) to pair the client image
separately and switch kernels on the verified Shiba. Keep the
regular development image and passphrase recovery image available.
After automatic unlock, check the running system and the idle
[host prerequisites](wlan-host.md#one-link-cycle). Leave the
PCI controller unbound for the station helper. Follow the
[station workflow](wlan-profile.md) from the workstation.

The client profile adds the board-specific DHD integration at build
time. It uses one Gen1 lane, disables ASPM and allows a single PCI
power cycle per boot. The firmware, calibration and transmit limits
come from the matching release and SKU. Disk unlock works independently
of Wi-Fi. A [provisioned station](wlan-profile.md#automatic-startup-after-unlock)
activates the PCI host and joins the network in stage 2. Skip manual
activation on these boots. The US station tests do not cover suspend,
roaming between networks or hotspot mode.

On removal the driver blocks new interrupts, stops DMA and checks
outstanding transactions before releasing the endpoint. If DMA drain
cannot be confirmed the driver retains the affected resources until
restart. The endpoint may still report a pending legacy interrupt
after MSI is disabled. On a drained client the host disregards this
read-only bit during decoder and configuration restoration. It checks
all command bits, other status bits and the port as before, and never
writes the PCI status word.

## Linux 7.3.11 on the installed root

Use the `shiba-stable` branch for the next handheld tests. The flake pins
Linux 7.3.11 with the Shiba board changes already applied. The default
BCM4398 client now [handles a queued local disconnect during shutdown](#shutdown-without-the-driver-recorder).
It permits one radio activation per boot and keeps suspend disabled.
Use `stableWlanOriginalKernel` to reproduce the earlier client.
For Power and volume input on Phosh, use `stableWlanKeysKernel`.
Follow the [temporary button test](phosh.md#power-and-volume-buttons-with-wi-fi)
or [pair it with automatic Wi-Fi](phosh.md#pair-the-button-kernel-with-automatic-wi-fi).

Use the same private [development inputs](handheld.md#development-root-unlock)
as above. Keep the earlier recovery image and its pairing. The stage 1
root task, USB helper and kernel must all target the same release.

```sh
umask 077
rd=$(nix build --no-link --print-out-paths --impure --expr "$profile.stableRootRamdisk")
kernel=$(nix build --no-link --print-out-paths --impure --expr "$profile.stableWlanClientKernel")
python3 -B tests/handheld-image.py --wlan-client "$kernel" "$rd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --wlan-client --defer-wifi \
  --kernel "$kernel" --ramdisk "$rd/initrd" --v4-audit "$audit" \
  --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/wlan-7.3.11-usb.img"
```

The installed station service verifies the running kernel against the
one used at provisioning. For this temporary USB boot, `--defer-wifi`
adds `systemd.mask=shiba-wifi-boot.service` to the image command line.
It leaves the saved handset configuration intact. Keep the image for
USB testing only. Flashing it would also defer Wi-Fi on every storage boot.

After booting over USB, run `sh tools/shiba-handheld-check.sh --stable`
on the handset. Check that `systemctl show -p LoadState --value
shiba-wifi-boot.service` prints `masked`. On the workstation use the
[explicit station paths](wlan-profile.md#station-on-a-temporary-usb-boot)
with the new `kernel` output, the matching tools and the existing private
firmware. Use `station online` after activation to request routes and DNS.
Check traffic and `station reconnect`, then use `station stop` and
`station deactivate` before restarting. A normal reboot from confirmed
slot B restores the installed image and its provisioned Wi-Fi startup.

### Pixel 8 results

Three USB boots of the same 7.3.11 image unlocked the installed
LUKS2 root with KeyMint and reached systemd over USB. Each boot activated
the radio once. The station joined, then disconnected and rejoined twice.
All nine sessions passed DHCP, routing, DNS, HTTPS and LAN traffic in both
directions. The Wi-Fi interface reported zero errors and drops before
and after each transfer.

| USB boot | Pixel to LAN peer, Mbit/s | LAN peer to Pixel, Mbit/s |
| --- | --- | --- |
| First | 378.9, 379.3, 406.3 | 400.4, 418.0, 442.9 |
| Second | 411.7, 413.5, 409.4 | 412.0, 430.9, 425.1 |
| Third | 416.2, 410.6, 409.3 | 426.6, 391.8, 427.8 |

Each entry is the receiver rate for one four-second iperf3 run, in
join and reconnect order. The test kept the system awake and used the
same network throughout. It covers station reconnects with the radio
powered. Suspend and repeated PCIe power cycles need separate tests.

Both returns to the provisioned slot B image passed unattended unlock
and automatic Wi-Fi startup. All 36 checked boot ranges and the slot
flags matched before and after the trials. Median throughput was lower
on the new USB boots (409 Mbit/s out and 425 Mbit/s in) than on the
two storage boots (568 out and 870 in across seven samples). Restarting
the station with the workstation profile on B still gave 858 and 886
Mbit/s in. That comparison changed both kernel version and boot method.

The third USB boot and the following storage boot reported the same
receive link rate and similar signal after traffic. All nine CPUs were
online and the interrupt affinities matched. CPU 0 was busy for 71–72%
of each sampled USB interval and 53% of the sampled storage interval.
These intervals include station checks and both traffic directions.

### Reconnecting on one interface

The [RAM station](ram-sleep.md#station-departure-results) can pass data
while the firmware join notification is still pending. To check the
ordering on a live interface, build `$profile.stableWlanRejoinKernel`
in place of `$profile.stableWlanClientKernel` in the
[7.3.11 USB procedure](#linux-7311-on-the-installed-root). Keep
`--wlan-client --defer-wifi` and the same stage 1. The
[driver recorder](../pkgs/bcm4398/shiba-rejoin.patch) is specific to
the temporary build. It records the interface index, boot times in
microseconds and numeric event and return codes. It does no I/O in
the firmware callback.

The USB build also [tags cfg80211 disconnects](../pkgs/bcm4398/shiba-disconnect-source.patch).
Each tag is scoped to one interface while its wiphy lock is held.
The three middle fields on a disassociation request (step 3) contain
the source, a state mask and the original disconnect reason. The
source identifies the kernel path, without identifying a process.

| Source | Path |
| ---: | --- |
| 1 | Explicit nl80211 disconnect |
| 2 | Interface shutdown through NETDEV_GOING_DOWN |
| 3 | Connection owner cleanup work |
| 4 | Other caller |

Bits 0–2 capture DHD's connected, connecting and active profile flags.
Bits 3–4 capture cfg80211's connected flag and whether an SSID is set.
DHD samples these flags before overriding its local profile state.
The observer never copies the SSID or the peer address. The reader
accepts all-zero request fields from older builds and rejects a mix
of tagged and legacy calls on a single boot.

If a second disassociation follows a completed one without another
connect, the reader fails. On a tagged trace the error includes both
calls and the gap from the first completion to the second request.
The error stops at the repeated request. Check the remaining records
and the AP station table separately to establish the outcome.

Verify the temporary kernel and the masked startup unit. Use the
[station helper](wlan-profile.md#station-on-a-temporary-usb-boot)
with explicit paths, `station activate` and `station online`. Keep
USB attached for control. Keep the driver loaded between rounds.
Only the shutdown tests below stop the station service.

* `station reconnect` checks the current association and lease,
  disconnects, waits for the lease to clear and restores connectivity.
* `station rejoin-early` first disconnects from an online session.
  It reconnects, polls the local supplicant at 5 ms intervals and
  requests a second disconnect as soon as it sees `COMPLETED`. It
  then restores the online session. The worker checks that the service,
  interface and control socket stayed the same. Its `issue_us` measures
  the interval from observing completion to calling the control helper.
  Socket setup and firmware processing are outside that interval.
* `station rejoin-wait` uses the same sequence but checks for a fresh
  firmware join before the second disconnect. It saves the trace after
  the first disconnect and requires the next two records to be a new
  connect request and join success for the same interface. It polls for
  up to one second. An ambiguous trace or an expired wait ends the
  trial without issuing the second disconnect. The reported `issue_us`
  includes this check. A `join_checks` count above one means the first
  check found the new connect request still pending.

Read `/sys/kernel/shiba_wifi_rejoin` as root over the verified USB
connection. Check a snapshot after each round. For example, after two
ordinary reconnects and one early round, four disconnects have finished
and the fifth connection should be online.

```sh
python3 -IB tools/shiba-wlan-rejoin-report.py 4 --online < "$private/events"
```

The reader checks ordering within each connection. It accepts the
firmware event on either side of the ioctl return. A positive
`join_to_call_us` puts the successful join before disassociation.
A negative value puts it after, and null means the join callback
was absent. The reader reports missing or late joins, failed joins
and timeouts separately. Check those counts even on a valid trace.
The `handler` field distinguishes `link-down` (step 5) from
`association-failure` (step 8). DHD routes a failed connection through
a different handler while still associating. Both can handle the same
firmware event number. A nonzero `WLC_E_SET_SSID` status counts as a
failed join even if it passed through the link-down handler. A
disconnect with neither an indication nor a timeout fails validation.

The driver has room for 48 records. Stop after at most seven normal
disconnects while online and collect a final snapshot after
`station stop`. Overflow fails the read. Then run `station deactivate`
and restart normally. Local events cannot prove when the AP removed
the station. Exercise the worker, recorder and control path on the host
with the following tests.

```sh
python3 -IB tests/wlan-rejoin.py
python3 -IB tests/wlan-rejoin-report.py
python3 -IB tests/wlan-relay.py
```

#### Station shutdown after reconnect

Run these checks from an online station on the same temporary
kernel. All use the installed station helper's ordinary `stop()` under
its existing locks. This stops the systemd unit, which terminates DHCP
and the supplicant before lowering the interface.

* `station rejoin-stop-ready` calls the normal `reconnect()` and then
  stops the service. The reconnect waits for the new lease and routes.
* `station rejoin-stop` calls the same stop routine on the first
  observation of supplicant completion, without waiting for a lease
  or firmware event. The worker sends no second disconnect command.
* `station rejoin-stop-pending` polls the driver every 5 ms after
  requesting a reconnect. It stops on a fresh connect request for
  the same interface. If the trace already includes join success,
  the worker refuses to stop. Check the timestamps afterward because
  a join can still complete between the sample and the stop call.
* `station rejoin-stop-wait` starts at the same pending request. It
  waits up to 750 ms for the matching firmware join, polling every
  5 ms. It reports `join_checks` and `join_seen` (1 for success, 0 for
  expiry). A clean pending trace at expiry still leads to a stop.
  An unrelated event, a changed trace or a replaced socket fails the
  test. This delay is confined to the temporary observer test.
* `station rejoin-stop-sample` and `station rejoin-stop-sample-wait`
  poll for supplicant completion every 5 ms. Both report the phone's
  boot time in microseconds (`supplicant_us`) immediately after the first
  positive status check. Both require a fresh driver connect request.
  The first proceeds directly to shutdown. The second applies the same
  750 ms join check as `rejoin-stop-wait`, starting at supplicant
  completion. Keep samples where the join callback has already run
  as controls.

The worker checks that the unit is inactive, the same interface is down
and the profile, socket, address, default route and DNS servers are gone.
It also checks that USB still has its management address and verifies the
SSH firewall rules. The station stays stopped. Collect the trace before
running `station online` to restore service. Check traffic in both
directions after each restart.

All six actions return `stop_us` and `stopped_us` on the driver's boot clock.
Pass those values to the reader with the cumulative disconnect count.
The first shutdown round on a fresh boot has two disconnects.

```sh
python3 -IB tools/shiba-wlan-rejoin-report.py 2 --stop "$stop_us" "$stopped_us" < "$private/events"
```

The reader requires the final disassociation and its completion to fall
inside the service stop. A positive `join_to_stop_us` means the firmware
callback came before the stop request. A negative value means it came
later. Compare with `stop_to_call_us`, the time from entering `stop()`
to the driver's disassociation request. This includes checking the unit
state and waiting for service teardown. It does not measure signal
delivery separately. Only the outer disconnect request is timed. The
failure handler can also request disassociation internally.
Allow three rounds per boot, then one final
`station stop` and `station deactivate`.

#### Timing AP departures

Use a dedicated AP with a temporary WPA2 profile, a private DHCP
subnet, a local TCP peer and no uplink or forwarding. Keep USB as the
management connection. Observe line-buffered hostapd events continuously
from before association. Check that all events belong to one station
on the test interface and that the AP stays enabled. Keep the names,
addresses and credentials out of recorded measurements.

Run the [AP report](../tools/shiba-wlan-ap-report.py) once per round.
It reads a JSON object on standard input with the following fields.

* `stop` is the validated driver report for the cumulative trace
  through the latest stop, including `--stop` as above. Add the worker's
  `stop_us` at the top level of that report.
* `events` contains pairs of `"join"` or `"leave"` and the host monotonic
  time in nanoseconds when the corresponding `AP-STA-CONNECTED` or
  `AP-STA-DISCONNECTED` line arrived. Start with the original online
  session and its departure. Include the test reconnect if observed.
* `before` and `after` each contain 12 USB clock exchanges bracketing
  the worker. For each exchange, record the host monotonic time just
  before sending a request, the phone's `CLOCK_BOOTTIME` sample taken
  on receipt, and the host monotonic time just after reading the reply.
  Use nanoseconds throughout. Each batch needs a round trip under 20 ms.
* `cutoff_ns` is a host monotonic timestamp at least ten seconds after
  service stop completion, before another connection or AP teardown.
  Check the AP station table separately before starting another round.
* For a supplicant sample, copy the worker's `supplicant_us` into the
  top level of the input. Omit this field for other triggers.

With a sample, the reader also reports `auth_to_sample_ms` and
`auth_to_stop_ms`. Positive bounds put the AP authorization report
before the corresponding phone timestamp. A range crossing zero
leaves their order unresolved. Both values are null if there was no
second AP authorization. The phone clock alone gives
`join_to_sample_us`. A negative value puts the firmware callback after
the sample. A missing callback gives null.

The reader allows 1 ms of relative drift per second. It bounds event
arrival relative to both the driver request and its return, rejecting
clock uncertainty over 40 ms. Negative values indicate an earlier AP
report. A missing second authorization and an authorization without a
departure have separate results. Neither yields a departure time.
The bounds apply to arrival of the AP log line. Radio transmission
times remain unknown.

#### AP departure results

Two temporary 7.3.11 boots ran three shutdown rounds each on an isolated
WPA2 AP. We used each workstation delay once per mode. The workstation
waited before starting the reconnect worker. On the phone, the worker
sampled a pending join and either stopped immediately or waited for the
matching firmware callback. The installed stop routine was unchanged.

All times below are in milliseconds. The second delay runs from the
pending sample to the worker issuing shutdown. The last column bounds
the AP departure relative to the driver's disassociation request.

| Boot | Host delay | Mode | Sample to shutdown | Stop to disassociation | Request to AP report |
| ---: | ---: | --- | ---: | ---: | ---: |
| 1 | 630 | Immediate | 0.1 | 522.8 | 2.532–4.137 |
| 1 | 960 | Wait | 238.8 | 470.0 | 2.466–4.077 |
| 1 | 1030 | Immediate | 0.2 | 97.7 | No authorization |
| 2 | 630 | Wait | 207.2 | 1739.0 | 2.503–4.031 |
| 2 | 960 | Immediate | 0.2 | 212.6 | 11.113–12.793 |
| 2 | 1030 | Wait | 271.4 | 594.3 | 9.968–11.492 |

The fastest stop reached disassociation before join success. The
association-failure handler received `WLC_E_SET_SSID` status 4, reason 1
10.9 ms later. The AP never reported a second authorization in that
round, so there is no departure time to compare with the
[delayed RAM departure](ram-sleep.md#station-departure-results).

In the other five rounds the join completed before disassociation and
the driver received link-down with reason 2. All five AP reports arrived
at least 45 ms before the disconnect callback returned. Even the
1.739-second delay on boot 2 occurred before the driver requested
disassociation. All six rounds left the AP station table empty after
11 seconds, with no driver timeouts. The same interface rejoined and
passed bidirectional TCP after every stop.

The three waits all saw the callback. The 750 ms fallback remains
covered by host tests only. Keep the wait confined to the test worker.

#### Stops at supplicant completion

Two more 7.3.11 USB boots used the same AP, kernel and host delays as
the [earlier comparison](#ap-departure-results). Both modes now start
at the first observed `COMPLETED` status. All times are milliseconds.
Positive values in the AP column mean the workstation reported
authorization before shutdown began. A positive join-to-stop interval
means the driver had already seen join success when shutdown began.

| Boot | Host delay | Mode | Sample to join | AP report to stop | Join to stop | Stop to disassociation |
| ---: | ---: | --- | ---: | ---: | ---: | ---: |
| 1 | 630 | Immediate | 36.847 | −11.433 to −9.184 | −34.852 | 348.218 |
| 1 | 960 | Wait | 7.342 | 6.415 to 8.548 | 1.420 | 310.126 |
| 1 | 1030 | Immediate | 22.915 | 7.114 to 12.371 | −20.577 | 1772.775 |
| 2 | 630 | Wait | 5.564 | 7.482 to 10.244 | 3.371 | 515.339 |
| 2 | 960 | Immediate | 20.521 | −2.173 to 1.180 | −18.218 | 876.629 |
| 2 | 1030 | Wait | 26.819 | 34.385 to 39.594 | 7.350 | 1719.437 |

The third round of boot 1 caught an AP authorization report before
shutdown while firmware join success was still pending. The join
callback ran 20.577 ms into shutdown. By the time DHD requested
disassociation, the callback had already run in every round.
All six AP departure reports arrived within 4.2 ms of that request.
The AP station table was empty after each stop. All six restarts
passed bidirectional TCP on the original interface. These observations
give no reason to delay normal station shutdown. They leave open the
case where the driver itself starts disassociation before the join
callback.

**The separate final stop on boot 1 failed the trace check.** After
the last successful traffic check, the driver received a normal
link-down event and finished disconnecting. It issued another
`WLC_DISASSOC` on the same interface 36 µs later, with no intervening
connect. The second ioctl returned success in 5.229 ms. The driver
recorded a timeout 1123.975 ms after issuing that request, then
returned success. The AP reported one departure, its station table
was empty and systemd reported a successful stop. The reader rejects
the full trace even when the OS reports success.

On boot 2 the final stop produced one disassociation and no timeout.
The old trace could not identify the second caller on boot 1.

#### Disconnect caller results

We repeated ordinary service stops after traffic on the isolated AP.
The temporary `stableWlanRejoinKernel` labeled every first request as
connection owner cleanup (source 3). DHD reported connected with an
active profile. cfg80211 reported connected with an SSID set. Three
stops produced a second request from `NETDEV_GOING_DOWN` (source 2).
DHD had cleared its connected flag. The profile and both cfg80211
flags were still set. DHD was never connecting at either request.
Both paths used reason 3.

| Stop | State masks | Gap after first return, µs | Second request to timeout, ms | First request to final return, ms |
| ---: | --- | ---: | ---: | ---: |
| 1 | 29 → 28 | 33 | 1139.910 | 1213.735 |
| 2 | 29 → 28 | 65 | 1123.908 | 1197.525 |
| 3 | 29 | — | — | 72.834 |
| 4 | 29 | — | — | 71.496 |
| 5 | 29 → 28 | 71 | 1119.903 | 1193.656 |

Every first request received link-down. Each duplicate returned success
from the ioctl but timed out waiting for a second event. The AP recorded
one departure per stop within 15 ms of the first request. All five
connections passed bidirectional TCP. The run stopped with 42 of 48
rows used because a duplicate can take ten rows per connection.

#### Queued local disconnect test

Build `$profile.stableWlanLeaveKernel` with the same temporary USB
procedure. This adds one [cfg80211 change](../pkgs/bcm4398/shiba-disconnect-complete.patch)
to the caller observer. Both the event worker and interface shutdown
take the wiphy lock. The driver can finish disconnecting while its
notification is waiting for that lock. Before leaving a connected
station on interface shutdown, check the head of its event queue.
If it is a locally generated disconnect, unlink only that event under
the event lock. Release the event lock and deliver the notification
through `__cfg80211_disconnected()` before calling the normal leave
routine. A different event at the head keeps its place. No timer or
extra firmware command is involved. This check covers eligible
stations on the test kernel regardless of driver. A notification that
arrives after the check can still miss it.

On each boot activate once. Repeat `station online`, bidirectional
traffic and `station stop` with an isolated peer. Save the trace
before and after every stop. Check that the previous trace is an
unchanged prefix before decoding the new connection separately. Keep
all rejected traces. Reserve ten rows before starting another round.
Check the AP station table, the unit result and the driver trace
independently. A `shiba-wlan-leave: local disconnect processed` log
line marks a consumed notification. Both flags should read zero.
Without this marker, a clean stop alone cannot verify the change.
Run `python3 -IB tests/wlan-disconnect.py` to check queue handling
on the host.

The comparison boot completed seven associations and seven service
stops with one radio activation. Each connection passed bidirectional
TCP with zero interface errors or drops. The AP recorded one departure
per stop within 19 ms of the driver's first request. Each stop left the
AP station table empty. All seven traces showed one owner cleanup call
with mask 29 and reason 3, one link-down indication and no timeout.
The driver took 67.602–76.606 ms from the first request to final return.

The kernel confirmed that it processed a queued local disconnect on
stops 3 and 6. Both the connected flag and SSID length were zero after
leave. The driver took 73.333 and 69.343 ms respectively. The other
five stops did not exercise the new path. On both logged stops,
interface shutdown processed the pending notification without sending
a second request. The comparison used one boot per variant and extra log
queries around each stop on the second boot. The counts cannot
establish how often the race occurs or rule out later notifications.
The recorder and caller tags remain confined to temporary USB kernels.

#### Shutdown without the driver recorder

The [7.3.11 USB procedure](#linux-7311-on-the-installed-root) uses
`stableWlanClientKernel`, an alias of the tested `stableWlanQueueKernel`.
This builds the original client with the [same queue helper](../pkgs/bcm4398/cfg80211-queued-disconnect.patch)
and a [call from interface shutdown](../pkgs/bcm4398/cfg80211-leave.patch).
It omits the driver recorder, caller tags and completion log. Keep
`--defer-wifi`. Check that the running kernel matches the chosen image,
the startup service is masked and `/sys/kernel/shiba_wifi_rejoin` is absent.
The workstation relay requires explicit kernel and station tool paths.
Use the relay from this checkout and the station tools already on the
handset, as in the [temporary boot workflow](wlan-profile.md#station-on-a-temporary-usb-boot).

```sh
station() {
    python3 -IB tools/shiba-wifi.py run "$@" --tools "$tools" --kernel "$kernel"
}
```

Use the [isolated AP](#timing-ap-departures) and activate the radio once.
For each round run `station online`, verify the authorized peer and pass
TCP traffic both ways. Choose one stop operation per round.

| Operation | When the worker calls the normal station stop routine |
| --- | --- |
| `station stop-timed` | On the existing connection after traffic |
| `station rejoin-stop-associating` | After disconnect and reconnect, at the first observed `ASSOCIATING` state |
| `station rejoin-stop-completed` | After disconnect and reconnect, at the first observed `COMPLETED` state |

The worker checks that the old connection and lease are gone before
requesting a reconnect. A missed association window fails the sample.
Check the station state before retrying. After a successful stop, verify
the same interface is down, the lease, routes and DNS have cleared and
the AP station table is empty. Allow at least ten seconds for a late
departure before starting another round. Deactivate after the last stop.

The phone times the full stop in microseconds on `CLOCK_BOOTTIME`.
The reconnect operations also report when the supplicant state was
observed. The service can spend up to a second in its polling loop
before starting cleanup. A short interval from AP departure to stop
completion helps distinguish a late service response from the earlier
stall after departure. These timings cannot count driver requests or
establish the exact firmware state when the service acts.

Use `python3 -IB tools/shiba-wlan-ap-report.py --untraced` with the same
AP events, clock exchanges and cutoff as the [timing procedure](#timing-ap-departures).
Replace the driver report with `action` (the operation name without
`station`) and `timing` (the worker's JSON result including any
supplicant timestamp). Positive `leave_to_stopped_ms` bounds put the
AP departure before stop completion. If the AP never authorized the
pending reconnect, the report leaves this field null.

#### Untraced queue results

One 7.3.11 USB boot ran all nine rounds on the same interface with
one radio activation. Each started with a fresh connection, DHCP and
bidirectional TCP. Interface error and drop counters stayed zero. Every
stop cleared the local station state and left the AP station table
empty, both on the initial check and at least ten seconds later.

The last column bounds the time from receipt of the final departure
report to the worker finishing its stop. For a reconnect, only the
second departure counts.

| Round | Trigger | Sample to stop, µs | Full service stop, ms | After AP departure, ms |
| ---: | --- | ---: | ---: | ---: |
| 1 | After traffic | — | 1352.377 | 277.802–278.839 |
| 2 | Associating | 93 | 326.311 | No second authorization |
| 3 | Completed | 409 | 922.977 | 285.568–286.629 |
| 4 | After traffic | — | 986.514 | 281.875–282.922 |
| 5 | Completed | 386 | 1159.771 | 256.588–257.587 |
| 6 | Associating | 172 | 967.278 | 298.330–299.335 |
| 7 | Completed | 471 | 574.225 | 286.330–287.279 |
| 8 | Associating | 396 | 528.893 | 291.085–292.248 |
| 9 | After traffic | — | 1325.308 | 340.615–341.568 |

In rounds 6 and 8 the AP reported authorization 121.595–124.535 ms
and 133.867–136.088 ms after the stop request respectively. Both
connections then left. Three full stops exceeded one second. In all
three the worker finished within 342 ms of the final AP departure
report. This run did not reproduce the earlier long delay after
departure. It covers one handset and one isolated AP with suspend
disabled. The installed client still uses its original shutdown path.

#### Unmodified client control

To repeat the comparison, build `$profile.stableWlanOriginalKernel` and
use the [same USB procedure](#shutdown-without-the-driver-recorder).
Keep the deferred Wi-Fi startup, handset software, AP configuration,
traffic check and clock exchanges the same. Use a fresh temporary
credential. On each boot follow the order in the [queue results](#untraced-queue-results).
Our workstation waited 0, 120, 280, 470, 840, 90, 670, 330 and 590 ms
respectively between the first batch of clock exchanges and launching
the worker. These delays only vary when the worker starts relative to
the service polling loop.

Pair by round and trigger. The six after-traffic and completed rounds
require a final departure on both boots. Compare associating rounds
separately, and only when the AP reports a second authorization and
departure on both boots. For each pair subtract the queue build's
upper timing bound from the original client's lower bound, then its
lower bound from the client's upper bound. Positive differences mean
the original client took longer after the final AP report.

Run `python3 -IB tools/shiba-wlan-ap-report.py --pair` on one pair at a
time. Send a JSON object with `original` and `queue` on standard input.
Each value is a complete [untraced observation](#shutdown-without-the-driver-recorder)
with two extra fields. Use the same positive integer `round`, nonnegative
integer `delay_ms` and stop operation on both sides. The delay is the
scheduled workstation wait. The reader checks both observations, then
subtracts the bounds in integer microseconds and reports `difference_ms`.
It returns null for that difference if either side lacks a comparable
departure. Use the same labels regardless of boot order.

The control USB image matched the confirmed slot B image byte for byte
outside the command line. The only extra argument masked Wi-Fi startup.
The unmodified client passed DHCP and bidirectional TCP in all nine
rounds, with no interface errors or drops. Each stop cleared the local
network state and left the AP station table empty on both checks.

| Round | Trigger | Sample to stop, µs | Full stop, ms | After final AP report, ms | Original minus queue after report, ms |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | After traffic | — | 1312.692 | 309.757 to 310.736 | 30.918 to 32.934 |
| 2 | Associating | 160 | 1178.894 | 299.331 to 300.378 | — |
| 3 | Completed | 247 | 1968.149 | 1318.349 to 1319.392 | 1031.720 to 1033.824 |
| 4 | After traffic | — | 1752.176 | 267.784 to 268.706 | −15.138 to −13.169 |
| 5 | Completed | 708 | 1259.491 | 288.889 to 289.956 | 31.302 to 33.368 |
| 6 | Associating | 542 | 467.158 | 252.670 to 253.623 | −46.665 to −44.707 |
| 7 | Completed | 241 | 1238.698 | 254.969 to 255.943 | −32.310 to −30.387 |
| 8 | Associating | 165 | 869.444 | 269.468 to 270.547 | −22.780 to −20.538 |
| 9 | After traffic | — | 1505.548 | 285.313 to 286.352 | −56.255 to −54.263 |

Round 3 reproduced a long delay after departure. The original client
took about 1.03 seconds longer than the queue build. The other seven
paired differences were within 57 ms in either direction. Round 2
had a second authorization only on the original client. All three
associating stops on that client saw the second authorization report
after the stop request.

Seven original stops exceeded a second overall, but only round 3
exceeded a second after the final AP report. That delay is consistent
with the [traced duplicate request](#disconnect-caller-results).
The untraced runs cannot establish its cause. The bounds cover the
clock measurements and exclude any delay before hostapd delivered
the log line.

#### Reversing the boot order

We ran the original client first and the queue build second, using the
same two USB images and round schedule. All 18 rounds passed DHCP and
bidirectional TCP with zero interface errors or drops. Every stop
cleared local network state and both AP station checks were empty.
All reconnects reached authorization, so all nine pairs had a final
departure on both boots.

Each interval below starts when the workstation received the final
departure line and ends when the Pixel finished the service stop.

| Round | Trigger | Original, ms | Queue, ms | Original minus queue, ms |
| ---: | --- | ---: | ---: | ---: |
| 1 | After traffic | 277.452 to 278.449 | 302.882 to 303.865 | −26.413 to −24.433 |
| 2 | Associating | 272.438 to 273.561 | 287.992 to 289.145 | −16.707 to −14.431 |
| 3 | Completed | 300.256 to 301.264 | 292.782 to 293.790 | 6.466 to 8.482 |
| 4 | After traffic | 282.347 to 283.392 | 271.862 to 272.790 | 9.557 to 11.530 |
| 5 | Completed | 255.634 to 256.673 | 290.569 to 291.731 | −36.097 to −33.896 |
| 6 | Associating | 265.303 to 266.339 | 271.946 to 272.935 | −7.632 to −5.607 |
| 7 | Completed | 252.706 to 253.720 | 267.373 to 268.377 | −15.671 to −13.653 |
| 8 | Associating | 311.333 to 312.325 | 255.909 to 256.874 | 54.459 to 56.416 |
| 9 | After traffic | 258.065 to 259.069 | 302.168 to 303.194 | −45.129 to −43.099 |

The longest full stop took 2037.561 ms on the queue build in round 7.
Projecting the phone's stop request onto the workstation clock placed
the final departure report 1767.147–1772.225 ms after the request.
Only 267.373–268.377 ms elapsed afterward. To locate the earlier delay,
time service wakeup, supplicant exit and interface shutdown separately.

Across both boot orders the original client had one interval over a
second after the final report in 18 observations. The queue build had
none in 17 observations. One reconnect never reached authorization.
Of 17 comparable pairs, 16 differed by less than 57 ms in either
direction. The earlier long delay did not recur. Two boots per build
on one phone cannot establish that the queue helper prevents the
intermittent stall.

We selected the queue build for new 7.3.11 clients because the recorder
showed it correctly completing an already queued local disconnect.
The occasional wait before AP departure is a separate observation.
Revisit it if it affects ordinary reconnects or delays suspend. This
source change leaves the installed image and its station pairing intact.

#### Shutdown timing on 7.3.11

On the first USB boot all three station stops completed after firmware
join success. The table uses the driver's boot clock. Positive values
in the middle column mean the join had already completed.

| Trigger | Join to stop, ms | Stop to disassociation, ms |
| --- | ---: | ---: |
| Normal reconnect with lease | 2,183.8 | 1,097.9 |
| Supplicant completion, first | 12.8 | 782.7 |
| Supplicant completion, second | 15.5 | 610.9 |

The second boot requested shutdown while the join was pending. Twice
the join finished during shutdown, 56.6 and 187.1 ms before the driver
requested disassociation. The third stop began 5.3 ms after the connect
request. The driver requested disassociation 183.9 ms later and returned
success without recording a join, a link-down event or a timeout. The
reader rejected this trace. This build had no association-failure probe.
Keep the missing indication unresolved. The same interface rejoined and
passed TCP at 418 Mbit/s out and 419 Mbit/s in.

With the added association-failure probe, the next three stops began
246.5–334.4 ms before the join callback. Each connection completed
during shutdown. DHD entered its link-down handler on all three.

On a fourth USB boot the workstation varied the start of each pending
round after checking traffic. These waits occurred on the workstation
before launching the worker. The service and firmware were unchanged.

| Host wait, ms | Stop to disassociation, ms | Handler | Event, status, reason | Next TCP out/in, Mbit/s |
| ---: | ---: | --- | --- | ---: |
| 550 | 276.8 | Link down | 16, 0, 2 | 419 / 413 |
| 660 | 218.4 | Link down | 0, 4, 0 | 424 / 427 |
| 470 | 171.7 | Association failure | 0, 4, 1 | 419 / 412 |

In the first round the join completed 45.8 ms before disassociation.
In the other two rounds the driver received a `WLC_E_SET_SSID` abort
without seeing join success. The link-down handler recorded the abort
27.0 ms after the outer disassociation request. The association-failure
handler recorded it after 6.6 ms in the last round. The disconnect
callbacks returned in 60.6 and 65.5 ms respectively. Neither timed out.

All twelve shutdown rounds across four boots left the station inactive
with its routes and DNS cleared. After each restart the same interface
rejoined and passed DNS, HTTPS and bidirectional TCP. These checks cover
local recovery. They cannot establish when the access point removed
the station or whether a delay is needed before powering off the radio.

#### Live reconnect results

Two temporary 7.3.11 boots on the encrypted root recorded 14 disconnects,
including the final stop on each boot. The driver stayed loaded between
rounds. Both ordinary reconnects saw join success before disconnect.

In the deliberately early round the worker called the disconnect helper
459 µs after observing `COMPLETED`. The driver started disassociation
without a successful join callback. Firmware reported `WLC_E_SET_SSID`
with status 4 (abort) 11.7 ms later. The disconnect finished in 67.9 ms.
The next association restored the lease and passed DNS, HTTPS and TCP
in both directions (422 Mbit/s out and 416 Mbit/s in).

The other 13 disconnects all followed join success and received
`WLC_E_LINK` with status 0 and reason 2. None of the 14 timed out.
In the four guarded rounds the fresh join was already visible on the
first check. The driver started disassociation 14.7–19.3 ms after
the join callback.
These runs validate matching successive joins on one interface.
They do not show that waiting prevented an abort on the handset.
The normal station service and its timing are unchanged.

### Matched USB boots on rc7 and 7.3.11

The large receive gap followed the boot method. With both kernels
booted over USB, the Pixel received 425 Mbit/s on 7.3-rc7 and 421 Mbit/s
on 7.3.11. This comparison cannot predict 7.3.11 performance from storage.

We booted the two kernels in succession between normal boots of the
confirmed rc7 slot B image. USB-Cereal stayed attached throughout.
For the rc7 USB control we added only the Wi-Fi startup mask to the
installed image. Both USB boots used that mask, the installed encrypted
root, the same station tools, firmware and workstation profile, and the
default interrupt placement. Each joined the same 5 GHz network and
reconnected twice. The storage boots started Wi-Fi automatically.

The table gives receiver rates for four-second TCP transfers to the
same LAN peer, in Mbit/s from the Pixel's perspective. Each USB row
shows the median of the join and two reconnects. Each storage row is
one pair. The last column gives [16 MiB copy rates](wlan-profile.md#compare-local-performance-across-boots)
in GB/s on CPUs 0, 4 and 8 with Wi-Fi up and the traffic test idle.

| Boot order | Sent | Received | 16 MiB copies on CPUs 0 / 4 / 8 |
| --- | ---: | ---: | ---: |
| Storage, rc7 | 521 | 901 | 8.11 / 11.71 / 12.04 |
| USB, rc7 | 412 | 425 | 1.98 / 2.05 / 1.98 |
| USB, 7.3.11 | 403 | 421 | 1.96 / 2.07 / 1.96 |
| Storage again, rc7 | 614 | 909 | 7.79 / 11.20 / 12.12 |

Even before radio activation, large copies measured 1.99–2.07 GB/s
across all three cores on both USB boots. The 16 KiB copies on CPU 8
exceeded 31 GB/s on every boot. The [earlier same-image test](#boot-path-and-local-performance)
also reproduced the gap without the startup mask. The measurements
leave the memory and interconnect clock settings unknown.

For both storage pairs and the first and last pairs of each USB boot,
a sampler on CPU 6 read interface counters and `/proc/stat` roughly
every 400 ms. We kept intervals above 100 Mbit/s in the dominant
direction. Dividing CPU 0 busy time by the corresponding `wlan0`
packet count gave 25.8–27.1 µs per packet sent and 26.6–27.5 µs per
packet received on USB, versus 13.3–14.9 and 10.2–10.7 µs from storage.
This includes all work on CPU 0. PCIe reported 2.5 GT/s ×1 at both
ends at the start of each capture.

All eight sessions passed DHCP, routing, DNS, HTTPS and both TCP
directions. No transfer added an interface error or drop. The opening
storage session already had one receive drop. The final boot restored
automatic unlock and Wi-Fi. All 36 boot ranges, slot flags and saved
station files matched.

### Linux 7.3.11 storage performance

The [storage upgrade](handheld.md#updating-the-installed-wi-fi-kernel-to-7311)
used the same unmasked client image for two USB boots and the subsequent
boots from B. The first USB boot used a workstation profile. The second
started Wi-Fi automatically from the encrypted root, as did the first
storage boot. We kept USB-Cereal connected and used the same peer
and four-second TCP transfers as above. Values are receiver rates in
Mbit/s, in test order.

| Boot | Pixel to peer | Peer to Pixel |
| --- | --- | --- |
| USB, manual start | 432, 411 | 415, 420 |
| USB, automatic start | 445, 392 | 411, 431 |
| Storage, first start | 635, 640, 657 | 921, 904, 923 |
| Storage, after confirmation | 622, 625, 599 | 869, 909, 886 |
| Storage, restarted while connected | 632 | 905 |

Median send and receive rates were **632 and 905 Mbit/s** over the
seven storage pairs and **421 and 417 Mbit/s** over the four USB pairs.
On the first two storage boots the second pair followed a station
restart with the handset profile. The third followed a disconnect
and reconnect. No pair added an interface error or drop. Large copies
on CPUs 0, 4 and 8 reached 7.61 / 11.43 / 11.77 GB/s on the first
storage boot and 8.07 / 11.88 / 12.10 GB/s after confirmation.

The higher receive rates returned with the storage boot on 7.3.11.
These short LAN tests establish a baseline for this handset and peer.
The reason for the performance difference between boot methods remains open.

## Station results on the Pixel 8

The initial client reported a handful of transmit drops under sustained
traffic. Instrumentation matched all five reports in a three-run control
to a completion worker draining the same flow after enqueue. The caller
then saw an empty queue and returned an error. The [DHD change](../pkgs/bcm4398/dhd-tx.patch)
keeps the flow locked across enqueue and drain. It leaves drop accounting
in place. Exercise the original race and the corrected path with

```sh
python3 -IB tests/wlan-tx.py /path/to/unpatched/bcm4398
```

Three boots of the same corrected client image passed the following
checks on one Pixel 8 and one US network. These are short local tests.
The station acquired an IPv4 address on each join. Each reconnect
required both disassociation and lease removal before another join.

| Check | First boot | Second boot | Third boot |
| --- | ---: | ---: | ---: |
| Station launches with the same saved profile | 2 | 1 | 1 |
| Disconnect and reconnect cycles | 4 | 4 | 2 |
| Paired iperf3 runs | 6 | 5 | 3 |
| RX and TX errors or drops reported by wlan0 | 0 | 0 | 0 |

The first boot included a complete service stop and relaunch without
cycling the radio. Across all fourteen runs, median TCP throughput was
420 Mbit/s from the Pixel and 419 Mbit/s to it. The IPv4 and IPv6
firewall rules each blocked TCP port 22 on wlan0 while USB SSH stayed
available. The NixOS profile now opens SSH only on usb0. The station
also installs a guard for older installations.

The first two boots ended with radio shutdown. Both released the MSI
vector, PCI buses and memory aperture and restored the original pin
state. The [paired loader](wlan-boot.md) restarted directly into the
client kernel, returned to the ordinary kernel, then loaded the client
again. The third boot stayed connected for the final storage and USB
checks.

On all three boots the 36 boot ranges were unchanged, a 16 MiB storage
read matched its original digest and a 1 MiB USB echo passed. There
were no new kernel faults.
Further qualification is needed for long idle periods, loss of AP
coverage, system suspend and other networks.

## Station information queries

On the first automatic startup trial, `networkctl` triggered an Oops
in `dhd_ioctl_entry_local` while dumping station information. USB still
responded to pings, but new SSH sessions stopped receiving greetings.
The kernel journal from that boot identified the DHD interface lookup.

Wi-Fi Aware registers a management interface on the same wiphy as
`wlan0` and advertises the same station type. Its private data points
to the cfg80211 configuration. It has no entry in the DHD interface
table. The [station adapter](../pkgs/bcm4398/dhd-station.patch)
checks membership via the wiphy before a get or dump request can
reach the firmware. An unregistered interface returns `-ENOENT`,
which also ends a station dump.

Run the host check on the pinned DHD source. It exercises both
callbacks on the primary and secondary data interfaces and on an
auxiliary interface before and after applying the fix.

```sh
python3 -IB tests/wlan-station-queries.py /path/to/unpatched/bcm4398
```

On a provisioned client, use the following on the Pixel to query every
interface and then the connected station. Keep the output private.
Check that the kernel taint stays unchanged and that a fresh USB SSH
connection works after the queries.

```sh
networkctl --no-pager --no-legend status --all >/dev/null 2>&1
/nix/var/nix/gcroots/shiba-wifi-boot/bin/iw dev wlan0 station dump >/dev/null
```

### Handset verification with the interface check

Three USB boots of the same patched kernel passed on one US network.
The first joined on request and provisioned the handset. The next two
started the station from the encrypted root. Both
`shiba-boot --from-wlan --wlan-client --restart --wait-wifi` runs
confirmed a new boot ID, IPv4 routing and link DNS without relaying
credentials. Two ARM64 builders produced identical kernel images and
the packed USB image matched the one tested on the phone.

Each boot passed 25 rounds of `networkctl` plus station dumps for both
interfaces, a forced reconnect and three paired TCP transfers. The
connected interface returned one station and the Aware interface
returned none. USB SSH remained responsive past the point of the
original fault. All 36 boot ranges matched their pre-test readings.

Across the nine paired runs, median throughput was 416 Mbit/s from the
Pixel and 408 Mbit/s to it. The Wi-Fi counters showed zero RX or TX
errors or drops on all three boots. DNS lookup, time synchronization
and an HTTPS request bound to `wlan0` also passed on each boot. These
measurements cover short sessions on one network.

### Station on the storage boot

On [normal B boots](handheld.md#wi-fi-storage-trial), the
provisioned station started after automatic disk unlock. The workstation
sent no network profile. The same local peer measured four seconds per
direction, with each receiver reporting the delivered TCP rate.

| Boot | Sample | From Pixel | To Pixel |
| --- | --- | ---: | ---: |
| First trial | Automatic join | 780 Mbit/s | 884 Mbit/s |
| First trial | Forced reconnect | 665 Mbit/s | 926 Mbit/s |
| Confirmed B | Automatic join | 540 Mbit/s | 881 Mbit/s |
| Confirmed B | Forced reconnect | 503 Mbit/s | 873 Mbit/s |
| Restart while connected | Automatic join | 577 Mbit/s | 872 Mbit/s |
| Cold start on battery | After first USB attachment | 642 Mbit/s | 770 Mbit/s |
| Same cold boot | After station pause and forced reconnect | 492 Mbit/s | 805 Mbit/s |

Wi-Fi reported zero RX and TX errors and drops at the end of each
session. DNS, time synchronization and HTTPS on `wlan0` passed. The management
route stayed on USB. On each of the first two boots, 25 rounds of
`networkctl` and station dumps returned one connected station on `wlan0` and none on
`aware_nmi0`. Kernel taint stayed unchanged. Long idle and suspend
behavior remain untested with this setup.

### Cold start and station pause

The Pixel was powered off in fastboot and started with Power alone,
off charger and without USB-Cereal. A temporary local service recorded
the following observations in seconds since kernel start. These are
sample times. The workstation collected them after USB came up.

| Uptime | Observation |
| ---: | --- |
| 29 s | The encrypted ext4 root was mounted and KeyMint reported success. |
| 30 s | The USB gadget was detached and the Type-C controller reported no cable power. |
| 44 s | One station, IPv4, the default route and DNS were ready. A lookup passed and HTTPS bound to `wlan0` returned 200. Cable power and USB carrier stayed absent across the request. |
| 65 s | USB-Cereal appeared at high speed. SSH confirmed the same boot ID. |

The observer registered the Type-C driver for status reads during
startup. The first attachment brought up USB data, but the driver
remained in `new`. The guarded arm request returned `EBUSY`. We left
the alerts untouched and did not try a second detach. After removing
the observer, a normal restart with the cable connected restored the
`armed` state and automatic Wi-Fi. Two readbacks on each boot matched
all 36 expected ranges. Both slots retained their success and retry
flags.

Before that restart we froze just the `shiba-station.service` cgroup
three times. On each pass we checked the frozen state, waited five
seconds, fetched HTTPS headers over `wlan0` and checked that the group
was still frozen. All three requests returned 200. The group thawed
each time and the carrier change count stayed constant. A subsequent
forced reconnect and both traffic directions passed.

### Station service restart on B

On the installed system, three consecutive [station
restarts](wlan-profile.md#restart-the-station-on-the-installed-system)
each produced nine independent observations over USB of a down
interface with no IPv4 address, default route, link DNS or supplicant
socket. Each restart produced a different systemd invocation on the
same interface. The boot ID stayed fixed and firmware activation ran
only once. In the second test we terminated the workstation command
and its SSH client during the five-second pause. The Pixel completed
the restart independently and the temporary worker was removed.

| Test | Sent from Pixel (Mbit/s) | Received by Pixel (Mbit/s) |
| --- | ---: | ---: |
| Normal | 645 | 894 |
| SSH client stopped | 687 | 920 |
| Normal repeat | 765 | 878 |

DNS and HTTPS bound to Wi-Fi passed after each cycle. RX and TX error
counts and TX drops stayed at zero. The cumulative RX drop count held
steady during all three station restarts and rose from two to three
between the second restart and its post-traffic check. The cause of
that drop is unknown. All 36 boot ranges and both slot records matched.

### Restart the radio and PCIe host on the installed root

This opt-in USB trial exercises the BCM4398 while Mobile NixOS runs
from the encrypted disk. Keep USB management connected. Use the US
development handset and the [private development root
inputs](handheld.md#development-root-unlock). Start with a healthy
system and verified recovery image. The ordinary client still allows a
single hardware activation per boot.

Build the awake kernel on an AArch64 builder and pack it privately.

```sh
umask 077
rd=$(nix build --no-link --print-out-paths --impure --expr "$profile.developmentRootRamdisk")
kernel=$(nix build --no-link --print-out-paths --impure --expr "$profile.wlanAwakeKernel")
python3 -B tests/handheld-image.py --wlan-awake "$kernel" "$rd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --wlan-awake --kernel "$kernel" --ramdisk "$rd/initrd" \
  --v4-audit "$audit" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/wlan-awake.img"
```

Use a one-time USB boot on the verified Pixel. Keep the normal image,
kernel pin and station pairing intact. The [ordinary loader](wlan-boot.md)
checks for slot A and its paired image. Do not repoint it at this
trial or select another slot to pass those checks. The awake kernel
presents `/sys/kernel/shiba_wifi_awake` and omits
`/sys/kernel/shiba_wifi_activate`, so the provisioned boot service
stays inactive. Verify the new boot over pinned USB SSH, including the
running kernel configuration, installed generation and idle PCI host.

On the workstation use the [station tools, firmware and regulatory
database](wlan-profile.md#reuse-the-private-boot-pairing) already paired
with this phone. The workstation must have its own saved development
network. These Bash commands interrupt Wi-Fi. Stop at the first error.

```bash
set -eu
pair=$HOME/.local/share/pixel8-shiba-usb/wlan-client-1
client=(--kernel "$kernel" --tools "$(readlink -f "$pair/tools")")
assets=(--country US --firmware "$pair/firmware" --regdb "$(readlink -f "$pair/regdb")")
n=1
shiba-wifi run awake-start --round "$n" "${client[@]}" "${assets[@]}"
shiba-wifi run online "${client[@]}"
shiba-wifi run status "${client[@]}"
# Run the traffic check with a trusted LAN peer here.
shiba-wifi run stop "${client[@]}"
shiba-wifi run awake-stop --round "$n" "${client[@]}"
```

Increment `n` after each verified stop. The kernel accepts at most
eight rounds per boot. Only the first round binds the platform
driver. Subsequent rounds use the retained PHY calibration and train a
fresh link. Each start stages the five private firmware files in RAM,
verifies the public regulatory database and restores the firmware
search path. Each stop releases DHD before removing PCI devices. The
kernel requires interrupt delivery, a completed DMA drain, restored
PCI configuration and PHY isolation before accepting another start.

The awake and task-freezer builds add a per-attachment diagnostic to
the Broadcom driver. Use matching versions of the USB image and
workstation tools. Before each restart the tools check the kernel log
for one `shiba wlan: packet drain` line between activation and radio
release. They also check the order of MSI shutdown and the numbered
PCIe stop. The packer and relay reject older trial kernels that lack
the diagnostic.

At detach the report requires one reference to the shared OS layer,
empty NAPI and processing queues, equal nonzero counts of successful
streaming DMA maps and unmaps, zero outstanding bytes in each effective
DMA direction and no mapping errors. The driver maps RX buffers
bidirectionally. The counters cover the OS layer’s streaming calls.
Equal totals cannot prove individual buffer lifetimes or detect a
device writing after unmap.

The signed `packets` sample is informational. The RX pool worker
allocates through `PKTGET` but shutdown purges the pool directly.
The pool depth is sampled after the worker stops and before that purge.
Some paths also use `PKTTONATIVE` for access to the socket buffer,
which decrements the count. Keep both values when comparing boots.
No packet contents, addresses or identifiers enter the report.

The same test builds also track each packet ID inside its own control,
RX or TX table. While the driver holds the table lock, a second record
follows each ID from reservation through save, return or cleanup.
At return and reset, the checks compare the packet pointer, DMA
address, length, direction and type. Reset also checks that every
free ID occurs exactly once on the free stack. ID zero is a sentinel.

Each table reports an error count and three ownership counts at shutdown.

- `posted` counts saved mappings. Cancelling a transmit reservation
  before save contributes nothing.
- `returned` counts saved mappings taken back through the lookup
  function, including rollbacks after save.
- `reclaimed` counts saved mappings released during a protocol reset
  or final teardown.

The relay requires `posted = returned + reclaimed` with zero errors for
each table. A station stopped before joining can have an empty TX table.
The checks log totals only. They cannot detect a stale completion
that looks valid for a new packet using the same ID.

The RX path maps a batch before it knows how many packets the ring can
accept. The `rx batch` report counts buffers. `empty` counts those freed
when none of the batch was posted. `tail` counts unused buffers freed
after a partial post. The relay subtracts both groups from `mapped` to
count the buffers accepted by the ring.

If a two-buffer aggregate fails on its second ID, the driver returns
the first ID and frees both buffers in the same cleanup group. This
can make `posted` exceed the number accepted by the ring. The relay
requires a returned ID and a pair of discarded buffers for each such
rollback. A nonzero tail also requires at least one accepted buffer.

To check the DMA wrappers, packet ID tables and relay without a handset,
use the unpatched BCM4398 source pinned in `pkgs/bcm4398/source.nix`.

```sh
python3 -IB tests/wlan-packet-drain.py /path/to/unpatched/bcm4398
python3 -IB tests/wlan-pktid.py /path/to/unpatched/bcm4398
python3 -IB tests/wlan-awake.py
python3 -IB tests/wlan-freezer-relay.py
```

If a transition fails, save the diagnostic output privately and
restart normally from the confirmed storage image. Avoid retrying
a partial shutdown or manually clearing the attempt marker. The
handset credential stays in place. System suspend remains disabled.

#### Installed-root radio results

Two temporary USB boots used the same awake image. On the first, eight
activations produced eight distinct interfaces. Each joined the US
network, obtained an IPv4 route and link DNS, resolved a name, fetched
HTTPS headers over Wi-Fi and transferred TCP data in both directions.
Rounds 2 and 8 also completed a forced disconnect and reassociation.
All eight shutdowns reported interrupt delivery, DMA drain, radio
release, PCI removal and restored configuration. UART and the idle
counter agreed. The PMU request stayed set as expected. No endpoint
PME needed acknowledgement on these boots.

The first run transferred 1.70 GB from the handset and 1.69 GB to it.
All 181 independent USB checks completed direct UFS reads of a known
boot block while the encrypted root remained mounted. The interface
reported zero RX and TX errors and no RX drops. Its TX drop counter
reached two on round 2 and one on round 8. All other rounds recorded
zero TX drops. The counts cover the entire interface lifetime up to
the end of the traffic test, including the reconnect.

The second boot completed two more activations and clean shutdowns.
We ran two transfers per activation with no concurrent storage reads.
Both interfaces reported zero errors and drops. For comparison we
loaded the unchanged, normally installed B image once through fastboot
and also started it from storage. Both USB and storage boots kept
USB-Cereal connected. The numbers below are ranges in Mbit/s from
the Pixel's perspective.

| Kernel and boot path | Transfer pairs | Sent | Received |
| --- | ---: | ---: | ---: |
| Awake USB, repeated storage reads | 8 | 385–440 | 403–436 |
| Awake USB, no concurrent reads | 4 | 372–412 | 408–421 |
| Ordinary B image via USB | 2 | 374–421 | 411–448 |
| Ordinary B image from storage | 4 | 357–726 | 874–920 |

Receive rates were lower on every USB boot, including the ordinary
image without retraining. Send rates overlapped. One storage test
sent at 357 Mbit/s with concurrent reads and the other three reached
607–726 Mbit/s. The [follow-up](#boot-path-and-local-performance) compared both boot paths.

Both returns to storage restored automatic unlock and Wi-Fi startup.
The provisioned files, slot records, misc state and 36 measured boot
ranges were unchanged.

### Task freezer with the encrypted root mounted

**Two unresolved kernel panics.** The first
[management queue test](#device-wlun-results) and the later
[allocation path test](#ordinary-allocator-results) both crashed after
Wi-Fi came back. This workflow can interrupt a mounted filesystem.
The instructions below document the experiments. Use a [RAM
root](ram-sleep.md) for further investigation. The installed Wi-Fi
kernel has no freezer control.

This temporary kernel tests one part of the suspend sequence on the
installed system. It stops Wi-Fi, removes the PCIe devices, freezes
userspace and freezable kernel work, then drains all four UFS disk
queues. While the four disks and the device management queue are
quiesced, it calls the UFS device and host suspend and resume
callbacks with the link active.
It waits six seconds with normal I/O enabled before thawing.
The phone retrains PCIe and starts a fresh station. The CPUs, USB link
and storage controller stay powered. The kernel exposes no system
sleep state. Use the [RAM
tests](ram-sleep.md) to exercise actual suspend-to-idle.

Use the prerequisites and one-time USB boot procedure from the
[awake radio test](#restart-the-radio-and-pcie-host-on-the-installed-root).
Build `$profile.wlanFreezerKernel` instead of `$profile.wlanAwakeKernel`.
Pass `--wlan-freezer` to both the image test and packer, and choose a
new private output file. Keep the normal boot pairing and both slots
unchanged. Use a quiet test system with no pending updates or shutdown.

After verifying the USB boot, set `kernel` to the new build output.
Use the workstation scripts from this checkout with the paired station
tools on the phone. These commands assume the US test network, the
saved workstation profile and USB management throughout.

```bash
set -eu
pair=$HOME/.local/share/pixel8-shiba-usb/wlan-client-1
client=(--kernel "$kernel" --tools "$(readlink -f "$pair/tools")")
assets=(--country US --firmware "$pair/firmware" --regdb "$(readlink -f "$pair/regdb")")
wifi=(python3 -IB tools/shiba-wifi.py run)
"${wifi[@]}" awake-start --round 1 "${client[@]}" "${assets[@]}"
"${wifi[@]}" online "${client[@]}"
"${wifi[@]}" freezer-cycle --round 1 "${client[@]}" "${assets[@]}"
"${wifi[@]}" status "${client[@]}"
# Check Wi-Fi traffic and storage before stopping round 2.
"${wifi[@]}" stop "${client[@]}"
"${wifi[@]}" awake-stop --round 2 "${client[@]}"
```

Each successful `freezer-cycle` advances the radio round by one. To
repeat, run it again with the new round before the final stop. Round 7
is the last one that can restart. End round 8 with an ordinary stop and
`awake-stop`. If a transition fails, collect diagnostics privately and
reboot normally. Do not force a retrain or clear the attempt marker.

The workstation checks the running image, station tools and active
round before sending the private inputs over pinned USB SSH. A transient
systemd service validates the firmware frames and station profile before
stopping Wi-Fi. It holds both station locks across the transition. B's
stored credential stays bound to the ordinary kernel.

Before freezing, the service checks the idle count, syncs the filesystems
and requires at least 35 seconds left on the watchdog. The service sets
a two-second timeout per freezer wait and restores the original 20-second
setting on return, including on failure. The kernel serializes the test
with reboot. It requires a clean PCIe shutdown and one completed thaw
before each retrain. The worker checks for a new interface index, a new
station service invocation, Wi-Fi routing and the SSH firewall rules.

#### Local socket and allocator check

The [earlier fault](#device-wlun-results) occurred during a local Unix
stream send. On the exact USB kernel, the failing instruction at
`__alloc_skb+0xe8` cleared the first 16 bytes of `skb_shared_info`.
The saved offset was 1,728 bytes. The preceding instructions subtracted
320 bytes from the allocated size to get that offset. This puts the
linear data buffer in the 2 KiB class. The reconstructed buffer started
at the beginning of the running kernel's linear map, on a read-only
page. The trace cannot tell us how the address arose.

Use two separate USB boots with the same station tools, radio rounds
and powered storage checks. Build and pack each with its own profile.

| Kernel | Image test and packer flag | 2 KiB allocator |
| --- | --- | --- |
| `$profile.wlanFreezerKernel` | `--wlan-freezer` | Ordinary per-CPU cache with path counters |
| `$profile.wlanSlabKernel` | `--wlan-slab` | SLUB consistency checks |

With the variables from the preceding example, run this command before
the first `awake-start`, after `online`, immediately after every
`freezer-cycle` and after the final `awake-stop`.

```bash
"${wifi[@]}" skb-stream "${client[@]}"
```

The workstation checks the running kernel configuration and build ID.
The test needs no Wi-Fi credential. It uses a local Unix stream socket
pair and checks 4,096 round trips with one 1,500-byte `sendmsg` in
each direction. On this build a 1,500-byte send fits in the linear
head. Rounding up to a 64-byte boundary and adding the 320-byte
trailer gives 1,856 bytes before rounding to the 2 KiB cache.

With the ordinary allocator, also run the following command at each
of the same ten points, immediately after `skb-stream`.

```bash
"${wifi[@]}" skb-burst "${client[@]}"
```

This queues 32 sends in one direction before draining the socket,
then switches directions. It uses nonblocking I/O and stops on a
short send or a full socket. Both workloads verify the same number
of messages and bytes.

The ordinary USB freezer kernel and the
[RAM comparison](ram-sleep.md#kernel-comparison) record the first allocation attempt
for each 2 KiB linear head requested by `__alloc_skb()`. It carries
the allocation path on the caller's stack, so a CPU change during
allocation cannot mix two requests. The counters distinguish three
ways of obtaining a buffer.

| Field | Meaning |
| --- | --- |
| `direct` | The CPU's main batch of free objects (the sheaf) was nonempty when locked. |
| `empty` | The main sheaf was empty and the per-CPU path supplied an object after trying to replace it. |
| `fallback` | The per-CPU path returned no object and `___slab_alloc()` supplied one. |

The root-only `/proc/shiba_skb_path` reader tracks one opening task at
a time. It excludes interrupt work from that task's counts. Separate
system-wide counters include other tasks and interrupts from boot.
The reader reports counts only. Each field is sampled independently.
The worker checks for one classified allocation per send in aggregate
and requires at least as many system-wide allocations in each class.
It stops on any unclassified return, failed first attempt or unexpected
alignment, page type or slab cache. The kernel preserves the returned
pointer and the existing reserve retry behavior. These checks cannot
detect a stale object that still belongs to the expected cache.

The diagnostic kernel appends `slab_debug=F,kmalloc-2k` through its
built-in command line. The worker checks that the target has consistency
checking enabled, that its per-CPU sheaf capacity is zero and that
the neighboring 1 KiB and 4 KiB caches have checks disabled. It asks
SLUB to validate the target before and after the transfers and checks
the kernel log and taint even if the write succeeded. The control
requires ordinary per-CPU caching and skips both writes.

Run the checks serially. Stop on failure and keep raw kernel and UART
logs private. SLUB diagnostics can include object contents. With these
settings, each validation walks only partial slabs. It can succeed
when there are none to inspect. The diagnostic changes the fast path
and timing, so a clean result cannot exclude an intermittent fault
in the ordinary allocator.

#### UFS disk queues

Use the temporary USB build after automatic unlock. Before sending the
profile and again after the cycle, the workstation checks that all four
SCSI disks are running and active with runtime power control set to
`on`. This test relies on the isolated kernel profile. System suspend is
disabled, tasks are frozen during the checks, the scan mutex prevents
device removal and the reboot path is excluded.

The kernel checks that the early RPMB session closed and the root
write policy is active. It verifies the host, link and device state.
It rejects a busy controller or a pending error, exception or RTC
worker. Only the single-doorbell transfer path is supported. The
four ordinary LUNs must match the tested disk geometry and write
permissions. The device management queue drains separately. The
pseudo device, boot LUN and RPMB queue stay outside both drains.

The observer samples the UFS host after both task freezer stages.
The test then blocks new block I/O on the four ordinary queues and
waits for existing queue users to drain. The waits share one 500 ms
deadline. Queue start can dispatch work synchronously, and release can
wait for RCU. The deadline cannot bound those operations. The driver
keeps the host scan mutex and SCSI device references but releases the
UFS submission locks for the drain. It also prevents memory reclaim
by the caller from initiating I/O.

#### SCSI quiesce and resume

After checking all four drained queues and unchanged host counts, the
worker calls `scsi_device_quiesce()` on each disk in LUN order. The
SCSI core sets the PM-only flag and nests its own freeze inside the
existing one. This keeps new users out between the timed drain and
the core's wait for zero users. The 500 ms deadline does not cover
the SCSI state mutex or the RCU grace periods.

The worker releases all outer freezes in reverse order. With the
queues unfrozen it checks that each disk is in `SDEV_QUIESCE`, owned
by this worker, with exactly one PM-only reference. It uses
`blk_queue_enter()` with `BLK_MQ_REQ_NOWAIT` to probe admission.

| SCSI state | Ordinary admission | With `BLK_MQ_REQ_PM` |
| --- | --- | --- |
| Quiesced | `-EAGAIN` | Success |
| Running after resume | Success | Success |

Every successful probe drops its reference immediately. No probe
allocates a request or issues a storage command. The worker samples
the controller again while all four disks are quiesced. After the
[powered callbacks](#powered-ufs-callbacks), it calls
`scsi_device_resume()` in reverse order and verifies normal admission
before starting the six-second wait.

On a partial failure, the worker drops every outer freeze it started
and resumes only the disks it successfully quiesced. The SCSI core
undoes its own failed transition.

#### Powered UFS callbacks

The worker takes a reference to the device management LUN (WLUN)
under the host lock. It tries to lock the device, checks the binding
to `ufs_device_wlun` and takes runtime PM references only if both the
host and WLUN are already active. The WLUN has no registered disk.
Its queue must identify the WLUN as the SCSI and runtime PM device
and use the host's shared tag set.

While holding both references, the worker freezes this queue with
a separate 500 ms deadline for the user count to reach zero. It
nests `scsi_device_quiesce()` inside that freeze, releases the outer
freeze and checks PM-only admission as for the four disks. It then
calls these functions directly, outside the system PM core.

1. `ufshcd_wl_suspend()` tries to take `host_sem`, checks the active
   device and sets the system suspend flag.
2. `ufshcd_system_suspend()` and `ufshcd_system_resume()` check that
   the host is idle, powered and still marked suspended.
3. `ufshcd_wl_resume()` checks the device again, clears the flag and
   releases the semaphore, including after a failed host check.

Each callback tries to take `outstanding_lock` under the host lock
before checking the request bitmap. Contention or a pending request
fails the check. Neither lock spans the queue drain or resume.
The worker also checks for busy maintenance work.

Only a successful suspend gets a matching resume. Every successful
WLUN quiesce gets a queue resume, even if a callback fails. The worker
checks both admission modes again before dropping the PM references
and returning to the four disks.
The test bypasses the Exynos reset path. It sends no cache commands
and leaves the clocks, link and device power state alone. The USB
build carries the [RAM test](ram-sleep.md#read-only-ufs-setup) callback
source separately from its pinned kernel. The RAM-only Hibern8 and
device sleep options remain disabled.

The final sample checks for new SCSI, device management, task management
and UIC commands. A command that starts and finishes between samples
still increments a counter. A failure causes the kernel to thaw tasks
and block further PCIe retraining on this boot. The workstation rejects
older observer images. Each cycle must report all four callbacks,
five successful checks on the WLUN and the same five checks on all
four disks, in that order. The initial SCSI count must be positive
and each command delta must be zero.

To check timing on the Pixel before rebooting, run

```sh
dmesg | grep -E 'Freezing remaining freezable tasks completed|shiba-ufs: (retained|wlun|queues|totals|frozen)|Restarting tasks: Starting|task freezer cycle='
```

The interval from freezer completion to the queue report includes
validation, SCSI quiesce, admission checks, UFS callbacks and resume.
All three success reports follow the disk admission checks. The next two
UFS lines appear after the wait with all five queues open. They show
the entry counts and the changes across the entire test, respectively.
The interval from the queue report to the totals line measures the
observation after release.

For a direct read before and after a cycle, use this in place of the
`freezer-cycle` line above. Keep shell tracing off. The comparison
includes the boot ID and one aggregate digest. Keep both private and
check both exit codes. This helper expects the test phone's LUN order,
disk sizes and root mapping.

```bash
read_queues() {
    ssh -F /dev/null -T -b 172.16.88.1 -i "$HOME/.ssh/id_ed25519" \
        -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=4 \
        -o StrictHostKeyChecking=yes -o HostKeyAlgorithms=ssh-ed25519 \
        -o GlobalKnownHostsFile=/dev/null \
        -o "UserKnownHostsFile=$pair/installed-known-hosts" root@172.16.88.2 \
        'cat /proc/sys/kernel/random/boot_id && bash -s' <tools/shiba-ufs-queue-read.sh
}
before=$(read_queues) || exit 1
"${wifi[@]}" freezer-cycle --round 1 "${client[@]}" "${assets[@]}" || exit 1
after=$(read_queues) || exit 1
[[ -n $before && $before == "$after" ]] || exit 1
unset before after
```

The helper reads exactly 4 KiB at offset 4 KiB on each disk using
direct I/O. It checks the byte count independently and requires the
disk's completed reads and sectors to increase. This checks that I/O
resumed at those offsets. It cannot detect changes elsewhere on disk.

To inspect the cache and power policies, run the following on the
Pixel with the test idle between cycles. These reads use state cached
by Linux.

```sh
for lun in 0 1 2 3; do
    disk=/sys/class/scsi_disk/0:0:0:$lun
    cat "$disk/cache_type" "$disk/manage_system_start_stop" "$disk/manage_runtime_start_stop"
done
cd /sys/devices/platform/shiba-ufs-handoff/13200000.ufs
cat rpm_lvl rpm_target_dev_state rpm_target_link_state
cat spm_lvl spm_target_dev_state spm_target_link_state
cat wb_on enable_wb_buf_flush
wlun=host0/target0:0:0/0:0:0:49488
readlink -f "$wlun/driver"
cat "$wlun/state" "$wlun/power/runtime_status" "$wlun/power/control"
cat "$wlun/iorequest_cnt" "$wlun/iodone_cnt" "$wlun/ioerr_cnt"
```

On this Pixel the device WLUN binds to `ufs_device_wlun` and reports
`running`, `active` and `auto`. Compare its hexadecimal SCSI counters
before and after a cycle on the same boot. The issued and completed
counts should agree and the error count should be zero. Queue admission
probes alone should leave all three unchanged.

For a positive control on the management counter, read
`attributes/bkops_status` once in that directory **between** two cycles.
Only do this after the station has returned and before starting the
next cycle. This issues a UFS read-attribute command. With no other
management activity the next `totals` line should show `mgmt` increased
by one. The `frozen` line should still show zero. A zero status means
the device reported no background work at the time of the query.
It cannot establish that no work will be needed at a later suspend.

Run these checks on the workstation with the matching Linux source.

```sh
python3 -IB tests/wlan-ufs-freezer.py /path/to/linux-shiba
python3 -IB tests/wlan-ufs-queue-read.py
python3 -IB tests/wlan-transport.py /path/to/linux-shiba
python3 -IB tests/wlan-freezer-relay.py
python3 -IB tests/wlan-slab.py
python3 -IB tests/wlan-skb-path.py /path/to/linux-shiba
```

#### Task freezer results

Before adding the UFS counters, two USB boots each completed seven
freezes, eight radio starts and eight clean shutdowns. The first used
a local ARM64 cross-build with the Nix patches and initrd. The second
used the native Nix output. Their kernel configurations and symbol
names matched. Their image bytes differed, so we tested both. On each
boot, requesting round 2 while round 1 was active left the connection
up and the radio counters unchanged. A synthetic test exposed a
separate race if a duplicate arrived after the workstation checked
the round. The last two native cycles included a second round check
on the phone under both locks. The regression test verifies that a
stale request leaves the station up.

| USB test | Frozen (ms) | Radio restart (s) | Full command (s) | Sent (Mbit/s) | Received (Mbit/s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cross-compiled | 1004–1033 | 4.37–4.43 | 21.51–22.63 | 420–441 | 412–451 |
| Native AArch64 Nix build | 1004–1032 | 4.38–4.49 | 21.56–22.28 | 412–439 | 404–437 |

The frozen interval runs from completion of the kernel freezer to the
start of thaw. Radio restart runs from client release to the next
activation, including the freeze. The full command includes the USB
preflight, private input transfer, teardown, freeze, link training,
firmware startup, association and IPv4 configuration. These timings
measure the test protocol on an awake phone.

On each boot UART and the kernel log agreed on the order of all 75
events. Every start produced a new interface index, working DNS and
HTTPS over Wi-Fi, and a bidirectional TCP test. The handset sent
3.44 GB and received 3.43 GB in total. Interface error and drop
counters were zero at the end of all 16 traffic checks.

After each thaw we checked a known boot block and a temporary 128 KiB
file on the encrypted root with direct reads. Both reads matched on
every check. We removed the test file before rebooting. Both normal
storage boots restored automatic unlock and the provisioned station.
Both slot success flags, all 36 boot ranges, misc and the saved station
files matched the original checks. These first two tests checked reads
after thaw. They did not measure commands during the hold.

#### UFS observation results

We kept the same kernel configuration, initrd, workload and network
for two more USB boots. Each cycle began with Wi-Fi shutdown and a
filesystem sync. We checked a known boot block and the 128 KiB file
using direct reads and compared the kernel messages with USB-Cereal.

The [first build](https://git.4ray.co/jean/nixos-shiba/src/commit/29be169af98965a9b8ec49b0e5e5422171f2f7de) held tasks for one second. The second held them for
six seconds to cover the phone's five-second writeback interval. The
dirty-page expiry on this phone was 30 seconds. A synced filesystem
need not have any work due at the next writeback check.

| Requested hold | Frozen (ms) | Radio restart (s) | Full command (s) | Sent (Mbit/s) | Received (Mbit/s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 s | 1004–1024 | 4.36–4.47 | 21.77–22.94 | 377–436 | 416–444 |
| 6 s | 6016–6224 | 9.42–9.63 | 27.00–27.65 | 273–432 | 410–442 |

All seven holds on each boot began and ended with an idle host.
Across 50.09 seconds of frozen time we saw zero new SCSI, management,
task management or UIC submissions. The SCSI total increased between
each pair of holds, by 7,224 commands over the short run and 7,749
over the long run. The other three totals stayed constant. UART and
the kernel log agreed on all 14 pairs of counts and the order of the
75 transition events per boot.

All direct reads matched. All 16 radio starts passed DNS, HTTPS and
TCP in both directions. The Pixel sent 3.26 GB and received 3.44 GB.
There were no interface errors or TX drops. The third interface on
the long run recorded one RX drop during the traffic check. The five
subsequent interfaces showed none. The counter alone does not identify
the cause.

We removed the scratch file and rebooted normally after each run.
Both boots from B unlocked and joined Wi-Fi automatically. Both slot
records, all 36 boot ranges, misc and the station files matched.
The final B transfer measured 790 Mbit/s sent and 917 Mbit/s
received with zero interface errors or drops.

These observations cover host submissions between the two snapshots
on a synced system. They cannot detect internal flash maintenance or
rule out later I/O. The test did not request device suspend.

#### Queue drain results

One USB boot completed seven cycles with the encrypted root mounted
read-write. Every cycle drained all four queues and reopened them before
the observation window. The time from completion of the task freezer
to the release report was 15.94–40.00 ms. With the queues open, the
observer waited another 6.068–6.176 seconds.

The controller saw no new SCSI, management, task management or UIC
commands across the seven checks. The SCSI count rose by 8,112
between the first and last entry samples. The transition order and
all 21 UFS reports matched between the kernel log and USB-Cereal.
Direct reads on all four disks matched the baseline after every thaw,
and the read counters advanced. The 128 KiB scratch file on the
encrypted filesystem also matched. We removed it before rebooting.

All eight Wi-Fi starts passed DNS, HTTPS and TCP transfers in both
directions. The Pixel sent 1.72 GB at 414–444 Mbit/s and received
1.69 GB at 403–443 Mbit/s. The interfaces recorded zero errors or
drops. From radio release to the next activation took 9.51–9.62
seconds, including the frozen interval.

After a normal restart, the installed B kernel unlocked the disk and
joined Wi-Fi automatically. Both slots stayed confirmed. The 36 boot
ranges, misc and station files matched. Direct reads passed again.
The Pixel sent at 608 Mbit/s and received at 913 Mbit/s on the LAN
with zero interface errors or drops.

The host model exercised partial starts, timeouts, concurrent freezes,
activity during the drain and failed release checks. We did not
inject those faults on the phone. These results cover a synced,
quiet filesystem with storage powered throughout. This run did not quiesce
the SCSI disks or request device sleep.

#### SCSI quiesce results

With the same configuration and initrd as the queue drain test, one
temporary USB boot completed seven cycles on the mounted encrypted
root. All four disks passed both admission checks while quiesced and
both after resume in each cycle. These are 112 nonblocking queue
probes. The interval from completion of the task freezer to the
queue report was 24.09–48.10 ms, including drain, quiesce and resume.
The queues were then open for 6.020–6.252 seconds before the final sample.

There were no new SCSI, management, task management or UIC commands
during any check. Between the first and last entry samples the SCSI
count rose by 4,710. Reading the background operation status after
thaws 2 and 5 returned zero both times. The management count went from
20 to 21 and then 22 across those reads. UART and the kernel log agreed
on all 21 UFS reports and the order of the 75 transition events.

All four direct reads and the 128 KiB file on the encrypted root
matched after each thaw. All eight Wi-Fi starts passed DNS, HTTPS and
bidirectional TCP. The Pixel sent 1.71 GB at 407–444 Mbit/s
and received 1.73 GB at 412–444 Mbit/s. The eight interfaces recorded
no errors or drops. Radio release to activation took 9.46–9.71 seconds,
including the frozen interval.

All four disks reported write-through caching and disabled SCSI disk
start/stop management. Under these settings, `sd_suspend_common()`
skips its cache sync and disk stop commands. UFS device power uses
a separate path through the device WLUN. The controller reported
runtime target 3 (sleep and Hibern8) and system target 5 (power-down
and link off). Its cached WriteBooster and buffer flush flags were
both clear. No target or cache setting was changed.

After removing the scratch file we rebooted from storage. Slot B
unlocked and joined Wi-Fi automatically. Both slots stayed confirmed.
All 36 boot ranges, misc and the station files matched. Direct reads
and the disk and UFS power settings matched too. The Pixel sent at
741 Mbit/s and received at 895 Mbit/s on the LAN with no interface
errors or drops.

The host test compiled the matching kernel's SCSI quiesce and resume
functions with simulated block operations. It exercised failures at
each LUN, including unexpected admission of an ordinary request,
failure to resume and a second PM-only reference. The handset ran the
success path on a synced filesystem. This test does not establish that
the device can sleep safely with the root mounted.

#### Powered UFS callback results

Seven cycles on one USB boot completed the four callbacks in order
with the encrypted root mounted. All four disks passed ordinary and
PM admission checks before and after resume. The queue report followed
the last freezer stage by 16.45–48.44 ms. The subsequent observation
with the queues open lasted 6.01–6.20 seconds. The kernel log and
USB-Cereal agreed on all 28 UFS reports and 75 transition events.

No SCSI, management, task management or UIC command started during
any hold. Between the first and last entry samples the SCSI count
rose by 5,323. Two background status reads after thaws 2 and 5 each
returned zero and advanced the management count by one. Direct reads
on all four disks and the 128 KiB file on the encrypted root matched
after every thaw. We verified the file again and removed it.

All eight Wi-Fi starts passed DNS, HTTPS and bidirectional TCP.
The Pixel sent 1.64 GB at 315–442 Mbit/s and received 1.74 GB at
415–446 Mbit/s with zero interface errors or drops. Radio release
to activation took 9.44–9.68 seconds including the frozen interval.

After a normal reboot, slot B unlocked and joined the LAN automatically.
The Pixel sent at 720 Mbit/s and received at 876 Mbit/s without
interface errors or drops. Both slots stayed confirmed. All 36 boot
ranges, misc, the station files, direct disk reads and cached power
settings matched the baseline.

The host tests compiled the callbacks with simulated device and
runtime PM operations. They covered busy locks, failed references,
and errors at each callback, including a failed device resume after
a host error. The handset exercised the success path only. The
management queue stayed open and the hardware stayed powered.

#### Device WLUN results

The first USB boot of the WLUN change passed the queue checks and
rejoined Wi-Fi. SSH then stopped responding. USB-Cereal captured a
write fault in `__alloc_skb+0xe8` during a local Unix socket send by
PID 1, followed by a kernel panic. The instruction was clearing the
shared information at the end of a newly allocated packet buffer.
The stack identifies the failed write. The cause remains unknown.

On the return to B, ext4 reported journal recovery complete and
zero filesystem errors. The 128 KiB test file and all four direct
disk reads matched. The phone unlocked and rejoined Wi-Fi automatically.
The previous kernel, with the WLUN queue open, passed the same workload
through the second traffic test and clean radio shutdown on a separate
USB boot.

We then booted the **identical WLUN image** again. To check the mounted
root before the radio restart, we added this diagnostic pause in a
temporary workstation copy of `tools/shiba-station-cycle.py` immediately
after `freeze(station, number)` and before `radio(start, frames)`.

```python
    if number == 1:
        for _ in range(3):
            time.sleep(15)
            idle(station, number)
            watchdog()
```

With no PCI devices or Wi-Fi interface present, two checks 30.7 seconds
apart found systemd running, no ext4 errors, a matching test file and
successful direct reads on all four disks. The WLUN reported 14 SCSI
requests issued, 14 completed and zero errors at both checks. The
station then restarted and passed traffic. The pause was a diagnostic
control. These observations do not establish a fix for the panic.

The same boot completed six more cycles without the pause. All seven
cycles passed the admission checks on all five queues. The kernel log
and serial trace agreed on all 35 UFS reports and 75 transition events.
The interval from freezer completion to the disk queue report ranged
from 24.73 to 44.80 ms. All four UFS command deltas were zero in each
hold. Background status reads after thaws 2 and 5 both returned zero
and raised the management count from 20 to 21 and then 22. The WLUN
SCSI counts stayed unchanged. Direct disk and file reads matched
after each thaw.

Radio release to activation took 54.64 seconds with the pause and
9.46–9.72 seconds without it. All eight starts passed DNS, HTTPS and
two-way TCP. The Pixel sent 1.70 GB at 408–435 Mbit/s and received
1.71 GB at 411–445 Mbit/s with zero interface errors or drops.

The normal return to slot B unlocked the disk and rejoined Wi-Fi
automatically. The Pixel sent at 668 Mbit/s and received at 899 Mbit/s.
Both slots stayed confirmed. All 36 checked boot ranges, misc, station
files, direct reads and cached storage policies matched the baseline.
The installed kernel excludes this experiment and keeps suspend off.

The host model tested the separate WLUN drain deadline, failed
quiesce, admission and resume, and a busy request bitmap lock at
each callback. These checks exercise the cleanup paths. They do
not model packet buffer lifetimes or DMA by the wireless controller.

#### Packet drain comparison

Two more USB boots ran the same eight rounds on the encrypted root.
Each round started the radio, joined the network, checked DNS and HTTPS,
transferred TCP data in both directions and stopped the radio. The
awake control waited six seconds on the workstation between the stop
and start commands. The other boot ran seven six-second task freezes
with the four disk queues and device WLUN quiesced during each. The
handset restarted the radio immediately after thaw. There was no
extra diagnostic pause. Both boots kept UFS powered.

| USB test | Streaming maps and matching unmaps | Release to activation | Pixel sent | Pixel received |
| --- | ---: | ---: | ---: | ---: |
| Awake | 2,889,793 | 12.04–12.94 s | 1.67 GB | 1.70 GB |
| Task freezer | 2,927,450 | 9.41–9.68 s | 1.67 GB | 1.72 GB |

The awake control includes separate USB commands for each step. The
freezer worker runs on the phone and also checks the storage queues.
The elapsed times include different amounts of work.

UART and the kernel log agreed on all 16 packet reports. Each stop
had empty receive queues, zero streaming byte balances, no mapping
errors and 1,024 buffers in the reserve pool just before purge.
The vendor packet count was negative in every report, including the
first awake stop. All interfaces recorded zero errors and drops at
the end of the transfers.

All seven frozen observation windows had zero new UFS commands.
Reading background status after thaws 2 and 5 advanced the management
counter from 20 to 21 and then 22. Direct reads and the test file
matched throughout. Both returns to the installed kernel unlocked
and joined Wi-Fi automatically. The boot ranges, slot flags, station
files and storage policies matched the initial checks.

The earlier panic did not recur in this comparison. It remains
unexplained. The aggregate checks cannot rule out a stale packet
reference, a mismatched DMA target or an unrelated allocator fault.

#### Packet ID results

We checked the control, receive and transmit ID tables at each radio
shutdown. The first awake boot ran seven two-way traffic tests and
stopped the last radio before association. The driver mapped 194,560
more buffers than it saved in the ID tables. All of those extra maps
occurred in the traffic rounds. This boot had no RX batch counters.

We added those counters and repeated the awake test with two traffic
rounds and a final stop before association. On the two traffic stops,
the cleanup loop freed 27,136 and 25,600 unused buffers from partially
posted batches. Each count matched the difference between streaming
maps and saved IDs on that stop.

Both stops before association produced the same result. The driver
saved 96 control IDs, returned 56 and reclaimed 40. It reclaimed all
6,144 RX buffers and used no TX IDs. The total of 6,240 DMA maps
matched the number of saved IDs.

The task-freezer boot ran eight traffic rounds with seven six-second
holds. The driver restarted the radio immediately after each thaw.
Release to activation took 9.49–9.73 seconds including the hold.
UART and the kernel log agreed on all 75 transition events. The four
disk queues and device WLUN passed the admission checks. No new UFS
commands appeared during any hold.

| USB boot | Stops | Streaming maps and matching unmaps | Saved IDs | Unused RX tails |
| --- | ---: | ---: | ---: | ---: |
| First awake | 8 | 2,566,271 | 2,371,711 | Unmeasured |
| Awake with RX counters | 3 | 731,816 | 679,080 | 52,736 |
| Task freezer with RX counters | 8 | 2,815,301 | 2,582,853 | 232,448 |

All 11 stops with batch counters had zero buffers discarded from
entirely unposted batches. On each stop, subtracting unused tails
from the RX mappings gave the exact RX ID count. Subtracting the
same tails from all streaming maps gave the sum of all three tables.

Across all 19 stops the driver accounted for 5,633,644 saved IDs with
zero ownership errors. It returned all 2,468,616 TX IDs before teardown.
The 17 traffic rounds passed DNS, HTTPS and two-way TCP with zero
interface errors or drops. On the task-freezer boot the Pixel sent
1.60 GB at 280–432 Mbit/s and received 1.68 GB at 402–439 Mbit/s.

Each USB test returned to slot B with automatic unlock and Wi-Fi.
Both slot flags, all 36 checked boot ranges, station files and storage
policies matched the initial checks. The last storage boot sent at
550 Mbit/s and received at 895 Mbit/s. The interface already showed
one RX drop before that transfer. The count stayed at one.

The panic did not recur. The counters cannot tie an individual unmap
to a specific buffer, detect a valid-looking completion after ID reuse
or follow a socket buffer after it leaves the table. The installed
kernel excludes these diagnostics and keeps suspend disabled.

#### Local socket results

We first ran the [local socket check](#local-socket-and-allocator-check)
on two USB boots before adding the path counters. The control reused
the packet ID test's task-freezer image.
The second kernel enabled SLUB consistency checks on `kmalloc-2k`.
On each boot we ran one batch before Wi-Fi startup, one after the first
join, one after each of seven task freezes and one after the final radio
shutdown. Each boot verified all 81,920 sends and 122,880,000 bytes.

Each of the 16 Wi-Fi starts passed DNS, HTTPS and four seconds of TCP
in each direction. The table gives rates in Mbit/s from the Pixel's
perspective. The last two columns cover all eight shutdowns per boot.

| USB boot | Sent | Received | Saved packet IDs | Unused RX tails |
| --- | ---: | ---: | ---: | ---: |
| Ordinary allocator | 417–442 | 406–443 | 2,708,825 | 245,760 |
| 2 KiB checks | 404–437 | 403–440 | 2,663,502 | 227,328 |

All interfaces recorded zero errors and drops. On each stop the driver
accounted for every saved packet ID and reported equal numbers of
streaming maps and unmaps. Unused RX tails explained the difference
between the map count and the number of saved IDs.

UART and the kernel log agreed on 75 transition events and 35 UFS
reports per boot. The 14 six-second holds saw no new UFS commands.
After each thaw, direct reads from all four disks and a 128 KiB file
on the encrypted root matched. Storage stayed powered throughout.

Both boots returned to the installed B kernel with automatic unlock,
association and two-way traffic. The Pixel sent at 682 and 633 Mbit/s
and received at 877 and 924 Mbit/s on these storage boots, respectively.
The slot flags, all 36 checked boot ranges, station files and storage
policies matched the original checks.

The panic did not recur. The diagnostic completed 20 validation
requests without a SLUB report. The send counts measure verified
messages. They cannot tell us which allocator path supplied each
buffer or how many objects SLUB inspected.

#### Ordinary allocator results

**This run ended in a kernel panic during the first post-thaw traffic
test.** We stopped the remaining six cycles. The temporary USB kernel
had the same configuration and initrd as the earlier ordinary allocator
control. The instrumented code changed the kernel image.

The main per-CPU sheaf held up to 12 objects. A second open returned
`EBUSY`, a short read returned `EINVAL`, and another task reading an
inherited descriptor got `EPERM`. Closing the descriptor allowed a new
reader to start with zero task counts.

At each checkpoint we ran 8,192 immediate sends and 8,192 sends in
groups of 32. All 49,152 messages matched. These are the opening
task's counts for 2 KiB socket heads. The fallback count was zero
in all six runs.

| Checkpoint | Immediate, direct | Immediate, initially empty | Queued, direct | Queued, initially empty |
| --- | ---: | ---: | ---: | ---: |
| Before Wi-Fi | 8,192 | 0 | 7,424 | 768 |
| After first join | 8,192 | 0 | 7,680 | 512 |
| After thaw and rejoin | 8,192 | 0 | 7,586 | 606 |

The first join passed DNS, HTTPS and two-way TCP at 408 Mbit/s sent
and 439 Mbit/s received. Radio shutdown balanced the packet IDs and
DMA counts. The four disk queues and device WLUN resumed, with no
new UFS commands during the six-second hold. Wi-Fi rejoined with a
new interface. The system-wide counts around `freezer-cycle` increased
by 459 direct and 23 initially empty allocations. These counts include
other tasks, interrupts and USB management.

By the last socket sample, the kernel had counted 181,430 direct and
13,871 initially empty allocations since boot. It had reported zero
fallbacks, misses, unclassified returns or bad metadata. The subsequent
TCP test did not finish. No allocation warning appeared on serial.

The five instructions in the fault report matched the booted image.
At `__kmem_cache_free_bulk.part.0+0xb0`, the CPU tried to read page
metadata for a pointer outside the kernel's linear map. The register
values trace that pointer to index 5 in the array being scanned.
The array can be reordered during a bulk free.

The caller, `__pcs_replace_full_main+0x26c`, had detached a full spare
sheaf to flush it. Broadcom transmit completion reached this path
through `linux_pktfree()`, `skb_release_data()` and `kfree()`. The
current object had yet to enter the main sheaf. The trace cannot
identify who changed the spare entry, its original allocation site
or even the cache size. The allocation counters do not cover this
scan. A shared cause with the earlier fault remains possible.

The watchdog restarted the phone on the installed B image. Ext4
reported journal recovery complete and zero filesystem errors. The
128 KiB scratch file and all four direct disk reads matched. We
removed the scratch file and verified slot flags, all 36 boot
ranges, station files and storage policies. Automatic unlock and
Wi-Fi startup worked. The Pixel sent at 640 Mbit/s and received at
862 Mbit/s with zero interface errors or drops.

#### Stable kernel comparison

We moved the restart test to a [RAM root](ram-sleep.md#task-freezer-comparison-results)
to compare Linux 7.3-rc7 and 7.3.11 without exposing a mounted disk
to a crash. Both builds use the same client, firmware and local
socket tests. The RAM test leaves the UFS queues alone during the hold
and uses an isolated 2.4 GHz AP. The earlier faults occurred on a
mounted root with a different network and more concurrent activity.

Between these kernel revisions, the functions that allocate socket
heads, replace a full per-CPU batch and free a detached batch retain
the same logic. The stable SLUB change in `65b64795bbc1` affects
prefilling batches from the shared pool. It does not change the
faulting bulk-free scan. Changes to deferred packet freeing in
`7499fcbf69df` and `2a233314fbd6` could affect timing. We have
no evidence tying either change to the two panics.

The [spare batch test](ram-sleep.md#spare-batch-results) compares
the live entries at installation and removal. With a faster AP, a
retained PCIe start failed after five successful transfers. The
revised RAM driver checks the source selector before sampling the
PHY. The full run reached 136 Mbit/s on transmit. The observer
cannot rule out damage after the batch leaves the per-CPU lock.

### Boot path and local performance

We compared the same verified B image booted from internal storage
and via `fastboot boot`. USB-Cereal stayed attached throughout. Each
boot used automatic unlock, the installed system and its provisioned
station profile. All traffic runs used the same LAN peer. The table shows
paired four-second TCP transfers in Mbit/s from the Pixel's perspective.

| Boot and Wi-Fi interrupt target | Pairs | Sent | Received | Target CPU busy during receive |
| --- | ---: | ---: | ---: | ---: |
| Storage, CPU 0 | 2 | 580–603 | 862–871 | 75–76% |
| Fastboot, CPU 0 | 2 | 326–403 | 406–414 | 87–92% |
| Same boot, CPU 6 | 2 | 264–414 | 472–474 | 91–99% |
| Same boot, restored CPU 0 | 1 | 373 | 424 | 98% |
| Storage again, CPU 0 | 2 | 486–605 | 901–907 | 78% |

Every PCIe sample showed 2.5 GT/s ×1 on both ends. Station samples
reported the same 5 GHz channel, signal between −54 and −52 dBm and
receive rates of 1,729–1,922 Mbit/s. These firmware rates describe
the radio link. They do not predict TCP throughput.

On the first fastboot run we temporarily moved the GIC interrupt
for the Wi-Fi host and its nested PCI MSI vector together. Interrupt
counts in `/proc/interrupts` followed the change and returned to CPU 0
afterward. The DHD receive CPU stayed at 4. We sampled `/proc/stat`
and interface byte counts every half second. The busy fraction counts
user, nice, system, IRQ, softirq and steal time on the target CPU
during intervals with more than 100 Mbit/s received and more bytes
received than sent. This includes other work on that CPU.

The faster core recovered some receive throughput. Both boot paths also differed
in [local memory copies](wlan-profile.md#compare-local-performance-across-boots)
with no simultaneous traffic test. The first two runs with the
station up measured 507/198/163 ms via fastboot and 503/197/164 ms
from storage for the integer loop on CPUs 0/4/8. The same CPUs copied
16 KiB buffers at 9.36/25.73/31.36 and 10.06/27.00/31.06 GB/s
respectively. The larger buffers showed a much wider gap.

| Boot | Radio | CPU 0 | CPU 4 | CPU 8 |
| --- | --- | ---: | ---: | ---: |
| Fastboot 1 | Up | 2.00 | 2.13 | 2.01 |
| Storage 1 | Up | 7.52 | 11.73 | 12.09 |
| Storage 1 | Off | 7.40 | 11.81 | 11.79 |
| Fastboot 2 | Up | 2.08 | 2.10 | 2.08 |
| Fastboot 2 | Off | 2.02 | 2.10 | 2.02 |
| Storage 2 | Up | 7.83 | 11.61 | 11.93 |

These are effective GB/s copying 16 MiB buffers. For the offline
measurements we stopped the station, released the radio and checked
that both PCI devices and `wlan0` were absent before and after the
test. The large-copy gap persisted with the Wi-Fi devices absent.

A second fastboot and storage pair used the default IRQ settings
without the traffic sampler. The Pixel received 441 and 912 Mbit/s
respectively. None of the eleven transfer pairs added an interface
error or drop. The original storage session had one RX drop before
the first transfer. Both returns to B restored automatic unlock and
Wi-Fi startup. The 36 boot ranges, misc and slot flags matched.

UART showed the same early DRAM training sequence and boot frequency
field on all four restarts. This does not reveal the memory or
interconnect clocks at the Linux handoff. The measurements establish
a local performance difference independent of Wi-Fi traffic. They
leave the cause open. We kept the default interrupt placement and
made no clock or voltage changes.

Compare future driver revisions using the same boot method on each
side, as in the [matched USB boots](#matched-usb-boots-on-rc7-and-7311).
Test firmware startup, teardown and suspend over USB separately
from throughput qualification on the installed system.

### Limits of the installed kernel

The installed image disables system suspend. The temporary freezer
kernel keeps the phone awake throughout the test. In a copy of the
installed kernel source, setting
`CONFIG_SUSPEND=y` and running ARM64 `olddefconfig` removed 40 enabled
`CONFIG_SHIBA_*` options, including the WLAN host, UFS handoff, USB
reconnect and watchdog handoff. The [PCI host test](wlan-host.md#suspend-guard)
also checks the driver's refusal to suspend a live host. The separate
[RAM test](ram-sleep.md) has since verified the timer wake path
with read-only UFS, manual Hibern8 and UFS device sleep. In the
[PCIe restart test](ram-sleep.md#wi-fi-pcie-host) the host detected
the BCM4398 again after the timer wakes. The [resource
test](ram-sleep.md#pcie-resource-results) also created and released
host DMA mappings and a masked MSI vector on each enumeration.
The [DHD attachment test](ram-sleep.md#dhd-attachment) then verified
driver cleanup on both enumerations without loading firmware. Endpoint
bus mastering stayed disabled. Wi-Fi reconnected on B after reboot.

The [RAM radio test](ram-sleep.md#radio-firmware) starts firmware with
`wlan0` down, then unloads the client before sleep. Both this profile
and the [isolated station test](ram-sleep.md#isolated-station) accept
`stop` at the activation attribute. Both require a new interrupt and
DMA drain after the PCIe restart. The station test also verifies
carrier transitions, WPA2 association, UDP traffic and disconnect
each time. The installed system still has no suspend support.
