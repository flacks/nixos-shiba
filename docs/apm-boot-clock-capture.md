# APM boot-clock capture candidate

Stage41 prepares one RAM-only clock test; production kernel pin/config unchanged.
The provider now defers before CMU mapping until the watchdog worker publishes a
RAM status snapshot after a validated reload/readback. Stop detection clears the
snapshot before logging/unmapping. The published deadline is the stop-feeding
cutoff, not a derived hardware-reset time. Feeding policy/register writes are
unchanged. The snapshot is not a firmware fence or cross-CPU lifetime lock.

Each IRQ-protected CMU check/read verifies this snapshot and its boottime cutoff
minus5s. Effective expiry is the minimum of that cutoff and the configured access
window. Kconfig defaults30000ms, range1000..30000; this candidate uses5000ms. No
physical APM clock/domain hold, nominal-rate measurement or suspend guarantee.
NMI, firmware and hung-bus latency are outside the software boundary.

Before OF publication, exercise actual CCF prepare/enable/get_rate and balance
disable/unprepare/put on all success/error paths. Existing leaf debugfs exposes
two read-only cached diagnostic fields: boot_expiry_ns and boot_fault (positive
errno). They perform no MMIO. CCF owns their lifetime with the clock directory.
Initial rate400000000 plus fault0 and later rate0 plus faultETIME distinguish
expiry from a route/parent fault. Nominal rate remains a firmware-handoff model.

The candidate init explicitly retries the exact platform device up to5 times at
one-second intervals, checking its actual driver symlink. A successful write to
drivers_probe alone does not prove binding. It reads only the leaf debugfs rate
and cached metadata, waits6s, and requires ETIME after expiry. No protocol/IRQ,
PMIC, repeater or USB activation. Modified stock-derived DTBs add one CMU node;
all original node/property/reservation content must be semantically unchanged.

85 actual-C provider cases pass for default30s and candidate5s, including late
feed/reprobe, status loss, stop-feeding cutoff, cached fault cause and balanced
CCF failures. Watchdog worker6 and predicate45 regressions cover unchanged feed
eligibility/write deadline and status publication/withdrawal. Native Image and
packed artifact qualification are recorded separately; source is not runtime.

Owner coordination keeps host35s/owner45s bounds; detach on DISCONNECT NOW or
45s, whichever first. Recover through physical off-jig Fastboot/Start and only
reconnect once actual GrapheneOS lock/home is up and unlocked. A new concrete
candidate/readiness review is required before the temporary boot.

Native candidate: kernel `2dbed5ae1a74908fb0a5ce87f55c9e6bab68c2f3`, release `7.3.0-rc7-shiba-apmboot1`.
Native pyrocene/persistent ccache, zero local jobs, both changed objects-Werror
and full Image linked successfully; all98 requested settings retained. Raw Image
SHA256 `fcdac6d902d1710c72f1e666e231a6fd69444efe6a3e67e099990c9ffff8356e` (6993928 bytes). Returned source/header,
config, object commands and exported watchdog symbol are checked. Cache-hit
counts unmeasured. Packed legacyv2 candidate SHA256 `8fef2f1578159168732b88ab61cca8ca74c8c0bc46afd70d50694d273fdec5a3`
(5730304 bytes); raw header/extents, LZ4 identity, initramfs and
all original DT semantics checked. Host qualification only; no new boot yet.
