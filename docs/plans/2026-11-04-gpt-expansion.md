# Shiba GPT expansion proposal

The observed table declares 34 occupied entries. Entry 35 cannot be added by
treating zero reserved padding as a declared free slot. Prepare exact proposed
metadata on the host before designing or authorizing an installer.

This continues the agreed GrapheneOS B / Linux A arrangement and the 32 GiB
Android candidate. It grants no device write, Android reset or new RAM boot.

## Host proposal

Add `tools/shiba_storage_expand.py` and `tests/storage-expansion.py`. Read the
two bounded regular-file snapshots with the explicit observed-format verifier
and compare every original LUN 0 mapping with the qualified inventory. Use the
existing layout planner for the owner's 16 or 32 GiB choices.
Bind the inventory's disk capacity to the captured header geometry. Open all
four sources through held regular-file descriptors; JSON inputs are bounded
to 1 MiB and raw snapshots require their exact captured lengths.

Generate copies that preserve the original PMBR and all header fields except
entry count and table/header CRCs. Expand the declared array to 128 entries
inside its existing four-native-block reservation. Preserve every original
partition's bytes except userdata's final LBA. Add entry 35 as `nixos-root`,
with the proposed interval, Linux LUKS type, a supplied unique nonzero GUID and
zero attributes. Disk GUID, other partition GUIDs, boot attributes, labels,
starts, reserved bytes and physical GPT locations remain unchanged.

Validate the proposed pair independently of serialization: CRCs, mirrored
tables, exact permitted changes, no overlap, alignment, protected mappings and
new capacity. Record the native blocks whose bytes actually differ. Never
round a GPT write to the earlier 64 KiB fixture granularity: persist starts at
native block 6, immediately after the captured primary region.

Require an exclusive private output directory. Write only host regular-file
artifacts, mode 0400, and a private manifest. Print a small summary without raw
GUIDs. Existing directories, symlinks or files must not be replaced. There is
no `apply`, device path, Fastboot command or permission override. Mutation and
firmware compatibility remain false regardless of supplied bytes.

The artifact is a proposal, not a qualified post-installation layout. Keeping
the observed saturated PMBR is deliberate; do not call this strict UEFI
conformance or normalize the original to make a parser pass.

## Verification order

1. Observe RED for the missing CLI, then prove 32 GiB proposal generation,
   exact preserved metadata, valid expanded headers/CRCs and unchanged inputs.
2. Add 16 GiB, invalid/colliding GUID, changed original map, CRC/mirror and
   forbidden-edit controls. Test exclusive/private output and failure paths.
3. Ask local `sfdisk` to read the synthetic proposed metadata in a sparse
   regular file with 4096-byte sectors; no loop device or phone is needed.
   Treat its size warning separately from structural interpretation.
4. Review exact source, integrate privately, and generate a private proposal
   from the preserved real snapshots. Keep actual GUIDs and raw bytes outside
   Git, Nix and wiki attachments. Review source and generated data separately.

## Remaining installation dependencies

The actual bootloader/update backend must support and preserve the expanded
table. Its exact released bootloader can be inspected on the host; public
AOSP backend code alone does not prove this running security-preview build.

Affected Android data needs backup and owner restore/Fi checks. No in-place
encrypted F2FS shrink is qualified. Shrinking the declared userdata extent
does not shrink its existing filesystem: Android must not boot that old
filesystem before deliberate recreation. Exact formatting, metadata-key
reset, boot restrictions, recovery and power-failure handling belong in the
reviewed installation procedure, not this proposal generator.

The Mobile production profile still uses a RAM root and UFS read-only. A new
write policy must cover both sd presentation and the pre-DMA filter, verify
that the intended root has been provisioned, preserve protected partitions,
and support ordinary root I/O beyond the fixture budget. Then select a physical
LUKS source while retaining authenticated unlock, USB/networking, watchdog
ownership and actual mounted-generation validation. A real writable root boot
and cold persistence remain hardware requirements. Fresh Image builds require
the established native Pyrocene/compiler-cache preflight.

Persistent boot A and boot-success/update ownership remain separate. Prepare
the concrete artifacts, backup and rollback before requesting those operations.
The completed stage 91 approval cannot be reused.
