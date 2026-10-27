# Exynos receive callback confirmation and failure handling

Stage45 adds client_result to the opt-in aggregate RX notification. PENDING and
RESCAN each start with client_result=-EINPROGRESS. The client must set it to zero
only after synchronous capture/drain succeeds. Every nonzero value, including
an unchanged sentinel or an invalid positive value, retires RX and blocks TX.
The common FAULT result is EIO; it does not propagate arbitrary client values.

PENDING failure leaves the hardware status uncleared, sends no RESCAN and
preserves the unrelated pending bits. RESCAN failure occurs after the immutable
owned W1C and posted-write flush, so that clear cannot be undone; it retires
before subsequent traffic. Notification pending/phase/result remain provider
inputs; client edits cannot change the acknowledged bitmap or later events.
Each normal phase receives a fresh sentinel, and FAULT ignores client_result.
The callback remains void in the generic mailbox API.

The provider observes callback results under rx_lock. Requests submitted before
retirement are not rolled back. The dedicated IRQ is disabled, later TX returns
ESHUTDOWN, and changing the client reply or mask cannot reopen the instance.
At most one FAULT is delivered while the client remains bound. A clear already
performed still receives its RESCAN before the provider reports a latched fault.
Normal RX free/controller cleanup synchronize the complete IRQ thread, including
its last callback and failure checks, before releasing the client and MMIO/PCLK.
Synthetic callback stalls test this lifetime; real callbacks must not sleep,
retain the event pointer or free their own RX endpoint.

The actual-C UBSan suite passes131213 cases with modeled IRQ/MMIO/devres and
pthread synchronization. It includes all low16 masks/status values, successful
and failing replies for both phases across five RX bitmaps, invalid/missing
results, input mutation, TX-fault interleavings and teardown during FAULT.
Two sequential compiled RED/GREEN regressions prove missing-PENDING rejection
and post-ACK RESCAN retirement. This is source/model evidence, not live IRQ,
firmware, ARM memory-ordering or hardware qualification.

    python3 tests/exynos-mailbox-rx.py /path/to/linux

No existing compatible selects RX and no ACPM aggregate consumer is bound.
ACPM's stage44 capture still requires its mutex. Next: bound atomic work and
serialization for all owned asynchronous queues/buffers, define the consumer's
failure/retirement and sequence-quiescence policy, then bind these explicit
phase results. SRAM index publication/readback relative to W1C, full firmware
coherence/on-wire ABA, firmware/IRQ-mask authority and sustained independent
physical APM clock/domain holds remain prerequisites. The five-second nominal
boot clock remains insufficient for a running IRQ owner.

No phone action or production kernel pin/config/lock/recipe change occurs here.
PMIC rails and HSI0/repeater/PHY/glue/DWC3 plus DMA/IOMMU/security precede RNDIS.
Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-mailbox-rx-ack-45/.

Native qualification passes on pyrocene with persistent /var/cache/ccache,
explicit aarch64 builder and zero local jobs. All99 requested settings survive
Kconfig; returned C/header files match the reviewed source and both actual
compiler commands use the ccache wrapper with -Werror. Both objects are
little-endian AArch64 ET_REL. Cache hits were not measured.

exynos-mailbox.o: 12120 bytes, SHA256 5d7a299f633c06f4111ee6e6fed678fe3c52ae147b26132fe694e6788cec4188.
exynos-acpm.o: 21768 bytes, SHA256 9cd980d9cbe58942a9edd6448663addb919e529e7d3367cc39b4203361cf46c0.

Kernel: d1ee95eefee2aa8a2f53418748d5fc8e92597c54.
Derivation: /nix/store/m2p37rva2ciw4ggh733qavm8kdir5xz1-shiba-mailbox-rx-ack-compile-review-7.3-rc7.drv.
Two built-in objects only; no Image, module link/MODPOST or hardware activation.

Follow-up: [bounded receive profile and atomic slot locking](acpm-bounded-rx.md).

Follow-up: [controller retirement and publication ordering](acpm-retirement.md).
