# Retained APM mailbox PCLK

Stage 38 captured the selected Zuma route twice at 705/808 ms: FUNC selects
FUNCSRC, FUNCSRC selects PLL_ALV_DIV2_APM, NOC divides by one, and mailbox QCH
has enable 0/request 1. Controller power-management and automatic-gating bits
are set. The vendor input table assigns nominal 400 MHz; this is not a live
frequency measurement. Its two gate words are 00200000.

Stage 39 adds default-off SHIBA_APM_MAILBOX_CLOCK as a narrow CCF provider for
that route. It requires one real PLL_ALV_DIV2_APM physical input and one attached
real power-domain owner. Both must work independently of this mailbox, avoiding
a circular resume path. Missing providers defer/fail. A fixed nominal alias or
dummy domain is not a valid board implementation. There is no stock DT wiring
or production pin/configuration change in this source stage.

The provider holds runtime-PM usage, input prepare/enable and an exclusive-rate
reference for its bound lifetime. Unknown/zero rate fails before any CMU read.
It publishes one mailbox PCLK with the actual input as its CCF parent, reporting
that parent's rate through the supported /1 route. No 400 MHz constant appears
in the driver. The input owner and genpd must supply physical guarantees;
successful kernel calls alone cannot establish those guarantees.

CMU_APM is 0x15400000/0x8000, separate from the stock TOP node. Two sequential
samples must match and satisfy the restricted handoff. The driver masks only
MANUAL bit20/CG_VAL bit21/HWACG bit28 in the FUNC gate 0x20d4 and mailbox gate 0x211c, asserting
manual/CG_VAL and clearing HWACG. Other bits survive. It does not write the
controller option, PLL, muxes, divider, QCH, PMU, mailbox/SRAM or interrupt
registers. The QCH software request and all inherited route words stay frozen.
Firmware authority to maintain this route remains a prerequisite before binding.

Readiness is established before CCF registration, which can invoke recalc.
A final check prevents publishing after registration observes a changed route.
Sleeping prepare checks the actual parent rate. Enable/is_enabled/recalc use
only CMU reads under retained dependencies; no sleeping API runs in atomic
callbacks. CLK_GET_RATE_NOCACHE checks the frozen state on rate queries.
Errors latch; restoring a register does not revive a failed instance.

These checks are observations, not continuous fencing. Firmware can change
state between reads, two equal passes do not establish coherence, and nested
CCF acquisitions can skip callbacks. Exclusive-rate references constrain CCF
writers, not firmware. The retained real domain, not a sampled bit or dummy
always-on node, must keep accesses legal. This APM profile has no independently
qualified PMU status reader. No new firmware power contract is inferred.

Teardown removes the OF provider and unregisters its clock before restoring
the two potentially changed gate fields, while the real input/domain are still
held. Each possible write is journaled before submission because a failed
readback can follow a completed hardware write. Restoration preserves current
unrelated bits and the primary probe errno. Restoration failures are reported;
forced destruction does not retain recovery ownership. Runtime usage is
balanced without requesting idle/suspend; runtime suspend returns EBUSY and
system sleep is excluded. Manual bind attributes are suppressed. Ordinary
consumer/supplier quiescence remains required; forced destruction does not
drain arbitrary low-level callback callers.

The actual-C lifecycle replay passes 55 UBSan cases against modeled CCF,
genpd, MMIO and devres. A feature stub compiles then fails the required PCLK
publication. Tests cover rate variation, unavailable dependencies, malformed
resources, publication failures, every initial write/readback loss, unrelated
bit preservation, route changes, error latching and atomic callbacks. Schema/
example validation and seven invalid DT variants pass. These are source
boundaries; they do not prove clock edges, real providers or firmware ownership.

    python3 tests/apm-mailbox-clock.py /path/to/linux

Independent source review passes with 30 additional gate-mode/write/readback/
restore/race/max-rate controls and four rejected compiled mutants.

Native pyrocene qualification passes with persistent /var/cache/ccache, local
jobs 0, actual ccache compiler command and -Werror. All 99 explicitly requested
settings survive Kconfig; the observer, mailbox and ACPM protocol remain
disabled. Returned C/Kconfig/Makefile match the reviewed source. The AArch64
ET_REL object is 11608 bytes, SHA256
28340901eff6dfa8141d69346b3746da1cf715d488ec8b806edde7c9423e0d2b.
Cache hits were not measured. This is one built-in object, not module link/
MODPOST, Image or live provider qualification.

Kernel commit: 51f42456656b3616f17f32caf44bdb8f8663c333.
Derivation: /nix/store/9n17wbr1f25mcf2pjgxv2fl5zxfbnjn6-shiba-apm-mailbox-clock-compile-review-7.3-rc7.drv.
Production pin/config/lock/recipes and the kernel derivation remain unchanged.
Checkpatch reports no code errors/checks with two private-series organization
reminders; binding separation/MAINTAINERS and truthful DCO preparation remain
before any upstream submission.

The GS101 framework supplies useful structure but not Zuma register data:
its APM base 0x17400000, FUNC/mailbox gates 0x2010/0x2070, mux fields and fixed parent
rates differ. Its generic registration helper can initialize broad gate policy
and continue after a failed parent enable. This provider has a restricted
allowlist and fails before CMU access if its input/domain prerequisites fail.

Before hardware activation: real independent PLL_ALV_DIV2_APM and APM domain
owners, firmware arbitration/lifetime contract, then asynchronous mailbox IRQ/
mask ownership. Polling PMIC channel 2 does not eliminate the vendor nonpolling
receiver responsibilities. LDO19/9/8, HSI0/repeater supplies/reset and the USB2
PHY/glue/DWC3 plus DMA/IOMMU/security path remain necessary before RNDIS.

Stage 38's boot/init/clock capture and GrapheneOS 2026102101/B return are verified.
Final ADB 2026-10-26T20:49:49Z reports watchdog,apc,early / watchdog, with unchanged
BL/radio. Physical return method and reset count were not captured; no crash-free
automatic recovery or sustained NixOS stage1/RNDIS claim.

Source layout: Google soc/gs 057ab18a9cc0e318538b419eafc565a7fbe1d320.
Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-apm-mailbox-clock-39/.
