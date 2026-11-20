# Header-first GPT expansion

The bounded forward transaction prepares the 32 GiB GrapheneOS split and
the adjacent `nixos-root` partition. It uses the same authenticated archives
and geometry checks as [rollback](gpt-expansion-rollback.md). Each original
and proposed span is bound by SHA256. The proposed 128-entry headers must
also describe the CRC32 of the padded original entries.

| Step | Written block | Native LBA | Primary geometry | Backup geometry |
| --- | --- | ---: | --- | --- |
| 1 | Backup header | 62436351 | Original | Original |
| 2 | Primary header | 1 | Original | Original |
| 3 | Backup entries | 62436348 | Original | Resized |
| 4 | Primary entries | 3 | Resized | Resized |

The first two steps widen the declarations to cover their 16 KiB arrays. The
last two replace the blocks that hold the shortened userdata end and the new
root entry. The shared CRC lets the two geometries coexist at step 3. Full
span comparisons identify which bytes actually reached the device.

`SHIBA_UFS_GPT_HEADER_FIRST` selects this sequence at build time. It depends
on the existing bounded GPT grant and defaults off. The grant still requires
read-only disks, the original userdata geometry and the exact Shiba
controller, LUN and 4 KiB block size. Its one-use latch allows up to four
write and four flush admissions per step, including redispatch. A flush
admission closes further writes for that step. Only the synchronous
transaction can check completion and readback.

The transaction starts with two direct comparisons of both original spans.
Each write is followed by a checked whole-LUN flush and complete readback
of both copies. The successful stream has 12 reads, four writes and four
flushes. The first failure stops commands. The worker attempts to close the
grant even if the arm result is uncertain, after any synchronous call has
retired. A failed write may already have changed storage. Use the archive-bound
rollback one copy per boot before changing either filesystem.

## Guarded device adapter

`ufs-gpt-forward-worker` builds the forward adapter from the shared GPT
worker source. It accepts only the `apply` role on the header-first kernel
release and matching RAM boot cohort. The adapter opens the identified
read-only LUN exclusively. It checks the current controller, block inventory,
held descriptor, mount and swap state, and rejects competing write grants.
The four archive spans use the same private RAM asset and digest format as
[rollback](gpt-expansion-rollback.md), in a forward-specific RAM directory.
The default package ships without archive digests and refuses before opening
any device or grant.

The userspace adapter admits the exact 20-command sequence over one
synchronous SG_IO descriptor. It checks each 4 KiB write against the
authenticated proposal. Grant confirmation is required before the first
write. The next write requires the previous flush and both full readbacks.
Errors stop new submissions, and cleanup attempts one grant close after
the in-flight call returns. A successful result requires the terminal
process status, full readback and confirmed cleanup. Every result retains
Android boot quarantine.

The Nix outputs `gpt-header-first-check` and `kernel-gpt-header-first-objects`
run the RAM model and compile the native kernel objects.
`kernel-gpt-header-first` builds the full ARM64 Image with loop devices
disabled for the worker's UFS-only inventory check. The adapter also runs
through a RAM-backed syscall model.

Use raw GPT spans for readback in the writer boot. The kernel still exposes
the original partition map until a fresh boot. Verify the new map from
Fastboot and a fresh RAM boot before making another storage change. An
attended boot and recovery controller must keep Android off across resets.
Stage 115 verified cold Fastboot and the signed factory restore after a
one-bit primary CRC fault with the original backup and extents. The full
resized layout still needs a hardware rehearsal.

## Primary-header pilot

`SHIBA_UFS_GPT_PRIMARY_HEADER_PILOT` is a default-off option under the
header-first grant. It permits one write step at native LUN 0 LBA 1. The
`widen-primary` worker verifies both original spans twice, writes the
widened 4 KiB primary header, issues a checked whole-LUN flush, and reads
both complete spans back. It checks the exact widened primary header, the
original entries and the exact factory backup. The eight commands
include six reads. The kernel retains the four-admission ceilings for the
write and flush, including redispatch.

The `ufs-gpt-primary-header-pilot-worker` package uses the dedicated
`7.3.0-rc7-shiba-gpt-primary-header-pilot1` release and expects the four
archive spans under `/run/shiba-gpt-primary-header-pilot`. Bind all four
archive digests at build time. The pilot config disables loop devices to
match the worker's UFS-only block inventory. The existing rollback worker
accepts this exact widened primary with the factory backup and can restore
the original pair under its separate grant.

Build `gpt-primary-header-pilot-check`, `kernel-gpt-primary-header-pilot-objects`
and `kernel-gpt-primary-header-pilot` for the model, native objects and
pilot Image. On-device qualification still needs a separately authorized
trial with recoverable test data, independent readback and the rollback
image available before the first write.

## Primary GPT CRC pilot

The cold-recovery pilot reuses the one-block kernel profile and its existing
release. The distinct trial `mainline-gpt-primary-crc-pilot-v1` enables
`invalidate-primary-crc` in `ufs-gpt-primary-crc-pilot-worker`. The reader
and worker bind to this trial before any physical storage operation.

The authenticated target pair differs from the originals by one bit in the
stored primary-header CRC at byte 16 of native LBA 1. Every other byte must
match across both complete spans. The worker requires two matching original
pairs before arming the grant. It writes the 4 KiB block, checks the whole-LUN
flush, reads both complete spans back, and closes the grant. Eight synchronous
commands cover six reads, one write and one flush. The kernel admission budget
includes up to four write and four flush dispatches for the same block.

The worker reads the four digest-bound spans from the existing archive format
under `/run/shiba-gpt-primary-crc-pilot`. The first pair contains the originals
and the second contains the exact CRC fault and original backup. The unbound
package refuses at its binding check. The `gpt-primary-crc-pilot-check` output
exercises the core against the existing kernel policy.

Physical use requires an attended cold Fastboot and factory-restore procedure.
Release Android after a fresh RAM boot verifies both original GPT spans and
the calibration digests. The stage 115 rescue image booted after the factory
restore registered LUN 0 again. The 32 GiB split remains open.
