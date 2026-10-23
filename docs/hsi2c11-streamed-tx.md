# Streamed Zuma TX for TCPC messages

Standard TCPCI hidden-buffer PD transmission needs 31 value bytes plus an
eight-bit register prefix: one 32-byte I2C write. Extend the internal engine
from TX16 to TX32 without exposing clients or public callbacks. RX stays64.

Keep the qualified small-message preload, then refill on TX-almost-empty for
larger messages. Starting every write empty would also work in the downstream
model but changes the qualified path unnecessarily. Regmap chunking is not a
substitute: TCPC buffer semantics across separate writes are unqualified.
The owner selected streamed TX after the probe14 extraction qualified RX2.

Preload at most16 bytes before MASTER_RUN. Enable TX-almost-empty only while
payload remains, validate FIFO count/EMPTY/FULL and the phase deadline before
each additional byte, then disable refill with readback once all bytes are
queued. Queued bytes alone are not success: require DONE and an empty TX FIFO.
Each IRQ can queue at most16 remaining bytes under the TX32 cap. Keep the100ms
phase budget, error priority, final-only STOP, complete-vector validation,
checked affinity excludingCPU8, synchronized buffer retirement and reset poison.

Sample live interrupt status during refill so NACK/abort/timeout/FIFO errors
stop subsequent writes. Errors win over DONE. Unexpected live bits or DONE
before every byte is queued fail. Read fresh FIFO state after observing a live
DONE event; a prior nonempty snapshot can legitimately predate completion.
TX phase statistics count queued bytes; they do not count acknowledged bytes.
No automatic retry, recovery pulses or TCPC policy writes are added.

Actual-C host coverage:1869 rejected vectors with zero MMIO,160 valid single/
combined message shapes,64 partial/concurrent drain schedules and52 early/mid
status cases. Additional FIFO inconsistencies, deadline, failed refill-mask
readback, missing DONE, no-progress FIFO, duplicate pending refill, last-byte
error, explicit reuse and retired-buffer IRQ cases pass. Existing64 revision,
57 PID,31 adapter-off and33 mocked diagnostic-integration cases remain.
RED/GREEN regressions cover32-byte streaming, mid-refill NACK, unexpected live
status and DONE arriving after a stale FIFO snapshot.

Tests: `python3 tests/hsi2c11-transfer.py /path/to/linux`, plus the retained
identity/adapter checks. Source review precedes integration/pinning; native
strict object and full kernel checks use persistent ccache on pyrocene with
local jobs disabled. Full image and hardware checks remain separate.

Hardware still proves only probe14's pointer04/RX2 replay. No32-byte peripheral
write or new boot is part of host verification. Public adapter callbacks and
all clients remain gated. Before binding TCPM, match adapter quirks/return
counts, preserve regmap's linear fallback without NOSTART, keep core retries
zero, handle Maxim init failures and bounded ALERT IRQs, then qualify board
TCPC/role/switch/power behavior. GPIO ALERT gpa8-3 is separate from SBU gpa7-5.

Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-hsi2c11-streamed-tx-15/`.
Prior source audit: `mainline-hsi2c11-bounded-xfer-14/tcpc-parity-audit.md`.

## Native qualification — 2026-10-23 UTC

Reviewed source `aa97a8d403dddc932d06b0aa4a462f617a393e07`, package code pin094c0b1, fleet9044e834;
both resolve the same kernel derivation. Release `7.3.0-rc7-shiba-txstream1`.
Four native AArch64 objects pass-Werror; all84 requested settings survive and
strict/full normalized configs agree. Full pyrocene build:482.745s,
persistent /var/cache/ccache, localjobs0. Independent provenance review matches
the exact source NAR, config, compiler/cache profile and output objects/Image.

Raw ARM64 Image:6993928 bytes, SHA256
`aacc508a1b1afb858c5adcc9bee86a729501bae0f962658a7129aec41f25d0f0`. This stage built no Android boot image and issued no
phone boot or32-byte peripheral write. Larger TX remains host-model coverage;
the wire baseline remains probe14 fixed RX2. Public transfers/clients stay gated.

Adapter/regmap source findings are in adapter-regmap-boundary-audit.md beside
the native artifacts. Qualify that boundary before TCPC client binding.

FIFO trigger remains1 from the qualified identity path; pinned downstream
uses a length-based trigger capped at8. Streamed wire timing and IRQ latency/
headroom remain unqualified. Measure that boundary before enabling clients.
