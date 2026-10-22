# Zuma pinctrl next slice

Source audit only; no pinctrl candidate has been built or booted.

Probe04/05: all 13 pinctrl devices unbound; eight HSI2C controllers and a fixed
regulator defer on their pin groups. The USB-C controller is downstream of
HSI2C11 (`10cb0000`), waiting for PERIC1 `hsi2c11-bus`.

Pinned Google soc/gs `057ab18a9cc0e318538b419eafc565a7fbe1d320`,
`drivers/pinctrl/gs/pinctrl-gs.c`, supplies 13 controllers / 56 banks. Byte-exact
copy is `~/Sources/linux/pixel8-shiba/references/downstream-pinctrl-gs-android16.c`; SHA256
`d018cfcf4998e426d0b7d53ec04d7e4101c0fff7c719aa40a15b2bcf3c090666`.
`~/Sources/linux/pixel8-shiba/artifacts/pinctrl-provider-audit/zuma-banks.json`
records the bank map. This source is a reference, not proof that
all current firmware pinctrl behavior is represented.

| Dependency | Stock node / alias | Required pins |
| --- | --- | --- |
| PERIC0 consumers, UART mux | `10840000`, pinctrl11 | Zuma PERIC0 table |
| HSI2C11 / USB-C control | `10c40000`, pinctrl12 | `gpp21-0`, `gpp21-1`, function 2 |
| USB-C interrupt / control | `154d0000`, pinctrl0 | `gpa8-3` EINT, `gpa7-5` output |

Do not alias GS101 tables. Concrete differences: Zuma PERIC0 `gpp17` is two pins
at 0x200, `gpp16` four at 0x220; GS101 places `gpp16` at 0x200 and `gpp17` at
0x220. Zuma PERIC1 `gpp21` is eight pins at 0x40; GS101's `gpp21` is four at
0x20. Existing upstream GS101 macros share the 4/1/4/4-bit configuration layout
and expose filter offsets, but IRQ/wakeup and suspend behavior need separate
comparison before reuse.

Next patch boundary: exact `google,zuma-pinctrl` match, Zuma bank/controller
order, binding/schema entry, and any proven EINT delta. Compare controller aliases
and child bank names against the selected stock DT. Audit probe-time register
writes and downstream-vs-upstream wake IRQ mapping before enabling it; binding
can unblock consumers immediately. Acceptance: expected banks/groups register,
HSI2C deferrals move to the next concrete provider, and earlycon/runtime survive.
No claim that pinctrl alone provides I2C, Type-C, the USB PHY, or RNDIS.

The selected stock DT does carry per-bank ALIVE IRQ lists (for example gpa8),
so upstream's per-bank IRQ lookup is not itself missing its input. Wake policy
still differs: downstream carries explicit sparse `eint_num` values (CUSTOM
starts at 0xc0, GSACTRL at 0xff), while upstream assigns a cumulative global
number. Stock selects `samsung,exynos7-wakeup-eint`, whose upstream wake handler
uses the old single-mask layout. Do not claim suspend/wakeup parity from working
GPIO IRQs, or enable suspend before resolving this mapping. Downstream also
programs digital filtering at wake-controller init; upstream init differs.

HSI2C11 also hosts the external eUSB repeater at 0x3e, with `gpp21-3` init state
and `m_ldo19_reg` 3.3 V supply in android16-zuma-shusky-usb.dtsi. Thus PERIC1
feeds both the Type-C controller (0x25) and the USB2 repeater path. Mainline's
Maxim TCPci driver matches max33359, not the downstream max77759tcpc binding;
the stock binding and hardware-specific behavior need deliberate adaptation.
