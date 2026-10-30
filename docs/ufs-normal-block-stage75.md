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

Source is reviewed, integrated and private-pushed: linux-shiba
`b0238a7831817b57882ff2f79b6ca00ec01fbf58`, nixos-shiba runtime source
`2b2dfaacaae8d73bcf94851fbf21a874edacf65c`. Host tests exercise real O_DIRECT
reads/writes/fdatasync on disposable sparse files, sentinel preservation,
19 short/error/interrupted/descriptor cases and blocked diagnostic output.
SG_IO completion and sysfs/device geometry are modeled. Legacy raw-prefix
transaction and supervisor tests still pass after extracting the shared engine.

The exact normal kernel profile normalized and compiled natively on Pyrocene
with verified persistent ccache/localjobs0: all107 requested settings survived
olddefconfig unchanged, ten affected ARM objects compile with-Werror. The native
producer passes11 suites; the actual packed ARM userspace passes20namespace
checks including42preflight/5worker/8read-probe cases, key-only SSH/PTY and cleanup.
Independent source/build/image/runtime/frozen reviews all have no open findings.
Host observers pass251normal/132raw receipt controls,25inventory cases,15host
main/14key parser,12session and4preparer controls. These are source/native proofs,
not target normal-block write acceptance.

Candidate:20,033,536bytes, SHA256
`9070b656b0a8b2edb2af2913895198da80fca6d5c49ebc4ba70e2b50612ce658`.
Kernel7.3.0-rc7-shiba-ufs-block1, trialmainline-ufs-block-write-75/USBshiba-ufs75.
PlanSHA `ecdba2feb5c6e5d16401424a2b5a53ea3d34c332c5ff1114d4cf70ba8944c489`,
runnerSHA `5281db5ab2a4ae4b3abd5a20b36a7c94e6647ad8ed53f642fe5ca92bdde8e126`.
The one-use plan binds84evidence files. The final audit proves only PLAN_PENDING
was substituted in the reviewed template. Never rerun the consumed preparer or
modify bound files. The original owner keys, accepted full/prefix backups and
stock DTB bundle were independently checked.

Stage75 was approved and RAM-booted once at 21:13Z on 2026-10-29. The running
kernel matched the frozen candidate. Its read-only before preflight returned 1;
the terminal worker record has transaction=-1 and after=-1, with no writer-begin
or writer-return marker. The producer never launched, so this trial attempted
no target data write. Ordinary block writes remain unqualified.

The same boot passed three ICMP exchanges, the exact HTTP proof, three separate
SSH commands and PTY. Independent inventory matched four LUNs and all 62 Android
partitions with the intended RO layout. Two direct 64 KiB boot_b reads agreed.
The observer correctly rejected the write milestone because no transaction
receipt existed. It removed its owned host address successfully; a separate
readback found no remaining 172.16.88.1 address.

At the stage75 closeout the failed assertion was unknown: preflight used silent
shell tests and before.log was empty. Stage76 later identified root-compatible:
the actual root is a two-string compatible list, which the singleton equality
rejected. See [the membership fix](ufs-compatible-list.md). Supplemental SSH diagnostics were not
attempted because the original 120-second host window had expired. At that closeout, root-compatible list equality was still a hypothesis; stage76
subsequently demonstrated it as the failing gate. Preserve the
failed trial; never replay its consumed entry, RAM boot, worker, host test or
one-use preparer. Owner physical Fastboot/Start recovery with the jig attached completed.
GrapheneOS B was independently verified at 21:26:51Z: sys.boot_completed=1,
build2026102101 and the expected bootloader/radio. All capture/host sessions are
terminal, the UART collector wrote zero serial bytes and host address cleanup
is verified. A read of the stock root compatible property was denied by SELinux;
no property value was captured.

Qualification fixes: actual Kconfig omits the unavailable raw-only option when
RO is disabled; preflight accepts absence or one unset line while rejecting
active/duplicate raw settings. CONFIG_SWAP=n still requires absent/proc/swaps.
The receipt parser classifies every worker payload so leading-whitespace false
JSON cannot be ignored. Inventory selection/accounting uses a word-bounded
SHIBA_UFS_BLOCK topic, permitting underscored worker COMPLETE to interleave while
rejecting malformed bare/tab records. The first native producer attempt is
preserved after host-only observer tests lacked rtk in the build sandbox; those
251/132 suites remain host-qualified and11 C/shell/probe/SSH suites pass natively.

Artifacts: `~/Sources/linux/pixel8-shiba/artifacts/mainline-ufs-block-write-75/`
and `../ufs-normal-block-worker/`. The production kernel pin/config/lock and
freshly evaluated xnhzp9gp4jdmwrj6p6ll2pdl8ra76jmq derivation remain unchanged.
Sustained watchdog ownership, dm-crypt/ext4, a Shiba NixOS system and storage
allocation remain later work. The compressed initrd leaves835879bytes before
the stock DTB load address, so encrypted userspace needs deliberate closure
sizing. Flush/readback is not power-loss testing. Reuse Instantnoodle generic
LUKS/backingmount/fallback/SSH contracts without Qualcomm QSEE defaults.

Read-only failure observability is being qualified separately in
`tools/ufs-block-preflight.sh`: a failed gate reports phase, bounded gate name
and its original exit status. Successful preflights emit no new record. The
43-case model caught both the old silent failure and diagnostic-write error
status replacement before their fixes. Host and actual native ARM BusyBox runs
pass all43 cases, including original exit37 with closed stdout; cleanup0. This changes diagnostics only; the root-compatible assertion
and every data-admission condition remain in place. The changed script has not
run on the Pixel. See ../artifacts/ufs-block-preflight-diagnostics for qualification
and the consumed75closeout.json for hardware evidence.
