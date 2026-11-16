# Original-layout GPT repair admission

`SHIBA_UFS_GPT_REPAIR_TEST` adds a separate default-off policy for the
[surviving-copy C repair core](gpt-survivor-repair.md). It preserves the original
four-block GPT experiment and keeps normal disks read-only. Kernel permission
does not authenticate a GPT snapshot or qualify physical repair.

## Role and lifetime

The new `scsi_disk` attribute `shiba_gpt_repair` accepts exactly `primary`,
`backup` or `0`, optionally followed by one newline. Legacy `1`, extra bytes and
other tokens refuse. Readback reports the armed role or `0`; `0` does not prove
the kernel's one-use budget is fresh.

Arming requires CAP_SYS_ADMIN, the exact Shiba UFS controller, LUN 0, native
4096-byte sectors, a live read-only disk, original userdata partition 34 and no
partition 35. The userdata name, nonzero valid identity, disk relationship,
capacity and extent must match the existing original-layout gate. The block
device is opened before taking the disk mutex. Missing scan metadata refuses.

One global spinlocked state latches a role for the kernel boot. Both roles share
one consumed bit. Closing consumes even an unused state, preserves counters and
the latched role, and never permits either role to rearm. Controller replacement,
reset and reprobe do not refill it. Closing remains possible after scan changes;
it cannot cancel or retire an already admitted command.

## Pre-DMA command limits

Only passthrough no-option one-block WRITE(16) with a 4096-byte payload qualifies.
The role fixes the complete sequence:

| Role | Native LBAs, in order |
| --- | --- |
| Primary | 2, 3, 4, 5, 1 |
| Backup | 62436347, 62436348, 62436349, 62436350, 62436351 |

These are the victim's four reserved table blocks, then its header. LBA 0,
survivor writes, other data, flags, lengths, LUNs and ordinary block writes refuse.
Flush is only all-zero whole-LUN SYNCHRONIZE CACHE(10).

Each step allows at most four write and four flush admissions, including
redispatch before a later HOST_BUSY return: 20 writes / 80 KiB and 20 flush
admissions total. The first flush closes writes to its step; advancement requires
a flush. A denied command does not change the state. The guard runs before
controller-state handling, holds and DMA mapping. These are admission ceilings,
not completion or persistence guarantees.

## Verification and remaining gates

The new policy, sysfs and routing runners execute actual extracted kernel C with
explicit modeled kernel adapters. A sibling RAM integration test connects the
unchanged userspace repair core to the actual UFS grant and predicate. Native
checks run on Pyrocene; the object output compiles only `sd.o` and `ufshcd.o`
with persistent ccache and `-Werror`, retaining configuration, command metadata
and the matching source files. No Image is produced. Object compilation does
not prove final linking, lockdep, hardware behavior or command retirement.

The userspace core still authenticates both archives, classifies the live copies,
checks stability, owns synchronous I/O, checks flushes/readbacks and verifies the
survivor. Exclusive producer ownership and archive freshness remain external.
A future damaged-primary boot needs the tested bare `gpt` parameter for backup
discovery; this policy does not bypass missing partition objects.

Bootloader quarantine and retention across reset classes, fresh private backups,
a recovery route and a concrete approved write plan remain prerequisites to
physical GPT work. The 32 GiB GrapheneOS / encrypted Linux split is unapplied.
