# Restore the original GPT after an interrupted 32 GiB split

The rollback worker restores original GPT metadata before Android userdata
recreation or any write to the new `nixos-root` extent. Current-cohort backup
and the approved interruption record establish that the original filesystem
bytes are still present. Restoring old GPT metadata after those bytes change
would expose the old userdata extent to the new data.

## Archive and live-copy checks

The worker binds four SHA256 values at build time. The default package lacks
real bindings and refuses to open the disk. A future bound package takes the
four digests through the `archiveDigests` override, using
`originalPrimary`, `originalBackup`, `proposedPrimary` and `proposedBackup`.
Supply the four regular snapshots in that order through the private RAM
`archives.bin` file. The first 45,056 bytes are the primary and backup
originals and the next 45,056 bytes are the reviewed proposed pair. Keep raw
metadata outside Git, Nix inputs and output logs.

The core authenticates and checks both original copies. It validates that the
proposed pair changes only the 34-to-128 entry declaration, CRCs, userdata's end
and entry 35. The new extent and identity must match the 32 GiB layout. It then
reads both live copies twice and compares complete spans. A changed copy may
match a saved proposal or have supported damage in the two affected blocks.
A supported torn block can carry one run of proposed bytes or zero bytes at
positions changed from the original. Other bytes must match the authenticated
original.

The header-first proposal has an additional valid state. Its expanded header
can cover the padded original entries before the resized table block is
written. The worker recognizes this survivor only if the complete header
block equals the authenticated proposal, every other byte equals the
authenticated original, and the header's table CRC matches those padded
entries. A CRC match alone cannot identify the copy. Rollback requires at
least one exact original, widened original or proposed copy.

## One selected copy per boot

The explicit `primary` or `backup` role must match the selected victim. If
both originals are already intact, the worker can verify the pair with reads
alone. With an original primary and a dirty backup, the worker restores the
backup. If the primary needs restoration and the backup is a known survivor,
the worker restores the primary first. If only a widened or resized primary
survives, it restores the backup first. A second fresh, attended RAM boot can
restore the companion copy after review of the first result.

The default-off rollback kernel profile uses the existing global one-use
latch and exposes `shiba_gpt_rollback` on the exact read-only control disk.
Its admission check accepts the original or exact 32 GiB partition scan.
Pass bare `gpt` in the recovery boot command line so Linux can discover the
last-LBA backup if the primary is invalid.

| Victim | Table LBA | Header LBA |
| --- | ---: | ---: |
| Primary | 3 | 1 |
| Backup | 62436348 | 62436351 |

A dirty copy takes two complete 4 KiB original block writes, table first.
Each write is followed by a checked whole-LUN flush, exact block readback and
an unchanged-peer readback. A final full read compares both copies. The CDB
gate admits only that role's two LBAs, with up to four writes and four flushes
per step including redispatch. This bounds submissions. Synchronous completion
and callback retirement are the worker's responsibility.

The result distinguishes one restored copy from a full original pair. The
operator retains quarantine until the complete original pair is independently
verified. A failed or uncertain arm still triggers one grant close after
synchronous retirement.

## Verification scope

The diagnostic package can enable `backupMarkerPilot` with the four pinned
archive digests. Its `mark-backup` command requires both exact original copies.
It copies one byte from the proposal into entry 35's name field on the backup
only. Entry 35's type stays zero and the name byte lies outside the 34 declared
entries. Both GPT headers and every declared partition byte stay original.
The command admits one 4 KiB write to backup table LBA 62436348 and one checked
whole-LUN flush. The worker rereads the complete marked backup and original
primary and closes the grant. A fresh boot can restore the backup with the normal
worker, followed by independent verification of both originals.

Run the bound worker with `verify` to qualify an intact device. It opens the
grant read-only, requires it to read zero at the start and finish, and issues
only two full reads of each GPT copy. It accepts only when both stable copies
match the authenticated originals. This mode refuses a changed layout without
attempting a grant, flush or write.

The `kernel-gpt-rollback` output builds the complete native Image, using the
same normalized configuration as the two-object check. The rescue RAM boot
includes bare `gpt` and starts the existing RNDIS, SSH and watchdog path. On the
original layout, `gpt-rescue-read.sh inventory` verifies that all four UFS LUNs
and their partitions are read-only and the rollback grant is zero. Its fixed
read commands capture both GPT spans and the complete `boot_a` and `boot_b`
partitions twice per boot. Verify that each pair agrees and that the GPT maps to
the live layout before returning to Android. Keep the copies private.

For the stock restore trial, run `gpt-rescue-read.sh calibration-digests 1`
and `gpt-rescue-read.sh calibration-digests 2` from the rescue image. Each pass
validates the exact LUN 0 extents and reads `persist`, `efs` and `efs_backup`
through direct I/O. A complete pass returns the three names, byte counts and
SHA256 digests. The reader checks the full record counts before emitting any
digests. The two passes read 512 MiB in total. Store the matching digests
privately and compare them with a fresh pair after the stock restore, before
starting GrapheneOS.

The host fixture covers both forward write orders, partial block writes,
an interrupted rollback, wrong roles, missing survivors, drift between reads
and command, cancellation and close failures. Kernel policy models exercise
the exact admission predicates. Native checks build the worker and the
affected kernel objects. Qualification of a complete rescue image, a current
backup, firmware GPT selection on damaged media and physical recovery through
power loss belongs to the attended hardware work.
