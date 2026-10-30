# Shiba standard watchdog core

Stage77 qualified the bounded normal UFS write/flush/read/restore and RNDIS/SSH
path. This source slice replaces the legacy600second feeder with the standard
S3C/watchdog-core interface. Kernel0a9a4cc and standalonec7e812d are integrated
and privately pushed. Native normalization and full compile/link passed on
Pyrocene. Those commits describe the initial core qualification below.

The current observation follow-up is kernel44400d27, runtime764388f and
host3f4f71e, integrated and privately pushed. Native normalization and full
compile/link pass with all105requested settings,8retired-path exclusions and
five-Werror objects. Release7.3.0-rc7-shiba-watchdog-observe1, raw Image7532552B,
SHA256ccfffe950093a4d69742060be4aea83cdba8c7d5f7e0034b21436a1a45a7332d.
Packed BusyBox PID1 tests pass37synthetic-device namespace cases; the actual
packed SSH closure passes14native auth/PTY/read-only-I/O checks. Stage78 has now proved sustained hardware ownership, timer progression and
RNDIS/SSH/PTY; GrapheneOS B returned. Nominal60second expiry remains unqualified.
See [the hardware result](watchdog-stage78.md).

Candidate78 is19988480B, SHA256
777607cad2ea0f231b9a3d4df5f8f56e5cf44cd288fe7ab005f47af31a6dba46.
It retains read-only71protocol/USBserial, with a distinct78variant and the new
watchdog library. Source/native evidence lives in
`~/Sources/linux/pixel8-shiba/artifacts/watchdog-runtime-source/`; the reviewed
image and session evidence lives in `artifacts/mainline-watchdog-core-78/`.

The new `kernel-watchdog-core[-config]` outputs use the stage75/77 configuration
as their basis, retain USB/RNDIS and guarded **read-only** UFS, and enable
S3C/watchdog core, nowayout, sysfs, pre-open handling and a120second open limit.
The existing default package/profile remains separate. The normal selector
requires these liveness settings; the old feeder cannot coexist with it.

Kconfig omits invisible disabled selectors from its emitted file. The requested
fragment therefore omits eight inactive legacy/write-test selectors, while a
separate postConfigure guard requires each to be n-or-absent and requires the
normal owner. The existing strict verifier remains unchanged for all requested
settings; absent flags are not generally treated as disabled.

This profile requires `SHIBA_USB_HANDOFF=y`: USB's earlier DT adapter removes
the generic syscon fallback and selects the restricted secure Zuma PMU. The
watchdog DT adapter runs after it, checks that result and preserves the PMU
phandle. Core-only selection on an unadapted stock tree refuses before any
watchdog register write. Do not introduce a recursive USB/watchdog Kconfig
dependency. A standalone secure-PMU DT conversion is separate work.

One CMU_TOP provider serves only selected clients. Normal mode adds oscillator
id1 and CL0 PCLK id1253; CL1 id1254 remains unsupported. The bus rate follows
the actual TOP mux/PLL, TOP0x18c4 divider, MISC user mux and MISC0x1808 divider.
Both snapshots must agree. Gate/QCH eligibility accepts the source-derived,
software-requested state; CMU_MISC has not been observed on this phone yet.
No parent, PLL, gate or PM writes are introduced. USI11 mapping and its consumer
predicate remain conditional on the existing PERIC1 selector.

The early DT changeset checks the saved CL0/CL1 metadata, transposes the actual
clock tuples, translates the index, removes the unused FIQ request and sets the
initial timeout to60seconds. It leaves CL1 untouched. Construction failures
destroy the queued changeset only after early init; a failed apply panics before
platform population. Only the new CL0 compatible can bind the new S3C variant.

S3C adoption checks the exact inherited WTCON1af39/WTDATffaf/WTMINCNT8000 state,
24.576MHz source, real bus rate, secure-PMU counter/reset bits4/2, forward counter
motion and at least five seconds of margin. It writes only WTCNT. Reload and
readback share the IRQ-disabled lock; dropped, stale or non-near-reload values
refuse publication. The driver advertises HW_RUNNING/nowayout only after that
check, then registers callbacks ready for an immediate core ping. Failure/unbind
does not mask reset or gate the inherited clocks. Stop refuses; timeout updates
reload before changing the live prescaler; start and restart avoid a disarm gap.
The new path uses reset only and requests no FIQ/multistage/CL1 interrupt route.

Host tests execute the real callbacks, probe, DT adapter and selected Kconfig
definitions. They cover two-register-role lookup, conditional USI/CL0 resources,
rate arithmetic and unstable reads, dropped reloads, immediate core ping,
acquisition failures and changeset construction. OF/CCF/devres/secure-firmware
APIs are modeled boundaries. These tests do not prove native linkage, real
devres teardown, an observed CMU_MISC state or silicon behavior.

The initial core native validation retained all105 requested settings and the eight exclusions;
olddefconfig made no change. The full build matched the normalized configuration,
produced AArch64 objects/linkage and passed-Werror for clock, watchdog, DT,
USB and UFS objects. Release7.3.0-rc7-shiba-watchdog-core1, raw Image7532552bytes,
SHA256def04c03b6ba3317babac9a5b8ff4e96bf92e1ab7180b90887809f62e439fac1.
Artifacts are in `~/Sources/linux/pixel8-shiba/artifacts/watchdog-core-source/`.

The follow-on observation source adds a Zuma-only get_timeleft callback. It
queries the validated source rate outside the watchdog lock, then reads WTCON
and WTCNT under that lock. The source-rate query also reads the existing CMU
snapshots. Whole-second timeleft is an estimate, not independent proof of clock
or reset health. Compact allowlisted after-snapshot clock metadata diagnoses a
refused inherited clock state without extra clock-register reads or writes.

The new RAM init mode `SHIBA_DEBUG_WATCHDOG=core78` is permitted only with the
read-only stage71 trial and actual PID1. It emits variant78 while retaining
the stage71 USB serial/probe protocol. PID1 holds FD3 and sends keepalives from
its existing loop; no separate feeder is spawned. Post-open failures latch
feeding off and retain FD3, because closing a nowayout descriptor sends an
extra ping. A queued pre-open core worker can still deliver a residual ping
after ownership begins. Class state describes WDOG_ACTIVE, not inherited
hardware operation before open.

This diagnostic stops user feeding900seconds after its initial uptime sample.
It samples uptime again immediately before opening or writing; scheduler stalls
after that check and slow MMIO remain outside its precise timing guarantee.
Readback allows the coarse60-to-59second pair; lower values must increase and
must reach at least55seconds. Logging/status failures also stop user feeding.
Native packed BusyBox PID1 namespace tests exercise real FD, subshell, parser,
deadline and failure behavior against synthetic class responses and harmless
character devices. They do not prove silicon adoption or controlled expiry.

Stage78 completed the RAM ownership/transport test beyond600seconds and
returned to GrapheneOS B. Keep the observed80.34second lower bound after the
last feed as an open timing issue; it does not establish a60second expiry.
Next: resolve that timing and integrate headless encrypted-root userspace.
Pre-open kernel feeding alone remains insufficient. Legacy
APM boot-clock/mailbox/PMIC cutoff consumers remain disabled; their cutoff API
is not reinterpreted as a normal watchdog lease.
