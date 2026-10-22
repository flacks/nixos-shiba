# PERIC1 clocks

Probe09 `44a6d8320bb2` booted and qualifies a read-only CCF provider for stock IDs
`0x585/0x57c`. It checks two identical register snapshots, validates inherited
gate/QCH state and FRD_4312_RPLL reference/VCO bounds, and calculates rates
from M/P/S plus divisors. No set-rate/parent/gate or suspend support. Stock
clock-name mismatch is deliberately retained; see `hsi2c11.md` before adapting
the consumer. Native AArch64 compilation with warnings as errors passed; all
79 configuration requests survived. Host checks cover 54 decoder and 105
callback cases, with four rejected mutations. Full native build took 7m54s.
Hardware passed stock phandle/name lookup, balanced prepare/enable checks and
CCF debugfs rate reads: 399360000Hz IP and 66624000Hz PCLK. Provider bound;
all eight I²C consumers remain blocked, with no adapters or USB classes.
All 13 pinctrl providers / 56 banks / ranges still pass. No captured panic.

The live observer incorrectly expected waiting_for_supplier=0 on a bound
provider. Driver core removes that attribute after binding; the captured
unavailable value is correct. Original result is retained; a source-grounded
offline correction plus 26 rejection cases passes the same frozen capture.
See probe09/runtime-validation.json. GrapheneOS2026101601/A returned, unlocked/boot-complete at22:10:30UTC,
unchanged firmware and latest watchdog reset. Recovery was off-UART; no
exact reset-count claim.

Probe08 (`50bea4828f79`, `-shiba-cmu-diag1`) booted and captured two identical
23-register CMU_TOP/PERIC1 snapshots at 453 and 716 ms. Source review, 13
mocked-C cases, three rejected mutations and native AArch64 compilation passed.
Full build took 7m55s; all 78 configuration requests survived. It registers no
clocks and leaves USI/I2C blocked as before.
The exact register fixture is `tests/fixtures/peric1-clock-registers.json`.
The corrected inventory captured all 56 GPIO bank ranges; full observer
acceptance passed. Runtime GPIO IRQ delivery remains unproven.

Observed inherited state:

| Path | Selection / state |
| --- | --- |
| TOP PERIC1 IP | SHARED2/2, divider 1 |
| TOP PERIC1 NOC | SHARED0/4, divider 8 |
| PERIC1 IP/NOC user muxes | Both TOP; busy bits clear |
| USI11 divider | 1; busy clear |
| TOP/IPCLK/PCLK/reset-clock gates | `0x00200000`: CG bit set; manual/autogate clear |
| USI11 QCH | `0x00000002`: enable 0, request 1 |
| SHARED0 PLL | CON3 `0xa15b0400`: M347/P4/S0, enabled/stable |
| SHARED2 PLL | CON3 `0xa0820400`: M130/P4/S0, enabled/stable |

These are sampled register fields, not measured delivered frequencies. Both
PLL CON8 values are zero. Zuma CAL describes FRD_4312_RPLL integer M/P/S (no fractional range or
fractional lock time). Unlike GS201, its PLL nodes do not model the older
CON0 bypass mux. Stock ext_24_5m and Zuma cal_data agree on 24.576MHz.
The provider calculates 399.36MHz IP / 66.624MHz NOC from this source model
and the captured fields; these remain calculated, not measured frequencies.
Do not substitute stock requested 200MHz. The provider preserves inherited parent selections. Qualify USI-v2 ownership
before enabling HSI2C11.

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
not a hardware programming sequence. Probe08 qualified only the allowlisted
reads; no clock MMIO writes have been performed.

The read-only provider maps only these two stock `samsung,zuma-clock` IDs.
Full CMU ownership, parent/rate changes and gate acknowledgement semantics
remain future work. Mainline HSI2C clock names differ (`hsi2c`, `hsi2c_pclk`);
keep that boundary until the Zuma controller and USI-v2 changes are ready.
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
`~/Sources/linux/pixel8-shiba/artifacts/mainline-peric1-clock-08/source-references.json`.
Captured fields: `clock-decoded.json`; raw UART stays private.
