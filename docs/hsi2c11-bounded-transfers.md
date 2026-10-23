# Bounded Zuma transfer engine

Factor the qualified PID/revision IRQ path into a transport accepting kernel
i2c_msg vectors. This removes the identity-specific buffer/length assumptions
before TCPC/regmap integration. The current diagnostic still sends only one
pointer04/RX2 transaction; public normal/atomic callbacks and clients stay gated.

Approaches considered: keep expanding fixed register helpers (small changes but
duplicates transport), expose the generic Exynos engine (its startup/manual
recovery and state assumptions differ), or extract the qualified engine. Choose
the latter, preserving the tested Zuma sequencing and independent diagnostics.

Contract: one read/write message, or two messages forming same-address
write-then-read with repeated START. Unicast seven-bit addresses08..77,
write lengths1..16/read lengths1..64, non-NULL buffers and no flags except I2C_M_RD. Reject the complete vector
before MMIO, affinity or FIFO activity. Return0 or errno; a later public I2C
callback must translate success to message count. No retry/manual recovery.

Pinned downstream EXYNOS5_FIFO_SIZE is16, not the unused mainline variant's64.
Use16 as the conservative FIFO bound; RX64 must arrive in chunks. Larger
streaming writes are a separate prerequisite for full TCPC PD transmission.
Preload each bounded TX payload before MASTER_RUN; verify FIFO state/count and
deadline before every push. RX drains into the caller buffer, validating count,
EMPTY consistency, remaining length and deadline before every pop. Buffers may
contain partial data on failure and must not be interpreted without success.
Require full payload plus DONE, retaining either ordering. STOP only on the
last message. Each phase retains its100ms budget including INIT/STOP settling.

Persistent IRQ context outlives every stack vector/buffer. Mask/readback under
the IRQ lock, unlock and synchronize, then retire/clear the message pointer.
An inactive handler must never touch it. A transaction reservation rejects
re-entry; caller lifetime lasts through all synchronized cleanup. Reset/readback
after every attempted transaction; latch reset failure/unsolicited IRQ as a
poisoned context so a later call cannot silently reuse uncertain state.
Nonfatal errors may be followed by an explicitly requested transaction after
successful reset; there is no automatic retry. Checked affinity excludesCPU8.
This API is sleepable-only and calls might_sleep; the atomic callback continues
to reject without entering it. A future public callback must declare matching
adapter quirks and keep core retries zero. Register prefixes count toward the
write length; NOSTART/gather writes are unsupported, requiring regmap fallback.

Keep the boot-wide diagnostic one-shot latch and unchanged successful revision
logs. Assemble identity in the caller from bytes, propagate transport/reset
errors, and retain all adapter/clock/pinctrl/client exclusions. The engine is
internal under the existing diagnostic build boundary for now; no new exported
capability or peripheral policy writes are enabled by this extraction.

Work order: actual-C contract RED for vector validation, minimal engine and
read/pointer flow GREEN; extend TX/RX FIFO, ordering, deadline, repeat/failure
and lifetime cases with regression checks against the existing PID/RX2 modes;
review exact source, integrate/push/pin, strict native compile/full build with
persistent ccache/localjobs0, then build a same-operation diagnostic image.
Fresh owner readiness,35s host stop/45s fallback, and owner Fastboot Start
off-jig return remain required for any later RAM capture. No phone action is
part of host tests. Hardware proof remains limited to shapes actually captured.

Host implementation: complete-vector validation rejects1869 invalid calls
without MMIO, plus112 single/pair length/address shapes and explicit reuse,
reset poison, re-entry, late IRQ, timeout canary and preload faults pass. The
existing64 revision/57 PID/31 adapter-off/33 mocked-integration cases remain.
Reset errno propagation and unexpected FULL after the last preload have
RED/GREEN regressions. Hardware still proves only the prior fixed transactions;
no source/build change is a new wire-transfer qualification.
