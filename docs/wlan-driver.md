# Linking the BCM4398 driver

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
output contains only `config` and `linked`. No boot profile selects
this driver. Successful linking establishes neither firmware startup
nor a working network interface.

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
