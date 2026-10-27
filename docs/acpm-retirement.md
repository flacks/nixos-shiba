# ACPM terminal retirement — 2026-10-27

Stage47 gives the inactive bounded ACPM profile a controller-wide first-error
latch. Capture errors record EIO; a response timeout records ETIME; transport
close records ESHUTDOWN unless an earlier error already won. A triggering
mailbox operation can still return its original transport errno. Invalid caller
arguments and sequence-pool EBUSY do not retire the controller. Legacy NULL
profiles retain their per-channel mutex, polling and error behavior.

The bounded raw irqsave lock moves from each channel to the controller. It is
initialized before any channel is exposed. Every admitted channel now shares
one ordering point for retirement, slot preparation, capture, saved-copy/release
and TX slot claim plus SRAM payload/front publication. TX mutex comes first;
receive never takes TX. Queue polling, delay, mailbox send/free and diagnostics
stay outside the raw guard. Stage46 message/aggregate operation caps still
apply; the extra TX critical section resets and writes at most one message.
This is operation-count qualification, not measured IRQ or MMIO latency.

A failed batch can retain an immutable completed prefix with RX rear unchanged.
Retirement occurs before dropping the guard, so that prefix is unavailable to
all not-yet-completed waiters, including other channels. Those waiters return
the latched error without new RX MMIO, response copies or sequence release.
A success copies and releases under the same guard as its final error check;
a later failure cannot revoke that already completed success. Timeout also
rechecks existing completion/error under the guard before latching ETIME.

An early admission check avoids new TX work after retirement. After queue-slot
polling, the final slot claim and SRAM publication share the retirement guard;
retirement either wins first, or the request is already published. A queue-wait
error yields an error latched during that wait when present. Mailbox send stays
outside RX lock: an already-published request MAY ring its doorbell after
retirement. Its firmware effect is uncertain and is not rolled back. RX failure
never frees its own mailbox. Normal process-context transport close drops RX
lock before freeing, and still requires ordinary consumer quiescence.

No failed/timed-out sequence is reclaimed, retried or automatically reopened.
This prevents local reuse in the retired instance. It is NOT a firmware fence:
remove/reprobe, late wire-sequence ABA, normal-operation duplicate responses and
safe controller restart remain unresolved. A new profile must not be activated
until its firmware quiescence/ownership contract is established.

Verification:216 actual-C retirement cases, including all63 wire IDs, malformed
queues/cache/header inputs, completed-prefix rejection across channels,
completion/error/timeout priority, queue waiting, publication/doorbell ordering,
transport closure, caller-error/pool-exhaustion exceptions and128 controlled
pthread interleavings. The retirement suite extracts the real request, prepare,
response-wait, capture and completion paths; modeled time/MMIO/mailbox/raw locks
do not prove real IRQ/RT execution or firmware behavior. Deliberately stalled
host hooks test exclusion; production never sleeps inside RX. Six compiled
RED/GREEN controls cover capture/timeout/TX retirement, publication gap,
transport close and queue-error priority. All11 retained suites also pass.

No numeric Shiba profile, new compatible or aggregate callback is selected.
Next: explicit ownership and routing for ALL asynchronous queues/indirect
buffers, finite aggregate rescan work and firmware quiescence. Then qualify
SRAM index publication/readback versus W1C, mailbox IRQ-mask authority and
sustained physical APM clocks/domains before binding. The nominal five-second
boot clock is insufficient. PMIC rails, HSI0/repeater/PHY/glue/DWC3 and
DMA/IOMMU/security remain on the path to USB2/RNDIS.

Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-acpm-retirement-47/.
Previous: [bounded receive profile](acpm-bounded-rx.md).

Native qualification passes on pyrocene with persistent /var/cache/ccache,
explicit aarch64 builder and zero local jobs. All 99 requested settings survive
Kconfig; returned C/header files match reviewed source. Both actual compiler
commands use ccache with -Werror and return little-endian AArch64 ET_REL objects.
Cache hits were not measured. Independent source review has no findings.

exynos-mailbox.o: 12120 bytes, SHA256 5d7a299f633c06f4111ee6e6fed678fe3c52ae147b26132fe694e6788cec4188.
exynos-acpm.o: 24640 bytes, SHA256 a2a96722423c8bd51eaea0c8930eb980adbe20bf9a9a5a6ae7cb894e42eb760f.

Kernel: 427c0b61c9eb485abddc8680a231e1e47f093092.
Standalone source/tests: f95b9c5dbfba7130e52fa8ca81dc9035b58a238c.
Derivation: /nix/store/sjq2hyzl02v4ndsxbk2npmv38n3nmwvi-shiba-acpm-retirement-compile-review-7.3-rc7.drv.
Two built-in objects only; no Image, module link/MODPOST or hardware activation.

Next ownership lead: vendor-async-boundary.json records the exact vendor revision
and saved descriptor fixture. Its nonpoll IDs3/5/6/11/12/13/15 are all TYPE_BUFFER,
whose callback path differs from sequence-queue capture. The saved complement
0xb868 is not mask authority or an active profile selection. Buffer/indirect
consumers, zero/subword sizes and late-init/SACPM lifecycles need resolution.
