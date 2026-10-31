# Bounded physical filesystem and image-restore policies

This source adds no installed root or new hardware qualification. Stage81
qualified LUKS2/dm-crypt/ext4 on RAM; stage77 qualified synchronous direct writes
on the first64KiB of boot_a. The next physical filesystem test needs its own
workers, two reviewed images, verified backup and owner approval.

## Fixed physical boundary

Both new default-off policies use LUN0 boot_a at native4096-byte LBA
`[153478,169862)`:64MiB, GPT start5121227824,size512131072. Their shared exact
controller predicate is compatible `google,zumapro-ufs` at
`/shiba-ufs-handoff/ufs@13200000`; the outer data guard requires the exact
`google,ZUMA SHIBA` machine and selected handoff. No command outside the
read allowlist or selected bounded write policy reaches DMA.

| Profile | Normal sd presentation | Data commands | Flush admissions |
| --- | --- | --- | --- |
| `SHIBA_UFS_FILESYSTEM_TEST` | LUN0 follows physical WP; all other LUNs forced RO | Ordinary WRITE(10/16), optional FUA, exact payload and contained native range |128 zero whole-LUN SYNC(10/16), including preflush and explicit raw flush |
| `SHIBA_UFS_IMAGE_RESTORE_TEST` | All normal disks forced RO | Passthrough WRITE(16), no flags, exact64KiB chunks aligned relative to boot_a start |8 zero whole-LUN passthrough SYNC(10/16), only after a write |

Each kernel admits at most65536 native blocks (256MiB). A denial changes no
state. Every pre-DMA admission counts, including a later HOST_BUSY or
redispatch. Static spinlocked counters survive controller reset, unbind and
reprobe. Only a fresh kernel starts a new budget. After filesystem flush budget
exhaustion no more data writes are admitted. Restore closes further writes on
the first flush admission; a rejected or deferred flush cannot reopen them.
The Kconfig prerequisites exclude mixed write modes. Existing prefix/direct
protocols retain their own budgets and behavior.

The new policy logs the first data admission, each16MiB budget crossing, and
every flush. Logging all possible65536 writes would obstruct the serial console.
The UFS host template allows128 scatter-gather segments. A1MiB buffer spans
256 native kernel pages and can depend on physical-page merging. Use the
already-tested64KiB raw transfer size instead; it spans16 aligned pages. The
future restore worker must still check live queue limits and complete SG_IO status.

## Transaction and recovery contract

A filesystem can issue buffered writes, journal commits and multiple flushes.
It cannot use the legacy prefix guard, which interprets a flush as switching to
restoration. The filesystem kernel must finish and a firmware reset must retire
its producers before a separate RO kernel restores original bytes. Network loss
or a host timeout does not prove retirement.

Before any new write, verify the current full boot_a hash, exact geometry and
both durable off-device backups. Original SHA256 from stage72:
`1a875b0a3f9ea933dc1353c13efc2221fcdde81111f595d158acea6b846de478`.
Keep the backup itself private and outside Git/Nix store. The restore worker must
receive and hash the full image in RAM before its first command, use a single
synchronous producer with complete SG_IO status/residual checks, flush explicitly
and independently read/hash the full restored extent. Do not require an ext4
mount to restore original bytes after a failed filesystem transaction.

The two-image host packet must bind the exact image hashes, worker retirement,
transition through firmware reset, failure recovery and final GrapheneOS B
verification. No Android boot/update belongs between the two RAM phases.
No full-partition write has been approved or performed by this source change.

Admission bounds do not authenticate payloads or enforce one producer. They do
not prove media completion, restoration, reboot persistence or power-loss
protection. GPT, GrapheneOS B, userdata and modem/NV/eUICC payloads are outside
the write interval. Persistent Android/Linux allocation and production encrypted
root integration remain separate work.

## Verification

Run the policy, disk-WP, legacy prefix/direct, CDB-path, read-only and handoff
scripts against the same Linux candidate. `ufs-filesystem-policy.py` compiles the
actual policy and wrapper under host UBSan: interval, wraparound, request kind,
options, exact payload, budgets, preflush and terminal-state cases. Kernel
metadata, locking and logging adapters are modeled; pre-DMA ordering and state
ownership also have static bindings. The disk test compiles the actual sd
write-protect function with modeled OF/MODE SENSE and preserves physical WP.
The handoff test parses actual storage Kconfig with modeled external symbols.
These are host tests. Native ARM normalization/build and physical filesystem
acceptance have not been performed for the new profiles.

The fixed raw restore worker is now implemented; see
[its contract and qualification limits](ufs-image-restore-worker.md). Physical
filesystem/receiver/profile/image integration and hardware acceptance remain.

See [the implementation plan](plans/2026-10-31-ufs-filesystem-qualification.md)
and [the encrypted-root reuse notes](encrypted-root-reuse.md).
