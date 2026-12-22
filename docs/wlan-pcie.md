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

## Clock paths with the installed root active

UFS shares HSI2 and can still be starting at the PCIe late initcall.
On a development boot, wait for the installed system and run the
following over the same verified SSH connection.

```sh
ssh "$pixel" 'cat /sys/kernel/debug/shiba-wlan-clocks'
```

The root-only file appears after a successful channel 1 snapshot. Each
read samples six TOP registers through the existing clock driver and
18 fixed HSI2 registers in the first 16 KiB at `0x13000000`. The port
must still be unbound. The reader holds an active runtime PM reference
on the bound Exynos UFS device without waking it. It refuses contention,
busy muxes or dividers, and differences between two consecutive samples.
If a read fails, check UFS activity and device ownership before retrying.

The Pixel returned these values on two unattended USB boots. Each boot
included 16 spaced reads followed by 16 more alongside a direct read
of the encrypted volume header. All 64 reports matched, and the header
digest and five pin readings stayed unchanged.

| Register group | Readback (hex) | Configuration |
| --- | --- | --- |
| TOP HSI2 NOC mux, divider, gate | `0 1 00200000` | `PLL_SHARED0_D4` divided by 2 |
| TOP HSI2 PCIe mux, divider, gate | `0 0 00200000` | `OSCCLK_CMU` divided by 1 |
| NOC and PCIe user muxes | `10` each | Both select their TOP path |
| NOCP divider | `1` | Local NOC divided by 2 |
| Reference, PMA APB, DBI, master, slave, APB and PCS APB gates | `00200000` each | Automatic gating disabled |
| NOCP, NOC and oscillator reset synchronizer gates | `00200000` each | Automatic gating disabled |
| Reference, APB, AXI, PCS and PMA Q-channel controls | `2` each | Request set, handshake enable clear |

The [Zuma parent tables][parents] give the mux selections. For
`0x00200000`, [MANUAL and ENABLE_AUTOMATIC_CLKGATING][fields] are
both clear. The [downstream gate reader][gate] interprets that as
pass-through. Bit 21 alone does not establish a running clock.
These controls give no frequency measurement, PLL lock indication
or confirmation that the controller has left reset. The synchronizer
gates are shared HSI2 clocks. They do not expose the local PCIe reset
bits or drive the endpoint's PERST pin.

[parents]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/soc/google/cal-if/zuma/cmucal-node.c#385
[fields]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/soc/google/cal-if/zuma/cmucal-sfr.c#6273
[gate]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/soc/google/cal-if/ra.c#438

## Remaining work

1. Confirm channel 1 ELBI access is safe with the PHY isolated.
   The [downstream probe](https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3142)
   accesses interrupt controls before it bypasses isolation. Check
   the prerequisites for reading local link training control (`0x054`),
   link-down reset selection (`0x3a0`) and soft reset (`0x3a4`).
   Leave DBI, PHY, GPIOs and the shared SYSREG block alone for that test.
2. Bring up the channel 1 PHY, endpoint power and reset sequence.
   Check link training and read the PCI ID before attempting DMA or
   loading firmware. Verify interrupt routing and HSI2 DMA constraints
   independently.
3. Resolve radio support. The current kernel's
   `drivers/net/wireless/broadcom/brcm80211/brcmfmac/pcie.c` lacks
   both the `14e4:4444` device match and a BCM4398 firmware mapping.
   Check chip initialization and firmware protocol support before
   binding a driver. Keep device firmware and calibration data private.
