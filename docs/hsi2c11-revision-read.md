# HSI2C11 two-byte revision read

Current: probe13 accepts one RX2 transaction returning0x0002, with successful
phases/reset, stable delivered IRQ totals and retained inventory. ADB verifies
GrapheneOS2026102101/B returned, firmware unchanged, latest watchdog reset.
Public callbacks and USB remain unqualified; off-UART recovery was not captured.

Extend the qualified PID path with exactly one combined register0x04 read of
2 bytes at address0x25. Pinned downstream soc/gs057ab18a9cc0e318538b419eafc565a7fbe1d320
uses max77759_read16(TCPC_BCD_DEV) at tcpci_max77759.c:3586; mainline tcpci.h
places that register at0x04. Downstream A1 threshold is2, so revision0 must not
be rejected as an invented invalid value. Observe the value; enable no policy.

Keep the qualified one-byte PID mode under the existing ID_READ option.
An additional default-off REV_READ option selects the two-byte profile instead:
only one combined transaction per kernel boot, not PID plus revision. Public
callbacks reject; clients/i2c-dev remain absent. Existing one-shot latch,
preflight, affinity, phase deadline, INIT/STOP settling and reset gates remain.

Share a bounded RX path for lengths1/2. Validate FIFO level/empty consistency
and remaining length before each drain. Check the deadline before each RX pop;
assemble little endian from masked8-bit values. Drain only available bytes,
return to IRQ wait when empty, require all expected bytes plus DONE in either
order, and reject excess data even after the final expected byte. Errors win
before data access. The monotonic received count bounds each IRQ's work.

Implementation order: extend the actual-C harness with a revision profile and
observe RED; add minimal shared1/2-byte RX support; cover split arrivals,
DONE ordering, partial timeout, deadline between bytes and overflow; retain the
PID cases and adapter-off/integration checks. Exact source review precedes
canonical integration/private push and Nix pinning. Native pyrocene only,
verified persistent ccache/local jobs0, strict object compile/full build and
independent image checks precede owner coordination.

Next hardware image changes only this diagnostic/config/release. Observer must
require TX length1, RX length2, two valid bytes and matching stable IRQ totals,
plus all prior topology/provider/pinctrl/init guards. Revision validity means
transport completion, not a silicon policy decision. Fresh physical readiness,
35s host stop/45s owner fallback. Plan owner-assisted Fastboot entry and Start
with jig detached for return, then verify exact Android cohort over ADB.
No flash, slot, firmware, calibration/eUICC writes or agent return reboot.

Host implementation: 64 actual-header revision cases and 57 PID cases pass.
The original 50 PID cases remain, with seven additional FIFO/status checks.
31 adapter-off cases and 33 ID-enabled integration cases pass; the latter
mock the diagnostic boundary. The revision tests exercise asymmetric bytes,
zero/ffff transport values, high MMIO bits, all three split-DONE orderings,
partial reads with/without DONE, expiry between bytes, FIFO shrink, excess
data after the last pop or in a later IRQ, and inconsistent level/EMPTY bits.
The RX FIFO is re-read after every pop rather than trusting an initial burst
count. Two RED/GREEN cases grounded the initial length change and FIFO shrink.
Native build and image checks passed; hardware evidence remains pending.

Candidate record — 2026-10-23

Reviewed kernel136ba1b63a904d1c992fffd91f1a7c73f027b3b0, standalonece92e08
and fleetcc836b24 are integrated/pushed. Source, package and observer reviews
found no blockers. Independent checks add10 actual-header cases,78 observer
rejections and40 accepted split-IRQ/count placements; the main observer suite
has99 rejections/21 CLI cases. Host checks do not prove RX2 wire behavior.

All84 requested settings survive normalization. Four objects pass-Werror;
full native pyrocene build passes in483.349s, persistent/var/cache/ccache and
local jobs0. Standalone/fleet resolve the same derivation:
`/nix/store/9hpayg9vpwbbmi1i9aph33l52fdvi993-pixel8-kernel-bootstrap-7.3-rc7.drv`.
Output: `/nix/store/s9iz2wl27rf92prqjdj9s6k41jz1s8s3-pixel8-kernel-bootstrap-7.3-rc7`.

RAM image5730304B, SHA256
`e837fad430c9a9f8d54267189ee672c51e3ec152902f2eb4633628249754cb39`.
AOSP unpack and independent raw-header/extent/load-range, LZ4, CPIO/ELF/config
checks pass; stock DT bundle unchanged. No probe13 boot issued. Android
preparation verifies GrapheneOS2026102101/B; fresh physical readiness and final
image/session review precede entry. Manual Fastboot Start return remains the
plan. Artifacts: `~/Sources/linux/pixel8-shiba/artifacts/mainline-hsi2c11-revision-read-13/`.


Hardware result — 2026-10-23 22:09:35 UTC

The fixed address0x25/reg0x04 combined read returns revision0x0002, exactly two
bytes. TX one IRQ/status80/DONE1/data0; RX one IRQ/status82/DONE1/data2.
Final valid1/result0/reset0/idle0. Stable LinuxIRQ87/GICv3hwirq691(SPI659)
vectors[2,0,0,0,0,0,0,0,0] equal delivered phase totals and excludeCPU8.
All11 reset readbacks, USICON0/OPTION1, six disabled clients, seven blocked
controllers, both inherited clocks,13 pinctrl/56 banks/ranges, watchdog feed,
RAM init and heartbeat pass. Accepted at host15.898s/inituptime3.48s.

This qualifies this one RX2 transaction. The value equals the pinned downstream
MAX77759_DEVICE_ID_A1 threshold2; enabling policy/quirks still requires driver
work. Public transfers, TCPC GPIO IRQ/policy, electrical timing/recovery, USB
and Mobile NixOS stage1 remain unqualified. The known initial-console warning
remains; ordinary tty-console use is not established. No panic, WARNING/BUG
splat or subsequent reset occurs in the short captured mainline window.
Watchdog expiry and Android recovery were not captured.

Exactly one ADB bootloader entry (command timed out; no repeat) and one RAM
boot (exit0). Initial read-only preboot gate returned nonzero with no query
records; subsequent exact Fastboot gates and fresh APC correlation passed.
No candidate retry or UART-setting change. Collector closed before disconnect
cue; root FD audit finds no remaining UART reader, serialTX0/errors[]. Private
window45058B SHA256
`219ca7f2a76408fdce92a75f5e0fac733b5cb2787bb0f21f7c30d2e2e5017df2`,0600.
Physical detach timing was not observed. Owner-assisted Fastboot Start return
is pending; no agent return reboot/flash/slot/firmware/calibration/eUICC writes.

Independent runtime review reproduces acceptance and source/log ordering. Fixed RX2/readback scope only; hardware split arrivals, electrical timing and recovery are not established by this window. Android return pending.


Final return — 2026-10-23 22:13:55 UTC

Owner reports GrapheneOS unlocked/jig reconnected after the manual Fastboot
Start/off-jig instructions. ADB verifies Shiba GrapheneOS2026102101/B,
bootcomplete1/unlocked0, unchanged bootloader/radio. Latest reset reason is
watchdog,apc,early (sys.boot.reason=watchdog). The off-UART reset count and
sequence were not observed; this does not qualify automatic return or establish
which reset initiated each boot. No agent return reboot or additional candidate.

Probe13 is complete at the fixed RX2 transaction plus verified Android B return
scope. No serial reader remains. Next kernel work: reusable bounded transfers
with error propagation, then TCPC GPIO IRQ/policy and eUSB2/PHY/glue/DWC3 toward
RNDIS. Public callbacks, ordinary tty-console use and USB remain unqualified.
