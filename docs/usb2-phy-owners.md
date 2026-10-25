# USB2 continuation after the repeater read

Source inspection only. No PHY, PMU, CMU, regulator or peripheral write was
issued. Sources are the pinned Android16 soc/gs tree, captured stock DT and
kernel9aa463bbd87b34d755e25368d54157859c8b244b and the Android16
soc/gs pin057ab18a9cc0e318538b419eafc565a7fbe1d320. Exact extracted
source hashes and the stock board-tree hash are in stage21/sources.json.

The current wrapper assigns `phy_eusb_version=0x700` to usbphy_info.version.
`phy-samsung-usb-cal.h:65` defines MINOR as `version & 0xf`, so the stock
selection is minor0. At 19.2 MHz, the eUSB core selects FSEL0/FBDIV0x170/REFDIV0
and retains default PLL bias for minor0. The minor1/2 bias changes should not
be copied into a Zuma variant. This identifies the downstream selection; it
does not measure silicon revision or qualify mainline initialization.

The stock `pmu_mask=0` is a bit index, not an empty mask. The current wrapper
converts it with BIT(pmu_mask) at2229. UTMI de-isolation writes bit0 at PMU
offset0x3eb0; PIPE3 uses0x3eb4 and remains outside the USB2-first slice. Any
additional optional TCXO/PLL isolation must be derived from the actual tree.

The stock PHY's two clock IDs resolve through downstream-clock-zuma-android16.h:
551/0x227 = MUX_HSI0_USB20_REF; 559/0x22f = GATE_USB32DRD_LINK. Current mainline
SNPS Exynos2200 data expects three named clocks, ref/bus/ctrl. Two downstream
entries do not establish three mainline owners; do not invent aliases. Ground
HSI0 CMU rates/gates and domain/isolation state before accessing the PHY/core.

The practical continuation remains a bounded USB2 peripheral path: observe
inherited CC/VBUS/data-switch state, establish repeater supply/reset ownership
and init/exit error handling, implement the Zuma PHY sequence through the
existing framework, then integrate DWC3/gadget/RNDIS. A diagnostic may preserve
explicitly verified bootloader state while full PM/charging/FRS/altmode parity
follows; it must not silently rely on missing optional repeater dependencies,
dummy supplies, fabricated clock aliases or ignored initialization errors.

The stage21 repeater revision read is now hardware-qualified; see
[repeater-revision.md](repeater-revision.md). It does not establish the supply
or reset lifecycle needed for a provider.

## Captured HSI0 handoff


Stage22 observes a usable inherited HSI0 handoff; it does not initialize the
PHY or prove a USB link. Both samples contain identical raw clock state and
PMU configuration/status/UTMI `1/1/3`. UTMI bit0 is set; downstream treats this
as de-isolated. The tuple does not hold the power domain against firmware.

The captured selectors, interpreted through the pinned Android16 CAL parents,
give these paths:

| Consumer | Selected path in this capture |
| --- | --- |
| Physical USBLINK/SUBCTL/eUSB control | HSI0_NOC select1 -> ALT_USER select1 -> CLK_HSI0_ALT |
| eUSB APB and reset synchronizer | HSI0_NOC above -> EUSB divider field1 |
| eUSB PHY reference and suspend | USB20_REF select0 -> DIV_HSI0_USB field31 -> PLL_USB |
| Vendor USB32DRD QCH parent | USB32DRD select0 -> DIV_HSI0_USB -> PLL_USB |

The physical link therefore uses the ALT branch, rather than the observed TOP
NOC PLL branch. Do not reuse the PERIC1 rate decoder for it. The source's fixed
ALT rate is a model, not a measured rate. PLL_USB is enabled/stable with
P4/M200/S1/F0; its reference input and actual delivered frequency still need
an explicit source/board contract before publishing a CCF rate. The reference
divider field31 is not itself a frequency measurement.

All captured physical USB2 gates have CG_VAL1. All five captured QCH words
are `2`: ENABLE0/CLOCK_REQ1/IGNORE_FORCE_PM_EN0. These fields describe handoff
configuration; they do not prove delivered clock edges or a working PHY.

Use this evidence to constrain a bounded first USB2 peripheral implementation:
preserve and validate the selected handoff before introducing clock changes;
keep the physical link/APB/reference paths distinct; ground the Zuma minor0
PHY sequence and real repeater supply/reset dependencies; then integrate DWC3
and the gadget/RNDIS path. A provider must report actual dependencies and unwind
failures, rather than borrowing Exynos2200 names or adding dummy regulators.
CC/VBUS and the MAX77759 data-switch state still need ownership. Full charging,
FRS and alternate-mode parity can follow the bounded USB2 recovery channel.

Evidence: `runtime-summary.json`, `clock-fields.json`, the independently pinned
`source-audit-registers.json`, and downstream CAL `node.c` parent arrays at
901-914 and 1125-1127. No new device operation is authorized by this note.
