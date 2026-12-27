# Shiba Wi-Fi bring-up

The working GrapheneOS A boot on the development Pixel 8 enumerated
`0001:01:00.0` as Broadcom `14e4:4444`, class `028000`. The Broadcom
driver reported chip `0x4398`, revision 3. Use the PCI identity to test
enumeration. Linux may assign a different domain or bus number.
The [NixOS ID test](#pixel-8-endpoint-id-result) matched the PCI
identity in one read. The [header test](#pixel-8-endpoint-header-result)
confirmed the class and recorded the PCI revision. The
[inventory](#pixel-8-inventory-result) found subsystem `14e4:4398`.
The [capability list](#pixel-8-endpoint-capability-result) advertises power
management, MSI, a vendor-specific block and a PCI Express endpoint.
The [interrupt pin](#pixel-8-rom-and-interrupt-result) reads as INTA.
The [extended list](#pixel-8-extended-list-result) contains eight
capabilities, starting with Advanced Error Reporting (AER).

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
| SoC control (`soc`) | `13130000` | `5000` |
| PHY PCS | `13140000` | `5000` |
| External PLL controls (`udbg`) | `13150000` | `d000` |
| PHY | `13160000` | `3000` |
| Shared SYSREG | `13020000` | `2000` |
| DesignWare DBI | `13400000` | `381000` |
| PCI memory window | `60000000` | `ff0000` |
| Configuration aperture | `60ffe000` | `2000` |

Addresses and sizes are hexadecimal. The memory window has the same
PCI and CPU base address. The configuration aperture is separate.
The stock tree lists no controller or PHY clock handles on this port.
That tells us nothing about whether the clocks are running.

On the test Pixel the channel 1 node has `use-msi = "true"` and
`use-cache-coherency = "false"`. Stock [checks the latter][zuma-iocc-flag]
before [programming shareability][zuma-iocc] through the shared
SYSREG. The node also has `use-ia = "false"` and `use-sysmmu = "disabled"`.
The [stock parser][zuma-sysmmu] accepts only `"true"` and `"false"`
for the SysMMU flag and falls back to false for this string. These
properties alone do not establish how Linux will route interrupts
or translate endpoint DMA.

## Read-only check

The [development USB profile](handheld.md#development-root-unlock)
enables the PCI core, MSI and `CONFIG_SHIBA_WLAN_PCIE_SNAPSHOT`.
The late initcall checks the unbound platform device, its named
resources, the PCI range decoded by Linux, the WLAN child and the
Zuma PMU. At boot it samples bit 0 of PMU offset `0x3ec8` once through
the Exynos PMU regmap. The boot path leaves the controller and PHY
register windows unmapped and registers no host bridge.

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
21 fixed HSI2 registers in the first 16 KiB at `0x13000000`. The port
must still be unbound. The reader holds an active runtime PM reference
on the bound Exynos UFS device without waking it. It refuses contention,
busy muxes or dividers, and differences between two consecutive samples.
If a read fails, check UFS activity and device ownership before retrying.

The Pixel returned the original 24 values below on two unattended USB
boots. Each included 16 spaced reads followed by 16 more alongside a direct read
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

The PERST test kernel also checks three additional HSI2 fields before
accessing ELBI. The [channel 1 gate list][gates] includes a separate
APB clock for the PHY debug interface. On the Pixel, `udbg_apb`
(`0x2098`) read `00200000`. Both `qch_dbg` (`0x3068`) and `qch_udbg`
(`0x3074`) read `00000002`. These are CMU controls. The external PLL
lock status lives in a different block behind the PHY interface.

[gates]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/soc/google/cal-if/zuma/cmucal-vclk.c#2620
[parents]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/soc/google/cal-if/zuma/cmucal-node.c#385
[fields]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/soc/google/cal-if/zuma/cmucal-sfr.c#6273
[gate]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/soc/google/cal-if/ra.c#438

## Channel 1 reset controls

The [stock probe][probe] disables interrupts through ELBI before
bypassing PHY isolation. The [stock DBI read path][dbi] refuses
configuration reads while the PHY is isolated. The inherited
port lists zero controller and PHY clock handles and no power domain.
This justified a limited test of the ELBI controls on this Pixel.

On the installed system, first check the five pins and clocks as above.
The following separate request reads the controller on demand.

```sh
ssh "$pixel" 'cat /sys/kernel/debug/shiba-wlan-elbi'
```

The reader requires an unbound channel 1, active UFS and the exact 27
clock values above. It checks the platform resources and PMU isolation
before mapping ELBI. A nonzero link training control stops the read
before either reset control. The kernel requires two matching samples
and checks isolation and clocks again before returning the result.
The reader never accesses DBI, PHY, PCS or shared SYSREG. It leaves
pin ownership, reset levels and radio power unchanged.

All 66 reports matched across two unattended USB boots. Each boot
included a first read, 16 spaced repeats and 16 repeats alongside a
direct check of the encrypted volume header. All five pins, the header
digest, slot flags and both readbacks of all 36 boot ranges matched
the baseline. UFS remained active and USB SSH passed a 1 MiB echo.

| ELBI offset | Debugfs field | Pixel 8 value | Interpretation |
| --- | --- | --- | --- |
| `0x054` | `ltssm_enable` | `00000000` | Link training disabled |
| `0x3a0` | `linkdown_reset` | `00000000` | Manual and FSM selection bits both clear |
| `0x3a4` | `soft_reset` | `0000000f` | Bits 0–3 set, bit 4 clear |

The [controller header][elbi] names the control bits. For channel 1,
the [Zuma initialization sequence][pulse] pulses bit 1 by writing
`0xf`, `0xd`, then `0xf`. It also drives separate PMA reset controls.
The value above matches the last step of the pulse. It cannot tell us
whether that sequence ran, whether the PHY is ready or who drives PERST.

The [stock link sequence][link] drives PERST high before selecting
manual link-down reset. The device tree gives a 15 ms PERST delay
and the driver allows another 2 ms. That selection belongs to a later
stage than the inherited state measured here.

[probe]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3133
[link]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3584
[dbi]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#1559
[elbi]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.h#44
[pulse]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-zuma-rc-cal.c#343

## Endpoint reset with the radio disabled

On the inherited device tree, the controller's `gpios` property names
GPH3-0 (PERST). Both `pcie,wlan-gpio` and `wlan/wl_reg_on` name
GPH3-4. All three specifiers carry flag 1. The [stock driver][perst]
requests PERST as a low output. The development test uses raw physical
levels so polarity conversion cannot turn an assertion into a release.

Both lines start as low inputs. To distinguish a low input from an
asserted output, the Samsung GPIO driver reads the mux through its
existing pin configuration callback. GPIO registration queries the
direction of each line, so the development build enables this callback
only on Shiba's six-pin GPH3 bank. Other mux functions return an error.

The following optional command **drives PERST low for about 100 ms**. Run
it only after checking the unclaimed pins and the reports above.
Booting or reading either report leaves the pins alone.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-perst'
ssh "$pixel" sh -s -- < tools/shiba-wlan-pcie.sh
```

One request is available per boot, including a failed attempt. The
kernel requires the measured clocks and ELBI controls, PHY isolation,
matching GPIO assignments and two low inputs. It claims both lines,
leaves WL_REG_ON as an input and checks PERST as a low output before
and after the hold. Even if setting the output fails, the test attempts
to restore input mode before releasing the lines. The success message
is `PERST input-low, output-low, input-low verified`.

On two unattended USB boots, an independent poll of the pinctrl
`pins` file captured 62 snapshots per run. The first run showed four
consecutive output-low samples and the second showed five. All other
PERST samples were input-low. The sampled CLKREQ, WL_REG_ON and
WL_DEV_WAKE configurations stayed unchanged. This measures GPIO
registers, so it cannot exclude brief electrical glitches between reads.

All five pins were unclaimed afterward. On each boot, eight further
clock and ELBI reports matched the baseline, UFS remained active and
a 1 MiB USB echo passed. The PHY remained isolated throughout the
checks. No PLL lock or radio startup was tested.

[perst]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#2353

## One channel 1 isolation cycle

The temporary `wlanPhyTestKernel` profile enables
`CONFIG_SHIBA_WLAN_PHY_TEST`. Follow the [development root build](handheld.md#development-root-unlock)
with `wlanPhyTestKernel` in place of `developmentRootKernel` and
`--wlan-phy-test` in both the image test and packer. Keep the same
ramdisk, v4 audit and separate recovery image. Use a temporary USB boot
and keep the workstation paired with the regular development image.

The regular profile keeps `0x3ec8` read-only. The trial allows a masked
update of bit 0 through the Zuma PMU regmap. Full PMU writes remain
disabled. The neighboring channel and the HSI2 registers shared with
UFS are outside the test.

Run the read-only checks above first. All commands that assert PERST,
including PHY shutdown and calibration, share one attempt per boot.
To check isolation on the temporary image, use the following command.
It holds PERST low and briefly removes PHY isolation.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-phy'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- < tools/shiba-wlan-pcie.sh
```

The kernel holds an active UFS reference and repeats the clock and
controller checks after the 100 ms reset interval. It reserves the
two named register windows, checks both pins and verifies the PMU
transition before each of two samples, with a 10 µs delay before each. It
checks the original PMU value before reporting the sample. The
separate PERST completion confirms that the pin returned to input
mode. A failed set also takes the isolation cleanup path.

The first instrumented request returned `-EIO` before the PLL reads.
It assumed that only bit 0 would change on readback. The Pixel
reported `0x000000c0` before the masked update, `0x00000001` after it
and `0x000000c0` again after clearing bit 0. The [downstream driver](https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.h#122)
defines a one-bit write mask. The meanings of bits 6 and 7 remain
unknown. The trial requires the exact observed words at entry, at
both sample points and after cleanup. It never writes bits 6 or 7.

The next USB boot completed the cycle. Both samples matched while
PERST was low and WL_REG_ON stayed a low input.

| Register | Both reads | Interpretation |
| --- | --- | --- |
| `udbg + 0xc700` | `00010140` | Bit 0 clear, external PLL initialization still gated |
| `udbg + 0xc734` | `00000000` | External PLL lock bit 2 clear |
| `soc + 0x4000` | `00000000` | Low two bits match the oscillator setting on power-down |
| `soc + 0x4004` | `00000007` | Bit 2 selects TCXO, bits 5:4 are zero |

The [stock PLL setup][pll] releases initialization and checks lock
before selecting the external PLL. The [power-down path][level] clears
the low two bits of the level clock control. The trial never requested
PLL startup or changed either clock selector. This gives us the lock
bit's baseline before attempting to start the PLL.

Afterward all five pins were unclaimed and back at their original
levels. Eight repeat reads of all 27 clock settings and three ELBI
controls matched. UFS stayed active, the encrypted header digest was
unchanged and USB passed a 1 MiB echo. No PCI devices appeared.

[pll]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-zuma-rc-cal.c#320
[level]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#4059

## External PLL lock with the oscillator selected

Use a fresh boot of the same temporary profile. This command **starts
and stops the external PLL** while holding PERST low. The radio enable
pin stays a low input. The regular development image has no PLL trigger.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-pll'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- < tools/shiba-wlan-pcie.sh
```

The test requires the two matching samples above and checks both pins
again. It follows the [channel 1 gate sequence](https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-zuma-rc-cal.c#162)
by setting bit 0 of `udbg + 0xc700` and waiting 100 µs. Bit 1 must
already be clear. The kernel polls bit 2 of `udbg + 0xc734` for up to
100 ms, then checks it again 10 µs after seeing lock. Both clock
selectors must still match their initial readings.

The current test also requires the [internal PLL baseline](#internal-phy-pll-lock)
before starting the external PLL. It reserves the channel 1 PHY window
and reads only the internal status word there. See the [paired
measurements](#internal-lock-during-external-pll-startup) below.

Every gate request takes the [shutdown path](https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-zuma-rc-cal.c#74),
including a timeout or failed readback. Before restoring isolation, the
test clears bit 0, waits for the lock indication to clear and compares
all four registers with the original sample. A second clear counts as
a failure even if it succeeds. The host requires the PLL, isolation and
PERST completion messages in order.

Two unattended USB boots of the same image produced identical reports.
The lock bit was set at the end of the poll and still set in the second
read. The table shows the full status word from the second read. The
driver checks bit 2 for lock. Other status bits may vary.

| Register | Before | Locked | After shutdown |
| --- | --- | --- | --- |
| `udbg + 0xc700` | `00010140` | `00010141` | `00010140` |
| `udbg + 0xc734` | `00000000` | `00000a0d` | `00000000` |
| `soc + 0x4000` | `00000000` | `00000000` | `00000000` |
| `soc + 0x4004` | `00000007` | `00000007` | `00000007` |

Each boot recorded five samples with PERST driven low and 57 with the
original input configuration. All other observed pins stayed at their
original levels. Eight follow-up sets per boot matched all 27 clock
settings and three ELBI registers. Isolation, the encrypted header
digest and USB data transfer checks passed on both boots. The PHY
input clock and PCIe link still need separate tests.

## Channel 1 PHY power controls

Use a fresh USB boot of `wlanPhyTestKernel`. Run the read-only checks
first. The following command **asserts PERST and temporarily bypasses
isolation**. It leaves WL_REG_ON low, the external PLL gated and TCXO
selected. It does not write to the PHY.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-phy-state'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- < tools/shiba-wlan-pcie.sh
```

The driver checks the monitored clock and reset controls, holds UFS
active and claims the channel 1 PHY window. Before each sample it
checks the isolation bypass, the PLL and clock source, and the
physical levels of PERST and WL_REG_ON. It rejects all-ones reads,
disagreement between samples or a final PLL or source change. Require
the PHY state line, the isolation report and the PERST completion in
that order.

Two unattended boots of the same USB image produced identical reports.
The four offsets occur in both the [stock register dump][phy-dump] and
the channel 1 [power-down sequence][phy-down]. Offsets are relative to
`0x13160000`. The last two columns show stock driver writes.

| PHY offset | NixOS readback | Power down | [Clear power-down][phy-clear] |
| --- | --- | --- | --- |
| `0x000c` | `0x00` | `0x0a` | `0x00` |
| `0x0204` | `0x00` | Clear bits 3 and 2, preserve the rest | No write |
| `0x0208` | `0x00` | `0xff` | `0x00` |
| `0x0580` | `0x02` | `0x0a` | `0x02` |

Three words match the values used to clear power-down. Bits 3 and 2 of
`0x0204` are clear, which is consistent with either state. These reads
alone cannot establish whether calibration has run.

On each boot, four of 62 pin samples caught PERST driven low. The
remaining 58 matched its original input state. WL_REG_ON stayed low
in all samples. After isolation and PERST were restored, eight sets of
27 clock and three ELBI readings matched the baseline on each boot.
UFS remained active, the encrypted header digest matched and a 1 MiB
USB echo passed. The controller stayed unbound.

The [stock setup][pll] writes `3` to `phy + 0x032c` before polling
the external PLL and selecting it at `soc + 0x4004`. It [writes zero
after calibration][phy-gate-end]. The [link sequence][phy-link] writes
zero again before releasing PERST. Both calibration writes carry the
same comment about clock ungating. The dump skips this offset.
See the later [input gate readings](#phy-input-gate-across-the-clock-cycle)
for the state inherited by NixOS.

## Internal PHY PLL lock

Use the same `shiba-wlan-phy-state` command on a fresh temporary boot.
Require the final `0a80` field in the PHY state line for this test.
The snapshot tool also accepts the older four-field reports. The
driver reads the entire word twice and rejects any change, including
changes outside the lock bit.

The [stock driver][phy-lock] checks bit 0 at `phy + 0x0a80` after
selecting the external clock, configuring the PHY and releasing the
PMA resets. It separately checks clock and data recovery at
`phy + 0x15c0` bit 4 and offset calibration at `phy + 0x140c` bit 7.
This test keeps TCXO selected, leaves the PMA resets untouched and
holds the endpoint in reset. It samples only the first of those three
status registers. The external PLL has its own lock indication at
`udbg + 0xc734` bit 2.

Two unattended boots of the same USB image each returned
`0a80=00000000` in both samples. The internal PLL therefore reported
no lock in this configuration. The four power controls matched the
table above on both boots. These values give a baseline for testing
clock selection and calibration. They do not establish whether the
internal PLL can lock with the external clock selected.

PERST was driven low in 4 of 62 pin samples on the first boot and
6 of 62 on the second. The remaining samples matched the original
inputs. WL_REG_ON stayed low. On both boots, isolation returned to
its initial state and eight follow-up reads matched all 27 clock
settings and three ELBI controls. The encrypted header digest and
36 boot ranges were unchanged. A 1 MiB USB echo passed on each boot.

[phy-lock]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-zuma-rc-cal.c#520
[phy-dump]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#2681
[phy-down]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-zuma-rc-cal.c#49
[phy-clear]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-zuma-rc-cal.c#162
[phy-gate-end]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-zuma-rc-cal.c#537
[phy-link]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3578

## Internal lock during external PLL startup

Run `shiba-wlan-pll` once on a fresh temporary boot as described
[above](#external-pll-lock-with-the-oscillator-selected). Require
the three `0a80` words on the PLL line, followed by the isolation
and PERST completion messages. Earlier kernels reported only the
external PLL.

The words give the internal status before opening the external gate,
while the external PLL reports lock, and after the original gate and
clock state are restored. Each word represents two identical samples.
Before each read the kernel checks PERST, WL_REG_ON and the isolation
bypass. After each read it checks the gate, external lock and both
selectors. Starting the cycle requires a zero internal status word.
The final word must match it. Either lock state is valid in the middle.

Two unattended boots produced identical reports with TCXO selected.
All 12 internal status reads returned zero, including four with the
external lock bit set. The external status shown here is the second
read after startup.

| Register | Before | External PLL locked | After |
| --- | --- | --- | --- |
| External status at `udbg + 0xc734` | `00000000` | `00000a0d` | `00000000` |
| Internal status at `phy + 0x0a80` | `00000000` | `00000000` | `00000000` |

Starting the external PLL alone produced no internal lock in this
configuration. The PHY still had its original input selection and
the test did not run calibration. Each boot recorded five PERST
output-low samples and 57 input samples. WL_REG_ON stayed low.
All eight follow-up checks per boot matched the original 27 clock
settings and three ELBI controls. The header digest and 36 boot ranges
were unchanged, and each boot passed a 1 MiB USB echo.

## Clock selection and shutdown

One temporary USB boot of the [stock observer](#stock-clock-observer)
on GrapheneOS A build `2026121001` captured six complete PCIe clock
cycles during startup, without a manual Wi-Fi toggle. All 128 event
numbers were present. Event 0 was a gate-off write during probe.
The six cycles occupied events 1–21, 22–43, 44–64, 65–85, 86–106
and 107–127. Capture stopped at capacity.

The table shows actual 32-bit SOC readbacks. Each pair is the level
clock at `0x4000` followed by the PHY source at `0x4004`.

| Point in the stock sequence | First cycle | Each of the next five |
| --- | --- | --- |
| Before [level clock startup][level-start] | `0x00 / 0x07` | `0x14 / 0x33` |
| After writing `0x15` | `0x15 / 0x07` | `0x15 / 0x33` |
| After [clearing source bit 2][pll] | `0x15 / 0x03` | `0x15 / 0x33` |
| After setting source bits 5:4 | `0x15 / 0x33` | `0x15 / 0x33` |
| Immediately before shutdown's level write | `0x15 / 0x33` | `0x15 / 0x33` |
| After [clearing level bits 1:0][level] | `0x14 / 0x33` | `0x14 / 0x33` |

All six cycles included the external PLL enable, a write of `3` to
PHY `0x032c`, and external lock before either source write. After the
source writes the stock polls saw internal lock change from 0 to 1,
clock recovery asserted and offset calibration change from 0 to 1.
Each cycle then had two writes of zero to PHY `0x032c`, the level
clock shutdown write and an external PLL gate-off write.

The five subsequent startups confirm that the two SOC words retained
their shutdown values across those gate-off intervals. The PHY source
can remain selected for the external PLL while that PLL is gated.
An idle channel after calibration therefore differs from the initial
boot state. These observations do not establish which calibration
writes are essential or whether the PHY input gate can be read safely.

After a warm restart into the regular NixOS USB image and another
into the temporary PHY image, both `shiba-wlan-phy` samples matched
the original boot state. The level and source read `0x00 / 0x07`,
the external gate read `0x00010140` and external status was zero.
The probe held PERST low with WL_REG_ON low and briefly removed
isolation without writing either selector. All eight follow-up
checks matched the 27 clock settings and three ELBI controls. The
encrypted header digest and all 36 boot ranges were unchanged.

The stock trace contains no write restoring `0x00 / 0x07`. The
reboot test leaves open when the reset happened and how to restore
the original pair on a running system.

[level-start]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3879

## Stock clock observer

The [clock observer](../tests/wlan-reference/clock-observer.c) runs in
a temporary Android common kernel with the installed vendor drivers.
It is separate from the NixOS kernel. The following commands run the
host model and generate a private overlay. Set `ack` to the Android
common checkout at `514632557abd`.

```sh
python3 -B tests/wlan-reference/test-clock.py
overlay=$(mktemp -d)
mkdir -p "$overlay/lib"
python3 -B tests/wlan-reference/overlay.py < "${ack:?}/lib/devres.c" > "$overlay/lib/devres.c"
cp tests/wlan-reference/clock-observer.[ch] "$overlay/lib/"
cat "$ack/lib/Makefile" > "$overlay/lib/Makefile"
printf '\nobj-y += clock-observer.o\n' >> "$overlay/lib/Makefile"
```

Use a matching source tree without earlier observers. In particular,
check `drivers/scsi/Makefile` against the matching release. An old
object can still link even when all four files above are correct.
Check the final symbol map for the expected clock observer and the
absence of other diagnostic initializers before packing.

Build with these four files overlaid on the matching tree and
`CONFIG_TRACE_MMIO_ACCESS=y` in the reference configuration. Compile
the observer separately so its trace headers do not change the
symbol versions exported from `lib/devres.c`. Keep the matching
kernel configuration, module interfaces, signature enforcement and
installed ramdisks. Use a temporary USB boot with the matching
GrapheneOS A build. Android mounts its normal storage during this boot.

The observer follows the driver's managed mappings for
`13120000.pcie` by base and size and drops them on unmap. Only
32-bit accesses to the offsets below produce records. The observer
reads both selectors immediately before and after each matching
SOC write. The observer disables MMIO tracing for its own reads to
prevent recursion.

Each numbered `shiba-clk` line gives a sequence number, operation,
offset, value and two readback fields. The default observer uses
the following format.

| Operation | Meaning |
| --- | --- |
| B, A | Before and after a write to SOC `0x4000` or `0x4004`. Value is the requested write. Level and source are both read back at each point. |
| W | Driver write to UDBG `0xc700` or PHY `0x032c`. The observer never reads the input gate. |
| R | Driver poll result masked to UDBG `0xc734` bit 2 or PHY `0x0a80` bit 0, `0x15c0` bit 4 or `0x140c` bit 7. |

The recorder suppresses consecutive identical poll results. It
buffers up to 128 events and prints from a worker once per second
for up to 600 rounds. Use sequence numbers for ordering. Serial
timestamps reflect delivery and cannot measure lock latency.

For a separate build with input gate readback, append one line to
the overlay before building.

```sh
printf 'CFLAGS_clock-observer.o += -DSHIBA_PHY_GATE_READBACK\n' >> "$overlay/lib/Makefile"
```

Require the `shiba-clk gate readback` marker. This variant replaces
each PHY `032c` W record with a B and A pair. Both records contain
the driver's requested value, a read of `phy + 0x032c` and a zero
placeholder. The observer reads only in the driver's own 32-bit
write callbacks, while the same mapping is live and there is space
in the recorder. As with the SOC samples, readbacks can affect
timing. Discard incomplete pairs and cycles cut short by the limit.

## Level clock with the PHY on the oscillator

Use the [temporary USB profile](#one-channel-1-isolation-cycle) and
complete the read-only checks first. This command **writes the level
clock** at channel 1 SOC `0x4000`. It leaves the PHY source at
`0x4004` untouched and never maps the PHY input gate.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-level'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- < tools/shiba-wlan-pcie.sh
```

The kernel requires a zero level word before it starts. It applies
the stock startup value `0x15`, checks it, then applies the stock
shutdown value `0x14`. Cleanup clears only the bits that the startup
write could have set. Each step requires two matching samples with
PERST low, WL_REG_ON a low input, the isolation bypass active, the
external PLL gated, its status zero and the PHY source still `0x07`.

Once the first write is issued, cleanup runs even on a failed readback.
It checks the bypass before touching the level word and allows one
retry. A retry always fails the trial, even if recovery succeeds. A
missing confirmation of clock restoration requires a fresh boot and
baseline check. Isolation and PERST restoration are attempted separately.
Require the level report followed by isolation and PERST completion.

The host test runs the driver code with each of the 41 MMIO reads
individually returning all ones. It also covers 18 other failure
cases, including a dropped startup write, a stuck level word, a
changed source, loss of PMU access and a changed enable pin.

Two unattended boots of the same USB image produced the following
sequence in both the serial capture and the kernel log.

```text
Level clock 00000015/00000014/00000000 source=00000007
PHY isolated again, pll=00010140 status=00000000 level=00000000 source=00000007
PERST input-low, output-low, input-low verified
```

Both runs returned the level word to zero during the same boot.
The PHY source stayed at `0x07` and external lock stayed clear at
every check. On each run, PERST was driven low for five consecutive
pin samples out of 62. All other samples matched the initial input
state. WL_REG_ON stayed low. All five pins were unclaimed afterward.

Across both runs all 16 follow-up sets of 27 clock settings and
three ELBI controls matched. UFS remained active, the encrypted
header digest and 36 boot ranges were unchanged, and each boot
passed a 1 MiB USB echo. These register readings establish that
we can restore the level word with the external PLL gated. They
give no measurement of the clock frequency.

## Level clock and external PLL under reset

Use a fresh boot of the [temporary USB profile](#one-channel-1-isolation-cycle)
and complete the read-only checks. This command **writes both the
level clock and the external PLL gate**. It holds PERST low with
WL_REG_ON a low input. It never writes the PHY source, the PHY
input gate or the PMA resets.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-level-pll'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- < tools/shiba-wlan-pcie.sh
```

The driver sets the level clock to `0x15` and starts the external PLL.
Once the PLL locks, it returns the level clock to `0x14` and checks
that the PLL is still locked. It then closes the PLL gate, waits for
unlock and restores the original level word. The PHY stays on TCXO
throughout. The `0a80` field contains four readings of the internal
PLL, each checked twice.

| Point | Level word | External PLL | Internal status required |
| --- | --- | --- | --- |
| Before startup | `0x00` | Gated | Zero |
| After lock | `0x15` | Locked | Stable |
| After switching the level clock back | `0x14` | Locked | Stable |
| After cleanup | `0x00` | Gated | Zero |

The `status` field reports external status at `0x15`. At `0x14`
the driver checks the lock bit again during both internal samples.
It reports success only after restoring isolation. Require the
separate PERST completion as well.

If startup fails after the PLL request, the driver still attempts
the level switch and gate shutdown. If it cannot confirm PMU access
after a retry, it stops accessing the clock registers, reports the
failure and proceeds to isolation and PERST cleanup. Reboot and
check the baseline before retrying. The host model checks the order
of writes, injects errors at 81 MMIO reads and 13 PMU checks, and
exercises 20 other failure cases.

Two unattended USB boots produced identical reports in the serial
capture and the kernel log.

```text
Level PLL gate=00010141 status=00000a0d source=00000007 level=00000015/00000014/00000000 0a80=00000000/00000000/00000000/00000000
PHY isolated again, pll=00010140 status=00000000 level=00000000 source=00000007
PERST input-low, output-low, input-low verified
```

The external PLL held lock at both level settings. All 16 internal
status samples were zero, including eight with the external PLL
locked. These two clock controls alone produced no internal lock
while TCXO was selected. The [stock calibration path][phy-lock] also
sets the PHY input gate, switches sources, programs the PHY and
releases the PMA resets before checking for lock. This trial cannot
distinguish which of those steps are necessary.

Independent pinctrl polling caught PERST driven low for five of 62
samples on the first boot and six of 62 on the second. WL_REG_ON
remained a low input. All five pins returned to the original unclaimed
state. The 16 subsequent sets of 27 clock and three ELBI readings
matched the baseline. Both boots passed a 1 MiB USB echo and retained
the same encrypted header digest, slot flags and 36 boot ranges.

## PHY input gate across the clock cycle

An initial pair of reads at `phy + 0x032c` returned **`0x04`**
with the external PLL locked, the level word at `0x15` and the
PHY still on TCXO. That ruled out the proposed zero baseline.
The stock driver writes `3` and `0`. Both write values have bit 2
clear, so we measured the readbacks separately in the
[stock driver](#stock-input-gate-readback).

Use the [temporary USB kernel](#one-channel-1-isolation-cycle) and
complete the [read-only checks](#read-only-check) first. Run the
following **once on a fresh boot**. It drives PERST low, temporarily
removes isolation and runs the [joint clock test](#level-clock-and-external-pll-under-reset).
WL_REG_ON stays a low input. It leaves the PHY input gate, source
selector, calibration registers and PMA resets untouched.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-input'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- < tools/shiba-wlan-pcie.sh
```

Each `032c` field corresponds to the same position in the joint
test's `0a80` report. Each represents two equal reads. The driver
rejects all ones or a change within a pair and still attempts
cleanup. Require the joint clock, isolation and PERST completions
in order. The host model covers instability at all four points,
89 register read errors and 13 PMU failures.

Two unattended USB boots of the same image produced matching serial
and kernel reports. The level and external PLL fields matched the
joint test.

```text
PHY input 032c=00000004/00000004/00000004/00000004
Level PLL gate=00010141 status=00000a0d source=00000007 level=00000015/00000014/00000000 0a80=00000000/00000000/00000000/00000000
```

All 16 input gate samples read `0x04`, including those before the
level switch and after shutdown. All 16 internal status samples
were zero. Bit 2 therefore remained set at all four checkpoints
with TCXO selected. These samples cannot establish its value during
the transitions.

Independent pinctrl polling caught PERST low as an output in five
of 62 samples on the first boot and six of 62 on the second.
All five pins returned to baseline. Each boot passed eight repeat
checks of 27 clock settings and three ELBI controls, a direct
encrypted header check, two readbacks of the 36 boot ranges and
a 1 MiB USB echo.

## Stock input gate readback

One temporary USB boot on GrapheneOS A build `2026121001` used
the [clock observer](#stock-clock-observer) with gate readback.
All 128 records arrived in sequence. Event 0 closed the external
PLL gate. Five complete cycles occupied events 1–24, 25–48, 49–72,
73–96 and 97–120. We excluded the last seven events because capture
ended during startup.

Each complete cycle contained the same three pairs of gate samples.
The middle column shows the word passed to the stock write routine.

| Point in cycle | Word written to PHY `0x032c` | Read before → after |
| --- | --- | --- |
| [Before external lock check][pll] | `0x03` | `0x04 → 0x07` |
| [After lock and calibration][phy-gate-end] | `0x00` | `0x07 → 0x04` |
| [Before releasing PERST][phy-link] | `0x00` | `0x04 → 0x04` |

All five cycles reported external lock, source selection, internal
lock, clock recovery and offset calibration before the first zero
write. The first cycle started with TCXO selected. The other four
started with the external source selected.

Bit 2 read as one in all 30 samples. The low two bits followed the
writes. This does not establish whether bit 2 is read-only, what
it represents, or whether writing a one to it would be safe.
Use the stock write values and check the complete readbacks
separately. In particular, avoid writing back a saved `0x04` or
expecting a zero readback after writing zero.

## Gate and source tests under reset

The [temporary USB kernel](#one-channel-1-isolation-cycle) has two
separate one-shot controls. Run the [read-only checks](#read-only-check)
first. Use a fresh boot for each action. The controls share a single
attempt, including on error. Both keep PERST low and WL_REG_ON a low
input. They do not touch endpoint power, PMA resets, calibration or
link training.

First test the gate with the PHY still on the oscillator.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-gate'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- < tools/shiba-wlan-pcie.sh
```

The driver requires the same gate value of `0x04` before startup
and after external lock. It also requires the internal status word
to be zero at both points. It writes `3` to PHY `0x032c`, checks
for `0x07`, writes `0` and checks for `0x04`. It uses the
[stock write values](#stock-input-gate-readback) but waits for
external lock before opening the gate.

Only after confirming restoration, reboot into the same temporary
image and repeat the read-only checks. Use the other control to
test source selection during the gate cycle.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-source'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- < tools/shiba-wlan-pcie.sh
```

With the gate open and the external PLL locked, this action changes
SOC `0x4004` from `0x07` through `0x03` to `0x33`, matching the
[first stock startup](#clock-selection-and-shutdown). The return
through `0x03` to `0x07` is specific to this test. The stock driver
leaves the external source selected at shutdown.

The driver reverses only known selector states and requires TCXO
before closing the input gate. It allows one cleanup retry and
reports any retry as a failed trial. If it cannot verify restoration,
it skips upstream clock shutdown and proceeds to isolation and PERST
cleanup. Reboot and check the baseline before further tests.

In a successful `PHY gate` report, `open`, `selected` and `restored`
are paired reads of internal PLL status at PHY `0x0a80`. The
`selected` field appears only in the source test. Require the
[four gate samples](#phy-input-gate-across-the-clock-cycle), joint
clock report, isolation confirmation and PERST confirmation in order.

The first USB boot tested the gate alone. Two further boots of the
same image tested source selection. Serial and kernel logs agreed.
The first line below is from the gate test. Both source tests
produced the second line.

```text
PHY gate 032c=04/07/04 source=07 open=00000000 restored=00000000
PHY gate 032c=04/07/04 source=07/03/33/03/07 open=00000000 selected=00000000 restored=00000000
```

The gate readbacks matched the stock cycles. The external PLL
reported lock on each boot. All 40 reads of internal status were
zero, including the four taken with the external source selected.
These brief checks leave PMA reset and calibration untouched.
They do not establish whether the PHY can lock after initialization.

Independent pinctrl polling saw PERST driven low in 6, 8 and 7
consecutive samples out of 62 per boot. WL_REG_ON stayed low.
All 24 follow-up checks matched the original five pins, 27 clock
settings and three ELBI controls. All three boots and the return
to the regular image passed automatic unlock, the encrypted header
check, two readbacks of all 36 boot ranges and a 1 MiB USB echo.

The host model injected 116 register and 15 PMU faults in the gate
test and 131 register and 17 PMU faults in the source test. It also
checked dropped writes, stuck controls and unexpected readbacks.
The image packer requires all twenty-six PHY test triggers in the test
profile and rejects any of them in the regular development image.

## Inherited controller setup

Use the [temporary USB image](#one-channel-1-isolation-cycle) and
complete the [read-only checks](#read-only-check). The additional
file is read-only and independent of the one-shot actions.

```sh
ssh "$pixel" 'cat /sys/kernel/debug/shiba-wlan-setup'
```

The reader repeats the [three ELBI checks](#channel-1-reset-controls)
before each pair of additional register reads. It requires link
training disabled, link-down reset selection zero and soft reset
`0x0f`. Both five-word samples must agree. The existing checks on
controller ownership, active UFS, clocks and PHY isolation still
apply. The [controller reset test](#controller-power-reset-under-perst),
[PMA tests](#channel-1-phy-shutdown-and-calibration),
[capability read](#root-port-capability-pointer),
[Gen3 read](#root-port-gen3-equalization),
[Gen3 cycle](#gen3-setting-and-restoration) and
[ordered settings](#ordered-controller-settings) also check
these five words. The normal ELBI reader and the other one-shot
controls still read only the three original controls.
The packer checks for the additional reader only in the
temporary PHY profile and rejects it in the regular image.

| Channel 1 ELBI | Field | Inherited value | Stock initialization write |
| --- | --- | --- | --- |
| `0x0080` | `device_type` | `00000004` | `4` before soft reset |
| `0x03d8` | `slv_pend_sel_nak` | `00000000` | `1` after PMA reset assertion |

Both unattended USB boots of the same test image returned these
values in all 66 reports. Each boot included one initial report,
16 spaced repeats and 16 more alongside a direct encrypted header
check. All 27 clock settings, three reset controls and five pins
matched the baseline. UFS stayed active at the checkpoints. The
two boots and the return to the regular image passed automatic
unlock, two readbacks of all 36 boot ranges and a 1 MiB USB echo.
The host model rejected errors at all ten register reads, changes
in either setup word and a reset change during the second sample.

The stock [ELBI dump][dump] covers both words through `0x047c`.
The slave pending control differs from the [master pending control][master-pend]
at `0x0474`, set later during link establishment. A zero at boot
does not establish that either control affects internal PLL lock.

## Channel 1 reset and calibration order

The live device tree selects channel 1, one lane and
[`EP_BCM_WIFI`][bcm] (`ep-device-type = 1`). Both optional
de-emphasis properties are absent. The public [Zuma routine][pulse]
and the signed `pcie-exynos-zuma-rc-cal` module in GrapheneOS A
build `2026121001` agree on the following reset order. This is
driver evidence. The initial NixOS setup probe only read the controls.

1. After selecting the external clock, write device type `4`.
   Pulse ELBI `0x03a4` through `0x0f → 0x0d → 0x0f`, waiting
   10 µs after each of the last two writes.
2. Write `1` to ELBI `0x1404`, `0x1408`, `0x1400` in order.
   Write `0` to the same three registers in the same order.
   Set ELBI `0x03d8` to `1` before PHY and PCS programming.
3. [Release PMA reset][release-pma] by writing `1` to `0x1404`,
   waiting 10 µs, then writing `1` to `0x1408` and `0x1400`.
4. Poll PHY `0x0a80` bit 0, `0x15c0` bit 4 and `0x140c` bit 7
   for PLL lock, clock recovery and offset calibration respectively.
   The [public channel 1 code][l2-gating] then sets bits 9 and 8 at
   UDBG `0xc710` for external PLL gating on entry to L2. It closes the
   PHY input gate and writes `1` to ELBI `0x1078`.

The stock trace filter omitted `0xc710`. The public source identifies
the operation, but the trace cannot establish the inherited value or
whether the installed driver changed it. The basic NixOS calibration test
[samples both settings](#settings-around-reset-and-calibration) without
writing either register.

Running the channel 1 branch of the public routine against host
memory with these board settings and successful simulated polls
produced 73 PHY writes to 70 locations and 10 PCS writes between
steps 2 and 3. Preserve the order. PHY `0x0514` changes from
`0x59` to `0x5b`, `0x0644` from `0x22` to `0x23`, and `0x0688`
receives `3` twice. The [Broadcom path][bcm-settings] also reads
PHY `0x1350` to set bit 0 while preserving the other bits.

The three ELBI PMA reset offsets lie outside the stock dump.
The stock driver's [read of PHY `0x1408`][phy-debug] accesses
a different register window. Neither establishes safe readback
for ELBI `0x1408`.

[dump]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#2668
[master-pend]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3609
[bcm]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/include/dt-bindings/pci/pci.h#16
[release-pma]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-zuma-rc-cal.c#514
[bcm-settings]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-zuma-rc-cal.c#451
[phy-debug]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3729

## Passive reset observer

Use the [stock clock observer](#stock-clock-observer) with a fresh
overlay. Append the following line to the overlay Makefile. This
mode excludes gate readback. Keep the unmodified stock SCSI Makefile
and check the built image for unrelated diagnostic initializers.

```sh
printf 'CFLAGS_clock-observer.o += -DSHIBA_ELBI_TRACE\n' >> "$overlay/lib/Makefile"
```

Require the `shiba-clk passive ELBI` marker and five distinct mappings.
The observer subscribes only to completed 32-bit reads and writes.
It makes no MMIO accesses of its own. It watches the Wi-Fi controller's
managed mappings, including ELBI at `0x13120000` and PCS at `0x13140000`.
An offset has meaning only within its register window.

| Record | Window and offsets (hex) | Captured data |
| --- | --- | --- |
| W, R | ELBI `0054`, `0080`, `03a0`, `03a4`, `03d8`, `1078`, `1400`, `1404`, `1408` | Driver write or read value |
| W | SOC `4000`, `4004`, UDBG `c700`, `c800`, PHY `032c` | Driver write value |
| R | UDBG `c734`, PHY `0a80`, `15c0`, `140c` | Same masked polls as the clock observer |
| P | Other aligned PHY writes | Offset only |
| C | Aligned PCS writes | Offset only |

W and R records leave the last two fields zero. P and C records
end after the offset. Preserve duplicate writes. Only successive
identical lock and calibration polls are coalesced. The worker emits
up to 32 events per round from a 512-event buffer. Check sequence
numbers before comparing cycles. A write event confirms what the
driver requested. It cannot confirm a register's resulting state.

The [trace checker](../tests/wlan-reference/reset_trace.py) accepts a
private serial log with one complete passive capture. It compares the
recorded operations to the [one-lane Broadcom sequence](#channel-1-reset-and-calibration-order).
It checks the probe, three complete cycles and the prefix at the end
of the buffer. A first poll may already have the requested bit set.
The checker prints only event ranges and diagnostics.

```sh
python3 -B tests/wlan-reference/reset_trace.py < "$private_serial_log"
```

## Stock reset and shutdown results

One USB boot of the temporary Android kernel with the signed drivers
from GrapheneOS A build `2026121001` captured all 512 events in order
during startup. The first 11 events were PHY power-down writes
followed by external PLL gating. No manual Wi-Fi toggle was needed.

| Cycle | Full event range | Slave NAK write | PHY and PCS writes | PMA release | Shutdown through PLL gate |
| --- | --- | --- | --- | --- | --- |
| 1 | 11–152 | 38 | 39–121 | 122–124 | 137–152 |
| 2 | 153–294 | 180 | 181–263 | 264–266 | 279–294 |
| 3 | 295–437 | 322 | 323–405 | 406–408 | 422–437 |

All three starts wrote device type `4`, pulsed ELBI `0x03a4` through
`0x0f → 0x0d → 0x0f` and wrote the three PMA reset controls in the
expected order, first with `1` then with `0`. Each slave NAK write
of `1` preceded exactly 73 PHY writes and 10 PCS writes. Every offset,
including the repeated offsets, matched the host model. Events 438–511
matched the beginning of a fourth cycle through its first 46 PHY writes.
The observer captured no calibration data values or delay measurements.

After each PMA release, internal PLL lock and offset calibration
each changed from clear to set. The first clock recovery poll
already saw bit 4 set in cycles 1 and 2. Cycle 3 needed a second
poll. Each cycle then closed the PHY input gate, wrote `1` to ELBI
`0x1078`, wrote `0x421` to UDBG `0xc800` and closed the gate again.
After setting link-down reset selection to `2`, the driver wrote
`1` to ELBI `0x1078` again and enabled link training.

In all three [shutdowns][power-reset], the driver wrote `0x14` to
the level clock and disabled link training. It read `0x0f` from
ELBI `0x03a4` and wrote `0x0d` then `0x0f`. Ten more PHY writes
matched the [channel 1 power-down order][powerdown-writes] before
the final write of `0x00010140` to UDBG `0xc700`.

Those three soft-reset reads were the only observed ELBI reads
at the selected offsets. The driver issued no further PMA reset,
device type or slave NAK writes during these shutdowns. The effect
of the soft reset on those controls cannot be inferred from the stock
trace. It provides no evidence that reading the PMA reset registers
is safe. GrapheneOS returned to the regular NixOS USB image with
unchanged slot flags, boot ranges and encrypted header digest.

[power-reset]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#4053
[powerdown-writes]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-zuma-rc-cal.c#49

## Controller power reset under PERST

Use a fresh [PHY test boot](#one-channel-1-isolation-cycle). Run the
[read-only checks](#read-only-check) and compare both
[setup words](#inherited-controller-setup) before using the trigger.
It shares one attempt per boot with the PERST and PHY tests.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-reset'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" 'cd /sys/kernel/debug && cat shiba-wlan-clocks shiba-wlan-elbi shiba-wlan-setup'
ssh "$pixel" sh -s -- < tools/shiba-wlan-pcie.sh
```

The action holds PERST low with WL_REG_ON a low input. It reserves
the channel 1 ELBI window before changing isolation and repeats the
[external source sequence](#gate-and-source-tests-under-reset).
With the external PLL selected, it checks all five ELBI words twice,
then rechecks both GPIOs, PHY access, the input gate and PLLs.
The inherited device type already matches the stock write of `4`.

The only ELBI writes are to `0x03a4`. The driver issues `0x0f`,
`0x0d`, waits 10 µs, issues `0x0f` and waits another 10 µs.
It skips reads during assertion, so the log distinguishes the
commands from the release readback. A release readback of `0x0d`
allows one more release write and fails the trial even if the retry
succeeds. An unexpected value fails without another write.
The driver checks the five words twice more after release, checks
the clocks and reverses the source selection and gate sequence.
Require both the `PHY reset gate` and `ELBI 03a4` lines, followed
by confirmation of isolation and PERST restoration. After a failure,
reboot and check the baseline before further tests.

The host model covers 176 register read errors, 25 PMU errors and
18 targeted cases including loss of lock, changed radio state, a
dropped release write, stuck reset and a changed pending setting.

### NixOS reset results

Two fresh USB boots of the same image produced identical reports.
UART matched the seven kernel records on each boot. The two lines
specific to the reset test were

```text
PHY reset gate 032c=04/07/04 source=07/03/33/03/07 open=00000000 selected=00000000 restored=00000000
ELBI 03a4 writes=0f/0d/0f released=0f setup=04/00 0a80=00000000
```

The external PLL reported lock (`0x00000a0d`). The internal PLL
status stayed zero before and after the pulse. Device type was
still `4` and the slave pending setting was still `0`. The pulse
alone did not produce the `1` that stock explicitly writes later.
These checks establish the state after release. They cannot show
whether the controller latched `0x0d` or what happened inside the
PMA. The test left the three PMA reset controls untouched.

Pinctrl sampling caught PERST driven low in 7 and 8 consecutive
samples respectively out of 62 per boot. WL_REG_ON stayed low.
On both boots the five pins returned to their original states, and
each of eight follow-up checks matched all 27 clock settings and
five ELBI words. Both boots passed automatic unlock, the direct
encrypted header check, two readbacks of all 36 boot ranges and
a 1 MiB USB echo. Neither boot reported a kernel fault. The regular
image returned with its original clock and ELBI reports, no PHY test
controls, unchanged boot ranges and slot flags, and working USB SSH.

## Channel 1 PHY shutdown and calibration

The shutdown diagnostic checks the external clocks and isolation
at PMU `0xc1`. It can check the analog registers only if the PMU
stays at `0x01`. A successful clock check leaves the final analog
state unknown.
Plan a clean restart to the regular image immediately after collecting
the result. Check [shutdown and recovery](#clock-and-isolation-recovery)
on the handset before testing calibration.

The PMA actions use the [temporary PHY image](#one-channel-1-isolation-cycle).
Boot it afresh for each action and run the [read-only checks](#read-only-check)
and [controller setup check](#inherited-controller-setup). Keep the
radio disabled, PERST asserted and the controller unbound throughout
the register sequence. All of them leave link training disabled and
skip firmware loading. They share the same single attempt as the earlier
tests, including on failure.

First test shutdown alone. This path leaves the PMA reset outputs,
calibration table and PCS window untouched.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-pma-down'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- < tools/shiba-wlan-pcie.sh
```

Each action includes the [controller pulse](#controller-power-reset-under-perst)
and requires two matching reads of the four [power controls](#channel-1-phy-power-controls)
and the internal PLL status. The driver restores the source to TCXO,
closes the PHY input and selects the oscillator for the level clock
before the ten channel 1 [power-down writes][powerdown-writes].
This action leaves link training disabled, so it omits
the stock link teardown.

After the final write, the driver waits 50–100 µs and checks PMU
`0x3ec8` before accessing the PHY again. A read error or a value other
than the measured active word `0x01` triggers a second PMU read after
1–1.5 ms. If the second read also fails or differs from `0x01`,
the driver stops controller and PHY access. Cleanup restores isolation
and releases PERST.

All PMA actions permit a request clear at UDBG `0xc700` in this path.
Both PMU reads must have succeeded with exactly `0xc1`, the value
[observed during stock probe](#stock-pmu-results). The source, PHY
input, pending control, level clock and power-down sequence must all
have passed without a retry. The driver checks that PERST is still
an output low and WL_REG_ON an input low before reading the gate.

Only an exact `0x10141` permits the write. The driver clears bit 0,
reads the same register to flush the write and waits 10 µs. Only an
exact `0x10140` readback permits further checks. An unexpected initial
word gives `clear skipped` and an unexpected readback gives
`unconfirmed`. The driver never retries the write.

After the 10 µs delay, an exact readback allows two ordered samples
separated by a 10–20 µs sleep. The driver stops at the first mismatch.

| Check | Required result |
| --- | --- |
| PMU `0x3ec8` | `0xc1` |
| PERST, WL_REG_ON | Output low, input low |
| UDBG `0xc700` | `0x10140` |
| UDBG `0xc734` | Entire status word zero, including lock bit 2 |
| SOC `0x4000` | `0x14` before restoration, zero afterward |
| SOC `0x4004` | `0x07` |

Only when both samples match does the driver clear the bits it set
at startup with `0x15`. The initial idle check required the original
level to be zero. The driver writes SOC `0x4000` once and takes two
more samples with the same checks and delay. It never retries a failed
restore or reads PHY, PCS or ELBI registers in this path.

At `0xc1`, the access check still returns `-EHOSTDOWN` internally
to prevent further PHY reads. The shutdown action accepts this result
only after both pairs pass. It restores isolation to `0xc0` and checks
the pins before printing the clock and isolation records. The separate
PERST record follows only when the pin has returned to input low.
For shutdown alone, require all three lines in order after the
initial boot snapshot.

```text
PMA clocks pmu=000000c1 gate=00010140 status=00000000 level=00000014/00000000 source=00000007 samples=2+2
PMA down isolation=000000c0 analog=skipped
PERST input-low, output-low, input-low verified
```

A `stopped` report identifies the target level, sample and step.
The target is `0x14` before the write and zero afterward. Ignore
fields after that step. An access error also invalidates the failing
field. On failure the driver prints the sample report before the
earlier gate and PMU results to keep serial output outside the
measurement interval.

If the PHY remains accessible at `0x01`, the driver checks the power
controls, internal PLL, input and source before stopping the external
PLL. This path requires the full analog report. Neither path permits
a second action on the same boot.

On a fresh temporary boot, the separate `shiba-wlan-pma-cal` action
also checks the Broadcom device type, the absence of both
de-emphasis properties and the exact PCS window. It uses the
[public Zuma sequence][pulse] for the single lane. The three ELBI
reset outputs are write-only in this test. Between assertion and
release it sets the slave pending control, issues 72 fixed PHY writes,
sets bit 0 at PHY `0x1350` and issues ten PCS writes. The table
contains controller settings from the GPL driver. No firmware or
individual handset calibration data is needed.

Each poll has a 100 ms limit. The checks cover PLL lock, clock and
data recovery, offset calibration and a second PLL lock observation.
A status poll timeout fails the action and still attempts shutdown.
Only a timeout in the bounded register poll itself allows the driver
to continue through clock cleanup with an error pending. A GPIO or
PMU access timeout does not qualify. If the driver
cannot verify the source and input on either attempt it skips analog
and external PLL shutdown. It attempts to restore the pending control
to zero on both paths. A cleanup retry fails the trial even if it
recovers the setting. Confirm the full ordered report and
compare the isolated clocks, five ELBI words and five pins with the
pre-test readings. These checks cannot prove the reset writes latched
individually or establish a PCIe link.

After checking the same preconditions as for shutdown, run the
calibration action once.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-pma-cal'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" 'cd /sys/kernel/debug && cat shiba-wlan-clocks shiba-wlan-elbi shiba-wlan-setup'
ssh "$pixel" sh -s -- < tools/shiba-wlan-pcie.sh
```

The current image records [three settings pairs](#settings-around-reset-and-calibration)
before the calibration result. At PMU `0xc1`, require the calibration
record before the clock record, then the `PMA cal` isolation and PERST
records. The poll values are hexadecimal masks sampled before
power-down. The pending control must read back zero before the driver
shuts down the PHY.
The final analog state is still unobserved.

```text
PMA calibration pll=1 cdr=10 offset=80 pending=0
PMA clocks pmu=000000c1 gate=00010140 status=00000000 level=00000014/00000000 source=00000007 samples=2+2
PMA cal isolation=000000c0 analog=skipped
PERST input-low, output-low, input-low verified
```

The host model compares the programmed offsets with the
[stock trace](#stock-reset-and-shutdown-results) and checks the fixed
values against a digest derived from the public driver. Shutdown
passed 210 simulated register read errors and 34 PMU errors.
Calibration passed 233 and 51 respectively. Targeted cases cover
missing resources, stalled status bits, loss of PLL lock, dropped
writes to the pending control, an input change after power-down and
loss of access after shutdown. The model checks the gate read,
conditional write, readback and delay at stable `0xc1`. It tests a
dropped write, unexpected control bits, an already clear request and
all-ones reads before and after the write. It forbids the gate read
on changed pin levels, failed or mismatched PMU reads, stable `0x4c1`
and a retry when restoring the pending control. The model checks the
order and delay of all four samples after the clear. It injects an
error and a changed value at each of seven steps in each sample,
56 cases per action.
It also drops the level write and checks that the driver reports the
stale level without retrying. It rejects other PCIe register accesses
after loss of PHY access. Six more tests cover an isolation write
error, a retry, readback drift, either pin changing and a failed
PERST release. The calibration model also forces four different
poll timeouts. All four must return `-ETIMEDOUT` despite successful
clock cleanup. A separate GPIO timeout must prevent the gate access.
The report checker rejects partial and mixed results.

### Settings around reset and calibration

Only the actions that calibrate the PHY map both UDBG
`0xc710` and ELBI `0x1078`.
The first word includes [external PLL gating in L2][l2-gating]. The
second controls [DBI L1 exit][dbi-exit]. The diagnostic reads both
from the existing mappings, with UDBG starting at `0xc700`.

| Position in each three-word report | When the sample is taken |
| --- | --- |
| First | External PLL selected, before the controller reset pulse |
| Second | After release and the controller checks, before PMA programming |
| Third | After the second internal PLL lock check, before clock cleanup |

At each point, the driver reads UDBG then ELBI, waits 10–20 µs and
repeats both reads. Each individual read requires PERST output low,
WL_REG_ON input low and PMU `0x3ec8` at `0x01`. All-ones reads and
disagreement within a pair fail the test. Differences across the
three points are valid observations. A failure in the first two
pairs prevents calibration. A failure in the last pair fails the
test even if shutdown succeeds.

Look for a single `PMA settings` line immediately after the boot
snapshot. Each field contains three slash-separated hexadecimal
words in the order above. The driver defers the line until isolation
is restored and both pins have been checked. The report tool also
recognizes earlier images without this line. Require the line to
use a run as evidence for either setting.

For the basic calibration test, the host model supplies distinct
words at each point and rejects writes to either offset. It changes
the second read of each of the six words in turn. Both late
mismatches also run with the PMU moving
to `0xc1`, so the model checks that clock restoration still runs.

### Changing one setting under reset

Use the [calibration prerequisites](#channel-1-phy-shutdown-and-calibration)
and a fresh temporary USB boot per row. Each file accepts a single
`1` and shares the attempt with every other PHY action. Start with
the first row. Proceed only after the isolated controller, clocks
and pins match their pre-test readings.

| File under `/sys/kernel/debug/` | Change and restore | PHY input | Source |
| --- | --- | --- | --- |
| `shiba-wlan-pma-l2` | UDBG `0xc710` bits 9 and 8 | `0x07` | PLL `0x33` |
| `shiba-wlan-pma-exit` | ELBI `0x1078` bit 0 | `0x04` | TCXO `0x07` |

Both tests require `0x0c00` and zero at all three paired checkpoints
and again immediately before the cycle. The second test uses the
existing NixOS shutdown sequence, which selects TCXO before closing
the input. It leaves the L2 bits clear. Both tests keep PERST low,
WL_REG_ON low and the external PLL running. They check the input,
source, level clock, PLL request and lock, and pending control before
the write, after the changed pair and after restoration.

The driver checks both words twice after each change. Even if the
first pair fails, the driver attempts restoration while the PHY is
active. It writes the original value only when the live word still
matches the target. A retry or an unexpected readback fails the
trial. The error survives the normal shutdown and isolation cleanup.

Require one `PMA cycle` line between the baseline `PMA settings`
and the calibration report. Each register field lists the observed
target followed by the restored value. Check the whole sequence with
`tools/shiba-wlan-pcie.sh` and compare the dmesg and serial records.
The host model checks both shutdown paths and injects a failure at
each of the 33 MMIO reads and 18 PMU checks per cycle. It also tests
unexpected baselines, changes to the other register, dropped writes,
an unexpected target word, a stuck restore and a value that changes
after the initial restore readback.

### Sampling the power gating register

The [stock dump][gating-dump] reads UDBG `0xc800`. During
[link setup][power-gating], the channel 1 driver requests PMU bit
10 and writes `0x421` to this register without first sampling it.
The channel 0 read-modify-write uses a different sequence.

On a fresh temporary boot, run the [same checks as for calibration](#channel-1-phy-shutdown-and-calibration).
Use this action instead of the other one-shot controls.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-pma-gating'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" 'cd /sys/kernel/debug && cat shiba-wlan-clocks shiba-wlan-elbi shiba-wlan-setup'
ssh "$pixel" sh -s -- < tools/shiba-wlan-pcie.sh
```

This action and the [retention test](#one-retained-bit-under-perst)
extend the UDBG mapping from `0xc700–0xc737` through `0xc803`.
This action adds eight reads of `0xc800` to the basic calibration
sequence. It leaves PMU bit 10, UDBG `0xc710` and ELBI `0x1078` alone.
Each read requires PERST output low, WL_REG_ON input low and the
complete PMU word `0x01`. Each pair must agree across a 10–20 µs
delay. An all-ones word fails the test. The four pairs can differ
from one another.

Read the four words in the `PMA gating` line in this order.

| Position | Checkpoint | PHY input | Source |
| --- | --- | --- | --- |
| 1 | Before controller reset | Open | External PLL |
| 2 | After reset, before calibration | Open | External PLL |
| 3 | After final PLL lock check | Open | External PLL |
| 4 | After input closure, before power-down | Closed | TCXO |

A failure in either early pair stops before calibration. A late
failure still allows normal shutdown and fails the action. The
report follows `PMA settings` only after isolation has been restored.
Require the calibration, clock, isolation and PERST completion records.
The host model checks the four positions and injects 42 failures
covering invalid reads, unstable pairs, a radio enable signal and
an unexpected PMU bit 10. Late failures exercise both shutdown paths.

### NixOS shutdown results

The first USB trial closed the input with the external source selected
and deferred restoring TCXO until after analog power-down. Shutdown
returned `-EIO`. The driver could not confirm the source and input
were both back at their initial settings and skipped external PLL
shutdown. The log did not identify the mismatching register. Isolation
and the pins recovered. The regular image booted with all 27 clock
settings and five controller settings unchanged. No calibration ran
on this build.

The second USB trial reused the [reset trial](#nixos-reset-results)
clock order. It verified TCXO and the closed input before analog
power-down and performed no source or input writes afterward. The
controller recheck failed. The subsequent input check included a
PMU access check, so that failure alone could not establish that
the input register changed. The driver again restored isolation
and the pins and skipped external PLL shutdown.

The third trial checked the PMU directly after the power-down writes.
UART and the kernel log agreed on the following readings.

| Point | PMU `0x3ec8` |
| --- | --- |
| Before bypass | `0x000000c0` |
| After setting bit 0 | `0x00000001` |
| After analog power-down | `0x000000c1` |
| After another 1–1.5 ms wait | `0x000000c1` |
| After clearing bit 0 | `0x000000c0` |

Both shutdown reads succeeded. Bits 7 and 6 had changed while bit 0
remained set. Linux wrote only bit 0 of this PMU word. The meaning of
the other two bits is still unknown. The diagnostic returned
`-EHOSTDOWN` (`-112`) because both samples differed from `0x01`.
It issued no subsequent PHY, PCS, ELBI, SOC or UDBG accesses during
the action. The earlier two builds did not record this PMU value,
so their cause remains unconfirmed. The `pmu=000000c0/00000001`
pair on the general error line describes entry and initial bypass.
The separate `PMA shutdown PMU` line supplies the two later samples.

PERST was output-low in 6, 5 and 6 of 62 samples on the three boots.
The remaining samples matched the input baseline. WL_REG_ON stayed
low. None of these tests requested a radio start, calibration, PCIe
link training or firmware. Each test was followed by a clean restart
into the regular development image. All six boots unlocked the
installed root automatically, matched the same 36 boot ranges,
slot flags and encrypted header digest, and passed a 1 MiB USB echo.
Each return boot matched the original pin, clock and controller
readings. Those readings cannot verify the state of the external PLL
before the restart.

### External PLL gate after power-down

A fourth shutdown-only USB boot added the guarded gate read. The
kernel and UART agreed on all seven diagnostic lines, including
these three in order.

```text
PMA shutdown UDBG c700=00010141
PMA shutdown PMU=000000c1/000000c1 errors=0/0
PMA pll=0 cdr=0 offset=0 calibration=0 shutdown=-112
```

Both PMU reads preceded the gate read. The driver logged the PMU pair
afterward. The external PLL request was still set at UDBG `0xc700`
and the remaining bits matched the initial `0x10140`. The diagnostic
returned `-EHOSTDOWN` as intended and restored isolation. It did not
try to clear the request or read lock status. The request bit alone
cannot establish whether the PLL was locked.

PERST was output-low in six consecutive samples out of 62. The other
56 matched the input baseline and WL_REG_ON stayed low. The controller
remained unbound and the trial ran no calibration or link training.
The host then booted the regular paired NixOS image over USB. Its five
pin levels, 27 clock readings, three ELBI words and isolation state
matched the pre-test report. Both boots unlocked automatically,
matched all 36 boot ranges twice and passed a 1 MiB USB echo. Slot
flags and the encrypted header digest were unchanged. The return
boot provides no evidence of lock status before the restart.

### External PLL request clear

On a fifth shutdown-only USB boot the PMU again read `0xc1` twice
before the gate access. The driver read `0x10141` at UDBG `0xc700`,
cleared bit 0 once and read back the full initial value `0x10140`.
UART and the kernel log agreed on all seven diagnostic lines.

```text
PMA shutdown UDBG c700=00010141/00010140 cleared
PMA shutdown PMU=000000c1/000000c1 errors=0/0
PMA pll=0 cdr=0 offset=0 calibration=0 shutdown=-112
```

The `cleared` result applies to the request bit. The driver kept the
`-EHOSTDOWN` exit because the PHY had left the active state. It restored
isolation and released PERST without polling UDBG `0xc734` or restoring
SOC `0x4000`. Both PMU samples preceded the write. This test did not
measure the PMU word after clearing the request.

PERST was output-low for seven consecutive samples out of 62. The other
55 matched the input baseline. WL_REG_ON stayed low. Neither calibration
nor link training ran. The regular USB image returned with the same
five pin levels, isolation state, 27 clock readings and three ELBI
words as before the test. Both boots unlocked automatically, matched
all 36 boot ranges twice and passed a 1 MiB USB echo. Slot flags and
the encrypted header digest were unchanged.

### Clock readback after the clear

On the sixth shutdown-only boot, the external PLL had reported lock
during startup. After the request clear and 10 µs delay the kernel
logged the following result. UART matched all eight diagnostic lines.

```text
PMA after clear pmu=000000c1 gate=00010140 status=00000000 level=00000014 source=00000007 samples=2
```

Both UDBG status samples matched the original zero word. This confirms
that bit 2 no longer indicated lock. The PMU stayed at `0xc1` and the
source was back on TCXO. SOC `0x4000` had started at zero and still
held the stock shutdown value `0x14`. The driver made no further
clock writes and exited with `-EHOSTDOWN` after restoring isolation.
PERST was output-low in seven consecutive samples out of 62 and the
other 55 matched the input baseline. WL_REG_ON stayed low throughout.
The test measured register state only. It did not measure rail power.

### Level restoration after power-down

The seventh shutdown-only USB boot restored the original level word
on the same boot, before isolation and PERST cleanup. The serial and
kernel logs agreed on all eight diagnostic lines.

```text
PMA after clear pmu=000000c1 gate=00010140 status=00000000 level=00000014/00000000 source=00000007 samples=2+2
```

The first two samples confirmed the oscillator level `0x14`. After
one write to SOC `0x4000`, both subsequent samples read zero. Across
all four samples the PMU remained at `0xc1`, the external PLL request
was clear, the lock status was zero and the source was TCXO. Those
last two samples matched all four UDBG and SOC words from before
startup. PERST was output-low in nine consecutive samples out of
62. The remaining 53 matched the input baseline. WL_REG_ON stayed low.

The driver returned `-EHOSTDOWN` and reported `restore=0` for
isolation. It did not read the powered-down analog registers or
measure rail power. The clock result leaves the full PHY shutdown
check open. No calibration, Wi-Fi firmware load or link training ran.

Both clock trials and both returns to the regular NixOS image unlocked
automatically and passed a 1 MiB USB transfer. On each boot, the slot
flags, disk header digests and two readbacks of all 36 boot ranges
matched the baseline. Both return boots had the original isolation
state, five GPIOs, 27 clocks and three ELBI registers. The temporary
PHY controls were absent.

### Clock and isolation recovery

On a fresh USB boot, the shutdown action returned success with the
three [clock and isolation records](#channel-1-phy-shutdown-and-calibration).
UART and the kernel log agreed. With PERST held low, two samples at
level `0x14` and two at zero showed the external PLL gated and lock
status zero. The PMU returned to `0xc0`. The driver skipped the final
analog reads. Neither internal PLL state after shutdown nor rail power
was measured.

PERST was output low in six consecutive samples out of 62. The other
56 matched the input baseline and WL_REG_ON stayed low. The five
pins returned to their original state. All eight follow-up checks
matched the original 27 clocks and five ELBI settings. A 1 MiB USB
echo, automatic unlock and the encrypted header check passed.

### NixOS calibration result

The first calibration attempt on a temporary NixOS USB boot returned
success. UART and the kernel log agreed on all five records, including
the initial isolation report and the [four calibration and cleanup
records](#channel-1-phy-shutdown-and-calibration).

| Measured before power-down | Masked result |
| --- | --- |
| Internal PLL lock at PHY `0x0a80`, bit 0 | `0x01` |
| Clock and data recovery at PHY `0x15c0`, bit 4 | `0x10` |
| Offset calibration at PHY `0x140c`, bit 7 | `0x80` |
| Internal PLL lock at PHY `0x0a80`, bit 0, repeated | `0x01` |

The driver restored ELBI `0x03d8` to zero. After the ten power-down
writes, PMU `0x3ec8` was `0xc1`. The driver verified external PLL
shutdown and restored the level clock to zero, then restored isolation
to `0xc0`. The analog registers were inaccessible to the diagnostic
after power-down. The lock observations in the table apply only to
the running PHY.

PERST was output low in seven consecutive samples out of 62. The
other 55 matched the input baseline. WL_REG_ON stayed low. All five
pins returned to baseline and all eight follow-up checks matched
the 27 clock and five ELBI settings. No PCI devices appeared. The
test left the endpoint disabled and did not start link training,
request firmware or program the radio.

The shutdown and calibration boots each returned to the same
regular development image over USB. All four boots unlocked
automatically, passed the 1 MiB USB echo and preserved the encrypted
header, slot flags and all 36 measured boot ranges. Both return
boots matched the original clock and controller reports with the
temporary PHY controls absent.

### Settings on the Pixel 8

The second calibration boot produced six matching serial and kernel
records. The only addition to the [first calibration](#nixos-calibration-result)
was the settings record.

```text
PMA settings c710=00000c00/00000c00/00000c00 1078=00000000/00000000/00000000 pairs=3
```

| Register | Before reset | After reset | After calibration | Public driver target |
| --- | --- | --- | --- | --- |
| UDBG `0xc710` | `0x0c00` | `0x0c00` | `0x0c00` | `0x0f00` |
| ELBI `0x1078` | `0` | `0` | `0` | `1` |

The last column is calculated from the public driver. At UDBG
`0xc710`, [setting bits 9 and 8][l2-gating] would preserve bits 11
and 10 and change `0x0c00` to `0x0f00`. The driver then closes the
PHY input before [writing 1 to ELBI][dbi-exit]. The NixOS test
wrote neither setting. Both registers were stable at all three
checkpoints. The first checkpoint is already after clock selection,
so these samples cannot establish their values at power-on.

PERST was output low for eight consecutive samples out of 62. The
other 54 matched the input baseline. WL_REG_ON stayed low. Calibration,
clock restoration and isolation passed again. All five pins and each
of eight checks of the 27 clocks and five ELBI settings matched the
first calibration run. This establishes a baseline for a reversible
test. The observations do not establish whether the two changes
are necessary for link training.

Both calibration boots and both returns to the regular USB image
passed automatic unlock and a 1 MiB USB echo. The encrypted header,
slot flags and two readbacks of all 36 boot ranges per boot matched
the baseline. Both returns had the original controller and clock
reports and no temporary PHY triggers.

### Register restoration on the Pixel 8

Two fresh boots of the same temporary image ran [one change each](#changing-one-setting-under-reset).
The baseline matched the previous three checkpoints on both boots.

| Register | Before | Changed | Restored | Other register throughout |
| --- | --- | --- | --- | --- |
| UDBG `0xc710` | `0x0c00` | `0x0f00` | `0x0c00` | ELBI `0x1078` at zero |
| ELBI `0x1078` | `0` | `1` | `0` | UDBG `0xc710` at `0x0c00` |

The first boot kept the PHY input open on the external PLL. The
second boot selected TCXO and closed the input before changing ELBI.
These are the respective extra records in the seven-line reports.

```text
PMA cycle c710=00000f00/00000c00 1078=00000000/00000000 input=07 source=33
PMA cycle c710=00000c00/00000c00 1078=00000001/00000000 input=04 source=07
```

Serial and dmesg agreed on every record. Each run had nine
consecutive PERST output-low observations in 62 independent samples.
The other 53 matched the input baseline and WL_REG_ON stayed low.
After power-down the PMU read `0xc1`, so both runs skipped analog
reads. The external clocks, isolation and pins returned to baseline.
Eight follow-up checks per boot matched all 27 clock settings and
five ELBI controls.

Both trials and the return to the regular paired USB image passed
automatic unlock, the 1 MiB USB echo and two readbacks of all 36
boot ranges. The slot flags and encrypted header were unchanged.
The regular image had no temporary PHY controls.

These tests establish reversible register access under reset.
They leave the interaction of the two settings, actual L2 clock
gating and L1 exit behavior on a live PCIe link untested.

### Power gating on the Pixel 8

All eight [power gating reads](#sampling-the-power-gating-register)
returned `0x421` on a temporary USB boot. Serial and dmesg agreed on
the seven records. The additional line was

```text
PMA gating c800=00000421/00000421/00000421/00000421 pairs=4
```

The word already matched the channel 1 [link setup value][power-gating]
before the reset pulse. It remained the same after reset, after
calibration and after switching back to TCXO and closing the input.
PMU `0x3ec8` read `0x01` immediately before each read. UDBG `0xc710`
and ELBI `0x1078` retained their earlier baselines.

The other six records matched the [basic calibration](#settings-on-the-pixel-8).
Nine consecutive pin samples showed PERST output low and the other 53
matched the input baseline. WL_REG_ON stayed low. All eight follow-up
checks of the isolated clocks and ELBI controls matched. The driver
skipped analog reads at PMU `0xc1`.

The temporary image and the return to regular NixOS each passed
automatic unlock, the 1 MiB USB echo and two readbacks of all 36
boot ranges. The slot flags and encrypted header matched. The
regular image exposed none of the temporary PHY controls.

This gives a baseline for skipping the `0xc800` write on this boot
path when the word matches. A [later test](#udbg-across-the-bit-10-request)
also checked it with PMU bit 10 set. Equal readback alone cannot
establish that power gating works.

## Stock PMU observer

Use the [stock clock observer](#stock-clock-observer) overlay with
only this additional Makefile line.

```sh
printf 'CFLAGS_clock-observer.o += -DSHIBA_PMU_TRACE\n' >> "$overlay/lib/Makefile"
```

The observer checks the Shiba root and the PMU phandle of
`/pcie@13120000`. All four device trees in the matching vendor kernel
boot image use `samsung,gs101-pmu` for the PMU at `0x15460000`.
NixOS [changes that compatible](https://git.4ray.co/jean/linux-shiba/src/commit/eb26ddbf8a6f45f3ad11b70576d586e273f1f072/drivers/soc/samsung/shiba-usb-handoff.c#L433)
to `google,zuma-pmu` during handoff. The first Android trial checked
for the NixOS name and reported only three mappings. Require both
`shiba-clk armed` and `shiba-clk pmu 3ec8` before interpreting a trace.

The observer maps only the 32-bit PMU word at `0x15463ec8`. It reads
that word after selected accesses by the stock driver. It performs no
writes and does not read the PCIe windows itself. A PMU sample describes
the instant of the callback. It cannot tell when a status bit first
changed or confirm that a posted write reached the analog block.

Each numbered record gives the operation, register offset, driver
value, PMU word and a reserved zero. The callbacks keep SOC clock
accesses at `0x4000` and `0x4004`, UDBG accesses at `0xc700` and
`0xc800`, PHY input at `0x032c` and the four masked lock and calibration
polls. The PHY read at `0x0204` and write at `0x000c` carry zero in
the driver value field to mark the operation without recording the
data. Consecutive identical polls share one record. The PMU mapping
is released after unregistering and synchronizing the tracepoints.

Run the [PMU checker](../tests/wlan-reference/pmu_trace.py) on a
complete private capture. It checks register order and driver values,
allows variable lock polling, and prints the first PMU sample and
each change, including any in the last partial cycle. The checker
reports the measured PMU words without assuming their values.

```sh
python3 -B tests/wlan-reference/pmu_trace.py < "$private_serial_log"
```

## Stock PMU results

The corrected USB image recorded 128 operations on GrapheneOS A.
Events 0–3 cover the initial [power-down sequence][powerdown-writes].
PMU `0x3ec8` read `0x01` at the PHY `0x0204` read and `0xc1` at the
last PHY write, offset `0x000c`. Both the read and the write of UDBG
`0xc700` then showed `0xc1`. The driver read and wrote `0x10140`,
so the external PLL request was already clear.

The first startup wrote `0x15` to SOC `0x4000` and changed UDBG
`0xc700` from `0x10140` to `0x10141` while the PMU still read
`0xc1`. It read `0x01` again at the first PHY input write. The first
sample with bit 10 set was at the write of `0x421` to UDBG `0xc800`,
consistent with the [stock power gating request][power-gating].

The checker found four complete cycles at events 4–32, 33–60, 61–89
and 90–117. All four shutdowns had the same six samples.

| Driver operation | Driver value | PMU `0x3ec8` |
| --- | --- | --- |
| Read SOC `0x4000` | `0x15` | `0x6c1` |
| Write SOC `0x4000` | `0x14` | `0x6c1` |
| Read PHY `0x0204` | Omitted | `0x401` |
| Write PHY `0x000c` | Omitted | `0x4c1` |
| Read UDBG `0xc700` | `0x10141` | `0x4c1` |
| Write UDBG `0xc700` | `0x10140` | `0x4c1` |

Each following startup, including the ten-event tail, showed
`0x4c1` at the level and PLL request writes and `0x401` at the first
PHY input write. The trace does not establish what bits 6, 7 or 9
mean. No shutdown sampled UDBG lock status at `0xc734` after the
request cleared.

The initial shutdown matches the [NixOS PMU readings](#nixos-shutdown-results).
It provides a precedent for reading UDBG `0xc700` at `0xc1`.
The four later shutdowns cleared a running request with bit 10 set.
The [NixOS test](#external-pll-request-clear) verified the request
clear after two PMU samples with bit 10 clear.

### Where to sample isolation

All 128 PMU samples had bit 0 set. Bit 10 was clear through event
24 and set in all 103 samples from event 25 through event 127.
The capture contains no sample with the PHY isolated. The last
recorded operation of each shutdown was the external PLL request
write, which precedes the driver's [conditional isolation call][poweroff-isolation].

On the restored NixOS boot, the inherited `pcie@13120000` node had
`pmu-offset` equal to `0x3ec8`, no `use-phy-isol-en` property and
`use-pcieon-sleep` set to `"false"`. With those properties, the
[public driver defaults][isolation-default] leave dynamic isolation
disabled during ordinary power-off. Separately, when the link is down
the [suspend callback][suspend-isolation] requests isolation. The
[resume callback][resume-isolation] runs the [PHY power-down helper][resume-phydown],
which first requests bypass.

The [noirq observer](#stock-noirq-observer) checks the PMU word
around the channel 1 callbacks. A useful cycle starts with bit 10
set and shows bit 0 clear after isolation. Sampling both sides of
each callback separates changes during the callback from changes
between the suspend and resume passes.

### Stock noirq observer

Use a fresh private overlay for the matching Android common source
at `514632557abd`. Follow the [stock build checks](#stock-clock-observer)
and keep the signed modules and ramdisks unchanged. This build uses
the existing PM tracepoints. Leave `lib/devres.c` unmodified.

```sh
python3 -B tests/wlan-reference/test-isolation.py
overlay=$(mktemp -d)
mkdir -p "$overlay/lib"
cp tests/wlan-reference/isolation-observer.c "$overlay/lib/clock-observer.c"
cat "${ack:?}/lib/Makefile" > "$overlay/lib/Makefile"
printf '\nobj-y += clock-observer.o\n' >> "$overlay/lib/Makefile"
```

Check for `shiba-iso armed 3ec8` over UART. The observer maps four
bytes at PMU offset `0x3ec8` and records up to 32 noirq cycles. It
filters device callbacks by node and device name and samples the
PMU word immediately before and after each callback. It buffers
completed records until the console resumes. Up to four
`shiba-noirq early` markers indicate that the console resumed
before the first complete noirq cycle. This USB diagnostic uses
error priority for the serial reports so a reduced console log
level can still show them. Check the callback result fields for
errors. Keep the UART log private and decode the observer records
locally.

```sh
python3 -B tests/wlan-reference/isolation_trace.py < "$uart"
```

| Sample | When the observer reads the PMU word |
| --- | --- |
| 1 | Before the noirq suspend pass |
| 2, 3 | Before and after the channel 1 suspend callback |
| 4, 5 | After the suspend pass and before the resume pass |
| 6, 7 | Before and after the channel 1 resume callback |
| 8 | After the noirq resume pass |

`errors` gives the two callback results. Missing callbacks have
two `ffffffff` samples and error `-61`. The `mem` counts show entries
and returns at the [machine suspend tracepoints][machine-trace].
The observer does no MMIO there. Equal, nonzero counts establish
that the kernel called the platform suspend operation and it
returned. Check the stock sleep and wake logs separately to
establish firmware residency.

### Channel 1 isolation on the Pixel 8

With Wi-Fi enabled, the stock driver isolated the PHY on suspend
and restored bypass on resume. All 28 complete cycles on the
temporary GrapheneOS boot gave the same eight samples. All 28
fell between the Wi-Fi power-on and shutdown messages. Both
callbacks returned zero and each cycle included one entry and
one return at the machine suspend tracepoints.

| PMU `0x3ec8` checkpoint | Before | After |
| --- | --- | --- |
| Channel 1 suspend callback | `0x4c1` | `0x4c0` |
| Platform interval between the two noirq passes | `0x4c0` | `0x4c0` |
| Channel 1 resume callback | `0x4c0` | `0x4c1` |

The outer samples were both `0x4c1`. Bit 0 changed during each
callback. Bit 10 was set at every checkpoint. The observations
rule out relying on isolation to clear bit 10. They cannot
exclude a transient change between samples or establish that
software can safely clear the bit.

The stock PCI core warned that `dhdpcie_pm_suspend` had not saved
endpoint state. The same warning appeared on an earlier boot
that printed only the observer's startup message. Earlier aborts
without a complete noirq pair do not enter the table.

### Return to NixOS

After a clean Android restart to fastboot and a USB boot of the
regular NixOS image, two reads one second apart gave `0x000000c0`.
The boot message reports only bit 0. To check the whole word,
the host verified the PMU regmap's `range` list and read only
the line for `0x3ec8` in `15460000.system-controller-pmu_regs`.
The measurements leave the interval between the last resume and
the NixOS reads open. Android shutdown, reset and early boot all
fall within it. All 27 clocks, ELBI controls and GPIOs matched the
previous idle readings. Both captures of the 36 boot ranges matched.

The [host PHY tests](../tests/handheld-wlan-phy.py) run the Linux
diagnostic against a simulated PMU. If a request for bypass returns
`0x4c1`, the driver clears only bit 0, reads `0x4c0` and reports
`-EIO` because the original `0xc0` was not restored. Starting with
either `0x4c0` or `0x4c1` returns `-EBUSY` before any PMU update.
None of these tests requests a hardware change to bit 10.

### Stock restart observer

Use a fresh overlay and the [stock build checks](#stock-clock-observer)
with Android common `514632557abd`. Leave the previous observers
out of the build. Compile the reader separately. Including the
device tree and I/O headers directly in `kernel/reboot.c` changed
the symbol CRC for `devm_register_sys_off_handler` in a rejected
build.

```sh
python3 -B tests/wlan-reference/test-shutdown.py
overlay=$(mktemp -d)
mkdir -p "$overlay/kernel"
cp tests/wlan-reference/shutdown-observer.[ch] "$overlay/kernel/"
cat "${ack:?}/kernel/Makefile" > "$overlay/kernel/Makefile"
printf '\nobj-y += shutdown-observer.o\n' >> "$overlay/kernel/Makefile"
python3 -B tests/wlan-reference/shutdown_overlay.py \
  < "${ack:?}/kernel/reboot.c" > "$overlay/kernel/reboot.c"
```

The generator verifies the original file digest and inserts reads
around the [reboot notification chain][reboot-chain] and the
[last kernel shutdown steps][restart-path]. It keeps the existing
restart order and accesses only the channel 1 PMU word. The late
initcall checks the board, node, register offset and PMU mapping.
Only a restart with the `bootloader` argument triggers the remaining
four reads.

| Marker | Checkpoint |
| --- | --- |
| `init` | Late initcall before the stock Wi-Fi power-on |
| `enter` | Before the blocking reboot notifiers |
| `notifiers` | After the notifiers and before device shutdown |
| `devices` | After device shutdown and before restart preparation handlers |
| `syscore` | After syscore shutdown, before the final reboot message |

Keep the raw UART capture private. Run
`python3 -B tests/wlan-reference/shutdown_trace.py < "$uart"`.
The decoder requires a completed Wi-Fi power-on before `enter`
and one power-off sequence between `enter` and `notifiers`. It
also checks that the bootloader restart message follows `syscore`.
The Wi-Fi messages mark driver requests and delays. They do not
measure a supply voltage.

For the first NixOS comparison, use the regular image and the
installed system's pinned SSH key. Run the following before
any PCIe tests.

```sh
ssh "$pixel" perl - < tools/shiba-wlan-pmu.pl
```

The reader requires the Shiba device tree and the expected PMU
range list. It seeks to the last of ten single-register entries
and reads one 15-byte line twice, one second apart. It rejects
unexpected layouts, another register address, short reads and
invalid values. The first result follows early boot and the
start of SSH.

### Pixel 8 restart results

The temporary GrapheneOS kernel saw `0xc0` at its late initcall
before the first Wi-Fi power-on. With Wi-Fi enabled, a clean
restart to the bootloader produced four identical readings.

| Checkpoint | PMU `0x3ec8` | Time since `enter` |
| --- | --- | --- |
| `enter` | `0x4c1` | 0 ms |
| Wi-Fi power-off request | — | 617.6 ms |
| End of the driver's power-off delay | — | 637.1 ms |
| `notifiers` | `0x4c1` | 690.5 ms |
| `devices` | `0x4c1` | 3,163.3 ms |
| `syscore` | `0x4c1` | 3,167.0 ms |
| Kernel restart message | — | 3,171.5 ms |

Times use the kernel log timestamps. The last sample preceded
the restart message by 4.4 ms. The previous warning about
`dhdpcie_pm_suspend` and PCI state appeared again during normal
operation before the restart.

Fastboot loaded the regular NixOS image over USB. The host started
the register check at 33.64 seconds of NixOS uptime on the first
verified installed-system SSH connection. Both reads gave `0xc0`.
The regular kernel had the PCIe snapshot enabled and no PHY test.
Two more reads after the return checks also gave `0xc0`. Both
captures of the 36 boot ranges matched. All 27 clocks, ELBI
controls and pin readings matched the previous NixOS boot.

Together with the [suspend results](#channel-1-isolation-on-the-pixel-8),
this shows why a driver cannot rely on isolation, Wi-Fi power-off
or device shutdown to clear bit 10. The last Android sample still
had bits 10 and 0 set. Both were clear on the following NixOS boot.
The final restart handler, firmware, bootloader and early NixOS
boot all fall inside the unobserved interval. These observations
do not establish a safe software clear or a reset default.

## Link setup constraints

The public driver uses different paths to change two bits in PMU
`0x3ec8`. The [isolation helper](#channel-1-on-the-inherited-device-tree)
has a regmap fallback for bit 0. The [bit 10 request][power-gating]
uses the privileged register helper once and continues without
checking its result. The stock PMU trace showed bit 10 set, but no
corresponding clear was observed. The current NixOS test touches only
bit 0 and requires the complete PMU word to match at each checkpoint.

The [stock probe sequence][dbi-probe] builds the capability
table before adding the port. The table builder starts with a
[direct read][dbi-caps] of the root controller's `PCI_CAPABILITY_LIST`
at DBI offset `0x34`. The later vendor and device ID read follows
[writes to those IDs][dbi-id] during port setup. Those IDs cannot
serve as a baseline for an unconfigured controller.

The [stock DBI helper][dbi] rejects reads during isolation. With the
link down it brackets local configuration reads with clock and RX
electrical idle callbacks. The [Zuma electrical idle callback][rx-idle]
in this revision is empty. The NixOS tests below cover two local
registers with the external PLL gated and at two checkpoints with
the PLL running.

The Linux DesignWare header names offset `0x890` as `GEN3_RELATED_OFF`.
The [stock write][dbi-write] of `0x12000` sets bits 16 and 13
(`GEN3_EQ_DISABLE` and `RXEQ_RGRDLESS_RXTS` in that header) and
clears every other bit in the written word. Compare the complete
word before deciding which fields to change.

## Root port capability pointer

Use a fresh [temporary PHY boot](#one-channel-1-isolation-cycle)
and complete the [read-only checks](#read-only-check) and
[controller setup check](#inherited-controller-setup). The DBI
action shares the single attempt with all other PERST tests.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-dbi-cap'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" 'cd /sys/kernel/debug && cat shiba-wlan-clocks shiba-wlan-elbi shiba-wlan-setup'
ssh "$pixel" sh -s -- < tools/shiba-wlan-pcie.sh
```

The driver keeps PERST asserted and WL_REG_ON low. After the 100 ms
hold it verifies the 27 clock settings and five ELBI controls. It
reserves the complete channel 1 DBI resource at `0x13400000` (size
`0x381000`) and requests a four-byte mapping at `0x13400034`. Only
the temporary isolation bypass changes the PMU. The external PLL
remains gated, the level clock stays at zero and the source stays
on TCXO. There is no controller reset pulse or PHY calibration.

Each of the two samples requires the idle clock values, both low
pins and PMU `0x3ec8` equal to `0x01`. The driver waits 10 µs before
each sample. It rejects an all-ones read or a pointer outside the
four-byte-aligned range `0x40` through `0xfc`. Both full words must
agree, including the upper bytes. A final check covers the pins,
PMU and clock state. The driver never follows the pointer, writes
DBI or accesses endpoint configuration space.

Require the `DBI capability` line after the initial snapshot, followed
by the idle clock and isolation report and the PERST completion.
The host model checks all 256 low-byte values and 37 failure cases,
including resource contention, invalid or unstable words, pin and
clock changes, PMU drift and a failed isolation clear.

### Pixel 8 capability result

The two full reads matched and the low byte was `0x40`. The serial
and kernel reports agreed on all four records.

```text
channel 1 resources verified, PHY isolation enabled
DBI capability 0034=40 samples=2
PHY isolated again, pll=00010140 status=00000000 level=00000000 source=00000007
PERST input-low, output-low, input-low verified
```

Independent pin sampling saw four consecutive PERST output-low
observations and 58 input-low observations. WL_REG_ON stayed low.
All eight follow-up checks of the 27 clock settings and five ELBI
controls matched the pre-test readings. This confirms access to the
root port pointer while the PHY isolation switch is open. No read
was made at `0x40`. The Wi-Fi endpoint remains unenumerated.

The test and return boots passed automatic unlock, a 1 MiB USB echo
and two readbacks of all 36 boot ranges. The slot flags and encrypted
header matched the baseline. The regular paired image booted with the
temporary DBI and PHY controls absent.

## Root port Gen3 equalization

Start a fresh [temporary PHY boot](#one-channel-1-isolation-cycle)
and perform the same [read-only](#read-only-check) and
[controller setup](#inherited-controller-setup) checks. The Gen3
action includes its own capability checks and consumes the single
PERST attempt. Do not run the standalone capability action first.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-dbi-eq'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" 'cd /sys/kernel/debug && cat shiba-wlan-clocks shiba-wlan-elbi shiba-wlan-setup'
ssh "$pixel" sh -s -- < tools/shiba-wlan-pcie.sh
```

The driver reserves the same DBI window and requests two four-byte
mappings at `0x13400034` and `0x13400890` before lifting isolation.
With PERST asserted, WL_REG_ON low and the external PLL gated, each
sample reads `0x34`, `0x890` and `0x34` in that order. Each DBI
access requires both low pins and PMU `0x01`. The first pointer must
match the [measured value](#pixel-8-capability-result) of `0x40`.
All four capability words must agree, including their upper bytes.

The driver checks idle clocks before each sample and after both.
An all-ones Gen3 word or any change between the two readings fails
the test. Zero is a valid observation. The driver restores isolation
before reporting success. Require the Gen3 record between the initial
snapshot and the idle clock report, then the PERST completion.
The host model checks the exact access order, three stable Gen3
values and 60 failure cases, including faults on each guard read.

### Pixel 8 Gen3 result

Both reads returned `0x00002001` before controller reset or PHY
calibration. The four capability checks agreed. The UART and
kernel log recorded the same sequence.

```text
channel 1 resources verified, PHY isolation enabled
DBI Gen3 0890=00002001 samples=2 0034=40 checks=4
PHY isolated again, pll=00010140 status=00000000 level=00000000 source=00000007
PERST input-low, output-low, input-low verified
```

The [stock driver][dbi-write] requests `0x00012000` later, after
calibration and before releasing PERST. Its requested word differs
from this early reading by `0x00010001`. The field names below follow
`GEN3_RELATED_OFF` in `drivers/pci/controller/dwc/pcie-designware.h`.

| Bit | Field | Early NixOS read | Stock write request |
| --- | --- | --- | --- |
| 16 | `GEN3_EQ_DISABLE` | 0 | 1 |
| 13 | `RXEQ_RGRDLESS_RXTS` | 1 | 1 |
| 0 | `GEN3_ZRXDC_NONCOMPL` | 1 | 0 |

Simply ORing the requested bits into the early value would give
`0x00012001`. This trial made no DBI writes. The
[combined test](#gen3-readback-across-calibration) checks whether
the value changes after calibration.

Independent pin sampling recorded five consecutive PERST output-low
samples and 57 input-low samples. WL_REG_ON stayed low. All eight
follow-up sets of 27 clocks and five ELBI controls matched the
baseline. PMU bit 10 stayed clear at the sampled checkpoints.

Both USB boots passed automatic unlock, a 1 MiB echo and two
readbacks of all 36 boot ranges. The slot flags and encrypted
header matched the original boot. The regular paired image came
back with the temporary PHY controls absent.

## Gen3 readback across calibration

On a fresh temporary PHY boot, complete the
[calibration prerequisites](#channel-1-phy-shutdown-and-calibration).
Choose only this action. It includes the idle DBI check and one
channel 1 controller reset, calibration and shutdown cycle.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-pma-eq'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" 'cd /sys/kernel/debug && cat shiba-wlan-clocks shiba-wlan-elbi shiba-wlan-setup'
ssh "$pixel" sh -s -- < tools/shiba-wlan-pcie.sh
```

The driver reserves all six resources before lifting isolation.
It reads local DBI `0x890` twice at each checkpoint below. The
`PMA Gen3` line gives the three words in this order.

| Checkpoint | External PLL | Source | PHY input |
| --- | --- | --- | --- |
| Before changing clocks | Gated | TCXO | Unsampled |
| After calibration and lock checks | Running | PLL | Open |
| Before PHY shutdown | Running | TCXO | Closed |

The idle pair must reproduce [the earlier reading](#pixel-8-gen3-result)
of `0x2001` before the driver changes clocks. The two later pairs may
differ from each other and from the idle value. Each Gen3 read is
bracketed by capability reads. All twelve capability words must match
the initial full word, with the low byte equal to `0x40`. The driver
checks PERST, WL_REG_ON and PMU `0x01` before every DBI access.

For each calibrated pair, the driver checks the external PLL request
and lock, level, source, input and pending control before each sample
and again after the pair. It waits 10–20 µs between samples. Any
read error or disagreement within a pair fails the test. A failed
observation skips the remaining DBI reads and still runs shutdown.
No DBI access occurs after PHY power-down.

Require one `PMA Gen3` record after `PMA settings`, followed by the
complete calibration, shutdown and PERST reports. The host model
uses distinct results for the three checkpoints and checks 195
failure cases. These cover six resource failures, an unexpected
idle word and 94 injected faults on each shutdown path.

### Pixel 8 Gen3 calibration result

All six reads returned `0x2001`. The capability pointer stayed at
`0x40` across the controller reset, PHY calibration and return to
TCXO. UART and the kernel log agreed on all seven records. The
extra record relative to the [basic calibration](#settings-on-the-pixel-8)
was

```text
PMA Gen3 0890=00002001/00002001/00002001 pairs=3 0034=40 checks=12
```

The PLL, CDR and offset checks returned `1`, `0x10` and `0x80`.
The driver restored the pending control, skipped analog accesses
once PMU read `0xc1` and restored isolation to `0xc0`. Independent
pin sampling showed eight consecutive PERST output-low samples and
54 input-low samples. WL_REG_ON stayed low. Eight later sets of
27 clock readings and five ELBI controls matched the baseline.

Both the calibration boot and the return to the regular USB image
passed automatic unlock, a 1 MiB echo and two readbacks of all 36
boot ranges. The slot flags and encrypted header stayed unchanged.
The regular image had no temporary PHY actions.

This gives a same-boot baseline for testing the
[two differing bits](#pixel-8-gen3-result). It does not show what
happens between checkpoints or with PMU bit 10 set. The stock
[link setup sequence][after-config] requests `0x12000` without
checking the return code or reading the word back. NixOS kept DBI
read-only, the radio off and link training disabled.

## Gen3 setting and restoration

Use a fresh temporary PHY boot and complete the
[calibration prerequisites](#channel-1-phy-shutdown-and-calibration).
This action writes the local root port's Gen3 register. Run it only
after confirming the [read-only baseline](#pixel-8-gen3-calibration-result)
on the same hardware. It consumes the shared one-shot attempt.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-pma-eq-cycle'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" 'cd /sys/kernel/debug && cat shiba-wlan-clocks shiba-wlan-elbi shiba-wlan-setup'
ssh "$pixel" sh -s -- < tools/shiba-wlan-pcie.sh
```

The action repeats the three Gen3 pairs and requires `0x2001` at
all three checkpoints. The L2 and L1 controls must read `0x0c00`
and zero respectively before reset, after reset and after calibration.
With TCXO selected, the PHY input closed, the external PLL running
and the radio held off under PERST, it writes the
[stock value][dbi-write] `0x12000` once to DBI `0x890`.
It leaves DBI write permissions and PMU bit 10 unchanged.

The driver reads a guarded pair after the request and another before
restoration, even if the first pair failed. Only bits 16 and 0 may
differ from the original word. If either or both changed, the
driver writes back `0x2001` and verifies a final pair. It skips
the restore write if the word already equals the original and
refuses to overwrite any unrelated bit change. A second cleanup
attempt can recover from a transient failure, but the action still
reports an error. The normal PHY shutdown path runs in either case.

Require the full `PMA settings` baseline, the `PMA Gen3 cycle`
record with 24 matching capability checks, and the calibration,
shutdown and PERST completions. An ignored request, partial change,
unstable read or failed restore cannot pass. On error, inspect
the kernel and serial reports before another boot. In the error
record, `ffffffff` denotes an unconfirmed pair.

The host model exercises 372 faults across the two shutdown paths.
Each path covers eight unexpected baselines, seven write and
restoration failures, all 72 register reads during the cycle,
12 capability mismatches and 29 checks each of PMU, PERST and
WL_REG_ON.

### Pixel 8 Gen3 cycle result

The Pixel accepted both bit changes at DBI `0x890`. Bit 16 went
high, bit 0 went low and bit 13 stayed high. The two target pairs
agreed, and both reads after restoration matched the complete
original word. All 24 capability readings agreed. UART and the
kernel log matched on all seven records.

```text
channel 1 resources verified, PHY isolation enabled
PMA settings c710=00000c00/00000c00/00000c00 1078=00000000/00000000/00000000 pairs=3
PMA Gen3 cycle 0890=00002001/00012000/00002001 0034=40 checks=24
PMA calibration pll=1 cdr=10 offset=80 pending=0
PMA clocks pmu=000000c1 gate=00010140 status=00000000 level=00000014/00000000 source=00000007 samples=2+2
PMA cal isolation=000000c0 analog=skipped
PERST input-low, output-low, input-low verified
```

The other six records matched the [read-only Gen3 trial](#pixel-8-gen3-calibration-result).
Independent polling recorded eight consecutive PERST output-low
samples and 54 input-low samples. WL_REG_ON stayed low. All eight
follow-up sets of 27 clocks and five ELBI controls matched the
baseline. The driver skipped analog reads at PMU `0xc1` and verified
isolation at `0xc0`.

Both USB boots passed automatic unlock, the 1 MiB echo and two
readbacks of all 36 boot ranges. The encrypted header and slot
flags stayed unchanged. The regular paired image returned with
the temporary controls absent.

The local register accepted the stock word with the inherited DBI
permissions and PMU bit 10 clear. This establishes register access
in the tested clock state. Link training and the effect of the
setting on a live endpoint remain untested.

## Ordered controller settings

These two actions share the one-shot limit with the other tests.
Use the [temporary USB image](#one-channel-1-isolation-cycle) and
[read-only checks](#read-only-check) for each boot. Leave the radio
off and PERST asserted throughout each operation. Check the
[individual settings](#register-restoration-on-the-pixel-8) and
[Gen3 cycle](#pixel-8-gen3-cycle-result) first.

On the first boot, check that L2 gating can span the clock change.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-pma-l2-hold'
```

The driver requires three pairs of matching baselines across reset
and calibration. It then checks the clocks, PHY input, pending control
and both settings again before setting [L2 gating][l2-gating]. It reads
both settings twice with the input open and twice after switching back
to TCXO and closing the input. It restores the original L2 word with
the input closed and verifies the pair before shutdown. The test can
also restore a partial latch of bits 9 and 8. A partial latch still
fails the test. A change outside those bits blocks the restore write.

Only after a complete hold report and successful shutdown, boot
the same image again and request the combined test.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-pma-sequence'
```

The second action adds [L1 exit][dbi-exit] after input closure,
then the [Gen3 setting][dbi-write]. It checks the earlier settings
with the Gen3 target in effect and again after Gen3 restoration.
Cleanup proceeds in reverse order, including after a failed readback.
Require the complete baseline, one action report, calibration,
shutdown and PERST records in order. Inspect any error before retrying
on a new boot.

The order of these three settings follows the stock driver.
NixOS still switches the source back to TCXO before closing the
input and leaves PMU bit 10 and DBI permissions alone. Neither
action releases the endpoint or starts link training.

The host model checks both shutdown paths and 418 faults, including
failed source and input transitions, a dropped first restore, stuck
bits, unrelated changes and both partial L2 values.

### Ordered settings on the Pixel 8

The Pixel ran the same USB image twice. On the first boot, L2
gating read back as `0x0f00` with the PHY input both open and closed.
It returned to `0x0c00` with the input closed. L1 exit stayed at zero.

```text
PMA hold c710=00000f00/00000f00/00000c00 1078=00000000/00000000 input=07/04
```

The second boot verified all three settings together. Each row
shows the requested word read back while all three were active and
the value verified during cleanup. The 24 capability checks at DBI
`0x34` matched the original pointer `0x40`.

| Setting | Active | Restored | Restore order |
| --- | --- | --- | --- |
| UDBG `0xc710` | `0x0f00` | `0x0c00` | 3 |
| ELBI `0x1078` | `0x1` | `0x0` | 2 |
| DBI `0x890` | `0x12000` | `0x02001` | 1 |

```text
PMA sequence c710=00000f00/00000c00 1078=00000001/00000000 0890=00012000/00002001 checks=24
```

Both reports matched the [Gen3 cycle](#pixel-8-gen3-cycle-result)
on the other six lines. Serial and the kernel log agreed. Independent
polling saw PERST driven low for 9 and 11 consecutive samples out
of 62 respectively. All other samples matched the original low
input state. WL_REG_ON stayed low. The PHY returned to isolation
at `0xc0`. Eight checks per boot matched the original 27 clocks and
five ELBI controls.

Both test boots passed automatic unlock, a 1 MiB USB echo and
two readbacks of all 36 boot ranges. The encrypted header and
slot flags stayed unchanged. The regular development image passed
the same checks on return with all temporary PHY controls absent.

## Stock endpoint timing

The [power observer](../tests/wlan-reference/power-observer.c) timestamps
completed 32-bit accesses by the signed drivers. It registers only
post-read and post-write callbacks and issues no MMIO accesses.
Use a separate build of the [stock observer](#stock-clock-observer).
Use the same signed-module and image checks and only the matching A
installation. A temporary Android boot mounts Android storage.

```sh
python3 -B tests/wlan-reference/overlay.py --power < "$ack/lib/devres.c" > "$overlay/lib/devres.c"
cp tests/wlan-reference/power-observer.c "$overlay/lib/clock-observer.c"
cp tests/wlan-reference/clock-observer.h "$overlay/lib/"
cat "$ack/lib/Makefile" > "$overlay/lib/Makefile"
printf '\nobj-y += clock-observer.o\n' >> "$overlay/lib/Makefile"
python3 -B tests/wlan-reference/test-power.py
```

The [pin controller][pin-mapping] uses `devm_ioremap` directly.
The overlay follows the lifetime of the 4 KiB mapping at
`0x13040000`. The [Zuma GPH3 bank][pin-bank] starts at offset zero.
The observer keeps fields for pins 0, 1, 4 and 5 only. It masks
the two GPS pins before recording any data. It also follows the
three channel 1 PCIe mappings below and drops each on unmap.

| Window | Recorded offsets in hex | Access |
| --- | --- | --- |
| GPH3 | 0000 mux, 0004 data | Read and write |
| GPH3 | 0008 pull, 000c drive | Write |
| SOC | 4000 level clock | Write |
| PHY | 032c input, 000c final shutdown word | Write, only 0xa at 000c |
| ELBI | 03a4 reset, 1078 L1 exit, 0054 training | Write |

Use the callback timestamps in nanoseconds. Serial output is batched
and may arrive much later. Consecutive identical reads collapse to one.
The worker stops after 90 rounds or 384 records. Check the final
counts, the four mappings and the complete sequence before using
any interval. The [checker](../tests/wlan-reference/power_trace.py)
prints timing and counts only.

```sh
python3 -B tests/wlan-reference/power_trace.py < "$private_serial_log"
```

### Pixel 8 endpoint timing

The 384-record buffer filled after 16 starts and 15 shutdowns.
These counts cover the captured interval only. The stock driver
configured WL_REG_ON as a low output and PERST as a low output
24.943 µs later. Both remained low until the first enable request.

| Interval | First enable | Second enable |
| --- | ---: | ---: |
| WL_REG_ON high to SOC 4000 clock request | 228.967 ms | 213.168 ms |
| WL_REG_ON high to PERST high | 236.380 ms | 220.440 ms |

On the first start the driver selected CLKREQ function 2 at
228.714 ms after WL_REG_ON went high. It left the mux selected
across the first power-off. The DAT read immediately before
each of the 16 PERST releases showed WL_REG_ON high, PERST low
and the CLKREQ bit clear. DAT on a muxed pin does not establish
the time of an electrical transition. The pull and drive words
after setup were `0x100031` and `0x33` after masking.

The first startup recorded the following writes before the clock
request. Each word uses mask `0xff00ff`, with four bits each for
GPH3 pins 0, 1, 4 and 5. The two GPS fields were excluded. Use
the per-pin settings when reproducing this sequence. Writing a
masked word to the entire bank would disturb the other pins.

| Register | Masked writes in order | Pin field |
| --- | --- | --- |
| Mux | `0x10021` four times | CLKREQ function 2 |
| Pull | `0x110031` | CLKREQ 3 |
| Drive | `0x30` then `0x33` | CLKREQ 3 then PERST 3 |
| Pull then drive | `0x100031` then `0x33`, twice | WL_REG_ON pull 0, no further drive change |

The trace records writes only for pull and drive. In particular,
it does not give the drive word before the first write. Compare
against the inherited pin state on each NixOS boot.

The first power-off drove PERST low, stopped link training,
pulsed soft reset and powered down the PHY. WL_REG_ON went low
19.278 ms after PERST and stayed low for 204.316 ms. The signed
Wi-Fi driver logged requested sleeps of 10 ms on power-off and
200 ms on power-on. These are separate from the observed spacing
between requests.

For the next 14 shutdowns WL_REG_ON stayed high. Two additional
PHY power-down writes followed reapplication of the pin state.
Across all starts, the interval from the clock request to PERST
high was 7.144–14.584 ms. The [stock driver][link] then waited
15.660–20.909 ms from PERST high to enabling link training.
These are observed intervals on one handset, including scheduling
delays. They do not establish hardware minimum times.

[pin-mapping]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pinctrl/gs/pinctrl-samsung.c#1142
[pin-bank]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pinctrl/gs/pinctrl-gs.c#281

## Isolated Wi-Fi enable pulse

Only the temporary PHY test kernel has this control. It shares
the single attempt with the other triggers. Start on a fresh boot
with the normal clock, controller and pin reports. Use the stock
Shiba tree and leave the driver for the PCIe root port unbound.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-power'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- < tools/shiba-wlan-pcie.sh
```

Both lines must start as inputs reading low. The GPIO flags in the
stock tree describe inverted polarity, so the test uses physical
levels. Following the [stock order](#pixel-8-endpoint-timing), it
drives WL_REG_ON low, then drives PERST low. It checks both outputs
and the isolated PHY before and after a 100 ms settling interval.
It raises WL_REG_ON and checks both pins and PMU `0x3ec8` immediately
and after each of twenty 10–11 ms waits. Scheduling can extend these
waits. CLKREQ remains an input. The test makes no changes to the PMU,
clocks, PHY or controller.

Shutdown drives WL_REG_ON low even if the high request failed.
After 30 ms it returns the enable pin to input and checks for low
before returning PERST to input. A failed shutdown step gets one
retry and fails the test even if the retry succeeds. If enable
cannot be confirmed low as an input, the driver skips the PERST
direction change. Inspect the pin state on any error. Require the
isolation, enable and PERST messages in order for a successful run.

The host model runs the same GPIO code and injects single failures
at 143 points, including writes that change the pin before reporting
an error. Two persistent failures check the input fallback when the
output cannot be driven low and the reset hold when enable cannot
be returned to input.

### Pixel 8 enable result

The kernel and UART reports matched. All 21 checks while enabled
found PERST driven low, WL_REG_ON driven high and PMU `0x3ec8` at
`0xc0`. Both pins returned to low inputs.

An independent loop read the pinctrl debug file 112 times during
the same test. The table groups consecutive matching samples.

| PERST | WL_REG_ON | CLKREQ input | Samples |
| --- | --- | --- | ---: |
| Input low | Input low | High | 4 |
| Output low | Output low | High | 4 |
| Output low | Output high | High | 1 |
| Output low | Output high | Low | 10 |
| Output low | Output low | High | 2 |
| Input low | Input low | High | 91 |

CLKREQ went low only while enable was high. This is consistent with
the endpoint requesting its reference clock under reset. The pin
stayed in GPIO input mode throughout. Software samples cannot time
the electrical edges or confirm the voltage on a supply rail.
WL_DEV_WAKE read low throughout. All eight later clock and ELBI
checks matched the original state. UFS stayed active and USB passed
a 1 MiB echo. No PCI device appeared. The test never released PERST,
started link training or loaded Wi-Fi firmware.

## CLKREQ selection under reset

The inherited controller has just one pinctrl state, `active`. It
selects five groups including both wake lines and carries power-down
settings. It has no matching state to return those pins to their
inherited values. This USB-only test uses the Samsung provider's
per-pin configuration operations on three claimed lines. It checks
the first three state references against the live device tree and
uses the [observed order](#pixel-8-endpoint-timing) for five changes.

| Line | Field | Before | Selected | Restored |
| --- | --- | ---: | ---: | ---: |
| GPH3-1 CLKREQ | Function | 0 | 2 | 0 |
| GPH3-1 CLKREQ | Pull | 1 | 3 | 1 |
| GPH3-1 CLKREQ | Drive | 0 | 3 | 0 |
| GPH3-0 PERST | Drive | 0 | 3 | 0 |
| GPH3-4 WL_REG_ON | Pull | 1 | 0 | 1 |

Use a fresh PHY test boot after verifying the isolated enable pulse.
The trigger accepts one attempt and shares that limit with every
other write control.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-clkreq'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- < tools/shiba-wlan-pcie.sh
```

CLKREQ must start high and read low after the initial 200 ms enable
interval. The test reads back each change and checks all five fields,
both output levels and PHY isolation immediately and after each of
twelve 10–11 ms waits. It then restores the fields in reverse order
with PERST asserted and the chip still enabled. It checks for a low
GPIO input again before removing power, then a high input after
shutdown. A muxed DAT sample plays no part in these input checks.

The host model checks the write order, partial updates and cleanup
with 698 injected faults. It also drops each of the ten writes in
turn and simulates seven persistent shutdown failures. A failed
field restore leaves the test failed even if its retry succeeds.
Cleanup continues on the other fields and the power-down path.

### Pixel 8 CLKREQ result

The new action on the USB kernel completed with the BCM4398 held in
reset. The kernel log and serial capture agreed.

```text
CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 checks=13 PERST=0 pmu=000000c0
PERST input-low, output-low, input-low verified
```

The driver read CLKREQ high before enabling Wi-Fi, low before
switching to PCIe, low after switching back to GPIO and high after
power-off. All 13 checks during selection found the five target
settings, WL_REG_ON high, PERST low and the PHY isolated.

A separate loop read the pinctrl debug file 102 times. After enable
it saw one high CLKREQ input, ten low inputs, then seven consecutive
samples with function 2 and all four pull and drive fields selected.
The next two samples showed the restored fields and both outputs low.
The loop missed the short interval between mux restoration and
power-off. Only the driver sampled the GPIO level in that interval.
The first three and last 74 samples matched the inherited input
state. WL_DEV_WAKE and the sampled sleep settings stayed unchanged.

All eight follow-up clock and ELBI checks matched. UFS remained
active and a 1 MiB USB transfer matched. The test did not supply a
PCIe reference clock or attempt to train a link.

## Powered clock source test

After the [isolated CLKREQ test](#clkreq-selection-under-reset),
boot a fresh temporary PHY test kernel and repeat the read-only
checks. Use its single attempt for the powered source cycle.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-powered-source'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect powered-source < tools/shiba-wlan-pcie.sh
```

The driver first repeats the enable and pin selection sequence.
With PERST low, WL_REG_ON high and CLKREQ on function 2, it runs
the [clock source cycle](#gate-and-source-tests-under-reset).
Only the powered source, reset, calibration and ordered settings
actions enter the PHY tests with WL_REG_ON high. The powered source
action changes only bit 0 of the channel 1 PMU control.
It leaves bit 10, the shared UFS registers, controller reset,
calibration and link training alone.

The driver checks the direction and level of both outputs and the
five pin settings before opening isolation, at each active PHY check
and after restoring isolation. It switches the source back to TCXO
and closes the PHY input before stopping the external PLL. The test
requires the internal PLL status to stay zero at the checkpoints.
Before restoring the pins it verifies isolation, clock and controller
settings again. On error it still attempts cleanup, including removing
power under reset. Check the full log and restart before another test.

The host GPIO model covers 722 injected failures, ten dropped pin
writes and seven persistent shutdown faults with the controller
call simulated. The controller model runs the actual source cycle
with the three pins already claimed. It checks 80 pin failures,
131 register access failures and 17 PMU failures, as well as an
unexpected internal lock, a dropped source selection and stuck
source and gate controls.

### Pixel 8 powered source result

The Pixel completed the powered source cycle with PERST held low.
All seven kernel records matched the serial capture. The clock
values matched the [unpowered source test](#gate-and-source-tests-under-reset),
including the external PLL lock status.

| Control | Observed values in hex |
| --- | --- |
| Level clock, SOC `0x4000` | `15 → 14 → 00` |
| External PLL request | `00010141` active, `00010140` restored |
| External PLL status | `00000a0d` locked, `00000000` restored |
| PHY input, `0x032c` | `04 → 07 → 04` |
| Source, SOC `0x4004` | `07 → 03 → 33 → 03 → 07` |
| Internal PLL status, PHY `0x0a80` | Zero at all checkpoints |
| PHY isolation, PMU `0x3ec8` | `c0` restored before returning CLKREQ to GPIO |

Of 102 independent pin samples, eleven showed CLKREQ low as an
input with Wi-Fi enabled and ten showed the selected function and
all four pull and drive values. The final 70 matched the inherited
input state. All eight follow-up clock and controller checks matched
the baseline. UFS stayed active and a 1 MiB USB transfer matched.

These readings establish controller register state. They cannot
confirm that a reference clock reached the chip. The test kept
link training disabled and did not access endpoint configuration
space or load firmware.

## Powered controller reset and PHY calibration

After the [powered source test](#pixel-8-powered-source-result),
boot the temporary PHY test kernel again. Repeat the read-only
checks and use the single attempt for controller reset.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-powered-reset'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect powered-reset < tools/shiba-wlan-pcie.sh
```

The [controller reset](#controller-power-reset-under-perst)
pulses ELBI `0x03a4` while the endpoint stays in reset. Check for
`0f/0d/0f`, a released value of `0f`, restored clocks and isolation,
and the `Powered reset CLKREQ` and PERST completion records.
Verify the original pin settings and idle controller before proceeding.
Use a separate boot of the same image for calibration.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-powered-cal'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect powered-cal < tools/shiba-wlan-pcie.sh
```

Calibration repeats the reset, programs the PHY, checks lock and
offset calibration, then runs the [shutdown sequence](#channel-1-phy-shutdown-and-calibration).
If PMU `0x3ec8` reads `0xc1` twice after shutdown, the driver skips
further analog access. It checks PERST low, WL_REG_ON high and the
CLKREQ settings before each external clock sample. After restoring
isolation and the pins it reports `Powered cal CLKREQ`. Use `--expect`
to require the matching completion record. Without that option,
the checker accepts any known complete sequence. Dropping the powered
completion line from the isolated calibration report would leave
a valid unpowered report.

The host GPIO model applies the same 722 faults, ten dropped writes
and seven stuck shutdowns to each powered action. The controller
model also exercises the following faults with all three pins claimed.

| Action | Pin checks | MMIO accesses | PMU accesses |
| --- | ---: | ---: | ---: |
| Powered reset | 112 | 176 | 25 |
| Powered calibration | 200 | 233 | 51 |

### Pixel 8 powered reset and calibration results

The Pixel completed both actions on separate USB boots of the same
image. With WL_REG_ON high and CLKREQ selected, the controller reset
matched the [unpowered reset](#nixos-reset-results). The external
PLL status was `0x00000a0d` and the internal lock bit was clear at
all four clock checkpoints. The controller returned to `0x0f`.

```text
ELBI 03a4 writes=0f/0d/0f released=0f setup=04/00 0a80=00000000
Powered reset CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000000c0
```

On the second boot, all three calibration flags and the shutdown
readings matched the [unpowered calibration](#nixos-calibration-result).
UDBG `0xc710` stayed at `0x0c00` and ELBI `0x1078` at zero in all
three pairs. The driver restored the level clock before restoring
isolation.

```text
PMA calibration pll=1 cdr=10 offset=80 pending=0
PMA clocks pmu=000000c1 gate=00010140 status=00000000 level=00000014/00000000 source=00000007 samples=2+2
PMA cal isolation=000000c0 analog=skipped
Powered cal CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000000c0
```

PERST read low in all 102 independent pin samples on each boot.
Twelve samples during reset and eleven during calibration showed
WL_REG_ON high with CLKREQ on function 2. Each run ended with the
original pin settings, eight matching controller and clock checks,
active UFS and a matching 1 MiB USB echo. UART matched all eight
reset records and all seven calibration records. Link training
remained disabled and no PCI devices appeared.

## Ordered settings with Wi-Fi powered

After [powered reset and calibration](#pixel-8-powered-reset-and-calibration-results),
boot the temporary PHY test image again and repeat the read-only
checks. Run this action once, with the endpoint held in reset.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-powered-sequence'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect powered-sequence < tools/shiba-wlan-pcie.sh
```

The driver repeats the [ordered settings test](#ordered-settings-on-the-pixel-8)
with WL_REG_ON high and CLKREQ on function 2. It applies L2 gating
with the PHY input open, keeps it set while closing the input, then
applies L1 exit and Gen3. It restores Gen3, L1 exit and L2 gating
in that order before shutting down the PHY. PMU bit 10 must stay
clear. The checker requires both the three settings with 24 capability
checks and the powered completion line. A report for L2 alone fails.

The host model injects 995 faults into the powered sequence across
both PHY shutdown paths. These include 544 pin failures and 136
unexpected observations of PMU bit 10. The latter change only the
simulated read result. The separate GPIO model exercises the same
722 failures, ten dropped writes and seven stuck shutdowns as the
other powered actions.

### Pixel 8 powered settings result

The three settings matched the [unpowered run](#ordered-settings-on-the-pixel-8)
during both application and rollback. The controller passed all 24
capability checks. It restored Gen3 to `0x2001`, L1 exit to zero
and L2 gating to `0x0c00`. All three calibration flags were set.

```text
PMA sequence c710=00000f00/00000c00 1078=00000001/00000000 0890=00012000/00002001 checks=24
PMA calibration pll=1 cdr=10 offset=80 pending=0
PMA clocks pmu=000000c1 gate=00010140 status=00000000 level=00000014/00000000 source=00000007 samples=2+2
PMA cal isolation=000000c0 analog=skipped
Powered sequence CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000000c0
```

PERST read low in all 102 pin samples. Sixteen consecutive samples
showed WL_REG_ON high with CLKREQ on function 2. The original pin
settings returned, and all eight controller and clock checks matched
the idle readings. UART and the kernel log agreed on all eight
records. UFS remained active and a 1 MiB USB echo matched. The
endpoint stayed in reset with link training disabled.

## Host model of channel 1 PMU bit 10

Run the two tests from this repository with the Linux source tree
as the argument. Both run on the workstation without a Pixel.

```sh
python3 -B tests/handheld-wlan-phy.py "$kernel"
python3 -B tests/handheld-wlan-power.py "$kernel"
```

The PHY test runs the driver against simulated registers with the
retention option off and on. The [bit 10 model](../tests/wlan-reference/bit10-model.c)
injects read, write and pin faults around the kernel's own transition
and cleanup functions. It tracks the simulated latch independently of
the driver's expected PMU word. The ordinary PHY test still requires
`0xc0` at entry and at isolation.

The first [stock startup](#stock-pmu-results) brackets the change.
Event 24 wrote zero to PHY `0x032c` with PMU `0x01`. Event 25 wrote
`0x421` to UDBG `0xc800` with PMU `0x401`. Event 26 closed the input
again with PMU `0x401`. The stock driver sets [L1 exit][dbi-exit]
before it [requests bit 10][power-gating]. The model makes one
request after verifying L1 exit and before checking Gen3. It keeps
the NixOS TCXO selection, reads UDBG `0xc800` on both sides of the
request and holds PERST low.

| Checkpoint | Required PMU word on the simulated success path |
| --- | --- |
| Entry with PHY isolated | `0xc0` |
| L2 gating and L1 exit set, PHY input closed | `0x01` |
| Two reads after the bit 10 request | `0x401` |
| Two reads after PHY power-down and four clock checks | `0x4c1` |
| Isolation restored by clearing only bit 0 | `0x4c0` |
| Before and after lowering WL_REG_ON | `0x4c0` |

The expected words combine observations from separate stock captures.
Timing matters here. The stock `0x6c1` at SOC `0x4000` preceded PHY
power-down. It fails the model's check after power-down. The model
compares every bit and never clears bit 10.

The PHY test runs 128 simulated boots. A reported write error fails
the trial even if the bit latched. Two matching reads of `0x01` or
`0x401` select the cleanup path. If either read fails, the words
differ or the value is unexpected, one fresh pair can authorize
cleanup only. The test checks reverse order and the shared one-shot
guard on both success and failure. A fresh guard still refuses
`0x4c0` or `0x4c1` at entry.

Thirty of those boots inject faults at the two UDBG checkpoints.
They cover four all-ones reads, four changing reads, two stable
but unexpected pairs, four PMU mismatches and sixteen pin failures.
The model requires the first pair to pass before the sole PMU request
and the second to pass before the Gen3 change. It rejects any write
to `0xc800`.

The GPIO test separately simulates the PHY return. It checks that
the original power routine rejects a retained bit, then exercises
both final PMU checks with the new expectation. It covers seven
refusals, 722 injected faults, ten dropped writes and seven stuck
shutdowns. A failed PHY call still leads to pin cleanup.

Two failure cases illustrate the limits of a live trial. After
two inconclusive pairs the model stops accessing the controller
and clocks, leaving L1 exit and L2 gating set. A mismatch after
PHY power-down can leave the external PLL request asserted. The
driver still attempts isolation and pin cleanup. Neither case
establishes a complete rollback.

## One retained bit under PERST

The `wlanRetainTestKernel` profile adds `CONFIG_SHIBA_WLAN_RETAIN_TEST`
to the [temporary PHY profile](#one-channel-1-isolation-cycle). Use
`--wlan-retain-test` for both image verification and packing. The
packer checks the kernel configuration, setter symbol and debugfs
name. Only this build permits a bit 10 set with mask and value both
`0x400` at PMU `0x3ec8`. The PMU rejects a clear, a combined update
and a full write. Booting the image makes no request.

Prepare a regular USB return image and verify its pairing and the
passphrase recovery image first. On the regular kernel require two
`0xc0` samples from [the PMU reader](../tools/shiba-wlan-pmu.pl).
On the temporary kernel repeat the
[powered sequence checks](#ordered-settings-with-wi-fi-powered).
All 28 controls share one attempt. Use only the retention control
on this boot and record the serial console throughout.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-retain'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect retain < tools/shiba-wlan-pcie.sh
```

The log checker requires the active pair, ordered settings, calibration,
external clock restoration, isolation, Wi-Fi power-off and PERST cleanup.
The powered completion line uses the final PMU read after WL_REG_ON
went low. On failure inspect the PMU samples, clock and isolation
results separately. An isolation clear can succeed with clocks still on.
In either case restart into the regular USB image. Check that the test
controls disappeared and both PMU reads again give `0xc0`. If either
check fails, stop before further PHY tests. There is no bit 10 clear
operation in this driver.

The driver takes two readings of UDBG `0xc800` after L1 exit is set
and two more once it has confirmed PMU `0x401`. Each read checks
the pins and the full active PMU word first. The PHY input stays
closed and the driver waits 10–20 µs between reads in each pair.
Each pair must agree on the stock value `0x421`. A failure before
the request skips the set. A failure afterward skips Gen3 and
starts cleanup with bit 10 retained. The log checker requires both
pairs in the active report.

### Pixel 8 retention result

On the first USB boot, before adding the UDBG reads, the two
active PMU reads agreed on `0x401`. The
[powered settings](#pixel-8-powered-settings-result) and calibration
matched the run with bit 10 clear. The extra bit persisted through
PHY power-down, isolation and the falling edge of WL_REG_ON.

```text
PMU bit 10 active=00000401 samples=2 restart required
PMA clocks pmu=000004c1 gate=00010140 status=00000000 level=00000014/00000000 source=00000007 samples=2+2
PMA cal isolation=000004c0 analog=skipped
Powered retain CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0
```

PERST read low in all 102 pin samples. Sixteen consecutive samples
showed WL_REG_ON high with CLKREQ on function 2. The pins returned
to their original state. All eight follow-up checks of the clocks
and ELBI controls matched the idle readings. UART and the kernel
log agreed on all nine records. Link training stayed disabled.

The regular USB image read `0xc0` twice before the trial and twice
after the clean restart through fastboot. The return kernel exposed
none of the 28 temporary PHY controls. This verifies recovery on
that restart path. The point at which bit 10 cleared and its effect
on power gating remain unknown.

Both boots passed automatic unlock, a 1 MiB USB echo and two
readbacks of all 36 boot ranges. The encrypted volume header and
slot flags matched the baseline.

### UDBG across the bit 10 request

On a second temporary boot with the radio powered and PERST held
low, the driver read `0x421` twice with PMU `0x01` and twice with
PMU `0x401`. It made no write to `0xc800`.

```text
PMU bit 10 active=00000401 samples=2 c800=00000421/00000421 pairs=2 restart required
```

UART and the kernel log agreed on all nine records. Apart from the
two new fields the report matched the first trial exactly. This
includes 24 Gen3 capability checks, PMU `0x4c1` after PHY power-down
and `0x4c0` after radio shutdown. PERST read low in all 102 samples.
Sixteen consecutive samples showed WL_REG_ON high with CLKREQ
on function 2. Eight follow-up checks of clocks and ELBI matched
the idle baseline.

The stock target value was already present at both checkpoints.
Keep the read-only check for the next test. These samples cannot
resolve whether a write of the same value has side effects or
whether the register changes between reads.

After the clean restart the regular USB kernel read PMU `0xc0`
twice, and the temporary controls were absent. Its live channel 1
device tree specified `perst-delay-us = 15000`. Both boots passed
automatic unlock and a 1 MiB USB echo. The slot flags, encrypted
volume header and all 36 boot ranges matched the baseline.

## One endpoint reset release

The temporary `wlanReleaseTestKernel` profile adds
`CONFIG_SHIBA_WLAN_RELEASE_TEST` and 63 write-only controls to
the [retention profile](#one-retained-bit-under-perst). Use
`--wlan-release-test` for the image test and packer, except for the
[PCI extended](#private-pci-extended-capability-lookups),
[Virtual Channel](#private-pci-virtual-channel-reads),
[root setup](#root-setup-under-reset),
[root scan](#scanning-the-root-snapshot),
[endpoint scan](#scanning-the-bcm4398-snapshot),
[live scan](#scanning-with-live-configuration-reads),
[resource claim](#claiming-the-wi-fi-memory-ranges),
[BAR match](#matching-the-reservations-to-the-chip),
[bridge window](#checking-the-bridge-window-under-linux-ownership),
[owned memory decoding](#cycling-memory-decoding-under-linux-ownership),
[ChipCommon read](#chipcommon-under-linux-resource-ownership) and
[live configuration](#live-pci-configuration) tests.
These take `--wlan-pci-test` with the same kernel. All 91 controls
share one attempt. No action runs on boot. The earlier retention
control still holds PERST low. The release control below only
samples the five setup words. The [mode test](#one-l1-mode-change)
also writes the first word. The [link-down test](#manual-link-down-reset-selection)
writes the first two in order and restores them in reverse order.
The [transfer pending test](#transfer-pending) adds the third word.
The [Q-channel test](#q-channel-selection) adds the fourth.
The [master NAK test](#master-nak) adds the fifth.
The [link state test](#link-state-across-reset) samples two
status fields alongside those five words.
The [training test](#first-training-attempt),
[route test](#local-link-and-configuration-window),
[memory window test](#bridge-and-outbound-memory-registers),
[ID test](#one-endpoint-id-read), [header test](#endpoint-header-check),
[inventory test](#type-0-inventory),
[capability test](#conventional-capability-list),
[ROM and interrupt header test](#expansion-rom-and-interrupt-header),
[extended configuration test](#first-extended-configuration-word),
[extended list test](#extended-capability-list),
[PCIe control test](#pcie-controls-and-access-widths),
[PCI bus read test](#private-pci-bus-reads),
[PCI extended test](#private-pci-extended-capability-lookups),
[Virtual Channel test](#private-pci-virtual-channel-reads),
[BAR0 selector test](#reading-the-bar0-selector),
[ROM sizing test](#sizing-the-expansion-rom),
[ChipCommon page test](#selecting-the-chipcommon-page),
[BAR sizing test](#sizing-the-memory-bars),
[BAR assignment test](#temporary-bar-assignment),
[combined layout test](#combined-address-layout),
[memory decoding test](#memory-decoding),
[ChipCommon ID test](#one-chipcommon-id-read),
[NCI pointer test](#nci-enumeration-pointer),
[router test](#nci-router-capability),
[first core test](#first-erom1-pair),
[EROM1 inventory](#erom1-inventory),
[router inventory](#router-inventory),
[router interface test](#erom2-router-interfaces) and
[EROM1 core interface test](#erom1-core-interfaces) each enable the
link state machine once per temporary boot. The last fourteen tests
write endpoint configuration words. Only the last eight read BAR0
memory.
The [root port test](#local-root-port-snapshot),
[calibration comparison](#root-port-and-lane-controls-across-calibration),
[timing test](#root-port-timing-under-reset),
[bridge comparison](#bridge-configuration-under-reset),
[disabled region test](#staging-a-disabled-memory-region),
[enable test](#enabling-region-1-under-reset),
[bridge memory test](#type-1-memory-window-under-reset) and
[bridge sizing test](#root-port-sizing-under-reset) hold PERST low and
leave Wi-Fi off.

Use the same preflight as for retention. Verify the regular USB
return image and passphrase recovery image first. Check the paired
PMU readings, live device tree, idle clocks, ELBI and pins. Record
the UART and sample the pins independently during the action.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-release'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect release < tools/shiba-wlan-pcie.sh
```

The driver requires a single `perst-delay-us` cell of 15000 on the
Wi-Fi controller. It reuses the powered sequence through the
[paired UDBG checks](#udbg-across-the-bit-10-request), then requires
the Gen3 readback to equal `0x12000` with L2 gating and L1 exit
still set. The [stock driver][link] releases PERST here.

| Checkpoint | PERST | PMU | ELBI LTSSM enable |
| --- | --- | --- | --- |
| Before release | Low | `0x401` | 0 |
| Immediately after release | High | `0x401` | 0 |
| After a requested 15–17 ms sleep | High | `0x401` | 0 |
| Before restoring Gen3 | Low | `0x401` | 0 |

At the first, third and fourth checkpoints the driver reads the
[five controller words](#controller-setup-after-perst) twice in
stock order, sleeping 10–20 µs between passes. It checks PERST,
WL_REG_ON, CLKREQ, the active PMU word and LTSSM enable before,
between and after the passes. The immediate check after release
brings the total to ten. An all-ones read or a difference between
passes fails the attempt. Values can change between checkpoints.

The driver never requests link training or reads the endpoint. It drives
PERST high at most once. Even a failed high request leads to a
low request. A failed low request or readback permits one more
low request, preserving the original failure. A failure during
the last pair requires another check of the reasserted state
before restoring Gen3. An unconfirmed reset or unexpected LTSSM
value stops further controller and clock access. The outer cleanup
still attempts PHY isolation, pin restoration and radio shutdown.
This path can leave clocks on.
Restart through fastboot into the regular USB image after any
attempt. Require both PMU reads to return `0xc0` again.

The [host model](../tests/wlan-reference/bit10-model.c) runs 274
simulated boots for the reset-only action. It injects an all-ones
value and a mismatch at each of the 30 reads. It also tests the
device tree delay, failed or dropped pin operations, all 45 pin
checks, ten PMU checks, persistent loss of the active PMU word
during the last pair and ten LTSSM checks with two failure modes.
The power test separately exercises radio and pin cleanup after
the PHY call. The log checker requires all three pairs in order
between the release and shutdown records.

### Pixel 8 reset release result

The first temporary NixOS kernel released PERST once and reasserted it
before restoring the Gen3 setting. All four LTSSM enable reads were
zero. The PMU and UDBG pairs matched the powered retention test.

```text
PERST levels=0/1/1/0 ltssm=0/0/0/0 delay_us=15000-17000
Powered release CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0
```

Of 182 independent pin samples, 16 consecutive samples showed
WL_REG_ON high with CLKREQ on function 2. PERST read low in the
first twelve, high in one, then low in three. These software
samples confirm the sequence. The delay in the log is the requested
sleep range. The electrical pulse width was not measured.

All ten driver records matched UART. All eight follow-up checks of
the isolated clocks and ELBI matched the idle readings. UFS stayed
active. The test did not establish endpoint readiness or a PCIe link.

After a clean restart through fastboot the regular kernel reported
`0xc0` twice and exposed none of the 29 temporary controls. Both
boots passed automatic unlock and a 1 MiB USB echo. The encrypted
header, all 36 boot ranges and the slot flags matched the baseline.

### Controller setup after PERST

The live channel 1 device tree reports `ip-ver = 0x986500`.
The [public driver][link] uses the newer Q-channel branch for
versions at or above `0x889500`. After the delay it performs these
operations in order, before setting up the root complex. These are
source observations. The release test performs none of these writes.

| ELBI offset | Stock operation |
| --- | --- |
| `0x03bc` | Set [bit 0][exit-mode] and bit 4 for L1 exit and master NAK control |
| `0x03a0` | Select manual link-down reset with `0x2` |
| `0x0074` | Request transfer pending with `0x1` |
| `0x03a8` | Clear the PMU, APB and AXI clock gating fields in bits 11–0 |
| `0x0474` | Enable master NAK with `0x1` |
| `0x1078` | Write `0x1` to disable DBI L1 exit |

The [stock dump][dump] reads the first five offsets. The powered
sequence already checks `0x1078`.

### Pixel 8 controller samples across reset

On a second USB boot the driver took two matching samples of each
word at each checkpoint. The last column applies the [stock
operations][link] to the measured values using the [channel 1
masks][elbi]. It predicts the writes. This test only read these
five registers.

| ELBI | Before release | After delay | Reset reasserted | Stock write |
| --- | --- | --- | --- | --- |
| `0x03bc` | `0` | `0` | `0` | `0x11` |
| `0x03a0` | `0` | `0` | `0` | `0x2` |
| `0x0074` | `0` | `0` | `0` | `0x1` |
| `0x03a8` | `0x577` | `0x577` | `0x577` | `0` |
| `0x0474` | `0` | `0` | `0` | `0x1` |

Releasing PERST alone left all five readings unchanged. The PMU,
APB and AXI clock gating fields in `0x03a8` stayed at 5, 7 and 7
respectively. None of the five words matched the requested setup
at the end of the delay.

All ten LTSSM enable reads were zero. The driver verified PERST
high immediately after release and around both delayed samples.
The independent loop captured 182 pin samples, including 18 with
WL_REG_ON high and CLKREQ on function 2. It missed the high
interval on PERST. All 13 driver records matched UART and all
eight follow-up clock and ELBI checks matched the idle state.

After the restart into the regular USB image, PMU `0x3ec8` read
`0xc0` twice. The 29 temporary controls were absent. Both
boots passed automatic unlock and a 1 MiB USB echo. All 36 boot
ranges, the slot flags and the encrypted volume header matched.
The test did not access endpoint configuration space or establish
a PCIe link.

[exit-mode]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-common.h#43

## One L1 mode change

The `shiba-wlan-mode` control exercises the first [stock setup
operation][link] after the PERST delay. It leaves link training
disabled. Use the [release preflight](#one-endpoint-reset-release)
on a fresh temporary boot. In this profile `shiba-wlan-setup`
also reports a pair of matching reads at `0x03bc` after confirming
isolation, idle clocks, reset state, device type 4 and slave NAK 0.
Check that `exit_mode` is zero before the powered test.

```sh
ssh "$pixel" 'cat /sys/kernel/debug/shiba-wlan-setup'
```

With UART capture and independent pin sampling running, request
one mode cycle. This uses the same attempt as the release control.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-mode'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect mode < tools/shiba-wlan-pcie.sh
```

The driver requires the [measured baseline](#pixel-8-controller-samples-across-reset)
before release and after the delay. It requests bits 0 and 4
together for hardware L1 exit and master NAK control. It reads the
five registers twice, drives PERST low and reads them twice more.
The four neighboring words must match the baseline. The mode
readings required for a successful trial are as follows.

| After requesting `0x11` | After asserting reset | Cleanup |
| --- | --- | --- |
| `0x11` | `0x11` | Write zero once |
| `0x01` | `0x01` | Write zero once |
| `0x11` or `0x01` | `0x00` | Skip the write |

All cases require two final readings of the baseline before
restoring Gen3. A switch between the two nonzero values stops
cleanup. If the first pair fails, a clean pair showing the full
request under reset still permits a rollback attempt. A low
reading of `0x01` needs a complete matching pair from before reset.

A failed readback after the first write still requires cleanup.
If the reset state, link training control or restoration cannot
be confirmed, stop controller access and restart. As for the
retention test, the PMU bit can survive shutdown. After a clean
restart, boot the same temporary image and read the idle setup
without triggering another action. Return to the regular USB
image and check the PMU, pins, clocks and storage.

The [mode model](../tests/wlan-reference/mode-model.h) covers 375
simulated boots for each of the two readbacks. It injects errors
and unstable values across 50 reads and varies each of the five
words at all five checkpoints. It also tests dropped writes,
partial changes, mode changes across reset and failures of the
power, pin and link training checks.

### Pixel 8 L1 mode result

The first trial failed. The idle mode read zero before the request.
Of 182 independent pin samples, two consecutive samples showed
PERST high during the single pulse. Both WL_REG_ON and PERST
returned to input low. UART matched the six driver records,
including these lines.

```text
PMU bit 10 retained=400 uncertain=1 clocks_restored=0 isolation=0 restart required
PHY level and PLL error=-5 restore=0 pmu=000000c0/00000001
PHY trial failed: -5
```

The isolation helper returned success. The driver stopped before
restoring the clocks because it could not confirm controller state.
The high interval places the failure after the initial baseline
check. Neither a failed PERST rollback nor a nonzero LTSSM enable
was reported. The driver converts an uncertain state to `-EIO` at
the L2 cleanup boundary. The original error report omitted the
controller samples, so it cannot establish whether the write took
effect or whether the driver cleared it.

After a clean restart into the same temporary image, eight idle
checks showed `0x03bc = 0` and the original clock and ELBI values.
There was no second powered request. On return to the regular
image, PMU `0x3ec8` read `0xc0` twice and the test controls were
absent. All three boots passed automatic unlock and the 1 MiB USB
echo. The encrypted header, 36 boot ranges and slot flags matched.

Replaying the original driver in the host model produced the same
four inner error records in 80 fault cases. Some ended with
`0x03bc` clear and others with bits still set. The revised driver
reports whether it requested a clear and the results of the three
pairs after the mode request. It logs the five words only for
completed pairs. A failed or skipped pair has a separate message.
This uses the saved samples without further hardware reads.
The same 80 cases produced 21 distinct diagnostic reports in the
model.

### Pixel 8 L1 mode readback

On the next USB boot, UART and the kernel log agreed on all ten
records. The four new records showed why the driver stopped.

```text
ELBI mode requested=11 clear_requested=0
ELBI mode changed 03bc=00000001 03a0=00000000 0074=00000000 03a8=00000577 0474=00000000 samples=2
ELBI mode low 03bc=00000001 03a0=00000000 0074=00000000 03a8=00000577 0474=00000000 samples=2
ELBI mode final not sampled
```

Only bit 0 read back, including after PERST went low. The
original guard required both bits to read back before writing
zero. It therefore left the value alone and skipped the final
pair. The other six records matched the first trial. Eight idle
checks after restart found the baseline, and the regular image
read PMU `0x3ec8` as `0xc0` twice.

The stock [Broadcom Wi-Fi L1 exit path][wifi-exit] clears and
sets bit 0 with read-modify-write operations. Its operating
conditions differ from this reset test. The readback here leaves
the effect of the bit 4 request unknown. The [turnoff
path][turnoff-mode] explicitly sets bit 4 as it clears bit 0.

### Pixel 8 L1 mode restoration

On a fresh USB boot the revised guard allowed one clear after
both pairs read `0x01`. UART and the kernel log agreed on all
15 records. The four neighboring words stayed at the
[measured baseline](#pixel-8-controller-samples-across-reset)
throughout. Each row represents two identical reads per word.

| Checkpoint | PERST | ELBI `0x03bc` |
| --- | --- | --- |
| Before release | Low | `0x00` |
| After the 15–17 ms delay | High | `0x00` |
| After requesting `0x11` | High | `0x01` |
| After asserting reset | Low | `0x01` |
| After writing zero | Low | `0x00` |

The independent pin sampler caught PERST high once in 182
samples. All 14 LTSSM enable reads were zero. The driver restored
Gen3, L1 exit and L2 gating, powered down the radio and reported
PMU `0x4c0` with bit 10 retained. Eight more checks on that boot
matched the original mode, controller and 27 clock readings.
These measurements establish restoration of the readable state.
They do not establish that master NAK control took effect.

After a clean restart into the same USB image, the eight idle
checks matched byte for byte without a second powered request.
The host checker accepted the complete trace and rejected both
failed trials, all 15 single-record omissions and three altered
mode values.

The regular USB image had no temporary PHY controls and read
PMU `0x3ec8` as `0xc0` twice. Across both three-boot trials,
automatic unlock and a 1 MiB USB echo passed on every boot.
All 36 boot ranges, slot flags and the encrypted volume header
matched the original baseline.

[wifi-exit]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#4233

## Manual link-down reset selection

The [stock driver][link] selects manual link-down reset by
writing `0x2` to ELBI `0x03a0` immediately after the L1 mode
request. The [stock trace](#stock-reset-and-shutdown-results)
captured that write on all three starts. The selector test
stops here, before transfer pending or link training.

Use the [release preflight](#one-endpoint-reset-release) on a
fresh temporary USB boot. Verify idle `linkdown_reset` and
`exit_mode` are both zero. With the UART recorder and pin sampler
running, request one cycle.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-linkdown'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect linkdown < tools/shiba-wlan-pcie.sh
```

The driver requires the [observed L1 readback](#pixel-8-l1-mode-readback)
of `0x01` with PERST high and the selector still zero. It
requests `0x2`, checks the result and asserts PERST again.
The five words must agree across each pair of reads. The
three remaining words must hold their original values.

| L1 mode and selector under reset | Cleanup |
| --- | --- |
| `0x01`, `0x02` | Write zero to the selector and check for `0x01`, `0x00` |
| `0x01`, `0x00` | Confirm the selector stayed clear |
| `0x00`, `0x00` | Confirm both words stayed clear |

Only after confirming the selector is zero and the mode unchanged
can the driver clear a remaining `0x01` and verify both words are
zero. If the selected pair failed while PERST was high, a guarded
pair under reset can still authorize cleanup. The error remains
visible. If cleanup cannot be confirmed, stop controller access.
After any attempt, restart and verify that the retained PMU bit
has cleared.

The [host model](../tests/wlan-reference/linkdown-model.h)
checks the actual driver in 463 simulated boots, including
unstable pairs, missed writes, reset clearing one or both words,
and errors at the power, pin and link training checks.

### Pixel 8 link-down reset result

The Pixel completed the selector test in one pulse. Each row
below represents two matching reads of all five setup words.

| Checkpoint | PERST | L1 mode `0x03bc` | Selector `0x03a0` |
| --- | --- | --- | --- |
| Before release | Low | `0` | `0` |
| After delay | High | `0` | `0` |
| After the L1 request | High | `1` | `0` |
| After manual selection | High | `1` | `2` |
| After asserting reset | Low | `1` | `2` |
| After clearing the selector | Low | `1` | `0` |
| After clearing L1 mode | Low | `0` | `0` |

Asserting PERST left both values in place. Clearing the selector
left L1 mode unchanged. Transfer pending, Q-channel selection and
master NAK stayed at `0`, `0x577` and `0` respectively. All 18
LTSSM enable reads were zero. The independent pin sampler saw
PERST high once in 182 samples.

UART matched all 17 driver records. The log checker rejected the
earlier mode-only run, both failed mode trials, each single-record
omission and seven altered fields. The driver restored Gen3,
L1 exit, L2 gating and the clocks. After radio power-down PMU
`0x3ec8` read `0x4c0`. All eight subsequent checks on that boot
matched the idle clocks and controller settings. This verifies
selector readback and restoration with link training disabled.
Handling a link failure remains untested.

The next boot used the same temporary image without a powered
request. Eight idle checks matched the eight from the first boot
byte for byte. The regular USB image then reported `0xc0` twice
at PMU `0x3ec8` with all temporary controls absent. Across all
three boots, automatic unlock and a 1 MiB USB echo passed. The
encrypted header, 36 boot ranges and slot flags matched the baseline.

## Transfer pending

After manual selection the [stock driver][link] writes `1` at
ELBI `0x0074`. It clears the request on [link recovery failure][pending-error]
or [after outbound setup][pending-clear]. The temporary test
keeps link training disabled and checks whether the request
can be set and cleared without changing the other four words.

Use the [release preflight](#one-endpoint-reset-release) on a
fresh USB boot. Check the idle mode and selector as for the
[selector test](#manual-link-down-reset-selection). Keep UART
recording and sample the pins independently. Run only this control.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-pending'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect pending < tools/shiba-wlan-pcie.sh
```

The driver requires two matching reads of mode `1`, selector `2`
and pending `0` before writing `1`. It checks for `1/2/1` while
PERST is high, asserts reset, then takes a fresh pair before
deciding whether to write zero. Q-channel selection must remain
`0x577` and master NAK must remain zero throughout.

| Mode, selector, pending under reset | Required response |
| --- | --- |
| `1/2/1` | Clear pending and verify `1/2/0` |
| `1/2/0`, `1/0/0` or `0/0/0` | Skip the write and verify the triple again |
| Unexpected or unstable values | Stop controller access and report failure |

Only a verified clear permits the remaining selector and L1
cleanup. A failed check while PERST is high still counts as a
failure even if cleanup succeeds. Restart after any attempt and
verify that PMU bit 10 cleared. The [host model](../tests/wlan-reference/linkdown-model.h)
checks all four reset outcomes and failures across 550 simulated
boots. These include lost writes, stuck requests and changes to
the selector or mode during cleanup.

### Pixel 8 transfer pending result

The request stayed set across endpoint reset. The driver cleared
it explicitly before undoing manual selection and L1 mode. Each
row represents two matching reads of all five setup words.

| Checkpoint | PERST | L1 mode `0x03bc` | Selector `0x03a0` | Pending `0x0074` |
| --- | --- | --- | --- | --- |
| Before release | Low | `0` | `0` | `0` |
| After delay | High | `0` | `0` | `0` |
| After the L1 request | High | `1` | `0` | `0` |
| After manual selection | High | `1` | `2` | `0` |
| After requesting transfer pending | High | `1` | `2` | `1` |
| After asserting reset | Low | `1` | `2` | `1` |
| After clearing transfer pending | Low | `1` | `2` | `0` |
| After clearing the selector | Low | `1` | `0` | `0` |
| After clearing L1 mode | Low | `0` | `0` | `0` |

Q-channel selection and master NAK stayed at `0x577` and zero.
The driver counted 22 successful checks of the disabled LTSSM.
The independent pin sampler saw PERST high in two consecutive
samples out of 182. UART matched all 19 records. The checker
rejected four earlier traces, each single-record omission and
45 changes to individual register values.

The driver restored Gen3, L1 exit, L2 gating and clocks. PMU
`0x3ec8` read `0x4c0` after radio power-down. All eight subsequent
clock and controller checks matched the original idle state.

After restarting the same USB image without a powered request,
all eight readings matched the first boot byte for byte. The
regular NixOS USB image then read `0xc0` twice at PMU `0x3ec8`
with the test controls absent. All three boots passed automatic
unlock and a 1 MiB USB echo. The encrypted volume header, 36
boot ranges and slot flags were unchanged.

## Q-channel selection

For channel 1 with IP version `0x986500`, the [stock driver][qch-setup]
clears the [PMU, APB and AXI clock gating fields][qch-fields] at
ELBI `0x03a8`. The fields occupy bits 11–0. The measured initial
word is `0x577`, so the target is zero. The test requires that
exact initial word, including clear upper bits. It leaves master
NAK untouched and link training disabled.

Use the [release preflight](#one-endpoint-reset-release) on a fresh
USB boot. Confirm the idle mode and selector are zero. Record UART
and sample the pins independently. Run only this control.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-qch'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect qch < tools/shiba-wlan-pcie.sh
```

The driver verifies two matching reads of all five words after
[requesting transfer pending](#transfer-pending). Only mode `1`,
selector `2`, pending `1`, Q-channel `0x577` and master NAK `0`
allow it to write zero to `0x03a8`. It checks the result with
PERST high and checks again under reset before deciding whether
to restore the initial value.

| Q-channel under reset | Mode, selector, pending | Action |
| --- | --- | --- |
| `0` | `1/2/1` | Write `0x577` |
| `0x577` | `1/2/1`, `1/2/0`, `1/0/0` or `0/0/0` | Skip the write |
| Any other value or unstable pair | Any | Stop controller access and report failure |
| `0` or `0x577` | Any other combination | Stop controller access and report failure |

Before clearing any earlier request, a fresh pair must show
`0x577` with the same mode, selector and pending values as the
first pair under reset. Master NAK must remain zero throughout.
A failed high pair remains a failure even if the low pairs
allow cleanup. Restart after every attempt and verify that the
retained PMU bit cleared.

The [host model](../tests/wlan-reference/linkdown-model.h) runs
the driver through 639 simulated boots. It covers all five reset
outcomes, altered reserved bits, dropped writes, stuck fields
and changes to neighboring settings during restoration.

### Pixel 8 Q-channel result

Q-channel selection read zero after the write and stayed zero
when PERST went low. Restoring `0x577` left transfer pending,
the manual selector and L1 mode unchanged. Each row represents
two matching reads of the five controller words. Master NAK
at `0x0474` stayed zero in every pair.

| Checkpoint | PERST | L1 mode | Selector | Pending | Q-channel |
| --- | --- | --- | --- | --- | --- |
| Before release | Low | `0` | `0` | `0` | `0x577` |
| After delay | High | `0` | `0` | `0` | `0x577` |
| After the L1 request | High | `1` | `0` | `0` | `0x577` |
| After manual selection | High | `1` | `2` | `0` | `0x577` |
| After setting transfer pending | High | `1` | `2` | `1` | `0x577` |
| After clearing Q-channel fields | High | `1` | `2` | `1` | `0` |
| After asserting reset | Low | `1` | `2` | `1` | `0` |
| After restoring Q-channel fields | Low | `1` | `2` | `1` | `0x577` |
| After clearing transfer pending | Low | `1` | `2` | `0` | `0x577` |
| After clearing the selector | Low | `1` | `0` | `0` | `0x577` |
| After clearing L1 mode | Low | `0` | `0` | `0` | `0x577` |

The driver counted 26 LTSSM checks, all disabled. One of 182
independent pin samples caught PERST high. UART matched all
21 driver records. The checker rejected five earlier logs, all
21 single-record omissions and 55 altered register values.
After isolation, PMU `0x3ec8` read `0x4c0`. All eight clock and
controller checks matched the idle baseline. This tests register
readback and cleanup. Clock gating during a live link remains
untested.

After restarting the same USB image without powering Wi-Fi,
all eight idle readings matched the first boot byte for byte.
The regular USB image then read `0xc0` twice at PMU `0x3ec8`
and had no temporary PHY controls. Automatic unlock and a 1 MiB
USB echo passed on all three boots. The 36 boot ranges, both
slot flags and encrypted volume header matched the baseline.

## Master NAK

After [Q-channel selection](#pixel-8-q-channel-result), the
[stock driver][master-nak] writes [`1`][master-nak-field] at
ELBI `0x0474` to enable master NAK when an AXI request is pending.
The slave NAK control at `0x03d8` is a separate register.

Use the [release preflight](#one-endpoint-reset-release) on a
fresh temporary USB boot. Check the idle controller setup, keep
UART recording and sample the pins independently. Run only this
control. Link training stays disabled.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-mnak'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect mnak < tools/shiba-wlan-pcie.sh
```

The driver requires two matching reads of L1 mode `1`, selector
`2`, transfer pending `1`, Q-channel `0` and master NAK `0`.
It writes `1` to master NAK, checks all five words with PERST high,
asserts reset and takes a fresh pair. The first pair under reset
determines whether the driver can clear the request.

| Master NAK | First four words under reset | Action |
| --- | --- | --- |
| `1` | `1/2/1/0` | Write zero to master NAK |
| `0` | Any of the five [allowed rollback states](#q-channel-selection) | Skip the write |
| Other value, combination or unstable pair | — | Stop controller access and report failure |

The next pair must show master NAK clear with all four other
words unchanged from the first pair under reset. Only then may
the driver restore the Q-channel fields. Successful cleanup
preserves an earlier failure in the result. Restart after every
attempt and verify that PMU bit 10 cleared.

The [host model](../tests/wlan-reference/linkdown-model.h) runs
728 simulated boots. It covers all six reset outcomes, a dropped
request, extra bits, a stuck request, premature Q-channel
restoration and a change to each neighboring word during cleanup.

### Pixel 8 master NAK result

Master NAK stayed set through endpoint reset. The driver
cleared it while the four earlier settings still matched.
Each row represents two matching reads of all five ELBI words.

| Checkpoint | PERST | L1 mode | Selector | Pending | Q-channel | Master NAK |
| --- | --- | --- | --- | --- | --- | --- |
| Before release | Low | `0` | `0` | `0` | `0x577` | `0` |
| After delay | High | `0` | `0` | `0` | `0x577` | `0` |
| After the L1 request | High | `1` | `0` | `0` | `0x577` | `0` |
| After manual selection | High | `1` | `2` | `0` | `0x577` | `0` |
| After setting transfer pending | High | `1` | `2` | `1` | `0x577` | `0` |
| After clearing Q-channel fields | High | `1` | `2` | `1` | `0` | `0` |
| After setting master NAK | High | `1` | `2` | `1` | `0` | `1` |
| After asserting reset | Low | `1` | `2` | `1` | `0` | `1` |
| After clearing master NAK | Low | `1` | `2` | `1` | `0` | `0` |
| After restoring Q-channel fields | Low | `1` | `2` | `1` | `0x577` | `0` |
| After clearing transfer pending | Low | `1` | `2` | `0` | `0x577` | `0` |
| After clearing the selector | Low | `1` | `0` | `0` | `0x577` | `0` |
| After clearing L1 mode | Low | `0` | `0` | `0` | `0x577` | `0` |

The driver counted 30 checks of LTSSM enable, all zero.
Two consecutive samples out of 182 caught PERST high. UART
matched all 23 driver records. The report checker rejected
six earlier traces, every single-record omission and 65 changes
to individual register values. The driver restored Gen3, L1
exit, L2 gating and the clocks. After isolation, PMU `0x3ec8`
read `0x4c0`. Eight subsequent checks matched the idle baseline.

All eight checks matched again on the same image after a restart
without powering Wi-Fi. The regular USB image then read `0xc0`
twice at PMU `0x3ec8` with the temporary controls absent. All
three boots passed automatic unlock and a 1 MiB USB echo. The
encrypted volume header, slot flags and 36 boot ranges matched
the baseline.

This verifies the five settings and their cleanup with training
disabled. Whether an AXI request elicits a NAK remains untested.

## Link state across reset

Use a fresh temporary USB boot with the [release
preflight](#one-endpoint-reset-release). Choose only this action.
It powers Wi-Fi and requests retained PMU bit 10 once, just like
the [master NAK sequence](#master-nak). Keep link training disabled.
Restart after every attempt and check that bit 10 cleared.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-link-state'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect link-state < tools/shiba-wlan-pcie.sh
```

At each of the 13 [setup and cleanup checkpoints](#pixel-8-master-nak-result)
the driver samples two [status registers][zuma-status] after the five
setup words in each pass. The two passes are 10–20 µs apart. Each
report shows the masked D-state at `0x2e8` (bits 1–0) and the link
training and status state machine (LTSSM) at `0x2c8` (bits 5–0).
The separate enable register at `0x054` must stay zero.

An all-ones read, a different masked value in the second pass
or [L0][zuma-l0] (`0x11`) fails the test. The driver stops sampling
status and skips further setup writes. The original pin, PMU,
training enable and setup checks still govern rollback. In particular,
the driver needs a valid pair of L1 mode reads to undo the exit
bit when a request for `0x11` at `0x3bc` reads back as `1`.

The [host model](../tests/wlan-reference/bit10-model.c) runs 858
simulated boots. It adds 52 invalid reads, 52 changes within pairs
and 26 unexpected L0 samples to the master NAK cases. It checks
restoration after each failure and varies unrelated high bits on
successful reads.

### Pixel 8 link state result

All 13 pairs read D-state `0` (D0) and LTSSM `0x00`
([Detect.Quiet][zuma-quiet]). This includes the pair after the
15–17 ms PERST delay, the pair with all five setup words applied,
and the first pair after PERST went low again. All 30 reads of
LTSSM enable returned zero. The status samples establish the
disabled baseline. They cannot establish receiver presence or
rule out transitions between samples.

The five setup words matched the [master NAK result](#pixel-8-master-nak-result)
at every checkpoint. One of 182 independent pin samples caught
PERST high with WL_REG_ON high and CLKREQ on function 2. UART
matched all 23 records. The report checker rejected eleven earlier
traces, every single-record omission and 52 missing or invalid
status pairs. Eight subsequent clock and ELBI checks matched the
idle baseline. PMU `0x3ec8` read `0x4c0` after isolation.

After a restart the regular USB image read `0xc0` twice. The
temporary PHY controls were absent. Both boots passed automatic
unlock and a 1 MiB USB echo. The encrypted volume header, slot
flags and all 36 boot ranges matched.

## Root port setup before link training

The [stock sequence][root-setup] writes `1` to ELBI `0x1078`
after master NAK. The NixOS test already holds this setting
during the [powered sequence](#controller-setup-after-perst).
Stock then calls `dw_pcie_setup_rc()` and
[`exynos_pcie_setup_rc()`][zuma-setup] before enabling LTSSM.
Channel 1 on the tested Pixel reports `num-lanes = 1` and
`max-link-speed = 3`. These describe the device tree. No link
speed or width has been negotiated.

The [generic DesignWare setup][dw-setup] in the NixOS kernel also
configures bridge resources and enables bus mastering. Review those
changes separately from speed and timing.

### Local root port snapshot

Use the [release preflight](#one-endpoint-reset-release) on a fresh
temporary USB boot. Keep the UART recording and sample the pins
independently. Run this action once.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-root-port'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect root-port < tools/shiba-wlan-pcie.sh
```

The driver holds PERST low for 100 ms and checks the idle controller
and clocks again. It opens the PHY isolation switch using bit 0
only. WL_REG_ON stays input-low and the PLL stays gated. The driver
makes no DBI writes, requests no retention and never accesses the
endpoint.

Each pass starts and ends with the [capability pointer](#root-port-capability-pointer)
at `0x34`. It must point to `0x40`. The driver checks for a PM capability at `0x40` and
a version 2 PCIe root port capability at `0x70` before reading the
seven words below. It uses fixed offsets throughout. All 22 reads
require the expected PMU and pin state. All-ones responses and any
change between passes fail the test. Require the three DBI records,
the idle clock report and the final PERST input check in order.
Restart into the regular USB kernel after any attempt.

### Pixel 8 root port result

Both passes matched before calibration. The PM header at `0x40`
read `0xc9c35001` and the PCIe header at `0x70` read `0x00420010`.
The last column describes what the [stock code][zuma-setup] writes
using the [Zuma definitions][zuma-fields]. The measurements are
from the temporary NixOS kernel.

| DBI offset | Idle word | Decoded field | Stock setup |
| --- | --- | --- | --- |
| `0x044` | `0x00000008` | D0, [No Soft Reset][pm-csr] set | Writes zero to PM control and status |
| `0x07c` | `0x00736813` | Gen3 ×1, L1 exit encoding `6` | Selects Gen3 and L1 exit encoding `7` |
| `0x098` | `0x00000000` | Completion timeout encoding `0` | Sets bits 3–0 to `5` |
| `0x0a0` | `0x00010003` | Target speed Gen3 | Sets bits 3–0 to `3` |
| `0x8bc` | `0x00000000` | DBI write override off | Enables the override for setup |
| `0xb40` | `0x0000004c` | Auxiliary clock setting | Writes `0x1a` for 26 MHz |
| `0xb44` | `0x000000d2` | L1 substate timing | Writes `0xea` |

The speed fields already match. The upper half of `0x0a0` is Link
Status 2. The auxiliary clock word describes a setting and gives
no independent measurement of the running clock. The PM word alone
does not establish whether bit 3 can change on this controller.

The UART matched all six kernel records. Of 182 pin samples, six
consecutive samples showed PERST driven low. It stayed input-low
otherwise. WL_REG_ON stayed input-low throughout. The driver
verified isolation restored, and eight subsequent clock and ELBI
checks matched the idle baseline.

### Root port and lane controls across calibration

Use a fresh temporary release boot. Complete the [release
preflight](#one-endpoint-reset-release) and the [calibration
prerequisites](#channel-1-phy-shutdown-and-calibration). Choose
only this action. It includes the idle snapshot.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-port-cal'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect port-cal < tools/shiba-wlan-pcie.sh
```

The driver samples the same nine DBI words as the [idle
test](#local-root-port-snapshot), plus the [DesignWare lane
controls][dw-lanes]. Each pass begins and ends with a read of the
capability pointer. The driver checks PERST, WL_REG_ON and PMU
`0x01` before every DBI access.

| Report | Controller and PHY state | DBI reads |
| --- | --- | --- |
| `DBI idle` | Before changing clocks, external PLL gated | Two passes of 13 |
| `DBI cal` | After controller reset and calibration, external PLL running, TCXO selected and PHY input closed | Two passes of 13 |

The two passes in each phase must agree. The full pointer word must
match across both phases. Other fields may change between phases.
The second phase requires the original L2 gate and L1 exit settings
before reset, before calibration and after calibration. The driver
checks the PLL, level, source, input and pending control before each
calibrated pass and once more before shutdown.

The action never writes DBI or releases PERST. Require both reports,
the [calibration shutdown checks](#pixel-8-gen3-calibration-result)
and the final PERST input check. Restart into the regular USB kernel
after any attempt.

### Pixel 8 calibrated root port result

All eleven words matched across controller reset and PHY calibration.
The nine [earlier readings](#pixel-8-root-port-result) also matched
the previous boot. The eight reads of the capability pointer returned
the same word with low byte `0x40`.

| DBI offset | Idle | Calibrated | Fields |
| --- | --- | --- | --- |
| `0x710` | `0x00010120` | `0x00010120` | Lane mode `1`, data link enabled, fast link mode off |
| `0x80c` | `0x000001f0` | `0x000001f0` | Link width `1`, speed change request clear |

The lane fields match [single-lane setup][dw-width] and the data
link enable matches [DesignWare setup][dw-link]. The generic host
helper also [requests a speed change][dw-change]. The clear bit
here is a snapshot before training. The trial left link training
disabled and did not test endpoint traffic or L1 entry.

The PLL, CDR and offset checks returned `1`, `0x10` and `0x80`.
The driver cleared the pending control, skipped analog reads after
PMU `0xc1` and restored isolation to `0xc0`. Of 182 independent pin
samples, 12 consecutive samples showed PERST driven low and the rest
showed input-low. WL_REG_ON stayed input-low. UART matched all 14
kernel records, and eight clock and ELBI checks matched the baseline.

The host model accepts stable changes between phases. It passed 255
fault cases covering resources, early lane reads, the three settings
pairs, calibrated reads, PMU and pin checks. Both shutdown paths
rejected incomplete or inconsistent measurements.

### Root port timing under reset

Start a fresh temporary USB boot with the [release
preflight](#one-endpoint-reset-release) and the [calibration
prerequisites](#channel-1-phy-shutdown-and-calibration). Choose
only this action. Restart into the regular USB image after any
attempt, including a failed write or an incomplete restoration.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-port-timing'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect port-timing < tools/shiba-wlan-pcie.sh
```

The driver requires all eleven [calibrated root port
words](#pixel-8-calibrated-root-port-result) to match in both the
idle and calibrated phases. It keeps the PHY input closed, Wi-Fi
off and PERST asserted. It checks both pins, PHY isolation bypass
and LTSSM enable before each write. Only the two dedicated timing
words may change. The [stock setup][zuma-setup] enables the DBI
write override earlier. This test requires it to stay clear.

The successful path takes seven pairs of calibrated samples. It
takes one pair before the first write, one after each of four
writes and a fresh pair before each restore. Each pair includes all
eleven words and brackets each pass with the capability pointer.
If the auxiliary setting fails verification the driver skips the
L1 request. It unwinds attempted changes in reverse order, even
after a read error. Each restore gets at most two attempts. A
changed peer word or an unexpected bit outside the requested
change blocks the write. A retry counts as a failed trial even
when the original value returns.

The host model exercised both shutdown paths and 1,673 fault cases,
including changed baselines, pin and PMU failures, lost reads,
partial writes, stuck restores and changes to the write override.
The report checker requires the measured baselines, the timing
record, a complete shutdown and the final PERST check.

### Pixel 8 timing result

The controller accepted both stock settings with the [DBI write
override][dw-override] off. The driver verified each transition
before PHY shutdown. All other sampled words matched the previous
calibration run.

| After calibration | Auxiliary clock `0xb40` | L1 timing `0xb44` | Override `0x8bc` |
| --- | --- | --- | --- |
| Initial pair | `0x4c` | `0xd2` | `0` |
| Request 26 MHz | `0x1a` | `0xd2` | `0` |
| Request L1 timing | `0x1a` | `0xea` | `0` |
| Restore L1 timing | `0x1a` | `0xd2` | `0` |
| Restore auxiliary setting | `0x4c` | `0xd2` | `0` |

The UART matched all 15 kernel records. Of 182 pin samples, 15
consecutive samples showed PERST driven low. It stayed input-low
otherwise. WL_REG_ON stayed input-low. After shutdown the driver
observed PMU `0xc1`, skipped analog reads and verified isolation at
`0xc0`. Eight subsequent clock and ELBI checks matched the baseline.
These are register readbacks. Clock frequency, L1 entry and link
training remain unmeasured.

## Bridge configuration under reset

Use a fresh release test boot and the [release preflight](#one-endpoint-reset-release).
Keep Wi-Fi off and hold PERST low. This action runs the existing PHY
reset, calibration and shutdown sequence. All DBI accesses are reads.
The driver checks the local root port only. It never probes BAR sizes,
selects a viewport, enumerates devices or enables link training.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-bridge'
ssh "$pixel" 'dmesg | grep shiba-wlan-pcie'
ssh "$pixel" sh -s -- --expect bridge < tools/shiba-wlan-pcie.sh
```

The driver reads the capability pointer, eleven root port words,
fourteen Type 1 header words, the three [outbound region controls][zuma-atu]
and the pointer again. It checks isolation and both GPIOs before each
access. A non-bridge header, an all-ones read or a difference within
either pair stops the test. The two phases can differ. The first
pair precedes PHY reset and the second follows calibration with the
PHY input closed. The [enable bit][zuma-atu-enable] is bit 31.
The stock driver uses region 0 for [configuration transactions][zuma-cfg0]
and regions 1 and 2 for memory.

The host model checks the read order and values across both shutdown
paths. Its 534 failure cases include resource failures, lost isolation
or radio state checks, all-ones reads, changed samples and incorrect
header types. The report checker requires all eight bridge records
in addition to the two root port reports and a complete shutdown.

### Pixel 8 bridge result

All 28 sampled words matched before and after PHY calibration.
The header type was 1 even though the class code was still zero.
The command word was zero in all four passes.

| Local DBI offsets | Readback in both phases | Interpretation |
| --- | --- | --- |
| `004` | `00100000` | Status `0010`, I/O and memory decoding and bus mastering off |
| `008`, `00c` | `00000001`, `00010000` | Revision 1, class 0, Type 1 header |
| `010`, `014` | `00000004`, `00000000` | 64-bit memory BAR with base zero |
| `018` | `00000000` | Primary, secondary and subordinate bus numbers zero |
| `01c`, `030` | `00000000`, `00000000` | I/O base and limit fields zero |
| `020` | `00000000` | Memory base and limit fields zero |
| `024`, `028`, `02c` | `00010001`, `00000000`, `00000000` | 64-bit prefetchable range, address fields zero |
| `038`, `03c` | `00000000`, `000001ff` | ROM disabled, bridge control zero |
| `300004`, `300204`, `300404` | All zero | Three stock outbound regions disabled |

Zero base and limit fields can encode a nonempty range. The command
bits establish the decode state. This test leaves the inbound address
translation and endpoint configuration unknown.

UART matched all 22 kernel records. In 182 independent pin samples,
PERST was driven low for 16 consecutive samples and input-low
otherwise. WL_REG_ON stayed input-low. Shutdown returned PMU
`0x3ec8` from `0xc1` to `0xc0`. Eight subsequent clock and
ELBI checks matched the isolated baseline.

### First training attempt

Keep the [generic host setup][dw-setup] out of this test. It would
assign buses and enable memory, I/O and bus mastering. The first
question is whether the link can reach L0 without those changes.

1. Repeat the local bridge checks in the powered sequence under
   reset and again after release. Stop before training if the
   command bits, bus numbers or any outbound enable bit has changed.
   Require D0, Detect.Quiet and training disabled.
2. Enable training once at ELBI `0x054`. Record transitions in
   the low six bits of `0x2c8`. Use the [stock limit][zuma-limit]
   of 4,800 [polls][zuma-poll] at 10–12 µs requested sleep per
   poll and a 100 ms elapsed time check. Stop at [L0][zuma-l0]
   (`0x11`), a failed check or timeout. Skip retries and all
   endpoint transactions.
3. Test the same stop procedure for success and failure. Follow
   the [stock timeout ordering][zuma-stop] by asserting PERST
   before disabling training. Verify reset low, enable zero and
   the link state before restoring setup. Accept two consecutive
   D0 and Detect.Quiet samples. After L0 only, also accept 100
   identical D0 and [Pre-Detect.Quiet][zuma-pre-detect] samples.
   Check the accepted state on both passes of each of the six
   rollback pairs. On an unconfirmed stop,
   skip setup restoration, shut off the radio and use the recovery boot.
   Check PMU, clocks, pins and UFS again after shutdown.

Use the [release preflight](#one-endpoint-reset-release) with
USB-Cereal recording, a verified return image and a fresh USB boot.
The driver checks the local command and status word, header type,
bus numbers, bridge control and three outbound controls twice under
reset and twice after the five powered setup writes. It also
requires D0 and Detect.Quiet at every checkpoint before training.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-train'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect train < tools/shiba-wlan-pcie.sh
```

`--expect train` requires L0 and a verified stop. A completed
observation can time out. Use `--expect train-timeout` for that
report without repeating the action. The packed path records the
first 16 sampled states with consecutive repeats removed, one byte
per state, left to right. The count includes the first sample.
Polling can miss intermediate states. Restore the regular USB image
after either outcome to clear the retained PMU request.

On failure, the driver reports the last training state separately
from the stop samples. Each three-digit stop value packs the two
D-state bits into the first digit and the six LTSSM bits into the
last two. The transition count excludes the first sample. The quiet
count includes every D0 and Detect.Quiet pair, even if isolated.
The error handler uses saved samples only.

The host model runs 347 simulated training boots, including L0
on the first and later reads, both timeout limits, a truncated path,
an unstable stop, a stuck controller, and failures in bridge,
power, pin and status checks. It checks reset before disable and
blocks setup writes if the stop fails. For Pre-Detect.Quiet it
injects an LTSSM or D-state mismatch at each of the 100 stop
samples and a state change at each of the 12 rollback reads.
It also rejects Pre-Detect.Quiet after a training timeout.

### Pixel 8 training result

With the command word clear and all three sampled outbound controls
disabled, the Pixel reached [L0][zuma-l0] on the second poll.
The endpoint was neither enumerated nor configured. The later
[route test](#pixel-8-route-result) measured speed and lane width.

On the first run the driver asserted PERST and read training
disabled on all 100 stop checks. It never saw two consecutive
samples showing both D0 and Detect.Quiet. On timeout it restored
PMU isolation but skipped controller and PHY clock restoration.
Independent pin sampling saw PERST high in 3 of 182 samples.
Both PERST and WL_REG_ON ended low. UART matched all 24 records.
A fresh regular USB boot restored the original 27 clock readings
and ELBI state, with PMU `0x3ec8` back at `0xc0` twice.

The first report saved the last training state but omitted the
stop states. In particular, `last=11` describes training. It
cannot show whether L0 persisted after disable.

On a fresh boot the same sequence sampled Polling.Active (`02`)
then L0 (`11`). The added stop report recorded D0 and
Pre-Detect.Quiet (`005`) in all 100 samples, with zero transitions.
The enable register read zero throughout. Both [Zuma][zuma-pre-detect]
and [DesignWare][dw-pre-detect] identify this state as distinct
from Detect.Quiet (`00`). The original stop check required
`00`, so it again skipped setup restoration. UART matched all
26 records. The regular USB reboot restored the baseline.

On the third boot the Pixel again sampled Polling.Active then L0
in two polls. With PERST asserted and training disabled, all 100
stop samples and all 12 reads during restoration showed D0 and
Pre-Detect.Quiet. The driver restored all five ELBI settings,
returned the PHY to isolation and left PMU `0x3ec8` at `0x4c0`.
All eight subsequent checks of the 27 clocks and ELBI registers
matched the isolated baseline on the same boot.

The independent pin capture showed PERST high in 3 of 182 samples.
PERST and WL_REG_ON ended low. All 24 kernel records matched UART,
UFS stayed active and a 1 MiB USB transfer passed. The regular
USB reboot cleared the retained bit. Both reads of PMU `0x3ec8`
returned `0xc0`. All 36 boot ranges and slot flags were unchanged.

### Local link and configuration window

The stock driver [waits for speed negotiation][zuma-speed] before
it reads [Link Control and Status][zuma-link-stat] at local DBI
offset `0x80`. Reaching L0 alone does not establish the final speed.
The [vendor and device ID read][zuma-vendor] uses bus 1, device 0,
function 0. The driver [asserts transfer pending][zuma-other-read],
programs [outbound region 0][zuma-cfg0] and reads the configuration
aperture. The [bus encoding][zuma-bdf] makes the target `0x01000000`.
Regions 1 and 2 serve memory transactions and are separate.

The route action uses the [training preflight](#first-training-attempt)
and shares its one attempt per boot. After L0 it waits 100–101 ms
and checks the **local** side twice. It leaves the bus numbers
and all translation registers untouched. It never maps the
configuration aperture.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-route'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect route < tools/shiba-wlan-pcie.sh
```

Before and after each pass the driver requires D0, L0, transfer
pending set, a clear command word, no bus assignment and all
three outbound regions disabled. The two reads of link status
must agree on Gen1–3, one lane and training complete. Both reads
of the [seven region 0 words][zuma-atu0-fields] must match. The
report lists base and target as low/high. The same stop checks
apply on exit. Return to the regular USB image to clear PMU bit 10.

### Pixel 8 route result

Both local reads of `0x80` returned `0x30110000` after L0. The
upper half reports Gen1 ×1, training complete and data link active.
The earlier Gen3 ×1 result describes what the port advertises.
The test did not request a speed change. Both reads of the
primary, secondary and subordinate bus numbers returned zero.

| Region 0 fields | Values in both passes |
| --- | --- |
| Control 1 and control 2 | `00000000`, `00000000` |
| Lower and upper base | `00000000`, `00000000` |
| Limit | `00000fff` |
| Lower and upper target | `00000000`, `00000000` |

All 100 stop samples and all 12 rollback reads showed D0 and
Pre-Detect.Quiet. PERST was high in 8 of 182 independent samples.
All 26 records matched UART. Eight subsequent clock and controller
checks matched the isolated baseline. The host model covered 79
boots, including faults at each of 60 local reads.

### One endpoint ID read

Use the [release preflight](#one-endpoint-reset-release) on a fresh
temporary boot. Keep the regular USB image ready. A failed PCIe
transaction could hang the phone. The polling deadline for training
cannot bound a single CPU access to the configuration aperture.

The ID test reserves the `0x2000`-byte configuration resource before
powering the PHY and requests a PCI configuration mapping for the
first 32-bit word. It repeats the route test. It requires the
[measured state](#pixel-8-route-result), including link word
`0x30110000`, zero bus numbers, region 0 limit `0xfff` and all
other region 0 words zero.

| Local register | Temporary value | Purpose |
| --- | --- | --- |
| DBI `018` | `00010100` | Secondary and subordinate bus 1 |
| DBI `300008` | `60ffe000` | First page of the aperture |
| DBI `300010` | `60ffefff` | Inclusive limit for one function |
| DBI `300014` | `01000000` | Bus 1, device 0, function 0 |
| DBI `300000` | `00000004` | Type 0 configuration request |
| DBI `300004` | `80000000` | Enable outbound region 0 |

This narrows the [stock configuration window][zuma-cfg0] to 4 KiB.
Both upper address words stay zero. The driver verifies every write
and checks the whole route before enabling it, before the read and
again after the read. It reads offset zero once. It leaves memory
decoding and bus mastering off and never writes endpoint registers.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-id'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect id < tools/shiba-wlan-pcie.sh
```

Rollback covers even a write with failed readback. It disables the
window first, checks that it is disabled before changing each field
and restores the bus numbers last. An uncertain disable blocks
retargeting. Only complete restoration and a verified stop can yield
a successful report. Reboot to the regular USB image after the test.

The host model runs 274 simulated boots. It checks dropped writes
at all six setup and six rollback steps, 225 local read failures,
20 power check failures, absent or busy resources, mapping failure,
an unexpected initial state and unavailable ID responses.

### Pixel 8 endpoint ID result

The temporary NixOS kernel reached L0 on poll two and reported
the same Gen1 ×1 link and idle region as the route test. A single
32-bit read returned `0x444414e4`. The low half is Broadcom vendor
`14e4` and the high half is device `4444`, matching GrapheneOS.

```text
CFG0 01:00.0 id=444414e4 reads=1 restored=1
```

The driver verified the restored bus and window before asserting
PERST. All 100 stop samples and 12 rollback reads matched D0 and
Pre-Detect.Quiet. UART matched the 27 kernel records. The pin
capture showed PERST high in 8 of 182 samples. Eight subsequent
checks of controller setup and clocks matched the isolated baseline.
UFS stayed active and a 1 MiB USB transfer passed.

The driver selected the device address explicitly. Linux did not
register a host bridge or enumerate the device.

### Endpoint header check

Use the same [release preflight](#one-endpoint-reset-release)
and [configuration window](#one-endpoint-id-read) on a fresh USB
boot. The driver maps the first 16 bytes of function `01:00.0` and
reads the following four aligned words twice in order. It checks
the full route before the first read and after each read.

| Offset | Fields | Conditions for continuing |
| --- | --- | --- |
| `00` | Device and vendor ID | `444414e4` |
| `04` | Status and command | I/O, memory decoding and bus mastering all off |
| `08` | Class and revision | Class `028000` |
| `0c` | BIST, header type, latency and cache line size | Single-function Type 0 header |

The two samples of each full word must agree. Any failed check
ends endpoint access and starts the same rollback as the ID test.
BAR0 starts at `10` and stays outside the read list. The driver
never writes configuration space on the endpoint.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-header'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect header < tools/shiba-wlan-pcie.sh
```

Return to the regular USB image after the test to clear the
retained PMU bit. The host model checks 531 simulated boots,
including a failure at each of 449 local reads, 34 power checks,
12 writes and eight endpoint reads. It also exercises mismatches
on the second pass and checks that no further endpoint access
follows a failed check.

### Pixel 8 endpoint header result

The temporary NixOS boot reached L0 on the second poll. After
100 ms the link still reported Gen1 ×1. Both passes returned
the same four words at `01:00.0`.

| Offset | Value | Interpretation |
| --- | --- | --- |
| `00` | `444414e4` | Broadcom `14e4:4444` |
| `04` | `00100000` | Command zero, status advertises a capability list |
| `08` | `02800003` | Network controller class `028000`, PCI revision `03` |
| `0c` | `00000000` | Single-function Type 0 header |

The ID and class match GrapheneOS. The PCI revision is a separate
field from the chip revision reported by Broadcom's Android driver.
No capability pointer, capability record or BAR was accessed.

```text
CFG0 01:00.0 id=444414e4 cmdstat=00100000 classrev=02800003 misc=00000000 passes=2 reads=8 restored=1
```

The driver restored the bus numbers and outbound window before
asserting PERST. All 100 stop samples and six pairs of rollback
reads showed D0 and Pre-Detect.Quiet. The pin capture showed PERST
high in 8 of 182 samples. UART matched all 27 kernel records.
Eight checks of controller setup and clocks matched the isolated
baseline. UFS stayed active and a 1 MiB USB transfer passed.

### Type 0 inventory

Use the [release preflight](#one-endpoint-reset-release) and the
[temporary CFG0 route](#one-endpoint-id-read) on a fresh USB boot.
The driver reads 12 aligned words twice at `01:00.0`. Each pass
must reproduce the [observed header](#pixel-8-endpoint-header-result)
before the first BAR read. This includes a zero command register
and the capability list flag in the status register.

| Offsets | Fields |
| --- | --- |
| `00`, `04`, `08`, `0c` | ID, command and status, class and revision, header type |
| `10`, `14`, `18`, `1c`, `20`, `24` | BAR0 through BAR5, including any upper words |
| `2c` | Subsystem vendor and device IDs |
| `34` | Capability list pointer |

The driver skips the CIS pointer and expansion ROM. It requires an
aligned capability pointer between `40` and `fc`, with the upper
three bytes zero. It never follows the pointer. An all-ones reply,
changed word or failed route check stops further endpoint access.
The driver publishes the values only after restoring the route and
verifying shutdown.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-inventory'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect inventory < tools/shiba-wlan-pcie.sh
```

Restart into the regular USB image to clear the retained PMU bit.
The host model covers 1,108 simulated boots, including a failure at
each of 961 local reads, 66 power checks, 12 controller writes and
24 endpoint reads. It checks the order of the accesses, each possible
second-pass mismatch and the number of reads before each refusal.

### Pixel 8 inventory result

The Pixel reached L0 on poll two. The link still reported Gen1 ×1
after 100 ms. Both passes returned identical data, including the
same four header words as the previous boot.

```text
CFG0 01:00.0 id=444414e4 cmdstat=00100000 classrev=02800003 misc=00000000 passes=2 reads=24 restored=1
CFG0 bars=00000004/00000000/00000004/00000000/0000000c/00000000 subsys=439814e4 cap=00000048
```

| Offsets | Interpretation |
| --- | --- |
| `10` and `14` | BAR0, 64-bit memory, non-prefetchable, base zero |
| `18` and `1c` | BAR2, 64-bit memory, non-prefetchable, base zero |
| `20` and `24` | BAR4, 64-bit memory, prefetchable, base zero |
| `2c` | Broadcom subsystem vendor `14e4`, subsystem device `4398` |
| `34` | First conventional capability at `48`, contents untested |

Each [64-bit memory BAR][bar-fields] consumes two words. The
set bits are type and prefetch flags. All three address fields
were zero and the test did not determine any sizes. The subsystem
device value agrees with the chip number from the Android driver.
The PCI device ID remains `4444`.

The current [brcmfmac resource setup][brcmf-resources] maps PCI
resource 0 for registers and resource 2 for device memory. Its
local variable `bar1_addr` refers to resource 2. It also enables
bus mastering. This trial did none of those operations. The role
of BAR4 on the BCM4398 remains open.

The controller restored the bus numbers and outbound region before
asserting PERST. All 100 stop samples and six rollback pairs showed
D0 and Pre-Detect.Quiet. PERST was high in 8 of 182 pin samples.
UART matched the 28 records. Eight sets of clock and controller
checks matched the isolated baseline. UFS stayed active and the
1 MiB USB transfer passed.

[bar-fields]: https://git.4ray.co/jean/linux-shiba/src/commit/e80c96e476822f3cc3340f15359f67bec45e6cfd/include/uapi/linux/pci_regs.h#L96
[brcmf-resources]: https://git.4ray.co/jean/linux-shiba/src/commit/e80c96e476822f3cc3340f15359f67bec45e6cfd/drivers/net/wireless/broadcom/brcm80211/brcmfmac/pcie.c#L1787

### Conventional capability list

Use the [release preflight](#one-endpoint-reset-release) on a fresh
USB boot. Each of two passes must reproduce all 12 words of the
[reset inventory](#pixel-8-inventory-result) before following the
pointer at `34`. Start at `48` and read only the first aligned
32-bit word of each conventional capability. The low byte identifies
the capability. The next byte gives the following offset, with zero
marking the end. The upper half depends on the capability type.

The driver limits each pass to 12 headers in the first 256 bytes.
It rejects offsets outside `40`–`fc`, misalignment, repeated offsets,
all-ones replies and IDs `00` and `ff`. A backward link to an unseen
offset is valid. The driver checks the route after each read. On the
second pass it compares the full word before following the next link.
Failure stops endpoint reads and starts controller rollback.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-caps'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect caps < tools/shiba-wlan-pcie.sh
```

The checker reconstructs the chain from the recorded offsets and
words. The total read count must equal 24 plus twice the number of
headers. Return to the regular USB image to clear the retained PMU bit.
The host model exercises 1,981 simulated boots, including errors
at each of the 48 reads of a maximum-length list and changes during
the second pass. The test leaves power states, interrupts, decoding
and bus mastering under the same constraints as the inventory test.

### Pixel 8 endpoint capability result

On the temporary NixOS boot the link reached L0 on the second poll
and negotiated Gen1 ×1. Both passes returned the same reset inventory
and four [conventional capability headers][cap-ids]. The 32 reads
consisted of 12 inventory words and four capability words per pass.

```text
CFG0 01:00.0 id=444414e4 cmdstat=00100000 classrev=02800003 misc=00000000 passes=2 reads=32 restored=1
CFG0 bars=00000004/00000000/00000004/00000000/0000000c/00000000 subsys=439814e4 cap=00000048
CFG0 cap offset=48 word=fe035801
CFG0 cap offset=58 word=008a6805
CFG0 cap offset=68 word=0038ac09
CFG0 cap offset=ac word=00020010
```

| Offset | Next | Capability | Advertised fields |
| --- | --- | --- | --- |
| `48` | `58` | [Power management][cap-pm] | Version 3, D1 and D2 support, PME from D0 through D3cold |
| `58` | `68` | [MSI][cap-msi] | Disabled, 64-bit addressing, up to 32 messages, no per-vector masking |
| `68` | `ac` | [Vendor-specific][cap-vendor] | Length `38` hex (56 bytes) |
| `ac` | End | [PCI Express][cap-pcie] | Version 2 capability, endpoint type |

The [MSI count calculation][cap-count] gives 32 from the upper
halfword `008a`. There is no MSI-X entry. No vector was allocated.
The PCI Express capability version does not describe the negotiated
link speed. Power-state changes, wake signals and interrupt delivery
remain untested. The host controller has its own
[interrupt routing](#channel-1-interrupt-routing).

The controller restored the bus numbers and outbound region before
asserting PERST. All 100 stop samples and six rollback pairs showed
D0 and Pre-Detect.Quiet. PERST was high in 8 of 182 pin samples.
UART matched all 32 records. Eight sets of controller and clock
checks matched the isolated baseline. UFS remained active and
a 1 MiB USB transfer passed.

[cap-ids]: https://git.4ray.co/jean/linux-shiba/src/commit/feb910d51d8b159ddfd9c67febc2b996df648f38/include/uapi/linux/pci_regs.h#L215
[cap-pm]: https://git.4ray.co/jean/linux-shiba/src/commit/feb910d51d8b159ddfd9c67febc2b996df648f38/include/uapi/linux/pci_regs.h#L247
[cap-msi]: https://git.4ray.co/jean/linux-shiba/src/commit/feb910d51d8b159ddfd9c67febc2b996df648f38/include/uapi/linux/pci_regs.h#L315
[cap-count]: https://git.4ray.co/jean/linux-shiba/src/commit/feb910d51d8b159ddfd9c67febc2b996df648f38/drivers/pci/msi/msi.c#L493
[cap-vendor]: https://git.4ray.co/jean/linux-shiba/src/commit/feb910d51d8b159ddfd9c67febc2b996df648f38/drivers/vfio/pci/vfio_pci_config.c#L1350
[cap-pcie]: https://git.4ray.co/jean/linux-shiba/src/commit/feb910d51d8b159ddfd9c67febc2b996df648f38/include/uapi/linux/pci_regs.h#L483

### Channel 1 interrupt routing

The running NixOS device tree on this Pixel routes the controller to
the GICv3 at `10400000`. Its six unnamed interrupt specifiers select
level-high SPIs 439, 441, 442, 443, 444 and 445 in decimal. These
are GIC SPI indices. Linux assigns its own IRQ numbers. The legacy
interrupt map also selects SPI 439. The strings `use-msi` and
`support-msi64-addressing` are both `true`. The node has no
`separated-msi`, `msi-parent` or `msi-map`.

With [separate MSI disabled by default][zuma-msi-default], stock
[requests interrupt index 0][zuma-irq-port] for controller events
and skips the five separate MSI lines. The [handler][zuma-irq-ack]
reads and acknowledges all three ELBI status registers. For
[IRQ2 bit 17][zuma-irq-bits], it [dispatches MSI][zuma-msi-dispatch]
through `dw_handle_msi_irq()` and then runs its mask and unmask
sequence to handle pending messages.

Stock [prevents the core from installing a second handler][zuma-msi-host].
The [DesignWare host code in this tree][dw-msi-handler] can fall back
to interrupt index 0 without an explicit MSI IRQ. A future host
driver needs one owner for this line that handles controller status
and dispatches MSI. The USB test never installed an IRQ handler or
enabled messages. This routing analysis still needs a delivery test.

[zuma-msi-default]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#2101
[zuma-irq-port]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#5285
[zuma-irq-ack]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3290
[zuma-irq-bits]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.h#27
[zuma-msi-dispatch]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3362
[zuma-msi-host]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#2153
[dw-msi-handler]: https://git.4ray.co/jean/linux-shiba/src/commit/feb910d51d8b159ddfd9c67febc2b996df648f38/drivers/pci/controller/dwc/pcie-designware-host.c#L322

## Sizing the memory BARs

Use a fresh temporary USB boot with the [release preflight](#one-endpoint-reset-release).
This action makes the first temporary writes to `01:00.0`. It requires
the [same 32 reads](#pixel-8-endpoint-capability-result), including
both exact copies of the four capability headers. The bridge route
and link checks stay active. No PCI driver owns the endpoint.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-bars'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect bars < tools/shiba-wlan-pcie.sh
```

Follow the [PCI core order][size-bars] for the six 32-bit words at
`10` through `24`. Leave the expansion ROM and command register alone.
For each word the driver checks the original value and requires
`cmdstat=00100000` with I/O, memory decoding and bus mastering off.
It writes all ones, reads the mask and immediately writes back the
saved value before interpreting the mask. It verifies the restored
word and command/status before continuing.

For this endpoint, require the low four attribute bits to survive
and the address bits to be contiguous across the pair. The upper
word can read as all ones. An unchanged word is ambiguous, so the
test refuses it, including an upper word that stays zero. The low
address mask must give a power of two below 4 GiB. The driver
rereads all six original words together and checks command/status
once more to catch a later write changing an earlier word. That
adds 37 reads and 12 writes to the 32 preflight reads.

A failed check stops further sizing and enters the existing route
rollback and reset path. A failed restoration cannot certify the
endpoint state. Only accept a complete report after shutdown and
return to the regular USB image to clear the retained PMU bit.
The host model exercised 2,522 simulated boots, including dropped
probe and restore writes at every word, changes on each of the 37
reads, malformed masks and faults during the local route checks.

### Pixel 8 BAR sizing result

On the temporary NixOS boot the link reached L0 on poll two at
Gen1 ×1. The first 32 reads matched the [capability result](#pixel-8-endpoint-capability-result)
exactly. The additional record covers the sizing and restoration reads.

```text
CFG0 masks=ffff0004/ffffffff/ffc00004/ffffffff/fff0000c/ffffffff reads=37 writes=12 restored=6
```

Combine each pair low word first, clear the low four flags and
take the [lowest set bit][bar-size-bit] as the size in bytes.
The live device tree gives the CPU and PCI the same memory range
of `60000000`–`60feffff`. The following layout is a fit check.
The test assigned no addresses and issued no memory transactions.

| BAR | Memory type | Size and alignment | Example inclusive range |
| --- | --- | --- | --- |
| 2 | Non-prefetchable | 4 MiB | `60000000`–`603fffff` |
| 0 | Non-prefetchable | 64 KiB | `60400000`–`6040ffff` |
| 4 | Prefetchable | 1 MiB | `60500000`–`605fffff` |

The three resources total `0x510000` bytes. With the
[1 MiB bridge granularity][bridge-align], the first two fit in
5 MiB and the last in another 1 MiB. A single non-prefetchable
window also fits in 6 MiB with BARs ordered 2, 4, 0. Either
arrangement leaves `0x9f0000` bytes before the end of the host
window. The configuration aperture starts separately at `60ffe000`.
These examples exclude any expansion ROM and other devices.

The driver verified all six original words, command/status,
bus numbers and the configuration route before stopping the link.
The 100 stop samples and six rollback pairs showed D0 and
Pre-Detect.Quiet. PERST was high in 7 of 182 independent pin samples.
UART matched all 33 records. Eight clock and controller checks
matched the isolated baseline. UFS stayed active.

Both USB boots unlocked automatically and passed the 1 MiB echo.
After the return to the regular image, the temporary controls
were absent and PMU `3ec8` read `000000c0` twice. The encrypted
volume header, slot flags and 36 boot ranges matched the baseline.

### Outbound memory coverage

The [Google link setup][zuma-config-mem] calls a [memory helper][zuma-mem-limit]
that sets the [region 1 limit][zuma-atu1-fields] at DBI `300210`
to the window base plus `0x1fffff`. The local downstream module build
uses the same value. For this device tree that covers only
`60000000`–`601fffff`. BAR2 alone needs twice that span.
The separate [region 2 helper][zuma-btl] targets BTL. We have no
live measurement of the final Android memory routes.

In this Linux tree, [DesignWare setup][dw-bar-setup] enables
bridge decoding and bus mastering. It calls the [iATU helper][dw-bar-atu]
for the default child configuration operations or ECAM. Without ECAM
the helper reserves region 0 for configuration and maps memory from
region 1 onward. It can split the resource at the controller limit.
It also disables existing inbound and outbound windows first.
The [downstream driver installs custom child operations][zuma-child].
A port using custom operations without ECAM needs an explicit
memory translation plan.

[bar-size-bit]: https://git.4ray.co/jean/linux-shiba/src/commit/c0786405336560e33bba2d0c6082e5c1c96c35cf/drivers/pci/probe.c#L95
[bridge-align]: https://git.4ray.co/jean/linux-shiba/src/commit/c0786405336560e33bba2d0c6082e5c1c96c35cf/drivers/pci/setup-bus.c#L1034
[dw-bar-setup]: https://git.4ray.co/jean/linux-shiba/src/commit/c0786405336560e33bba2d0c6082e5c1c96c35cf/drivers/pci/controller/dwc/pcie-designware-host.c#L1141
[dw-bar-atu]: https://git.4ray.co/jean/linux-shiba/src/commit/c0786405336560e33bba2d0c6082e5c1c96c35cf/drivers/pci/controller/dwc/pcie-designware-host.c#L886
[zuma-config-mem]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3798
[zuma-mem-limit]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#1661
[zuma-atu1-fields]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.h#307
[zuma-btl]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#1739
[zuma-child]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3235

### Bridge and outbound memory registers

Use the [release preflight](#one-endpoint-reset-release) on a fresh
USB boot. This test powers and trains the link once, as in the
[route test](#local-link-and-configuration-window). It reads the
local bridge and translation registers without programming them.
It never maps endpoint configuration space or the PCI memory range.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-windows'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect windows < tools/shiba-wlan-pcie.sh
```

Take two samples under PERST, two after release with link training
still disabled and two after 100 ms in L0. Each sample covers
18 words at the following DBI offsets.

| Offsets | Fields in register order |
| --- | --- |
| `020`–`02c` | Memory base/limit, prefetchable base/limit, upper prefetchable base and limit |
| `300200`–`300218` | Region 1 control 1 and 2, base low/high, limit, target low/high |
| `300400`–`300418` | Same [seven fields][zuma-atu1-fields] for region 2 |

Every word must agree with the first sample. Reject all-ones
reads and any nonzero control 2. The existing training checks
require clear bridge command bits, no bus assignment and all three
observed outbound regions disabled. Only the L0 passes sample
the full [region 0 register set](#pixel-8-route-result).
Return to the regular USB image after capture to clear PMU bit 10.

The host model covers 289 boots, including an error at each of
108 window reads, changes at each of 90 comparison points and
an enabled control at all 12 region checks. It checks that a
refusal under reset stops before release, a refusal after release
prevents training and a failure in L0 still runs the stop sequence.

### Pixel 8 memory window result

All six samples matched across reset, release and L0. The link
reached L0 on poll two and negotiated Gen1 ×1. Link status and
the seven region 0 words matched the previous configuration test.

```text
Route memory=00000000 pref=00010001 upper=00000000/00000000 reset=2 released=2 link=2
Route ATU1 ctrl=00000000/00000000 base=00000000/00000000 limit=00000fff target=00000000/00000000
Route ATU2 ctrl=00000000/00000000 base=00000000/00000000 limit=00000fff target=00000000/00000000
```

The bridge memory fields match the [earlier reset readings](#bridge-configuration-under-reset).
The two one bits in `00010001` mark the [64-bit prefetchable range][window-types].
The encoded address fields were zero. The bridge command word and
both region enables stayed clear at the checkpoints. The low limit
`00000fff` is the idle readback. The test establishes neither the
maximum region size nor the final mapping used by Android.

The [DesignWare detection routine][window-detect] writes test
targets in both directions. It also writes zero to the region 0
limit before deriving alignment from its readback. This test
skipped those writes. The [outbound setup helper][window-enable]
programs base, inclusive limit and target before enabling a region.
The [disabled region test](#staging-a-disabled-memory-region)
uses the same order for the three low address words.

PERST was high in 8 of 182 independent samples. All 100 stop
samples and six rollback pairs showed D0 and Pre-Detect.Quiet.
UART matched all 29 records. Eight follow-up clock and controller
checks matched the isolated baseline. UFS stayed active.

Both boots unlocked automatically and passed the 1 MiB USB echo.
The regular USB image returned with all PHY test controls absent
and two PMU readings of `000000c0`. The slot flags, encrypted
volume header and 36 boot ranges were unchanged.

[window-types]: https://git.4ray.co/jean/linux-shiba/src/commit/3a8ed5d5559a17c7c7a9e019dd98860df0513781/include/uapi/linux/pci_regs.h#L148
[window-detect]: https://git.4ray.co/jean/linux-shiba/src/commit/3a8ed5d5559a17c7c7a9e019dd98860df0513781/drivers/pci/controller/dwc/pcie-designware.c#L934
[window-enable]: https://git.4ray.co/jean/linux-shiba/src/commit/3a8ed5d5559a17c7c7a9e019dd98860df0513781/drivers/pci/controller/dwc/pcie-designware.c#L533

### Staging a disabled memory region

Use a fresh release-test USB boot and the [bridge comparison](#bridge-configuration-under-reset)
preflight. Check the live device tree first. The 6 MiB
[BAR layout](#pixel-8-bar-sizing-result) must fit within the identity
range `60000000`–`60feffff` and stay clear of the configuration aperture.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-atu-stage'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect atu-stage < tools/shiba-wlan-pcie.sh
```

The controller runs the bridge comparison under reset and checks the
clock, pins, PMU and link training control. With Wi-Fi off, it checks
the bridge memory registers and all seven words of each of the three
outbound regions against the idle readings twice. The only writes to
the address translation unit (ATU) are to region 1.

| DBI offset | Field | Idle | Staged |
| --- | --- | --- | --- |
| `300208` | Low base | `00000000` | `60000000` |
| `300210` | Inclusive limit | `00000fff` | `605fffff` |
| `300214` | Low target | `00000000` | `60000000` |

The driver checks the full register set after each forward write,
repeats the complete staged check, then restores target, limit and
base in that order. It verifies each restoration immediately and the
complete idle state twice. The enable bits, both upper address words
and the bridge command remain clear. No endpoint space is mapped.

Cleanup includes the last attempted write. It accepts an idle word
and restores only a known staged value while the guards still pass.
A failed undo gets one guarded retry and still fails the trial.
Treat an unconfirmed restoration as a reason to restart immediately.
The host model injects failures at 358 reads and 19 guard calls,
drops each of the six writes and checks that cleanup stops if a
region becomes enabled or a different target appears.

### Pixel 8 disabled region result

The root port accepted the full 6 MiB range on a temporary USB boot.
The driver verified three pairs of readings, covering the initial
state, the staged addresses and the restored state.

```text
DBI ATU1 base=60000000 limit=605fffff target=60000000 enable=0 pairs=3 restored=1
```

The other 22 records matched the [bridge comparison](#pixel-8-bridge-result)
exactly. Serial and the kernel log agreed on all 23 records. PERST
stayed low in 182 independent samples, including 17 as a driven
output. WL_REG_ON remained an input reading low. Eight checks after
the test matched the original clocks, reset and link controls. PHY
isolation returned to `000000c0` without a retained PMU request.

This verifies address register readback and rollback with the region
disabled. The next test also exercises the enable bit.

### Enabling region 1 under reset

Use a fresh release-test USB boot. Repeat the [preflight and range
checks](#staging-a-disabled-memory-region). Choose only this action.
It includes staging and consumes the same one-shot request.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-atu-toggle'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect atu-toggle < tools/shiba-wlan-pcie.sh
```

The [stock region 1 setup][zuma-mem-limit] writes the enable bit last.
The USB test uses the full 6 MiB layout. After the staged checks
it writes `80000000` once to DBI `300204` and polls for that exact
value up to five times. A zero allows a short wait of 10–20 µs.
Any other value fails immediately. Link training remains off.

The test repeats the full register checks twice with the region
enabled, then writes [zero to disable][window-disable] even if enable
timed out. It verifies the control word immediately and checks the
complete staged state twice with translation off before restoring
addresses. A failed check during disable permits one guarded retry.
Even a successful retry fails the trial. An unexpected control bit or
a persistent failure stops address restoration. Restart the phone
with the regular image if that happens.

The host model checks all 525 reads, 28 guard calls and eight writes
with one fault per run. Additional cases cover delayed enable,
timeout, an enable bit stuck high, up to three stale zero readings
and unexpected changes to the target or control word.

[window-disable]: https://git.4ray.co/jean/linux-shiba/src/commit/81a46bdfbe2d2e745efc619742cbf39c4e3dc618/drivers/pci/controller/dwc/pcie-designware.c#L702

### Pixel 8 region 1 enable result

On a temporary USB boot the controller read back `80000000` in
DBI `300204`, then `00000000`. The five pairs of checks covered
the original registers, the staged range, the enabled range, the
disabled range with addresses still in place and the restored state.

```text
DBI ATU1 base=60000000 limit=605fffff target=60000000 enable=0/1/0 pairs=5 restored=1
```

The other 22 records matched the [disabled test](#pixel-8-disabled-region-result).
All 23 matched serial. PERST read low in 182 independent samples,
including 17 as an output. WL_REG_ON stayed low. PHY isolation
returned to `000000c0`, and all eight follow-up checks of clocks
and controller state matched the baseline.

Bridge decoding and bus mastering stayed off. The driver left the
link down and never accessed the aperture. This establishes the
controller's enable and disable sequence. Memory forwarding remains
untested.

### Type 1 memory window under reset

Use a fresh release-test USB boot with the [same preflight and range
checks](#staging-a-disabled-memory-region). Leave the radio off and
PERST low. This action keeps all three outbound regions disabled.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-bridge-mem'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect bridge-mem < tools/shiba-wlan-pcie.sh
```

The bridge has its own memory range in the Type 1 header. For the
[6 MiB layout](#pixel-8-bar-sizing-result), [Linux packs][bridge-memory]
the base `60000000` into the low half as `6000` and the inclusive
limit `605fffff` into the high half as `6050`. Write both fields
together at DBI `0020`. Restoring the observed zero word leaves
memory decoding disabled through the command register.

Before programming, with the range set and again after restoration,
the driver checks the bridge and all three outbound regions twice.
DBI `08bc` must read zero on both sides of each pair. The driver
leaves the write override off. A failed readback still requires
cleanup. Restore only a known target with the guards satisfied and
check the idle state even if the first undo read already showed
zero. A retry can recover the register but the trial still fails.

The host model injects one failure at each of 262 reads and 13
guard calls and drops each write in turn. It also checks a stale
zero, a stuck register, a foreign address and each outbound region
becoming enabled during cleanup.

### Pixel 8 bridge memory result

The root port accepted `60506000` at DBI `0020` and returned to
zero. The driver verified both readings in each of the three states.
The bridge command, DBI write override and all three outbound enable
bits stayed clear at the checkpoints.

```text
DBI memory 0020=00000000/60506000/00000000 08bc=0 outbound=0 pairs=3
```

Serial matched all 23 kernel records. The other 22 matched the
[original bridge test](#pixel-8-bridge-result). PERST stayed low
in all 182 pin samples, including 17 as a driven output. WL_REG_ON
remained an input reading low. PHY isolation returned to `000000c0`
and eight follow-up checks matched the idle clocks and controller
state. The test left the link down and issued no PCIe memory accesses.

### Root port sizing under reset

Use a fresh temporary USB boot with the [release preflight](#one-endpoint-reset-release).
The `bridge-size` action exercises only the root port writes from the
[PCI probe model](#pci-probe-model). The radio stays off, PERST stays
low and the link state machine stays disabled.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-bridge-size'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect bridge-size < tools/shiba-wlan-pcie.sh
```

1. Require the [measured Type 1 header](#pixel-8-bridge-result) both
   before and after calibration. Check the pins, PMU, command, bus
   numbers, memory windows, DBI write override and all three disabled
   outbound regions before probing.
2. Check the original field, write the Linux sizing value, take two
   samples and immediately restore the original value. Use 32 bits
   for the two halves of the BAR at `10` and `14`, the disabled ROM
   at `38` and the upper prefetchable base at `28`. At `1c` use
   16 bits for the I/O pair to avoid writing Secondary Status.
3. Verify the restored word and repeat the bridge and region checks
   before continuing. On a failed restore, retry once only if both
   samples agreed, the local guards still pass and the observed probe
   value is still present. A retry always fails the trial.
4. Require a 64-bit memory BAR type, contiguous masks, a disabled
   ROM and an I/O response of `0000` or `e0f0`. Record the raw
   responses. A field that ignores a write can look identical to
   one with no writable address bits. Restart after any attempt.

The host model exercises 674 read faults, 132 guard failures, 16
mask combinations, writes ignored at each probe and restore, a
stuck field, unexpected changes and loss of isolation from the
outbound regions. It checks both access widths and all five offsets.

### Pixel 8 root port sizing result

The root port returned the following masks under reset. All five
probes produced matching pairs and restored the original fields.

```text
DBI size 10=fff00004 14=ffffffff 38=ffff0000 1c=e0f0 28=ffffffff pairs=5 restored=5 cmd=0
```

| Local resource | Linux interpretation |
| --- | --- |
| BAR0 and its upper half | Clearing the type bits gives `fffffffffff00000`, a 1 MiB non-prefetchable 64-bit BAR. |
| Expansion ROM | `ffff0000` describes a 64 KiB range. The ROM stayed disabled. No contents were read. |
| I/O base and limit | The nonzero response sets `io_window` in the model. |
| Upper prefetchable base | All 32 bits responded. Together with `00010001` at `24`, this sets `pref_64_window` in the model. |

These resources belong to the bridge. The [Wi-Fi endpoint BARs](#pixel-8-bar-sizing-result)
are separate. The [PCI probe model](#pci-probe-model) now uses the
measured masks. The test leaves address assignment open. In
particular, the root BAR was never mapped and the I/O command
bit stayed clear.

The other 22 records matched the [bridge test](#pixel-8-bridge-result).
UART matched all 23 kernel records. PERST was driven low in 19 of 182
samples and was an input reading low in the others. The radio stayed
off and the link never trained. All eight clock and controller checks
matched after isolation. The PMU read `000000c0` twice before the
test and twice on the regular NixOS USB boot afterward.

### Bridge error forwarding under reset

The [class test](#pixel-8-root-port-class-result) measured zero at
Bridge Control on the live link. Linux would set bit 1 during
[device configuration](#boundary-before-enumeration). Test that
single write with Wi-Fi off, PERST low and link training disabled.
Use a fresh temporary USB boot with the [release preflight](#one-endpoint-reset-release).

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-bridge-serr'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect bridge-serr < tools/shiba-wlan-pcie.sh
```

1. Require the [original Type 1 header](#pixel-8-bridge-result)
   before and after PHY calibration. Check the command, bus
   numbers, disabled outbound regions and DBI write override.
2. Read the 16-bit control at `3e` and require zero. Write
   `0002`, read it twice and check the full dword at `3c` between
   the two samples. The adjacent Interrupt Line and Pin must
   remain `ff` and `01`. Both writes use 16 bits.
3. Restore zero immediately and check the header, windows and
   isolation again. If the restore readback is still `0002`, allow
   one more zero write only after confirming both samples, the
   shared dword, the complete saved header with bit 1 set, all
   three disabled outbound controls, the PHY state, disabled
   link training and the original DBI override. The trial fails
   even when this retry succeeds. Reboot after any attempt.

The [host model](../tests/wlan-reference/atu-stage-model.c)
injects 223 read faults, 44 guard failures and 39 faults on
the retry path. It also tests ignored writes, stuck forwarding,
outbound activation and each bit of the shared dword before
the test and after a missed restore.

### Pixel 8 bridge error forwarding result

The Pixel accepted both 16-bit writes without a retry.

```text
DBI SERR 3e=0000/0002/0000 3c=000201ff width=16 writes=2 cmd=0
```

Both samples of Bridge Control returned `0002` between writes.
The shared dword retained Interrupt Line `ff` and Pin `01`.
The command stayed zero. The remaining 22 records matched the
[original bridge test](#pixel-8-bridge-result).

UART matched all 23 records. PERST was driven low in 16 of 182
samples and read low as an input in the rest. Wi-Fi stayed off.
All eight clock and controller checks matched after isolation.
PMU `3ec8` read `000000c0` twice before the test and twice on the
regular NixOS USB boot afterward. This verifies register access
and restoration. The test did not inject an error or check delivery.

### Proposed endpoint addresses

The bridge and endpoint have separate configuration spaces. Offset
`20` on the endpoint is BAR4. This plan uses the [measured sizes](#pixel-8-bar-sizing-result)
and the original low four attribute bits from the [inventory](#pixel-8-inventory-result).
[Linux preserves those bits][bar-assignment] when assigning a memory BAR.

| BAR | Endpoint offsets | Proposed low word | Upper word |
| --- | --- | --- | --- |
| 0 | `10`, `14` | `60400004` | `00000000` |
| 2 | `18`, `1c` | `60000004` | `00000000` |
| 4 | `20`, `24` | `6050000c` | `00000000` |

[bar-assignment]: https://git.4ray.co/jean/linux-shiba/src/commit/ad93de0c22c010818bc77d2377e4dfdd982469b8/drivers/pci/setup-res.c#L66

### Temporary BAR assignment

Use a fresh USB boot and the [release preflight](#one-endpoint-reset-release).
The driver requires the same 32 configuration reads as the
[sizing test](#sizing-the-memory-bars), including two matching
inventories and the four known capability headers. Leave the
memory aperture unmapped. Region 0 carries configuration traffic.
Regions 1 and 2 must stay disabled.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-assign'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect assign < tools/shiba-wlan-pcie.sh
```

The driver writes the three low words above in order and restores
them in reverse. It checks the initial state, the result of each
assignment and both sides of each restore. Each of these ten checks
reads the device ID, all six BAR words and finally command/status.
The driver requires `00100000` throughout, with I/O, memory decoding
and bus mastering off. It rechecks the route for every read.

On failure the driver includes the last attempted write in cleanup.
If that word already reads as idle, it skips the write and checks
the full expected state again. A retry can recover a dropped restore
or a stale read. The test still fails. If an unexpected address,
command or route persists, the driver stops writing BARs and reports
the unconfirmed restore. Return to the regular USB image after any
attempt and check that PMU bit 10 clears.

The host model checks all six write positions and injects errors
and unexpected values at each of the 80 reads. It also exercises
stale idle reads, stuck restores, changed upper words and changes
to the command bits.

### Pixel 8 BAR assignment result

At Gen1 ×1 the Broadcom endpoint accepted all three addresses
together. All upper words stayed zero. The driver restored BAR4,
BAR2 and BAR0 in that order and verified the six original words.
The 80 reads below follow the 32 inventory and capability reads.
The six writes comprise three assignments and three restores.

```text
CFG0 assigned=60400004/60000004/6050000c upper=0 reads=80 writes=6 restored=6
```

Serial matched all 33 records. The [sizing run](#pixel-8-bar-sizing-result)
and this run shared 31 identical records, including both the link
and shutdown traces. PERST was high in nine of 182 pin samples.
The controller parked at `05` through six pairs of restore checks.
Eight follow-up checks matched the idle clocks and controller state.
PMU `3ec8` read `000004c0` after isolation and `000000c0` twice on
the regular USB boot. Neither run accessed endpoint memory.

### Combined address layout

Use a fresh temporary USB boot with the [release preflight](#one-endpoint-reset-release).
This action checks whether the bridge, the outbound memory window and
the endpoint can hold the same address plan while the configuration
route stays live. The CPU never maps the memory aperture.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-layout'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect layout < tools/shiba-wlan-pcie.sh
```

1. [Assign the three BARs](#temporary-bar-assignment). Keep the
   configuration route through region 0 to `01:00.0`.
2. Set the [Type 1 memory window](#type-1-memory-window-under-reset)
   to `60506000`. Program [region 1](#enabling-region-1-under-reset)
   for `60000000` through `605fffff` with matching CPU and PCI addresses.
   Require L0, D0, DBI write override off and region 2 disabled.
3. Enable region 1. Read the endpoint ID, all six BAR words and
   command/status through region 0. Check the root port and all three
   regions before the first read and after each read. Both command
   registers must stay clear, including memory decoding and bus mastering.
4. Disable region 1 and verify the staged addresses before restoring
   its target, limit and base. Restore the bridge memory range, the
   BARs, region 0 and the original bus numbers. Stop training under
   reset and return to the regular USB image to clear PMU bit 10.

Even a timed-out enable requires cancellation. A failed disable
gets one retry and still fails the test. The driver refuses to
retarget an enabled region or overwrite unknown control bits.
The host model exercises both cases, dropped writes, an unexpected
region 2 enable and an endpoint command change.

### Pixel 8 combined layout result

The Pixel reached Gen1 ×1 and kept the configuration route to
`01:00.0` working while region 1 covered the full 6 MiB. The endpoint
returned the same three assigned addresses as the
[assignment test](#pixel-8-bar-assignment-result). The combined run
added eight reads with translation enabled, bringing the total to
32 preflight reads and 88 assignment reads.

```text
CFG0 assigned=60400004/60000004/6050000c upper=0 reads=88 writes=6 restored=6
CFG0 layout=60506000 atu1=60000000/605fffff/60000000 enable=0/1/0 cmd=0/0 restored=1
```

`cmd=0/0` records clear bridge and endpoint commands. The driver
verified the transition from disabled to enabled and back before
restoring the addresses. The result demonstrates simultaneous
configuration of all three components. Memory transactions through
this window remain untested.

UART matched all 34 records. PERST was high for 10 of 182 pin
samples. The controller parked at `05` through six restore pairs.
Eight checks matched the isolated clocks and controller state.
PMU `3ec8` changed from `000004c0` after isolation to `000000c0`
in both reads after the regular USB boot.

### Memory decoding

Use a fresh temporary USB boot with the [release preflight](#one-endpoint-reset-release).
This action tests the two command registers while the
[combined address layout](#combined-address-layout) is live. The CPU
accesses the root port through DBI and the endpoint through CFG0.
It leaves the 6 MiB memory aperture unmapped.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-decode'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect decode < tools/shiba-wlan-pcie.sh
```

The [PCI core][enable-memory] sets `PCI_COMMAND_MEMORY` for claimed
memory resources with a 16-bit command write. The stock
[root port][zuma-command-dbi] and [endpoint][zuma-command-cfg0]
paths pass the requested width to the [DesignWare helper][dw-command-size].
Use `writew()` at offset `04` to leave the adjacent status halfword
untouched. Check the full command/status word on readback. Accept
only `00100000` or `00100002`, according to the step.

1. Check that both commands are clear with region 1 enabled.
2. Enable memory decoding on the endpoint, then on the bridge.
3. Clear it on the bridge, then on the endpoint. At each of the
   four transitions, verify the endpoint ID, six BAR words and
   command/status. Check the bridge and translation windows throughout.
4. With both commands clear, disable region 1 and undo the layout.
   Return to the regular USB image to clear PMU bit 10.

A dropped write fails the test. The driver retries a failed command
restore once. If it cannot confirm both commands are clear, it still
attempts to disable translation and assert reset, leaving the memory
addresses in place. It never enables I/O or bus mastering.

[zuma-command-dbi]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#1628
[zuma-command-cfg0]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#1872
[dw-command-size]: https://git.4ray.co/jean/linux-shiba/src/commit/6fc5fcd8ec1bdba3123b8a662410cf70bffc40f0/drivers/pci/controller/dwc/pcie-designware.c#L371

### Pixel 8 memory decoding result

The Pixel reached Gen1 ×1. Region 0 kept the configuration route to
`01:00.0` while region 1 covered the 6 MiB window. The two command
registers followed the expected sequence through four 16-bit writes.

| Checkpoint | Endpoint command | Bridge command |
| --- | --- | --- |
| Initial | `0` | `0` |
| Endpoint enabled | `2` | `0` |
| Both enabled | `2` | `2` |
| Bridge cleared | `2` | `0` |
| Both cleared | `0` | `0` |

```text
CFG0 assigned=60400004/60000004/6050000c upper=0 reads=120 writes=6 restored=6
CFG0 layout=60506000 atu1=60000000/605fffff/60000000 enable=0/1/0 cmd=0/0 restored=1
CFG0 decode ep=0/2/2/2/0 bridge=0/0/2/0/0 width=16 writes=4 restored=1
```

The layout line gives the restored commands. The decode line includes
the intermediate values. Status stayed at `0010` and bus mastering
stayed off. Four extra passes of eight reads increased the assignment
count from 88 to 120, in addition to 32 preflight reads. The driver
restored the original memory windows and BARs. This run issued no
reads or writes through the memory aperture.

UART matched all 35 records. PERST was high for 9 of 182 pin samples.
The controller parked at `05` through six restore pairs. Eight checks
matched the isolated clocks and controller state. PMU `3ec8` read
`000004c0` after isolation and `000000c0` twice on the regular USB boot.

### BAR0 and the ChipCommon ID

The Android 16 shusky [BCM4398 driver][dhd-attach] checks the PCI
vendor ID, [writes a 32-bit selector][dhd-write-window] at
[configuration offset `80`][dhd-window] and reads SPROM control at
`88`. It aborts if the latter returns `ffffffff`. The
[enumeration helper][dhd-enum] returns the [default backplane
address][dhd-default] of `18000000`. This is an address inside the
chip. The host address assigned to BAR0 here is `60400000`.

The [PCI attach path][dhd-cc] reads the selector, selects the
enumeration base again and reads the [ChipCommon ID at offset
zero][dhd-id]. With the driver's [ID and revision masks][dhd-masks],
the Android report of `4398` revision 3 predicts `34398` in the low
20 bits. The PCI configuration ID `444414e4` is a separate value.
The NixOS decode run did not measure either vendor register or the
ChipCommon ID.

[dhd-attach]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/dhd_pcie.c#2721
[dhd-write-window]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/dhd_pcie.c#3787
[dhd-window]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/include/pcicfg.h#490
[dhd-enum]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/siutils.c#153
[dhd-default]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/include/hndsoc.h#43
[dhd-cc]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/siutils.c#801
[dhd-id]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/include/sbchipc.h#179
[dhd-masks]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/include/sbchipc.h#365

### Reading the BAR0 selector

Use a fresh temporary USB boot with the [release preflight](#one-endpoint-reset-release).
The `selector` action checks which backplane page the endpoint selects
after reset release. It reads only PCI configuration space on the
endpoint. BARs remain unassigned, and both command registers stay clear.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-selector'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect selector < tools/shiba-wlan-pcie.sh
```

1. Verify both 12-word reset inventories and the four
   [capability headers](#pixel-8-endpoint-capability-result) on each
   pass. Compare each header with the measured word before following
   its next pointer, even on the first pass.
2. Use region 0 to read `04 80 88 04 80 88 04` from `01:00.0`.
   Each pair of vendor reads is bracketed by command/status checks
   for `00100000`. Require equal values on both passes. Reject an
   all-ones response at any step. Zero is a possible reset value.
3. Verify the configuration route after every read. Restore region 0
   and the bus numbers, assert reset, stop training and verify the
   isolated controller. Return to the regular USB image to clear
   PMU bit 10.

### Pixel 8 BAR0 selector result

The Pixel reached Gen1 ×1 and completed 32 configuration reads for
the two inventories and capability lists. The next seven reads
returned matching pairs with command/status `00100000` before,
between and after the pairs.

```text
CFG0 selector 80=18001000 88=00080080 passes=2 reads=7 writes=0 cmd=0
```

The BAR0 selector was `18001000` on both passes. That is 4 KiB above
the [ChipCommon enumeration base](#bar0-and-the-chipcommon-id).
Assigning a host address to BAR0 alone would leave the selector on
the wrong page for the chip ID. The driver header also names
[offset `88`][dhd-window] as PCIe subsystem control. Treat `00080080`
as a raw configuration value here. The test read no SPROM contents,
wrote no endpoint registers and issued no BAR memory transactions.

UART matched all 33 records. PERST was high for 7 of 182 pin samples.
The controller parked at `05` through six restore pairs. Eight checks
matched the isolated clocks and controller. PMU `3ec8` read `000004c0`
after isolation and `000000c0` twice on the regular USB boot.

### Selecting the ChipCommon page

Use a fresh temporary USB boot with the [release preflight](#one-endpoint-reset-release).
The `page` action changes the backplane address at configuration
offset `80` on `01:00.0`. It keeps the BARs unassigned, the memory
window disabled and both PCI commands clear.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-page'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect page < tools/shiba-wlan-pcie.sh
```

1. Perform the [selector checks](#reading-the-bar0-selector). Require
   the measured `18001000` at `80` and `00080080` at `88` on both passes.
2. Write `18000000` to `80` through CFG0 using the [driver's
   32-bit width][dhd-write-window]. Repeat the seven reads to check
   the new page, unchanged control and clear command.
3. Restore `18001000` and repeat the seven reads. Check the original
   pair of values before removing the configuration route.
4. Stop the link under reset, restore the controller and return to
   the regular USB image to clear PMU bit 10.

A failed readback fails the trial even if recovery succeeds. Before
another write, recheck the route, vendor and device IDs, command,
selector and control. Leave an already restored page alone. Refuse
to overwrite an unknown page or write with a changed control word.
Limit recovery to two restore attempts in total and report any
unconfirmed restoration before tearing down the route.

### Pixel 8 ChipCommon page result

The Pixel reached Gen1 ×1. With all three BARs unassigned and both
commands clear, the endpoint accepted the ChipCommon page and the
original page on the first attempt. Register `88` held `00080080`
through all six samples.

```text
CFG0 selector 80=18001000 88=00080080 passes=2 reads=7 writes=0 cmd=0
CFG0 page 80=18001000/18000000/18001000 88=00080080 reads=14 writes=2 cmd=0 restored=1
```

The endpoint saw 32 preflight reads, seven initial selector checks
and seven reads after each of two writes at offset `80`. Both sets
of readbacks matched. The CPU issued no BAR memory transactions.
The page test ends before reading the chip ID.

UART matched all 34 records. PERST was high for 8 of 182 pin samples.
The controller parked at `05` through six restore pairs. Eight checks
matched the isolated clocks and controller. PMU `3ec8` read `000004c0`
after isolation and `000000c0` twice after the regular USB boot.

Two reads of `/proc/iomem` on each of the regular and test kernels
showed no region overlapping `60400000`–`6040ffff`, the planned
64 KiB BAR0 range. The test kernel uses 4 KiB pages. The following
test claims the whole range before mapping its first word.

### One ChipCommon ID read

The `chipid` action combines the [page switch](#pixel-8-chipcommon-page-result)
and [memory decoding test](#pixel-8-memory-decoding-result) for one
32-bit memory read. An unexpected device or a lost link can still
cause a bus fault. Run this only on the temporary release test kernel.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-chipid'
ssh "$pixel" sh -s -- --expect chipid < tools/shiba-wlan-pcie.sh
```

Linux brcmfmac reads the [ChipCommon ID][brcmf-chip-id] at offset zero from its
[default enumeration base][brcmf-enum]. Its [PCIe read helper][brcmf-window]
writes the page address to [configuration offset `80`][brcmf-window-reg]
before reading within that 4 KiB page.

1. Claim the full 64 KiB BAR0 range before power-up. Request a
   four-byte mapping at `60400000`. The kernel maps one 4 KiB page.
2. Verify the function, reset inventory, capability list, window and
   SPROM control. Select `18000000` through CFG0, then assign the
   BARs, bridge range and region 1. Keep region 0 for CFG0.
3. Enable only memory decoding, first on the endpoint and then
   on the bridge. Recheck the BARs and both commands. Read CFG0
   offsets `80`, `88` and `04` immediately before and after the load.
   Check the route between reads. Require `34398` in the low 20 bits.
4. Close the bridge and endpoint commands in reverse order. Undo
   translation, the bridge range and the BARs before restoring the
   selector. The 14 extra configuration checks comprise the two
   groups of three above plus the vendor ID and seven selector
   checks before restoring the page. Never retry the memory load.
   If command cleanup fails, skip the selector write and reset the
   endpoint. Release the mapping and claim on exit.

### Pixel 8 ChipCommon ID result

On the Pixel 8 the Gen1 ×1 link reached L0 in two polls. One read
at host address `60400000` returned the first word of backplane page
`18000000`. The [ID and revision fields][dhd-masks] match the
BCM4398 revision 3 seen on Android.

```text
BAR0 chipid=60034398 addr=60400000 reads=1 writes=0 cfg_checks=14
```

The high nibble matters for driver selection. The BCM4398 driver
defines [type 6 as NCI][dhd-nci] and uses [a separate NCI core
scan][dhd-scan]. Our Linux brcmfmac recognizes [types 0 and 1][brcmf-soc]
and [rejects other backplanes][brcmf-reject]. Adding a PCI ID and
firmware filename alone would still leave core discovery blocked.

The [NCI initialization code][dhd-nci-init] reads an EROM2 pointer at
[ChipCommon offset `fc`][dhd-erom]. It derives the EROM1 page by
[clearing the low twelve bits][dhd-erom-base] before moving the
BAR0 window. This run left the enumeration ROM untouched. It did
not enable DMA, load Wi-Fi firmware or register a network interface.

Both commands, translation, BARs and the original selector were
restored. UART matched all 38 kernel records. PERST was high for
10 of 182 pin samples. The controller parked at `05` through six
restore pairs. Eight isolated clock and controller checks matched.
PMU `3ec8` read `000004c0` after isolation and `000000c0` twice
after the regular USB boot.

[dhd-nci]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/include/hndsoc.h#268
[dhd-scan]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/siutils.c#869
[dhd-nci-init]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#468
[dhd-erom]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/include/sbchipc.h#192
[dhd-erom-base]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#45
[brcmf-soc]: https://git.4ray.co/jean/linux-shiba/src/commit/e80c96e476822f3cc3340f15359f67bec45e6cfd/drivers/net/wireless/broadcom/brcm80211/brcmfmac/chip.c#L21
[brcmf-reject]: https://git.4ray.co/jean/linux-shiba/src/commit/e80c96e476822f3cc3340f15359f67bec45e6cfd/drivers/net/wireless/broadcom/brcm80211/brcmfmac/chip.c#L1038

### NCI enumeration pointer

The `erom` action extends the [ChipCommon ID read](#one-chipcommon-id-read)
on the temporary release test kernel. It requests a 256-byte mapping
within BAR0. A bus fault remains possible if the link drops.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-erom'
ssh "$pixel" sh -s -- --expect erom < tools/shiba-wlan-pcie.sh
```

1. Require the full ID `60034398`, including the measured NCI type.
   Leave the selector on ChipCommon at `18000000`.
2. Read two 32-bit samples of the pointer at offset `fc` through host
   address `604000fc`. Check the route after each load. Repeat the
   window, SPROM control and command checks before accepting each
   sample. These six configuration reads are additional to the
   checks in the ID test.
3. Require equal samples. For this diagnostic, restrict the result
   to `18002000`–`18ffffff`, excluding the ChipCommon and reset
   pages. Require a nonzero page offset divisible by eight.
   The BCM4398 driver uses [two words per EROM1 entry][nci-words]
   and [requires at least one entry][nci-count].
4. Restore the commands, translation, BARs and original selector as
   in the ID test. The value read from `fc` never becomes a mapping
   or selector target. Keep DMA and firmware loading off.

The reference driver [clears 12 low bits for EROM1 and 13 for the
out-of-band router (OOBR)][nci-bases]. It [reads the router capability
word][nci-router-count] to count the remaining cores. The [register
layout][nci-router-reg] puts that word at offset zero and the
[count mask][nci-router-mask] occupies the low five bits.

[nci-words]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#263
[nci-count]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#939
[nci-bases]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#117
[nci-router-count]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#969
[nci-router-reg]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/include/hndoobr.h#89
[nci-router-mask]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/include/hndoobr.h#78

### Pixel 8 NCI pointer result

The link reached Gen1 ×1 after two polls. The chip returned
`60034398` again and both pointer reads returned `18007118`.
The two host addresses below refer to the same ChipCommon page.

```text
BAR0 chipid=60034398 addr=60400000 reads=1 writes=0 cfg_checks=14
BAR0 erom2=18007118 addr=604000fc reads=2 writes=0 cfg_checks=6 stable=1
```

Applying the BCM4398 layout to this pointer gives these backplane
addresses. Neither target page was selected during the test.

| Region | Address | Derivation |
| --- | --- | --- |
| OOB router | `18006000` | Clear the low 13 bits |
| EROM1 | `18007000` | Clear the low 12 bits |
| EROM2 | `18007118` | Value at ChipCommon offset `fc` |

EROM1 spans `0x118` bytes, or **35 entries** at eight bytes each.
This is a count derived from the pointer. The total also depends
on the OOB router capability word. The pointer test reads neither
that capability nor core descriptors.

All 39 kernel records matched UART. PERST was high for 11 of 182
pin samples. Both commands, translation, BARs and selector were
restored. The controller parked at `05` across all six restore
pairs. Eight isolated clock and controller checks matched. PMU
`3ec8` read `000004c0` after isolation and `000000c0` twice after
the regular USB boot.

### NCI router capability

The `oobr` action uses one link training attempt and two address
layouts on the temporary release kernel. A lost link during a memory
read can cause a bus fault.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-oobr'
ssh "$pixel" sh -s -- --expect oobr < tools/shiba-wlan-pcie.sh
```

1. Run the [pointer test](#nci-enumeration-pointer). Require the
   measured chip ID `60034398` and two copies of `18007118`.
   Close both memory commands and undo translation, BARs and page
   selection before continuing.
2. Recheck the vendor ID, original page and SPROM control. Select
   the fixed router page `18006000` through configuration offset
   `80`. Never select a page computed from live device data.
3. Repeat the address layout and memory command cycle. Read only
   the capability at offset zero through `60400000`. Recheck the
   route, page, SPROM control and both commands before, between and
   after the two loads. Require two identical full words. Reject
   all ones and a zero count. Keep bus mastering disabled.
4. Undo the second layout in reverse order. Verify the original
   selector `18001000`. Each layout uses the same assignment,
   translation and decode checks. The router report counts 30
   configuration reads with commands off (two eight-read identity
   and page checks plus seven reads after each selector write).
   The nine live checks cover three sets of offsets `80`, `88`
   and `04`.

The host checker independently extracts the [low five bits][nci-router-mask]
and adds the [35 EROM1 entries](#pixel-8-nci-pointer-result). The
reported total is the reference driver's capacity estimate. Reading
a count does not establish the identity or accessibility of any core.

### Pixel 8 NCI router result

The Pixel reported a capacity of **46 cores**. Both reads of the
router capability returned `17b5214b`. Its low five bits give 11
router entries. The EROM2 pointer again read `18007118`, accounting
for the other 35 entries. This action stops before reading core IDs.

```text
CFG0 router 80=18001000/18006000/18001000 reads=30 writes=2 layout=2 restored=1
BAR0 oobr=17b5214b cores=11 total=46 reads=2 writes=0 cfg_checks=9 stable=1
```

The Gen1 ×1 link reached L0 after two polls. Both layouts restored
the memory commands, translation, BARs and original page. The
controller parked at `05` across all six restore pairs. PERST was
high in 13 of 182 pin samples. All 41 kernel records matched UART.
All eight isolated clock and controller checks passed. PMU `3ec8`
read `000004c0` after isolation and `000000c0` twice after the
regular USB boot.

### First EROM1 pair

The `coreinfo` action samples the first eight bytes of EROM1 on the
temporary release kernel. The [reference driver][nci-pair] reads a
CoreInfo word followed by InterfaceConfig. It normally finds the
entry through EROM2. This test selects the first physical entry
directly. Its position in the EROM2 scan is unknown.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-coreinfo'
ssh "$pixel" sh -s -- --expect coreinfo < tools/shiba-wlan-pcie.sh
```

1. Run the [router checks](#nci-router-capability). Require chip ID
   `60034398`, pointer `18007118` and capability `17b5214b`. Undo the
   second layout completely and verify the original selector again.
2. Select the fixed page `18007000` with both commands off. Set up
   the third layout, still with bus mastering disabled. Read offsets
   `00`, `04`, `00`, `04` through BAR0. The driver checks the route,
   selector, SPROM control and endpoint command before the first
   load and after each load. That gives 15 configuration reads.
3. Stop on drift, an all-ones word or an all-zero pair. Restore the
   commands, translation, BARs and page. Never use a value from
   either word to choose another address. A lost link can still
   cause a bus fault during a load.

The checker independently extracts the [12-bit ID and 8-bit
revision][nci-fields] from CoreInfo. It applies the
[short ID rule][nci-short] by setting [bit 11][nci-vendor] only
for raw IDs below `0xff`. Bits 15–12 of InterfaceConfig give the
[interface count][nci-ifaces]. The lower 12 bits are left unused.

[nci-pair]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#876
[nci-fields]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#48
[nci-short]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#883
[nci-vendor]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/include/hndsoc.h#133
[nci-ifaces]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#61

### Pixel 8 first EROM1 result

The first physical entry identifies [DAP][nci-dap], core ID
`0x865`, revision 0, with two interfaces. The two passes returned
the same words. The short ID rule turns raw ID `0x065` into
`0x865`. The driver read the descriptor only. It never accessed
the DAP registers or followed the interface offset `0x27c`.

```text
CFG0 erom1 80=18001000/18007000/18001000 reads=30 writes=2 layout=3 restored=1
BAR0 coreinfo=00000065 iface=0000227c id=865 rev=0 interfaces=2 reads=4 writes=0 cfg_checks=15 stable=1
```

The Gen1 ×1 link reached L0 after two polls. Each of the three
layouts restored the memory commands, translation, BARs and page.
The controller parked at `05` across all six restore pairs. PERST
was high in 15 of 182 pin samples. All 43 kernel records matched
UART. Eight isolated clock and controller checks passed. PMU
`3ec8` read `000004c0` after isolation and `000000c0` twice after
the regular USB boot.

[nci-dap]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/include/hndsoc.h#222

### EROM1 inventory

The `erom1` action samples the 35 entries on the fixed EROM1 page
without following any offsets. It uses the same three layouts and
one training attempt as the [first core test](#first-erom1-pair).
The read window now covers exactly 280 bytes. A lost link during
any load can still cause a bus fault.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-erom1'
ssh "$pixel" sh -s -- --expect erom1 < tools/shiba-wlan-pcie.sh
```

1. Recheck ChipCommon, the pointer and the router capability.
   On page `18007000`, compare two copies of the
   [DAP descriptor](#pixel-8-first-erom1-result). Require both
   `00000065` and `0000227c` before reading offset `008`.
2. Sample each subsequent eight-byte entry twice in order.
   Stop on any all-ones word, all-zero pair, mismatch or failed
   route check. The final load at `114` ends immediately before
   [EROM2](#pixel-8-nci-pointer-result). Both the entry count and
   the page are constants.
3. The first pair and the other 34 entries account for 140 loads.
   Three configuration reads before the first load and three after
   every load check the selector, SPROM control and endpoint command
   423 times in total. Check translation and the bridge as well.
   Clear the commands, restore both translations, BARs and selector
   and stop the link before reporting the inventory.

The host checks the DAP entry, all 34 following offsets in order,
the ID, revision and interface count of every pair, and the final
totals. Duplicate core IDs can describe separate instances. This
inventory gives physical EROM1 order only. The reference driver
uses the [interface table][nci-scan-start] to determine scan order.

[nci-scan-start]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#1085

### Pixel 8 EROM1 inventory

All 35 pairs matched on the second read. The 12 distinct IDs include
three ACPHY entries, ten RADIODIG entries and one PMU entry. These
counts describe descriptors. They do not establish how many physical
radios the Pixel has.

The [BCM4398 header][nci-core-names] names 25 entries. A dash marks
the ten without a matching core ID definition in that list. ID
`43b` occurs eight times, `860` and `866` once each. None of the
entries match D11 (`812`), PCIe Gen2 (`83c`), ARM CR4 (`83e`),
ARM CA7 (`847`) or system memory (`849`). The 11 descriptors in
the [router](#pixel-8-nci-router-result) use a separate page.

```text
BAR0 erom1 entries=35 last=114 reads=140 writes=0 cfg_checks=423 stable=1
```

Offsets are relative to `18007000`. The first four columns use
hexadecimal. The ID column includes the short ID conversion.

| Offset | CoreInfo | InterfaceConfig | ID | Revision | Interfaces | Header name |
| --- | --- | --- | --- | ---: | ---: | --- |
| `000` | `00000065` | `0000227c` | `865` | 0 | 2 | `DAP_CORE_ID` |
| `008` | `0003903b` | `00001294` | `83b` | 57 | 1 | `ACPHY_CORE_ID` |
| `010` | `0003903b` | `000012a0` | `83b` | 57 | 1 | `ACPHY_CORE_ID` |
| `018` | `0003a03b` | `000012ac` | `83b` | 58 | 1 | `ACPHY_CORE_ID` |
| `020` | `0002e027` | `000012b8` | `827` | 46 | 1 | `PMU_CORE_ID` |
| `028` | `0000b04a` | `000012c4` | `84a` | 11 | 1 | `RADIODIG_CORE_ID` |
| `030` | `0000b04a` | `000012d0` | `84a` | 11 | 1 | `RADIODIG_CORE_ID` |
| `038` | `0000b04a` | `000012dc` | `84a` | 11 | 1 | `RADIODIG_CORE_ID` |
| `040` | `0000b04a` | `000012e8` | `84a` | 11 | 1 | `RADIODIG_CORE_ID` |
| `048` | `0000c04a` | `000012f4` | `84a` | 12 | 1 | `RADIODIG_CORE_ID` |
| `050` | `0000c04a` | `00001300` | `84a` | 12 | 1 | `RADIODIG_CORE_ID` |
| `058` | `0000c04a` | `0000130c` | `84a` | 12 | 1 | `RADIODIG_CORE_ID` |
| `060` | `0000c04a` | `00001318` | `84a` | 12 | 1 | `RADIODIG_CORE_ID` |
| `068` | `0000d04a` | `00001324` | `84a` | 13 | 1 | `RADIODIG_CORE_ID` |
| `070` | `0000d04a` | `00001330` | `84a` | 13 | 1 | `RADIODIG_CORE_ID` |
| `078` | `0000705e` | `0000133c` | `85e` | 7 | 1 | `SDTC_CORE_ID` |
| `080` | `0000705e` | `00001348` | `85e` | 7 | 1 | `SDTC_CORE_ID` |
| `088` | `00100060` | `00001354` | `860` | 0 | 1 | — |
| `090` | `00100066` | `00001360` | `866` | 0 | 1 | — |
| `098` | `00008055` | `0000136c` | `855` | 8 | 1 | `SPMI_SLAVE_CORE_ID` |
| `0a0` | `00008055` | `00001378` | `855` | 8 | 1 | `SPMI_SLAVE_CORE_ID` |
| `0a8` | `0000305c` | `00001384` | `85c` | 3 | 1 | `HND_OOBR_CORE_ID` |
| `0b0` | `0000d041` | `00001390` | `841` | 13 | 1 | `SR_CORE_ID` |
| `0b8` | `0000d041` | `0000139c` | `841` | 13 | 1 | `SR_CORE_ID` |
| `0c0` | `0000d041` | `000013a8` | `841` | 13 | 1 | `SR_CORE_ID` |
| `0c8` | `0000d041` | `000013b4` | `841` | 13 | 1 | `SR_CORE_ID` |
| `0d0` | `0820043b` | `000013c0` | `43b` | 0 | 1 | — |
| `0d8` | `09200420` | `000013d0` | `420` | 0 | 1 | `CCI400_CORE_ID` |
| `0e0` | `0a20043b` | `000013dc` | `43b` | 0 | 1 | — |
| `0e8` | `0b20043b` | `000013f0` | `43b` | 0 | 1 | — |
| `0f0` | `0c20043b` | `00001400` | `43b` | 0 | 1 | — |
| `0f8` | `0d20043b` | `0000140c` | `43b` | 0 | 1 | — |
| `100` | `0e20043b` | `00001418` | `43b` | 0 | 1 | — |
| `108` | `0f20043b` | `00001424` | `43b` | 0 | 1 | — |
| `110` | `1820043b` | `00001430` | `43b` | 0 | 1 | — |

The Gen1 ×1 link reached L0 after two polls. The driver restored
both commands, translations, BARs and the selector in each layout.
The controller stayed at `05` across six pairs of restore samples.
PERST was high in 17 of 182 pin samples. All 78 kernel
records matched UART. Eight checks after isolation passed. PMU
`3ec8` read `000004c0` after isolation and `000000c0` twice after
the regular USB boot.

[nci-core-names]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/include/hndsoc.h#143
[nci-router-stride]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#150
[nci-router-start]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#1087

### Router inventory

The `oobr-cores` action extends the [capability test](#nci-router-capability)
within its second layout. The [BCM4398 driver][nci-router-start]
starts at `100 + 40`, advances [`80` bytes per core][nci-router-stride]
and reads [two adjacent words][nci-extra-core]. These offsets are
hexadecimal. Link loss during a load can still cause a bus fault.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-oobr-cores'
ssh "$pixel" sh -s -- --expect oobr-cores < tools/shiba-wlan-pcie.sh
```

1. Require ChipCommon ID `60034398` and two matching reads of
   `18007118`. Undo the first layout. Select the fixed router page
   `18006000` and require two reads of `17b5214b` at offset zero.
   Stop on any change, including a capability with the same count.
2. Read eleven pairs twice from `140`/`144` through `640`/`644`.
   Skip the control registers between pairs. No word read from the
   device determines a subsequent address. Reject all-ones words,
   empty pairs and changes between samples.
3. Each of the 44 loads adds a translation check and three CFG0
   reads. The reported 132 configuration checks exclude the nine
   already counted for the capability. Restore both commands,
   translation, BARs and selector before reporting the table.
   The host checks every offset, ID, revision and interface count.

[nci-extra-core]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#779

### Pixel 8 router inventory

All 11 pairs matched on the second read. The router contains the
cores missing from the [EROM1 inventory](#pixel-8-erom1-inventory).
The [BCM4398 core IDs][nci-core-names] identify three D11 Wi-Fi MAC
entries at revision 88, PCIe Gen2 at revision 130, ARM Cortex-A7 at
revision 13 and system memory at revision 14. The PCIe core name
describes the hardware. The test link ran at Gen1 ×1.

```text
BAR0 router entries=11 last=644 reads=44 writes=0 cfg_checks=132 stable=1
```

Offsets are relative to `18006000`. The first four columns use
hexadecimal. Repeated IDs are separate descriptors.

| Offset | CoreInfo | InterfaceConfig | ID | Revision | Interfaces | Header name |
| --- | --- | --- | --- | ---: | ---: | --- |
| `140` | `0004c000` | `00003118` | `800` | 76 | 3 | `CC_CORE_ID` |
| `1c0` | `0008203c` | `00003140` | `83c` | 130 | 3 | `PCIE2_CORE_ID` |
| `240` | `0000d047` | `0000217c` | `847` | 13 | 2 | `ARMCA7_CORE_ID` |
| `2c0` | `00058012` | `00005190` | `812` | 88 | 5 | `D11_CORE_ID` |
| `340` | `00058012` | `000051c0` | `812` | 88 | 5 | `D11_CORE_ID` |
| `3c0` | `00058012` | `000031f0` | `812` | 88 | 3 | `D11_CORE_ID` |
| `440` | `00001063` | `00002210` | `863` | 1 | 2 | `D11_SAQM_CORE_ID` |
| `4c0` | `0000e049` | `00002224` | `849` | 14 | 2 | `SYSMEM_CORE_ID` |
| `540` | `0000e057` | `00002244` | `857` | 14 | 2 | `BT_CORE_ID` |
| `5c0` | `00000057` | `00000258` | `857` | 0 | 0 | `BT_CORE_ID` |
| `640` | `0001c040` | `00003258` | `840` | 28 | 3 | `GCI_CORE_ID` |

The [InterfaceConfig fields][nci-iface-fields] give 30 advertised
interfaces here and 36 in EROM1. Across both tables the 46 entries
have 20 distinct IDs. The header names 36 entries.

The low 12 bits of each InterfaceConfig word give a first interface
offset. The first one is `118`, consistent with the measured EROM2
pointer. The entry at `5c0` advertises zero interfaces and shares
offset `258` with GCI. Counting it as a separate interface would
shift the remaining results. The ten nonempty router entries have
first offsets from `118` through `258`. DAP, the first EROM1 entry,
starts at `27c`. This suggests an 89-word interval for the router
interfaces on page `18007000`. This trial left EROM2 and the D11,
CPU and system memory registers untouched.

The link reached L0 after two polls. Both layouts restored the
commands, translation, BARs and selector. The controller parked at
`05` across all six restore pairs. PERST was high in 12 of 182
pin samples. All 53 kernel records matched UART. Eight checks after
isolation passed. PMU `3ec8` read `000004c0` after isolation and
`000000c0` twice after the regular USB boot.

[nci-iface-fields]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#61
[nci-iface-descriptor]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#68

### EROM2 router interfaces

The `erom2` action checks the [router inventory](#pixel-8-router-inventory)
against the first 89 words of the interface table. Use the temporary
release test image and the same preflight as for the other BAR0
tests. A lost link can still cause a bus fault during a load.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-erom2'
ssh "$pixel" sh -s -- --expect erom2 < tools/shiba-wlan-pcie.sh
ssh "$pixel" "dmesg | grep -E 'shiba-wlan-pcie: BAR0 (iface-data|interfaces) '" > router.log
python3 -B tools/shiba-wlan-erom2.py < router.log
```

1. Repeat the [first pair test](#first-erom1-pair). Require the
   measured ChipCommon ID, pointer, router capability and both
   DAP words. On page `18007000` read only the fixed offsets `118`
   through `278` beyond that pair. Stop before `27c`, the first
   interface advertised by DAP.
2. Read each word twice before advancing. Stop on a mismatch or a
   failed route check. Reject all ones except in the [PCIe address
   limit](#pixel-8-router-interface-result). The 178 loads add 534
   configuration reads after the DAP checks. Report data in order
   after rollback, with four words per row and a final single word.
3. Decode the [interface descriptors][nci-iface-descriptor] offline.
   The host follows the [reference scan order][nci-walk] within each
   measured interval. Check the owner, interface count, record length
   and next boundary. A master has no address words. For a slave,
   [add one to the region count][nci-regions] and consume each
   [address descriptor][nci-addresses] in order. No node pointer,
   address or length controls a hardware access.

[nci-walk]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#1114
[nci-regions]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#612
[nci-addresses]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#703

### Pixel 8 router interface result

The first attempt stopped with `-ENODEV` after reaching L0. A
second boot reported the first all-ones word at `174` on pass one.
On both attempts configuration rollback succeeded and the regular
USB boot restored PMU `3ec8` to `000000c0`.

| Offset | Word | Meaning |
| --- | --- | --- |
| `164` | `610001c0` | PCIe slave, router entry `1c0`, two address regions |
| `168` | `08000013` | First region, 128 MiB starting at `08000000` |
| `16c` | `00000020` | Second region, 64-bit base and limit |
| `170` | `80000000` | Upper half of the base |

The two words at `174` and `178` hold the inclusive limit. An
all-ones low word is valid here only after both samples of each
of the four words above have matched. The high word may be all
ones only when the low word also read all ones twice. The same
values in a node pointer or with a different descriptor stop the
test. Configuration checks still run after each read. The
[reference scanner][nci-sentinel] checks for the end marker at
the start of a core, outside this address field.

The next boot returned both halves of the limit as `ffffffff`.
All 89 words agreed on both reads. The 30 interfaces consist of
13 masters and 17 slaves describing 23 address regions. Each
descriptor's high nibble gives the distance in words **from the
second word** to the next interface. For example, the descriptor
at `164` gives six words, landing at `17c`. All 30 boundaries match
the sequential decode, including the transition to DAP at `27c`.

```text
BAR0 interfaces words=89 last=278 reads=178 writes=0 cfg_checks=534 stable=1
```

Interface offsets use page `18007000`. Router offsets use
`18006000`. BP is the backplane ID. Every node had type zero.
Ranges are inclusive backplane addresses in hex. The test
read descriptors only and left the advertised registers alone.

| Interface | Router | Core | Role | BP | Node | Address regions |
| --- | --- | --- | --- | ---: | --- | --- |
| `118` | `140` | `CC` | master | 0 | `1851a000` | — |
| `120` | `140` | `CC` | slave | 3 | `1851e000` | `18000000–18000fff` |
| `12c` | `140` | `CC` | slave | 0 | `1851c000` | `18440000–18446fff`, `1c000000–1fffffff` |
| `140` | `1c0` | `PCIE2` | master | 0 | `1851b000` | — |
| `148` | `1c0` | `PCIE2` | slave | 3 | `1851e000` | `18001000–18001fff`, `18002000–18002fff`, `18003000–18003fff`, `1800d000–1800dfff` |
| `160` | `1c0` | `PCIE2` | slave | 0 | `1851d000` | `08000000–0fffffff`, `8000000000000000–ffffffffffffffff` |
| `17c` | `240` | `ARMCA7` | master | 0 | `18504000` | — |
| `184` | `240` | `ARMCA7` | slave | 2 | `18508000` | `18080000–18080fff` |
| `190` | `2c0` | `D11` | master | 0 | `18523000` | — |
| `198` | `2c0` | `D11` | master | 0 | `18524000` | — |
| `1a0` | `2c0` | `D11` | master | 0 | `18525000` | — |
| `1a8` | `2c0` | `D11` | slave | 5 | `18528000` | `18082000–18083fff` |
| `1b4` | `2c0` | `D11` | slave | 0 | `18526000` | `e8000000–e87fffff` |
| `1c0` | `340` | `D11` | master | 0 | `1850c000` | — |
| `1c8` | `340` | `D11` | master | 0 | `1850d000` | — |
| `1d0` | `340` | `D11` | master | 0 | `1850e000` | — |
| `1d8` | `340` | `D11` | slave | 6 | `18511000` | `18084000–18085fff` |
| `1e4` | `340` | `D11` | slave | 0 | `1850f000` | `e8800000–e8ffffff` |
| `1f0` | `3c0` | `D11` | master | 0 | `18531000` | — |
| `1f8` | `3c0` | `D11` | slave | 7 | `18534000` | `18086000–18087fff` |
| `204` | `3c0` | `D11` | slave | 0 | `18532000` | `e9000000–e97fffff` |
| `210` | `440` | `D11_SAQM` | master | 0 | `1852c000` | — |
| `218` | `440` | `D11_SAQM` | slave | 8 | `1852d000` | `18081000–18081fff` |
| `224` | `4c0` | `SYSMEM` | slave | 2 | `18508000` | `18088000–18088fff` |
| `230` | `4c0` | `SYSMEM` | slave | 0 | `18505000` | `00000000–0029ffff`, `002a0000–0069ffff` |
| `244` | `540` | `BT` | master | 0 | `18515000` | — |
| `24c` | `540` | `BT` | slave | 0 | `18516000` | `19000000–19ffffff` |
| `258` | `640` | `GCI` | slave | 4 | `1851f000` | `18010000–18013fff` |
| `264` | `640` | `GCI` | slave | 0 | `1853c000` | `1a000000–1a01dfff` |
| `274` | `640` | `GCI` | master | 0 | `1853b000` | — |

None of the 11 router entries has the bridge bit set. For those
cores the [reference mapping function][nci-map] uses region zero
of the first slave on a [PMNI backplane][nci-pmni] (IDs 2 through 8).
This gives nine candidate register windows. BT at `540` has only a
BP 0 slave and BT at `5c0` has no interfaces.

ChipCommon and PCIe share node `1851e000` with different regions.
Their first bases, `18000000` and `18001000`, match the two pages
seen in the [ChipCommon page test](#pixel-8-chipcommon-page-result).
Cortex-A7 and system memory also share a node. Keep the router
offset as the identity when matching interfaces. The three D11
cores each have an 8 KiB register window on backplanes 5, 6 and 7.

The Gen1 ×1 link reached L0 in two polls. The driver restored the
commands, translation, BARs and selector. All six restore pairs
stayed at `05`. PERST was high in 19 of 182 samples. All 67 records
matched UART and eight checks after isolation passed. PMU `3ec8`
read `000004c0` after isolation and `000000c0` twice after reboot.

[nci-map]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#1587
[nci-pmni]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#648

[nci-sentinel]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#1090

### EROM1 core interfaces

The `erom2-cores` action reads the interface descriptors belonging to
the [EROM1 inventory](#pixel-8-erom1-inventory). Use the same temporary
release test image and preflight as for the router interfaces. A lost
link still risks a bus fault. Choose one action per boot.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-erom2-cores'
ssh "$pixel" sh -s -- --expect erom2-cores < tools/shiba-wlan-pcie.sh
ssh "$pixel" "dmesg | grep -E 'shiba-wlan-pcie: BAR0 (coreinfo=|erom1 |iface-data |interfaces )'" > cores.log
python3 -B tools/shiba-wlan-erom2.py --cores < cores.log
```

1. Repeat the EROM1 inventory, including both reads of the DAP pair.
   Require the final pair `1820043b/00001430` at offsets `110` and
   `114`. All offsets below are relative to page `18007000`.
2. From `27c` through `42c`, compare both copies of each of the
   109 words before advancing. The next pair at `430` and `434` is
   the [two-word header][nci-header] of the last advertised interface.
   Apply the same checks there. Reject all ones anywhere in this
   interval, including in the header.
3. Read `438` twice only if the header's second word matches
   `08000110` or `28000110`. Both describe one slave region on
   backplane 0 owned by EROM1 offset `110`. A zero distance can
   [terminate the scan][nci-final]. A distance of two would place
   the next header at `43c`. Stop before `43c` in either case.
   The offline decoder rejects any address that needs another word.
4. The offline decoder requires all 35 inventory pairs from the same
   capture and checks every field against the earlier measurements.
   Check the owner bit, owner offset, interface count and distance
   against those pairs. Use region zero on the first
   slave of a [backplane or bridge][nci-bridge] and the first
   PMNI slave for other cores. This offline interpretation does
   not change any PCIe window or access any advertised address.

[nci-header]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#1116
[nci-final]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#1152
[nci-bridge]: https://android.googlesource.com/kernel/google-modules/wlan/bcmdhd/bcm4398/+/85d6c7b2eb4e81fffb3cb349db06c885bfc0005b/nciutils.c#1603

### Pixel 8 EROM1 interface result

All **66 advertised interfaces** are accounted for across the two
captures. The 35 EROM1 cores describe 36 interfaces, with one master
and 35 slaves covering 36 regions. The [router table](#pixel-8-router-interface-result)
contributes 30 more interfaces. The two tables describe 59 regions
in total, including overlapping bridge ranges.

The first boot stopped at `42c`. On the second boot all 35 inventory
pairs and all 109 earlier data words matched. The final three words
were `1852d000 08000110 18081004`. The zero distance at `434` ends
the scan. The last region covers `18081000` through `18081fff`,
matching the D11_SAQM node and range in the router capture.

```text
BAR0 interfaces words=112 last=438 reads=224 writes=0 cfg_checks=672 stable=1
```

Offsets use page `18007000`. The owner column gives the EROM1
offset. BP is the backplane ID. Every node reported type zero.
Ranges are inclusive backplane addresses in hex.

| Interface | Owner | Core | Role | BP | Node | Address regions |
| --- | --- | --- | --- | ---: | --- | --- |
| `27c` | `000` | `DAP` | master | 0 | `18538000` | — |
| `284` | `000` | `DAP` | slave | 2 | `18508000` | `1808d000–180e2fff` |
| `294` | `008` | `ACPHY` | slave | 0 | `18527000` | `e7800000–e79fffff` |
| `2a0` | `010` | `ACPHY` | slave | 0 | `18510000` | `e7a00000–e7bfffff` |
| `2ac` | `018` | `ACPHY` | slave | 0 | `18533000` | `e7c00000–e7dfffff` |
| `2b8` | `020` | `PMU` | slave | 4 | `1851f000` | `1801f000–1801ffff` |
| `2c4` | `028` | `RADIODIG` | slave | 4 | `1851f000` | `1801b000–1801bfff` |
| `2d0` | `030` | `RADIODIG` | slave | 4 | `1851f000` | `18014000–18014fff` |
| `2dc` | `038` | `RADIODIG` | slave | 4 | `1851f000` | `18016000–18016fff` |
| `2e8` | `040` | `RADIODIG` | slave | 4 | `1851f000` | `18015000–18015fff` |
| `2f4` | `048` | `RADIODIG` | slave | 4 | `1851f000` | `18018000–18018fff` |
| `300` | `050` | `RADIODIG` | slave | 4 | `1851f000` | `1801a000–1801afff` |
| `30c` | `058` | `RADIODIG` | slave | 4 | `1851f000` | `1801d000–1801dfff` |
| `318` | `060` | `RADIODIG` | slave | 4 | `1851f000` | `18019000–18019fff` |
| `324` | `068` | `RADIODIG` | slave | 4 | `1851f000` | `1801c000–1801cfff` |
| `330` | `070` | `RADIODIG` | slave | 4 | `1851f000` | `18017000–18017fff` |
| `33c` | `078` | `SDTC` | slave | 4 | `1851f000` | `1801e000–1801efff` |
| `348` | `080` | `SDTC` | slave | 2 | `18508000` | `18089000–18089fff` |
| `354` | `088` | `0x860` | slave | 2 | `18508000` | `1808c000–1808cfff` |
| `360` | `090` | `0x866` | slave | 2 | `18508000` | `1808a000–1808bfff` |
| `36c` | `098` | `SPMI` | slave | 3 | `1851e000` | `18004000–18004fff` |
| `378` | `0a0` | `SPMI` | slave | 3 | `1851e000` | `18005000–18005fff` |
| `384` | `0a8` | `HND_OOBR` | slave | 3 | `1851e000` | `18006000–18007fff` |
| `390` | `0b0` | `SR` | slave | 3 | `1851e000` | `18009000–18009fff` |
| `39c` | `0b8` | `SR` | slave | 3 | `1851e000` | `1800a000–1800afff` |
| `3a8` | `0c0` | `SR` | slave | 3 | `1851e000` | `1800b000–1800bfff` |
| `3b4` | `0c8` | `SR` | slave | 3 | `1851e000` | `1800c000–1800cfff` |
| `3c0` | `0d0` | `0x43B` | slave | 0 | `00000000` | `18500000–1853afff` |
| `3d0` | `0d8` | `CCI400` | slave | 0 | `00000000` | `18400000–184fffff` |
| `3dc` | `0e0` | `0x43B` | slave | 0 | `18508000` | `18080000–18080fff`, `18088000–180e2fff` |
| `3f0` | `0e8` | `0x43B` | slave | 0 | `1851e000` | `18000000–1800dfff` |
| `400` | `0f0` | `0x43B` | slave | 0 | `1851f000` | `18010000–1801ffff` |
| `40c` | `0f8` | `0x43B` | slave | 0 | `18528000` | `18082000–18083fff` |
| `418` | `100` | `0x43B` | slave | 0 | `18511000` | `18084000–18085fff` |
| `424` | `108` | `0x43B` | slave | 0 | `18534000` | `18086000–18087fff` |
| `430` | `110` | `0x43B` | slave | 0 | `1852d000` | `18081000–18081fff` |

The mapping rule selects 32 EROM1 windows and nine router windows.
The three ACPHY entries expose only BP 0 slaves. Each of the nine
router windows fits a bridge region with the same node. In particular,
the three D11 windows agree exactly with the bridges at `0f8`, `100`
and `108`. HND_OOBR spans both pages used for discovery. These are
descriptor checks. The tests did not follow any address from the
table, start firmware or enable DMA.

Both runs reached Gen1 ×1 L0 in two polls. In each run all 107
records matched UART, configuration rollback succeeded, the six
restore pairs stayed at `05` and eight checks after isolation passed.
PERST was high in 23 of 182 samples on the first run and 22 of 182
on the second. PMU `3ec8` read `000004c0` after isolation and
`000000c0` twice after each regular USB reboot.

### Expansion ROM and interrupt header

Use a fresh temporary USB boot with the [release preflight](#one-endpoint-reset-release).
The `rom` action reads two standard PCI Type 0 configuration words.
This expansion ROM register is separate from the NCI enumeration
tables reached through BAR0.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-rom'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect rom < tools/shiba-wlan-pcie.sh
```

1. Read the reset inventory and [four capability headers](#pixel-8-endpoint-capability-result)
   twice. Check each capability before following its next pointer.
2. Read `04 30 3c 04 30 3c 04` through CFG0 at `01:00.0`. Require
   command/status `00100000` at each checkpoint and matching pairs.
   Reject a route change, an all-ones response, any of the low 11
   ROM bits set (including enable), or an interrupt pin above 4.
3. Restore region 0 and the bus numbers, assert PERST, stop the link
   and verify isolation. Restart into the regular USB image to check
   that PMU bit 10 clears.

The host model exercises 1,684 simulated boots, including each of
the 11 low bits, invalid pins, command drift and failed reads.

### Pixel 8 ROM and interrupt result

The Pixel reached Gen1 ×1 in two polls. All 32 configuration reads
matched the previous inventory and capability checks. The next
seven reads gave two identical pairs with command/status `00100000`
before, between and after the pairs.

```text
CFG0 rom 30=00000000 3c=00000100 passes=2 reads=7 writes=0 cmd=0
```

The ROM base and enable bit read zero. This leaves both ROM presence
and size unknown. The low byte of `3c` gives interrupt line zero.
The next byte gives pin 1 ([INTA][intx-pin]). Neither byte establishes
an IRQ mapping or proves [interrupt delivery](#channel-1-interrupt-routing).
The endpoint received no configuration writes or BAR accesses.

UART matched all 33 records. PERST was high for 8 of 182 samples.
The controller parked at `05` through six restore pairs. All eight
checks of isolated clocks and controller state matched. PMU `3ec8`
read `000004c0` after isolation and `000000c0` twice on the regular
USB boot.

[intx-pin]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/include/linux/pci.h#L161

### First extended configuration word

Use a fresh temporary USB boot with the [release preflight](#one-endpoint-reset-release).
The `extcfg` action requests 260 bytes (`0x104`) from
`pci_remap_cfgspace()`. This adds exactly one dword to the
[conventional capability test](#conventional-capability-list).
The [existing CFG0 route](#one-endpoint-id-read) already spans
`60ffe000` through `60ffefff`, including `60ffe100`.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-extcfg'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect extcfg < tools/shiba-wlan-pcie.sh
```

1. Require the measured reset inventory and all four conventional
   capability headers on both passes. Check each pointer before use.
2. Read `04 00 100 04 00 100 04` at `01:00.0`. Each pair must match.
   Require `00100000` for command/status and `444414e4` for the ID.
   Check the route after every read. Stop on an all-ones word, an
   unexpected ID or a copy of that ID at `100`. A zero at `100` is
   valid. Never follow the extended capability pointer.
3. Restore region 0 and the bus numbers, assert PERST, stop the
   link and verify isolation. Check PMU bit 10 after restarting
   into the regular USB image.

The host model exercises 1,675 simulated boots. It checks the
mapping size and exact access order, including immediate stops
on an ID mismatch or a mirrored ID in either pass.

### Pixel 8 extended configuration result

The Pixel reached Gen1 ×1 in two polls. Both reset inventories and
conventional capability lists matched across 32 reads. The next
seven reads returned the following pair twice, with command/status
`00100000` before, between and after the pairs.

```text
CFG0 extcfg 00=444414e4 100=13c10001 passes=2 reads=7 writes=0 cmd=0
```

The two offsets returned different values. This covers the first
comparison in the Linux alias check below. The [header fields][extended-fields]
at `100` give ID `0001` (AER), version 1 and next offset `13c`.
The test stopped at the header. It read no error status, left the
next capability untouched and issued no endpoint writes or BAR
accesses. Access to the rest of the 4 KiB aperture remains untested.

UART matched all 33 records. PERST was high for 8 of 182 samples.
The controller parked at `05` through six restore pairs. All eight
checks of isolated clocks and controller state matched. PMU `3ec8`
read `000004c0` after isolation and `000000c0` twice on the regular
USB boot.

### Extended capability list

Use a fresh temporary USB boot with the [release preflight](#one-endpoint-reset-release).
Only the `extcaps` action requests the full 4 KiB CFG0 mapping for
`01:00.0`. The outbound route still covers one function. The driver
reads one 32-bit word per header on each pass. It leaves endpoint
configuration, capability payloads and BAR memory untouched by writes.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-extcaps'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect extcaps < tools/shiba-wlan-pcie.sh
```

1. Require both reset inventories and the measured conventional
   capability list. Check command/status `00100000` before, between
   and after the two extended passes. Each starts with device ID
   `444414e4` at `00` and the [measured AER header](#pixel-8-extended-configuration-result)
   at `100`. Check the route after each read.
2. Use the raw upper 12 bits for each link so a misaligned offset
   cannot round down to a valid one. Stop at a zero link. Require
   every other link to advance to an aligned word no higher than
   `ffc`. After a device serial number header require at least 12
   bytes of separation to skip both serial number words.
3. Reject zero words, a mirrored device ID, capability ID `ffff`
   and lists exceeding 16 headers. Compare each second-pass word
   before using its link. A list of N headers takes 2N + 5 reads
   beyond the 32 conventional checks.
4. Restore the route and bus numbers, assert reset, stop the link
   and verify isolation. Restart into the regular USB image to
   check that PMU bit 10 clears.

The host model exercises 2,748 simulated boots. It checks all 37
read positions for a full list, changes at each second-pass header,
invalid links, the last aligned word and rejection of a 17th header.
The report reader checks the sequence, bounds, count and rollback.

### Pixel 8 extended list result

The Pixel reached Gen1 ×1 in two polls. After the 32 conventional
checks, both passes returned the same eight headers. Each had
version 1. The command/status word stayed at `00100000` across
all three checkpoints.

```text
CFG0 extcaps 00=444414e4 count=8 passes=2 reads=21 writes=0 cmd=0
```

| Offset | Header | [Capability ID][ext-ids] | Capability | Next |
| --- | --- | --- | --- | --- |
| `100` | `13c10001` | `0001` | Advanced Error Reporting | `13c` |
| `13c` | `15010003` | `0003` | Device Serial Number | `150` |
| `150` | `16010004` | `0004` | Power Budgeting | `160` |
| `160` | `1b010002` | `0002` | Virtual Channel | `1b0` |
| `1b0` | `22010018` | `0018` | Latency Tolerance Reporting | `220` |
| `220` | `24010015` | `0015` | Resizable BAR | `240` |
| `240` | `3001001e` | `001e` | L1 PM Substates | `300` |
| `300` | `00010019` | `0019` | Secondary PCI Express | `000` |

The driver skipped `140` and `144`, the two serial number words.
It read no capability payloads and issued no endpoint writes or
BAR memory accesses. The headers establish the locations of the
capabilities. They leave the enabled states and supported BAR
sizes unknown.

UART matched all 41 records. PERST was high for 9 of 182 samples.
The controller parked at `05` through six restore pairs. All eight
checks of isolated clocks and controller state matched. PMU `3ec8`
read `000004c0` after isolation and `000000c0` twice on the regular
USB boot.

[ext-ids]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/include/uapi/linux/pci_regs.h#L726

### Sizing the expansion ROM

Use a fresh temporary USB boot with the [release preflight](#one-endpoint-reset-release).
The `rom-size` action writes only the expansion ROM register at
offset `30` on the endpoint. Keep the ROM, memory decoding and bus
mastering disabled throughout.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-rom-size'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect rom-size < tools/shiba-wlan-pcie.sh
```

1. Repeat the [header test](#expansion-rom-and-interrupt-header).
   Require the measured reset inventory, four known capability headers,
   ROM word `00000000`, interrupt word `00000100` and command/status
   `00100000`. Stop before writing if anything differs.
2. Write the [Linux ROM mask][rom-mask] `fffff800`, read one dword
   and immediately restore zero, even on a failed read. Bit 0 stays
   clear. There is no access to ROM contents.
3. Repeat `04 30 3c 04 30 3c 04` and verify the original values
   before interpreting the mask. Reject any low bit in positions
   0–10 or any hole among the high ones. A nonzero mask gives
   the resource size in bytes by unsigned 32-bit negation.
4. Restore the route, assert PERST, stop training and verify isolation.
   Restart into the regular USB image and check PMU bit 10.

The host model exercises 1,948 simulated boots each for a 32 KiB
response and a zero response. It checks the exact order of both
writes and the intervening read, including a failed read, a stuck
mask, drift in the restored header and changes to the command word.

### Pixel 8 ROM sizing result

The BCM4398 reached Gen1 ×1 L0 in two polls. The 32 inventory and
capability reads matched the earlier [ROM and interrupt test](#pixel-8-rom-and-interrupt-result).

```text
CFG0 rom 30=00000000 3c=00000100 passes=2 reads=7 writes=0 cmd=0
CFG0 rom-size 30=00000000 mask=00000000 restored=00000000 reads=8 writes=2 cmd=0
```

The first line covers the seven preflight reads. The second covers
the sizing read and seven verification reads. Both restored pairs
matched, and command/status stayed `00100000` at all six checkpoints.
The [PCI core skips a zero size mask][rom-empty], so this response
would leave the ROM resource empty. A dropped sizing write could
also return zero because the original register read zero.

All 34 records matched UART. PERST was high in 9 of 182 samples.
The configuration route and bus numbers returned to idle. The link
remained at `05` through six restore pairs, and all eight checks
after isolation passed. PMU `3ec8` read `000004c0` after isolation
and `000000c0` twice after the regular NixOS USB reboot.

### PCIe controls and access widths

Use a fresh temporary USB boot with the [release preflight](#one-endpoint-reset-release).
The `pcie-ctl` action uses the same widths as the [generic PCI
configuration reader][cfg-lanes] and [DesignWare reader][dw-read-width].
It never writes the endpoint or accesses BAR memory.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-pcie-ctl'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect pcie-ctl < tools/shiba-wlan-pcie.sh
```

1. Require the measured reset inventory and the [known capability
   chain](#pixel-8-endpoint-capability-result) on both passes.
   Take the PCIe v2 capability offset `ac` from the validated list.
2. Require command/status `00100000` before, between and after
   two passes. In each pass compare the 16-bit status at `06` with
   the upper half of the command/status dword. Read the interrupt
   pin and line at `3d` and `3c` as bytes in that order. Require
   pin 1 and line 0 from the [earlier header](#pixel-8-rom-and-interrupt-result).
3. For each of the three capability/control pairs, read both
   dwords, then read the control again as a 16-bit word. Match
   the low half and compare capabilities and controls across
   passes. The upper status halves may change. Reject all-ones
   reads, mismatches and route changes.
4. The 27 extra reads comprise three command checks plus two
   passes of 12 reads each. Restore the route, assert PERST, stop
   the link and verify isolation. Restart into regular NixOS to
   check PMU bit 10.

The driver passed 2,389 simulated boots. The model checks the
address, width and route of each access, injects a failure at every
read and covers changing controls, wrong byte lanes, a redirected
capability pointer and changes confined to status bits.

### Pixel 8 PCIe control result

The first 32 reads matched the reset inventory and capability
headers. Both passes over the PCIe controls matched. The interrupt
bytes agreed with the earlier dword, the upper status word matched
and all six 16-bit control reads matched the low half of the
corresponding dword. Command/status stayed `00100000`.

```text
CFG0 pcie-ctl 06=0010 3d=01 3c=00 passes=2 reads=27 writes=0 cmd=0
CFG0 pcie b0=10008f82 b4=2c10 b8=0046f813 bc=0000 d0=0009081f d4=0000
```

| PCIe field | Offset | Readback | Interpretation |
| --- | --- | --- | --- |
| Device Capabilities | `b0` | `10008f82` | 512-byte maximum payload supported, extended tags unsupported |
| Device Control | `b4` | `2c10` | 128-byte payload, 512-byte maximum read request, relaxed ordering enabled |
| Link Capabilities | `b8` | `0046f813` | Gen3 ×1 advertised, L1 supported |
| Link Control | `bc` | `0000` | ASPM off, 64-byte read completion boundary, clock power management off |
| Device Capabilities 2 | `d0` | `0009081f` | Latency Tolerance Reporting supported |
| Device Control 2 | `d4` | `0000` | Latency Tolerance Reporting disabled |

The link reached Gen1 ×1 L0 in two polls. All 34 records matched
UART. PERST was high in 9 of 182 samples. The route and bus numbers
returned to idle, the stop state stayed at `05` through six restore
pairs and all eight isolation checks passed. PMU `3ec8` read
`000004c0` after isolation and `000000c0` twice after the regular
NixOS USB reboot.

### Endpoint read completion boundary

On a fresh temporary USB boot, follow the [release preflight](#one-endpoint-reset-release).
The `rcb` action isolates the [Linux Link Control write][scan-rcb].
It requires a live Gen1 ×1 link, a 64-byte read completion boundary
at both ends and zero in both Link Control words.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-rcb'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect rcb < tools/shiba-wlan-pcie.sh
```

1. Run the [32 inventory and capability reads](#pixel-8-endpoint-capability-result)
   and [27 PCIe reads](#pixel-8-pcie-control-result). Require the exact
   reset values, all four capability headers, three PCIe capability
   values and three control words. The route checks require the root
   port's full Link Control and Status word to stay at `30110000`.
2. Read the endpoint dword at `bc` and its low halfword again.
   Require a stable Link Status at `be`, with training clear.
   Write the existing `0000` once at `bc` using a 16-bit access.
   Keep the adjacent status halfword out of the write.
3. Recheck the route and repeat all 61 endpoint reads. Require all
   six Link Status samples to agree. Keep both commands clear.
   On failure, stop without retrying the write. Close the configuration
   route, assert reset, stop the link and check isolation. Return to
   regular NixOS over USB and check PMU bit 10.

The driver passed 4,701 simulated boots. The model checks the write
address, width, value, ordering and live route. It varies each of the
six expected PCIe values, injects an error at every post-write read
and changes each bit of the shared dword before and after the write.

### Pixel 8 endpoint RCB result

The Pixel reached Gen1 ×1 L0 in two polls. The driver issued one
16-bit write of `0000` to the Wi-Fi endpoint at `bc`. The six
reads of the shared dword agreed. Link Status stayed `1011`.
All 61 reads on each side of the write passed, including the
59 inventory and control reads and the extra link pair.

```text
CFG0 RCB bc=10110000/10110000 width=16 writes=1 repeat=59 cmd=0
```

The other 34 records matched the [read-only run](#pixel-8-pcie-control-result)
apart from the action name. UART matched the kernel log. GPIO sampling
caught PERST high in nine of 182 frames. All six restore pairs showed
`05` after the stop. Eight checks of clock and controller isolation
passed. The root and endpoint commands stayed clear. PMU `3ec8`
read `000000c0` twice before the test and twice after restarting
the regular NixOS USB image.

Since the written value matched the existing value, the readback
cannot distinguish a device that accepted the write from one that
ignored it. This checks the access and link stability. The driver
never requested a different boundary or registered a PCI device.

### Private PCI bus reads

Use a fresh temporary USB boot with the [release preflight](#one-endpoint-reset-release).
The `pci-read` action repeats the [endpoint control test](#pcie-controls-and-access-widths)
through Linux's [PCI configuration read functions][pci-op-read] and
checks the root port on the same live link.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-pci-read'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect pci-read < tools/shiba-wlan-pcie.sh
```

The driver allocates two private `struct pci_bus` objects before
powering the link. Their [PCI operations][pci-ops] map only the
root port at `00:00.0` through DBI and the Wi-Fi endpoint at
`01:00.0` through the fixed CFG0 window. The reader accepts aligned
accesses of 1, 2 or 4 bytes within the first 256 bytes. For
`pci-read`, only the [configuration size check](#pci-configuration-size-on-private-buses)
can also read the dword at `100`. The generic PCI reader performs
the access. The driver checks the
link and route outside the PCI configuration lock after each
direct read or bounded PCI core lookup. During a lookup it also
checks L0 before each configuration read.

The write callback always returns `PCIBIOS_SET_FAILED`. Link setup
still programs temporary bus numbers and the outbound route, then
restores both. The driver never registers the buses, scans devices,
enables decoding or bus mastering, or reads BAR memory.

* Repeat all 59 endpoint reads, including the reset inventory,
  capability list and two passes over PCIe controls.
* Read 12 fields twice on the root port, then check command/status
  a third time. Require `144d:a5a5`, the Type 1 header, class zero, revision 1,
  capability pointer `40` and PCIe v2 root port header at `70`.
  Reject invalid vendor IDs, all-ones fields and changes between
  passes. Read the three controls as words to exclude adjacent
  status bits.
* Test the [root port class](#root-port-class) through the same
  read callback. These 18 additional reads bring the running
  totals to 43 on the root port and 59 on the endpoint.
* Sample the Power Management Control/Status register (PMCSR)
  twice, alternating root port and endpoint. Each sample starts
  and ends with command/status `00100000`. Check the capability
  header as a dword, then read its upper half (PMC) and PMCSR as
  separate 16-bit words. This excludes the data byte after PMCSR.
  Check the route after each read outside the PCI lock. Reject
  `ffff` or a change between passes. Report stable values even
  when a wake event is pending. The totals through this step
  are 53 root reads and 69 endpoint reads.
* On `pci-read`, `pci-ext` and `pci-vc`, check both [interrupt capability lists](#interrupt-capability-reads)
  twice. These 38 accesses bring the totals to 71 and 89.
  The separate `pme` action uses the original 53 and 69 reads
  before its two writes.
* Run [PCI core discovery](#pci-core-discovery) on the private buses
  for these three actions. The totals reach 93 root reads and 113 endpoint reads.
* Check the [configuration space size](#pixel-8-configuration-size-result)
  on both functions. This brings the totals through the bus callbacks
  to 96 root reads and 116 endpoint reads. The driver also samples the
  first extended header directly on the root port once.
* Finish `pci-read` with the [retry controls](#pixel-8-retry-control-result).
  The totals through the bus callbacks reach 104 root reads and 120
  endpoint reads. The separate root DBI sample brings the overall
  count to 225 reads.

The host model runs the kernel's PCI read functions against
simulated registers. It checks both bus identities, all 255
other device/function numbers on each bus, malformed offsets
and sizes, and refused writes. The PM tests include failures at
all 20 reads of that stage, 256 single-bit changes to the
surrounding checks and 32 changes between PMCSR samples.
A simulated endpoint with `8103` retained its pending wake event.

### Pixel 8 PCI bus read result

The original private buses test completed 25 root port reads and 59 endpoint
reads. Both passes agreed. The BCM4398 at `01:00.0` returned the
same header, capability list and controls as the direct CFG0 test.
The root port at `00:00.0` returned `144d:a5a5`, a Type 1 header
and class zero. Both command registers stayed clear.

```text
PCI read 00:00.0 id=a5a5144d classrev=00000001 type=01 cap=40 70=00420010 root=25 ep=59 writes=0 cmd=0
PCI root 74=00008021 78=2110 7c=00736813 80=0000 94=00010c1f 98=0000
```

| Setting | Root port | BCM4398 |
| --- | --- | --- |
| Maximum payload supported | 256 bytes | 512 bytes |
| Configured payload | 128 bytes | 128 bytes |
| Maximum read request | 512 bytes | 512 bytes |
| Extended tags | Enabled | Unsupported |
| Read completion boundary | 64 bytes | 64 bytes |
| Advertised link | Gen3 ×1 | Gen3 ×1 |
| L1 and Latency Tolerance Reporting (LTR) | Both supported and disabled | Both supported and disabled |

The link reached Gen1 ×1 L0 in two polls. All 36 records matched
UART. PERST was high in 10 of 182 samples. The route and bus numbers
returned to idle, the stop state stayed at `05` through six restore
pairs and all eight isolation checks passed. PMU `3ec8` read
`000004c0` after isolation and `000000c0` twice after the regular
NixOS USB reboot.

### Root port class

Linux [reads the class and revision][class-read] before applying
[early fixups][class-early]. A Type 1 header is sufficient for
[`pci_is_bridge()`][class-type], even with class zero. Class still
matters for [driver matching][class-id]. The [PCIe port driver][class-port]
looks for `060400` for a normal PCI bridge.

The host model compares three cases using the measured headers,
the kernel class reader and the static port driver ID table.

| Root port case | Cached class | Later configuration read at `08` | Port ID match |
| --- | --- | --- | --- |
| Raw | `000000` | `00000001` | No |
| [Early fixup][class-qcom] of the cached class | `060400` | `00000001` | Yes |
| [Controller read callback][class-meson] | `060400` | `06040001` | Yes |

The callback gives the PCI core and later readers the same answer
without a global quirk or an override of DBI read-only fields.
Whether the Pixel can program the class register remains untested.
The diagnostic kernel has `CONFIG_PCIEPORTBUS` disabled. The ID
match is a host test only.

The extended `pci-read` test applies the correction only on its
private root bus after both raw passes agree. Each access still
reads the underlying register at the requested width. If any
raw lane differs from the corresponding part of `00000001`, the
callback fails the read. The expected software view is as follows.

| Width | Offsets | Values in offset order |
| --- | --- | --- |
| 32 bits | `08` | `06040001` |
| 16 bits | `08`, `0a` | `0001`, `0604` |
| 8 bits | `08` through `0b` | `01`, `00`, `04`, `06` |

Each pass ends with a 16-bit read of Bridge Control at `3e`.
Finally the test checks the raw class and command/status against
their original values. The callback remains read-only throughout.

### Pixel 8 root port class result

The class test added a third PCI record to `pci-read`.

```text
PCI read 00:00.0 id=a5a5144d classrev=00000001 type=01 cap=40 70=00420010 root=43 ep=59 writes=0 cmd=0
PCI root 74=00008021 78=2110 7c=00736813 80=0000 94=00010c1f 98=0000
PCI class view=06040001 lanes=7 passes=2 3e=0000 raw-after=00000001
```

All seven reads agreed on class `060400` and revision 1 in both
passes. Bridge Control was zero on both passes. The final raw
class and command/status matched the initial values. Apart from
the extra record and read count, every line matched the
[original capture](#pixel-8-pci-bus-read-result), including the
BCM4398 header and endpoint controls. No bus was registered.

UART matched all 37 records. The link reached Gen1 ×1 L0 in two
polls. PERST was high in 8 of 182 samples. The controller parked
at `05` through all six restore pairs. Eight isolation checks
matched. PMU `3ec8` read `000004c0` after isolation and
`000000c0` twice after rebooting the regular NixOS USB image.

### Pixel 8 PMCSR result

The private `pci-read` test reached Gen1 ×1 L0 in two polls.
Both passes agreed while both PCI commands stayed clear.

```text
PCI read 00:00.0 id=a5a5144d classrev=00000001 type=01 cap=40 70=00420010 root=53 ep=69 writes=0 cmd=0
PCI PMCSR 44=0008/0008 4c=4108/4108 width=16 passes=2 writes=0 cmd=0
```

| Device | PM capability | PMC | PMCSR | Power state | PME enabled | PME pending |
| --- | --- | --- | --- | --- | --- | --- |
| Root port | `40=c9c35001` | `42=c9c3` | `44=0008` | D0 | No | No |
| BCM4398 | `48=fe035801` | `4a=fe03` | `4c=4108` | D0 | Yes | No |

Both devices reported NoSoftReset (bit 3). On the endpoint, bit
14 belongs to the data scale field. Bit 8 enables power management
events (PME). Bit 15 indicates a pending event. The read-only
callbacks left these fields alone. No device was registered.

UART matched all 38 records. Apart from the counts and the new
PMCSR record, the report matched the [class test](#pixel-8-root-port-class-result).
PERST was high in 9 of 182 samples. The controller parked at `05`
through six restore pairs. Eight isolation checks passed. PMU
`3ec8` returned to `000000c0` on both checks after restarting
the regular NixOS USB image.

### Interrupt capability reads

Linux [looks for conventional capabilities][msi-walk] using a
byte for the first pointer and 16-bit words for the ID and next
pointer. The diagnostic checks the fixed paths below. Each pass
starts and ends with command/status `00100000`. It also checks
the 16-bit status at `06` and the byte at `34`.

| Device | Capability offsets | Header dword | ID and next | Control |
| --- | --- | --- | --- | --- |
| Root port | `40 → 50 → 70` | `50` | `50` | `52` |
| BCM4398 | `48 → 58 → 68 → ac` | `58` | `58` | `5a` |

Read the interrupt header dword first. On the root port accept
only MSI or MSI-X with next pointer `70`. On the endpoint require
the known MSI word `008a6805`. Read the two halves independently
and compare each with the dword. Reject `ffff` in the control,
a changed header or a mismatched next pointer. Check the final
PCIe header has a zero next pointer. No MSI address, message data
or MSI-X table access is needed.

Two passes take 18 root reads and 20 endpoint reads. The original
`PCI read` record counts the checks through PMCSR. The two
`PCI IRQ` records count the additional reads. PCI writes remain
disabled throughout.

The host test runs 6,389 simulated boots for each of two synthetic
root entries, one MSI and one MSI-X. It injects unavailable and
incorrect values at all 38 accesses, flips every bit of each
control read, varies the root control between passes and checks
ten malformed root headers.

### Pixel 8 interrupt capability result

On a temporary USB boot the Gen1 ×1 link reached L0 in two polls.
Both passes through each conventional capability list agreed.
The kernel and USB-Cereal recorded the same 40 lines, including
these two additions to the [PMCSR test](#pixel-8-pmcsr-result).

```text
PCI IRQ root 40=5001 50=008a7005 52=008a 70=0010 reads=18 passes=2 writes=0 cmd=0
PCI IRQ ep 48=5801 58=008a6805 5a=008a 68=ac09 ac=0010 reads=20 passes=2 writes=0 cmd=0
```

Both MSI control words read `008a`. Each function supports 64-bit
message addresses and up to 32 messages. MSI was disabled and
neither list advertised per-vector masking or MSI-X. The private
PCI buses handled 71 root and 89 endpoint reads in total with
both commands clear and no configuration writes through the bus
operations. The test did not program an interrupt or register a
device.

PERST was high in samples 36 through 44 of 182. The controller
parked at `05` through six restore pairs and passed eight
isolation checks. The regular NixOS USB boot returned PMU
`3ec8` to `000000c0` on both checks.

### PCI core discovery

After the interrupt checks, `pci-read` runs five PCI core queries per bus.
[`pci_device_is_present()`][pci-presence] uses a private `pci_dev`
with function zero and normal channel state. Linux reads the vendor
and device IDs with a [zero retry timeout][pci-rrs]. The read
callback also requires the exact ID measured earlier on that bus.
The test does not add the device to the kernel.

[`pci_bus_find_capability()`][bus-cap-walk] starts a fresh search
for each capability. It reads the header type byte, status word
and list pointer byte, then follows the list one word at a time.
For the [measured lists](#pixel-8-interrupt-capability-result)
the expected path lengths are as follows.

| Query | Root reads | Endpoint reads |
| --- | ---: | ---: |
| Presence | 1 | 1 |
| Power management | 4 | 4 |
| MSI | 5 | 5 |
| PCI Express | 6 | 7 |
| MSI-X | 6 | 7 |
| Total | 22 | 24 |

A lookup can return zero on a failed read as well as at the end
of the list. The callback checks the bus, function, offset and
width before touching hardware. It then checks L0 and matches
the value against the expected path. A fault or write request
blocks further accesses during that lookup. The caller checks
for errors, unread fields and wrong offsets even when zero is
expected. GPIO, PMU and route checks run between queries outside
the PCI configuration lock.

The host test compiles the target presence check, vendor ID
reader and capability walker. It changes or drops each of the
46 values and substitutes `fc` for the first pointer in each
of the eight searches. It also checks that an invalid request
stops the next read before it reaches hardware. Both synthetic
root layouts passed 6,875 simulated boots each.

### Pixel 8 PCI core discovery result

The Linux PCI core confirmed both functions on the live Gen1 ×1
link. Both lists matched the independent header reads. The only
change from the [interrupt test](#pixel-8-interrupt-capability-result)
was this line, with the root value first in each pair.

```text
PCI core present=1/1 pm=40/48 msi=50/58 pcie=70/ac msix=00/00 reads=22/24 writes=0
```

The presence checks required `144d:a5a5` at `00:00.0` and
`14e4:4444` at `01:00.0`. All six nonzero capability offsets
matched, and both MSI-X searches reached the end of the list.
The helpers issued no writes. These private queries did not
register either device, allocate interrupts or enable DMA.

Serial captured the same 41 records. L0 took two polls. PERST
was high in 9 of 182 samples. The controller parked at `05`
through six restore pairs and passed all eight isolation checks.
The regular NixOS kernel read PMU `3ec8` twice before the trial
and twice after reboot. All four readings were `000000c0`.

### PCI configuration size on private buses

After finding both PCIe capabilities, `pci-read` samples the dword at
root port offset `100` through DBI. The driver accepts zero for an
empty list. For a nonzero word it requires a valid ID and version,
and a next pointer that is either zero or aligned and greater than
`100`. A copy of the vendor and device IDs at this offset would
indicate aliasing and ends the test.

The driver calls [`pci_cfg_space_size()`][pci-size] on each private
function with the PCIe offset found during discovery. With PCI
quirks enabled, the expected dword reads are `100`, `00`, `100`.
The [alias check][extended-alias] must encounter a different value
at the first boundary. A failed comparison read can still yield
4096 in Linux. The driver therefore checks every access, both copies
of the extended header and the final size. The callback blocks any
further read on failure and the driver follows the usual link
shutdown path.

The endpoint mapping for this action ends at byte `103`. The bus
callbacks allow `100` only for the expected bus and step. The
driver never follows either next pointer. The host tests change
or fail each of the six reads and reject 12 invalid root headers.
The measured and empty root header cases each passed 7,008
simulated boots.

### Pixel 8 configuration size result

Both functions passed the Linux size check on the same Gen1 ×1
link. The 4096-byte result describes the limit Linux selected.
Only the first four bytes beyond conventional configuration space
were read on each device. This was the sole addition to the
[discovery report](#pixel-8-pci-core-discovery-result).

```text
PCI size root100=14820001 ep100=13c10001 bytes=4096/4096 reads=4/3 writes=0
```

Both headers identify Advanced Error Reporting (`0001`). The
root port reported version 2 with next offset `148`. The Wi-Fi
chip reported version 1 with next offset `13c`. Neither header
matched the vendor and device IDs.

All 42 records matched the serial capture. The link reached L0 in
two polls and PERST was high in 8 of 182 samples. The controller
parked at `05` through six restore pairs. All eight isolation
checks passed. The regular NixOS kernel read PMU `3ec8` twice
before the test and twice after reboot. All four values were `000000c0`.

### Root Control and retry visibility

Use the same `pci-read` action. The final step checks the two words
used by [Linux port setup][port-type] and verifies that INTx Disable,
I/O, memory decoding and bus mastering remain clear on both devices.

Each pass reads six 16-bit words in order.

1. Read Command at `04` on the root port and then the Wi-Fi chip.
2. Read Root Capabilities at `8e` and Root Control at `8c` on the
   root port. Neither read includes Root Status.
3. Read Command on the Wi-Fi chip and then the root port.

The driver checks the route after each read. Stop on an access
error, a failed guard, an all-ones word, a nonzero Command or any
difference between the two samples of a root word. The host tests
fail each access, change every bit of all eight Command samples
individually and change each bit of the second pair of root words.
Both simulated layouts passed 7,588 boots each. The separate PME
path still passed 6,053 cases.

### Pixel 8 retry control result

Only this line changed from the [configuration size run](#pixel-8-configuration-size-result).

```text
PCI retry 8c=0000/0000 8e=0001/0001 cmd=0/0 width=16 reads=8/4 passes=2 writes=0
```

Root Capabilities bit 0 advertises Request Retry Status (RRS)
software visibility. Root Control bit 4 is clear. The [Linux
helper][rrs-enable] would therefore write `0010` at `8c`. The
[scan model](#single-device-setup-before-registration) predicts
29 setup writes for this pair of functions, including that request.
The live test issued no configuration writes through the PCI buses.
Both Command words were zero on all four visits to each device.

The link reached Gen1 ×1 L0 in two polls. UART matched all 43
records. PERST was high in 8 of 182 samples. The controller parked
at `05` through six restore pairs and passed eight isolation checks.
The regular NixOS kernel read PMU `3ec8` as `000000c0` twice before
and twice after the USB test.

### Private PCI extended capability lookups

For this test, use `--wlan-pci-test` in both the image verifier
and packer with the [release kernel](#one-endpoint-reset-release).
The verifier builds both images and compares every byte. Only
the v4 command line changes. The test adds `pcie_aspm=off` for one
temporary USB boot. It affects all PCIe links for that boot.

Follow the release preflight and check the [global ASPM guard](#deferring-link-power-management-on-the-first-scan)
before requesting the test. Confirm the command line has one
ASPM argument, the kernel acknowledged it and the PCI device
list is empty. Leave the buses unregistered.

```sh
ssh "$pixel" 'tr " " "\n" </proc/cmdline | grep "^pcie_aspm="'
ssh "$pixel" 'dmesg | grep -F "PCIe ASPM is disabled"'
ssh "$pixel" 'ls -A /sys/bus/pci/devices'
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-pci-ext'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect pci-ext < tools/shiba-wlan-pcie.sh
```

The kernel checks `CONFIG_PCIEASPM` and
`pcie_aspm_support_enabled()` before claiming pins or applying
power. It rejects both a missing ASPM implementation and active
ASPM support. On success it repeats [the private bus reads](#private-pci-bus-reads)
through the retry checks, including the 4 KiB size checks.

The [Linux extended capability walker][extended-walk] runs
three searches on each function. The test compares every header
with the [measured root](#pixel-8-l1-substate-result) and
[endpoint](#pixel-8-extended-list-result) paths. It admits only
the next expected aligned dword, through `170` on the root and
`300` on the chip. The step from `13c` to `150` skips the device
serial number. A missing capability must consume the entire list
without a read error. The first fault blocks further accesses.

| Capability | Root offset | Root reads | Endpoint offset | Endpoint reads |
| --- | --- | ---: | --- | ---: |
| L1 PM Substates | `160` | 3 | `240` | 7 |
| Resizable BAR | Absent | 4 | `220` | 6 |
| Data Link Feature | `170` | 4 | Absent | 8 |

The [host model](../tests/wlan-reference/pci-read-model.h)
uses the target kernel's [`pci_find_ext_capability()`][ext-find]. It checks
all 32 header reads, including the two complete negative searches,
and injects a bad ID, a malformed link and an all-ones reply at
each read in turn. The test also checks bus and function identity,
access width, link state and route cleanup. It passed 7,920
simulated boots, including a repeat with address and undefined
behavior sanitizers.

### Pixel 8 PCI extended discovery result

The temporary kernel acknowledged the single `pcie_aspm=off`
argument. The guard passed before power-up. The link reached
Gen1 ×1 L0 in two polls. The configuration records through the
[retry check](#pixel-8-retry-control-result) matched the earlier
run. The new record gives root and endpoint offsets in that order.
Here `000` means the search reached the end of the list.

```text
PCI ext aspm=off l1ss=160/240 rebar=000/220 dlf=170/000 reads=11/21 writes=0
```

Linux found L1 PM Substates on both ends, Resizable BAR only on
the BCM4398 and Data Link Feature only on the root port. The six
searches read 32 headers. PCI configuration writes stayed blocked.
Neither function was registered. No BAR access, DMA or firmware
load was attempted.

UART matched all 44 records. PERST was high in 9 of 182 samples.
The controller parked at `05` through six restore pairs and passed
all eight isolation checks. The regular NixOS kernel read PMU
`3ec8` as `000000c0` twice before and twice after the test. The
return boot had no ASPM override and no extended discovery trigger.
All 36 boot ranges and slot flags matched their preflight values.

### Private PCI Virtual Channel reads

Use a fresh temporary USB boot with `--wlan-pci-test`. Follow
the [release preflight](#one-endpoint-reset-release) and check
the [ASPM option and empty device list](#private-pci-extended-capability-lookups).
Request only the VC test. It includes the six extended searches.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-pci-vc'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect pci-vc < tools/shiba-wlan-pcie.sh
```

The searches verify the endpoint VC header at `160` and the
next header at `1b0`. The test then reads the capability fields
used for [save buffer sizing](#virtual-channel-sizing-during-registration).
Each pair must match. The driver rejects all-ones responses and
checks the configuration route after each read.

| Endpoint offset | When read |
| --- | --- |
| `164` | Always. Bits 2–0 count extended channels and bits 6–4 count the low-priority subset. |
| `168` | Only if the low-priority count is nonzero. |
| `170` | Always after validating both counts. This is VC0. |
| `17c`, `188`, `194`, `1a0` | One per extended channel, in order. |

Reject a low-priority count above the extended count or more
than four extended channels before reading any dependent field.
The mapping also restricts VC samples to the seven listed
endpoint offsets. The report includes VC0 in `count` and pads
unread fields with zero. No table pointers are followed. No VC
control or status register is read or written.

The [host test](../tests/wlan-reference/pci-read-model.h) exercises
VC0 alone and all five resources, including nonzero table pointers.
It injects all-ones replies at each position, a change within each
pair, an excessive channel count and an impossible low-priority
count. The model checks the exact stopping point and rollback.

### Pixel 8 Virtual Channel result

The [extended capability searches](#pixel-8-pci-extended-discovery-result)
matched the previous USB boot. This record followed them.

```text
PCI VC 164=00000000 168=00000000 count=1 caps=00000000/00000000/00000000/00000000/00000000 passes=2 writes=0
```

The two reads of Port VC Capability 1 at `164` returned zero.
The BCM4398 advertised only VC0. Its resource capability at
`170` also read zero twice. The driver skipped `168` and all
additional resources. Their zero fields are padding. The VC0
record ends at `17b`, before the LTR header at `1b0`.

The [Linux allocation replay](#virtual-channel-sizing-during-registration)
requested eight bytes of VC state, four for Port Control and four
for VC0 Control. The model checked the two capability reads and
no table requests. The live probe left both functions unregistered,
blocked PCI configuration writes and made no BAR accesses, DMA
requests or firmware loads.

The Gen1 ×1 link reached L0 in two polls. UART matched all 45
records and PERST was high in 9 of 182 samples. The controller
parked at `05` through six restore pairs. Eight checks of the
isolated clocks and controller matched the idle values.
The regular image read PMU `3ec8` as `000000c0` twice before
and twice after the test. The return boot had no ASPM override
or VC trigger. Both boots preserved all 36 boot ranges and
the slot flags. KeyMint unlock and a 1 MiB USB echo passed on
each boot.

### Root retry visibility under reset

Reproduce the [Linux enable write][rrs-enable] with Wi-Fi powered
off, PERST held low and link training disabled. Use the
[release preflight](#one-endpoint-reset-release) on a fresh USB
test boot. Run the action once and reboot after any attempt.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-bridge-rrs'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect bridge-rrs < tools/shiba-wlan-pcie.sh
```

1. Require the [original bridge header](#pixel-8-bridge-result),
   closed outbound regions, zero Command and the PCI Express
   capability header `00420010` at `70`. Check Root Capabilities
   (`8e`) and Root Control (`8c`) as two halfwords and as a
   shared dword. Require `00010000`.
2. Write `0010` to Root Control with a 16-bit access. Require
   `00010010` using the same checks. If the first check fails,
   repeat it once to decide whether the value can be restored.
   Never overwrite an unexpected value.
3. Restore `0000` with another 16-bit write. Require `00010000`
   again and check the bridge and isolation guards. If the
   restore is unconfirmed, allow one more clear only after all
   guards pass and the register pair still reads `00010010`.
   Either retry makes the test fail. Leave Root Status untouched.

The [host model](../tests/wlan-reference/atu-stage-model.c)
covers 228 read faults, 44 guard failures, 136 faults during
restore retries and 128 single-bit changes to register values.

### Pixel 8 retry visibility result

The root port accepted both 16-bit writes on the first attempt.

```text
DBI RRS 8c=0000/0010/0000 8e=0001 width=16 writes=2 cmd=0
```

Root Capabilities remained `0001` and the shared dword read
`00010000`, `00010010` and `00010000` in order. The other 22
records matched the [bridge test](#pixel-8-bridge-result).
UART matched all 23 records. PERST read low in all 182 samples,
including 15 with the pin configured as an output. Wi-Fi
stayed off. All eight clock and controller checks matched after
isolation. PMU `3ec8` read `000000c0` twice before the test and
twice on the regular NixOS USB boot afterward.

This confirms that Linux can change and restore the visibility
bit. The link stayed down, so the test leaves the handling of a
real retry completion unverified.

### Root port INTx masking under reset

The [Linux mask check][intx-mask] toggles Command bit 10 during
setup. Test that bit on the root port while the Wi-Fi chip is
off, PERST is low and the link is down. Follow the
[release preflight](#one-endpoint-reset-release) on a fresh
USB test boot. Run this once and reboot after any attempt.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-bridge-intx'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect bridge-intx < tools/shiba-wlan-pcie.sh
```

1. Require the [idle bridge header](#pixel-8-bridge-result) and
   disabled outbound regions. Read Status at `06`, Command at
   `04` and the shared dword. Require `0010`, `0000` and `00100000`.
2. Write `0400` to Command using a 16-bit access. Verify both
   words and the combined value `00100400`. Restore `0000` with a
   second 16-bit write. Never write Status. Keep I/O, memory
   decoding and bus mastering off.
3. Require the original values and repeat the bridge and
   isolation checks. If a readback fails, allow a clear only
   while the complete Type 1 header matches the masked state,
   all outbound regions are disabled, the PHY is ready, link
   training and the DBI override are off, and both words still
   match. Allow at most one retry of the restore. Any failed
   readback fails the trial even if recovery succeeds.

The [host model](../tests/wlan-reference/atu-stage-model.c)
exercises 227 read faults, 44 guard failures, 42 faults during
restore retries and 128 single-bit changes to register values.

### Pixel 8 root INTx result

```text
DBI INTx 04=0000/0400/0000 06=0010 width=16 writes=2 cmd=0
```

The Pixel accepted both writes on the first attempt. Status
remained `0010`. The shared dword read `00100000`, `00100400` and
`00100000`. The other 22 records matched the
[bridge test](#pixel-8-bridge-result). UART matched all 23 records.
PERST stayed low across 182 samples, including 17 as an output.
The eight isolation checks passed. PMU `3ec8` read `000000c0`
twice on the regular USB image before and after the trial.

This checks the root port's mask bit only. With Wi-Fi powered off,
the test cannot establish endpoint behavior or interrupt delivery.

### Root setup under reset

The [target Linux scan](#single-device-setup-before-registration)
and [isolated DBI model](../tests/wlan-reference/atu-stage-model.c)
share a [15-request trace](../tests/wlan-reference/root-setup-model.h).
The scan model checks all 15 requests. The temporary kernel performs
the first 14 with Wi-Fi off, PERST asserted, the link down and all
outbound regions disabled. It keeps RRS visibility enabled across
the sizing probes and the SERR change. The radio stays in reset
throughout. No PCI device is created.

| Requests | Root register | Operation |
| --- | --- | --- |
| 1 | Root Control at `8c` | Enable retry visibility with `0010` |
| 2–3 | Command at `04` | Set `0400` and restore zero using halfword writes |
| 4–13 | `10`, `14`, `38`, `1c`, `28` | Size and immediately restore each field in [probe order](#root-port-sizing-under-reset) |
| 14 | Bridge Control at `3e` | Enable SERR forwarding with `0002` |
| 15 | PMCSR at `44` | Linux requests `8008`. The test checks for `0008` and skips the write |

PME is already disabled. Writing bit 15 would acknowledge any pending
wake event, even one that arrived after the last read. Require paired
samples of the PM capability, PMC and PMCSR before enabling RRS, before
and during SERR forwarding, and after both controls are restored.
Undo SERR first, then RRS. A changed bridge header can prevent safe
rollback. Return to the regular USB image after any attempt.

Follow the [release preflight](#one-endpoint-reset-release) with
`--wlan-pci-test` on a fresh temporary USB boot. Confirm Linux
disabled ASPM before issuing the one request.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-root-setup'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect root-setup < tools/shiba-wlan-pcie.sh
```

The host model injected 1,529 single read faults, 304 failed guards
and 16 dropped writes. Each failed the trial and left the original
registers intact. All eight simulated PME events remained pending.
The model also rejected five unexpected masks and preserved 93
foreign register values during SERR and RRS changes.

### Pixel 8 root setup result

The 14 reversible requests passed in scan order. The driver checked
all five masks against the [measured values](#pixel-8-root-port-sizing-result)
and restored all five fields. PMCSR stayed at `0008` across eight
samples. SERR and RRS returned to zero in that order.

```text
DBI root setup rrs=0010 intx=0400 sizes=5 serr=0002 pmcsr=0008 pm_writes=0 writes=14 undo=2 cmd=0
```

The other 22 records matched the [bridge test](#pixel-8-bridge-result).
UART matched all 23 kernel records. PERST stayed low across 182
pin samples, including 19 as an output. All eight checks of the
isolated controller and clocks passed. Linux reported no PCI devices.
The test did not exercise device registration or clear PME status.
On the regular USB image, PMU `3ec8` read `000000c0` twice before
and twice after the test. Both boots unlocked automatically and
passed a 1 MiB USB echo. All 36 boot ranges and both slot flags
matched the baseline.

### Scanning the root snapshot

This test separates Linux device registration from writes to the PCIe
controller. Under PERST, it reads 29 local configuration dwords twice.
It skips the MSI message registers, Root Status at `90` and all extended
space. The ID, Type 1 header, PM state, capability chain and retry
support must match the previous measurements. As in the [private
bus test](#pixel-8-root-port-class-result), Linux sees class `060400`
and revision 1. The hardware class stays zero.

Once the controller is isolated and the UFS and port locks have been
released, the kernel [creates a temporary root bus][root-create] with
no address windows or firmware parent. It holds the rescan and removal
lock from creation to teardown. Configuration callbacks are available
only to the calling task, on that bus and function zero. They have no
MMIO mapping. Reads must be aligned, inside the captured fields and
within a 512-read budget. The bus has no MSI delivery, extended space
or native LTR. The [single-device scan][single-scan] registers one
device. The driver never enables binding or scans a subordinate bus.

| Phase | Expected configuration writes to the RAM copy |
| --- | --- |
| Discovery | The 14 [root setup requests](#root-setup-under-reset), including all five measured size responses |
| Power management | One `8008` request at PMCSR, leaving `0008` in the copy |
| Removal | One more `8008` request during [device stop][root-stop-device] |

The scan must finish with the expected identity, BAR and ROM sizes,
capabilities, D0, retry visibility and INTx mask support. A failed scan
still goes through [stop][root-stop] and [removal][root-remove]. The
callbacks close before removal and the initial host bridge reference
is released afterward. The driver checks that the bus is gone.

On a fresh USB image, follow the [release preflight](#one-endpoint-reset-release)
with `--wlan-pci-test`. Check that the PCI bus and device lists are
empty before and after the request. Return to the regular image afterward.

```sh
ssh "$pixel" 'ls -A /sys/class/pci_bus /sys/bus/pci/devices'
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-root-scan'
ssh "$pixel" sh -s -- --expect root-scan < tools/shiba-wlan-pcie.sh
ssh "$pixel" 'ls -A /sys/class/pci_bus /sys/bus/pci/devices'
```

The [host model](../tests/wlan-reference/root-scan-model.c) runs the
driver callbacks and the target PME helper with simulated PCI objects.
It exercises 58 snapshot faults, 60 request mutations, absent devices,
registration errors, extra or missing stop requests, stale accesses
and a bus still visible after removal.

### Pixel 8 root scan result

On the Pixel the native PCI core registered the RAM-backed function
as a PCIe Root Port on a temporary bus. The core logged the expected
1 MiB BAR, 64 KiB ROM and PME support from D0, D3hot and D3cold.
The memory ranges reflect the measured size masks applied to a
copy with zero base addresses. Linux did not assign resources.

```text
PCI host bridge to bus 0000:00
pci 0000:00:00.0: [144d:a5a5] type 01 class 0x060400 PCIe Root Port
Root scan id=a5a5144d class=06040001 cfg=256 reads=103 setup=15 stop=1 hw_writes=0 removed=1
```

The 103 reads include the stop phase. The 15 setup writes and the
separate stop write matched in order. The PCI device and bus lists
were empty before and after. UART matched all 23 driver records.
PERST stayed low across 182 pin samples, including 17 as an output.
All eight isolation checks passed. The radio remained off and the
scan had no access to the BCM4398.
The regular USB image read PMU `3ec8` as `000000c0` twice before
and twice after the trial. Automatic unlock and the 1 MiB USB echo
passed on both boots. All 36 boot ranges and the slot flags matched.

### Scanning the BCM4398 snapshot

Use a fresh temporary USB boot with `--wlan-pci-test`. Follow the
[release preflight](#one-endpoint-reset-release) and check that ASPM
is disabled. This test powers Wi-Fi, releases reset and trains the link.
It uses the [private PCI reads](#private-pci-bus-reads) and captures
29 root and 26 endpoint dwords twice with bus numbers `00/01/01`.
These include endpoint Link Capabilities 2 at `d8`. The scan excludes
MSI addresses, the vendor capability body and extended space. A failed
read, mismatch or hardware cleanup error prevents registration.

Only after isolating the PHY and releasing the hardware does Linux
scan the two RAM copies. It [adds bus 1][add-secondary] under the
root port and [scans function 0][single-scan]. Both functions can
appear briefly in sysfs. Only the scanning task can access the
configuration copies. The callbacks apply the
[measured BAR masks](#pixel-8-bar-sizing-result) in RAM. The kernel
checks the subsystem ID, capabilities, D0 and resource sizes, then
stops and removes both devices, child first. Driver binding, address
assignment, interrupts and DMA stay off.

```sh
ssh "$pixel" 'ls -A /sys/class/pci_bus /sys/bus/pci/devices'
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-ep-scan'
ssh "$pixel" sh -s -- --expect ep-scan < tools/shiba-wlan-pcie.sh
ssh "$pixel" 'ls -A /sys/class/pci_bus /sys/bus/pci/devices'
```

Both listings must be empty before and after. Verify isolation, then
restart into the regular USB image to clear retained PMU bit 10.
The `hw_writes` field covers the PCI core callbacks only. The powered
capture programs the controller and the temporary CFG0 route.

The [host model](../tests/wlan-reference/root-scan-model.c) exercises
both functions, including route guard failures, 132 write mutations,
failure to create or look up the child bus, out-of-order removal
and late access.

### Pixel 8 BCM4398 scan result

The live link reached Gen1 x1 in two polls. Ten of the 182 GPIO
samples caught PERST high. After shutdown, Linux registered the
captured BCM4398 on bus 1 with revision 3 and subsystem `14e4:4398`.
The three 64-bit BARs measured 64 KiB, 4 MiB and 1 MiB in the scan.
BAR 4 is prefetchable. Their zero bases reflect unassigned addresses.

```text
pci 0000:00:00.0: [144d:a5a5] type 01 class 0x060400 PCIe Root Port
pci 0000:01:00.0: [14e4:4444] type 00 class 0x028000 PCIe Endpoint
EP scan id=444414e4 class=02800003 cfg=256 reads=125/102 setup=15/18 stop=ep/root buses=1/0 hw_writes=0 removed=1
```

The core made 125 root and 102 endpoint reads against the copies.
Its 15 root and 18 endpoint setup writes matched in order. During
stop it requested a second PME acknowledgement on the endpoint
(`4c=c008`) followed by the root (`44=8008`). All 35 writes stayed
in RAM. Linux removed bus 1 before bus 0. No device or bus remained.

UART matched all 44 records. The first 43 also matched the earlier
powered PCI read. The checker rejected 69 earlier reports
and every single deletion, duplication and adjacent swap. Eight checks
of the clocks and isolation matched. On return to the regular image,
PMU `3ec8` again read `000000c0` twice. Both boots passed a 1 MiB
USB echo. All 36 boot ranges and the slot flags stayed unchanged.

This verifies conventional PCI registration and teardown using
the captured fields. Live function registration, interrupts and
networking remain untested.

### Scanning with live configuration reads

The [paired scan](#scanning-the-bcm4398-snapshot) registers two
devices after shutdown. The live scan runs the same PCI core paths
while the link is in L0. It takes the PCI rescan lock before the port
and UFS locks. It holds the active UFS reference throughout the test.

The two captures supply the expected hardware values. For each
configuration read the driver checks the link and the CFG0 route,
reads one aligned dword from the selected function and checks the
route again. All three steps run under the [PCI configuration
lock][cfg-lock]. The callback uses direct MMIO only. The GPIO and
PMU checks run outside that lock, before and after the scan.

An unexpected register value or route change fails the scan and
blocks subsequent callback access to hardware. The driver overlays
the bridge class and any fields changed by Linux in RAM. It checks
the original hardware word even for those reads. This lets Linux
size resources and exercise its PME handling with the measured
masks and without changing the live BARs or acknowledging wake events.

The scan stops both functions, revokes access to the live mappings
and removes both buses before restoring the route. The final record
requires successful PCI teardown and hardware cleanup. Driver binding,
address assignment, interrupt delivery and DMA remain disabled.

Use a fresh temporary USB boot with `--wlan-pci-test` and the
[release preflight](#one-endpoint-reset-release). Confirm that ASPM
is disabled, the PCI bus and device lists are empty and serial is
recording. The radio will power on once.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-live-scan'
ssh "$pixel" sh -s -- --expect live-scan < tools/shiba-wlan-pcie.sh
ssh "$pixel" 'ls -A /sys/class/pci_bus /sys/bus/pci/devices'
```

Check the empty lists, clocks and isolation. Return to the regular
USB image to clear retained PMU bit 10 even if verification fails.

The [route model](../tests/wlan-reference/live-scan-model.c) changes
each of the 19 guard reads on both sides of an access to each
function. It also covers six combinations of scan and power check
outcomes. The [PCI model](../tests/wlan-reference/root-scan-model.c)
injects an error and a changed value at each of its 47 simulated
configuration reads, including reads during removal.

### Pixel 8 live scan result

The Pixel registered the BCM4398 on bus 1 while the link was up at
Gen1 x1. All 125 root and 102 endpoint configuration reads matched
the live hardware baseline, including the reads during stop. The PCI
core requested the same 15 and 18 setup writes and two stop writes as
in the paired scan. All 35 stayed in RAM. The three BARs retained
their original base addresses of zero on the chip.

```text
pci 0000:00:00.0: [144d:a5a5] type 01 class 0x060400 PCIe Root Port
pci 0000:01:00.0: [14e4:4444] type 00 class 0x028000 PCIe Endpoint
Live scan id=444414e4 class=02800003 cfg=256 reads=125/102 setup=15/18 stop=ep/root buses=1/0 hw_writes=0 removed=1
```

All 17 PCI messages matched the [snapshot run](#pixel-8-bcm4398-scan-result)
after removing timestamps. UART showed the PCI messages before the
shutdown report this time. The first 43 driver records were unchanged.
The final record confirms live reads and removal of both buses.
The checker rejected 70 older logs and all single omissions,
duplications and adjacent swaps. UART matched all 44 records.

PERST was high in 12 of 182 pin samples. The controller parked at
`05` on all six restore pairs. All eight clock and isolation checks
passed. The bus and device lists were empty again at the end.
After the regular USB boot, both reads of PMU `3ec8` returned
`000000c0`. The 1 MiB USB transfers passed on both boots.
All 36 boot ranges and slot flags matched the original readings.

This test covers temporary registration with live reads and no
hardware configuration writes by the PCI core. It leaves the
radio powered down.

### Claiming the Wi-Fi memory ranges

The [live scan](#scanning-with-live-configuration-reads) checks the
three endpoint sizes. The claim test asks Linux to reserve their
[measured layout](#pixel-8-combined-layout-result) in the system
resource tree. This is a temporary software reservation. Hardware
BARs retain zero base addresses, memory decoding and bus mastering
stay off, and PCI configuration writes stay in RAM.

Before creating the root bus, request the first 6 MiB of the
identity-mapped host range as one busy, exclusive resource. Refuse
any overlap. A [header fixup][bar-fixup] marks the BCM4398 on this
temporary bus as non-mappable before Linux [creates the sysfs BAR
files][bar-visibility]. Require this flag before changing any addresses.
The fixup checks the scanning task, bus and configuration operations.

The registered bridge supplies the [child's memory window][bar-child].
Check that Linux [finds the intended parent][bar-parent] before each
[claim][claim-resource]. Expect the following tree in address order.

| Resource | First byte | Last byte | Size |
| --- | --- | --- | --- |
| Host aperture | `60000000` | `605fffff` | 6 MiB |
| Bridge memory window | `60000000` | `605fffff` | 6 MiB |
| BAR 2 | `60000000` | `603fffff` | 4 MiB |
| BAR 0 | `60400000` | `6040ffff` | 64 KiB |
| BAR 4, prefetchable | `60500000` | `605fffff` | 1 MiB |

Check every parent and sibling. [Release][release-resource] BARs
4, 0 and 2, then the bridge window. Restore each original descriptor,
including flags after an unsuccessful claim. Remove both buses and
release the host aperture last. The final record requires successful
teardown and hardware cleanup. The [host model](../tests/wlan-reference/claim-model.c)
runs the kernel's claim, release and resource tree operations with
simulated PCI parents, conflicts and release failures.

Use a fresh `--wlan-pci-test` USB boot. Follow the [release
preflight](#one-endpoint-reset-release), confirm ASPM is off and
verify that the aperture is free in `/proc/iomem`.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-claim'
ssh "$pixel" sh -s -- --expect claim < tools/shiba-wlan-pcie.sh
ssh "$pixel" 'ls -A /sys/class/pci_bus /sys/bus/pci/devices'
```

Verify that the same address range is free again and neither bus
remains. Check the clocks and isolation and return to the regular
USB image to clear retained PMU bit 10.

### Pixel 8 PCI resource claim result

Linux claimed the three BCM4398 BARs under the bridge window in the
table above. The PCI core logged the host range and the four releases
in reverse claim order. The driver checked that the host range had no
remaining children before releasing it and verifying its removal.

```text
pci_bus 0000:00: root bus resource [mem 0x60000000-0x605fffff]
pci 0000:01:00.0: BAR 4 [mem 0x60500000-0x605fffff 64bit pref]: releasing
pci 0000:01:00.0: BAR 0 [mem 0x60400000-0x6040ffff 64bit]: releasing
pci 0000:01:00.0: BAR 2 [mem 0x60000000-0x603fffff 64bit]: releasing
pci 0000:00:00.0: bridge window [mem 0x60000000-0x605fffff window]: releasing
PCI claim window=60000000-605fffff bars=60400000/60000000/60500000 sizes=00010000/00400000/00100000 decode=0 mmap=0 released=3/1/1
```

The other 17 PCI messages matched the [live scan](#pixel-8-live-scan-result)
after removing timestamps. The first 44 driver records matched byte
for byte, including 227 live reads and 35 writes confined to RAM.
UART confirmed all 45 records. The checker rejected 71 older reports
and every single omission, duplication and adjacent swap.

PERST was high in 13 of 182 pin samples. Both buses disappeared and
all eight clock and isolation checks passed. The regular USB boot
restored PMU `3ec8` to `000000c0` on both reads. The host range was
free before the test and on the return boot. Both boots passed the
1 MiB USB transfer, with all 36 boot ranges and slot flags unchanged.

The kernel now tracks the measured layout during discovery. The chip
still has zero BAR bases and cannot decode memory transactions in
this test.

### Matching the reservations to the chip

The [claim test](#claiming-the-wi-fi-memory-ranges) proves Linux can
reserve all three ranges. The match test programs the low word of
each BCM4398 BAR while the PCI devices are registered and Linux owns
the ranges. It leaves the hardware bridge memory window and outbound
memory regions alone. Memory decoding, driver binding and bus
mastering stay off.

Use the [release preflight](#one-endpoint-reset-release) on a fresh
`--wlan-pci-test` USB boot with ASPM disabled. Check that the host
range is free before and after the test.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-match'
ssh "$pixel" sh -s -- --expect match < tools/shiba-wlan-pcie.sh
ssh "$pixel" 'ls -A /sys/class/pci_bus /sys/bus/pci/devices'
```

1. Check the full resource tree, sizes and parents. Match each start
   address to the target after masking off the BAR type bits. Require
   zero high words and the expected low flags before programming.
2. Run the [guarded assignment](#temporary-bar-assignment). The PCI
   core's configuration writes stay in RAM, as reported by
   `hw_writes=0` in the live scan. The separate configuration path
   writes BARs 0, 2 and 4 on the chip and restores them in reverse.
   Ten checks each read the ID, six BAR words and command/status.
3. Require restoration before releasing the resources and stopping
   PCI. An unexpectedly idle BAR during restore fails this test even
   if the final state is correct. On an error check the log for
   unconfirmed undo, keep the endpoint in reset and return to the
   regular image. Never issue a second trigger on the same boot.

The [host model](../tests/wlan-reference/claim-model.c) exercises
the claim and assignment together. It injects faults at each of the
80 reads, changes the bus master bit at all ten checks and drops each
of the six writes in turn. It also tests resource conflicts, a stale
upper BAR word, an early return to idle and cleanup order.

### Pixel 8 BAR match result

The BCM4398 returned the addresses reserved by Linux. Its low BAR
words included the expected 64-bit memory flags, with prefetching
only on BAR 4. The upper words stayed zero. The configuration
command stayed clear through assignment and rollback.

```text
PCI match bars=60400004/60000004/6050000c writes=3/3 decode=0 restored=1
```

The driver verified each of the three assignments and restored all
three low words before releasing the reservations. The first 45
driver records matched the [claim run](#pixel-8-pci-resource-claim-result)
byte for byte. All 22 PCI messages matched after removing timestamps.
UART matched all 46 driver records and confirmed the release order.
The log checker rejected 72 older reports, all single omissions and
duplications, and all adjacent swaps.

PERST was high in 14 of 182 samples. Both buses disappeared, the
host range was free again and all eight clock and isolation checks
passed. The regular USB image restored PMU `3ec8` to `000000c0`
on both reads. The slot flags and 36 boot ranges matched throughout.
Both USB transfers passed. The test covered address assignment on
the chip. It did not send traffic through the memory window.

### Checking the bridge window under Linux ownership

The [BAR match test](#matching-the-reservations-to-the-chip) leaves
the bridge window untouched. This test runs the [combined address
layout](#combined-address-layout) while Linux holds the three BARs,
their parent bridge window and the host aperture. Keep ASPM disabled
and use the [release preflight](#one-endpoint-reset-release) on a
fresh `--wlan-pci-test` USB boot. Check the host range before and
after the run.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-owned-layout'
ssh "$pixel" sh -s -- --expect owned-layout < tools/shiba-wlan-pcie.sh
ssh "$pixel" 'ls -A /sys/class/pci_bus /sys/bus/pci/devices'
```

1. Check the bridge window flags, parent and inclusive range
   `60000000–605fffff`. Verify each BAR against the resource tree.
2. Program the three low BAR words. Set the bridge memory register
   to `60506000` and enable outbound region 1 with the same base,
   limit and PCI target. Region 0 still carries the configuration
   reads. Region 2 stays disabled.
3. Check all six BAR words, the ID and command/status again. Neither
   command register may enable decoding or bus mastering. Driver
   mappings stay disabled. The PCI core's writes stay in RAM.
4. Disable and restore region 1, restore the bridge, then restore
   the BARs in reverse order before releasing any reservation.
   Verify bus removal, reset and isolation. Return to the regular
   image to clear PMU bit 10 even if the test failed. Check for
   unconfirmed rollback and never retry on the same boot.

The [host model](../tests/wlan-reference/claim-model.c) checks
the extra eight configuration reads with region 1 enabled. It
injects a fault at each of the 88 reads, changes the bus master
bit at each of 11 checkpoints and drops each of the 16 writes in
turn. The driver must reject stale window metadata before the first
write.

### Pixel 8 owned bridge window result

```text
PCI owned layout=60506000 atu1=60000000/605fffff/60000000 enable=0/1/0 cmd=0/0 reads=88 restored=1
```

On the Pixel the bridge memory register read back as `60506000`.
Outbound region 1 went from disabled to enabled and back to disabled.
The link reached Gen1 ×1. PERST was high in 13 of 182 pin samples.
All three BARs, the bridge and the translation settings were restored
before release. The resource tree was clear afterward. This checks
configuration and rollback. No memory transactions went to the chip.

The first 46 records matched the [BAR match result](#pixel-8-bar-match-result)
byte for byte. The 22 PCI messages matched after removing timestamps.
UART agreed with all 47 driver records. The checker rejected 73 older
reports, every single omission and duplication, and every adjacent
swap. All eight isolation checks passed. Both PMU reads on the
regular return kernel were `000000c0`. The slot flags and 36 boot
ranges were unchanged, and USB passed a 1 MiB transfer on both boots.

### Cycling memory decoding under Linux ownership

Use the [release preflight](#one-endpoint-reset-release) on a fresh
`--wlan-pci-test` USB boot with ASPM disabled. Check that the entire
host range is free. This extends the [owned bridge window](#checking-the-bridge-window-under-linux-ownership)
with the [command cycle](#memory-decoding). The endpoint and bridge
can forward memory transactions during the test. Leave other PCI
tools and drivers idle.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-owned-decode'
ssh "$pixel" sh -s -- --expect owned-decode < tools/shiba-wlan-pcie.sh
ssh "$pixel" 'ls -A /sys/class/pci_bus /sys/bus/pci/devices'
```

1. Claim all three BARs, check the bridge reservation and program the
   matching addresses and outbound translation. Keep the endpoint
   unbound and BAR mappings disabled.
2. Use a 16-bit command write to enable only memory decoding on the
   BCM4398. Check that the bridge command is still clear. Open the
   bridge, then close the bridge before closing the endpoint.
3. Check the endpoint identity, six BAR words and command/status after
   each write. These 32 additional reads bring the direct configuration
   path to 120 reads. The four command writes are separate from the
   16 address and translation writes. All configuration writes issued
   by the generic PCI core still stay in RAM.
4. After both commands are clear, roll back the windows and BARs and
   release the reservations. Confirm reset, isolation and removal.
   If either close cannot be verified after the retry, the driver
   keeps the exclusive host range reserved until reboot. Never repeat
   the trigger. Return to the regular kernel and check the range and
   PMU state again.

The [host model](../tests/wlan-reference/claim-model.c) tests 135
endpoint read faults and 135 bridge command read faults. It drops
each of the 20 writes independently. It also checks both stuck
decoder cases and rejects any access through a BAR.

### Pixel 8 owned memory decoding result

The BCM4398 negotiated Gen1 ×1. With all three BARs reserved,
the endpoint command changed from 0 to 2, followed by the bridge
command. Both returned to zero in reverse order. The test only set bit 1
(memory space). No BAR was mapped, and bus mastering stayed off.

```text
PCI owned layout=60506000 atu1=60000000/605fffff/60000000 enable=0/1/0 cmd=cycle reads=120 restored=1
PCI owned decode ep=0/2/2/2/0 bridge=0/0/2/0/0 width=16 writes=4 restored=1
```

The first 44 driver records and all 22 PCI messages apart from
timestamps matched the [previous run](#pixel-8-owned-bridge-window-result).
The last four records identify the decode cycle separately. UART
matched all 48 records. The parser rejected 74 earlier reports
and every single omission, duplication and adjacent swap.

PERST was high in 15 of 182 samples. Both PCI devices disappeared,
the range was free again and all eight isolation checks passed.
The regular kernel read PMU `3ec8` as `000000c0` twice. The USB
transfer passed on each boot and all 36 boot ranges matched.

### ChipCommon under Linux resource ownership

On a fresh `--wlan-pci-test` USB boot, follow the
[release preflight](#one-endpoint-reset-release) and confirm that the
host range is free. This action runs the
[owned memory cycle](#cycling-memory-decoding-under-linux-ownership)
with one read of the BCM4398 identity.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-owned-chipid'
ssh "$pixel" sh -s -- --expect owned-chipid < tools/shiba-wlan-pcie.sh
```

After claiming all three BARs, check the live address words and the
selector pair. Request a private four-byte mapping at the claimed
BAR0 start. The kernel maps memory at page granularity. The one
32-bit read is at offset zero. Require the full ID, close both
decoders, restore the address words and selector, and unmap before
releasing the resources. Keep bus mastering and driver mappings off.
Return to the regular USB image to verify isolation and the PMU.

The [host model](../tests/wlan-reference/claim-model.c) injects a fault
at each of 163 CFG0 reads and 149 bridge command reads. It checks all
22 dropped writes individually, six wrong IDs and both stuck decoder
cases. The 120 reads in the layout report cover assignment and the
decode cycle. The other 43 cover preflight and selector checks.

### Pixel 8 ChipCommon result under Linux resource ownership

The first 48 records matched the [decode test](#pixel-8-owned-memory-decoding-result).
The additional record confirmed the expected ChipCommon ID and cleanup.

```text
PCI owned chipid=60034398 selector=18001000/18000000/18001000 addr=60400000 reads=1 writes=0 unmapped=1
```

The link reached Gen1 ×1 in two polls. PERST was high in 15 of
182 samples. UART matched all 49 records, and the same 22 PCI
messages appeared after removing timestamps. The parser rejected
113 earlier reports and 146 edits to this report. All eight
isolation checks passed. The regular USB kernel read the PMU
as `0xc0` twice. All 36 boot ranges matched on both boots.

### Live PCI configuration

On a fresh `--wlan-pci-test` USB boot, complete the
[release preflight](#one-endpoint-reset-release) and confirm that the
host range is free. This test changes configuration registers on both
sides of the link. Use a separate boot for any repeat.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-live-config'
ssh "$pixel" sh -s -- --expect live-config < tools/shiba-wlan-pcie.sh
```

The PCI core issues the 35 requests seen in the
[live scan](#pixel-8-live-scan-result). Forward 14 root and 18 endpoint
writes. Keep the class override in software. Compare hardware readback
with the measured masks, including the all-ones upper BARs. Omit the
two root PMCSR stores and the redundant endpoint stop store. Clear
only the endpoint PME enable during setup. Write zero to the
write-one-to-clear status bit and fail if a pending event appears.

Restore SERR and retry visibility on the bridge before scanning the
child. Run the [owned ChipCommon check](#chipcommon-under-linux-resource-ownership)
with bus mastering off. On removal, restore the endpoint PME enable
and verify both configuration images. The three cleanup stores are
counted separately from the PCI core writes. Release all five resource
claims and return to the regular USB kernel to check the PMU.

The [host model](../tests/wlan-reference/live-config-model.h) tests
dropped writes, damaged readbacks, register and link faults, pending
PME status, foreign values and persistent restore failures.

### Pixel 8 live configuration result

Linux enumerated the root and BCM4398 with 125 and 102 configuration
reads respectively. The link entered L0 on poll two. Linux forwarded
14 root and 18 endpoint writes. The root PMCSR stayed at `0008` and
the endpoint moved from `4108` to `4008` and back. Three cleanup
writes restored both images. No PME status was acknowledged.

The private BAR0 read returned `60034398`. All 22 PCI log records
matched the previous ChipCommon trial after removing timestamps.
Serial and the kernel log agreed on all 50 test records. The pin
sampler observed PERST high in 14 of 182 samples. After teardown
both PCI devices and buses were gone and the aperture was free.
The regular USB boot read PMU `3ec8` as `000000c0` twice.

Both boots passed automatic root unlock, two checks of 36 storage
ranges and a 1 MiB USB echo. Bus mastering remained off.

### Wi-Fi endpoint INTx masking in L0

Use the [release preflight](#one-endpoint-reset-release) on a
fresh temporary USB boot. This action trains the link, unlike the
[root port check](#pixel-8-root-intx-result). Issue it once. Return
to the regular USB image and check PMU bit 10 after any attempt.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-ep-intx'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect ep-intx < tools/shiba-wlan-pcie.sh
```

1. Check the endpoint inventory and capability chain twice.
   Require the [measured PCIe profile](#pixel-8-endpoint-rcb-result)
   and a stable Gen1 ×1 link. The only enabled outbound window
   is CFG0 for bus 1, device 0, function 0.
2. Read Status at `06`, Command at `04` and their shared dword.
   Require `0010`, `0000` and `00100000`. Write `0400` to Command
   as a halfword, repeat all three reads, then write `0000` as a
   halfword and verify the original values. This isolates the
   [INTx mask check][intx-mask]. Neither write touches Status.
3. Verify the root Command is zero, the link is in L0 and the
   route is unchanged after every access. Check endpoint Link
   Control and Status again. The 13 additional reads cover
   three checks of Command and Status (nine reads), plus two
   link reads before and two after the toggle. On failure, stop
   the transactions, close the route and assert reset.
   Do not retry a write.

The [host model](../tests/wlan-reference/id-model.h) passed 3,128
simulated boots. It checks the address, value and width of each
write, drops each write separately, changes the PCIe profile,
injects a failed read at each of the 13 samples and changes 16
bits individually at each sample. The private PCI bus write
callback remains disabled.

### Pixel 8 endpoint INTx result

```text
CFG0 INTx 04=0000/0400/0000 06=0010 width=16 reads=13 writes=2 root=0 restored=1
```

The endpoint accepted both 16-bit writes. Its Command word
changed from `0000` to `0400` and back to `0000`. Status stayed
`0010`, the root Command stayed zero and both sides kept I/O,
memory decoding and bus mastering off. Together with the
[root port test](#pixel-8-root-intx-result), this accounts for
the four mask writes in the [setup model](#single-device-setup-before-registration).
These checks leave interrupt delivery untested.

The Gen1 ×1 link reached L0 in two polls. UART matched all 35
records. Of those, 33 matched the [RCB run](#pixel-8-endpoint-rcb-result)
exactly. Only the action name and the write report changed.
PERST was high in 8 of 182 samples. After reset, the controller
held `05` through all six restore pairs. The eight isolation
checks passed. PMU `3ec8` still had bit 10 set (`000004c0`) after
isolation. The regular USB kernel read `000000c0` twice before
and twice after the trial.

### Common-clock controls in L0

Use the [release preflight](#one-endpoint-reset-release) on a
fresh temporary USB boot. Issue `common-clock` once. Return to
the regular USB image and check PMU bit 10 after any attempt.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-common-clock'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect common-clock < tools/shiba-wlan-pcie.sh
```

1. Train the Gen1 ×1 link and verify the same endpoint inventory,
   capabilities and [PCIe controls](#pixel-8-endpoint-rcb-result).
   Require Link Status `1011` on the endpoint and `3011` on the
   root port. Both report a slot clock. Both Link Controls start
   at zero.
2. Follow the [Linux clock helper][aspm-clock] up to the retrain
   request. Set Common Clock Configuration (bit 6) on the Wi-Fi
   chip, then the root port. Clear the chip first, then the port.
   Use four 16-bit writes. Leave Retrain Link and Status untouched.
3. Check both ends before the first write and after every write.
   Each check reads the endpoint Command and Status together,
   then Link Control and Status together. Check L0, the CFG0 route,
   root Command and root Link Control and Status before, between
   and after these reads. Both Command words must stay zero.
4. On failure, stop endpoint accesses. Once a root write has been
   attempted, allow one local clear only if a fresh check shows
   the expected route and root word `30110040`. Keep the error
   even if the clear succeeds. Close the route and assert PERST.

The [host model](../tests/wlan-reference/id-model.h) ran 3,378
simulated boots. It drops individual writes, changes the measured
profile, flips bits in the sampled words and checks recovery when
the root bit stays set. These faults are simulated only.

### Pixel 8 common-clock result

```text
CFG0 clock bc=0000/0040/0040/0000/0000 80=0000/0000/0040/0040/0000 width=16 writes=4 retrain=0 cmd=0
```

The Wi-Fi chip and root port accepted all four writes. The Gen1 ×1
link reached L0 in two polls and passed the L0 checks at all five
stages. Both ends returned to their original Link Control values.
Bus mastering and I/O and memory decoding stayed off. This checks
the control bits. It does not demonstrate retraining.

UART matched all 35 records. Only the action name and clock report
differed from the [endpoint INTx run](#pixel-8-endpoint-intx-result).
PERST was high in 9 of 182 independent samples. All six restore
pairs held `05` after reset. The eight isolation checks passed.
PMU `3ec8` read `000004c0` after isolation. The regular USB kernel
read `000000c0` twice before and twice after the test.

### One common-clock retrain

Run the [release preflight](#one-endpoint-reset-release) on a fresh
temporary USB boot. Issue `retrain` once. Use the regular USB image
to check PMU bit 10 after the trial. If the driver reports that a
restart is required, save the console log and restart without
probing the controller again.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-retrain'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect retrain < tools/shiba-wlan-pcie.sh
```

1. Repeat the [common-clock setup](#common-clock-controls-in-l0)
   through the check with both controls at `0040`. The starting
   link must be Gen1 ×1, in L0, with Link Training (LT) and Link
   Bandwidth Management Status (LBMS) clear.
2. Write `0060` once to the root Link Control halfword at `80`.
   Withhold endpoint transactions while polling the local link
   state. Require LT at least once or a new LBMS. The driver rejects
   a wait that reaches 100 ms and samples at most 4,800 times.
3. Require L0 with the request and LT clear. Accept root status
   `3011` or `7011` for Gen1 ×1 and `7013` for Gen3 ×1. The latter
   requires LBMS. Wait another 100 ms, then recheck the link,
   root controls and route before using CFG0. Require endpoint
   status `1011` or `1013` at the same speed as the root.
4. Check both clock bits again and restore the pair in the
   original order. Keep both Command words zero. Leave the
   adjacent Link Status fields alone. The reported `link` is
   the verified root word after clearing both clock bits. Clearing
   them does not request another speed change. End the trial with
   reset and controller shutdown.

The [polling model](../tests/wlan-reference/retrain-model.h)
checks the order of the local reads and rejects any endpoint
access during training. The full driver test passed 3,670 simulated
boots. Cases include a missed LT pulse, a dropped request, stuck
training, mismatched speeds, a link change during settling and
power or register failures. The [report checker](../tools/shiba-wlan-pcie.sh)
rejects a clear LT with no other evidence of retraining.

### Pixel 8 retraining result

The first trial required a return to Gen1. It recorded this
timeout on the root port.

```text
DBI retrain error=-110 polls=27 link=70130040 state=038d8a91 lt=1 lbms=1
```

Both training indicators were observed. The low six state bits
were `11` (L0), and `7013` in Link Status meant Gen3 ×1. The
Gen1-only check rejected the new speed before the next endpoint
read. Linux asserted PERST and stopped the link at `05` for all
100 checks. The driver could not verify rollback and left clocks
and isolation unrestored. UART matched all 28 records. After the
required restart the regular kernel verified isolation, all 27
clock readings and two PMU reads of `000000c0`.

The second trial allowed the measured Gen3 ×1 state while keeping
the initial Gen1 ×1 check. The driver recorded the following result.

```text
CFG0 retrain request=0060 polls=2 lt=1 lbms=1 link=70130000 width=16 writes=5 restored=1 cmd=0
```

The initial `Route link=30110000` describes the link before the
request. The retrain took two polls. Linux saw LT and a new LBMS,
then checked the Gen3 ×1 root and endpoint status words (`7013`
and `1013`) after settling. The driver verified that both Link
Control words returned to zero. Both Command words stayed zero.
The result establishes the negotiated speed. No payload throughput
test was performed.

UART matched all 35 records. Only the action name and retrain
report differed from the [clock-only run](#pixel-8-common-clock-result).
PERST was high in 15 of 182 independent samples. The controller
held `05` for all six restore pairs. All eight isolation checks
passed. PMU `3ec8` read `000004c0` after isolation. The regular
USB kernel read `000000c0` twice before and twice after the trial.

### L1 PM Substates registers

Start with the [release preflight](#one-endpoint-reset-release)
on a fresh temporary USB boot. This test brings the link to L0
and sets up a temporary configuration route. It leaves the clock
bits, L1 controls and endpoint configuration unchanged. Use the
regular USB kernel for the isolation check after restarting.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-l1ss'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect l1ss < tools/shiba-wlan-pcie.sh
```

1. Verify the [eight endpoint headers](#pixel-8-extended-list-result)
   twice. Require each word to match before following its pointer.
2. Starting at the [root AER header](#pixel-8-configuration-size-result),
   compare two passes over at most 16 DBI headers below `700`.
   Require aligned forward links, skip device serial numbers and
   reject duplicate or overlapping L1 PM Substates capabilities.
3. Read Capabilities, Control 1 and Control 2 twice at each end
   with this capability. A missing root capability gets an explicit
   absence record. Read endpoint Command before, between and
   after the passes. Check the link and configuration route after
   each read. Stop on drift or an all-ones reply.
4. Check the ordered records, PERST, link shutdown, clock and pin
   restoration and PMU bit 10. Save the failure record and restart
   without another request if the driver rejects the trial.

The [register model](../tests/wlan-reference/l1ss-model.h)
checks read order, offsets, guards and cleanup. Its synthetic
root has a serial number capability before the L1 registers.
The two success cases cover presence and absence on the root.
The [report checker](../tools/shiba-wlan-pcie.sh) requires the
same list and payload boundaries.

### Pixel 8 L1 substate result

The Gen1 ×1 link reached L0 in two polls. Both endpoint header
passes matched the [earlier list](#pixel-8-extended-list-result).
The root chain had four entries. Offsets and words are hexadecimal.

| Root offset | Header | Capability |
| --- | --- | --- |
| `100` | `14820001` | Advanced Error Reporting |
| `148` | `16010019` | Secondary PCI Express |
| `160` | `1701001e` | L1 PM Substates |
| `170` | `00010025` | Data Link Feature |

| Device | Offset | Capabilities | Control 1 | Control 2 |
| --- | --- | --- | --- | --- |
| Root | `160` | `0079461f` | `00004600` | `00000028` |
| Wi-Fi | `240` | `0029081f` | `00000000` | `00000028` |

Both passes agreed. Both ends advertised L1.1 and L1.2 through
ASPM and PCI-PM, with all four enable bits clear. The test made
no request to enter L1. It measured the starting state before
common-clock setup. Timings after a Gen3 retrain remain unverified.

UART matched all 48 records. PERST was high in eight of 182
samples. All six restore pairs held `05` after the stop. The
eight isolation checks passed. PMU `3ec8` reported `000004c0`
after isolation. The regular USB kernel reported `000000c0`
twice before the test and twice after the restart.

### Endpoint wake enable test

Use the [release preflight](#one-endpoint-reset-release) on a fresh
temporary USB boot. The `pme` action changes the Wi-Fi chip's wake
setting while the link is in L0. The `pci-read` action remains
read-only.

```sh
ssh "$pixel" 'printf "1\n" > /sys/kernel/debug/shiba-wlan-pme'
ssh "$pixel" 'dmesg | grep "shiba-wlan-pcie:"'
ssh "$pixel" sh -s -- --expect pme < tools/shiba-wlan-pcie.sh
```

1. Run all 53 root and 69 endpoint reads from the [PMCSR test](#pixel-8-pmcsr-result).
   Require `0008` at root `44` and `4108` at endpoint `4c` on
   both passes. Both devices must be in D0, both commands clear
   and neither wake event pending.
2. Write `4008` once at endpoint `4c` to clear PME enable. Use
   one 16-bit CFG0 access. Bit 15 stays zero in the write so a new
   pending event remains latched. Recheck the route and repeat
   the five reads at each end, including both commands.
3. If the values still match apart from pending status, restore
   `4108` once and repeat the checks. A pending event in either
   set of readbacks fails the trial even after restoration.
   If the route or controls change unexpectedly, stop without
   further endpoint writes. Close the route, assert reset and
   check isolation. Return to regular NixOS after any attempt.

The PCI callbacks still reject writes. Their `writes=0` records
cover the initial reads. The separate `CFG0 PME` line covers
the two direct writes and 20 more reads. No BAR access, DMA,
device registration or interrupt delivery is involved.

The host model passed 6,053 simulated boots. It checks all 32
single-bit variations of the two starting words, each dropped
write, 60 changes to the non-status bits after the writes and
four cases with a new pending event. Each event stayed pending
through restoration in the model. The driver flagged all four.

### Pixel 8 endpoint PME result

The BCM4398 accepted both changes on a live Gen1 ×1 link. Bit 8
cleared and then returned to its starting value. Both ends remained
in D0 with the PCI commands clear.

```text
PCI PMCSR 44=0008/0008 4c=4108/4108 width=16 passes=2 writes=0 cmd=0
CFG0 PME 44=0008/0008 4c=4008/4108 width=16 reads=20 writes=2 cmd=0 restored=1
```

| Register | Before | After disable | After restore |
| --- | --- | --- | --- |
| Root PMCSR at `44` | `0008` | `0008` | `0008` |
| Endpoint PMCSR at `4c` | `4108` | `4008` | `4108` |

No sample had bit 15 set. The pending-event cases remain
simulation results. Linux's [normal acknowledgement](#power-management-during-device-registration)
writes a one to that bit and has yet to run on the Pixel.

UART matched all 39 records. Apart from the new PME record and
the action name, the report matched the [read-only run](#pixel-8-pmcsr-result).
L0 took two polls. PERST was high in 9 of 182 samples. The
controller parked at `05` through six restore pairs. All eight
isolation checks passed. After restarting the regular NixOS USB
image, both PMU `3ec8` readings matched the initial `000000c0`.

### PCI probe model

Run the [host test](../tests/wlan-reference/test-pci-probe.py) from
the repository root with a matching Linux checkout.

```sh
python3 -B tests/wlan-reference/test-pci-probe.py "$kernel"
```

The test compiles the kernel's BAR sizing and decoding functions,
[bridge window probe][model-windows], [device configuration][model-config]
and PCIe capability accessors. The [fixture](../tests/wlan-reference/pci-probe-model.c)
supplies the [Type 1 header](#pixel-8-bridge-result),
[endpoint BARs](#pixel-8-bar-sizing-result), [ROM](#pixel-8-rom-sizing-result)
and [PCIe fields](#pixel-8-pci-bus-read-result) from separate Pixel
measurements. It uses memory for configuration space and identity
address translation. It omits extended capability discovery, L1
substate save buffers, ACPI, host initialization, bus numbering,
resource assignment and driver binding. No hardware is needed.

The model varies four root port responses independently across
16 combinations. With all four enabled it reproduces the
[measured masks](#pixel-8-root-port-sizing-result), including the
1 MiB BAR and 64 KiB ROM range. The other cases suppress one or
more responses to test absent resources and ignored writes.

#### Single-device setup before registration

The [scan model](../tests/wlan-reference/pci-scan-model.h) calls
[`pci_scan_slot()`][pci-slot] for all 32 slot numbers on each bus,
as in the [child bus loop][scan-child]. Only slot zero is populated.
The root bus rejects the other 31 vendor ID requests at the bus
callback. The [single child check][slot-only-one] skips all 31 on
the downstream bus. With ARI off, both headers [stop the function
scan][slot-next] at function zero. The fixture counts one request to
initialize ASPM for the downstream link and stubs the operation.

The model checks that a second [single-device lookup][single-scan]
returns the same device without more writes. It runs
[`pci_scan_device()`][scan-device] and
[`pci_setup_device()`][pci-setup] with the measured first extended
headers, the root class override and the measured BAR masks. The
model supplies the known PCIe offsets and stubs platform discovery,
speed reporting, fixups, device allocation and [registration][device-register].
It does not register a host bridge or deliver interrupts.

Two steps can write configuration space before sizing the BARs.

* [Port setup][port-type] reads the root port's Root Capabilities
  word at `8e`. If bit 0 is set, [Linux requests software visibility
  of Request Retry Status][rrs-enable] (RRS) by setting bit 4 of
  Root Control at `8c`. The model starts Root Control at zero and
  tries both capability values. If the write fails, Linux still
  sets `config_rrs_sv`. The [Pixel measurements](#pixel-8-retry-control-result)
  select the supported case with visibility initially disabled.
  The [isolated write test](#pixel-8-retry-visibility-result)
  confirmed the enable and restore on that port.
* [The INTx mask check][intx-mask] reads Command at `04`, toggles
  bit 10, reads it back and restores the original word. For both
  devices the modeled 16-bit writes are `0400` and `0000`. Linux
  checks the toggle, but does not verify the restore. Refusing only
  the restore left `0400` in Command with `broken_intx_masking` clear.
  Both the [root port under reset](#pixel-8-root-intx-result)
  and the [Wi-Fi endpoint in L0](#pixel-8-endpoint-intx-result)
  accepted the toggle and restored the original Command word.

Thirteen paired scans cover read-only and writable INTx masks,
individual write failures and both RRS cases. The two functions
together requested 24 sizing writes, four INTx writes and zero or
one RRS write. Four further cases run device configuration and PM
initialization at the registration boundary. The totals below
include SERR forwarding, RCB and two PMCSR writes. These counts
apply only to the functions exercised by the model.

| Modeled operations on both functions | RRS unsupported | RRS supported |
| --- | ---: | ---: |
| Setup only | 28 | 29 |
| Setup, configuration and PM with LTR deferred | 32 | 33 |
| Setup, configuration and PM with native LTR | 34 | 35 |

With the measured RRS support and native LTR deferred, the
[combined scan](../tests/wlan-reference/pci-scan-model.h) checks
all 256 bytes of conventional configuration space on both
functions after each scan. The first 15 writes target the root.
Only RRS visibility and SERR forwarding remain changed. The next
18 writes target the endpoint. Only its PME enable bit changes,
and the root retains both changes. These results cover the
modeled fields and assume no pending events.

#### Retry visibility and scan timeouts

In 96 host cases the model varies all five Root Control bits, the
support bit and write refusal. When the port reports support, the
core requests a 16-bit write even if visibility is already enabled.
It preserves the other four control bits and the adjacent capability
word. The model checks the hardware word independently of the Linux
flag after a refused write.

The [vendor ID reader][pci-vendor] recognizes vendor ID `0001` as a
retry request. The fixture supplies that response on the endpoint
and records [requested delays][pci-rrs] without sleeping. With three
retries, a valid fourth ID ended the wait after 7 ms. A read error
on the third access stopped it after 3 ms. Continuous retries under
the scan's 60,000 ms argument took 17 reads and 65,535 ms of
requested delays. Linux tests the next delay against the argument
before each sleep. Neither failed scan reached setup or requested
link power management. The private presence test passes zero and
stops on the first retry with no delay.

#### Common clock during link initialization

The [slot scan][pci-slot] calls [ASPM link initialization][aspm-init]
after discovering the downstream device. The release image has
`CONFIG_PCIEASPM=y` and the default policy. A separate
[host fixture](../tests/wlan-reference/pci-clock-model.h) runs
the [sanity check][aspm-sanity], the [capability checks][aspm-cap]
through common-clock setup, the [clock helper][aspm-clock] and
the [retrain helper][aspm-retrain]. Its wait loop comes from
[`pcie_wait_for_link_status()`][aspm-wait] in the target kernel. The fixture
supplies Link Status and a clock ticking once per millisecond
and counts speed updates. These writes are outside the scan totals
above. The test stops before exit latency calculations and ASPM policy.

The endpoint advertises role-based error reporting. Both ends
support L1. The recorded [root Link Status](#pixel-8-route-result)
was `3011` and [endpoint Link Status](#pixel-8-endpoint-rcb-result)
was `1011`. Both have Slot Clock Configuration set. Link Control
was zero on both ends. The model recorded these 16-bit requests
with successful writes and simulated waits.

| Function | Offset | Value | Purpose |
| --- | --- | --- | --- |
| Wi-Fi chip | `bc` | `0040` | Select common clock |
| Root port | `80` | `0040` | Select common clock |
| Root port | `80` | `0060` | Request retraining |

If either wait timed out, Linux requested a restore of both
clock bits. Starting with both bits clear, either a failed setup
write with successful waits or a failed restore after a timeout
left only one bit set. Refusing the retrain request still led to
the second wait. It could succeed on the first poll without ever
observing training.

The 48 cases cover all four initial clock pairs, both waits,
each refused write and Link Bandwidth Management Status (LBMS).
The timeout tests check the original bit on each end separately.
A clear training bit at 999 ms passed, even across clock wrap.
Holding it set for 1,000 ms timed out. With `CONFIG_PCIEPORTBUS`
disabled, the model leaves an injected LBMS set (`7011`).
It also checks the gates for missing L1 support and failed
sanity checks. The [paired control test](#pixel-8-common-clock-result)
and [retrain test](#pixel-8-retraining-result) exercise the two
steps separately on the handset.

#### Deferring link power management on the first scan

The [clock model](../tests/wlan-reference/pci-clock-model.h)
also runs the [boot option handler][aspm-off] and the start of
[link initialization][aspm-init]. With `pcie_aspm=off`, Linux
still calls the sanity check, then returns before allocating
link state. This skips both common-clock retraining and L1
substate initialization on this path. The option is global.
Use it only on a temporary image for the first scan.
[`pcie_no_aspm()`][aspm-no] leaves the link initialization
path open. Clearing `native_ltr` affects a different set of
writes during device configuration. None of these controls
prevents BAR sizing, interrupt or wake configuration.

#### L1 substate timing after retraining

Linux [checks L1 PM Substates][aspm-substates] after common-clock
setup. If either capability is absent Linux skips this part of
initialization. Both were [present on the Pixel](#pixel-8-l1-substate-result).

The [host fixture](../tests/wlan-reference/pci-l1ss-model.c)
runs the target [L1.2 timing code][aspm-timing] with measured
and synthetic inputs. It checks 2,048 pairs of capability fields and LTR
settings, 256 enable pairs, missing capabilities and matching
timings. Disabling the latency tolerance reporting (LTR) path
prevents ASPM L1.2. If both ends support PCI-PM L1.2, timing
writes can still occur with LTR off.

| Synthetic initial state | Dword writes requested by timing setup |
| --- | ---: |
| Neither form of L1.2 shared, or all timing words already match | 0 |
| Timings differ and both L1.2 modes are off | 5 |
| Timings differ and either end has L1.2 enabled | 9 |

The five writes program Control 2 on both ends, common-mode
restore time on the root, then the threshold on both ends. The
other four disable L1.2 on the chip then the root and restore the
enables in reverse order. These counts cover the timing helper
only. No L1 substate controls were written on the Pixel.

#### Replay of the Pixel timings

Using the Gen1 values above, Linux selects the longer common-mode
restore time (70 µs on the root, 8 µs on the chip) and power-on
time (150 µs on the root, 50 µs on the chip). Adding 2 µs for
power-off and 4 µs for L1.2 gives 226 µs. The threshold rounds
up to 221 units of 1,024 ns.

| Order | Target | Offset | Initial word | Requested word |
| ---: | --- | --- | --- | --- |
| 1 | Root Control 2 | `16c` | `00000028` | `00000079` |
| 2 | Endpoint Control 2 | `24c` | `00000028` | `00000079` |
| 3 | Root Control 1 | `168` | `00004600` | `00004600` |
| 4 | Root Control 1 | `168` | `00004600` | `40dd4600` |
| 5 | Endpoint Control 1 | `248` | `00000000` | `40dd0000` |

Both LTR settings produced the same five requests. All enables
stayed clear. Dropping each write in turn left one incorrect
timing word in four of five cases. Write 3 already matched.
The helper repeated all five writes on a second initialization,
even after success. Its early return compares both complete
Control 1 words against the same value, while only the root
receives the restore field. These results describe the host
model. The Pixel's response to writes still needs testing.

#### Expected writes with the measured controls

The sizing and configuration tests below omit port setup, the
INTx mask check and PM initialization. The model runs each
combination twice, once per LTR policy.
The root port and endpoint each go through sizing followed by
device configuration. Both commands stay zero.
Offsets and data are hexadecimal. Widths are in bits. Each sizing
pair includes a read of the same width and offset between writes.

| Target | Offset | Width | First write | Restore |
| --- | --- | --- | --- | --- |
| Root BAR low and high | `10`, `14` | 32 | `ffffffff` each | `00000004`, `00000000` |
| Root ROM | `38` | 32 | `fffff800` | `00000000` |
| Root I/O range | `1c` | 16 | `e0f0` | `0000` |
| Root prefetchable base upper half | `28` | 32 | `ffffffff` | `00000000` |
| Endpoint BARs | `10` through `24` | 32 | `ffffffff` each | `4`, `0`, `4`, `0`, `c`, `0` |
| Endpoint ROM | `30` | 32 | `fffff800` | `00000000` |

The 24 sizing writes restored both headers in all 32 combined
runs. With native LTR enabled, the model recorded 28 writes.
The other four writes were 16-bit controls. Linux enabled LTR at
root `98` and endpoint `d4` with `0400`, enabled SERR forwarding at
root `3e` with `0002` and wrote the existing `0000` to endpoint
Link Control at `bc`. Three bits remained changed. The equal
128-byte payload settings needed no adjustment.

With both LTR enable bits initially clear and the host's
[`native_ltr` flag clear][ltr-owner], the model recorded 26 writes.
Only SERR forwarding changed persistently. Linux still wrote the
existing value to endpoint Link Control, so a first enumeration
with this policy still needs to handle that access. This result
covers only the selected functions. The Pixel's host policy is
unchanged.

#### What a failed write looks like

The test refused each of the 24 sizing writes once in each of the
16 cases. Linux continued through the remaining writes. Of the 384
injected errors, 136 failed restores left a register changed.
The remaining 248 failures left no difference in the final
configuration bytes. These counts describe test coverage. They
give no estimate of hardware failure rates.

The 34 control tests cover policy changes and failed LTR setup.
In one test the model refused both root LTR writes. Linux set
[`ltr_path`][model-ltr-path] after the first refusal. It tried to
[enable the root again][model-ltr-retry] before enabling the
endpoint. Both software flags ended up set even though the root
control remained clear.

For a live test, record the first failed transaction, check the
actual controls on both sides and verify each restored word.
A final header comparison alone misses failed probes. Keep these
checks separate from the later resource assignment and DMA work.

#### Interrupt controls during device registration

The [interrupt model](../tests/wlan-reference/pci-msi-model.c)
uses the [two measured capability lists](#pixel-8-interrupt-capability-result).
It first calls [`pci_bus_find_capability()`][bus-cap-walk] for PM,
MSI, PCIe and MSI-X before registration. The eight independent
lookups take 44 reads and no writes. The searches find all six
expected offsets and return zero for both MSI-X lookups.

During registration Linux [checks MSI and MSI-X][init-caps]
before initializing power management. The model compiles the
target [capability walker][msi-walk] and the [MSI][msi-init]
and [MSI-X][msix-init] initializers. Together the initializers
make 10 reads on the root port and 11 on the endpoint. They read
`008a` at `52` and `5a` respectively and request no writes.

With MSI enabled in the model (`008b`), Linux requests a 16-bit
write of `008a`. A refused write leaves MSI enabled. A failed
control read returning `ffff` causes a write request for `fffe`,
which the fixture rejects. A controller needs to check both the
access result and the requested value. These cases ran offline.

#### Immediate readiness and ARI forwarding

The [combined scan model](../tests/wlan-reference/pci-scan-model.h)
runs the target [Immediate Readiness check][imm-ready] before PM
initialization. It reads Status as a halfword on each function.
Both measured words are `0010`, so bit 0 stays clear.

After PM initialization, [ARI setup][ari-init] has no upstream
bridge to check for the root itself. For the endpoint it reads
one dword from the root at `94`. The measured Device Capabilities 2
word `00010c1f` has bit 5 clear. Linux returns before searching
the endpoint for Alternative Routing-ID Interpretation (ARI)
or writing the forwarding control. All four combined cases
confirmed the three reads and no extra writes.

#### Virtual Channel sizing during registration

Linux [allocates save buffers][pci-saves] when a device is
registered. [Virtual Channel setup][vc-alloc] runs even if
the boot option disabled ASPM. The [endpoint list](#pixel-8-extended-list-result)
places Virtual Channel (VC) at `160` with the next header at
`1b0`. The [root list](#pixel-8-l1-substate-result) has no VC
capability.

The [sizing model](../tests/wlan-reference/pci-vc-model.c)
runs the target [VC sizing function][vc-size] and
[allocation helper][cap-alloc] with the measured capability
positions. It models the lookups and checks each allocation.
A control access, an arbitration table access or any write fails
the test. Linux reserves 14 bytes of PCIe state on each function.
The endpoint also gets four bytes for LTR and a variable VC
buffer. After sizing, the allocation helper checks again for
the VC capability. Sizes exclude the kernel's bookkeeping.

* Linux reads Port VC Capability 1 at `164`. A nonzero count of
  low-priority extended channels adds a read at `168`.
* It then reads one resource capability per channel, including
  VC0, starting at `170` with a stride of 12 bytes. At most five
  complete resources fit before `1b0`. A read of just the first
  dword at `1ac` would miss an overlap with the next header.
* The model covers 36 pairs of channel counts and a case with
  arbitration tables. A failed first read returning all ones
  led Linux to request ten reads in total, including `1b8` and
  `1c4` beyond the VC capability. A failed VC0 resource read
  alone increased the requested save buffer from 8 to 40 bytes.

The [Pixel run](#pixel-8-virtual-channel-result) needed only VC0.
Keep the offset bounds in the bus operations during registration.
Treat configuration errors as failures even when the sizing
helper returns a positive size.

#### Power management during device registration

The 26 and 28 writes above cover sizing and device configuration.
Even [scanning a single device][single-scan] calls
[`pci_device_add()`][device-register], which runs
[capability initialization][init-caps] after configuring the device.
That stage has its own writes.

Both the [root port](#pixel-8-root-port-result) and
[the endpoint](#pixel-8-endpoint-capability-result) advertise power
management events (PME). [Linux PM initialization][init-pm] calls
[`pci_pme_active(dev, false)`][pm-active] for such devices.
Its [register helper][pm-helper] reads the PM Control/Status
register (PMCSR) and writes a halfword with bit 8 clear and bit 15
set. This disables PME and requests clearing the pending status,
even when PME was already disabled.

The [live PMCSR values](#pixel-8-pmcsr-result) give the following
predictions. Only the reads were tested on the Pixel.

| Device | Offset | Live input | Linux write | Modeled readback |
| --- | --- | --- | --- | --- |
| Root port | `44` | `0008` | `8008` | `0008` |
| BCM4398 | `4c` | `4108` | `c008` | `4008` |

The host test checks the requested write for all 65,536 input
words on each side. It also checks that the helper skips the
write on devices without PME support. A separate model runs
`pci_pm_init()` through [power verification][pm-verify], including
[power-up][pm-up] and the [final state read][pm-current]. It supplies
the known capability offsets and stubs platform power control,
runtime PM callbacks, delays and polling. It models the power
state, PME enable and write-one-to-clear status bits.

With the measured values, Linux reads PMC once and PMCSR three
times on each side. It writes PMCSR once per device. In 32
additional traces the model runs this step after configuring each
device, before moving to the next one. The resulting totals are
30 writes with native LTR and 28 with LTR deferred. With LTR
deferred, SERR forwarding changes on the root port and PME
enable clears on the endpoint.

The 176 standalone cases vary D0 through D3hot, NoSoftReset,
PME enable, pending status and write refusal. Outside D0 the model
also sees a second write of zero to request D0. A failed PME
disable can still leave Linux reporting D0. Check bit 8 separately.

A second test injects an endpoint wake event just after Linux reads
`4108`. If the write fails, the model reads `c108`. If it succeeds,
`c008` clears that new event and the model reads `4008`, exactly
as in the quiet case. Two quiet samples and a matching readback
cannot rule out a lost wake event.

### Boundary before enumeration

The [scan][scan-device] starts with the vendor and device IDs.
Linux can [probe extended configuration space][extended-config]
at `100` before it reaches the Type 0 switch. With `CONFIG_PCI_QUIRKS=y`,
Linux [compares the device ID][extended-alias] with the first dword
at each 256-byte boundary and stops at the first mismatch. The
temporary test stops even if the first comparison matches. Linux
can also [walk the extended list][extended-walk] once the device
has a configuration space larger than 256 bytes.

The [configuration size model](../tests/wlan-reference/pci-size-model.c)
runs Linux's sizing code with PCI quirks enabled. For the measured
BCM4398 header `13c10001`, it reads `100`, `00` and `100` and
reports 4 KiB. With extended access disabled it reports 256 bytes
without a read. A failed first read also gives 256 bytes. Failures
on either of the two alias checks still yield 4 KiB. A controller
must track those errors separately. An emulated device that mirrors
its ID at every boundary takes 17 reads to establish a 256-byte
limit. The [live size test](#pixel-8-configuration-size-result)
reproduced the successful three-read sequence on both devices.
The errors and mirrored ID were tested only in the host model.

During [device configuration][scan-configure], Linux
[locates L1 PM Substates][scan-l1ss] and reserves space to save
state. [Latency Tolerance Reporting setup][scan-ltr] checks
Device Capabilities 2 and Device Control 2 and can enable reporting
depending on the host and upstream path. [Resizable BAR setup][scan-rebar]
caches the capability offset. It leaves BAR sizes alone at that step.

For the measured device, [extended tag setup][scan-tags] exits
because `b0` bit 5 is clear. Linux [compares payload settings][scan-payload]
with the upstream port. Both sides select 128 bytes, so the initial
comparison would return without changing the payload size.
[Relaxed ordering][scan-ordering] is enabled on the endpoint and
Linux can clear it if the root port has the corresponding quirk.
This kernel has `CONFIG_PCIEASPM=y`. With `d0` bit 11 set and `d4`
bit 10 clear, enabling LTR depends on an [upstream LTR path][scan-ltr-path].
The [root port](#pixel-8-pci-bus-read-result) supports LTR (`94` bit 11)
with reporting disabled (`98` bit 10). Linux defaults to [native
control][native-ltr] on a new host bridge. With that default the PCI
core can enable LTR on the root port and then on the endpoint.

[Type 0 setup][type0-setup] [reads the interrupt pin][read-irq] at
`3d` and, for a nonzero pin, the line at `3c`. The paired reads above
cover both fields in a single dword. The [access width test](#pcie-controls-and-access-widths)
uses the same byte accesses as Linux.
Linux then calls [`pci_read_bases()`][read-bases] for all six BARs and
the expansion ROM. [Sizing][size-bars] saves the original word, writes a mask,
reads the response and restores the original word. The [BAR test](#sizing-the-memory-bars)
covered the six standard words at `10` through `24`. Linux also
writes `fffff800` to `30` with the ROM enable bit clear, as in the
[ROM sizing test](#sizing-the-expansion-rom).

One link write to account for is the [Read Completion Boundary][rcb-field]
(RCB). For a physical PCIe endpoint with a visible root port,
[Linux reads the root port's Link Control][scan-rcb] and copies
bit 3 to the endpoint. The measured root port word `30110000`
at DBI `80` has this bit clear. The endpoint's PCIe capability
starts at `ac`, placing [Link Control][link-field] at `bc`.
The [locked accessor][rcb-lock] uses a [16-bit read and write][rcb-write]
even if the bit already matches. Keep the adjacent Link Status at
`be` out of the write. The endpoint read `0000` at `bc`, so the RCB
bits already match.

The root port also needs its own checks. Its [Type 1 header](#pixel-8-bridge-result)
has class zero and command zero. The generic DesignWare setup
[programs the class][rc-class] and [enables I/O, memory decoding
and bus mastering][rc-command]. Linux selects the [Type 1 scan][scan-type1]
by header type, so class zero alone will not prevent sizing the
two local BARs and the bridge ROM. For the measured
window fields Linux would probe the [I/O range][scan-io-range] at
`1c` and [upper prefetchable base][scan-pref-high] at `28` with
temporary writes. The [isolated sizing test](#pixel-8-root-port-sizing-result)
verified these pairs under reset. Later, [bridge error forwarding][scan-serr]
can set [SERR forwarding][serr-field] in Bridge Control at `3e`
if bit 1 is clear. Both [live reads](#pixel-8-root-port-class-result)
returned zero. The PCI core would write `0002` with a 16-bit access.
The [isolated Bridge Control test](#pixel-8-bridge-error-forwarding-result)
verified this access and restoration under reset. Delivery of
endpoint errors on a live link remains untested.

Even with `preserve_config` set,
[`pci_host_probe()`][host-probe] scans before claiming resources
and then assigns any that remain unclaimed. Running that scan
would extend the test to PCI resource allocation, device control
writes and device registration. The temporary actions leave those
steps to a future host driver.

[single-scan]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L2780
[root-create]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L3233
[add-secondary]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L1285
[root-stop-device]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/remove.c#L20
[root-stop]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/remove.c#L142
[root-remove]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/remove.c#L162
[device-register]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L2726
[init-caps]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L2650
[init-pm]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pci.c#L3194
[msi-walk]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pci.c#L467
[bus-cap-walk]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pci.c#L492
[pci-presence]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pci.c#L6394
[pci-rrs]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L2525
[msi-init]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/msi/pcidev_msi.c#L12
[msix-init]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/msi/pcidev_msi.c#L30
[pm-active]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pci.c#L2468
[pm-helper]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pci.c#L2422
[pm-up]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pci.c#L1322
[pm-current]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pci.c#L1162
[pm-verify]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pci.c#L3184
[enable-memory]: https://git.4ray.co/jean/linux-shiba/src/commit/26ae421f7f49f8a6a32d15b1d21a782b46a1bad5/drivers/pci/setup-res.c#L523
[class-read]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L2059
[class-early]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L2084
[class-qcom]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/controller/dwc/pcie-qcom.c#L2499
[class-meson]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/controller/dwc/pci-meson.c#L332
[class-id]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pci.h#L474
[class-port]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pcie/portdrv.c#L777
[class-type]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/include/linux/pci.h#L772
[ltr-owner]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pcie/aspm.c#L1325
[model-windows]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L505
[model-config]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L2452
[model-ltr-path]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pcie/aspm.c#L1336
[model-ltr-retry]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pcie/aspm.c#L1292
[pci-ops]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/include/linux/pci.h#L880
[pci-op-read]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/access.c#L35
[native-ltr]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L675
[scan-serr]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L2416
[serr-field]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/include/uapi/linux/pci_regs.h#L168
[scan-device]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L2597
[aspm-init]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pcie/aspm.c#L1218
[imm-ready]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L2641
[ari-init]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pci.c#L3554
[cap-alloc]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pci.c#L3477
[pci-saves]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pci.c#L3517
[vc-alloc]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/vc.c#L414
[vc-size]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/vc.c#L185
[ext-find]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pci.c#L541
[aspm-off]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pcie/aspm.c#L1846
[aspm-no]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pcie/aspm.c#L1862
[aspm-cap]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pcie/aspm.c#L934
[aspm-sanity]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pcie/aspm.c#L1129
[aspm-clock]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pcie/aspm.c#L409
[aspm-retrain]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pci.c#L4622
[aspm-wait]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pci.c#L4584
[aspm-substates]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pcie/aspm.c#L783
[aspm-timing]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pcie/aspm.c#L677
[pci-vendor]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L2569
[slot-next]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L2821
[slot-only-one]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L2835
[pci-slot]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L2868
[scan-child]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L3084
[rrs-enable]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L1300
[port-type]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L1620
[pci-size]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L1846
[intx-mask]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L1934
[pci-setup]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L2016
[scan-configure]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L2452
[scan-l1ss]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pcie/aspm.c#L70
[scan-ltr]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pcie/aspm.c#L1298
[scan-rebar]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/rebar.c#L52
[extended-alias]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L1801
[extended-walk]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pci.h#L190
[extended-fields]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/include/uapi/linux/pci_regs.h#L722
[extended-config]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L1833
[read-irq]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L1602
[type0-setup]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L2107
[read-bases]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L325
[rcb-field]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/include/uapi/linux/pci_regs.h#L568
[link-field]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/include/uapi/linux/pci_regs.h#L564
[scan-rcb]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L2445
[rcb-lock]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/include/linux/pci.h#L1385
[rcb-write]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/access.c#L520
[scan-ordering]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L2366
[rc-class]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/controller/dwc/pcie-designware-host.c#L1166
[rc-command]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/controller/dwc/pcie-designware-host.c#L1145
[scan-type1]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L2168
[scan-io-range]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L521
[scan-pref-high]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L560
[cfg-lanes]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/access.c#L97
[cfg-lock]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/access.c#L31
[claim-resource]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/setup-res.c#L136
[release-resource]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/setup-res.c#L466
[bar-parent]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pci.c#L748
[bar-visibility]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pci-sysfs.c#L1331
[bar-fixup]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L2746
[bar-child]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L1260
[dw-read-width]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/controller/dwc/pcie-designware.c#L349
[scan-payload]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L2235
[scan-tags]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L2273
[scan-ltr-path]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/pcie/aspm.c#L1346
[rom-mask]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/include/uapi/linux/pci_regs.h#L120
[rom-empty]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L259
[size-bars]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L166
[host-probe]: https://git.4ray.co/jean/linux-shiba/src/commit/44a4f0fbfa32afd4757f743a12f378f4a624921e/drivers/pci/probe.c#L3262

## Remaining work

1. During [link setup][after-config] the stock driver requests bit 10
   of PMU `0x3ec8` and writes
   `0x421` to [UDBG `0xc800`][power-gating]. Bit 10 is separate from
   the isolation control at bit 0. The stock driver closes the PHY
   input again and requests a local [DBI write][dbi-write] of
   `0x12000` at `0x890` before releasing PERST. The
   [stock PMU trace](#stock-pmu-results) showed bit 10 set, and it
   [remained set across isolation](#channel-1-isolation-on-the-pixel-8).
   The [restart trace](#pixel-8-restart-results) showed bit 10
   still set after syscore shutdown and clear on return to NixOS.
   The [paired reads](#udbg-across-the-bit-10-request) confirmed the
   target value at both checkpoints under reset. The
   [master NAK run](#pixel-8-master-nak-result) verified the five
   ELBI words through cleanup. The [timing run](#pixel-8-timing-result)
   verified both dedicated DBI settings with Wi-Fi off.
   The [link state run](#pixel-8-link-state-result) established the
   powered baseline with training disabled.
   Review L1 exit latency and completion timeout separately because
   the fields share words with other capability and status bits.
   The [stock timeout table][zuma-timeout] gives the same controller
   range of 28–44 ms for the initial encoding `0` and stock `5`.
   The [stock probe][probe] also invokes a separate
   [channel 2 power-down helper](https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3088)
   using PMU offset `0x3ecc`. Keep that separate from the channel 1
   isolation control at `0x3ec8`.
2. Bring up the Linux PCI host bridge. The [interface inventory](#pixel-8-erom1-interface-result)
   covers all 66 advertised interfaces and the [extended list](#pixel-8-extended-list-result)
   ends at `300`. The [ROM mask](#pixel-8-rom-sizing-result) read zero.
   The [endpoint control test](#pixel-8-pcie-control-result) verified
   byte, word and dword reads. The [PCI bus read test](#pixel-8-pci-bus-read-result)
   matched those results and checked the root port. The [PCI probe
   model](#pci-probe-model) traced the sizing and control writes.
   The [root port sizing test](#pixel-8-root-port-sizing-result)
   restored all five fields with the endpoint in reset.
   The [class test](#pixel-8-root-port-class-result) returned
   `060400` on the private root bus while preserving revision 1.
   [SERR forwarding](#pixel-8-bridge-error-forwarding-result)
   accepted the 16-bit control change and returned to zero under
   reset. The [RCB test](#pixel-8-endpoint-rcb-result) kept the
   live endpoint header, controls and link unchanged.
   The [PMCSR test](#pixel-8-pmcsr-result) found PME enabled
   only on the endpoint. The [PME test](#pixel-8-endpoint-pme-result)
   disabled and restored it without acknowledging wake events.
   The [interrupt reads](#pixel-8-interrupt-capability-result)
   found MSI disabled on both ends. Linux's
   [MSI initialization model](#interrupt-controls-during-device-registration)
   requested no writes for those values.
   [Linux discovery](#pixel-8-pci-core-discovery-result) confirmed
   both IDs and all conventional capability offsets on private
   buses. The [size check](#pixel-8-configuration-size-result)
   found distinct extended headers on both functions.
   The [retry control check](#pixel-8-retry-control-result)
   confirmed RRS support and zero Command words on both ends.
   The [root port test](#pixel-8-retry-visibility-result) set and
   restored Root Control bit 4 with the endpoint held in reset.
   The [root port](#pixel-8-root-intx-result) and the
   [endpoint](#pixel-8-endpoint-intx-result) accepted and restored
   the INTx mask. Both ends also accepted and restored their
   [common-clock bits](#pixel-8-common-clock-result). The
   [retrain test](#pixel-8-retraining-result) reached Gen3 ×1.
   The [L1 timing replay](#replay-of-the-pixel-timings) identified
   five write requests even with LTR disabled. The
   [extended capability searches](#pixel-8-pci-extended-discovery-result)
   passed with [`pcie_aspm=off`](#deferring-link-power-management-on-the-first-scan).
   The [Virtual Channel test](#pixel-8-virtual-channel-result)
   found only VC0. Limit VC sizing reads to `164` and `170`.
   The host [readiness and ARI checks](#immediate-readiness-and-ari-forwarding)
   requested no additional writes with these headers.
   Clear the host bridge's native LTR flag separately
   to defer both LTR writes. Keep discovery read-only and
   decoding and bus mastering off.
   The [root setup test](#pixel-8-root-setup-result) reproduced
   the first 14 writes and checked PMCSR without writing it.
   The [snapshot scan](#pixel-8-root-scan-result) confirmed root
   registration, a second PME acknowledgement during removal and
   cleanup. The [paired scan](#pixel-8-bcm4398-scan-result) also
   registered the BCM4398 and removed it before the root port.
   The [live scan](#pixel-8-live-scan-result) verified reads during
   registration and stop. Linux [claimed and released the three
   BARs](#pixel-8-pci-resource-claim-result) under the bridge window.
   The [BAR match test](#pixel-8-bar-match-result) verified the
   corresponding addresses on the chip and restored them before
   release. The [owned bridge window](#pixel-8-owned-bridge-window-result)
   also matched outbound region 1 with both decoders off. Linux then
   [cycled both memory decoders](#pixel-8-owned-memory-decoding-result)
   while holding those resources. The [ChipCommon read](#pixel-8-chipcommon-result-under-linux-resource-ownership)
   verified the full ID inside those reservations. The next USB boot
   [forwarded 32 configuration writes](#pixel-8-live-configuration-result)
   and verified rollback. The [retained host](wlan-host.md) then
   held both devices online until an explicit stop. Account for the
   [remaining scan effects](#boundary-before-enumeration).
   Keep the existing BAR sizes.
   Keep I/O and bus mastering off and clear both commands before
   address rollback.
   Verify [interrupt delivery](#channel-1-interrupt-routing)
   and HSI2 DMA constraints independently.
   The reset-first shutdown above covers an unconfigured endpoint.
   The stock [power-off path][zuma-link-off] calls a
   [PME Turn Off helper][turnoff-mode] before asserting reset.
   It then selects the oscillator, disables training and
   [pulses soft power reset][power-reset]. These steps remain untested.
3. Resolve radio support. The current kernel's
   `drivers/net/wireless/broadcom/brcm80211/brcmfmac/pcie.c` lacks
   both the `14e4:4444` device match and a BCM4398 firmware mapping.
   Check chip initialization and firmware protocol support before
   binding a driver. The [host extraction tool](wlan-firmware.md)
   verifies the five private Wi-Fi files for the tested variant.
   Keep them outside the kernel, Nix store and public repositories.

[brcmf-chip-id]: https://git.4ray.co/jean/linux-shiba/src/commit/e80c96e476822f3cc3340f15359f67bec45e6cfd/drivers/net/wireless/broadcom/brcm80211/brcmfmac/chip.c#L965
[brcmf-enum]: https://git.4ray.co/jean/linux-shiba/src/commit/e80c96e476822f3cc3340f15359f67bec45e6cfd/drivers/net/wireless/broadcom/brcm80211/include/soc.h#L9
[brcmf-window]: https://git.4ray.co/jean/linux-shiba/src/commit/e80c96e476822f3cc3340f15359f67bec45e6cfd/drivers/net/wireless/broadcom/brcm80211/brcmfmac/pcie.c#L1844
[brcmf-window-reg]: https://git.4ray.co/jean/linux-shiba/src/commit/e80c96e476822f3cc3340f15359f67bec45e6cfd/drivers/net/wireless/broadcom/brcm80211/brcmfmac/pcie.c#L122
[bridge-memory]: https://git.4ray.co/jean/linux-shiba/src/commit/81a46bdfbe2d2e745efc619742cbf39c4e3dc618/drivers/pci/setup-bus.c#L834
[zuma-pre-detect]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-common.h#77
[dw-pre-detect]: https://git.4ray.co/jean/linux-shiba/src/commit/6c8a777ea2d57383e0d18ba0b08d3ac9308cc76d/drivers/pci/controller/dwc/pcie-designware.h#L385
[zuma-link-off]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#4040
[zuma-limit]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-common.h#20
[zuma-atu]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.h#300
[zuma-atu-enable]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.h#202
[zuma-cfg0]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#1649
[zuma-speed]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3741
[zuma-link-stat]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.h#127
[zuma-vendor]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#4204
[zuma-other-read]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#1810
[zuma-bdf]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.h#212
[zuma-atu0-fields]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.h#299
[zuma-iocc-flag]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#2108
[zuma-iocc]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#1974
[zuma-sysmmu]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#2202
[pm-csr]: https://git.4ray.co/jean/linux-shiba/src/commit/64ad6b594984c365d4730e16650b043ae1a98418/include/uapi/linux/pci_regs.h#L264
[dw-lanes]: https://git.4ray.co/jean/linux-shiba/src/commit/64ad6b594984c365d4730e16650b043ae1a98418/drivers/pci/controller/dwc/pcie-designware.h#L90
[dw-width]: https://git.4ray.co/jean/linux-shiba/src/commit/64ad6b594984c365d4730e16650b043ae1a98418/drivers/pci/controller/dwc/pcie-designware.c#L890
[dw-link]: https://git.4ray.co/jean/linux-shiba/src/commit/64ad6b594984c365d4730e16650b043ae1a98418/drivers/pci/controller/dwc/pcie-designware.c#L1298
[dw-change]: https://git.4ray.co/jean/linux-shiba/src/commit/64ad6b594984c365d4730e16650b043ae1a98418/drivers/pci/controller/dwc/pcie-designware-host.c#L1169
[dw-override]: https://git.4ray.co/jean/linux-shiba/src/commit/64ad6b594984c365d4730e16650b043ae1a98418/drivers/pci/controller/dwc/pcie-designware.h#L216
[dw-setup]: https://git.4ray.co/jean/linux-shiba/src/commit/c06b7887e9282085ff31407690deba54c4928283/drivers/pci/controller/dwc/pcie-designware-host.c#L1110
[root-setup]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3614
[zuma-setup]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3160
[zuma-fields]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.h#125
[zuma-status]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.h#52
[zuma-l0]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-common.h#89
[zuma-quiet]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-common.h#72
[zuma-stop]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3694
[zuma-poll]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3668
[zuma-timeout]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3211
[master-nak]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3609
[master-nak-field]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.h#108
[qch-setup]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3599
[qch-fields]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.h#66
[pending-error]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3713
[pending-clear]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3803
[turnoff-mode]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3503
[after-config]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3564
[machine-trace]: https://android.googlesource.com/kernel/common/+/514632557abd/kernel/power/suspend.c#466
[reboot-chain]: https://android.googlesource.com/kernel/common/+/514632557abd/kernel/reboot.c#86
[restart-path]: https://android.googlesource.com/kernel/common/+/514632557abd/kernel/reboot.c#270
[poweroff-isolation]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#4106
[isolation-default]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#2262
[suspend-isolation]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#5823
[resume-isolation]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#5872
[resume-phydown]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3133
[l2-gating]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-zuma-rc-cal.c#714
[gating-dump]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#2798
[dbi-probe]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#5726
[dbi-caps]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#5404
[dbi-id]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3178
[dbi-exit]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-zuma-rc-cal.c#721
[power-gating]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3567
[dbi-write]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-rc.c#3581
[rx-idle]: https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/pci/controller/dwc/pcie-exynos-zuma-rc-cal.c#29
