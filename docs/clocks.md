# PERIC1 clocks: next driver slice

Probe08 candidate (`50bea4828f79`, `-shiba-cmu-diag1`) adds two read-only
snapshots of 23 CMU_TOP/PERIC1 registers. Source review, 13 mocked-C cases,
three rejected mutations and native AArch64 compilation passed. Hardware
access is pending. It registers no clocks and leaves USI/I2C blocked as before.
The exact register fixture is `tests/fixtures/peric1-clock-registers.json`.
Capture also uses the corrected probe07 GPIO-range glob.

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

The two TOP muxes select SHARED0 / 4, SHARED2 / 2, SHARED3 / 2 or SPARE.
TOP mux offsets are `0x10f4/0x10f8`, dividers `0x18ec/0x18f0`, gates
`0x2118/0x211c` (IP/NOC respectively). PLL CON3/CON8 pairs are
`0x14c/0x160`, `0x1cc/0x1e0`, `0x20c/0x220`, `0x24c/0x260`.
The snapshot also reads PERIC1 NOC mux `0x610/0x614`, USI11 IPCLK/PCLK gates
`0x2048/0x204c` and reset-synchronizer gate `0x2094`. These are sequential
samples, not an atomic clock-tree snapshot.

Zuma `cal_data.c:77` sets the oscillator reference to 24.576 MHz, overriding
the generic CAL default of 26 MHz. Several downstream derived-PLL entries are
rounded fixed-rate constants. Decode captured PLL/divider state before choosing
the mainline rate implementation; do not copy those constants as measurements.
QCH enable controls hardware gating; CAL requests the software clock only when
that bit is clear. A generic gate-bit toggle does not model this handshake.

Stock HSI2C11 also requires USI mode selection through its syscon phandle and
deassertion of active-high USI reset at offset `0xc4`. Mainline I2C probe resets
and programs the controller immediately after obtaining its clocks. Qualify
the clock path and USI-v2 integration together before adapting clock names.

Then qualify clock lookup, pin selection and adapter registration before any
addressed I2C transaction. Audit Zuma timing/reset differences against
`i2c-exynos5.c`; avoid broad I2C scans. IRQ delivery, max77759tcpc behavior,
repeater identity/power, USB PHY and DWC3 remain subsequent dependencies.

Byte-exact reference files and hashes are recorded in
`~/Sources/linux/pixel8-shiba/artifacts/mainline-pinctrl-07/clock-references.json`.
