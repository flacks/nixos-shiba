# Retained HSI0 USB2 clocks

Stage 28 adds default-off SHIBA_HSI0_USB2_CLOCKS for an initial Shiba USB2
handoff, in kernel 1f748edfb6879b6cdd56b25168de62a6ac8910fd. It owns CMU_HSI0 at 0x11000000/0x8000, separate from TOP, PHY and BLKCON.
This is a limited clock owner, not complete Zuma CMU, PMIC or suspend support.
Board clients and production kernel/configuration remain at stage 22.

The provider requires two real physical input clocks: OSCCLK_HSI0 into PLL_USB
and I_CLK_HSI0_ALT before the local ALT gate. It holds prepare/enable and
exclusive-rate references to both, plus a runtime-PM usage reference on an
attached real power domain. Missing providers defer or fail; no optional
input, dummy domain or fixed 19.2/213 MHz alias substitutes for them.
These requirements still need real Shiba board wiring.

Only the observed routes are accepted: ALT_USER to HSI0_NOC, and integer
PLL_USB/divider to USB20_REF. PLL reference/VCO limits, stable/enable/F0 state,
mux/divider busy bits and inherited QCH state are validated. Rates use actual
input rates and register fields. The USB divider is six bits; eUSB divider is
two bits. Names ending in 26/40 do not establish a frequency.

Four CCF outputs keep the paths distinct: USB2_REF derives from oscillator/
PLL_USB/divider; USB2_LINK and HSI0_BUS use the ALT/NOC path; EUSB_APB also
applies its divider. Each declares its actual CCF input parent. HSI0_BUS is
the management/control path, not ownership of all interconnect/NOC_LH branches.

The provider requires already-on gates in the supported handoff mode:
CG_VAL1 and either MANUAL1 or HWACG0. CAL's automatic request is inverted.
Eleven observed USB2 management/link/APB/reference/suspend gates receive
checked masked MANUAL/CG_VAL holds with HWACG cleared. Other fields remain
unchanged. PLL, mux, divider, QCH, PMU and TOP registers are never written.
REF_CLK_40 and other interconnect/SMMU/DRD dependencies remain separate.
Consumer disable/unprepare leaves the provider's lifetime holds intact.

PMU configuration/status are checked before CMU sampling and around sleeping
prepare checks; a real domain reference, not those observations, owns power.
The exact default-width/endian PMU syscon must not acquire clocks/resets/locks.
Enable/is_enabled/recalc callbacks use MMIO only, including under atomic CCF
locks. Two snapshots and the frozen state detect unsupported changes; errors
latch and later rate queries return zero. CLK_GET_RATE_NOCACHE forces those
queries through the callback. Input exclusive holds protect CCF rate changes,
not arbitrary firmware writes or an inaccurate parent provider.

CCF calls prepare/enable only when its count goes from zero to one. Nested
acquisitions can skip checks, even after a fault is latched. This is not
continuous monitoring, a per-acquisition interlock or a physical clock-stop
guarantee. Domain-off checks in prepare stop before MMIO; atomic callbacks
rely on the real retained domain.

Unknown input rates fail before the first CMU read. Frozen state exists before
CCF registration, which can invoke recalc. A final readiness check prevents
publishing a supplier after registration observed invalid state. These guards
were driven by failing tests, not inferred from a successful registration.

Devres removes the OF provider and unregisters its clocks before restoring
only potentially changed gate fields in reverse order, with inputs and domain
held. Normal consumer/supplier lifetime rules remain required. CCF serializes
prepare/enable/rate paths, but low-level is_enabled helpers can call without
those locks; forced destruction does not drain arbitrary concurrent queries.
Failed writes may have reached hardware and are journaled before submission. Cleanup preserves current unrelated bits and the primary
probe errno. PMU off/error skips unsafe CMU restoration and logs unresolved
state; forced destruction still releases dependencies. No retained recovery
ownership survives it. Cleanup balances runtime usage without requesting idle
or suspend. Manual bind attributes are suppressed; system sleep
and runtime suspend remain unsupported.

Actual-C UBSan tests pass 403 rate/route cases and 94 provider lifecycle cases.
They cover all divider values, gate modes, QCH states, real input variation,
dependency/publication failures, every owned write/readback loss, unstable
snapshots, callback-before-publication, invalid-state latching and modeled
LIFO devres. PM/CCF/MMIO boundaries are modeled; no clock-edge or wire proof.

    python3 tests/hsi0-usb2-clock-rates.py /path/to/linux
    python3 tests/hsi0-usb2-clocks.py /path/to/linux

Independent review adds 1,976 scalar-boundary and 41 failure cases; six
deliberate mutants are rejected. Schema/example and seven invalid DT
variants pass. Source review has no blockers. Commit checkpatch has no code
errors when scoped without signoff; private commits need truthful DCO signoff
and expanded descriptions before upstream submission.

Native pyrocene qualification passes with persistent /var/cache/ccache,
local jobs 0 and -Werror. All 96 requested settings survive Kconfig; the
snapshot diagnostic is disabled only in this qualification. The AArch64
ET_REL clock object is 15,768 bytes, SHA256
3b160816f5dbc9f1c83ead90e7b09d7a746f919e5e9636c95b0cf0c2af5b03da.
All 96,102 returned source entries match the pushed Git commit.

Derivation: /nix/store/f0jzzh86fvymskc107h6cwm5bz46biyg-shiba-hsi0-usb2-clocks-compile-review-7.3-rc7.drv.
Exact source NAR and object identity: native-result.json. One built-in object
only; no MODPOST/module link, Image, board binding or hardware qualification.

Stock HSI0 vdd33/vdd12/vdd075 resolve to S2MPG14 LDO19/LDO9/LDO8. Repeater
vdd33 shares LDO19. The checked mainline tree lacks that PMIC provider; labels
and allowed voltages do not prove voltage or mainline ownership. Repeater 1.8 V
and RESETB remain unidentified. The stock gpp21-3 input is not a reset output
contract. Do not alias any HSI0 rail to repeater 1.8 V.

Next: real oscillator/ALT upstream owners and genpd/PMIC integration; identify
repeater 1.8 V/RESETB, remove the temporary 3e diagnostic before binding, then
qualify the combined PHY/glue/core and DMA/IOMMU/security path in a fresh RAM
envelope. USB2 enumeration/RNDIS remain unqualified. No phone action occurred.

Vendor source: soc/gs 057ab18a9cc0e318538b419eafc565a7fbe1d320 and stage 22
clock/source audit. Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-hsi0-usb2-clocks-28/.
