# ACPM bounded receive profile — 2026-10-27

Stage46 prepares the cache/sequence state for atomic mailbox receive callbacks.
It does not bind an aggregate RX client, select a Shiba compatible or change the
production kernel. No phone action is part of this slice.

An optional match-data `rx_limits` accompanies the explicit channel policy.
NULL retains legacy descriptor admission, allocation-sized work and RX mutex
locking. A bounded profile supplies four nonzero limits: per-channel queue
entries and message words, plus total snapshot messages and payload words over
all admitted channels. Every admitted descriptor must pass discovery and the
six-span layout guard before these limits are checked. All limits are validated
before any command cache is allocated or mailbox channel requested. Subtracting
remaining budgets and dividing before multiplication prevents aggregate overflow.
Unopened firmware buffers remain opaque; they are not implicitly covered.

The profile is immutable for the instance lifetime. A single cleanup guard uses
a raw irqsave spinlock for bounded profiles and the existing mutex otherwise.
Slot claim/reset, capture, saved response copy and slot release use that same
selection. TX remains a mutex; nesting is TX then RX. Capture never takes TX.
Raw locking preserves non-sleeping IRQ-state semantics on PREEMPT_RT too. Cache
reset and caller-copy lengths are bounded by the admitted message allocation;
sequence allocation searches at most 63 slots. Pool-exhaustion and invariant
failure diagnostics run after dropping RX lock.

For C admitted channels, E=sum(qlen-1), W=sum((qlen-1)*mlen/4), one full snapshot
scan performs at most 2C index reads, E header reads, W payload-word reads and
C rear publications. Empty rings skip publication. A prepare clears at most
max_message_words; a saved response copies at most that many words. The polling
get/copy critical section can include one channel snapshot plus one saved copy.
These are operation-count bounds, not measured latency, stalled-MMIO protection,
contention bounds or a bound on repeated RESCAN callbacks/interrupt frequency.
No numeric Shiba limits have been selected: ALL asynchronous queues, indirect
buffers and actual ownership still need qualification before an active profile.

Verification executes actual extracted C with UBSan and modeled SRAM/locks.
The 5506 limit cases cover exact/over budgets, aggregate totals, zero limits,
unopened buffers, legacy behavior and wide arithmetic against a 128-bit oracle.
The 1628 atomic cases cover all ring positions for lengths2..16, all63 wire
sequence slots, delayed completion, exhaustion, timeout retention, failure-path
unlock, initially-disabled IRQ restoration and64 concurrent capture/waiter rounds.
The fixture checks cache reset and saved copy under the selected lock; its
pthread-backed spinlock is a model, not real IRQ or RT execution. Native ARM
compilation separately checks the real kernel types/cleanup macros.

Retained suites: cached RX7044, transfer563, policy65656 plus unopened transfer,
layout2464, SRAM3392, headroom40774, mailbox lifetime22, provider polling132245
and RX lifecycle131213. Compiled RED/GREEN controls catch the missing queue
limit, aggregate-message limit and attempted mutex use from atomic context.
Setup-only compile failures are retained separately and are not RED evidence.

Next is consumer failure/retirement and sequence quiescence, then a complete
owner for asynchronous descriptors/buffers and bounded aggregate routing. A
capture error can still leave an immutable completed prefix with RX rear
unchanged. Full-payload firmware coherence, late wire-sequence ABA, SRAM index
publication/readback versus mailbox W1C, firmware/IRQ-mask authority and sustained
physical APM clock/domain holds remain unresolved. The nominal five-second boot
clock cannot support an activated IRQ owner. Stage45 explicit PENDING/RESCAN
client_result remains required when a real consumer is eventually bound.

Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-acpm-bounded-rx-46/.
Previous: [RX callback confirmation](mailbox-rx-ack.md).

Native qualification passes on pyrocene with persistent /var/cache/ccache,
explicit aarch64 builder and zero local jobs. All99 requested settings survive
Kconfig; returned C/header files match the reviewed source and both actual
compiler commands use the ccache wrapper with -Werror. Both objects are
little-endian AArch64 ET_REL. Cache hits were not measured.

exynos-mailbox.o: 12120 bytes, SHA256 5d7a299f633c06f4111ee6e6fed678fe3c52ae147b26132fe694e6788cec4188.
exynos-acpm.o: 22512 bytes, SHA256 2ad818737731f0f45ea6767af3be426acd5d8f1392988bbe4d093c5104b1dcc1.

Kernel: 752bf240daac17a680b848b013be56bd667f121d.
Derivation: /nix/store/4qkzq1d2rhkd27mkspnqhh7sil6x5jr8-shiba-acpm-bounded-rx-compile-review-7.3-rc7.drv.
Two built-in objects only; no Image, module link/MODPOST or hardware activation.

Follow-up: [controller retirement and publication ordering](acpm-retirement.md).
