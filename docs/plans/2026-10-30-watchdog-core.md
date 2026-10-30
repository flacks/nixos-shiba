# Shiba normal watchdog ownership

The bounded normal UFS/RNDIS/SSH milestone passed in stage77. The inherited
feeder still stops at600seconds; sustained debugging and encrypted NixOS need a
normal watchdog owner. Follow the existing watchdog architecture map and extend
the mainline S3C/core path for Zuma, retaining the qualified legacy mode.

This is source work in paired `shiba/watchdog-core` worktrees, based on kernel
b0238a783181 and nixos-shiba96038db. Canonical build/boot inputs stay unchanged
until reviewed integration. No further RAM boot or register/data write is
currently approved. Do not repeat the prefix transaction.

## Ordered implementation

1. `tests/watchdog-policy.py` evaluates the actual SoC Kconfig definitions.
   Normal S3C watchdog/core plus USB and either guarded UFS mode must coexist;
   legacy still works and missing owners/drivers fail closed. The first RED
   reproduces lost USB/UFS with WATCHDOG=y. Add an explicit normal-core selector;
   preserve the existing legacy feeder and its immutable deadline API.
2. Extend the existing clock-provider implementation and stock-tree adapter.
   Downstream OSCCLK id1 is fin_pll24576000; CL0 bus id1253 is WDT_CLUSTER0_QCH,
   parent DOUT_CLK_MISC_NOCP. CMU_MISC base10010000, CL0 gate2164/QCH3110.
   Keep one provider per node; preserve USI11 lookup/consumer rules. The current
   qualified profile has the partial PERIC1 provider disabled, so do not assume
   it is already bound or force its legacy USI consumer gate onto the new path.
   Clock-state eligibility/roles require actual-C tests. Avoid invented bus rates
   and unqualified PLL/parent changes. CL1 activation remains separate.
3. Add Zuma S3C watchdog data and secure-PMU lookup. Use the existing restricted
   PMU provider; CL0 counter1220/bit4 and reset1244/bit2, not GS101 masks. Validate
   inherited window/control state, clock readiness and error ordering. Prove a
   single MMIO/feed owner and keep the inherited timer protected through core
   registration. Never let the default probe stop it merely by binding.
4. Add a Shiba stock-DT adaptation before population: normal CL0 compatible,
   index, transposed watchdog(bus)/watchdog_src(rate) clocks and secure PMU.
   Refuse unsupported topology and keep CL1/multistage unchanged/unbound. Extend
   current actual-C OF/lifetime models; no blind compatible alias.
5. Preserve legacy boot diagnostics. APM boot-clock, mailbox and PMIC consume
   the bounded cutoff; the qualified77profile disables all three. They remain
   legacy-only unless a separate explicit contract is implemented. Do not return
   a manufactured distant deadline under the normal owner.
6. Verify changed ARM objects/linkage natively on Pyrocene with the exact
   persistent ccache gate, then review/integrate before building an image.
   Native normalized profiles must retain every required USB/UFS/core setting;
   host Kconfig and C models do not replace full normalization/linking.
7. Integrate the standard watchdog device with the test PID1's liveness path,
   then normal NixOS ownership. No independent forever-feeding shell daemon.
   A future reviewed candidate must stay up past600seconds with UART/counter
   and RNDIS/SSH evidence and demonstrate userspace ownership/recovery. Request
   its concrete hardware scope only after it is built, qualified and frozen.

## Known limits

The source implementation and focused host tests now cover steps1–5, with the
profile explicitly retaining USB's secure-PMU DT conversion. Independent review
caught and fixed the missing TOP0x18c4 bus divider and a dropped-reload acceptance
gap. The corrected divider, near-reload readback, shared IRQ-disabled reload
section and no-disarm start/timeout/restart paths have regression coverage.
The new DT binding passes meta-schema validation and valid/invalid node cases.

Step6 passed natively on Pyrocene: all105 requested settings retained,
eight exclusions checked separately, olddefconfig idempotent, full AArch64
compile/link and five-Werror objects. Source is integrated/private-pushed at
kernel0a9a4cc/standalonec7e812d. See native-{config,kernel}-1/qualification.json
and native-completion-1.json under the watchdog-core-source artifact directory.

PID1 liveness (step7), a standard read-only timer observation path (current S3C
ops lacks get_timeleft), real CCF/devres/firmware interactions, observed CMU_MISC
eligibility and silicon acceptance remain pending. Add compact allowlisted CMU
failure-state metadata for the first canary. The coexistence tests model external
prerequisites from the qualified native config. No new Android boot image is
built or approved. Power-loss durability, filesystems/encryption, suspend and
storage allocation remain separate milestones.
