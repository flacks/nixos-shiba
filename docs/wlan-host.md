# Retaining the Pixel 8 Wi-Fi PCIe link

The USB-only `--wlan-host` profile keeps the BCM4398 enumerated
until an explicit stop or orderly shutdown. This lets Linux use a
real PCI device with claimed resources. It cannot join a network.
It has no endpoint driver, firmware, MSI or DMA.

Build `wlanHostKernel` with the handheld inputs and pack it with
`--wlan-host`, the same development root initramfs and the signed
factory audit. Keep the normal developer image ready for recovery.
The packer requires the host driver and `pcie_aspm=off`, and rejects
the snapshot handlers and DHD. The retained host still labels its
clock, ELBI and PCI memory resources. These strings do not indicate
that the old debugfs controls are available.

## One link cycle

Start from the [release prerequisites](wlan-pcie.md#one-endpoint-reset-release)
on a fresh boot. Check the initial PMU word, free memory range, pins,
empty PCI tree, UFS health and disabled ASPM. Use the baseline pin
check before binding. There are no snapshot triggers on this image.
Keep serial and USB connected. The driver does not automatically
match either of the two PCIe controllers.

Run the following as root only on that image. Starting the link
powers the radio and configures channel 1. A second start needs a
fresh boot. A failed transition requires inspecting the log and
returning to the regular kernel.

```sh
set -eu
cd /sys/bus/platform/devices/13120000.pcie
test ! -e driver
echo shiba-wlan-host > driver_override
echo 13120000.pcie > /sys/bus/platform/drivers_probe
test "$(readlink -f driver)" = /sys/bus/platform/drivers/shiba-wlan-host
echo start > link
trap 'echo stop > link' EXIT
cat chip_id
ls /sys/bus/pci/devices
```

The shutdown path stops PCI devices before closing the bridge and
endpoint decoders. It restores the configuration, removes both buses,
isolates the PHY and releases the aperture. A reboot notifier runs
before storage shutdown. Do not rescan the bus or reassign resources
from userspace.

## Handset result

The root port and BCM4398 appeared on separate buses. The bridge and
endpoint both read command `0002`. Linux owned all three BARs in the
6 MiB window. No BAR mmap files were exposed. During approximately
12 seconds online the host returned `60034398` on all 33 reads,
including one after a direct storage read matched its original digest.

After stop, both PCI buses were gone, the memory range was free,
the original five pin states matched and PMU offset `3ec8` read
`000004c0` twice. The regular USB boot cleared the retained request
and read `000000c0` twice. Automatic unlock, all 36 boot ranges and
a 1 MiB USB echo passed on both boots.

Host tests exercise [start and stop](../tests/wlan-reference/link-model.h)
and [resource handling](../tests/wlan-reference/host-map-model.c).
They covered 2,465 link scenarios, 5,491 corrupted reads and 22
dropped stores. They do not exercise physical interrupt delivery.

## Interrupt receiver and DMA addressing

The separate `wlanTransportKernel` and `--wlan-transport` image add
the DesignWare MSI receiver on the channel 1 interrupt. During the
same link cycle, check for the masked receiver, one GICv3 interrupt
at hwirq 471 and no client. Verify the endpoint address, vendor
`14e4` and device `4444` before the following check. Run it once
between start and stop, in the shell with the stop trap installed.

```sh
ep=0000:01:00.0
endpoint=/sys/bus/pci/devices/$ep
dma=/sys/bus/pci/drivers/shiba-wlan-dma
test ! -L "$endpoint/driver"
test "$(cat "$endpoint/vendor")" = 0x14e4
test "$(cat "$endpoint/device")" = 0x4444
echo shiba-wlan-dma > "$endpoint/driver_override"
echo "$ep" > "$dma/bind"
test "$(readlink -f "$endpoint/driver")" = "$dma"
echo "$ep" > "$dma/unbind"
echo > "$endpoint/driver_override"
cat chip_id
```

On the Pixel the receiver reported four matching domains, no
allocated vector and a masked target at `60ffe000`. Linux accepted
a 36-bit DMA mask. The coherent allocation and both streaming
mappings fit in 32 bits on this run. Both sync checks and the reset
to 32-bit masks passed. Neither device enabled bus mastering.
The chip ID matched after unbind. Stop restored the receiver and
removed the interrupt. The paired regular boot read the initial PMU
value twice and all storage ranges matched. No endpoint interrupt or
device DMA transfer was requested.

## Masked MSI vector

Use `wlanMsiPreflightKernel` and `--wlan-msi-preflight` to include a
single vector allocation during the DMA test above. This profile
allows only the measured MSI address, data and control sequence. It
does not request an interrupt handler for the endpoint. Leave the
receiver masked and both bus masters off.

The Pixel allocated a single vector at hardware index zero, verified
its masked state and released it. Both configuration images matched
after cleanup. Repeating the ID read after the DMA driver detached
returned `60034398` again. The receiver and both buses were removed
on stop. The regular USB boot passed both PMU reads, both sets of 36
storage checks and the 1 MiB echo.

Run `python3 -IB tests/wlan-transport.py /path/to/linux-shiba` to
exercise the receiver, DMA mapping and vector paths with simulated
registers. These tests also check cleanup on allocation failures,
dropped stores and refusal of bus-master enable requests.

## Suspend guard

The same command builds the MSI model for each supported profile. The transport preflight
expects no interrupts. The client permits normal MSI traffic before
teardown. Both variants reject pending interrupts and failures to
restore the receiver.

The client model calls the driver's `.prepare` callback through its
power management operations table. It expects success before startup
and after cleanup, and `-EBUSY` while the host is online or still owns
an MSI domain. That includes a failed stop where the PCI bus is gone
but an interrupt vector remains allocated. Each check acquires and
releases the lock and leaves the register write count unchanged.
For the limits of the handset test, see [cold start and station
pause](wlan-driver.md#cold-start-and-station-pause).

The [RAM sleep profiles](ram-sleep.md#wi-fi-pcie-host) require the
host to be stopped for each device suspend. Their test also checks that
a clean stop releases the UFS reference and the PCI aperture. The
`--wlan-restart`, [`--wlan-resources`](ram-sleep.md#dma-and-masked-msi),
[`--wlan-attach`](ram-sleep.md#dhd-attachment),
[`--wlan-radio-us`](ram-sleep.md#radio-firmware) and
[`--wlan-station-us`](ram-sleep.md#isolated-station) profiles permit one
more training attempt after the three timer wakes. The driver consumes
that attempt even if training fails. The last four profiles each
require a fresh result on the second enumeration. The [repeat profile](ram-sleep.md#repeated-station-shutdown)
allows seven post-wake attempts, each gated on a clean stop. All
firmware profiles check that DHD handled an interrupt while the
endpoint was active and drained DMA before PCI device removal.
