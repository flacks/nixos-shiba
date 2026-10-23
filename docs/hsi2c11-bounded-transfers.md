# Bounded Zuma transfer engine

This records the probe14 TX16 extraction and its fixed RX2 qualification.
Current streamed TX32 work is in [hsi2c11-streamed-tx.md](hsi2c11-streamed-tx.md).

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

## Probe14 qualification — 2026-10-23 UTC

Kernel `73dc1316c06d5d7425676a464895b3601bab243b`, release
`7.3.0-rc7-shiba-xfer1`, replays the known address0x25/pointer0x04/RX2 operation
through the extracted engine and returns revision0x0002. TX and RX each deliver
one IRQ, status0x80/0x82, DONE set, RX data count2; result/reset0 and idle IRQ0.
Two IRQ87/GIC691 samples agree at `[2,0,0,0,0,0,0,0,0]`, CPU8zero. All eleven
reset readbacks, USI OPTION1, disabled clients, blocked controllers, inherited
clocks, 13 pinctrl providers/56 banks, watchdog feed and init/heartbeat pass.

Frozen capture: 44,984 bytes, SHA256
`68db83c4d2805c1a937f838a3c01ca6ce4794c6fae50aac7191ad0ec74752cdf`.
Host capture ended at15.895s with RAM heartbeat uptime3.48s. Independent review
reproduces acceptance and exact image/plan/runner identities. Only the known
initial-console warning appears; no captured panic, WARNING/BUG splat,
subsequent reset or watchdog expiry. Normal UART binding remains open.

Full native pyrocene build:483.076s, persistent ccache, localjobs0; all84 config
settings retained and four strict object checks passed. Standalone/fleet use
the same kernel derivation. RAM image:5,734,400 bytes, SHA256
`6a8a4893b24f1d19d764a7556206887f6949faca3322305ff888793a594de3e6`.
Independent raw-header/load-range, decompression, CPIO/static ELF, DTB and
component checks pass. Source, package, parser and final image/session reviews
also pass.

One ADB bootloader entry timed out and was not repeated. The first read-only
gate ran before Fastboot appeared and wrote no OEM query records; later
enumeration and all exact gates passed. One RAM boot returned exit0. Collector
closed before the disconnect cue, serialTX0/errors[], raw files0600, root FD
audits empty after closure. All-zero ioctl counters do not prove link quality.
ADB at23:07:14UTC verifies GrapheneOS2026102101/B returned, bootcomplete1 and
unlocked, with unchanged bootloader/radio. The owner reports booted/unlocked
and jig connected after off-jig return instructions. Latest reset reason is
kernel_panic / kernel_panic,bug, outside the captured mainline window; the
failing kernel and cause are unqualified. Off-UART sequence unobserved;
automatic return remains unqualified. No agent return reboot or flash/slot/
firmware writes.

This qualifies only the fixed RX2 operation through the extracted engine.
Larger messages, split arrivals, arbitrary clients and electrical timing remain
unqualified on hardware. Artifacts stay outside Git:
`~/Sources/linux/pixel8-shiba/artifacts/mainline-hsi2c11-bounded-xfer-14/`.

## Next TCPC boundary

Maximum standard PD hidden-buffer transmission uses31 value bytes plus an
eight-bit register prefix:32 bytes in one I2C write. TX16 needs bounded FIFO
streaming first; do not assume regmap chunking preserves TCPC buffer semantics.
Regmap already linearizes gather requests when NOSTART is not advertised;
retain that fallback and declare matching adapter quirks/retry behavior.

Before client binding, propagate Maxim initialization failures at probe/start,
bound threaded ALERT draining and define bus-error recovery. Its deliberate
vendor-init -1 sentinel suppresses generic TCPCI writes, while TCPM ignores
the init return: changing it to zero casually would change register sequencing.
Mainline binds MAX33359 only, so identity alone does not establish MAX77759
policy equivalence. GPIO ALERT gpa8-3 must remain separate from SBU output
gpa7-5. The source audit is `tcpc-parity-audit.md` in the probe14 artifacts.
