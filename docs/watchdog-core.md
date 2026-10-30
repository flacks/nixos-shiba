# Shiba standard watchdog core

Stage77 qualified the bounded normal UFS write/flush/read/restore and RNDIS/SSH
path. This source slice replaces the legacy600second feeder with the standard
S3C/watchdog-core interface. Kernel0a9a4cc and standalonec7e812d are integrated
and privately pushed. Native normalization and full compile/link passed on
Pyrocene; PID1 integration and hardware acceptance remain pending.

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

Native validation retained all105 requested settings and the eight exclusions;
olddefconfig made no change. The full build matched the normalized configuration,
produced AArch64 objects/linkage and passed-Werror for clock, watchdog, DT,
USB and UFS objects. Release7.3.0-rc7-shiba-watchdog-core1, raw Image7532552bytes,
SHA256def04c03b6ba3317babac9a5b8ff4e96bf92e1ab7180b90887809f62e439fac1.
Artifacts are in `~/Sources/linux/pixel8-shiba/artifacts/watchdog-core-source/`.

Next: integrate the standard device with PID1 liveness, then freeze/review an
image. The current S3C operations expose no get_timeleft callback; add a read-only
standard timer observation path before claiming counter progression. Compact
allowlisted CMU failure-state metadata should make a refused inherited state
diagnosable during that first canary. A future RAM
boot must prove actual PID1 open/keepalive beyond600seconds and controlled loss
of feeding/recovery. Pre-open kernel feeding alone is insufficient. Legacy
APM boot-clock/mailbox/PMIC cutoff consumers remain disabled; their cutoff API
is not reinterpreted as a normal watchdog lease.
