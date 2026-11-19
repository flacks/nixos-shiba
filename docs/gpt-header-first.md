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
run the RAM model and compile the native kernel objects. The adapter also
runs through a RAM-backed syscall model. These checks exercise the userspace
and kernel admission contracts. An attended boot and recovery controller
still has to hold Android off across resets. A torn primary block can still
make GPT unreadable to early firmware. Cold Fastboot entry and data-preserving
factory recovery remain unverified. The split is unapplied.
