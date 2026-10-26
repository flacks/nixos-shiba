# ACPM mailbox rejection and message lifetime

Follow-up: [stage37 APM clock observation](apm-clock-observation.md) prepares
a default-off capture for the next clock/power/IRQ ownership boundary.

Stage36 closes the source-level queue/error/message-lifetime blocker from
stage35. The Exynos provider consumes every typed request synchronously and
reports its doorbell result in the message. Mailbox-core queue tokens remain
queue tokens; firmware response/completion remains a separate protocol step.

ACPM keeps a persistent request per channel. TX-lock serialization covers
message initialization, submission and retirement. Before touching SRAM it
checks the dead latch and unexpected queued work. It initializes the result
to -EINPROGRESS before submitting, accepts only defined provider results, and
checks for a queued successor before acknowledging verified success. Empty
queue capacity is recorded once after fresh binding. Available slots exclude
an active request; unchanged result detects a request blocked behind an
already active one. Neither condition alone proves an idle channel.

Provider errors, failed API submission, missing/invalid result or unexpected
backlog latch the transport dead, detach it and free it directly under the TX
lock. No failure ACK is issued: mailbox-core tx_tick submits the next queued
request before reporting completion. Waiting and future writers recheck the
dead latch before queue MMIO, sequence preparation or SRAM publication. A dead
instance is never automatically rebound. A fresh instance declares
knows_txdone before requesting a channel, restoring ACK mode after the core's
free path changed that virtual channel to polling bookkeeping.

The proof is specific to an exclusive, synchronous Exynos producer with
nonblocking sends, no TX callbacks and no independent IRQ/poll completion.
Free makes queued requests unreachable; it does not zero unused ring storage.
Fresh core binding resets queue counts and active state. Devres retires admitted
channels under their initialized TX locks before freeing message/buffer
storage. Response polling remains outside TX lock: normal consumer quiescence
is still required for general teardown. No broader concurrent-reader drain is
claimed.

The client still publishes SRAM before mailbox submission. An error does not
undo that publication or prove no firmware effect. Sequence allocation/reuse,
queue aliasing, ownership/coherence and uncertain protocol completion remain
separate work.

The new source-extracted C replay executes actual ACPM, Exynos provider and
mailbox-core queue/send/ACK/free/bind functions. Modeled boundaries are OF
lookup, module ownership, firmware response and MMIO; locks use pthread
mutexes. Independent review also passes 50 successful queue-wrap/reuse
transfers and synchronized TX/cleanup, and rejects five compiled mutants.
The stage35 baseline compiles then fails the rejected-doorbell
assertion. The fixed replay passes 22 scenarios, including mask loss/restored
mask, invalid or pending result, API queue-full rejection, unexpected
successor, a pre-existing active request, late replay, free/rebind ACK and a
writer demonstrably waiting for the TX lock during quarantine. UBSan passes.

Retained suites pass: 132245 mailbox-policy, 65656 channel-policy, 3392 SRAM,
563 transfer-bound and 40774 headroom cases. The older direct mailbox fixture
remains a boundary model; the new integration replay supplies real core
queue/error semantics.

    python3 tests/acpm-mailbox-lifetime.py /path/to/linux

Kernel source: 2fc29f5d4b9391f38aaeb0fa8a819c676e898d3a.

Native pyrocene qualification compiles both changed built-in objects with
-Werror; all 99 requested settings survive Kconfig. Returned C/header bytes
match the reviewed kernel commit. Actual compiler commands use the ccache
wrapper backed by /var/cache/ccache, with local jobs disabled and no local ARM
emulation observed. Cache-hit counts were not measured. This is object-only
qualification: no module link/MODPOST, Image or hardware proof.

| Object | Bytes | SHA256 |
| --- | --- | --- |
| exynos-mailbox.o | 7480 | d2fe7d11ca83eb06de1cafe84f267c929f9b75452ed74d1720a9ce9814af5e60 |
| exynos-acpm.o | 20440 | 28073b36164a3980bb3017b7bd35606d4ed60950aa9bf02c42ea6ca823010c9f |

Both are little-endian AArch64 ET_REL.


The production kernel pin/config/lock/recipes remain unchanged. No compatible
selects the restricted profile, and no Image, DT or phone action occurs here.
Stage33 remains the latest hardware capture; the later 2–3 recovery restarts
and kernel_panic report are off-UART and unattributed. Real mailbox parent,
gate/QCH, power-domain lifetime and IRQ ownership remain activation gates.
Then PMIC rails, HSI0 clocks/domain, repeater supply/reset and
PHY/glue/DWC3 plus DMA/IOMMU/security still precede USB2/RNDIS. This source fix
is progress toward driver parity, not a running NixOS system or USB link.

Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-acpm-mailbox-lifetime-36/.
