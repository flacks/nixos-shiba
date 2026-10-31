# Bounded UFS filesystem qualification

## Outcome and current evidence

Qualify ordinary encrypted ext4 writes on physical UFS, its explicit flush and
reboot persistence, then restore the complete original test extent. This is the
next storage boundary toward an encrypted Mobile NixOS root. Stage77 proved
normal direct64KiB write/flush/read/restore. Stage81 proved the full RAM
loop/LUKS2/dm-crypt/ext4 transaction after FILE_LOCKING was enabled. Neither
qualifies a persistent filesystem. Stage81's final GrapheneOS return check is
still pending; no new phone action belongs to this source work.

Source progress: the transport policies and separate
[restore](../ufs-image-restore-worker.md) and
[filesystem](../ufs-filesystem-worker.md) workers are implemented and reviewed.
Both userspace packages and the [receiver/PID1 source](../ufs-image-receiver.md)
passed native Pyrocene checks. Both [kernel profiles](../ufs-kernel-profiles.md)
now pass native normalization/link and the eight-object audits. The
[compact utilities](../ufs-debug-utils.md) pass native relocation and safe
helper-entry checks. Full packed closure, paired images and the concrete
failure route remain.

The only proposed test extent is the already-backed-up64MiB boot_a on LUN0:
start5121227824,size512131072,native4096-byte LBA[153478,169862).
Original full SHA256:
1a875b0a3f9ea933dc1353c13efc2221fcdde81111f595d158acea6b846de478.
Revalidate geometry and both durable host copies before preparing any write
approval; a mismatch stops before mutation. The plan is not device permission.
GPT, B, userdata and modem/NV/eUICC payloads are outside the write range.

## Approach

The existing SHIBA_UFS_BLOCK_WRITE_TEST changes phase on a whole-LUN flush.
Its documented contract excludes buffered/async/preflush producers. Ext4 and
mke2fs can emit several flushes, so enlarging that interval would not make it a
filesystem policy. A single-boot replacement would need an explicit transition
and trustworthy retirement of dirty pages, mapper I/O and journal threads before
restoration. That is additional control/lifetime work with a poor failure path.

The implementation choice is two prebuilt RAM profiles. The first admits finite
ordinary filesystem writes within the exact partition. A firmware reset retires
that kernel and its cached producers. The second keeps every normal sd disk RO,
checks the first run's complete ciphertext digest using direct/raw reads, then
restores the known original through an exclusive synchronous raw-SCSI producer.
That restoration cannot race the first kernel's buffered writes. Both profiles,
backup receiver and operator recovery sequence must be concrete and reviewed
before any write approval. No Android boot/update is allowed between the two
RAM phases; an observed stock start or unexpected cohort requires reassessment.
This is an agent-selected design following the existing bounded-test arrangement,
not a claim that the owner has approved overwriting the full partition.

## Slice1: transport policy and disk presentation

Change Linux include/linux/soc/samsung/shiba-ufs.h, drivers/soc/samsung/Kconfig
and drivers/ufs/core/ufshcd.c. Preserve legacy prefix/direct policies exactly.
Add default-off SHIBA_UFS_FILESYSTEM_TEST and SHIBA_UFS_IMAGE_RESTORE_TEST.
The filesystem profile uses the existing exact LUN0/native4096 normal-WP
exemption; every other LUN remains RO. Restore depends on READ_ONLY and excludes
the legacy prefix mode. Kconfig must prevent mixed policies without recursive
dependencies. The shared exact machine/controller predicate remains mandatory.

Both policies constrain every admitted data command to the full boot_a interval,
with counters static for the whole kernel boot, protected by a spinlock before
DMA, and never reset by reprobe. At most65536 native-block admissions (256MiB)
per kernel include redispatch/HOST_BUSY; denial never changes state. Filesystem
WRITE10/16 may use FUA and must be ordinary requests, never passthrough. Zero
whole-LUN SYNC10/16 is allowed up to128 admissions, including preflush; flushes
do not advance a data phase. Restore accepts passthrough WRITE16 only, exact64KiB
aligned chunks (16 native blocks), no optional bits, plus eight checked flush
admissions. Its first flush closes subsequent writes. These are admission bounds,
not payload authentication, exclusivity or media/power-loss guarantees.

Focused verification: new tests/ufs-filesystem-policy.py compiles the actual C
policy under host UBSan and exercises interval/overflow/payload/options/request
kind/budget/state boundaries and repeated filesystem flushes. Extend the actual
sd WP test for the new normal profile. Add actual caller/request-kind binding
coverage. Run existing read/prefix/block/CDB/Kconfig regressions against the
feature worktree. Then independent exact source review before integration.

## Slice2: controlled workers and recovery assets

Add separate filesystem and restore workers under tools/. The first uses the
successful RAM transaction pattern with a fixed physical target and nodiscard,
identity checks, fixed public test key/payload, no caller target/password, and
checked unmount/mapper cleanup. It reports a direct full-extent digest only
after synchronous commands and explicit checked SCSI flush have retired.
Failure is retained; SSH loss and timeouts never prove retirement.

The restore image receives exactly64MiB into private RAM over authenticated,
UART-pinned SSH, validates the expected original digest before any write, and
uses a fixed no-argument raw transport. Reuse the synchronous SG_IO retirement
and complete-status checks from shiba-ufs-prefix.c/core.h. Keep sd RO throughout;
normal filesystem writes cannot follow restoration. Read/hash the entire
restored partition independently. If the first phase fails, restoration remains
necessary; do not require a successful ext4 mount to restore known original
bytes. A stuck command, reset, budget exhaustion or power loss can prevent a
restore; prepare a concrete restore-only recovery route and bounds, not an
unapproved automatic retry. Native tests use explicit device adapters/private
RAM files and never expose builder loop/DM or physical devices.

## Slice3: kernels, images and host packet

Add separate config/package outputs in nixos-shiba, derived from the qualified
crypto profile with FILE_LOCKING. Retain other hardware profiles and raw source
pins; do not import Mobile's BSG fragment. Canonical reviewed/private-pushed
source is required before native Pyrocene normalization/build, explicit builders
with localjobs0 and proven persistent ccache for every realization. Verify
requested symbols, exact retired guards, default profiles and strict objects.
Build each image against stock layout/load windows and exact runtime inputs.
Only whole-backup SHA belongs in source; keep backup bytes private/off-device
and transfer at runtime rather than embedding them in a public-readable store.

Prepare a one-use host sequence binding both image hashes, source/geometry,
verified backups, immutable UART key proof, output deadlines, writer retirement,
phase transition through firmware reset, restore and final GrapheneOS verification.
A concrete failure recovery route and its exact authorization envelope must be
ready before the first write. No hardware action until stage81 recovery is
verified and the owner approves this new full-extent scope. Review generated
images and frozen runners separately from source. Keep both jig cables attached.

## Acceptance and remaining limits

Require the physical filesystem roundtrip, independent direct read/flush/digest,
matching ciphertext after a fresh kernel, complete original restore/readback,
all other data extents protected, RNDIS/SSH/PTY and final GrapheneOS B health.
Reboot persistence is not power-loss durability. This is not an installation,
Android/Linux allocation approval or production password/KDF policy. Headless
Mobile LUKS input/recovery, full userspace size, systemd kernel requirements and
stage2 watchdog ownership remain separate work after the storage boundary.
