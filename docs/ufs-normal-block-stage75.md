# Ordinary block I/O qualification toward encrypted Shiba

Stage74 qualified the bounded raw-SCSI transport. This next candidate exercises
ordinary synchronous `O_DIRECT` `pread`/`pwrite` on the same backed-up 64 KiB
boot_a prefix. The kernel transport range guard remains necessary: LUN0 and
its children may appear writable, although only the fixed prefix is admitted.
No filesystem or encrypted root is mounted by this diagnostic.

## Producer and retirement

`shiba-ufs-block` uses one `O_RDWR|O_DIRECT|O_EXCL|O_NOFOLLOW` whole-LUN file
description, a 4096-aligned preallocated bounce buffer and no descriptor flag
changes. It forbids buffered, async, append, O_SYNC/O_DSYNC and preflush I/O.
There are no userspace write retries or command timeouts. A returned short or
failed write can already have mutated media; the shared engine still attempts
original restoration after the synchronous call retires. Signals request abort
and cannot start concurrent restoration. An earlier failure stays a failure.

The successful sequence has nine syscall receipts:

1. Direct original prefix read and immutable-original comparison.
2. Pattern `pwrite`.
3. `fdatasync` and an explicit checked synchronous SG_IO SYNCHRONIZE CACHE10.
4. Direct pattern read and comparison.
5. Original `pwrite`.
6. `fdatasync` and another explicit checked synchronous SG_IO flush.
7. Direct restored-prefix read and comparison.

A successful fdatasync can be a no-op with WCE=0. The explicit flush is always
submitted, including after fdatasync fails, and its full SG completion is checked.
Data syscall records do not invent a SCSI CDB or claim an observed wire command.
Up to nine fixed records are buffered until the mutation/restore sequence ends;
a blocked diagnostic pipe cannot stall restoration. Kernel error handling may
still stall synchronous I/O; watchdog/host timeouts never prove writer retirement.

PID1 starts one local worker before gadget/network setup. Its private RAM
directory and producer lease reject replay. Preflight checks the exact controller,
LUN0 geometry, block identities, expected RO layout, no holders/storage mounts/
swap, running policy configuration and the full original 64 MiB boot_a hash.
It retains the repaired CONFIG_SWAP=n handling. After producer return it repeats
identity and the direct full hash, then atomically publishes the terminal result.
SSH and the independent read-only inventory/boot_b probe wait for that result.
The host only reads receipts and requires UART/SSH equality.

## Current proof and next boundary

Source implementation in `shiba/normal-block-worker` is under review. Host tests
exercise real O_DIRECT reads/writes/fdatasync on disposable sparse files, sentinel
preservation, short/error/interrupted I/O, failed flush completions, descriptor
rejection and a blocked stdout pipe. SG_IO completion and sysfs/device geometry
are modeled; none of these tests prove UFS normal-block hardware behavior.
Preflight, PID1/SSH ownership and strict receipt parsers are exercised separately.
Legacy raw-prefix tests continue to pass after extracting the shared C engine.

Artifacts: `~/Sources/linux/pixel8-shiba/artifacts/ufs-normal-block-worker/`.
A native full-kernel build, native producer/build checks, packed-image checks,
exact independent review and a fresh owner approval remain before a phone test.
Both prior boot approvals are consumed. The production kernel pin is unchanged.
Sustained watchdog ownership, dm-crypt/ext4, an actual Shiba NixOS system and
storage allocation remain later work. Flush/readback is not power-loss testing.
