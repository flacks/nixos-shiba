# Inactive mailbox polling policy

Follow-up: [stage36](acpm-mailbox-lifetime.md) resolves the source-level
retention/retry finding for the exclusive synchronous Exynos contract.
Real hardware ownership still blocks activation. The record below describes
stage35 before that fix.

Stage35 adds provider plumbing without selecting a new compatible. Existing
GS101/Exynos850 profiles retain their full TX range and legacy IRQ-mask write.
**Restricted-profile activation is blocked on mailbox-core message/error
lifetime, as well as real clock, power and IRQ ownership.**

The optional profile admits a nonempty TX-ID mask and can preserve the
resident INTMR value. Preservation mode reads INTMR after mandatory real
pclk enable and requires all admitted polling bits already masked. Before an
admitted doorbell it checks that condition again. It never writes/restores
INTMR, including probe errors and teardown. Invalid count/shift/mask geometry
rejects before allocation, mapping or clock acquisition. Virtual mailbox
slots remain distinct from the logical ID carried in each message.

This is a provider-local precondition, not end-to-end terminal rejection.
Actual mailbox-core replay found that msg_submit retains a message for every
nonzero send_data result. For this nonblocking ACPM client, mbox_send_message
still returns a nonnegative queue token. ACPM's immediate client ACK retries
the queued callback; after return its stack-local exynos_mbox_msg can remain
referenced. Restoring the mask can later permit that old queued doorbell.
The reproduction is retained in the stage35 review-harnesses directory.

Resolve the queue/error/lifetime contract with actual core integration tests
before enabling this mode. Merely checking the provider's errno, moving the
mask observation earlier, or retaining a message pointer without controlling
late retry is insufficient. The client publishes SRAM before calling mailbox
core, so even a later terminal transport error would not prove no request
effect. This slice changes neither that ordering nor ACPM sequence handling.

Mask snapshots do not serialize firmware updates or establish IRQ ownership.
Unselected asynchronous channels still need a defined owner and IRQ route.
The table-derived poll mask 0x4797 is not an INTMR hardware readback or an
authorized programming value. A read-modify-write/restoration scheme would
assert additional ownership; none is introduced here.

Pinned Google soc/gs 057ab18a9cc0e318538b419eafc565a7fbe1d320 identifies
the mailbox clock path in CMU_APM at 0x15400000:

| Element | Offset | Dependency |
| --- | --- | --- |
| APM_FUNC mux | 0x1000 | OSCCLK_APM, FUNCSRC, PAD_CLK_APM, OSCCLK_APM |
| APM_FUNCSRC mux | 0x1004 | PLL_ALV divided by 2/4/16/8 |
| APM_FUNC gate | 0x20d4 | APM_FUNC mux |
| APM_NOC divider | 0x1808 | APM_FUNC gate |
| MAILBOX_APM_AP PCLK gate | 0x211c | APM_NOC divider |
| MAILBOX_APM_AP QCH | 0x30c8 | handshake/force-PM policy still to establish |

These are source mappings, not live state or permission to access/retune the
registers. Real parent, gate/QCH and domain lifetime holds remain unqualified;
no fixed-rate substitute or domain owner is added. devm_clk_get_enabled(pclk)
remains mandatory. The provider's controller unregister is registered after
the clock hold, so modeled teardown unregisters before releasing the clock.

132,245 actual-C UBSan cases cover probe/send/xlate, every 16-bit resident
mask and admission mask, abstract 1..32-bit shift bounds, legacy profiles,
resource failures, live-mask loss, untouched INTMR and cleanup order. They
model kernel/MMIO boundaries; 32-bit arithmetic controls do not assert a
32-channel Zuma controller. The runner suppresses the kernel's inherited
signed-comparison warning without changing actual header field types.
Retained ACPM suites pass; independent review rejects four policy mutants.
The core replay demonstrates the activation blocker, not its resolution.

    python3 tests/exynos-mailbox-policy.py /path/to/linux

Native pyrocene -Werror qualification passed with EXYNOS_MBOX=y and all99
requested settings retained. The verbose compile command uses the ccache
wrapper whose inner script selects /var/cache/ccache; local jobs0 and no
local ARM emulation. Cache-hit counts were not measured. Returned source
matches kernel520bdf295b46c3ca740cbc12a4e710ac6cf1b7d6. exynos-mailbox.o
is AArch64 ET_REL, 7432 bytes, SHA256
60cb059663824967d1e3d37ecb930908986e5fca91229b930ab37f660da655f3. One built-in object only: no
MODPOST/module link, Image, binding, hardware or core-lifetime qualification.

The production pin/config/lock/recipes are unchanged. No Image, DT binding,
phone/slot/partition/firmware/modem/eUICC action occurs here. Stage33 remains
the latest hardware capture; the later 2–3 recovery reboots and panic report
are off-UART and unattributed. After the core lifetime contract and real
mailbox ownership: PMIC rails, HSI0 clocks/domain and repeater supply/reset,
then PHY/glue/DWC3 plus DMA/IOMMU/security still precede USB2/RNDIS.

Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-mailbox-polling-policy-35/.
