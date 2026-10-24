# MAX77759 register initialization

Source stage20 follows `tcpc-contaminant-errors.md`. The existing binding
already accepts `maxim,max77759-tcpci` with `maxim,max33359` fallback.
A specific match now selects typed MAX77759 data before I/O. MAX33359 and the
legacy maxtcpc I2C path keep the old eight-write initialization sequence.
This also changes init selection for existing MAX77759-compatible boards;
it is a chip profile, not a Shiba-only compatible. No Shiba node is enabled.

| Field | MAX33359 behavior retained | MAX77759 profile |
| --- | --- | --- |
| Vendor alert banks | Existing clear | Mask both banks to 0 before clear; top-level vendor bit stays masked |
| Extended status | Clear extended alert before status mask | Status mask before extended alert clear |
| FAULT/VCONN OC | Existing handled fault mask | Same handled fault policy retained |
| POWER_CTRL | Write 0 | Update monitor/alarm/bleed fields, bleed enabled; preserve other fields |
| Vendor VCONN current | No vendor write | Masked 300 mA setting at 0x8b |
| Probe UNINIT | Existing behavior | Return EPROBE_DEFER before programming |

The MAX77759 field values/order come from the pinned Android16 MAX77759
init helper and vendor header under ~/Sources/linux/pixel8-shiba/references/.
Unsupported vendor BC1.2 handling, global unmask 0xff and implicit retries
are not imported. The existing FRS mask/callbacks remain; this round does not
qualify FRS, charging, sourcing or a complete board power policy.

The common TCPCI reset-fault clear is a separate commit: use the byte regmap
write at FAULT_STATUS 0x1f, avoiding an extra write across read-only
EXTENDED_STATUS 0x20. TCPCI R2V1.3 tables 4-1/4-24 define that byte register.
Readiness polling, vendor completion and error order remain unchanged.
The modeled read-only neighbor ignores writes; the regression detects the
extra transport byte, not a claimed hardware status-corruption bug.
[TCPCI specification](https://www.usb.org/sites/default/files/USB_TCPCI_R2_V1p3_30122_CLEAN.pdf).

Actual-C host tests cover all 65,536 POWER_CTRL/VCONN byte pairs, 384 init faults
including RMW no-op and accepted-error paths, 56 probe faults and 392 IRQ faults
across TX hard reset, RX hard reset and power-reset init. Probe UNINIT makes no
writes; errors stop before framework registration. Null and typed legacy match
data retain the old write sequence. The separate byte-access regression executes
the actual raw-write helper and checks width, W1C behavior and four errors.
All stage17-19 Maxim/contaminant/TCPCI/TCPM/I2C regressions still pass.

```sh
python3 tests/tcpc-maxim.py /path/to/linux --irq --max77759
python3 tests/tcpci-init.py /path/to/linux --fault-width
```

These register/framework models do not run the Linux firmware matcher, real
regmap locks, I2C wire or hardware. Probe deferral is not a new runtime reset
readiness/recovery policy. Initialization stops on first error; accepted partial
writes are not rolled back. Other TCPM/reset/contaminant writer ownership and
failed recovery remain unresolved before binding.

No phone command, Android boot image/session or boot belongs to stage20.
Next: explicit USB2 peripheral CC/VBUS/data-switch owners and repeater/PHY/DWC3
integration toward Mobile NixOS stage1/RNDIS, with fresh wire evidence as needed.
Full charging and altmode parity can follow. Evidence:
~/Sources/linux/pixel8-shiba/artifacts/mainline-max77759-init-profile-20/.

## Native verification, 2026-10-24

Kernel `a1a89850f2840f841d7fa8913d389b1325e374b5`, standalone code pin `44efbe801adc2770bea13d32d3e6dbf7df83c801`,
fleet `742777fd2bd7f310c4a18b62e3ff34536a66f95e`. Both evaluate to `/nix/store/qjh31fdnxzdkib0h56yik7dlas7b73jk-pixel8-kernel-bootstrap-7.3-rc7.drv`.
Release `7.3.0-rc7-shiba-tcpc4`; Image 6993928 bytes,
SHA256 `f7f031a03f374ccbdfd9dd2b88ea58e2df88216f6d165446b43d0f8a49f101f3`. Nine strict AArch64 objects pass
`KCFLAGS=-Werror` (165.536s wall time); full Image
passes (479.495s wall time).
All 87 explicit requests survive; strict/full/embedded configs agree. Builds
run natively on pyrocene with `/var/cache/ccache`, explicit builder and local
jobs 0. No new Android boot image/session or boot was created. TCPC remains unbound.

Independent source, package, fleet and native reviews report no blockers.
The exact review harness source and result bytes are preserved under
`review-harnesses/` in the stage20 artifact directory. Additional independent
checks cover 1,280 legacy traces, 65,536 fault/neighbor combinations and nine
real firmware-scoring/I2C accessor cases. Build evidence is not hardware proof.

## Next USB2 boundary

The source audit in `next-usb2-owners.md` identifies a possible reuse path:
mainline `phy-snps-eusb2.c` already has an Exynos2200 variant and an owned
generic repeater PHY lifecycle. Its core register fields and 19.2 MHz dividers
match the pinned Android16 Zuma headers. Zuma still needs distinct reset/enable
timing, tuning and minor-version handling, plus resolved PMU isolation, clocks,
reset and rail owners. This is not a compatible alias or hardware equivalence.

The stock repeater's power-on routine clears its software-disable bit and
applies eight tuning entries, but does not enable its regulator. The stock PHY
calls that routine without checking its return. Port those dependencies through
explicit PHY ownership and propagated errors. Stock DWC3 already selects
peripheral mode; CC/VBUS observation and MAX77759 data-switch ownership remain
necessary. No new node or register write follows from this audit.
