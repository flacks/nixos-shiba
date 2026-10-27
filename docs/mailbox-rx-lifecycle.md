# Aggregate Exynos mailbox receive lifecycle

Stage43 adds opt-in RX transport plumbing. No existing compatible selects it;
there is no Zuma board binding or firmware request. Legacy TX-only profiles
retain their zero-cell virtual-channel ABI. RX profiles require the 16-ID
INTGR1/INTMR0 register map, aligned and sufficiently large MMIO, a dedicated IRQ,
and preservation of the resident mask. Every low16 non-RX bit must already be
masked and every RX bit unmasked. Upper mask bits remain untouched. This is an
observation, not a fence against firmware mask changes. The driver never
programs or restores INTMR in this mode.

An opt-in controller exposes 16 TX virtual slots and one aggregate RX endpoint
at index16, using a one-cell specifier. RX notifications carry logical-ID
bitmaps; they are never routed by the arbitrary virtual TX slot. RX cannot send
doorbells. Its client must be fully initialized before binding because initial
pending interrupts can be delivered before binding returns. IRQF_NO_AUTOEN keeps
the line disabled until that client binds with an RX callback. Opt-in TX rejects
requests until RX is live; retirement and doorbell submission share a lock.

The hard handler captures owned masked status without clearing it. The thread
calls the client with PENDING, then checks the mask again, clears only its
immutable captured bitmap and flushes the posted write by reading raw status.
RESCAN asks the client to inspect/drain queue SRAM after that clear. This covers
an arrival between the first queue inspection and W1C. A reasserted status bit
is not treated as a failed clear. Callback edits cannot alter the clear bitmap
or the next event. The callback follows the mailbox API's atomic-context
contract: copy buffer data before W1C and finish the SRAM rescan synchronously;
process copied RAM later. It must not retain the event pointer or free its own
RX endpoint. There is no ACPM RX consumer implementing this contract yet.

Unexpected unmasked status or loss of the checked mask retires the controller
RX path, disables its dedicated IRQ, blocks subsequent TX and reports one FAULT
notification. No unrelated pending bit is acknowledged. Returning mask bits to
their old values does not reopen the instance. Normal RX shutdown also retires,
disables and synchronizes the IRQ before mailbox core clears its client pointer.
Controller cleanup stops RX before unregistering channels, freeing IRQ, dropping
the mandatory PCLK hold or unmapping registers. Normal consumer quiescence is
still required; this is not a general drain of arbitrary external driver calls.

The source-extracted UBSan suite runs actual provider and core bind/free/receive
functions with modeled MMIO, IRQ and devres. It covers 131115 cases: all16-bit
resident masks/status values, typed phase ordering, posted ACK, arrival during/
after clear, callback mutation, faults, resource/probe failures and concurrent
free/controller teardown during each callback phase. Synthetic callback stalls
test lifetime; real callbacks must obey the atomic API. Retained policy132245,
ACPM channel-policy65656, layout2464 and actual-core lifetime22 cases pass.

    python3 tests/exynos-mailbox-rx.py /path/to/linux

Pinned vendor source: soc/gs057ab18a9cc0e318538b419eafc565a7fbe1d320.
Its hard handler clears nonpolling IDs before a threaded drain. We retain the
mailbox framework's callback-before-ACK rule and add an explicit post-ACK rescan.
The static stock reference maps mailbox15110000, AP_INTMR28/INTCR24/INTSR2c/MSR30,
SPI80; it is a source map, not current hardware ownership or permission to ACK.

Before activation: bind a bounds/lifetime-qualified ACPM consumer for every
owned asynchronous queue/buffer, establish firmware/IRQ-mask authority and real
sustained clock/domain holds independent of this mailbox. The five-second
stage41 nominal boot clock is insufficient for a running IRQ owner. Sequence
reuse, protocol completion and firmware coherence/ABA remain separate work.
PMIC rails, HSI0/repeater supply/reset and PHY/glue/DWC3 plus DMA/IOMMU/security
still precede USB2/RNDIS. Production pin/config/lock/recipes remain unchanged.

Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-mailbox-rx-lifecycle-43/.

Native qualification passes on pyrocene with persistent /var/cache/ccache,
explicit aarch64 builder and zero local jobs. All99 requested settings survive
Kconfig; returned C/header files match the reviewed source and both actual
compiler commands use the ccache wrapper with -Werror. Both objects are
little-endian AArch64 ET_REL. Cache hits were not measured.

exynos-mailbox.o: 12128 bytes, SHA256 167490588add23d745fab101507fe45d4becbe265da6d2ddeb8781988b269b85.
exynos-acpm.o: 21504 bytes, SHA256 a96104d71ee6d3aa158240154ea80c7acbc17f499d2905f4251754ffcafbafe2.

Kernel: 28e114ceac8a26e929952808297827e40973eaa6.
Derivation: /nix/store/mnqc7cgqnpcipviqi2q001yfdc912i6b-shiba-mailbox-rx-lifecycle-compile-review-7.3-rc7.drv.
The first native compile exposed the missing mailbox-client type include; the
explicit header correction is qualified by this successful rerun. Both native
RED and GREEN records are retained. Two built-in objects only; no module
link/MODPOST, Image or hardware activation.

Follow-up: [mailbox-rx-ack.md](mailbox-rx-ack.md) adds explicit client confirmation
and failure handling before ACK and after RESCAN. Atomic ACPM binding remains pending.
