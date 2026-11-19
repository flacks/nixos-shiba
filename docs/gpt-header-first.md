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

The Nix outputs `gpt-header-first-check` and `kernel-gpt-header-first-objects`
run the RAM model and compile the native kernel objects. The core still needs
a physical adapter that owns the LUN, supplies the private snapshots and pins,
holds Android in bootloader quarantine, and proves its SG_IO and grant
lifecycle. A torn primary block can still make GPT unreadable to early
firmware. Cold Fastboot entry and data-preserving factory recovery remain
unverified. The split is unapplied.
