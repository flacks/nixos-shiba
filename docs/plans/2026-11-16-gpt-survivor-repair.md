# Original-layout surviving-copy GPT repair core

Implement the first offline slice in the accepted post-stage-95 map. This is
an original-layout C recovery core and public RAM model, with no physical
adapter, receiver, kernel grant, boot image, device contact or provisioning.
The 32 GiB Android allocation is still unapplied. Current GrapheneOS A and the
completed stage 95 trial are unchanged.

## Design and approaches

Keep the accepted original `gpt_transaction`, transport ABI and old packages
unchanged. Relaxing its original-pair check would silently change its authority;
a planner alone would not exercise completion/error/retirement behavior. The
chosen implementation is a separate narrow C repair entrypoint and actual-C RAM
transport tests. This implementation choice follows the saved next-slices map.

Use fixed captured native-4-KiB geometry: 62,436,352 blocks, 24,576-byte primary
snapshot, 20,480-byte backup snapshot, 34 declared 128-byte entries with 16 KiB
reserved tables, and the explicit captured saturated protective-MBR policy.
Public fixtures emulate only the two edge spans; never allocate a full disk or
accept real metadata inputs. Normalize the existing public fixture generator's
512-unit PMBR convention explicitly rather than silently treating it as captured
Shiba metadata. Authenticate BOTH archived snapshots and validate their actual
header/table CRCs, reciprocal bounded geometry, mirror bytes and partition data.
Archive freshness remains an external cohort/provenance precondition.

Require an explicit primary/backup repair role and exactly one complete live
copy equal to its authenticated archive. Classify actual bytes in C: exact
original, narrowly supported CRC damage in the authenticated envelope, or refuse.
CRC-valid but different header/table components refuse independently, even if the
other component is damaged. Non-CRC header geometry/format/identity and reserved
bytes must match the authenticated envelope. The entire PMBR block must match;
never repair LBA 0. Both bad, both original, wrong requested role, valid divergent
or ambiguous states refuse before grant. Read both live spans twice and require
byte stability before arming.

Reuse `gpt_transport` I/O helpers and synchronous retirement contract, but use an
explicit repair-role grant callback rather than the old undirected grant. No
legacy grant fallback. The damaged copy gets its four complete reserved table
blocks and then its header; the survivor is never written. Each of five steps
requires checked whole-LUN flush, exact block readback and complete survivor
comparison. Finish with both full snapshots equal to originals, then close the
grant after any arm attempt, including uncertain arm failure. Stop immediately
on cancellation, failed/uncertain I/O or mismatch; never retry or switch roles.
Any nonaccepted repair result must retain recovery/quarantine requirements;
this core never grants firmware release or physical-write authority.

## Implementation slices and verification

1. Capture the old actual transaction refusing a damaged synthetic primary with
   zero writes. Add the first desired primary-repair test before implementing
   the new entrypoint; preserve its genuine RED evidence outside Git.
2. Add the actual bounded archive/live validation and primary five-step repair,
   then mirror backup repair. Use a distinct new header and result/role types.
3. Extend actual-C tests for independent valid divergent components, geometry /
   PMBR / padding ambiguity, both-bad and intact states, stale-byte archive
   mismatches, stable double reads, all command failures/corrupted readbacks /
   cancellations, uncertain arm, close failure and partially effective writes.
   Assert survivor byte equality at every callback boundary. Test data comes
   from Python's independent struct/zlib generator, never fake validity flags.
4. Add a native-aarch64 Nix check-only package. Preserve every old derivation;
   no CLI/device adapter or debug-image integration. Test locally with native
   x86 C model/UBSan, then build only this check on explicit Pyrocene builder /
   local jobs 0. No ARM emulation or kernel realization.
5. Independent source/behavior review, private Git integration, verified docs /
   board/memory update. Kernel repair permission and bootloader retention remain
   distinct next slices and require new source/hardware evidence before writes.

Expected focused command: tests/ufs-gpt-repair.py with explicit OpenSSL dev/lib
paths; exact wrapper arguments follow existing transaction test conventions.
The package uses only selected source files and installs reports, not a writer.
