# Bounded original GPT metadata experiment

Continue the reviewed original-byte transaction. No device is contacted by this
implementation work. The 32 GiB Android proposal remains unapplied.

## Kernel policy

In the Linux worktree, add `SHIBA_UFS_GPT_TEST` to
`drivers/soc/samsung/Kconfig`, a lifetime-owned admission state and pure predicate
in `include/linux/soc/samsung/shiba-ufs.h`, its pre-DMA binding in
`drivers/ufs/core/ufshcd.c`, and a privileged one-use grant in
`drivers/scsi/sd.c`. Keep the normal disks read-only through the existing
`SHIBA_UFS_READ_ONLY` machinery. Exclude every other write profile.

The grant requires the exact Shiba controller, LUN 0, 4096-byte logical blocks,
disk capacity, original userdata partition 34/name/nonzero identity/extent and no
partition 35. Userspace separately verifies the complete original GPT pair.
Grant and counters survive reset/reprobe; disabling consumes the grant and a
fresh kernel is required to rearm.

Only raw, no-option, one-block WRITE(16) at native LBAs 62436348, 62436351, 3 and
1 is permitted, in that order. Only all-zero SYNCHRONIZE CACHE(10) passthrough
flushes are permitted. Each step has four write and four flush admissions,
including redispatch before DMA. First flush closes that step's writes; the
next step can start only after a flush admission. Total ceilings are 16 write
admissions/64 KiB and 16 whole-LUN flush admissions. This admission sequence does
not prove command completion or producer exclusivity: the worker must serialize
one synchronous request at a time and exclude other producers.

Add host tests that compile and execute the real predicate, grant and routing
boundaries. Exercise disabled/unarmed modes, offsets, lengths, direction,
passthrough, option bits, exhausted budgets, late writes and grant reuse. Run
the existing root/read-only/fixture tests to preserve their behavior.

## Worker

Add a shared C transaction engine and production adapter under `tools/`, with
behavioral tests under `tests/`. Reuse OpenSSL EVP and synchronous block SG_IO
patterns from the existing restore worker. Accept original snapshots only from
a private RAM input; source-pin their SHA256 values, never put their bytes or
GUIDs in Nix inputs or command arguments. Validate the original payload in RAM,
fresh full snapshots twice, device/cohort/idle state and explicit grant before
the first write. Keep the same exclusive block description through retirement.

For each of four steps, perform one write, one checked whole-LUN flush, direct
payload readback and full untouched-copy comparison. Require final equality of
both complete snapshots. No retry, asynchronous I/O or automatic restore follows
an error, mismatch or cancellation. Close admission after synchronous retirement
and report the failed boundary. Retain bounded diagnostics in RAM until I/O has
retired so stdout backpressure cannot hold the critical sequence.

Test actual C with disposable RAM transports and injected completion/readback,
grant and cancellation failures. Distinguish a failed syscall from a guarantee
of no on-media effect. A later recovery procedure must handle uncertain metadata
completion before any hardware approval; this source work is not that approval.

## Integration and realization

Review/publish the exact Linux commit before adding a separate private source
input for this profile. Preserve the qualified RO/RAM and root inputs/products.
Review native worker packaging separately. Native kernel normalization and every
new Image realization use the established Pyrocene builder and fresh exact
persistent compiler-cache preflight. No phone test until artifacts and the
surviving-copy recovery procedure are concrete, reviewed and owner-approved.
