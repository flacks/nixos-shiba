# Shiba Wi-Fi bring-up

The working GrapheneOS A boot on the development Pixel 8 enumerated
`0001:01:00.0` as Broadcom `14e4:4444`, class `028000`. The Broadcom
driver reported chip `0x4398`, revision 3. Use the PCI identity to test
enumeration. Linux may assign a different domain or bus number.

## Channel 1 on the inherited device tree

The stock device tree describes two `samsung,exynos-pcie-rc` instances.
Wi-Fi uses `/pcie@13120000` on HSI2, with one lane and a Gen3 limit.
Its child `wlan` is compatible with `android,bcmdhd_wlan`. The port at
`12100000` is outside this experiment. The Wi-Fi controller shares
the HSI2 system register region at `13020000` with UFS. The mounted
root depends on UFS, so leave shared registers and resets alone.

| Channel 1 resource | Base | Size |
| --- | --- | --- |
| ELBI | `13120000` | `2000` |
| PHY PCS | `13140000` | `5000` |
| PHY | `13160000` | `3000` |
| DesignWare DBI | `13400000` | `381000` |
| PCI memory window | `60000000` | `ff0000` |
| Configuration aperture | `60ffe000` | `2000` |

Addresses and sizes are hexadecimal. The memory window has the same
PCI and CPU base address. The configuration aperture is separate.
The stock tree lists no controller or PHY clock handles on this port.
That tells us nothing about whether the clocks are running.

## Read-only check

The [development USB profile](handheld.md#development-root-unlock)
enables the PCI core, MSI and `CONFIG_SHIBA_WLAN_PCIE_SNAPSHOT`.
The late initcall checks the unbound platform device, its named
resources, the PCI range decoded by Linux, the WLAN child and the
Zuma PMU. It samples bit 0 of PMU offset `0x3ec8` once through the
existing Exynos PMU regmap. No host bridge is registered. The check
leaves the controller and PHY register windows unmapped.

Run the following from the checkout on the workstation, using the
installed system's verified SSH connection. On the earlier kernel
without the snapshot, append `--baseline` to the remote command to
read the same five pins.

```sh
ssh "$pixel" sh -s -- < tools/shiba-wlan-pcie.sh
```

The script reads only the selected lines from the pinctrl debug
reports. It requires all five pins to remain unclaimed. A pin's
observed level by itself cannot establish who drives the line.

| Signal | Pin | Baseline mux | Baseline level |
| --- | --- | --- | --- |
| PERST | GPH3-0 | 0 | 0 |
| CLKREQ | GPH3-1 | 0 | 1 |
| WL_REG_ON | GPH3-4 | 0 | 0 |
| WL_DEV_WAKE | GPH3-5 | 0 | 0 |
| WL_HOST_WAKE | GPA5-1 | 0 | 0 |

The [downstream isolation helper](https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#393)
sets bit 0 for bypass and clears it for isolation. The
[probe sequence](https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3133)
can bypass isolation while powering the PHY down. A bypass reading
alone therefore cannot establish that the PHY is running.

## Handset result

The first PCI-enabled boot returned `-EIO`. Zuma's PMU driver lists the
offsets each driver uses, and the list lacked `0x3ec8`. The snapshot
build now includes just this additional offset in both the permitted
and read-only tables. The host test compiles those tables with and
without the snapshot. It checks both the write table and the separate
accelerated update callback without issuing any writes on the phone.

On the corrected USB boot, the Pixel reported
`channel 1 resources verified, PHY isolation enabled`. This establishes
that the resource map is usable by Linux and that the PHY was isolated
at the late initcall. No PCI endpoint was enumerated.

Both temporary kernels entered fastboot and reached the installed
root using KeyMint without manual input. The corrected boot took
about 65 seconds from the restart request to the health report.
All five pin readings matched the baseline. The slot flags, LUKS
header digest and both readbacks of all 36 boot ranges matched as
well. USB SSH passed a 1 MiB echo check.

## Remaining work

1. Establish controller clock and local reset state before accessing
   ELBI or DBI. Keep the endpoint held in reset during controller
   checks. Preserve UFS access and USB recovery throughout.
2. Bring up the channel 1 PHY, endpoint power and reset sequence.
   Check link training and read the PCI ID before attempting DMA or
   loading firmware. Verify interrupt routing and HSI2 DMA constraints
   independently.
3. Resolve radio support. The current kernel's
   `drivers/net/wireless/broadcom/brcm80211/brcmfmac/pcie.c` lacks
   both the `14e4:4444` device match and a BCM4398 firmware mapping.
   Check chip initialization and firmware protocol support before
   binding a driver. Keep device firmware and calibration data private.
