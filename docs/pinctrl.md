# Zuma pinctrl and HSI2C boundary

Kernel `9b20f182879f` booted in probe07: all 13 controllers bound and all 56
GPIO OF bank identities match. All eight HSI2C controllers progress to missing
clocks (`-ENOENT`, `waiting_for_supplier=0`). Native build and source review
passed, with 77 Kconfig requests retained.

Probe07 GPIO range geometry was not captured: the init glob omitted the directory's
`-samsung-pinctrl` suffix. Its full observer acceptance remains false. `init-next.sh`
fixes the glob for the next driver probe; the exact booted init stays unchanged.
Probe08 (`50bea4828f79`) used the corrected glob and captured all 56 ranges,
including controller ownership and pin positions; full observer acceptance
passed. Runtime GPIO IRQ delivery remains unqualified.

The first implementation has all 13 controllers / 56 banks, standard GPIO IRQs
on HSI/PERIC and per-pin runtime IRQs on ALIVE/CUSTOM/FAR. GSA has no parent IRQ
routing in the stock DT and exposes GPIO/pinmux only. `CONFIG_PINCTRL_ZUMA`
defaults off. Runtime users still require `!PM_SLEEP`. The isolated
[RAM timer test](ram-sleep.md#pin-controllers) registers providers with
GPIO requests and interrupt setup disabled. Sparse wake masks and PMU
retention remain unimplemented. The dedicated Zuma IRQ chip has no wake
callback. Other Exynos chips retain their existing selection. The driver
preserves inherited filter settings. Registration alone does not prove GPIO interrupt delivery.

The bootstrap disables `REGULATOR_FIXED_VOLTAGE`: stock `ufs-vcc` lacks boot-on
and always-on flags, so its probe could drive `gpp0-1` low once GPIO binds.
Keep that power transition out of the RAM-only pinctrl test; storage power policy
belongs with the future UFS driver slice. The missing fixed-regulator deferral
must not be counted as provider progress. The bounded watchdog is unchanged.

`tests/pinctrl-zuma.py` compares the source bank/alias table with pinned Google
source and 176 stock pin groups. Two pre-existing DT defects are recorded:
PERIC1 `cs35l41-cs2` names CUSTOM `gpn1-0`; ALIVE `uart19-bus` names `gpa4-2/3`
although gpa4 has two pins. Neither consumer is enabled in this bootstrap.
The test rejects wrong GS101 layouts, alias order and wake-handler reuse.

Probe07 recorded 13 pinctrl providers, 56 GPIO banks, eight HSI2C controllers
no longer blocked by pinctrl, earlycon and RAM-init heartbeats through 131.94s.
No I2C adapter or USB class appeared. Check banks through sysfs
metadata and pinctrl GPIO-range metadata only. Avoid broad debugfs pin
configuration reads across inaccessible domains. No GPIO output tests
or I2C scans.

Even counting lines in the debugfs `pins` file can trigger register
access. On December 29 a count on the installed 7.3.11 kernel stopped at
`16140000.pinctrl` (GSACTRL). USB stopped responding and the next boot
reported a cluster 0 watchdog reset. This happened before the late PM test.
The last controller printed identifies where the count stopped. It does
not identify a specific register or the reason it was inaccessible.

The [late PM image](phosh.md#late-suspend-and-early-resume) skips the
Samsung debugfs register dump for Zuma. The core can still list pin names
and numbers. The installed image predates this guard. Use the following
metadata checks on either kernel. The driver directory shows bound
controllers, and the aliases give the device tree order.

```bash
ls -d /sys/bus/platform/drivers/samsung-pinctrl/*.pinctrl
for i in {0..12}; do
  tr '\0' '\n' <"/proc/device-tree/aliases/pinctrl$i"
done
```

Use `python3 -IB tests/phosh-pinctrl.py "$linux"` on the workstation
to exercise the register guard with simulated hardware. Leave the other
debugfs interfaces alone.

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

Next patch boundary: the PERIC1 clock path needed by HSI2C11. Stock DT names
`ipclk_hsi2c` / `gate_hsi2c_clk`; mainline requests `hsi2c` / `hsi2c_pclk`.
IDs `0x585` / `0x57c` are `VDOUT_CLK_PERIC1_USI11_USI` /
`GATE_PERIC1_TOP0_USI11_USI` on the unsupported `samsung,zuma-clock` provider.
Port and verify the mux/divider/QCH path and source rate before enabling I2C
transfers. A clock-name alias alone does not supply the provider. No fixed-rate
substitute has been qualified. See `docs/clocks.md` for the source map.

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
