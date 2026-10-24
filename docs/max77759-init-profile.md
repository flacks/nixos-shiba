# MAX77759 register initialization

Source stage20 follows `tcpc-contaminant-errors.md`. The existing binding
already accepts `maxim,max77759-tcpci` with `maxim,max33359` fallback.
A specific match now selects typed MAX77759 data before I/O. MAX33359 and the
legacy maxtcpc I2C path keep the old eight-write initialization sequence.
This also changes init selection for existing MAX77759-compatible boards;
it is a chip profile, not a Shiba-only compatible. No Shiba node is enabled.

| Field | MAX33359 behavior retained | MAX77759 profile |
| --- | --- | --- |
| Vendor alert banks | Existing clear | Mask both banks0 before clear; top-level vendor bit stays masked |
| Extended status | Clear extended alert before status mask | Status mask before extended alert clear |
| FAULT/VCONN OC | Existing handled fault mask | Same handled fault policy retained |
| POWER_CTRL | Write0 | Update monitor/alarm/bleed fields, bleed enabled; preserve other fields |
| Vendor VCONN current | No vendor write | Masked300mA setting at0x8b |
| Probe UNINIT | Existing behavior | Return EPROBE_DEFER before programming |

The MAX77759 field values/order come from the pinned Android16 MAX77759
init helper and vendor header under ~/Sources/linux/pixel8-shiba/references/.
Unsupported vendor BC1.2 handling, global unmask0xff and implicit retries
are not imported. The existing FRS mask/callbacks remain; this round does not
qualify FRS, charging, sourcing or a complete board power policy.

The common TCPCI reset-fault clear is a separate commit: use the byte regmap
write at FAULT_STATUS0x1f, avoiding an extra write across read-only
EXTENDED_STATUS0x20. TCPCI R2V1.3 tables4-1/4-24 define that byte register.
Readiness polling, vendor completion and error order remain unchanged.
The modeled read-only neighbor ignores writes; the regression detects the
extra transport byte, not a claimed hardware status-corruption bug.
[TCPCI specification](https://www.usb.org/sites/default/files/USB_TCPCI_R2_V1p3_30122_CLEAN.pdf).

Actual-C host tests cover all65,536 POWER_CTRL/VCONN byte pairs,384 init faults
including RMW no-op and accepted-error paths,56 probe faults and392 IRQ faults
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
