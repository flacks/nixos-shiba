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
