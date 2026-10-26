# Shiba read-only APM boot clock

Stage40 is an inactive boot-debug CCF model. It avoids inventing a physical
root or power domain merely to activate the stage39 retained-owner profile.
That profile stays separate; it is still the path toward sustained ownership.

Pinned Google soc/gs `057ab18a9cc0e318538b419eafc565a7fbe1d320` defines
`PLL_ALV_DIV2_APM` as FIXEDRATE400000000 with EMPTY_CAL_ID. Its CMU/domain map
and local-power sequences do not establish an APM power owner. Upstream GS101
uses fixed APM roots with no genpd attachment, but has different rates/layout.
This supports a nominal CCF model, not a Zuma always-on assertion or measurement.

`CONFIG_SHIBA_APM_BOOT_CLOCK` defaults off. It requires DEBUG_KERNEL, the Shiba
watchdog diagnostic option, no CPU idle/system sleep, and excludes the observer
and retained-owner profiles. `google,shiba-apm-boot-clock` accepts only stock
`google,ZUMA SHIBA`, CMU_APM15400000/8000 and zero clock cells. It rejects
external clocks, domains, resets and assigned-clock changes. The private nominal
400MHz root is not exported; the checked mailbox PCLK is /1 and has no hardware
rate/parent/enable operations. Only seven captured CMU words are read. No MMIO
writes occur, including on failure or removal.

Two equal samples must match the stage38 route: controller PM/auto bits29/28,
FUNC1/FUNCSRC0/NOC0, automatic gates00200000 and QCH2. Full words are frozen,
including unrelated bits. Every CCF callback checks the full frozen state;
mutation or inconsistent sampling permanently rejects later callbacks. CCF
registration sees ready state and is checked again before OF publication.
Devres removes provider/leaf/private root before unmapping and freeing state.

A software deadline checks expiry 30 seconds after probe, including during
sampling and registration. Each final time check and single read excludes local
IRQs, preserving the incoming IRQ state on all exits. NMI and instruction/bus
latency mean this is not a hard real-time boundary. It cannot abort an already
hung bus read or ensure
that firmware leaves the domain accessible. Watchdog Kconfig does not prove
arming: the watchdog device_initcall can fail and clock probes have no ordering
dependency on it. A future image must independently establish recovery arming,
first feed, register-access assumptions and a short owner-coordinated capture.
This profile is unsuitable for sustained runtime, suspend or daily use. The
deadline bounds this provider's checks, not consumer MMIO or already-counted CCF
enables. Normal consumer quiescence is required; unregistering does not promise
to drain arbitrary low-level clk_hw queries.

Validation: `python3 tests/apm-boot-clock.py /path/to/linux` compiles the actual
provider with modeled CCF/OF/MMIO/devres and UBSan. The 74 cases cover registration,
error unwind, identity/resources/properties, all captured controls, full-state
fault latching, nominal-rate rejection and deadline behavior. The binding's
example and invalid variants are validated separately in private stage40 receipts.
Independent review adds 241 controls, including all full-word bit changes and
interrupt positions. Five compiled mutants are behaviorally rejected.

Native pyrocene qualification uses persistent `/var/cache/ccache`, explicit
builder selection and zero local jobs. All 101 requested settings survive
Kconfig. `-Werror` produces one 8616-byte little-endian AArch64 ET_REL object,
SHA256 `3c65a86a91db775bed685aface2888bf93115ff352a9eb07d77574133f323576`.
Returned C/Kconfig/Makefile match; the full 96,108-entry fetched source inventory
matches the reviewed Git tree. Compiler-cache hit counts are unmeasured. This
is object qualification, not module linking/MODPOST, Image or hardware proof.
Source and native receipts live in `artifacts/mainline-apm-boot-clock-40/`
under `~/Sources/linux/pixel8-shiba`.

Kernel commit: `17e04fb635670a5a1af451542f106a4ee7c45d6c`.
Production kernel derivation remains
`/nix/store/xnhzp9gp4jdmwrj6p6ll2pdl8ra76jmq-pixel8-kernel-bootstrap-7.3-rc7.drv`.

No board node, image, protocol/IRQ activation, production pin or config change.
Next: qualify this limited route in an explicitly bounded image before using it
for ACPM/PMIC rail work, then USB PHY/glue/DWC3 and RNDIS. Runtime physical root,
domain and firmware arbitration remain work for the retained-owner profile.

Follow-up: [bounded runtime-feed-gated capture](apm-boot-clock-capture.md) adds the
confirmed-feed snapshot, configurable window and cached expiry/fault evidence.
