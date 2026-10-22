# PERIC1 clocks: next driver slice

Probe07 moved all eight HSI2C controllers from pinctrl deferral to missing
clocks. Start with HSI2C11 at `0x10cb0000`: it serves the Type-C controller
at `0x25` and external USB2 repeater at `0x3e`.

Source map from Google soc/gs `057ab18a9cc0e318538b419eafc565a7fbe1d320`,
`clk-zuma.c`, `dt-bindings/clock/zuma.h` and Zuma CAL tables:

| Stock clock | ID | Hardware path |
| --- | --- | --- |
| `ipclk_hsi2c` | `0x585` / 1413 | `VDOUT_CLK_PERIC1_USI11_USI` → `VCLK_DIV_CLK_PERIC1_USI11_USI` → `DIV_CLK_PERIC1_USI11_USI` → `MUX_CLKCMU_PERIC1_USI11_USI_USER` |
| `gate_hsi2c_clk` | `0x57c` / 1404 | `GATE_PERIC1_TOP0_USI11_USI` → `USI11_USI_QCH`, parent `UMUX_CLKCMU_PERIC1_NOC` |

CMU_PERIC1 base is `0x10c00000`. Source offsets: mux CON0 `0x640`
(select bit 4, busy bit 16), CON1 `0x644` (autogate bit 28), divider `0x1810`
(ratio bits 3:0, busy bit 16, autogate bit 28), QCH `0x3040`
(enable bit 0, request bit 1, ignore-force-PM bit 2). These are source mappings,
not a hardware programming sequence. No clock MMIO has been performed.

Resolve parent sources/rates, access ownership and gate acknowledgement
semantics before implementing the narrow provider. The stock monolithic
`samsung,zuma-clock` IDs need an explicit mapping to the chosen mainline clock
binding. Mainline HSI2C clock names also differ (`hsi2c`, `hsi2c_pclk`).
Do not infer rates from the requested 400 kHz I2C bus frequency.

Then qualify clock lookup, pin selection and adapter registration before any
addressed I2C transaction. Audit Zuma timing/reset differences against
`i2c-exynos5.c`; avoid broad I2C scans. IRQ delivery, max77759tcpc behavior,
repeater identity/power, USB PHY and DWC3 remain subsequent dependencies.

Byte-exact reference files and hashes are recorded in
`~/Sources/linux/pixel8-shiba/artifacts/mainline-pinctrl-07/clock-references.json`.
