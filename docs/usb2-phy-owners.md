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
